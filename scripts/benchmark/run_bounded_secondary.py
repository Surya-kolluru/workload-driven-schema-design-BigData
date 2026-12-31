"""Qualify and execute all 144 BOUNDED_FITTING_EXPLORATORY MongoDB trials (PHASE8_PROTOCOL_V1_1_RESOURCE_SCOPED)."""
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
from schema_mig.benchmark.models import (
    OperationTimingRecord,
    ScheduledTrial,
    TrialTimingSummary,
)
from schema_mig.benchmark.reporting import write_json
from schema_mig.benchmark.resource_monitor import (
    enforce_resource_guardrails,
    sample_resources,
)
from schema_mig.benchmark.snapshot_manager import UndoJournal
from schema_mig.benchmark.throughput import compute_throughput_ops_per_sec
from schema_mig.benchmark.workload_runner import (
    _param_fp,
    _run_mongo_select_timed,
    build_undo_journal_via_dryrun,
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


def _stage_mysql_bounded(
    bounded_manifest: dict[str, Any],
    registry_by_id: dict[str, Any],
    *,
    adm_cache: Path,
    resume: bool,
) -> None:
    adm_cache.mkdir(parents=True, exist_ok=True)
    _ps("start-mysql.ps1")
    try:
        for entry in bounded_manifest["entries"]:
            wid = entry["workload_id"]
            ds = entry["dataset"]
            cf = adm_cache / f"{wid}_bounded60.json.gz"
            if resume and cf.exists():
                continue
            ops_raw = load_schedule_ops(entry["bounded_schedule_path"])
            cat = json.loads((CAT_DIR / f"{ds}.json").read_text(encoding="utf-8"))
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
                    "bounded_schedule_sha256": entry["bounded_schedule_sha256"],
                    "ops_count": len(packed),
                    "ops": packed,
                    "post_table_digests": res["table_digests"],
                },
            )
            print(f"BOUNDED_SQL_CAPTURED: {wid} ({len(packed)} ops, errs={sum(1 for o in packed if o['status'] != 'OK')})")
    finally:
        _ps("stop-mysql.ps1")


def _qualify_bounded_sequence(
    cl: Any,
    scratch_db: str,
    ds: str,
    wid: str,
    lid: str,
    sched_sha: str,
    plan: Any,
    sql_ref: dict[str, Any],
    registry_by_id: dict[str, Any],
) -> dict[str, Any]:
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
        "label": "BOUNDED_FITTING_EXPLORATORY",
        "dataset": ds,
        "workload_id": wid,
        "logical_id": lid,
        "bounded_schedule_sha256": sched_sha,
        "ops_total": len(sql_ref["ops"]),
        "ops_equivalent": ok_ops,
        "mismatches": mismatches,
        "mismatched_tables": bad_tbls,
        "first_error": first_err,
        "status": status,
    }


def _execute_bounded_mongo_trial(
    client: Any,
    scratch_db_name: str,
    trial: ScheduledTrial,
    ops: list[dict[str, Any]],
    primer_op_ids: set[str],
    auto_id_map: dict[str, int | None],
    plan: Any,
    registry_by_id: dict[str, Any],
    undo_journal: UndoJournal | None,
) -> tuple[TrialTimingSummary, list[OperationTimingRecord]]:
    db = client[scratch_db_name]
    res_start = sample_resources(f"{trial.trial_id}_start")

    restore_ms = 0.0
    if not trial.is_pure_read and undo_journal is not None:
        rest_info = undo_journal.restore(db)
        if not rest_info["counts_match_initial"]:
            raise RuntimeError(f"Snapshot restore count mismatch before {trial.trial_id}: {rest_info}")
        restore_ms = float(rest_info["restore_duration_ms"])

    # Bounded deterministic SELECT-only cache primer (<= 12 ops, fixed seed 20260804!)
    t_w0 = time.perf_counter_ns()
    primer_ops = [o for o in ops if o["op_id"] in primer_op_ids and o["operation_type"] == "SELECT"]
    for op in primer_ops:
        qrec = registry_by_id[op["template_id"]]
        params = {k: (int(v) if qrec.parameter_types.get(k) == "int" else v) for k, v in (op.get("params_summary") or {}).items()}
        if qrec.dataset_family == "sakila" and "rental_id" in params:
            params["rental_id"] = int(params["rental_id"])
        spec = dispatch_read_query(qrec.dataset_family, op["template_id"], params, plan)
        _run_mongo_select_timed(db, spec)
    cache_prep_ms = (time.perf_counter_ns() - t_w0) / 1e6

    # Timed bounded 60-op execution (strictly identical timing boundaries!)
    op_records: list[OperationTimingRecord] = []
    start_utc = datetime.now(UTC).isoformat()
    wall_t0 = time.perf_counter_ns()
    read_ops = write_ops = ok_ops = fail_ops = rows_ret_total = rows_mod_total = phys_mut_total = 0

    for op in ops:
        tid = op["template_id"]
        op_type = op["operation_type"]
        qrec = registry_by_id[tid]
        raw_params = op.get("params_summary") or {}
        op_start_utc = datetime.now(UTC).isoformat()
        t0 = time.perf_counter_ns()
        ret_cnt = aff_cnt = phys_cnt = 0
        err_cat: str | None = None
        ok = True
        try:
            params = {k: (int(v) if qrec.parameter_types.get(k) == "int" else v) for k, v in raw_params.items()}
            if qrec.dataset_family == "sakila" and "rental_id" in params:
                params["rental_id"] = int(params["rental_id"])
            if op_type == "SELECT":
                read_ops += 1
                spec = dispatch_read_query(qrec.dataset_family, tid, params, plan)
                ret_cnt, err_cat, _msg = _run_mongo_select_timed(db, spec)
                if err_cat is not None:
                    ok = False
            else:
                write_ops += 1
                op_dt = datetime.fromtimestamp(BASE_EPOCH + int(op["seq_no"]), tz=UTC)
                wres = execute_write_operation(
                    qrec.dataset_family, tid, params, db, plan,
                    deterministic_now_utc=op_dt,
                    assigned_auto_id=auto_id_map.get(op["op_id"]),
                )
                aff_cnt = int(wres.get("logical_affected_rows", 0))
                phys_cnt = int(wres.get("physical_writes_executed", 0))
        except Exception as exc:  # noqa: BLE001
            ok = False
            err_cat = type(exc).__name__

        dur_ns = time.perf_counter_ns() - t0
        if ok:
            ok_ops += 1
        else:
            fail_ops += 1
        rows_ret_total += ret_cnt
        rows_mod_total += aff_cnt
        phys_mut_total += phys_cnt

        op_records.append(
            OperationTimingRecord(
                trial_id=trial.trial_id,
                block_id=trial.block_id,
                experiment_group=trial.experiment_group,
                dataset=trial.dataset,
                strategy_id=trial.strategy_id,
                logical_id=trial.logical_id,
                deployment_group=trial.deployment_group,
                workload_id=trial.workload_id,
                template_id=tid,
                operation_id=op["op_id"],
                operation_position=int(op["seq_no"]),
                operation_type=op_type,
                query_impl_hash=qrec.mql_implementation_hash,
                parameter_fingerprint=_param_fp(raw_params),
                start_timestamp_utc=op_start_utc,
                duration_ns=dur_ns,
                duration_ms=round(dur_ns / 1e6, 5),
                success=ok,
                returned_row_count=ret_cnt,
                logical_affected_rows=aff_cnt,
                physical_document_mutations=phys_cnt,
                error_category=err_cat,
                result_fingerprint=None,
            )
        )

    wall_ns = time.perf_counter_ns() - wall_t0
    end_utc = datetime.now(UTC).isoformat()
    res_end = sample_resources(f"{trial.trial_id}_end")

    if not trial.is_pure_read and undo_journal is not None:
        undo_journal.restore(db)

    wall_ms = wall_ns / 1e6
    summ = TrialTimingSummary(
        trial_id=trial.trial_id,
        block_id=trial.block_id,
        experiment_group=trial.experiment_group,
        dataset=trial.dataset,
        strategy_id=trial.strategy_id,
        logical_id=trial.logical_id,
        deployment_group=trial.deployment_group,
        workload_id=trial.workload_id,
        workload_mix=trial.workload_mix,
        engine="mongodb",
        starting_state_fingerprint=trial.snapshot_fingerprint,
        warmup_passes=len(primer_ops),
        restore_duration_ms=round(restore_ms, 4),
        cache_prep_duration_ms=round(cache_prep_ms, 4),
        start_timestamp_utc=start_utc,
        end_timestamp_utc=end_utc,
        total_ops=len(ops),
        read_ops=read_ops,
        write_ops=write_ops,
        successful_ops=ok_ops,
        failed_ops=fail_ops,
        workload_wall_ns=wall_ns,
        workload_wall_ms=round(wall_ms, 4),
        sum_op_ms=round(sum(r.duration_ms for r in op_records), 4),
        ops_per_sec=compute_throughput_ops_per_sec(len(ops), wall_ms),
        logical_rows_returned=rows_ret_total,
        logical_rows_modified=rows_mod_total,
        physical_document_mutations=phys_mut_total,
        valid_trial=(fail_ops == 0),
        invalidation_reason=None if fail_ops == 0 else f"{fail_ops}_OP_ERRORS",
        ram_free_gb_start=res_start["ram_free_gb"],
        ram_free_gb_end=res_end["ram_free_gb"],
        cpu_pct_avg=res_end["cpu_pct"],
        disk_d_free_gb=res_end["d_free_gb"],
        extra_notes=f"BOUNDED_FITTING_EXPLORATORY (60-op prefix; primer={len(primer_ops)} ops seed=20260804)",
        correctness_verified=True,
    )
    return summ, op_records


def _stage_mongo_bounded(
    bounded_trials: list[dict[str, Any]],
    bounded_manifest: dict[str, Any],
    registry_by_id: dict[str, Any],
    *,
    adm_cache: Path,
    cp_bnd: Path,
    ops_bnd: Path,
    resume: bool,
) -> None:
    ops_bnd.mkdir(parents=True, exist_ok=True)
    _, targets, _ = build_migration_matrix()
    distinct_trials = [t for t in bounded_trials if not t["reused_equivalent_deployment"]]
    scratch_by_pid: dict[str, str] = {}
    for t in distinct_trials:
        pid = t["physical_target_id"]
        if pid not in scratch_by_pid:
            short = pid.split("_")[-1]
            scratch_by_pid[pid] = f"smig_exp_p8_bnd_{t['dataset']}_{short}"

    preserved = ["smig_repro_nw_b1", "smig_test_spool_nw"]
    done_bnd = _load_completed_trials(cp_bnd) if resume else {}
    bounded_by_wid = {e["workload_id"]: e for e in bounded_manifest["entries"]}
    gate_path = ART_BENCH / "secondary_correctness_gate.json"
    eq_rows: list[dict[str, Any]] = []
    if resume and gate_path.exists():
        eq_rows = json.loads(gate_path.read_text(encoding="utf-8")).get("records", [])
    done_eq = {(r["workload_id"], r["logical_id"]) for r in eq_rows if r["status"] == "PASS"}

    _ps("start-mongodb.ps1")
    try:
        ensure_scoped_mig_writer_user([t.target_db_name for t in targets] + preserved + list(scratch_by_pid.values()))
        cl = connect_scoped_mig_writer()
        try:
            print("CLONING_BOUNDED_SCRATCH_DBS:", len(scratch_by_pid))
            plan_by_pid: dict[str, Any] = {}
            for pid, s_db in sorted(scratch_by_pid.items()):
                spec_t = next(t for t in targets if t.physical_target_id == pid)
                plan_by_pid[pid] = _load_plan_for_target(spec_t)[0]
                clone_target_to_scratch(cl, source_db_name=spec_t.target_db_name, scratch_db_name=s_db, physical_fingerprint=spec_t.physical_fingerprint)

            # Build UndoJournals & qualify ALL 48 bounded (workload_id, distinct strategy) pairs!
            combos: dict[tuple[str, str, str], dict[str, Any]] = {}
            for t in distinct_trials:
                combos.setdefault((t["dataset"], t["workload_id"], t["physical_target_id"]), t)

            undo_by_key: dict[tuple[str, str], UndoJournal] = {}
            ops_by_wid: dict[str, list[dict[str, Any]]] = {}
            autoid_by_wid: dict[str, dict[str, int | None]] = {}

            for (_ds, wid, pid), st in sorted(combos.items()):
                be = bounded_by_wid[wid]
                sql_ref = load_sql_cache_entry(adm_cache / f"{wid}_bounded60.json.gz")
                ops_by_wid[wid] = load_schedule_ops(be["bounded_schedule_path"])
                autoid_by_wid[wid] = {o["op_id"]: o.get("lastrowid") for o in sql_ref["ops"]}
                s_db = scratch_by_pid[pid]
                plan = plan_by_pid[pid]

                if not st["is_pure_read"]:
                    uj, dry_info = build_undo_journal_via_dryrun(
                        cl[s_db], ops_by_wid[wid], autoid_by_wid[wid], plan, registry_by_id, base_epoch=BASE_EPOCH,
                    )
                    if not dry_info["counts_match_initial"]:
                        raise RuntimeError(f"Bounded UndoJournal dry-run failed on {wid}/{st['logical_id']}: {dry_info}")
                    undo_by_key[(wid, pid)] = uj

                if (wid, st["logical_id"]) not in done_eq:
                    qres = _qualify_bounded_sequence(
                        cl, s_db, st["dataset"], wid, st["logical_id"], be["bounded_schedule_sha256"], plan, sql_ref, registry_by_id,
                    )
                    eq_rows.append(qres)
                    print(f"QUALIFY_BND: {wid} | {st['logical_id']} -> {qres['status']} ({qres['ops_equivalent']}/{qres['ops_total']}, bad_tbls={len(qres['mismatched_tables'])})")
                    write_json(gate_path, {"label": "BOUNDED_FITTING_EXPLORATORY", "status": "IN_PROGRESS" if qres["status"] == "PASS" else "FAIL", "records": eq_rows})
                    if qres["status"] != "PASS":
                        raise RuntimeError(f"BOUNDED_QUALIFICATION_FAILED: {qres}")
                    if not st["is_pure_read"]:
                        undo_by_key[(wid, pid)].restore(cl[s_db])

            write_json(
                gate_path,
                {
                    "generated_at_utc": datetime.now(UTC).isoformat(),
                    "protocol_id": "PHASE8_PROTOCOL_V1_1_RESOURCE_SCOPED",
                    "label": "BOUNDED_FITTING_EXPLORATORY",
                    "total_qualified": len(eq_rows),
                    "all_passed": all(r["status"] == "PASS" for r in eq_rows),
                    "status": "PASS" if all(r["status"] == "PASS" for r in eq_rows) else "FAIL",
                    "records": eq_rows,
                },
            )

            # Run all 144 bounded secondary trials!
            for idx, td in enumerate(distinct_trials, 1):
                if td["trial_id"] in done_bnd:
                    continue
                enforce_resource_guardrails(min_free_disk_gb=10.0, min_free_ram_gb=1.0)
                t_obj = ScheduledTrial(**{k: v for k, v in td.items() if k in ScheduledTrial.model_fields})
                wid = td["workload_id"]
                pid = td["physical_target_id"]
                primer_ids = set(td["warmup_primer_op_ids"])
                summ, op_recs = _execute_bounded_mongo_trial(
                    cl, scratch_by_pid[pid], t_obj, ops_by_wid[wid], primer_ids, autoid_by_wid[wid], plan_by_pid[pid], registry_by_id, undo_by_key.get((wid, pid)),
                )
                pd.DataFrame([r.model_dump() for r in op_recs]).to_parquet(ops_bnd / f"{t_obj.trial_id}.parquet", index=False, compression="snappy")
                _append_jsonl(cp_bnd, summ.model_dump())
                if idx % 12 == 0 or idx == len(distinct_trials):
                    rn = sample_resources("bnd_progress")
                    print(f"BND_PROGRESS: {idx}/{len(distinct_trials)} last={t_obj.trial_id} wall_ms={summ.workload_wall_ms:.1f} fails={summ.failed_ops} free_ram={rn['ram_free_gb']}GB")

            for pid, s_db in sorted(scratch_by_pid.items()):
                spec_t = next(t for t in targets if t.physical_target_id == pid)
                cleanup_scratch_mongo_db(cl, scratch_db_name=s_db, physical_fingerprint=spec_t.physical_fingerprint)
        finally:
            cl.close()
    finally:
        _ps("stop-mongodb.ps1")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--stage", choices=("all", "mysql", "mongo"), default="all")
    ap.add_argument("--resume", action="store_true")
    args = ap.parse_args()

    bm = json.loads((ART_BENCH / "secondary_bounded_schedule_manifest.json").read_text(encoding="utf-8"))
    rev_sched = json.loads((ART_BENCH / "revised_trial_schedule.json").read_text(encoding="utf-8"))
    bnd_trials = [t for t in rev_sched["trials"] if t["experiment_group"] == "secondary_bounded_exploratory"]
    registry_by_id = {r.template_id: r for r in build_correspondence_registry(include_supplemental=False)}

    adm_cache = ROOT / "runtime" / "tmp" / "benchmark_cache" / "bounded_admission"
    cp_bnd = ROOT / "runtime" / "tmp" / "benchmark_checkpoints" / "mongo_bounded_secondary_trials.jsonl"
    ops_bnd = ROOT / "runtime" / "tmp" / "benchmark_cache" / "mongo_bounded_ops"

    if args.stage in ("all", "mysql"):
        _stage_mysql_bounded(bm, registry_by_id, adm_cache=adm_cache, resume=args.resume)
    if args.stage in ("all", "mongo"):
        _stage_mongo_bounded(bnd_trials, bm, registry_by_id, adm_cache=adm_cache, cp_bnd=cp_bnd, ops_bnd=ops_bnd, resume=args.resume)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
