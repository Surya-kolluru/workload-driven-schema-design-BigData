"""Independent source-to-destination dataset integrity validator for MySQL 8.4."""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

import pymysql

from schema_mig.datasets.integrity import compute_streaming_table_checksum


def count_sakila_expected_rows_from_sql(data_sql_path: Path) -> dict[str, int]:
    """Independently derive expected Sakila row counts by parsing raw sakila-data.sql INSERTs."""
    text = data_sql_path.read_text(encoding="utf-8", errors="replace")
    counts: dict[str, int] = {}
    # Match INSERT INTO `table` VALUES (...) or multi-row INSERT INTO table VALUES (...),(...);
    insert_re = re.compile(r"INSERT\s+INTO\s+`?([A-Za-z0-9_]+)`?(?:\s*\([^)]*\))?\s+VALUES\s+(.*?);", re.DOTALL | re.IGNORECASE)
    for m in insert_re.finditer(text):
        tbl = m.group(1)
        body = m.group(2)
        # Count top-level tuple groups safely respecting single-quoted strings and backslash escapes
        tuples = 0
        depth = 0
        in_str = False
        esc = False
        for ch in body:
            if in_str:
                if esc:
                    esc = False
                elif ch == "\\":
                    esc = True
                elif ch == "'":
                    in_str = False
            else:
                if ch == "'":
                    in_str = True
                elif ch == "(":
                    depth += 1
                    if depth == 1:
                        tuples += 1
                elif ch == ")":
                    depth -= 1
        counts[tbl] = counts.get(tbl, 0) + tuples
    return counts


def validate_database_integrity(
    conn: pymysql.Connection,
    database: str,
    catalog: dict[str, Any],
    expected_row_counts: dict[str, int],
    compute_checksums: bool = True,
) -> dict[str, Any]:
    """Verify exact row counts, PK uniqueness/non-null, FK orphans, and streaming checksums."""
    failures: list[str] = []
    table_checks: dict[str, Any] = {}
    fk_checks: list[dict[str, Any]] = []

    with conn.cursor() as cur:
        # 1. Table presence & row counts (case-insensitive matching for Windows MySQL lower_case_table_names=1)
        actual_by_low = {t.lower(): t for t in catalog["tables"]}
        expected_by_low = {t.lower(): int(v) for t, v in expected_row_counts.items()}
        all_keys = sorted(set(actual_by_low) | set(expected_by_low))
        for key in all_keys:
            if key not in actual_by_low:
                failures.append(f"Missing table in MySQL {database}: {key}")
                continue
            tbl = actual_by_low[key]
            actual = catalog["tables"][tbl]["exact_row_count"]
            expected = expected_by_low.get(key)
            count_ok = expected is None or actual == expected
            if not count_ok:
                failures.append(f"Row count mismatch {database}.{tbl}: actual={actual} != expected={expected}")

            pk_cols = catalog["tables"][tbl]["primary_key"]
            pk_nulls = 0
            pk_dups = 0
            if pk_cols:
                null_pred = " OR ".join(f"`{c}` IS NULL" for c in pk_cols)
                cur.execute(f"SELECT COUNT(*) FROM `{database}`.`{tbl}` WHERE {null_pred}")
                pk_nulls = int(cur.fetchone()[0])
                pk_list = ", ".join(f"`{c}`" for c in pk_cols)
                cur.execute(
                    f"SELECT COUNT(*) FROM (SELECT 1 FROM `{database}`.`{tbl}` "
                    f"GROUP BY {pk_list} HAVING COUNT(*) > 1) d"
                )
                pk_dups = int(cur.fetchone()[0])
                if pk_nulls > 0:
                    failures.append(f"NULL PK detected in {database}.{tbl}: {pk_nulls}")
                if pk_dups > 0:
                    failures.append(f"Duplicate PK detected in {database}.{tbl}: {pk_dups}")

            # Unique constraint verification (excluding NULLs per SQL standard)
            uniq_violations = 0
            for uq in catalog["tables"][tbl]["unique_constraints"]:
                ucols = uq["columns"]
                if not ucols:
                    continue
                not_null_pred = " AND ".join(f"`{c}` IS NOT NULL" for c in ucols)
                ulist = ", ".join(f"`{c}`" for c in ucols)
                cur.execute(
                    f"SELECT COUNT(*) FROM (SELECT 1 FROM `{database}`.`{tbl}` "
                    f"WHERE {not_null_pred} GROUP BY {ulist} HAVING COUNT(*) > 1) d"
                )
                v = int(cur.fetchone()[0])
                uniq_violations += v
                if v > 0:
                    failures.append(f"Unique constraint {uq['name']} violated in {database}.{tbl}: {v}")

            # Canonical streaming SHA-256 fingerprint ordered by PK (uses SSCursor to avoid RAM spikes)
            checksum = None
            if compute_checksums and pk_cols:
                order_by = ", ".join(f"`{c}`" for c in pk_cols)
                col_names = ", ".join(f"`{c['name']}`" for c in catalog["tables"][tbl]["columns"])
                # Use a separate unbuffered cursor so full table is never buffered in Python RAM
                ssc = conn.cursor(pymysql.cursors.SSCursor)
                try:
                    ssc.execute(f"SELECT {col_names} FROM `{database}`.`{tbl}` ORDER BY {order_by}")
                    n_hashed, checksum = compute_streaming_table_checksum(ssc)
                    assert n_hashed == actual, f"Streamed count {n_hashed} != {actual} for {tbl}"
                finally:
                    ssc.close()

            table_checks[tbl] = {
                "expected_rows": expected,
                "actual_rows": actual,
                "row_count_match": count_ok,
                "pk_nulls": pk_nulls,
                "pk_duplicates": pk_dups,
                "unique_violations": uniq_violations,
                "canonical_data_sha256": checksum,
            }

        # 2. Foreign key orphan checks (composite & nullable safe)
        for rel in catalog["relationships"]:
            ctbl = rel["child_table"]
            ptbl = rel["parent_table"]
            fk_cols = rel["fk_columns"]
            ref_cols = rel["referenced_columns"]
            all_not_null = " AND ".join(f"c.`{fc}` IS NOT NULL" for fc in fk_cols)
            join_cond = " AND ".join(f"p.`{rc}` = c.`{fc}`" for rc, fc in zip(ref_cols, fk_cols))
            missing_parent = " AND ".join(f"p.`{rc}` IS NULL" for rc in ref_cols)
            cur.execute(
                f"SELECT COUNT(*) FROM `{database}`.`{ctbl}` c "
                f"LEFT JOIN `{database}`.`{ptbl}` p ON {join_cond} "
                f"WHERE ({all_not_null}) AND ({missing_parent})"
            )
            orphans = int(cur.fetchone()[0])
            if orphans > 0:
                failures.append(f"FK orphan violation {database}.{ctbl}.{rel['constraint_name']}: {orphans}")
            fk_checks.append(
                {
                    "constraint_name": rel["constraint_name"],
                    "child_table": ctbl,
                    "parent_table": ptbl,
                    "fk_columns": fk_cols,
                    "referenced_columns": ref_cols,
                    "orphans": orphans,
                    "status": "PASS" if orphans == 0 else "FAIL",
                }
            )

    return {
        "database": database,
        "status": "PASS" if not failures else "FAIL",
        "failure_count": len(failures),
        "failures": failures,
        "checksum_canonicalization": "SHA-256 over rows ordered by PK; fields joined by U+001F, rows terminated by U+001E; NULL=<NULL>; Decimal stripped; bytes=0xhex; CRLF->LF",
        "tables": table_checks,
        "foreign_keys": fk_checks,
    }


def load_expected_counts_for_dataset(cfg: dict[str, Any], project_root: Path) -> dict[str, int]:
    if cfg["database"] == "sakila":
        return count_sakila_expected_rows_from_sql(project_root / cfg["data_sql"])
    exp_json = json.loads((project_root / cfg["expected_counts_json"]).read_text(encoding="utf-8"))
    return {t: int(meta["expected_row_count"]) for t, meta in exp_json["tables"].items()}
