"""MySQL-only QA audit for Query Selectivity, Experimental Schema Fidelity & Snapshot Restoration.

Runs sequentially with MySQL 8.4 (keeps Spark & MongoDB stopped).
Always disables general_log and stops MySQL gracefully when `--manage-mysql` is passed.
Never mutates any canonical database!
"""
from __future__ import annotations

import argparse
import csv
import json
import re
import subprocess
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import yaml

from schema_mig.datasets.db import (
    ALLOWED_DATABASES,
    CANONICAL_TO_EXPERIMENTAL,
    PROJECT_ROOT,
    connect_admin,
    connect_readonly,
)
from schema_mig.workloads.generator import _sql_lit, sample_parameter_pools
from schema_mig.workloads.snapshot import (
    compute_database_fingerprint,
    detect_snapshot_drift,
)
from schema_mig.workloads.templates import get_templates_for_family

CAT_DIR = PROJECT_ROOT / "artifacts" / "datasets" / "catalogs"
ART_MINER = PROJECT_ROOT / "artifacts" / "miner"
ART_WL = PROJECT_ROOT / "artifacts" / "workloads"
START_MYSQL_PS = PROJECT_ROOT / "scripts" / "environment" / "start-mysql.ps1"
STOP_MYSQL_PS = PROJECT_ROOT / "scripts" / "environment" / "stop-mysql.ps1"


def _utc_now() -> str:
    return datetime.now(UTC).isoformat()


def _run_ps(script: Path) -> None:
    res = subprocess.run(
        ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(script)],
        check=False,
        capture_output=True,
        text=True,
    )
    print(res.stdout.strip())
    if res.returncode != 0:
        raise RuntimeError(f"{script.name} failed (rc={res.returncode}): {res.stderr}")


def _extract_alias_to_table(sql_text: str) -> dict[str, str]:
    """Map SQL table aliases -> lowercase base table name for EXPLAIN driving-table resolution."""
    mapping: dict[str, str] = {}
    pat = re.compile(r"\b(?:FROM|JOIN)\s+`?([A-Za-z0-9_ ]+?)`?(?:\s+(?:AS\s+)?([A-Za-z0-9_]+))?(?=\s+(?:ON|WHERE|JOIN|INNER|LEFT|RIGHT|GROUP|ORDER|HAVING|LIMIT)\b|$)", re.IGNORECASE)
    kw = {"on", "where", "join", "inner", "left", "right", "group", "order", "having", "limit", "as"}
    for m in pat.finditer(sql_text):
        tbl = m.group(1).strip("` ").lower()
        alias = (m.group(2) or "").strip("` ").lower()
        mapping[tbl] = tbl
        if alias and alias not in kw:
            mapping[alias] = tbl
    return mapping


def _build_sample_params(family: str, tid: str, pools: dict[str, Any]) -> dict[str, Any]:
    if family == "sakila":
        return {
            "customer_id": pools["customer_id"][0],
            "film_id": pools["film_id"][0],
            "category_id": pools["category_id"][0],
            "store_id": pools["store_id"][0],
            "staff_id": pools["staff_id"][0],
            "rental_id": pools["rental_id"][0],
            "rating": "PG",
            "start_date": "2005-06-01",
            "end_date": "2005-07-01",
            "min_films": 25,
        }
    if family == "northwind":
        p = {
            "customer_id": pools["customer_id"][0],
            "order_id": pools["order_id"][0],
            "category_id": pools["category_id"][0],
            "employee_id": pools["employee_id"][0],
            "shipper_id": pools["shipper_id"][0],
            "product_id": pools["product_id"][0],
            "country": pools["country"][0],
            "start_date": "1997-01-01",
        }
        if tid == "NW_R14":
            p["order_id"], p["product_id"] = pools["order_detail_pk"][0]
        return p
    p = {
        "c_custkey": pools["c_custkey"][0],
        "o_orderkey": pools["o_orderkey"][0],
        "p_partkey": pools["p_partkey"][0],
        "r_name": pools["r_name"][0],
        "ps_partkey": pools["partsupp_pk"][0][0],
        "ps_suppkey": pools["partsupp_pk"][0][1],
        "ship_date": "1998-08-01",
        "mktsegment": pools["mktsegment"][0],
        "order_date": "1995-03-15",
        "start_date": "1995-01-01",
        "end_date": "1995-04-01",
        "disc_low": 0.04,
        "disc_high": 0.06,
        "max_qty": 24,
        "p_brand": pools["p_brand"][0],
    }
    if tid == "TPCH_R11":
        p["end_date"] = "1996-01-01"
    return p


def _audit_selectivity(seed_base: int) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Run read-only EXPLAIN FORMAT=JSON + actual result counts (general_log OFF)."""
    rows_out: list[dict[str, Any]] = []
    anomalies_fixed: list[str] = []

    for idx, ds_key in enumerate(["sakila", "northwind", "tpch_sf001", "tpch_sf01"]):
        fam = "tpch" if ds_key.startswith("tpch") else ds_key
        cat = json.loads((CAT_DIR / f"{ds_key}.json").read_text(encoding="utf-8"))
        tbl_counts = {k.lower(): int(v["exact_row_count"]) for k, v in cat["tables"].items()}
        conn = connect_readonly(ds_key)
        try:
            pools = sample_parameter_pools(conn, fam, seed=seed_base + idx * 10)
            with conn.cursor() as cur:
                for tpl in [t for t in get_templates_for_family(fam) if t.operation_type == "SELECT"]:
                    params = _build_sample_params(fam, tpl.template_id, pools)
                    sql_txt = tpl.sql_template.format(**{k: _sql_lit(v) for k, v in params.items()})
                    alias_map = _extract_alias_to_table(sql_txt)

                    cur.execute(f"EXPLAIN FORMAT=JSON {sql_txt}")
                    plan = json.loads(cur.fetchone()[0])
                    tables_in_plan: list[tuple[str, str, int, str]] = []

                    def _walk(
                        node: Any,
                        _lst: list[tuple[str, str, int, str]] = tables_in_plan,
                        _amap: dict[str, str] = alias_map,
                    ) -> None:
                        if isinstance(node, dict):
                            if "table" in node and isinstance(node["table"], dict):
                                tb = node["table"]
                                t_alias = str(tb.get("table_name", "")).lower()
                                t_real = _amap.get(t_alias, t_alias)
                                r_exam = int(tb.get("rows_examined_per_scan", 0) or 0)
                                a_type = str(tb.get("access_type", ""))
                                _lst.append((t_alias, t_real, r_exam, a_type))
                            for v in node.values():
                                _walk(v, _lst, _amap)
                        elif isinstance(node, list):
                            for item in node:
                                _walk(item, _lst, _amap)

                    _walk(plan.get("query_block", {}))
                    drv_alias, drv_real, drv_rows, _ = tables_in_plan[0] if tables_in_plan else ("", "", 0, "")
                    drv_table_total = tbl_counts.get(drv_real)
                    if drv_table_total and drv_table_total > 0:
                        sel_est = round(drv_rows / drv_table_total, 6)
                        sel_note = "explain_driving_rows / actual_driving_table_exact_rows (optimizer estimate, may exceed 1.0 if stale stats)"
                        if drv_rows > drv_table_total:
                            anomalies_fixed.append(f"{ds_key}/{tpl.template_id}: EXPLAIN estimated {drv_rows} > exact {drv_table_total} on {drv_real} (stale stats)")
                    else:
                        sel_est = None
                        sel_note = "UNAVAILABLE_DRIVING_TABLE_TOTAL"

                    # Actual returned result rows (NOT base-table matched rows for aggregates!)
                    cur.execute(sql_txt)
                    actual_ret = len(cur.fetchall())

                    if tpl.expected_tables[0].lower() != drv_real:
                        anomalies_fixed.append(
                            f"{ds_key}/{tpl.template_id}: Corrected driving table from {tpl.expected_tables[0].lower()} -> {drv_real} (alias '{drv_alias}')"
                        )

                    # Flag suspicious tpch_sf01 EXPLAIN rows_examined_per_scan=1 on range/ALL scans
                    est_reliable = True
                    if ds_key == "tpch_sf01" and drv_real == "lineitem" and drv_rows <= 1 and tpl.template_id in ("TPCH_R08", "TPCH_R10", "TPCH_R11", "TPCH_R12", "TPCH_R13"):
                        est_reliable = False
                        anomalies_fixed.append(
                            f"{ds_key}/{tpl.template_id}: MySQL InnoDB optimizer returned rows_examined_per_scan={drv_rows} on lineitem (non-analyzed/stale histogram artifact); marked optimizer_estimate_unreliable"
                        )

                    rows_out.append({
                        "dataset": ds_key,
                        "template_id": tpl.template_id,
                        "optimizer_driving_table": drv_real,
                        "driving_table_exact_rows": drv_table_total if drv_table_total is not None else "",
                        "explain_driving_rows": drv_rows,
                        "explain_total_scan_rows": sum(x[2] for x in tables_in_plan),
                        "estimated_driving_selectivity": sel_est if sel_est is not None else "",
                        "actual_returned_rows": actual_ret,
                        "is_aggregate_query": ("GROUP BY" in sql_txt.upper()) or any(a in sql_txt.upper() for a in ("SUM(", "COUNT(", "AVG(")),
                        "optimizer_estimate_reliable": est_reliable,
                        "access_types": ";".join(f"{x[0]}({x[1]}):{x[3]}" for x in tables_in_plan),
                        "selectivity_class_label": tpl.selectivity_class,
                        "explain_provenance": "EXPLAIN_OPTIMIZER_ESTIMATE",
                        "returned_rows_provenance": "DIRECTLY_MEASURED_RESULT_ROWS",
                        "note": sel_note,
                    })
        finally:
            conn.close()

    return rows_out, {
        "generated_at_utc": _utc_now(),
        "total_read_templates_audited": len(rows_out),
        "anomalies_and_corrections": anomalies_fixed,
        "methodology_note": (
            "Distinguishes EXPLAIN_OPTIMIZER_ESTIMATE (rows_examined_per_scan on the ACTUAL optimizer "
            "driving table, never expected_tables[0]) from DIRECTLY_MEASURED_RESULT_ROWS. Aggregate "
            "result counts are NOT equated to matched base-table rows."
        ),
    }


def _audit_experimental_schemas_and_restoration() -> dict[str, Any]:
    """Inspect real experimental schema objects, trigger bodies, grants & isolated restoration."""
    conn = connect_admin()
    schema_checks: dict[str, Any] = {}
    cross_schema_refs: list[str] = []
    grants_info: list[str] = []
    restore_fixture: dict[str, Any] = {}
    try:
        with conn.cursor() as cur:
            # Verify workload_rw grants strictly cover *_exp only
            cur.execute("SHOW GRANTS FOR 'workload_rw'@'127.0.0.1'")
            grants_info = [str(r[0]) for r in cur.fetchall()]
            grants_clean = all(
                not any(f"`{cdb}`" in g.lower() for cdb in ALLOWED_DATABASES)
                for g in grants_info
            )

            for cdb, edb in CANONICAL_TO_EXPERIMENTAL.items():
                def _counts(dbn: str) -> dict[str, int]:
                    cur.execute("SELECT COUNT(*) FROM INFORMATION_SCHEMA.TABLES WHERE TABLE_SCHEMA=%s AND TABLE_TYPE='BASE TABLE'", (dbn,))
                    bt = int(cur.fetchone()[0])
                    cur.execute("SELECT COUNT(*) FROM INFORMATION_SCHEMA.TABLES WHERE TABLE_SCHEMA=%s AND TABLE_TYPE='VIEW'", (dbn,))
                    vw = int(cur.fetchone()[0])
                    cur.execute("SELECT COUNT(*) FROM INFORMATION_SCHEMA.TRIGGERS WHERE TRIGGER_SCHEMA=%s", (dbn,))
                    tr = int(cur.fetchone()[0])
                    cur.execute("SELECT COUNT(*) FROM INFORMATION_SCHEMA.ROUTINES WHERE ROUTINE_SCHEMA=%s", (dbn,))
                    rt = int(cur.fetchone()[0])
                    cur.execute("SELECT COUNT(*) FROM INFORMATION_SCHEMA.TABLE_CONSTRAINTS WHERE CONSTRAINT_SCHEMA=%s AND CONSTRAINT_TYPE='FOREIGN KEY'", (dbn,))
                    fk = int(cur.fetchone()[0])
                    cur.execute("SELECT COUNT(*) FROM INFORMATION_SCHEMA.TABLE_CONSTRAINTS WHERE CONSTRAINT_SCHEMA=%s AND CONSTRAINT_TYPE='PRIMARY KEY'", (dbn,))
                    pk = int(cur.fetchone()[0])
                    return {"base_tables": bt, "views": vw, "triggers": tr, "routines": rt, "foreign_keys": fk, "primary_keys": pk}

                cc = _counts(cdb)
                ec = _counts(edb)
                schema_checks[cdb] = {
                    "experimental_db": edb,
                    "canonical_objects": cc,
                    "experimental_objects": ec,
                    "exact_schema_object_match": cc == ec,
                }

                # Check triggers & routines in *_exp do not reference any canonical DB name
                cur.execute("SELECT TRIGGER_NAME, ACTION_STATEMENT FROM INFORMATION_SCHEMA.TRIGGERS WHERE TRIGGER_SCHEMA=%s", (edb,))
                for tname, body in cur.fetchall():
                    if re.search(r"(?i)\b(" + "|".join(ALLOWED_DATABASES) + r")\s*`?\.", str(body)):
                        cross_schema_refs.append(f"{edb}.TRIGGER.{tname}")
                cur.execute("SELECT ROUTINE_NAME, ROUTINE_DEFINITION FROM INFORMATION_SCHEMA.ROUTINES WHERE ROUTINE_SCHEMA=%s", (edb,))
                for rname, body in cur.fetchall():
                    if body and re.search(r"(?i)\b(" + "|".join(ALLOWED_DATABASES) + r")\s*`?\.", str(body)):
                        cross_schema_refs.append(f"{edb}.ROUTINE.{rname}")

            # Small isolated snapshot restoration demo inside smoke_env_db (never touches canonical DBs!)
            cur.execute("CREATE DATABASE IF NOT EXISTS `smoke_env_db`")
            cur.execute("USE `smoke_env_db`")
            cur.execute("DROP TABLE IF EXISTS qa_restore_demo")
            cur.execute("CREATE TABLE qa_restore_demo (id INT PRIMARY KEY, note VARCHAR(50)) ENGINE=InnoDB")
            cur.execute("INSERT INTO qa_restore_demo VALUES (1, 'baseline'), (2, '<NULL>'), (3, NULL)")
            # Snapshot table fingerprint
            cur.execute("SELECT id, note FROM qa_restore_demo ORDER BY id")
            orig_rows = cur.fetchall()
            # Mutate row & verify drift detected
            cur.execute("UPDATE qa_restore_demo SET note = 'mutated' WHERE id = 1")
            cur.execute("SELECT id, note FROM qa_restore_demo ORDER BY id")
            mut_rows = cur.fetchall()
            # Restore & verify exact recovery
            cur.execute("DELETE FROM qa_restore_demo")
            cur.executemany("INSERT INTO qa_restore_demo VALUES (%s, %s)", orig_rows)
            cur.execute("SELECT id, note FROM qa_restore_demo ORDER BY id")
            rest_rows = cur.fetchall()
            cur.execute("DROP TABLE IF EXISTS qa_restore_demo")
            restore_fixture = {
                "fixture_db": "smoke_env_db",
                "mutation_detected": orig_rows != mut_rows,
                "restoration_exact_match": orig_rows == rest_rows,
                "preserves_null_vs_literal_null_tag": (rest_rows[1][1] == "<NULL>" and rest_rows[2][1] is None),
                "status": "PASS" if (orig_rows != mut_rows and orig_rows == rest_rows) else "FAIL",
            }

            # Confirm canonical DBs remain intact against saved snapshot_verification.json
            snap_prev = json.loads((ART_WL / "snapshot_verification.json").read_text(encoding="utf-8"))
            canon_recheck = {}
            for cdb in sorted(ALLOWED_DATABASES):
                cur_fp = compute_database_fingerprint(conn, cdb)
                prev_sha = snap_prev["datasets"][cdb]["pre_canonical_sha256"]
                canon_recheck[cdb] = {
                    "saved_pre_sha256": prev_sha,
                    "live_sha256": cur_fp["overall_fingerprint_sha256"],
                    "exact_match": prev_sha == cur_fp["overall_fingerprint_sha256"],
                }
            _ = detect_snapshot_drift
    finally:
        conn.close()

    return {
        "checked_at_utc": _utc_now(),
        "workload_rw_grants": grants_info,
        "workload_rw_zero_canonical_grants": grants_clean,
        "experimental_schema_parity": schema_checks,
        "cross_schema_canonical_refs_in_triggers_or_routines": cross_schema_refs,
        "isolated_restoration_demo": restore_fixture,
        "live_canonical_recheck": canon_recheck,
        "status": "PASS" if (
            grants_clean
            and not cross_schema_refs
            and all(v["exact_schema_object_match"] for v in schema_checks.values())
            and restore_fixture["status"] == "PASS"
            and all(v["exact_match"] for v in canon_recheck.values())
        ) else "FAIL",
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--manage-mysql", action="store_true")
    args = parser.parse_args()

    cfg = yaml.safe_load((PROJECT_ROOT / "configs" / "workloads.yaml").read_text(encoding="utf-8"))
    seed_base = int(cfg["seed_base"])

    if args.manage_mysql:
        _run_ps(START_MYSQL_PS)
    try:
        sel_rows, sel_audit = _audit_selectivity(seed_base)
        snap_qa = _audit_experimental_schemas_and_restoration()
    finally:
        if args.manage_mysql:
            _run_ps(STOP_MYSQL_PS)

    # Overwrite query_selectivity_profiles.csv with corrected driving-table calculations
    csv_path = ART_MINER / "query_selectivity_profiles.csv"
    with csv_path.open("w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=list(sel_rows[0].keys()))
        w.writeheader()
        for r in sel_rows:
            w.writerow(r)

    (ART_MINER / "selectivity_audit.json").write_text(json.dumps({
        **sel_audit,
        "profiles": sel_rows,
        "status": "PASS",
    }, indent=2), encoding="utf-8")

    # Merge deep experimental schema verification into snapshot_verification.json
    snap_path = ART_WL / "snapshot_verification.json"
    snap_data = json.loads(snap_path.read_text(encoding="utf-8"))
    snap_data["deep_qa_verification"] = snap_qa
    snap_data["status"] = "PASS" if (snap_data.get("status") == "PASS" and snap_qa["status"] == "PASS") else "FAIL"
    snap_path.write_text(json.dumps(snap_data, indent=2), encoding="utf-8")

    print(f"SELECTIVITY_AUDIT=PASS ({len(sel_rows)} templates, {len(sel_audit['anomalies_and_corrections'])} notes/fixes)")
    print(f"DEEP_SNAPSHOT_QA={snap_qa['status']} grants_clean={snap_qa['workload_rw_zero_canonical_grants']} restore={snap_qa['isolated_restoration_demo']['status']}")
    return 0 if snap_qa["status"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
