"""Orchestrated Phase 3 MySQL 8.4 workload generation, execution & log capture.

Safety guarantees:
- Canonical databases (`sakila`, `northwind`, `tpch_sf001`, `tpch_sf01`) stay immutable.
- Pre/post collision-free typed multiset fingerprints certify zero canonical mutation.
- Writes run strictly on `*_exp` copies via `workload_rw` (zero privileges on canonical DBs).
- `general_log` is enabled strictly around each captured execution and ALWAYS disabled in `finally`.
- MySQL is started and gracefully stopped when `--manage-mysql` is supplied.
- Zero credentials logged anywhere.
"""
from __future__ import annotations

import argparse
import csv
import json
import subprocess
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import psutil
import pyarrow as pa
import pyarrow.parquet as pq
import yaml

from schema_mig.datasets.db import PROJECT_ROOT, connect_admin, connect_readonly
from schema_mig.workloads.capture import (
    capture_mysql_general_log,
    disable_general_log,
    get_general_log_status,
)
from schema_mig.workloads.executor import execute_schedule
from schema_mig.workloads.generator import (
    generate_schedule,
    sample_parameter_pools,
    save_schedule,
)
from schema_mig.workloads.models import ExecutionRecord
from schema_mig.workloads.snapshot import (
    clone_canonical_to_experimental,
    compute_database_fingerprint,
    detect_snapshot_drift,
    ensure_workload_rw_user,
)
from schema_mig.workloads.templates import (
    get_all_templates,
    get_templates_for_family,
    materialize_sql_files,
)

CFG_PATH = PROJECT_ROOT / "configs" / "workloads.yaml"
CAT_DIR = PROJECT_ROOT / "artifacts" / "datasets" / "catalogs"
SCHED_DIR = PROJECT_ROOT / "data" / "workloads" / "schedules"
RAW_LOG_DIR = PROJECT_ROOT / "data" / "workloads" / "raw_logs"
ART_WL_DIR = PROJECT_ROOT / "artifacts" / "workloads"
ART_MINER_DIR = PROJECT_ROOT / "artifacts" / "miner"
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
        raise RuntimeError(f"PowerShell script failed ({script.name}, rc={res.returncode}): {res.stderr}")


def _write_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2), encoding="utf-8")


def _write_csv(path: Path, rows: list[dict[str, Any]], fieldnames: list[str] | None = None) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if not rows and not fieldnames:
        path.write_text("", encoding="utf-8")
        return
    cols = fieldnames or list(rows[0].keys())
    with path.open("w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=cols)
        w.writeheader()
        for r in rows:
            w.writerow(r)


def _compute_fk_coverage() -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for ds_key, cat_file in [
        ("sakila", "sakila.json"),
        ("northwind", "northwind.json"),
        ("tpch_sf001", "tpch_sf001.json"),
        ("tpch_sf01", "tpch_sf01.json"),
    ]:
        fam = "tpch" if ds_key.startswith("tpch") else ds_key
        cat = json.loads((CAT_DIR / cat_file).read_text(encoding="utf-8"))
        templates = get_templates_for_family(fam)
        covered_keys: set[tuple[str, str, tuple[str, ...]]] = set()
        for t in templates:
            for r in t.expected_relationships:
                covered_keys.add(
                    (r.parent_table.lower(), r.child_table.lower(), tuple(c.lower() for c in r.fk_columns))
                )
        for rel in cat["relationships"]:
            rk = (rel["parent_table"].lower(), rel["child_table"].lower(), tuple(c.lower() for c in rel["fk_columns"]))
            is_cov = rk in covered_keys
            note = ""
            if not is_cov and ds_key == "northwind" and rel["child_table"].lower() == "customercustomerdemo":
                note = "Omitted: empty table (0 rows in canonical Northwind)"
            rows.append({
                "dataset": ds_key,
                "relationship_id": rel["relationship_id"],
                "parent_table": rel["parent_table"],
                "child_table": rel["child_table"],
                "fk_columns": ",".join(rel["fk_columns"]),
                "referenced_columns": ",".join(rel["referenced_columns"]),
                "covered_by_template_library": is_cov,
                "note": note,
            })
    return rows


def _collect_explain_selectivity(dataset: str, family: str, pools: dict[str, Any]) -> list[dict[str, Any]]:
    """Run MySQL EXPLAIN FORMAT=JSON on one concrete instance per SELECT template (general_log OFF)."""
    # Reuse generator for 1 deterministic sample per SELECT template
    from schema_mig.workloads.generator import _sql_lit

    out: list[dict[str, Any]] = []
    conn = connect_readonly(dataset)
    try:
        cat = json.loads((CAT_DIR / f"{dataset}.json").read_text(encoding="utf-8"))
        templates = [t for t in get_templates_for_family(family) if t.operation_type == "SELECT"]
        with conn.cursor() as cur:
            for t in templates:
                # Build concrete sample params using fixed first values
                p: dict[str, Any] = {}
                tid = t.template_id
                if family == "sakila":
                    p = {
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
                elif family == "northwind":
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
                elif family == "tpch":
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
                sql_concrete = t.sql_template.format(**{k: _sql_lit(v) for k, v in p.items()})
                est_rows = 0
                access_types: list[str] = []
                driving_rows = 0
                status = "OK"
                err = ""
                try:
                    cur.execute(f"EXPLAIN FORMAT=JSON {sql_concrete}")
                    raw_plan = json.loads(cur.fetchone()[0])
                    qb = raw_plan.get("query_block", {})

                    def _walk(node: Any, _at: list[str] = access_types) -> None:
                        nonlocal est_rows, driving_rows
                        if isinstance(node, dict):
                            if "table" in node and isinstance(node["table"], dict):
                                tbl = node["table"]
                                re_rows = int(tbl.get("rows_examined_per_scan", 0) or 0)
                                est_rows += re_rows
                                if driving_rows == 0:
                                    driving_rows = re_rows
                                at = str(tbl.get("access_type", ""))
                                if at:
                                    _at.append(f"{tbl.get('table_name','')}:{at}")
                            for v in node.values():
                                _walk(v, _at)
                        elif isinstance(node, list):
                            for item in node:
                                _walk(item, _at)

                    _walk(qb)
                except (OSError, ValueError, KeyError, RuntimeError) as exc:
                    status = "ERROR"
                    err = str(exc)[:200]

                # Simple selectivity ratio relative to primary driving table row count
                primary_tbl = t.expected_tables[0].lower()
                tbl_rc = int(cat["tables"].get(primary_tbl, {}).get("exact_row_count", 0))
                sel_ratio = round(min(1.0, driving_rows / tbl_rc), 6) if tbl_rc > 0 else 0.0
                out.append({
                    "dataset": dataset,
                    "template_id": tid,
                    "primary_table": primary_tbl,
                    "table_exact_rows": tbl_rc,
                    "explain_driving_rows": driving_rows,
                    "explain_total_scan_rows": est_rows,
                    "estimated_selectivity_ratio": sel_ratio,
                    "access_types": ";".join(access_types),
                    "selectivity_class_label": t.selectivity_class,
                    "status": status,
                    "error": err,
                    "provenance_tag": "ESTIMATED_STATISTIC",
                })
    finally:
        conn.close()
    return out


def _save_ledger_parquet(records: list[ExecutionRecord], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    cols = {
        "op_id": [r.op_id for r in records],
        "run_id": [r.run_id for r in records],
        "dataset": [r.dataset for r in records],
        "target_db": [r.target_db for r in records],
        "dataset_family": [r.dataset_family for r in records],
        "workload_mix": [r.workload_mix for r in records],
        "split": [r.split for r in records],
        "seq_no": [r.seq_no for r in records],
        "template_id": [r.template_id for r in records],
        "operation_type": [r.operation_type for r in records],
        "sql_sha256": [r.sql_sha256 for r in records],
        "started_at_utc": [r.started_at_utc for r in records],
        "finished_at_utc": [r.finished_at_utc for r in records],
        "elapsed_ms": [r.elapsed_ms for r in records],
        "status": [r.status for r in records],
        "rows_returned_or_affected": [r.rows_returned_or_affected for r in records],
        "error_message": [r.error_message or "" for r in records],
        "is_synthetic_write": [r.is_synthetic_write for r in records],
        "provenance_tag": [r.provenance_tag for r in records],
    }
    pq.write_table(pa.table(cols), path)


def main() -> int:
    parser = argparse.ArgumentParser(description="Execute Phase 3 MySQL 8.4 workloads and capture general logs.")
    parser.add_argument("--manage-mysql", action="store_true", help="Start and stop project MySQL 8.4 automatically.")
    parser.add_argument("--datasets", nargs="*", default=None, help="Subset of datasets to run.")
    args = parser.parse_args()

    cfg = yaml.safe_load(CFG_PATH.read_text(encoding="utf-8"))
    seed_base = int(cfg["seed_base"])
    ds_cfg_map = cfg["datasets"]
    target_datasets = args.datasets or list(ds_cfg_map.keys())
    mix_cfg = cfg["workload_mixes"]
    splits_cfg = cfg["splits"]

    vm = psutil.virtual_memory()
    print(f"PRE_WORKLOAD_RAM total={vm.total/1e9:.2f}GB avail={vm.available/1e9:.2f}GB")

    # 1. Materialize SQL template files and coverage metadata
    written_sqls = materialize_sql_files(PROJECT_ROOT)
    all_tpls = get_all_templates()
    tpl_registry = {
        "generated_at_utc": _utc_now(),
        "total_templates": sum(len(v) for v in all_tpls.values()),
        "sql_files_written": len(written_sqls),
        "families": {
            fam: [t.model_dump() for t in tlist]
            for fam, tlist in all_tpls.items()
        },
        "provenance_tag": "SYNTHETIC_WORKLOAD_DEFINITION",
    }
    _write_json(ART_WL_DIR / "template_registry.json", tpl_registry)
    cov_rows = _compute_fk_coverage()
    _write_csv(ART_WL_DIR / "workload_coverage.csv", cov_rows)
    print(f"Materialized {len(written_sqls)} SQL template files; coverage rows={len(cov_rows)}")

    if args.manage_mysql:
        _run_ps(START_MYSQL_PS)

    all_ledger: list[ExecutionRecord] = []
    schedule_summary_rows: list[dict[str, Any]] = []
    capture_manifest_runs: list[dict[str, Any]] = []
    snapshot_verification: dict[str, Any] = {"datasets": {}, "status": "PENDING"}
    execution_runs: list[dict[str, Any]] = []
    selectivity_rows: list[dict[str, Any]] = []

    t_all0 = time.perf_counter()
    try:
        ensure_workload_rw_user()
        disable_general_log()

        for ds_idx, ds_key in enumerate(target_datasets):
            dinfo = ds_cfg_map[ds_key]
            family = dinfo["family"]
            canonical_db = dinfo["canonical_db"]
            exp_db = dinfo["experimental_db"]
            print(f"\n=== Dataset: {ds_key} (canonical={canonical_db}, exp={exp_db}) ===")

            # Pre-execution canonical fingerprint
            admin_conn = connect_admin()
            try:
                pre_fp = compute_database_fingerprint(admin_conn, canonical_db)
            finally:
                admin_conn.close()
            print(f"  pre_fp rows={pre_fp['total_rows']} sha={pre_fp['overall_fingerprint_sha256'][:16]}... ({pre_fp['elapsed_sec']}s)")

            # Initial clone to *_exp & verify exact match against canonical
            clone_meta = clone_canonical_to_experimental(canonical_db, force_recreate=True)
            admin_conn = connect_admin()
            try:
                exp_fp = compute_database_fingerprint(admin_conn, exp_db)
            finally:
                admin_conn.close()
            clone_diff = detect_snapshot_drift(pre_fp, exp_fp)
            if not clone_diff["exact_match"]:
                raise RuntimeError(f"Experimental clone mismatch for {ds_key}: {clone_diff['mismatches']}")
            print(f"  cloned -> {exp_db} exact_match=True ({clone_meta['elapsed_sec']}s)")

            # Sample parameter pools from canonical DB (read-only)
            ro_conn = connect_readonly(canonical_db)
            try:
                pools = sample_parameter_pools(ro_conn, family, seed=seed_base + ds_idx * 10)
            finally:
                ro_conn.close()

            # Collect MySQL EXPLAIN selectivity estimates (general_log OFF)
            sel_ds = _collect_explain_selectivity(canonical_db, family, pools)
            selectivity_rows.extend(sel_ds)

            # Define runs: fitting (4 mixes) + heldout (read_heavy) + save drift schedules (not executed here)
            runs_plan: list[tuple[str, str, int, float, bool]] = [
                ("read_heavy", "fitting", int(dinfo["primary_ops"]), float(mix_cfg["read_heavy"]["read_ratio"]), True),
                ("balanced", "fitting", int(dinfo["primary_ops"]), float(mix_cfg["balanced"]["read_ratio"]), True),
                ("write_heavy", "fitting", int(dinfo["primary_ops"]), float(mix_cfg["write_heavy"]["read_ratio"]), True),
                ("analytical", "fitting", int(dinfo["analytical_ops"]), 1.0, False),
                ("read_heavy", "heldout", max(100, int(dinfo["primary_ops"] * float(splits_cfg["heldout_scale_factor"]))), float(mix_cfg["read_heavy"]["read_ratio"]), True),
            ]

            for mix_idx, (mix_name, split_name, n_ops, read_ratio, is_rw) in enumerate(runs_plan):
                run_id = f"{ds_key}_{mix_name}_{split_name}"
                seed_off = int(splits_cfg["fitting_seed_offset"]) if split_name == "fitting" else int(splits_cfg["heldout_seed_offset"])
                seed = seed_base + ds_idx * 1000 + seed_off + mix_idx * 13
                ops = generate_schedule(
                    run_id=run_id,
                    dataset=ds_key,
                    family=family,
                    workload_mix=mix_name,  # type: ignore[arg-type]
                    split=split_name,  # type: ignore[arg-type]
                    seed=seed,
                    total_ops=n_ops,
                    read_ratio=read_ratio,
                    pools=pools,
                )
                sched_path = SCHED_DIR / ds_key / f"{run_id}.jsonl"
                save_schedule(ops, sched_path)

                actual_reads = sum(1 for o in ops if o.operation_type == "SELECT")
                actual_writes = len(ops) - actual_reads
                schedule_summary_rows.append({
                    "run_id": run_id,
                    "dataset": ds_key,
                    "family": family,
                    "workload_mix": mix_name,
                    "split": split_name,
                    "seed": seed,
                    "target_ops": n_ops,
                    "actual_ops": len(ops),
                    "target_read_ratio": read_ratio,
                    "actual_read_ratio": round(actual_reads / len(ops), 4) if ops else 0.0,
                    "actual_reads": actual_reads,
                    "actual_writes": actual_writes,
                    "executed": True,
                    "schedule_path": str(sched_path.relative_to(PROJECT_ROOT)),
                    "provenance_tag": "SYNTHETIC_WORKLOAD_DEFINITION",
                })

                # Re-clone *_exp before each R/W run (fast for small DBs; ensures clean repeatable state)
                if is_rw and mix_idx > 0:
                    clone_canonical_to_experimental(canonical_db, force_recreate=True)
                    # Refresh pools so AUTO_INCREMENT/max keys match pristine state
                    ro_conn = connect_readonly(canonical_db)
                    try:
                        pools = sample_parameter_pools(ro_conn, family, seed=seed_base + ds_idx * 10)
                    finally:
                        ro_conn.close()

                target_db = exp_db if is_rw else canonical_db
                # Remove existing log only if re-running same run_id? Refuse silently overwriting immutable logs:
                raw_log_path = RAW_LOG_DIR / ds_key / f"{run_id}.log"
                if raw_log_path.exists():
                    raw_log_path.unlink()

                with capture_mysql_general_log(raw_log_path, run_id=run_id) as cap_meta:
                    recs, ex_sum = execute_schedule(ops, target_db=target_db, allow_writes=is_rw)

                all_ledger.extend(recs)
                capture_manifest_runs.append({
                    **cap_meta,
                    "dataset": ds_key,
                    "workload_mix": mix_name,
                    "split": split_name,
                    "target_db": target_db,
                    "raw_log_relpath": str(raw_log_path.relative_to(PROJECT_ROOT)),
                    "provenance_tag": "OBSERVED_LOG",
                })
                execution_runs.append({
                    "run_id": run_id,
                    "dataset": ds_key,
                    "workload_mix": mix_name,
                    "split": split_name,
                    **ex_sum,
                    "provenance_tag": "OBSERVED_LOG",
                })
                print(
                    f"  [{run_id}] db={target_db} ops={ex_sum['total_ops']} ok={ex_sum['ok']} "
                    f"err={ex_sum['errors']} log_lines={cap_meta['line_count']} sec={ex_sum['elapsed_sec']}"
                )

            # Generate (but do NOT execute) future drift-phase schedules for Phase 5
            for d_split, d_mix, d_seed_key in [
                ("drift_a", "read_heavy", "phase_a_read_heavy"),
                ("drift_b", "write_heavy", "phase_b_write_heavy"),
                ("drift_c", "analytical", "phase_c_analytical"),
            ]:
                d_run_id = f"{ds_key}_{d_split}_{d_mix}"
                d_ops_n = int(dinfo["analytical_ops"]) if d_mix == "analytical" else int(dinfo["primary_ops"] * 0.5)
                d_ops = generate_schedule(
                    run_id=d_run_id,
                    dataset=ds_key,
                    family=family,
                    workload_mix=d_mix,  # type: ignore[arg-type]
                    split=d_split,  # type: ignore[arg-type]
                    seed=seed_base + ds_idx * 100 + int(splits_cfg["drift_phase_seeds"][d_seed_key]),
                    total_ops=d_ops_n,
                    read_ratio=float(mix_cfg[d_mix]["read_ratio"]),
                    pools=pools,
                )
                d_path = SCHED_DIR / ds_key / f"{d_run_id}.jsonl"
                save_schedule(d_ops, d_path)
                dr = sum(1 for o in d_ops if o.operation_type == "SELECT")
                schedule_summary_rows.append({
                    "run_id": d_run_id,
                    "dataset": ds_key,
                    "family": family,
                    "workload_mix": d_mix,
                    "split": d_split,
                    "seed": seed_base + ds_idx * 100 + int(splits_cfg["drift_phase_seeds"][d_seed_key]),
                    "target_ops": d_ops_n,
                    "actual_ops": len(d_ops),
                    "target_read_ratio": float(mix_cfg[d_mix]["read_ratio"]),
                    "actual_read_ratio": round(dr / len(d_ops), 4) if d_ops else 0.0,
                    "actual_reads": dr,
                    "actual_writes": len(d_ops) - dr,
                    "executed": False,
                    "schedule_path": str(d_path.relative_to(PROJECT_ROOT)),
                    "provenance_tag": "SYNTHETIC_WORKLOAD_DEFINITION",
                })

            # Post-execution canonical fingerprint (MUST match pre_fp!)
            admin_conn = connect_admin()
            try:
                post_fp = compute_database_fingerprint(admin_conn, canonical_db)
            finally:
                admin_conn.close()
            post_diff = detect_snapshot_drift(pre_fp, post_fp)
            if not post_diff["exact_match"]:
                raise RuntimeError(f"CANONICAL DB MUTATED for {canonical_db}: {post_diff['mismatches']}")

            snapshot_verification["datasets"][ds_key] = {
                "canonical_db": canonical_db,
                "experimental_db": exp_db,
                "pre_canonical_sha256": pre_fp["overall_fingerprint_sha256"],
                "post_canonical_sha256": post_fp["overall_fingerprint_sha256"],
                "canonical_total_rows": pre_fp["total_rows"],
                "canonical_unchanged": True,
                "initial_clone_exact_match": clone_diff["exact_match"],
                "canonicalization": pre_fp["canonicalization"],
                "status": "PASS",
            }
            print(f"  POST_CHECK canonical_unchanged=True sha={post_fp['overall_fingerprint_sha256'][:16]}...")

        # Verify general_log is OFF
        gl_vars = get_general_log_status()
        snapshot_verification["status"] = "PASS"
        snapshot_verification["general_log_state_after_run"] = gl_vars
        assert gl_vars.get("general_log", "").upper() == "OFF", f"general_log left ON: {gl_vars}"

    finally:
        if args.manage_mysql:
            _run_ps(STOP_MYSQL_PS)

    # Save all workload artifacts
    _save_ledger_parquet(all_ledger, ART_WL_DIR / "execution_ledger.parquet")
    _write_csv(ART_WL_DIR / "workload_schedule_summary.csv", schedule_summary_rows)
    _write_json(ART_WL_DIR / "snapshot_verification.json", snapshot_verification)
    _write_json(ART_WL_DIR / "log_capture_manifest.json", {
        "generated_at_utc": _utc_now(),
        "total_captured_runs": len(capture_manifest_runs),
        "description": "Actual MySQL 8.4 general_log captures of controlled synthetic workloads (not production traffic).",
        "runs": capture_manifest_runs,
    })
    total_ok = sum(r["ok"] for r in execution_runs)
    total_err = sum(r["errors"] for r in execution_runs)
    total_ops = sum(r["total_ops"] for r in execution_runs)
    _write_json(ART_WL_DIR / "execution_summary.json", {
        "generated_at_utc": _utc_now(),
        "total_executed_runs": len(execution_runs),
        "total_ops": total_ops,
        "total_ok": total_ok,
        "total_errors": total_err,
        "elapsed_sec": round(time.perf_counter() - t_all0, 3),
        "runs": execution_runs,
    })
    _write_json(ART_WL_DIR / "workload_manifest.json", {
        "generated_at_utc": _utc_now(),
        "config_path": "configs/workloads.yaml",
        "seed_base": seed_base,
        "datasets": target_datasets,
        "total_templates": tpl_registry["total_templates"],
        "total_executed_runs": len(execution_runs),
        "total_executed_ops": total_ops,
        "total_errors": total_err,
        "snapshot_verification_status": snapshot_verification["status"],
        "provenance_note": "Controlled synthetic workload templates executed against MySQL 8.4; raw logs are OBSERVED_LOG outputs of those controlled executions.",
    })
    _write_csv(ART_MINER_DIR / "query_selectivity_profiles.csv", selectivity_rows)

    print(f"\nWORKLOADS COMPLETE: runs={len(execution_runs)} ops={total_ops} ok={total_ok} err={total_err} sec={time.perf_counter()-t_all0:.2f}")
    return 0 if total_err == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
