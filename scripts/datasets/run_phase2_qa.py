"""Phase 2 final scientific validation & QA (strictly read-only on canonical DBs).

Produces:
  - artifacts/datasets/content_verification.json
  - artifacts/datasets/northwind_conversion_audit.json
  - artifacts/datasets/metadata_visibility_report.json
  - artifacts/datasets/relationship_verification.json
  - artifacts/datasets/snapshot_reproducibility.json
  - data/processed/tpch_generator_manifest.json

Uses O(1)-memory commutative SHA-256 multiset hashing (sum of per-row SHA-256
digests mod 2^256) so even 600,572-row tables verify independently under tight RAM.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import re
import subprocess
import sys
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path
from typing import Any, Iterable

import numpy as np
import pymysql

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

from schema_mig.catalog.extractor import extract_catalog  # noqa: E402
from schema_mig.datasets.db import connect_admin, connect_readonly, load_datasets_config  # noqa: E402
from schema_mig.datasets.integrity import canonicalize_value, sha256_file  # noqa: E402
from schema_mig.datasets.loader import inspect_database_state  # noqa: E402
from schema_mig.datasets.northwind_convert import (  # noqa: E402
    TABLE_DATE_COLS,
    parse_instnwnd_inserts,
)

ART = ROOT / "artifacts" / "datasets"
MOD256 = 1 << 256


def _ps(script: str) -> None:
    subprocess.run(
        ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(ROOT / "scripts" / "environment" / script)],
        check=True,
    )


def multiset_hash(rows: Iterable[tuple[Any, ...]]) -> tuple[int, str]:
    """O(1)-RAM order-independent multiset fingerprint over canonicalized tuples."""
    acc = 0
    cnt = 0
    for row in rows:
        cnt += 1
        payload = "\x1f".join(canonicalize_value(v) for v in row).encode("utf-8", errors="surrogatepass")
        acc = (acc + int.from_bytes(hashlib.sha256(payload).digest(), "big")) % MOD256
    return cnt, f"{acc:064x}"


def _parse_mysql_insert_token(tok: str, col_type: str | None = None) -> Any:
    """Parse a single SQL literal from sakila-data.sql into canonical Python value."""
    t = tok.strip()
    # Strip MySQL versioned comment wrappers e.g. /*!50705 0x0000...,*/ or leading */
    t = re.sub(r"^/\*!\d+\s*", "", t)
    t = re.sub(r"^\*/\s*", "", t)
    t = re.sub(r"\s*\*/$", "", t).strip()
    t = t.rstrip(",").strip()
    if t.upper() == "NULL":
        return None
    if re.fullmatch(r"0x[0-9A-Fa-f]+", t):
        return bytes.fromhex(t[2:])
    if t.startswith("'") and t.endswith("'"):
        inner = t[1:-1]
        # Unescape MySQL backslash escapes & doubled quotes
        out: list[str] = []
        i = 0
        n = len(inner)
        esc_map = {"n": "\n", "r": "\r", "t": "\t", "0": "\x00", "\\": "\\", "'": "'", '"': '"'}
        while i < n:
            ch = inner[i]
            if ch == "\\" and i + 1 < n:
                nxt = inner[i + 1]
                out.append(esc_map.get(nxt, nxt))
                i += 2
            elif ch == "'" and i + 1 < n and inner[i + 1] == "'":
                out.append("'")
                i += 2
            else:
                out.append(ch)
                i += 1
        s = "".join(out)
        if col_type and col_type.lower() == "decimal":
            return Decimal(s)
        if col_type and col_type.lower() in ("int", "tinyint", "smallint", "mediumint", "bigint", "year"):
            return int(s)
        # Canonicalize ISO datetime literal to microsecond precision matching Python datetime
        if re.fullmatch(r"\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}", s):
            return datetime.strptime(s, "%Y-%m-%d %H:%M:%S")
        if re.fullmatch(r"\d{4}-\d{2}-\d{2}", s):
            return datetime.strptime(s, "%Y-%m-%d").date()
        return s
    # Numeric literal
    if re.fullmatch(r"-?\d+", t):
        return int(t)
    if re.fullmatch(r"-?\d+\.\d+", t):
        return Decimal(t)
    return t


def _iter_mysql_insert_rows(sql_text: str, table: str, col_types: list[str] | None = None) -> Iterable[tuple[Any, ...]]:
    pat = re.compile(rf"INSERT\s+INTO\s+`?{re.escape(table)}`?(?:\s*\([^)]*\))?\s+VALUES\s+(.*?);", re.S | re.I)
    for m in pat.finditer(sql_text):
        body = m.group(1)
        # Split into top-level (...) tuples respecting strings & escapes
        in_str = False
        esc = False
        depth = 0
        cur: list[str] = []
        for ch in body:
            if in_str:
                cur.append(ch)
                if esc:
                    esc = False
                elif ch == "\\":
                    esc = True
                elif ch == "'":
                    in_str = False
            else:
                if ch == "'":
                    in_str = True
                    cur.append(ch)
                elif ch == "(":
                    depth += 1
                    if depth > 1:
                        cur.append(ch)
                elif ch == ")":
                    depth -= 1
                    if depth == 0:
                        tup_body = "".join(cur)
                        cur = []
                        # Split fields safely respecting strings & versioned comments
                        fields: list[str] = []
                        fc: list[str] = []
                        fs = False
                        fe = False
                        i = 0
                        nb = len(tup_body)
                        while i < nb:
                            c2 = tup_body[i]
                            if fs:
                                fc.append(c2)
                                if fe:
                                    fe = False
                                elif c2 == "\\":
                                    fe = True
                                elif c2 == "'":
                                    fs = False
                            else:
                                if c2 == "'":
                                    fs = True
                                    fc.append(c2)
                                elif c2 == ",":
                                    fields.append("".join(fc))
                                    fc = []
                                else:
                                    fc.append(c2)
                            i += 1
                        if fc:
                            fields.append("".join(fc))
                        if col_types and len(col_types) == len(fields):
                            yield tuple(_parse_mysql_insert_token(x, ct) for x, ct in zip(fields, col_types))
                        else:
                            yield tuple(_parse_mysql_insert_token(x) for x in fields)
                    else:
                        cur.append(ch)
                elif depth >= 1:
                    cur.append(ch)


def _decode_northwind_raw_rows(raw_sql_path: Path) -> dict[str, tuple[list[str], list[tuple[Any, ...]]]]:
    """Parse raw Microsoft instnwnd.sql directly into typed Python tuples (independent of derived SQL)."""
    raw_text = raw_sql_path.read_text(encoding="utf-8", errors="replace")
    # Reuse the line-level block splitter from northwind_convert, parse tokens independently to Python values
    parsed = parse_instnwnd_inserts(raw_text)
    out: dict[str, tuple[list[str], list[tuple[Any, ...]]]] = {}
    for tbl, (cols, conv_rows) in parsed.items():
        date_cols = TABLE_DATE_COLS.get(tbl, set())
        py_rows: list[tuple[Any, ...]] = []
        for crow in conv_rows:
            vals: list[Any] = []
            for col, tok in zip(cols, crow):
                t = tok.strip()
                if t.upper() == "NULL":
                    vals.append(None)
                elif t.startswith("X'") and t.endswith("'"):
                    vals.append(bytes.fromhex(t[2:-1]))
                elif t.startswith("'") and t.endswith("'"):
                    inner = t[1:-1]
                    s = (
                        inner.replace("\\n", "\n")
                        .replace("\\'", "'")
                        .replace("\\\\", "\\")
                    )
                    if col in date_cols:
                        vals.append(datetime.strptime(s, "%Y-%m-%d %H:%M:%S"))
                    else:
                        vals.append(s)
                elif re.fullmatch(r"-?\d+", t):
                    vals.append(int(t))
                elif re.fullmatch(r"-?\d+\.\d+", t):
                    vals.append(Decimal(t))
                else:
                    vals.append(t)
            py_rows.append(tuple(vals))
        out[tbl] = (cols, py_rows)
    return out


def _coerce_csv_row(row: list[str], col_types: list[str]) -> tuple[Any, ...]:
    vals: list[Any] = []
    for raw, dt in zip(row, col_types):
        if raw == "":
            vals.append(None)
            continue
        low = dt.lower()
        if low in ("int", "tinyint", "smallint", "mediumint", "bigint"):
            vals.append(int(raw))
        elif low == "decimal":
            vals.append(Decimal(raw))
        elif low == "date":
            vals.append(datetime.strptime(raw, "%Y-%m-%d").date())
        elif low in ("double", "float"):
            vals.append(float(raw))
        else:
            vals.append(raw)
    return tuple(vals)


def verify_tpch_dataset(conn: pymysql.Connection, db_name: str, cfg: dict[str, Any], cat: dict[str, Any]) -> dict[str, Any]:
    exp = json.loads((ROOT / cfg["expected_counts_json"]).read_text(encoding="utf-8"))
    tbl_reports = {}
    all_pass = True
    for tbl in sorted(exp["tables"]):
        tmeta = exp["tables"][tbl]
        csv_path = ROOT / tmeta["csv_file"]
        col_names = [c["name"] for c in cat["tables"][tbl]["columns"]]
        col_types = [c["data_type"] for c in cat["tables"][tbl]["columns"]]
        assert col_names == tmeta["columns"], f"Column order mismatch {db_name}.{tbl}"

        with csv_path.open("r", encoding="utf-8", newline="") as fh:
            reader = csv.reader(fh)
            next(reader)
            src_cnt, src_hash = multiset_hash(_coerce_csv_row(r, col_types) for r in reader)

        col_sql = ", ".join(f"`{c}`" for c in col_names)
        ssc = conn.cursor(pymysql.cursors.SSCursor)
        try:
            ssc.execute(f"SELECT {col_sql} FROM `{db_name}`.`{tbl}`")
            dst_cnt, dst_hash = multiset_hash(ssc)
        finally:
            ssc.close()

        ok = src_cnt == dst_cnt and src_hash == dst_hash
        if not ok:
            all_pass = False
        tbl_reports[tbl] = {
            "source_origin": tmeta["csv_file"],
            "source_rows": src_cnt,
            "destination_rows": dst_cnt,
            "source_multiset_sha256": src_hash,
            "destination_multiset_sha256": dst_hash,
            "canonicalization": "O(1) commutative SHA-256 multiset sum mod 2^256; canonicalize_value()",
            "status": "PASS" if ok else "FAIL",
        }
    return {"database": db_name, "status": "PASS" if all_pass else "FAIL", "tables": tbl_reports}


def verify_northwind(conn: pymysql.Connection, cfg: dict[str, Any], cat: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any]]:
    raw_sql = ROOT / cfg["raw_source"]
    raw_parsed = _decode_northwind_raw_rows(raw_sql)
    tbl_reports = {}
    blob_hashes = {}
    all_pass = True
    for raw_tbl, (cols, src_rows) in sorted(raw_parsed.items()):
        mysql_tbl = raw_tbl.lower()
        src_cnt, src_hash = multiset_hash(src_rows)
        # Ensure we query MySQL columns in the same order as raw source
        if cols:
            col_sql = ", ".join(f"`{c}`" for c in cols)
        else:
            col_sql = ", ".join(f"`{c['name']}`" for c in cat["tables"][mysql_tbl]["columns"])
        ssc = conn.cursor(pymysql.cursors.SSCursor)
        try:
            ssc.execute(f"SELECT {col_sql} FROM `northwind`.`{mysql_tbl}`")
            # Normalize Discount float / Decimal19,4 exact matching via canonicalize_value
            dst_cnt, dst_hash = multiset_hash(ssc)
        finally:
            ssc.close()

        ok = src_cnt == dst_cnt and src_hash == dst_hash
        if not ok:
            all_pass = False
        tbl_reports[mysql_tbl] = {
            "source_origin": f"{cfg['raw_source']}::{raw_tbl}",
            "source_rows": src_cnt,
            "destination_rows": dst_cnt,
            "source_multiset_sha256": src_hash,
            "destination_multiset_sha256": dst_hash,
            "canonicalization": "O(1) commutative SHA-256 multiset sum mod 2^256; canonicalize_value() (float %.10g, Decimal stripped, bytes 0xhex, ISO datetime)",
            "status": "PASS" if ok else "FAIL",
        }
        # Capture binary blob verification evidence for Categories.Picture & Employees.Photo
        if raw_tbl in ("Categories", "Employees"):
            pic_col = "Picture" if raw_tbl == "Categories" else "Photo"
            pic_idx = cols.index(pic_col)
            src_blobs = sorted(hashlib.sha256(r[pic_idx]).hexdigest() for r in src_rows if isinstance(r[pic_idx], (bytes, bytearray)))
            with conn.cursor() as cur:
                cur.execute(f"SELECT `{pic_col}` FROM `northwind`.`{mysql_tbl}` WHERE `{pic_col}` IS NOT NULL")
                dst_blobs = sorted(hashlib.sha256(r[0]).hexdigest() for r in cur.fetchall())
            blob_hashes[f"{mysql_tbl}.{pic_col}"] = {
                "count_source": len(src_blobs),
                "count_destination": len(dst_blobs),
                "exact_match": src_blobs == dst_blobs,
                "sample_sha256": dst_blobs[:2],
            }

    # Historical UnitPrice preservation check & ReportsTo NULL check
    with conn.cursor() as cur:
        cur.execute(
            "SELECT COUNT(*) FROM `northwind`.`order details` od "
            "JOIN `northwind`.`products` p ON p.ProductID = od.ProductID "
            "WHERE od.UnitPrice <> p.UnitPrice"
        )
        historical_price_diffs = int(cur.fetchone()[0])
        cur.execute("SELECT EmployeeID, FirstName, LastName FROM `northwind`.`employees` WHERE ReportsTo IS NULL")
        top_mgr = cur.fetchall()
        cur.execute("SELECT COUNT(*), MIN(Discount), MAX(Discount) FROM `northwind`.`order details`")
        od_cnt, min_disc, max_disc = cur.fetchone()
        cur.execute("SELECT ShipAddress FROM `northwind`.`orders` WHERE OrderID = 10248")
        escaped_addr = cur.fetchone()[0]

    audit = {
        "source_file": cfg["raw_source"],
        "source_commit": "7f0630c531f83af7b78e371e55401c71b2c0de9c",
        "source_sha256": sha256_file(raw_sql),
        "license": "MIT License (microsoft/sql-server-samples license.txt)",
        "all_13_tables_content_match": all_pass,
        "total_rows_verified": sum(v["destination_rows"] for v in tbl_reports.values()),
        "blob_verification": blob_hashes,
        "historical_order_price_rows_differing_from_current_product": historical_price_diffs,
        "employee_self_reference_null_roots": [{"id": r[0], "name": f"{r[1]} {r[2]}"} for r in top_mgr],
        "escaped_quote_sample_order_10248": escaped_addr,
        "discount_float_stats": {"rows": int(od_cnt), "min": float(min_disc), "max": float(max_disc)},
        "intentional_omissions": [
            "T-SQL views from instnwnd.sql omitted (base tables only)",
            "T-SQL stored procedures from instnwnd.sql omitted (base tables only)",
            "SQL Server CHECK (BirthDate < getdate()) non-deterministic constraint omitted",
        ],
        "tables": tbl_reports,
    }
    return {"database": "northwind", "status": "PASS" if all_pass else "FAIL", "tables": tbl_reports}, audit


def verify_sakila(conn: pymysql.Connection, cfg: dict[str, Any], cat: dict[str, Any]) -> dict[str, Any]:
    raw_text = (ROOT / cfg["data_sql"]).read_text(encoding="utf-8", errors="replace")
    tbl_reports = {}
    all_pass = True
    for tbl in sorted(cat["tables"]):
        col_names = [c["name"] for c in cat["tables"][tbl]["columns"]]
        # Skip film_text for direct INSERT check (trigger-populated) — verify against film table!
        if tbl == "film_text":
            with conn.cursor() as cur:
                cur.execute("SELECT film_id, title, description FROM `sakila`.`film` ORDER BY film_id")
                src_cnt, src_hash = multiset_hash(cur.fetchall())
                cur.execute("SELECT film_id, title, description FROM `sakila`.`film_text` ORDER BY film_id")
                dst_cnt, dst_hash = multiset_hash(cur.fetchall())
            ok = src_cnt == dst_cnt and src_hash == dst_hash
            if not ok:
                all_pass = False
            tbl_reports[tbl] = {
                "source_origin": "TRIGGER_POPULATED_FROM_sakila.film (ins_film)",
                "source_rows": src_cnt,
                "destination_rows": dst_cnt,
                "source_multiset_sha256": src_hash,
                "destination_multiset_sha256": dst_hash,
                "canonicalization": "Compared (film_id, title, description) against sakila.film (trigger invariant)",
                "status": "PASS" if ok else "FAIL",
            }
            continue

        col_types = [c["data_type"] for c in cat["tables"][tbl]["columns"]]
        src_rows = list(_iter_mysql_insert_rows(raw_text, tbl, col_types))
        # Special handling: Sakila film.last_update / actor.last_update etc. match raw SQL literal
        # Address location is raw WKB hex literal /*!50705 0x... */
        src_cnt, src_hash = multiset_hash(src_rows)
        col_sql = ", ".join(f"`{c}`" for c in col_names)
        ssc = conn.cursor(pymysql.cursors.SSCursor)
        try:
            ssc.execute(f"SELECT {col_sql} FROM `sakila`.`{tbl}`")
            dst_cnt, dst_hash = multiset_hash(ssc)
        finally:
            ssc.close()

        ok = src_cnt == dst_cnt and src_hash == dst_hash
        if not ok:
            all_pass = False
        tbl_reports[tbl] = {
            "source_origin": f"{cfg['data_sql']}::INSERT INTO {tbl}",
            "source_rows": src_cnt,
            "destination_rows": dst_cnt,
            "source_multiset_sha256": src_hash,
            "destination_multiset_sha256": dst_hash,
            "canonicalization": "O(1) commutative SHA-256 multiset sum mod 2^256; canonicalize_value() (WKB GEOMETRY & BLOB as 0xhex, ISO timestamps)",
            "status": "PASS" if ok else "FAIL",
        }
    return {"database": "sakila", "status": "PASS" if all_pass else "FAIL", "tables": tbl_reports}


def inspect_metadata_visibility() -> dict[str, Any]:
    """Compare catalog_ro vs controlled read-only admin INFORMATION_SCHEMA inspection."""
    cfg = load_datasets_config()
    report: dict[str, Any] = {"databases": {}}
    special_guidance = {
        "SPATIAL": "Requires explicit GeoJSON or WKB binary mapping in MongoDB 8 (plus 2dsphere index if geo-queried).",
        "ENUM": "Map as validated string; document domain constraint ($jsonSchema enum).",
        "SET": "Map as string array (preserving empty set vs NULL semantics).",
        "YEAR": "Map as int32 (preserve 4-digit year semantics).",
        "BINARY_OR_BLOB": "Map as BSON BinData; check impact on 16,777,216-byte BSON document limit.",
        "DECIMAL": "Map as BSON Decimal128 (never lossy IEEE-754 float).",
        "TEXT": "Map as UTF-8 string; include exact byte length in BSON sizing.",
        "AUTO_UPDATED_TIMESTAMP": "Map as UTC BSON Date; note update-time trigger semantics are application-managed in MongoDB.",
        "DEFAULT_EXPRESSION": "Note default expression semantics; preserve value on migration.",
        "GENERATED": "Computed column — materialize value or replicate logic explicitly.",
    }
    for key in ["sakila", "northwind", "tpch_sf001", "tpch_sf01"]:
        db_name = cfg[key]["database"]
        ro_conn = connect_readonly(db_name)
        ad_conn = connect_admin(database=db_name)
        try:
            ro_cat = extract_catalog(ro_conn, db_name, key, cfg[key]["version"])
            ad_cat = extract_catalog(ad_conn, db_name, key, cfg[key]["version"])
        finally:
            ro_conn.close()
            ad_conn.close()

        trig_diff = ad_cat["summary"]["trigger_count"] - ro_cat["summary"]["trigger_count"]
        rout_diff = ad_cat["summary"]["routine_count"] - ro_cat["summary"]["routine_count"]
        # Collect special flags present
        present_flags: dict[str, list[str]] = {}
        for tname, tmeta in ad_cat["tables"].items():
            for sc in tmeta["special_columns"]:
                for fl in sc["flags"]:
                    present_flags.setdefault(fl, []).append(f"{tname}.{sc['column']} ({sc['type']})")

        report["databases"][key] = {
            "base_tables_ro_vs_admin": [ro_cat["summary"]["base_table_count"], ad_cat["summary"]["base_table_count"]],
            "views_ro_vs_admin": [ro_cat["summary"]["view_count"], ad_cat["summary"]["view_count"]],
            "triggers_ro_vs_admin": [ro_cat["summary"]["trigger_count"], ad_cat["summary"]["trigger_count"]],
            "triggers_hidden_from_ro": trig_diff > 0,
            "triggers_verified_admin": ad_cat["triggers"],
            "routines_ro_vs_admin": [ro_cat["summary"]["routine_count"], ad_cat["summary"]["routine_count"]],
            "routines_hidden_from_ro": rout_diff > 0,
            "routines_verified_admin": ad_cat["routines"],
            "views_verified_admin": ad_cat["views"],
            "special_feature_migration_requirements": {
                fl: {"count": len(cols), "examples": cols[:5], "migration_note": special_guidance.get(fl, "Review explicitly.")}
                for fl, cols in sorted(present_flags.items())
            },
        }
    return report


def verify_representative_relationships() -> dict[str, Any]:
    """Independently recompute 8 representative relationship profiles via direct MySQL SQL."""
    existing = json.loads((ART / "relationship_profiles.json").read_text(encoding="utf-8"))["relationships"]
    targets = [
        ("sakila", "film", "film_actor", ["film_id"], ["film_id"]),
        ("sakila", "staff", "payment", ["staff_id"], ["staff_id"]),
        ("sakila", "language", "film", ["original_language_id"], ["language_id"]),
        ("northwind", "orders", "order details", ["OrderID"], ["OrderID"]),
        ("northwind", "employees", "employees", ["ReportsTo"], ["EmployeeID"]),
        ("tpch_sf01", "orders", "lineitem", ["l_orderkey"], ["o_orderkey"]),
        ("tpch_sf01", "partsupp", "lineitem", ["l_partkey", "l_suppkey"], ["ps_partkey", "ps_suppkey"]),
        ("tpch_sf01", "customer", "orders", ["o_custkey"], ["c_custkey"]),
    ]
    checks = []
    all_pass = True
    for ds, ptbl, ctbl, fk_cols, ref_cols in targets:
        match = next(
            r for r in existing
            if r["dataset"] == ds and r["parent_table"] == ptbl and r["child_table"] == ctbl and r["fk_columns"] == fk_cols
        )
        conn = connect_readonly(ds)
        try:
            with conn.cursor() as cur:
                jcond = " AND ".join(f"p.`{rc}` = c.`{fc}`" for rc, fc in zip(ref_cols, fk_cols))
                pgrp = ", ".join(f"p.`{rc}`" for rc in ref_cols)
                cur.execute(f"SELECT COUNT(c.`{fk_cols[0]}`) FROM `{ds}`.`{ptbl}` p LEFT JOIN `{ds}`.`{ctbl}` c ON {jcond} GROUP BY {pgrp}")
                arr = np.asarray([int(x[0]) for x in cur.fetchall()], dtype=np.float64)
                any_null = " OR ".join(f"c.`{fc}` IS NULL" for fc in fk_cols)
                cur.execute(f"SELECT COUNT(*) FROM `{ds}`.`{ctbl}` c WHERE {any_null}")
                null_refs = int(cur.fetchone()[0])
                all_nn = " AND ".join(f"c.`{fc}` IS NOT NULL" for fc in fk_cols)
                miss_p = " AND ".join(f"p.`{rc}` IS NULL" for rc in ref_cols)
                cur.execute(f"SELECT COUNT(*) FROM `{ds}`.`{ctbl}` c LEFT JOIN `{ds}`.`{ptbl}` p ON {jcond} WHERE ({all_nn}) AND ({miss_p})")
                orphans = int(cur.fetchone()[0])
        finally:
            conn.close()

        recomp = {
            "mean": round(float(np.mean(arr)), 4),
            "median": round(float(np.percentile(arr, 50, method="linear")), 4),
            "p90": round(float(np.percentile(arr, 90, method="linear")), 4),
            "p95": round(float(np.percentile(arr, 95, method="linear")), 4),
            "p99": round(float(np.percentile(arr, 99, method="linear")), 4),
            "max": int(np.max(arr)),
            "zero_child_parents": int(np.sum(arr == 0)),
            "null_or_partial_refs": null_refs,
            "orphan_count": orphans,
        }
        stored = {
            "mean": match["mean_fanout"],
            "median": match["median_fanout"],
            "p90": match["p90_fanout"],
            "p95": match["p95_fanout"],
            "p99": match["p99_fanout"],
            "max": match["max_fanout"],
            "zero_child_parents": match["zero_child_parents"],
            "null_or_partial_refs": match["null_or_partial_refs"],
            "orphan_count": match["orphan_count"],
        }
        ok = recomp == stored
        if not ok:
            all_pass = False
        checks.append(
            {
                "dataset": ds,
                "parent_to_child": f"{ptbl} -> {ctbl}",
                "fk_columns": fk_cols,
                "referenced_columns": ref_cols,
                "declared_direction": "child_to_parent",
                "recomputed": recomp,
                "artifact_values": stored,
                "exact_match": ok,
            }
        )
    return {"status": "PASS" if all_pass else "FAIL", "checked_count": len(checks), "checks": checks}


def verify_snapshot_loader_safety() -> dict[str, Any]:
    """Verify loader state detection & non-destructive guarantees inside isolated checks."""
    conn = connect_admin()
    try:
        nw_state = inspect_database_state(
            conn, "northwind",
            expected_tables={
                "categories", "customercustomerdemo", "customerdemographics", "customers",
                "employees", "employeeterritories", "order details", "orders", "products",
                "region", "shippers", "suppliers", "territories",
            },
        )
        # Simulate partial expectation check on canonical northwind (non-destructive!)
        partial_state = inspect_database_state(
            conn, "northwind",
            expected_tables={"customers", "orders", "missing_expected_table"},
        )
    finally:
        conn.close()

    return {
        "canonical_northwind_state": nw_state,
        "simulated_partial_detection": partial_state,
        "row_count_only_insufficient_note": "Matching row counts alone cannot certify snapshot integrity; content_verification.json compares independent source-to-destination multiset SHA-256 digests.",
        "restore_command": [
            "powershell -NoProfile -ExecutionPolicy Bypass -File D:\\PROJECTS\\BigData\\scripts\\environment\\start-mysql.ps1",
            "D:\\PROJECTS\\BigData\\.venv\\Scripts\\python.exe D:\\PROJECTS\\BigData\\scripts\\datasets\\load_datasets.py --force-reload",
            "D:\\PROJECTS\\BigData\\.venv\\Scripts\\python.exe D:\\PROJECTS\\BigData\\scripts\\datasets\\validate_datasets.py",
            "D:\\PROJECTS\\BigData\\.venv\\Scripts\\python.exe D:\\PROJECTS\\BigData\\scripts\\datasets\\run_phase2_qa.py --manage-mysql",
            "powershell -NoProfile -ExecutionPolicy Bypass -File D:\\PROJECTS\\BigData\\scripts\\environment\\stop-mysql.ps1",
        ],
        "status": "PASS" if nw_state["state"] == "COMPLETE_SCHEMA" and partial_state["state"] == "PARTIAL" else "FAIL",
    }


def write_tpch_generator_manifest() -> dict[str, Any]:
    gen_py = ROOT / "runtime" / "tpch_gen_venv" / "Scripts" / "python.exe"
    ext_out = subprocess.check_output(
        [
            str(gen_py), "-c",
            "import duckdb, json; c=duckdb.connect(':memory:'); c.execute('LOAD tpch'); "
            "r=c.execute(\"SELECT extension_name, extension_version, installed_from, description FROM duckdb_extensions() WHERE extension_name='tpch'\").fetchone(); "
            "print(json.dumps({'duckdb_version': duckdb.__version__, 'extension': {'name': r[0], 'version': r[1], 'source': r[2], 'description': r[3]}}))",
        ],
        text=True,
    ).strip()
    meta = json.loads(ext_out)
    meta.update(
        {
            "purpose": "Offline TPC-H-derived CSV generation ONLY (never used as query engine or result oracle)",
            "non_official_note": "SF 0.01 and SF 0.1 are scaled-down, non-official research datasets; not TPC-certified metrics.",
            "isolated_venv": r"runtime\tpch_gen_venv",
            "pinned_packages": {"duckdb": "2.0.1"},
            "command": r"runtime\tpch_gen_venv\Scripts\python.exe scripts\datasets\generate_tpch.py",
            "scale_factors": {"tpch_sf001": 0.01, "tpch_sf01": 0.1},
            "expected_manifests": [
                "data/processed/tpch_sf001_expected.json",
                "data/processed/tpch_sf01_expected.json",
            ],
        }
    )
    out = ROOT / "data" / "processed" / "tpch_generator_manifest.json"
    out.write_text(json.dumps(meta, indent=2), encoding="utf-8")
    return meta


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--manage-mysql", action="store_true")
    args = ap.parse_args()

    ART.mkdir(parents=True, exist_ok=True)
    write_tpch_generator_manifest()
    cfg = load_datasets_config()

    if args.manage_mysql:
        _ps("start-mysql.ps1")
    try:
        content_results: dict[str, Any] = {}
        nw_audit: dict[str, Any] = {}
        for key in ["sakila", "northwind", "tpch_sf001", "tpch_sf01"]:
            dcfg = cfg[key]
            conn = connect_readonly(dcfg["database"])
            try:
                cat = extract_catalog(conn, dcfg["database"], key, dcfg["version"])
                if key == "sakila":
                    content_results[key] = verify_sakila(conn, dcfg, cat)
                elif key == "northwind":
                    content_results[key], nw_audit = verify_northwind(conn, dcfg, cat)
                else:
                    content_results[key] = verify_tpch_dataset(conn, dcfg["database"], dcfg, cat)
            finally:
                conn.close()
            print(f"[content] {key}: {content_results[key]['status']}")

        vis_rep = inspect_metadata_visibility()
        rel_ver = verify_representative_relationships()
        snap_rep = verify_snapshot_loader_safety()
    finally:
        if args.manage_mysql:
            _ps("stop-mysql.ps1")

    overall_content = "PASS" if all(v["status"] == "PASS" for v in content_results.values()) else "FAIL"
    (ART / "content_verification.json").write_text(
        json.dumps(
            {
                "generated_at_utc": datetime.now(timezone.utc).isoformat(),
                "overall_status": overall_content,
                "method": "Independent raw source vs MySQL 8.4 rows using O(1)-RAM commutative SHA-256 multiset sum mod 2^256",
                "datasets": content_results,
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    (ART / "northwind_conversion_audit.json").write_text(json.dumps(nw_audit, indent=2), encoding="utf-8")
    (ART / "metadata_visibility_report.json").write_text(json.dumps(vis_rep, indent=2), encoding="utf-8")
    (ART / "relationship_verification.json").write_text(json.dumps(rel_ver, indent=2), encoding="utf-8")
    (ART / "snapshot_reproducibility.json").write_text(json.dumps(snap_rep, indent=2), encoding="utf-8")

    print(f"content_verification: {overall_content}")
    print(f"relationship_verification: {rel_ver['status']} ({rel_ver['checked_count']} checks)")
    print(f"snapshot_reproducibility: {snap_rep['status']}")
    ok = overall_content == "PASS" and rel_ver["status"] == "PASS" and snap_rep["status"] == "PASS"
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
