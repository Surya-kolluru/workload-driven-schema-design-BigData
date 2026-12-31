"""High-resolution sequential MongoDB & MySQL benchmark execution engine (Phase 8 — Sections 11, 12, 13, 15, 32)."""
from __future__ import annotations

import hashlib
import json
import time
from datetime import UTC, datetime
from typing import Any

import pymysql
from pymongo import MongoClient

from queries.mql import dispatch_read_query, execute_write_operation
from schema_mig.benchmark.models import (
    OperationTimingRecord,
    ScheduledTrial,
    TrialTimingSummary,
)
from schema_mig.benchmark.resource_monitor import sample_resources
from schema_mig.benchmark.snapshot_manager import RecordingDatabase, UndoJournal
from schema_mig.benchmark.throughput import compute_throughput_ops_per_sec
from schema_mig.bson_feasibility.type_mapping import SHARED_CODEC_OPTIONS
from schema_mig.datasets.db import PROJECT_ROOT
from schema_mig.verification.models import QueryCorrespondenceRecord
from schema_mig.verification.sql_executor import reset_experimental_mysql_db
from schema_mig.workloads.snapshot import (
    assert_no_canonical_qualifier,
    connect_workload_rw,
)


def _utc_now() -> str:
    return datetime.now(UTC).isoformat()


def _param_fp(params: dict[str, Any]) -> str:
    return hashlib.sha256(json.dumps(params, sort_keys=True, default=str).encode("utf-8")).hexdigest()[:16]


def load_schedule_ops(schedule_path_rel: str) -> list[dict[str, Any]]:
    p = PROJECT_ROOT / schedule_path_rel.replace("\\", "/")
    return [json.loads(ln) for ln in p.read_text(encoding="utf-8").splitlines() if ln.strip()]


def build_undo_journal_via_dryrun(
    real_db: Any,
    ops: list[dict[str, Any]],
    auto_id_map: dict[str, int | None],
    plan: Any,
    registry_by_id: dict[str, QueryCorrespondenceRecord],
    *,
    base_epoch: int = 1767000000,
) -> tuple[UndoJournal, dict[str, Any]]:
    """Run one untimed dry-run pass through `RecordingDatabase` to capture exact before-images, then restore."""
    journal = UndoJournal()
    journal.capture_initial_counts(real_db)
    rec_db = RecordingDatabase(real_db, journal)
    write_errors = 0
    for op in ops:
        if op["operation_type"] == "SELECT":
            continue
        tid = op["template_id"]
        qrec = registry_by_id[tid]
        op_dt = datetime.fromtimestamp(base_epoch + int(op["seq_no"]), tz=UTC)
        params = {k: (int(v) if qrec.parameter_types.get(k) == "int" else v) for k, v in (op.get("params_summary") or {}).items()}
        if qrec.dataset_family == "sakila" and "rental_id" in params:
            params["rental_id"] = int(params["rental_id"])
        try:
            execute_write_operation(
                qrec.dataset_family, tid, params, rec_db, plan,  # type: ignore[arg-type]
                deterministic_now_utc=op_dt,
                assigned_auto_id=auto_id_map.get(op["op_id"]),
            )
        except Exception:  # noqa: BLE001
            write_errors += 1
    rest = journal.restore(real_db)
    return journal, {"dryrun_write_errors": write_errors, **rest}


def _run_mongo_select_timed(
    db: Any,
    spec: Any,
) -> tuple[int, str | None, str | None]:
    col = db.get_collection(spec.collection, codec_options=SHARED_CODEC_OPTIONS)
    try:
        if spec.mode == "find":
            cur = col.find(spec.find_filter, spec.find_projection, collation=spec.collation)
            if spec.find_sort:
                cur = cur.sort(spec.find_sort)
            if spec.find_limit is not None:
                cur = cur.limit(spec.find_limit)
            rows = list(cur)
        elif spec.mode == "aggregate":
            kw: dict[str, Any] = {"allowDiskUse": True}
            if spec.collation is not None:
                kw["collation"] = spec.collation
            rows = list(col.aggregate(spec.pipeline, **kw))
        else:
            raise ValueError(f"Unsupported mode: {spec.mode}")
        return len(rows), None, None
    except Exception as exc:  # noqa: BLE001
        return 0, type(exc).__name__, str(exc)[:240]


def run_mongo_warmup_passes(
    db: Any,
    ops: list[dict[str, Any]],
    plan: Any,
    registry_by_id: dict[str, QueryCorrespondenceRecord],
    *,
    warmup_passes: int,
) -> float:
    """Execute deterministic untimed SELECT-only cache primer passes (never mutating measured starting state!)."""
    t0 = time.perf_counter_ns()
    select_ops = [o for o in ops if o["operation_type"] == "SELECT"]
    for _ in range(warmup_passes):
        for op in select_ops:
            qrec = registry_by_id[op["template_id"]]
            params = {k: (int(v) if qrec.parameter_types.get(k) == "int" else v) for k, v in (op.get("params_summary") or {}).items()}
            if qrec.dataset_family == "sakila" and "rental_id" in params:
                params["rental_id"] = int(params["rental_id"])
            spec = dispatch_read_query(qrec.dataset_family, op["template_id"], params, plan)
            _run_mongo_select_timed(db, spec)
    return (time.perf_counter_ns() - t0) / 1e6


def execute_single_mongo_trial(
    client: MongoClient[dict[str, Any]],
    scratch_db_name: str,
    trial: ScheduledTrial,
    ops: list[dict[str, Any]],
    auto_id_map: dict[str, int | None],
    plan: Any,
    registry_by_id: dict[str, QueryCorrespondenceRecord],
    undo_journal: UndoJournal | None,
    *,
    base_epoch: int = 1767000000,
) -> tuple[TrialTimingSummary, list[OperationTimingRecord]]:
    """Run one complete controlled MongoDB trial using monotonic ns timer and zero proxy overhead."""
    db = client[scratch_db_name]
    res_start = sample_resources(f"{trial.trial_id}_start")

    # 1. Restore exact starting snapshot outside timing interval (mixed workloads only)
    restore_ms = 0.0
    if not trial.is_pure_read and undo_journal is not None:
        rest_info = undo_journal.restore(db)
        if not rest_info["counts_match_initial"]:
            raise RuntimeError(f"Snapshot restore count mismatch before {trial.trial_id}: {rest_info}")
        restore_ms = float(rest_info["restore_duration_ms"])

    # 2. Controlled warm-cache primer (untimed SELECT-only passes)
    cache_prep_ms = run_mongo_warmup_passes(
        db, ops, plan, registry_by_id, warmup_passes=trial.warmup_passes,
    )

    # 3. Timed complete workload execution (logical op includes binding, execution, materialization & maintenance)
    op_records: list[OperationTimingRecord] = []
    start_utc = _utc_now()
    wall_t0 = time.perf_counter_ns()
    read_ops = 0
    write_ops = 0
    ok_ops = 0
    fail_ops = 0
    rows_ret_total = 0
    rows_mod_total = 0
    phys_mut_total = 0

    for op in ops:
        tid = op["template_id"]
        op_type = op["operation_type"]
        qrec = registry_by_id[tid]
        raw_params = op.get("params_summary") or {}
        op_start_utc = _utc_now()
        t0 = time.perf_counter_ns()
        ret_cnt = 0
        aff_cnt = 0
        phys_cnt = 0
        err_cat: str | None = None
        ok = True

        try:
            params = {k: (int(v) if qrec.parameter_types.get(k) == "int" else v) for k, v in raw_params.items()}
            if qrec.dataset_family == "sakila" and "rental_id" in params:
                params["rental_id"] = int(params["rental_id"])

            if op_type == "SELECT":
                read_ops += 1
                spec = dispatch_read_query(qrec.dataset_family, tid, params, plan)
                ret_cnt, err_cat, _err_msg = _run_mongo_select_timed(db, spec)
                if err_cat is not None:
                    ok = False
            else:
                write_ops += 1
                op_dt = datetime.fromtimestamp(base_epoch + int(op["seq_no"]), tz=UTC)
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
    end_utc = _utc_now()
    res_end = sample_resources(f"{trial.trial_id}_end")

    # 4. Post-trial restore back to pristine starting snapshot for clean handoff
    if not trial.is_pure_read and undo_journal is not None:
        undo_journal.restore(db)

    wall_ms = wall_ns / 1e6
    sum_op_ms = sum(r.duration_ms for r in op_records)
    summary = TrialTimingSummary(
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
        warmup_passes=trial.warmup_passes,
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
        sum_op_ms=round(sum_op_ms, 4),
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
        correctness_verified=True,
    )
    return summary, op_records


def execute_single_mysql_trial(
    trial: ScheduledTrial,
    ops: list[dict[str, Any]],
    registry_by_id: dict[str, QueryCorrespondenceRecord],
    *,
    base_epoch: int = 1767000000,
) -> tuple[TrialTimingSummary, list[OperationTimingRecord]]:
    """Execute one controlled MySQL 8.4 relational reference trial against isolated `*_exp` DB."""
    res_start = sample_resources(f"{trial.trial_id}_start")
    t_rest0 = time.perf_counter_ns()
    if not trial.is_pure_read:
        reset_experimental_mysql_db(trial.dataset)
    restore_ms = (time.perf_counter_ns() - t_rest0) / 1e6

    conn = connect_workload_rw(f"{trial.dataset}_exp")
    op_records: list[OperationTimingRecord] = []
    try:
        # Ensure general_log is OFF during timed execution
        with conn.cursor() as cur:
            cur.execute("SELECT @@global.general_log")
            gl_val = str(cur.fetchone()[0])
            if gl_val.upper() not in ("0", "OFF"):
                raise RuntimeError(f"MySQL general_log must be OFF during benchmark timing, got '{gl_val}'")

        # Untimed SELECT-only warm-up passes
        t_w0 = time.perf_counter_ns()
        sel_ops = [o for o in ops if o["operation_type"] == "SELECT"]
        with conn.cursor() as cur:
            for _ in range(trial.warmup_passes):
                for op in sel_ops:
                    assert_no_canonical_qualifier(op["sql_text"])
                    cur.execute(op["sql_text"])
                    cur.fetchall()
        cache_prep_ms = (time.perf_counter_ns() - t_w0) / 1e6

        start_utc = _utc_now()
        wall_t0 = time.perf_counter_ns()
        read_ops = 0
        write_ops = 0
        ok_ops = 0
        fail_ops = 0
        rows_ret = 0
        rows_mod = 0

        with conn.cursor() as cur:
            for op in ops:
                sql_txt = op["sql_text"]
                assert_no_canonical_qualifier(sql_txt)
                op_type = op["operation_type"]
                tid = op["template_id"]
                qrec = registry_by_id[tid]
                op_start_utc = _utc_now()
                t0 = time.perf_counter_ns()
                rc = 0
                ac = 0
                ok = True
                err_cat: str | None = None
                try:
                    if op_type == "SELECT":
                        read_ops += 1
                        cur.execute(sql_txt)
                        rc = len(cur.fetchall())
                    else:
                        write_ops += 1
                        cur.execute(f"SET TIMESTAMP = {base_epoch + int(op['seq_no'])}")
                        ac = int(cur.execute(sql_txt) or 0)
                        conn.commit()
                except pymysql.MySQLError as exc:
                    ok = False
                    err_cat = type(exc).__name__
                    conn.rollback()
                dur_ns = time.perf_counter_ns() - t0
                if ok:
                    ok_ops += 1
                else:
                    fail_ops += 1
                rows_ret += rc
                rows_mod += ac
                op_records.append(
                    OperationTimingRecord(
                        trial_id=trial.trial_id,
                        block_id=trial.block_id,
                        experiment_group=trial.experiment_group,
                        dataset=trial.dataset,
                        strategy_id="MYSQL_REF",
                        logical_id=trial.logical_id,
                        deployment_group=trial.deployment_group,
                        workload_id=trial.workload_id,
                        template_id=tid,
                        operation_id=op["op_id"],
                        operation_position=int(op["seq_no"]),
                        operation_type=op_type,
                        query_impl_hash=qrec.sql_statement_hash,
                        parameter_fingerprint=_param_fp(op.get("params_summary") or {}),
                        start_timestamp_utc=op_start_utc,
                        duration_ns=dur_ns,
                        duration_ms=round(dur_ns / 1e6, 5),
                        success=ok,
                        returned_row_count=rc,
                        logical_affected_rows=ac,
                        physical_document_mutations=ac,
                        error_category=err_cat,
                    )
                )
        wall_ns = time.perf_counter_ns() - wall_t0
        end_utc = _utc_now()
    finally:
        conn.close()

    res_end = sample_resources(f"{trial.trial_id}_end")
    wall_ms = wall_ns / 1e6
    summary = TrialTimingSummary(
        trial_id=trial.trial_id,
        block_id=trial.block_id,
        experiment_group=trial.experiment_group,
        dataset=trial.dataset,
        strategy_id="MYSQL_REF",
        logical_id=trial.logical_id,
        deployment_group=trial.deployment_group,
        workload_id=trial.workload_id,
        workload_mix=trial.workload_mix,
        engine="mysql",
        starting_state_fingerprint=trial.snapshot_fingerprint,
        warmup_passes=trial.warmup_passes,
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
        logical_rows_returned=rows_ret,
        logical_rows_modified=rows_mod,
        physical_document_mutations=rows_mod,
        valid_trial=(fail_ops == 0),
        invalidation_reason=None if fail_ops == 0 else f"{fail_ops}_SQL_ERRORS",
        ram_free_gb_start=res_start["ram_free_gb"],
        ram_free_gb_end=res_end["ram_free_gb"],
        cpu_pct_avg=res_end["cpu_pct"],
        disk_d_free_gb=res_end["d_free_gb"],
        correctness_verified=True,
    )
    return summary, op_records
