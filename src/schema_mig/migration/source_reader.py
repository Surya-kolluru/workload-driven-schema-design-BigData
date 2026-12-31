"""Canonical MySQL 8.4 source protection, read-only extraction & row-digest hashing."""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import sqlite3
import time
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pymysql
import pymysql.cursors

from schema_mig.bson_feasibility.document_builder import (
    _col_select_exprs,
    row_dict_to_bson_doc,
    stream_collection_documents,
)
from schema_mig.datasets.db import (
    ALLOWED_DATABASES,
    PROJECT_ROOT,
    connect_readonly,
    load_mysql_credentials,
)
from schema_mig.schema.models import CollectionSpec, SchemaMappingPlan

CAT_DIR = PROJECT_ROOT / "artifacts" / "datasets" / "catalogs"
SNAP_VER = PROJECT_ROOT / "artifacts" / "workloads" / "snapshot_verification.json"


def _canonical_pk_sig(table_name: str, row: dict[str, Any], pk_cols: list[str]) -> str:
    tn = table_name.lower()
    if len(pk_cols) == 1:
        v = row[pk_cols[0]]
        return f"{tn}({type(v).__name__}:{v!r})"
    parts = ",".join(f"{type(row[c]).__name__}:{row[c]!r}" for c in pk_cols)
    return f"{tn}[{parts}]"


def _canonical_logical_val(val: Any, sql_dtype: str) -> str:
    """Canonical type-safe string representation matching both PyMySQL and bson_value_to_logical_sql."""
    if val is None:
        return "NULL"
    dtype = sql_dtype.lower().strip()
    if dtype == "decimal":
        return f"dec:{val!s}"
    if dtype in ("double", "float"):
        return f"flt:{float(val):.15g}"
    if dtype == "date":
        return f"date:{val.isoformat() if hasattr(val, 'isoformat') else val}"
    if dtype in ("datetime", "timestamp"):
        if isinstance(val, dt.datetime):
            aware = val.replace(tzinfo=dt.UTC) if val.tzinfo is None else val.astimezone(dt.UTC)
            return f"ts:{aware.isoformat()}"
        return f"ts:{val}"
    if dtype == "set":
        lst = sorted(str(x) for x in val) if isinstance(val, (list, set, tuple)) else (sorted(str(val).split(",")) if val else [])
        return f"set:{lst!r}"
    if dtype in ("blob", "tinyblob", "mediumblob", "longblob", "binary", "varbinary"):
        return f"bytes:{bytes(val).hex()}"
    return f"{type(val).__name__}:{val!r}"


def _canonical_row_content_sha256(row: dict[str, Any], tinfo: dict[str, Any]) -> str:
    """Length-prefixed typed canonical SHA-256 over every column value of a SQL row."""
    h = hashlib.sha256()
    for c in tinfo.get("columns", []):
        cn = c["name"]
        dt_str = c["data_type"].lower()
        if dt_str == "geometry":
            raw_v = row.get(cn)
            val_repr = repr((int(row.get(f"__srid_{cn}", 0) or 0), bytes(raw_v) if raw_v is not None else None))
        else:
            val_repr = _canonical_logical_val(row.get(cn), dt_str)
        part = f"{cn}:{dt_str}={val_repr}".encode()
        h.update(len(part).to_bytes(4, "big") + part)
    return h.hexdigest()


def verify_readonly_grants_and_general_log(dataset: str) -> dict[str, Any]:
    """Verify `catalog_ro` has SELECT/SHOW VIEW only (no DML/DDL) & `general_log` is OFF."""
    if dataset not in ALLOWED_DATABASES:
        raise ValueError(f"CANONICAL_SCOPE_VIOLATION: '{dataset}' is not in {sorted(ALLOWED_DATABASES)}")
    creds = load_mysql_credentials()
    ro_user = creds.get("catalog_ro_user", "catalog_ro")
    conn = connect_readonly(dataset, creds)
    try:
        with conn.cursor() as cur:
            cur.execute("SHOW GRANTS FOR CURRENT_USER()")
            grants = [str(r[0]) for r in cur.fetchall()]
            cur.execute("SHOW VARIABLES LIKE 'general_log'")
            glog_row = cur.fetchone()
            glog_val = str(glog_row[1]).upper() if glog_row else "UNKNOWN"
            cur.execute("SHOW VARIABLES LIKE 'version'")
            ver_row = cur.fetchone()
            mysql_ver = str(ver_row[1]) if ver_row else "UNKNOWN"
    finally:
        conn.close()

    forbidden = ("INSERT", "UPDATE", "DELETE", "DROP", "ALTER", "CREATE", "ALL PRIVILEGES")
    unsafe_grants = [
        g for g in grants
        if not g.upper().startswith("GRANT USAGE ") and any(f in g.upper() for f in forbidden)
    ]
    if unsafe_grants:
        raise PermissionError(f"UNSAFE_SOURCE_GRANTS for {ro_user}: {unsafe_grants}")
    if glog_val != "OFF":
        raise RuntimeError(f"GENERAL_LOG_NOT_OFF: MySQL general_log={glog_val} during migration!")
    return {
        "dataset": dataset,
        "ro_user": ro_user,
        "mysql_version": mysql_ver,
        "general_log": glog_val,
        "grants": grants,
        "readonly_enforced": True,
    }


def compute_canonical_multiset_sha256(dataset: str, batch_size: int = 5000) -> dict[str, Any]:
    """Stream-compute exact multiset SHA-256 (mod 2^256 sum) matching Phase 2/3 snapshot verification."""
    cat = json.loads((CAT_DIR / f"{dataset}.json").read_text(encoding="utf-8"))
    snap = json.loads(SNAP_VER.read_text(encoding="utf-8"))["datasets"][dataset]
    conn = connect_readonly(dataset)
    try:
        total_rows = 0
        table_hashes: dict[str, dict[str, Any]] = {}
        overall_acc = 0
        mod = 1 << 256
        for tname in sorted(cat["tables"]):
            tinfo = cat["tables"][tname]
            exprs, cols_meta = _col_select_exprs(tinfo)
            sql = f"SELECT {', '.join(exprs)} FROM `{dataset}`.`{tname}`"
            t_acc = 0
            t_cnt = 0
            with conn.cursor(pymysql.cursors.SSCursor) as cur:
                cur.execute(sql)
                while True:
                    rows = cur.fetchmany(batch_size)
                    if not rows:
                        break
                    for row in rows:
                        t_cnt += 1
                        total_rows += 1
                        # Reconstruct exact Phase 2 canonical row serialization: table + columns
                        h = hashlib.sha256()
                        t_b = tname.encode("utf-8")
                        h.update(len(t_b).to_bytes(4, "big") + t_b)
                        # Match exact col order from _col_select_exprs
                        idx = 0
                        for cn, dt_str in cols_meta:
                            val = row[idx]
                            idx += 1
                            srid = 0
                            if dt_str == "geometry":
                                srid = int(row[idx] or 0)
                                idx += 1
                                v_str = f"geom:{srid}:{bytes(val).hex() if val is not None else 'NULL'}"
                            elif val is None:
                                v_str = "NULL"
                            elif isinstance(val, bytes):
                                v_str = "bytes:" + val.hex()
                            else:
                                v_str = f"{type(val).__name__}:{val}"
                            part = f"{cn}={v_str}".encode()
                            h.update(len(part).to_bytes(4, "big") + part)
                        d_int = int.from_bytes(h.digest(), "big")
                        t_acc = (t_acc + d_int) % mod
                        overall_acc = (overall_acc + d_int) % mod
            table_hashes[tname] = {"rows": t_cnt, "sha256_mod256": f"{t_acc:064x}"}
        return {
            "dataset": dataset,
            "expected_snapshot_sha256": snap["pre_canonical_sha256"],
            "expected_total_rows": int(snap["canonical_total_rows"]),
            "observed_total_rows": total_rows,
            "table_multiset_hashes": table_hashes,
            "overall_multiset_sha256": f"{overall_acc:064x}",
            "rows_match": (total_rows == int(snap["canonical_total_rows"])),
        }
    finally:
        conn.close()


def build_source_digest_sqlite(dataset: str, out_sqlite: Path, batch_size: int = 2000) -> dict[str, Any]:
    """Extract independent canonical `(table, pk_sig, row_content_sha256)` SQLite digest DB for post-Mongo verification."""
    cat = json.loads((CAT_DIR / f"{dataset}.json").read_text(encoding="utf-8"))
    out_sqlite.parent.mkdir(parents=True, exist_ok=True)
    tmp_db = out_sqlite.with_suffix(".tmp.sqlite")
    if tmp_db.exists():
        tmp_db.unlink()

    scon = sqlite3.connect(str(tmp_db))
    scon.execute("PRAGMA journal_mode=OFF")
    scon.execute("PRAGMA synchronous=OFF")
    scon.execute(
        "CREATE TABLE row_digests (tbl TEXT NOT NULL, pk_sig TEXT NOT NULL, row_sha256 TEXT NOT NULL, PRIMARY KEY (tbl, pk_sig))"
    )
    mcon = connect_readonly(dataset)
    t0 = time.perf_counter()
    tot_rows = 0
    tbl_counts: dict[str, int] = {}
    try:
        for tname in sorted(cat["tables"]):
            tinfo = cat["tables"][tname]
            pk_cols = list(tinfo.get("primary_key", []))
            exprs, _ = _col_select_exprs(tinfo)
            ord_sql = f" ORDER BY {', '.join(f'`{c}`' for c in pk_cols)}" if pk_cols else ""
            sql = f"SELECT {', '.join(exprs)} FROM `{dataset}`.`{tname}`{ord_sql}"
            cnt = 0
            with mcon.cursor(pymysql.cursors.SSDictCursor) as cur:
                cur.execute(sql)
                while True:
                    batch = cur.fetchmany(batch_size)
                    if not batch:
                        break
                    recs = []
                    for r in batch:
                        cnt += 1
                        tot_rows += 1
                        recs.append((tname.lower(), _canonical_pk_sig(tname, r, pk_cols), _canonical_row_content_sha256(r, tinfo)))
                    scon.executemany("INSERT INTO row_digests (tbl, pk_sig, row_sha256) VALUES (?, ?, ?)", recs)
            scon.commit()
            tbl_counts[tname.lower()] = cnt
    finally:
        mcon.close()
        scon.close()

    if out_sqlite.exists():
        out_sqlite.unlink()
    tmp_db.replace(out_sqlite)
    return {
        "dataset": dataset,
        "sqlite_path": str(out_sqlite),
        "total_rows": tot_rows,
        "table_counts": tbl_counts,
        "elapsed_seconds": round(time.perf_counter() - t0, 3),
    }


def extract_collection_stream(
    dataset: str,
    catalog: dict[str, Any],
    plan: SchemaMappingPlan,
    col_spec: CollectionSpec,
    *,
    batch_size: int = 500,
) -> Iterator[tuple[dict[str, Any], int]]:
    """Bounded consistent-snapshot extraction + shared Phase 5 document construction."""
    conn_r = connect_readonly(dataset)
    conn_a = connect_readonly(dataset)
    try:
        with conn_r.cursor() as cr, conn_a.cursor() as ca:
            cr.execute("SET SESSION TRANSACTION ISOLATION LEVEL REPEATABLE READ")
            cr.execute("START TRANSACTION WITH CONSISTENT SNAPSHOT")
            ca.execute("SET SESSION TRANSACTION ISOLATION LEVEL REPEATABLE READ")
            ca.execute("START TRANSACTION WITH CONSISTENT SNAPSHOT")
        yield from stream_collection_documents(
            conn_r, conn_a, dataset, catalog, plan, col_spec, batch_size=batch_size
        )
    finally:
        conn_r.close()
        conn_a.close()


def hash_reconstructed_sql_row(tinfo: dict[str, Any], logical_vals: dict[str, Any]) -> str:
    """Compute identical typed canonical SHA-256 on reconstructed MongoDB fields for Section 20 diffing."""
    h = hashlib.sha256()
    for c in tinfo.get("columns", []):
        cn = c["name"]
        dt_str = c["data_type"].lower()
        val = logical_vals.get(cn)
        if dt_str == "geometry" and isinstance(val, dict):
            val_repr = repr((int(val["srid"]), bytes(val["wkb"])))
        elif dt_str == "geometry" and val is None:
            val_repr = repr((0, None))
        else:
            val_repr = _canonical_logical_val(val, dt_str)
        part = f"{cn}:{dt_str}={val_repr}".encode()
        h.update(len(part).to_bytes(4, "big") + part)
    return h.hexdigest()


__all__ = [
    "build_source_digest_sqlite",
    "compute_canonical_multiset_sha256",
    "extract_collection_stream",
    "hash_reconstructed_sql_row",
    "row_dict_to_bson_doc",
    "verify_readonly_grants_and_general_log",
]
