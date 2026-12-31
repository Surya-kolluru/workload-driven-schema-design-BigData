"""MySQL 8.4 reference SQL executor with lossless typed disk caching & isolated write cloning (Phase 7 — Section 15)."""
from __future__ import annotations

import base64
import gzip
import json
import re
import time
from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

import pymysql

from schema_mig.datasets.db import CANONICAL_TO_EXPERIMENTAL, connect_readonly
from schema_mig.migration.source_reader import hash_reconstructed_sql_row
from schema_mig.workloads.snapshot import (
    assert_no_canonical_qualifier,
    clone_canonical_to_experimental,
    connect_workload_rw,
)

_PLACEHOLDER_RE = re.compile(r"\{([a-zA-Z0-9_]+)\}")


def compile_parameterized_sql(sql_template: str, params: dict[str, Any]) -> tuple[str, tuple[Any, ...]]:
    """Bind named `{param}` placeholders deterministically as PyMySQL `%s` parameters."""
    ordered_args: list[Any] = []

    def _repl(match: re.Match[str]) -> str:
        name = match.group(1)
        if name not in params:
            raise KeyError(f"Missing SQL template parameter '{name}' for template: {sql_template}")
        ordered_args.append(params[name])
        return "%s"

    bound_sql = _PLACEHOLDER_RE.sub(_repl, sql_template)
    return bound_sql, tuple(ordered_args)


def encode_typed_value(val: Any) -> Any:
    if val is None or isinstance(val, (bool, int, str)):
        return val
    if isinstance(val, float):
        return {"__type__": "float", "v": val}
    if isinstance(val, Decimal):
        return {"__type__": "decimal", "v": str(val)}
    if isinstance(val, datetime):
        dt = val if val.tzinfo is not None else val.replace(tzinfo=UTC)
        return {"__type__": "datetime", "v": dt.astimezone(UTC).isoformat()}
    if isinstance(val, date):
        return {"__type__": "date", "v": val.isoformat()}
    if isinstance(val, (bytes, bytearray)):
        return {"__type__": "bytes", "v": base64.b64encode(bytes(val)).decode("ascii")}
    return repr(val)


def decode_typed_value(val: Any) -> Any:
    if isinstance(val, dict) and "__type__" in val:
        t = val["__type__"]
        if t == "float":
            return float(val["v"])
        if t == "decimal":
            return Decimal(str(val["v"]))
        if t == "datetime":
            return datetime.fromisoformat(str(val["v"]))
        if t == "date":
            return date.fromisoformat(str(val["v"]))
        if t == "bytes":
            return base64.b64decode(str(val["v"]).encode("ascii"))
    return val


def encode_typed_rows(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [{k: encode_typed_value(v) for k, v in r.items()} for r in rows]


def decode_typed_rows(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [{k: decode_typed_value(v) for k, v in r.items()} for r in rows]


def save_sql_cache_entry(cache_file: Path, payload: dict[str, Any]) -> None:
    cache_file.parent.mkdir(parents=True, exist_ok=True)
    with gzip.open(cache_file, "wt", encoding="utf-8") as gz:
        gz.write(json.dumps(payload, separators=(",", ":"), ensure_ascii=False))


def load_sql_cache_entry(cache_file: Path) -> dict[str, Any]:
    with gzip.open(cache_file, "rt", encoding="utf-8") as gz:
        return dict(json.loads(gz.read()))


def execute_mysql_read_query(
    dataset: str,
    sql_template: str,
    params: dict[str, Any],
    *,
    conn: pymysql.Connection | None = None,
) -> dict[str, Any]:
    """Execute a parameter-bound read query against canonical MySQL 8.4 via `catalog_ro`."""
    assert_no_canonical_qualifier(sql_template)
    sql_param, args = compile_parameterized_sql(sql_template, params)
    own_conn = conn is None
    c = conn or connect_readonly(dataset)
    t0 = time.perf_counter()
    try:
        with c.cursor(pymysql.cursors.SSCursor) as cur:
            cur.execute(sql_param, args)
            col_names = [d[0] for d in (cur.description or ())]
            rows: list[dict[str, Any]] = []
            while True:
                batch = cur.fetchmany(2000)
                if not batch:
                    break
                for tup in batch:
                    rows.append({col_names[idx]: tup[idx] for idx in range(len(col_names))})
        return {
            "status": "OK",
            "columns": col_names,
            "rows": rows,
            "row_count": len(rows),
            "duration_ms": round((time.perf_counter() - t0) * 1000.0, 3),
            "error": None,
        }
    except pymysql.MySQLError as exc:
        return {
            "status": "ERROR",
            "columns": [],
            "rows": [],
            "row_count": 0,
            "duration_ms": round((time.perf_counter() - t0) * 1000.0, 3),
            "error": f"{type(exc).__name__}: {exc}",
        }
    finally:
        if own_conn:
            c.close()


def reset_experimental_mysql_db(canonical_db: str) -> str:
    """Refresh `<canonical_db>_exp` cleanly from immutable canonical snapshot."""
    res = clone_canonical_to_experimental(canonical_db, force_recreate=True)
    return str(res["experimental_db"])


def execute_mysql_write_or_mixed_ops(
    canonical_db: str,
    operations: list[dict[str, Any]],
    *,
    catalog: dict[str, Any],
    deterministic_epoch: int | None = None,
    capture_tables: list[str] | None = None,
) -> dict[str, Any]:
    """Run ordered SQL statements against `<canonical_db>_exp` via `workload_rw` and capture post-state."""
    exp_db = CANONICAL_TO_EXPERIMENTAL[canonical_db]
    conn = connect_workload_rw(exp_db)
    op_results: list[dict[str, Any]] = []
    try:
        with conn.cursor() as cur:
            for op in operations:
                op_ep = op.get("deterministic_epoch", deterministic_epoch)
                if op_ep is not None:
                    cur.execute(f"SET TIMESTAMP = {int(op_ep)}")
                tid = op["template_id"]
                op_type = op["operation_type"]
                sql_text = op.get("sql_text")
                if sql_text:
                    assert_no_canonical_qualifier(sql_text)
                    bound_sql, args = sql_text, ()
                else:
                    assert_no_canonical_qualifier(op["sql_template"])
                    bound_sql, args = compile_parameterized_sql(op["sql_template"], op["parameters"])

                t0 = time.perf_counter()
                try:
                    affected = cur.execute(bound_sql, args)
                    if op_type == "SELECT":
                        cols = [d[0] for d in (cur.description or ())]
                        raw = cur.fetchall()
                        rows = [{cols[i]: r[i] for i in range(len(cols))} for r in raw]
                        tie_pool: list[dict[str, Any]] | None = None
                        if op.get("tie_pool_sql") and rows:
                            cur.execute(op["tie_pool_sql"])
                            pcols = [d[0] for d in (cur.description or ())]
                            praw = cur.fetchall()
                            tie_pool = [{pcols[i]: r[i] for i in range(len(pcols))} for r in praw]
                        op_results.append({
                            "op_id": op.get("op_id", tid),
                            "template_id": tid,
                            "operation_type": op_type,
                            "status": "OK",
                            "rows": rows,
                            "tie_pool_rows": tie_pool,
                            "row_count": len(rows),
                            "lastrowid": None,
                            "duration_ms": round((time.perf_counter() - t0) * 1000.0, 3),
                        })
                    else:
                        lrid = int(cur.lastrowid) if cur.lastrowid else None
                        op_results.append({
                            "op_id": op.get("op_id", tid),
                            "template_id": tid,
                            "operation_type": op_type,
                            "status": "OK",
                            "affected_rows": int(affected or 0),
                            "lastrowid": lrid,
                            "duration_ms": round((time.perf_counter() - t0) * 1000.0, 3),
                        })
                except pymysql.MySQLError as exc:
                    op_results.append({
                        "op_id": op.get("op_id", tid),
                        "template_id": tid,
                        "operation_type": op_type,
                        "status": "ERROR",
                        "error": f"{type(exc).__name__}: {exc}",
                        "duration_ms": round((time.perf_counter() - t0) * 1000.0, 3),
                    })

        # Reset session timestamp before reading full state hashes
        if deterministic_epoch is not None or any("deterministic_epoch" in o for o in operations):
            with conn.cursor() as cur:
                cur.execute("SET TIMESTAMP = DEFAULT")

        table_digests: dict[str, dict[str, Any]] = {}
        tbl_list = capture_tables if capture_tables is not None else sorted(catalog["tables"].keys())
        mod = 1 << 256
        for tbl in tbl_list:
            tinfo = catalog["tables"][tbl]
            select_cols = []
            col_names = []
            for c in tinfo["columns"]:
                cname = c["name"]
                col_names.append(cname)
                if c["data_type"] == "geometry":
                    select_cols.append(f"ST_SRID(`{cname}`) AS `__geom_srid_{cname}`, ST_AsWKB(`{cname}`) AS `__geom_wkb_{cname}`")
                else:
                    select_cols.append(f"`{cname}`")
            acc = 0
            cnt = 0
            with conn.cursor(pymysql.cursors.SSCursor) as cur:
                cur.execute(f"SELECT {', '.join(select_cols)} FROM `{tbl}`")
                r_cols = [d[0] for d in (cur.description or ())]
                while True:
                    batch = cur.fetchmany(2000)
                    if not batch:
                        break
                    for tup in batch:
                        raw_map = {r_cols[i]: tup[i] for i in range(len(r_cols))}
                        clean_row: dict[str, Any] = {}
                        for c in tinfo["columns"]:
                            cn = c["name"]
                            if c["data_type"] == "geometry":
                                wkb = raw_map.get(f"__geom_wkb_{cn}")
                                srid = raw_map.get(f"__geom_srid_{cn}")
                                clean_row[cn] = None if wkb is None else {"__sql_type__": "geometry", "srid": int(srid or 0), "wkb": bytes(wkb)}
                            else:
                                clean_row[cn] = raw_map.get(cn)
                        h_int = int(hash_reconstructed_sql_row(tinfo, clean_row), 16)
                        acc = (acc + h_int) % mod
                        cnt += 1
            table_digests[tbl] = {"rows": cnt, "sha256_mod256": f"{acc:064x}"}
    finally:
        conn.close()

    return {
        "canonical_db": canonical_db,
        "experimental_db": exp_db,
        "op_results": op_results,
        "table_digests": table_digests,
    }
