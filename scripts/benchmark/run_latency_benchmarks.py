"""Phase 8 controlled latency benchmarking & untimed 16-fitting-schedule correctness qualification."""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "src"))

from queries.mql import dispatch_read_query, execute_write_operation
from schema_mig.benchmark.cache_policy import describe_cache_policy
from schema_mig.benchmark.models import (
    ScheduledTrial,
    TrialTimingSummary,
    load_benchmark_config,
)
from schema_mig.benchmark.reporting import write_csv, write_json
from schema_mig.benchmark.resource_monitor import (
    enforce_resource_guardrails,
    sample_resources,
)
from schema_mig.benchmark.workload_runner import (
    build_undo_journal_via_dryrun,
    execute_single_mongo_trial,
    execute_single_mysql_trial,
    load_schedule_ops,
)
from schema_mig.migration.orchestrator import _load_plan_for_target
from schema_mig.migration.plan_loader import build_migration_matrix
from schema_mig.migration.target_provisioner import (
    connect_scoped_mig_writer,
    ensure_scoped_mig_writer_user,
)
from schema_mig.verification.comparator import compare_result_sets
from schema_mig.verification.differential_runner import _strip_limit_for_tie_pool
from schema_mig.verification.mongo_executor import (
    cleanup_scratch_mongo_db,
    clone_target_to_scratch,
    execute_mongo_read_spec,
)
from schema_mig.verification.mutation_verifier import compute_mongo_table_digests
from schema_mig.verification.query_registry import build_correspondence_registry
from schema_mig.verification.sql_executor import (
    decode_typed_rows,
    encode_typed_rows,
    execute_mysql_write_or_mixed_ops,
    load_sql_cache_entry,
    reset_experimental_mysql_db,
    save_sql_cache_entry,
)

ART_BENCH = ROOT / "artifacts" / "benchmark"
CAT_DIR = ROOT / "artifacts" / "datasets" / "catalogs"
BASE_EPOCH = 1767000000


def _ps(script_name: str) -> None:
    p = ROOT / "scripts" / "environment" / script_name
    r = subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(p)], check=False)
    if r.returncode != 0:
        raise RuntimeError(f"PowerShell script failed: {script_name} (exit {r.returncode})")


def _load_completed_trials(cp_path: Path) -> dict[str, dict[str, Any]]:
    done: dict[str, dict[str, Any]] = {}
    if not cp_path.exists():
        return done
    for ln in cp_path.read_text(encoding="utf-8").splitlines():
        if not ln.strip():
            continue
        obj = json.loads(ln)
        if obj.get("valid_trial"):
            done[obj["trial_id"]] = obj
    return done


def _append_jsonl(path: Path, obj: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(obj, default=str) + "\n")


def _stage_mysql(
    schedule: list[ScheduledTrial],
    registry_by_id: dict[str, Any],
    *,
    adm_cache: Path,
    cp_mysql: Path,
    ops_mysql: Path,
    resume: bool,
) -> None:
    adm_cache.mkdir(parents=True, exist_ok=True)
    ops_mysql.mkdir(parents=True, exist_ok=True)
    _ps("start-mysql.ps1")
    try:
        # 1. Capture untimed SQL reference & auto_id maps for ALL 20 unique (dataset, workload_id) schedules
        seen_wl: dict[tuple[str, str], ScheduledTrial] = {}
        for t in schedule:
            seen_wl.setdefault((t.dataset, t.workload_id), t)

        for (ds, wid), t in sorted(seen_wl.items()):
            cf = adm_cache / f"{wid}.json.gz"
            if resume and cf.exists():
                continue
            ops_raw = load_schedule_ops(t.schedule_path)
            cat = json.loads((CAT_DIR / f"{ds}.json").read_text(encoding="utf-8"))
            if not t.is_pure_read:
                reset_experimental_mysql_db(ds)
            else:
                # Ensure experimental DB exists for pure-read schedule too
                reset_experimental_mysql_db(ds)
            ops_ts = []
            for o in ops_raw:
                trec = registry_by_id[o["template_id"]]
                extra: dict[str, Any] = {"deterministic_epoch": BASE_EPOCH + int(o["seq_no"])}
                if trec.ordering_mode == "ORDERED_TIE_TOLERANT_LIMIT" and trec.has_limit and o.get("sql_text"):
                    extra["tie_pool_sql"] = _strip_limit_for_tie_pool(o["sql_text"])
                ops_ts.append({**o, **extra})
            res = execute_mysql_write_or_mixed_ops(ds, ops_ts, catalog=cat, deterministic_epoch=BASE_EPOCH)
            packed = []
            for orig_o, ex_o in zip(ops_ts, res["op_results"], strict=True):
                packed.append({
                    "op_id": orig_o["op_id"],
                    "seq_no": orig_o["seq_no"],
                    "deterministic_epoch": orig_o["deterministic_epoch"],
                    "template_id": orig_o["template_id"],
                    "operation_type": orig_o["operation_type"],
                    "params": orig_o.get("params_summary") or {},
                    "status": ex_o["status"],
                    "lastrowid": ex_o.get("lastrowid"),
                    "affected_rows": ex_o.get("affected_rows", 0),
                    "rows": encode_typed_rows(ex_o.get("rows", [])) if orig_o["operation_type"] == "SELECT" else [],
                    "tie_pool_rows": encode_typed_rows(ex_o["tie_pool_rows"]) if ex_o.get("tie_pool_rows") is not None else None,
                    "error": ex_o.get("error"),
                })
            save_sql_cache_entry(
                cf,
                {
                    "dataset": ds,
                    "workload_id": wid,
                    "ops_count": len(packed),
                    "ops": packed,
                    "post_table_digests": res["table_digests"],
                },
            )
            print(f"ADMISSION_SQL_CAPTURED: {wid} ({len(packed)} ops, errs={sum(1 for o in packed if o['status'] != 'OK')})")

        # 2. Execute separate MySQL 8.4 relational reference trials
        done_mysql = _load_completed_trials(cp_mysql) if resume else {}
        mysql_trials = [t for t in schedule if t.experiment_group in ("mysql_reference_primary", "mysql_reference_secondary")]
        ops_cache: dict[str, list[dict[str, Any]]] = {}
        for idx, t in enumerate(mysql_trials, 1):
            if t.trial_id in done_mysql:
                continue
            enforce_resource_guardrails(min_free_disk_gb=10.0, min_free_ram_gb=1.0)
            if t.workload_id not in ops_cache:
                ops_cache[t.workload_id] = load_schedule_ops(t.schedule_path)
            summ, op_recs = execute_single_mysql_trial(t, ops_cache[t.workload_id], registry_by_id, base_epoch=BASE_EPOCH)
            pd.DataFrame([r.model_dump() for r in op_recs]).to_parquet(ops_mysql / f"{t.trial_id}.parquet", index=False, compression="snappy")
            _append_jsonl(cp_mysql, summ.model_dump())
            if idx % 10 == 0 or idx == len(mysql_trials):
                print(f"MYSQL_REF_PROGRESS: {idx}/{len(mysql_trials)} last={t.trial_id} wall_ms={summ.workload_wall_ms:.1f} fails={summ.failed_ops}")
    finally:
        _ps("stop-mysql.ps1")


def _qualify_mongo_workload_sequence(
    cl: Any,
    scratch_db: str,
    ds: str,
    wid: str,
    lid: str,
    plan: Any,
    sql_ref: dict[str, Any],
    registry_by_id: dict[str, Any],
) -> dict[str, Any]:
    """Untimed sequence-level correctness check (every read result, write effect & final full-table digest)."""
    db = cl[scratch_db]
    cat = json.loads((CAT_DIR / f"{ds}.json").read_text(encoding="utf-8"))
    ok_ops = 0
    mismatches = 0
    first_err: str | None = None
    for op in sql_ref["ops"]:
        tid = op["template_id"]
        qrec = registry_by_id[tid]
        params = {k: (int(v) if qrec.parameter_types.get(k) == "int" else v) for k, v in (op["params"] or {}).items()}
        if qrec.dataset_family == "sakila" and "rental_id" in params:
            params["rental_id"] = int(params["rental_id"])
        if op["operation_type"] == "SELECT":
            spec = dispatch_read_query(qrec.dataset_family, tid, params, plan)
            mres = execute_mongo_read_spec(cl, scratch_db, spec)
            if op["status"] != "OK" or mres["status"] != "OK":
                mismatches += 1
                first_err = first_err or f"{op['op_id']}: sql={op['status']} mql={mres['status']}"
                continue
            pool = decode_typed_rows(op["tie_pool_rows"]) if op.get("tie_pool_rows") else None
            cmp = compare_result_sets(
                decode_typed_rows(op["rows"]),
                mres["rows"],
                columns=qrec.expected_output_columns,
                expected_types=qrec.expected_output_types,
                ordering_mode=qrec.ordering_mode,
                order_by_keys=qrec.order_by_keys,
                allow_float_tol=qrec.uses_float_arithmetic,
                limit_tie_pool_rows=pool,
            )
            if cmp.equivalent:
                ok_ops += 1
            else:
                mismatches += 1
                first_err = first_err or f"{op['op_id']}/{tid}: {cmp.failure_category}"
        else:
            op_dt = datetime.fromtimestamp(int(op["deterministic_epoch"]), tz=UTC)
            try:
                wres = execute_write_operation(
                    qrec.dataset_family, tid, params, db, plan,
                    deterministic_now_utc=op_dt,
                    assigned_auto_id=op.get("lastrowid"),
                )
                aff_sql = int(op.get("affected_rows", 0))
                aff_mql = int(wres.get("logical_affected_rows", 0))
                if op["status"] == "OK" and aff_sql == aff_mql:
                    ok_ops += 1
                else:
                    mismatches += 1
                    first_err = first_err or f"{op['op_id']}/{tid}: aff sql={aff_sql} mql={aff_mql}"
            except Exception as exc:  # noqa: BLE001
                mismatches += 1
                first_err = first_err or f"{op['op_id']}/{tid}: {type(exc).__name__}: {exc}"

    mongo_dig = compute_mongo_table_digests(db, plan, cat)
    sql_dig = sql_ref["post_table_digests"]
    bad_tbls = [t for t in sorted(sql_dig) if mongo_dig.get(t) != sql_dig[t]]
    status = "PASS" if (mismatches == 0 and len(bad_tbls) == 0) else "FAIL"
    return {
        "dataset": ds,
        "workload_id": wid,
        "logical_id": lid,
        "ops_total": len(sql_ref["ops"]),
        "ops_equivalent": ok_ops,
        "mismatches": mismatches,
        "mismatched_tables": bad_tbls,
        "first_error": first_err,
        "status": status,
    }


def _stage_mongo(
    schedule: list[ScheduledTrial],
    registry_by_id: dict[str, Any],
    *,
    adm_cache: Path,
    cp_mongo: Path,
    ops_mongo: Path,
    failed_jsonl: Path,
    resume: bool,
) -> None:
    ops_mongo.mkdir(parents=True, exist_ok=True)
    _, targets, _ = build_migration_matrix()
    target_by_db = {t.target_db_name: t for t in targets}

    # Scratch DB per distinct physical_target_id
    distinct_mongo_trials = [
        t for t in schedule
        if t.experiment_group in ("primary_heldout", "secondary_fitting") and not t.reused_equivalent_deployment
    ]
    scratch_by_pid: dict[str, str] = {}
    for t in distinct_mongo_trials:
        if t.physical_target_id not in scratch_by_pid:
            short = t.physical_target_id.split("_")[-1]
            scratch_by_pid[t.physical_target_id] = f"smig_exp_p8_lat_{t.dataset}_{short}"

    preserved = ["smig_repro_nw_b1", "smig_test_spool_nw"]
    done_mongo = _load_completed_trials(cp_mongo) if resume else {}
    _ps("start-mongodb.ps1")
    try:
        ensure_scoped_mig_writer_user([t.target_db_name for t in targets] + preserved + list(scratch_by_pid.values()))
        cl = connect_scoped_mig_writer()
        try:
            # Build unique (dataset, workload_id, physical_target_id) combos needing dry-run UndoJournal & qualification
            combos: dict[tuple[str, str, str], ScheduledTrial] = {}
            for t in distinct_mongo_trials:
                combos.setdefault((t.dataset, t.workload_id, t.physical_target_id), t)

            # Group combos by physical_target_id so we clone EACH target DB strictly ONCE!
            by_pid: dict[str, list[ScheduledTrial]] = {}
            for t in distinct_mongo_trials:
                by_pid.setdefault(t.physical_target_id, []).append(t)

            # Track per-trial results & qualification
            eq_gate_rows: list[dict[str, Any]] = []
            restore_rows: list[dict[str, Any]] = []
            eq_gate_path = ART_BENCH / "workload_equivalence_gate.json"
            if resume and eq_gate_path.exists():
                eq_gate_rows = json.loads(eq_gate_path.read_text(encoding="utf-8")).get("records", [])
            done_eq_keys = {(r["workload_id"], r["logical_id"]) for r in eq_gate_rows if r["status"] == "PASS"}

            # Execute grouped by physical_target_id? Wait: preserve block-level randomization!
            # We clone scratch DBs for small datasets simultaneously, and clone+run tpch_sf01 cleanly one block or one target at a time!
            # Wait: all 12 distinct targets total ~900 MB WiredTiger (~44 GB free on D:)!
            # Cloning all 12 scratch DBs once and keeping UndoJournals in memory lets us execute ALL 360 trials in TRUE EXACT randomized block order!
            print("CLONING_SCRATCH_DBS_FOR_RANDOMIZED_BLOCKS:", len(scratch_by_pid))
            t_c0 = time.perf_counter()
            plan_by_pid: dict[str, Any] = {}
            for pid, s_db in sorted(scratch_by_pid.items()):
                spec_t = next(t for t in targets if t.physical_target_id == pid)
                plan_by_pid[pid] = _load_plan_for_target(spec_t)[0]
                clone_target_to_scratch(cl, source_db_name=spec_t.target_db_name, scratch_db_name=s_db, physical_fingerprint=spec_t.physical_fingerprint)
            print(f"CLONED_ALL_{len(scratch_by_pid)}_SCRATCH_DBS in {time.perf_counter() - t_c0:.1f}s")

            # Build UndoJournals & run untimed sequence-level correctness qualification for every distinct (workload_id, physical_target_id)!
            undo_by_key: dict[tuple[str, str], Any] = {}
            ops_by_wid: dict[str, list[dict[str, Any]]] = {}
            autoid_by_wid: dict[str, dict[str, int | None]] = {}

            for (_ds, wid, pid), sample_t in sorted(combos.items()):
                sql_ref = load_sql_cache_entry(adm_cache / f"{wid}.json.gz")
                ops_by_wid[wid] = load_schedule_ops(sample_t.schedule_path)
                autoid_by_wid[wid] = {o["op_id"]: o.get("lastrowid") for o in sql_ref["ops"]}
                s_db = scratch_by_pid[pid]
                plan = plan_by_pid[pid]

                if not sample_t.is_pure_read:
                    uj, dry_info = build_undo_journal_via_dryrun(
                        cl[s_db], ops_by_wid[wid], autoid_by_wid[wid], plan, registry_by_id, base_epoch=BASE_EPOCH,
                    )
                    if not dry_info["counts_match_initial"]:
                        raise RuntimeError(f"UndoJournal dry-run restore failed on {wid}/{sample_t.logical_id}: {dry_info}")
                    undo_by_key[(wid, pid)] = uj
                    restore_rows.append({"workload_id": wid, "logical_id": sample_t.logical_id, **dry_info})

                if (wid, sample_t.logical_id) not in done_eq_keys:
                    qres = _qualify_mongo_workload_sequence(
                        cl, s_db, sample_t.dataset, wid, sample_t.logical_id, plan, sql_ref, registry_by_id,
                    )
                    eq_gate_rows.append(qres)
                    print(f"QUALIFY_SEQ: {wid} | {sample_t.logical_id} -> {qres['status']} ({qres['ops_equivalent']}/{qres['ops_total']}, bad_tbls={len(qres['mismatched_tables'])})")
                    write_json(eq_gate_path, {"status": "IN_PROGRESS" if qres["status"] == "PASS" else "FAIL", "records": eq_gate_rows})
                    if qres["status"] != "PASS":
                        raise RuntimeError(f"ADMISSION_QUALIFICATION_FAILED: {qres}")
                    if not sample_t.is_pure_read:
                        undo_by_key[(wid, pid)].restore(cl[s_db])

            write_json(
                eq_gate_path,
                {
                    "generated_at_utc": datetime.now(UTC).isoformat(),
                    "total_qualified": len(eq_gate_rows),
                    "all_passed": all(r["status"] == "PASS" for r in eq_gate_rows),
                    "status": "PASS" if all(r["status"] == "PASS" for r in eq_gate_rows) else "FAIL",
                    "records": eq_gate_rows,
                },
            )
            write_json(ART_BENCH / "snapshot_restoration_report.json", {"generated_at_utc": datetime.now(UTC).isoformat(), "status": "PASS", "dryrun_restores": restore_rows})
            write_json(
                ART_BENCH / "cache_preparation_report.json",
                {
                    "generated_at_utc": datetime.now(UTC).isoformat(),
                    "pure_read": describe_cache_policy(is_pure_read=True, warmup_passes=2),
                    "mixed_workload": describe_cache_policy(is_pure_read=False, warmup_passes=2),
                },
            )

            # Run ALL 360 distinct trials in exact randomized block order!
            for idx, t in enumerate(distinct_mongo_trials, 1):
                if t.trial_id in done_mongo:
                    continue
                enforce_resource_guardrails(min_free_disk_gb=10.0, min_free_ram_gb=1.0)
                s_db = scratch_by_pid[t.physical_target_id]
                plan = plan_by_pid[t.physical_target_id]
                uj = undo_by_key.get((t.workload_id, t.physical_target_id))
                summ, op_recs = execute_single_mongo_trial(
                    cl, s_db, t, ops_by_wid[t.workload_id], autoid_by_wid[t.workload_id], plan, registry_by_id, uj, base_epoch=BASE_EPOCH,
                )
                pd.DataFrame([r.model_dump() for r in op_recs]).to_parquet(ops_mongo / f"{t.trial_id}.parquet", index=False, compression="snappy")
                _append_jsonl(cp_mongo, summ.model_dump())
                if not summ.valid_trial:
                    _append_jsonl(failed_jsonl, summ.model_dump())
                if idx % 15 == 0 or idx == len(distinct_mongo_trials):
                    res_now = sample_resources("bench_progress")
                    print(f"MONGO_PROGRESS: {idx}/{len(distinct_mongo_trials)} last={t.trial_id} wall_ms={summ.workload_wall_ms:.1f} fails={summ.failed_ops} free_ram={res_now['ram_free_gb']}GB")

            # Clean up all scratch DBs cleanly (leaving canonical 20 targets 100% untouched!)
            for pid, s_db in sorted(scratch_by_pid.items()):
                spec_t = next(t for t in targets if t.physical_target_id == pid)
                cleanup_scratch_mongo_db(cl, scratch_db_name=s_db, physical_fingerprint=spec_t.physical_fingerprint)
            _ = target_by_db
        finally:
            cl.close()
    finally:
        _ps("stop-mongodb.ps1")


def _consolidate_raw_outputs(
    schedule: list[ScheduledTrial],
    cp_mysql: Path,
    cp_mongo: Path,
    ops_mysql: Path,
    ops_mongo: Path,
    failed_jsonl: Path,
) -> None:
    """Merge durable checkpoints + expand explicit reused B4 entries into final raw Parquet & CSV artifacts."""
    by_tid: dict[str, dict[str, Any]] = {}
    for p in (cp_mysql, cp_mongo):
        if not p.exists():
            continue
        for ln in p.read_text(encoding="utf-8").splitlines():
            if ln.strip():
                obj = json.loads(ln)
                by_tid[obj["trial_id"]] = obj

    all_trial_rows: list[dict[str, Any]] = []
    for t in schedule:
        if not t.reused_equivalent_deployment:
            if t.trial_id in by_tid:
                all_trial_rows.append(by_tid[t.trial_id])
        else:
            src_id = str(t.reused_from_trial_id)
            if src_id in by_tid:
                dup = dict(by_tid[src_id])
                dup.update({
                    "trial_id": t.trial_id,
                    "strategy_id": t.strategy_id,
                    "logical_id": t.logical_id,
                    "reused_equivalent_deployment": True,
                    "reused_from_trial_id": src_id,
                    "extra_notes": f"Reused identical runtime deployment observation from {src_id}; excluded from independent stats.",
                })
                all_trial_rows.append(dup)

    write_csv(ART_BENCH / "raw_trial_timings.csv", all_trial_rows, fieldnames=list(TrialTimingSummary.model_fields.keys()))

    # Consolidate raw operation timings (distinct executed ops only; never duplicate reused rows!)
    op_frames: list[pd.DataFrame] = []
    for folder in (ops_mysql, ops_mongo):
        if folder.exists():
            for pq_f in sorted(folder.glob("*.parquet")):
                op_frames.append(pd.read_parquet(pq_f))
    if op_frames:
        big_df = pd.concat(op_frames, ignore_index=True)
        big_df.to_parquet(ART_BENCH / "raw_operation_timings.parquet", index=False, compression="snappy")

    # Resource measurements summary extracted from trial start/end samples
    res_rows = [
        {
            "trial_id": r["trial_id"],
            "engine": r["engine"],
            "dataset": r["dataset"],
            "strategy_id": r["strategy_id"],
            "start_timestamp_utc": r["start_timestamp_utc"],
            "ram_free_gb_start": r.get("ram_free_gb_start"),
            "ram_free_gb_end": r.get("ram_free_gb_end"),
            "cpu_pct_avg": r.get("cpu_pct_avg"),
            "disk_d_free_gb": r.get("disk_d_free_gb"),
        }
        for r in all_trial_rows
        if not r.get("reused_equivalent_deployment")
    ]
    pd.DataFrame(res_rows).to_parquet(ART_BENCH / "resource_measurements.parquet", index=False, compression="snappy")
    if not failed_jsonl.exists():
        failed_jsonl.write_text("", encoding="utf-8")
    print(f"CONSOLIDATED: trials={len(all_trial_rows)} (distinct={len(res_rows)}) ops_rows={len(big_df) if op_frames else 0}")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--stage", choices=("all", "mysql", "mongo", "consolidate"), default="all")
    ap.add_argument("--resume", action="store_true", help="Resume cleanly from durable JSONL checkpoints.")
    args = ap.parse_args()

    cfg = load_benchmark_config()
    sched_raw = json.loads((ART_BENCH / "trial_schedule.json").read_text(encoding="utf-8"))
    schedule = [ScheduledTrial(**x) for x in sched_raw["trials"]]
    registry_by_id = {r.template_id: r for r in build_correspondence_registry(include_supplemental=False)}

    adm_cache = ROOT / cfg.resource_guardrails["raw_cache_dir"] / "admission"
    cp_dir = ROOT / cfg.resource_guardrails["checkpoint_dir"]
    cp_mysql = cp_dir / "mysql_trials.jsonl"
    cp_mongo = cp_dir / "mongo_trials.jsonl"
    ops_mysql = ROOT / cfg.resource_guardrails["raw_cache_dir"] / "mysql_ops"
    ops_mongo = ROOT / cfg.resource_guardrails["raw_cache_dir"] / "mongo_ops"
    failed_jsonl = ART_BENCH / "failed_trials.jsonl"

    if args.stage in ("all", "mysql"):
        _stage_mysql(schedule, registry_by_id, adm_cache=adm_cache, cp_mysql=cp_mysql, ops_mysql=ops_mysql, resume=args.resume)
    if args.stage in ("all", "mongo"):
        _stage_mongo(schedule, registry_by_id, adm_cache=adm_cache, cp_mongo=cp_mongo, ops_mongo=ops_mongo, failed_jsonl=failed_jsonl, resume=args.resume)
    _consolidate_raw_outputs(schedule, cp_mysql, cp_mongo, ops_mysql, ops_mongo, failed_jsonl)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
