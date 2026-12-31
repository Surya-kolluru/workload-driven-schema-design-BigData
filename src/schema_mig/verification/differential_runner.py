"""Sequential low-RAM differential SQL/MQL read & held-out verification runner (Phase 7 — Sections 17, 21)."""
from __future__ import annotations

import json
import re
import time
from datetime import UTC, datetime
from typing import Any

from pymongo import MongoClient

from queries.mql import dispatch_read_query, execute_write_operation
from schema_mig.datasets.db import PROJECT_ROOT, connect_readonly
from schema_mig.migration.orchestrator import _load_plan_for_target
from schema_mig.migration.plan_loader import build_migration_matrix
from schema_mig.migration.target_provisioner import connect_scoped_mig_writer
from schema_mig.verification.comparator import compare_result_sets
from schema_mig.verification.models import (
    DifferentialCaseResult,
    ParameterCase,
    QueryCorrespondenceRecord,
    VerificationConfig,
)
from schema_mig.verification.mongo_executor import (
    cleanup_scratch_mongo_db,
    clone_target_to_scratch,
    execute_mongo_read_spec,
    grant_scratch_dbs_to_mig_writer,
)
from schema_mig.verification.mutation_verifier import compute_mongo_table_digests
from schema_mig.verification.snapshot_guard import capture_mysql_canonical_snapshots
from schema_mig.verification.sql_executor import (
    decode_typed_rows,
    encode_typed_rows,
    execute_mysql_read_query,
    execute_mysql_write_or_mixed_ops,
    load_sql_cache_entry,
    reset_experimental_mysql_db,
    save_sql_cache_entry,
)

SCHEDULES_ROOT = PROJECT_ROOT / "data" / "workloads" / "schedules"
CAT_DIR = PROJECT_ROOT / "artifacts" / "datasets" / "catalogs"
ART_OPT = PROJECT_ROOT / "artifacts" / "optimizer"


_LIMIT_TAIL_RE = re.compile(r"\s+LIMIT\s+\d+\s*$", re.IGNORECASE)


def _strip_limit_for_tie_pool(sql_str: str) -> str:
    return _LIMIT_TAIL_RE.sub("", sql_str.strip())


def stage_a_capture_read_references(
    cases: list[ParameterCase],
    registry_by_id: dict[str, QueryCorrespondenceRecord],
    cfg: VerificationConfig,
) -> dict[str, Any]:
    """MySQL Stage A: verify immutable snapshots, execute all read parameter cases, cache typed outputs on D:."""
    cache_dir = PROJECT_ROOT / cfg.execution["cache_root"] / "read_refs"
    cache_dir.mkdir(parents=True, exist_ok=True)
    pre_snap = capture_mysql_canonical_snapshots()
    if pre_snap["status"] != "PASS":
        raise RuntimeError(f"Canonical snapshot pre-check failed: {pre_snap['status']}")

    by_ds: dict[str, list[ParameterCase]] = {}
    for c in cases:
        by_ds.setdefault(c.dataset, []).append(c)

    ok_cnt = 0
    err_cnt = 0
    for ds, ds_cases in sorted(by_ds.items()):
        conn = connect_readonly(ds)
        try:
            for pc in ds_cases:
                rec = registry_by_id[pc.template_id]
                res = execute_mysql_read_query(ds, rec.sql_template, pc.parameters, conn=conn)
                tie_pool: list[dict[str, Any]] | None = None
                if res["status"] == "OK" and rec.ordering_mode == "ORDERED_TIE_TOLERANT_LIMIT" and rec.has_limit and res["row_count"] > 0:
                    pool_res = execute_mysql_read_query(ds, _strip_limit_for_tie_pool(rec.sql_template), pc.parameters, conn=conn)
                    if pool_res["status"] == "OK":
                        tie_pool = pool_res["rows"]
                if res["status"] == "OK":
                    ok_cnt += 1
                else:
                    err_cnt += 1
                save_sql_cache_entry(
                    cache_dir / f"{pc.case_id}.json.gz",
                    {
                        "case_id": pc.case_id,
                        "dataset": ds,
                        "template_id": pc.template_id,
                        "sql_sha256": rec.sql_statement_hash,
                        "status": res["status"],
                        "columns": res["columns"],
                        "rows": encode_typed_rows(res["rows"]),
                        "tie_pool_rows": encode_typed_rows(tie_pool) if tie_pool is not None else None,
                        "row_count": res["row_count"],
                        "duration_ms": res["duration_ms"],
                        "error": res["error"],
                    },
                )
        finally:
            conn.close()

    post_snap = capture_mysql_canonical_snapshots()
    if post_snap["status"] != "PASS":
        raise RuntimeError("Canonical snapshot changed after read capture!")
    return {
        "total_read_cases_captured": len(cases),
        "ok": ok_cnt,
        "errors": err_cnt,
        "pre_snapshot": pre_snap,
        "post_snapshot": post_snap,
    }


def stage_b_evaluate_read_matrix(
    cases: list[ParameterCase],
    registry_by_id: dict[str, QueryCorrespondenceRecord],
    cfg: VerificationConfig,
    *,
    client: MongoClient[dict[str, Any]] | None = None,
) -> tuple[list[DifferentialCaseResult], list[dict[str, Any]]]:
    """MongoDB Stage B: run every applicable read case directly against all 20 deployed targets."""
    cache_dir = PROJECT_ROOT / cfg.execution["cache_root"] / "read_refs"
    abs_tol = float(cfg.numeric_tolerance_policy["float_comparison"]["abs_tol"])
    rel_tol = float(cfg.numeric_tolerance_policy["float_comparison"]["rel_tol"])
    max_ex = int(cfg.execution["max_mismatch_examples_per_case"])
    ext_thr = int(cfg.execution["external_multiset_threshold_rows"])

    logical_entries, targets, _ = build_migration_matrix()
    target_by_pid = {t.physical_target_id: t for t in targets}

    own_cl = client is None
    cl = client or connect_scoped_mig_writer()
    all_results: list[DifferentialCaseResult] = []
    access_paths_seen: dict[tuple[str, str, str], dict[str, Any]] = {}

    try:
        # 1. Execute directly against ALL 20 physical targets (18 doc reps, 20 deployed index targets!)
        exec_by_pid_case: dict[tuple[str, str], DifferentialCaseResult] = {}
        for t in targets:
            plan, plan_meta = _load_plan_for_target(t)
            plan_sha = str(plan_meta["plan_sha256"])
            ds_cases = [c for c in cases if c.dataset == t.dataset]
            for pc in ds_cases:
                qrec = registry_by_id[pc.template_id]
                sql_entry = load_sql_cache_entry(cache_dir / f"{pc.case_id}.json.gz")
                spec = dispatch_read_query(qrec.dataset_family, qrec.template_id, pc.parameters, plan)
                access_paths_seen[(t.physical_target_id, qrec.template_id, spec.access_path_type)] = {
                    "physical_target_id": t.physical_target_id,
                    "dataset": t.dataset,
                    "representative_logical_id": t.representative_logical_id,
                    "template_id": qrec.template_id,
                    "collection": spec.collection,
                    "mode": spec.mode,
                    "access_path_type": spec.access_path_type,
                    "access_path_detail": spec.access_path_detail,
                }
                m_res = execute_mongo_read_spec(cl, t.target_db_name, spec)

                scope_val: Any = "supplemental" if pc.is_supplemental else "read_matrix"
                if sql_entry["status"] != "OK":
                    res_obj = DifferentialCaseResult(
                        run_scope=scope_val, dataset=t.dataset, logical_id=t.representative_logical_id,
                        strategy_id=plan.strategy_id, physical_target_id=t.physical_target_id,
                        target_db_name=t.target_db_name, frozen_plan_sha256=plan_sha,
                        template_id=qrec.template_id, case_id=pc.case_id, operation_type="SELECT",
                        sql_sha256=qrec.sql_statement_hash, mql_sha256=qrec.mql_implementation_hash,
                        access_path_type=spec.access_path_type, access_path_detail=spec.access_path_detail,
                        status="SQL_ERROR", failure_category="SQL_EXECUTION_ERROR",
                        error_detail=sql_entry.get("error"), diagnostic_duration_ms=m_res["duration_ms"],
                    )
                elif m_res["status"] != "OK":
                    res_obj = DifferentialCaseResult(
                        run_scope=scope_val, dataset=t.dataset, logical_id=t.representative_logical_id,
                        strategy_id=plan.strategy_id, physical_target_id=t.physical_target_id,
                        target_db_name=t.target_db_name, frozen_plan_sha256=plan_sha,
                        template_id=qrec.template_id, case_id=pc.case_id, operation_type="SELECT",
                        sql_sha256=qrec.sql_statement_hash, mql_sha256=qrec.mql_implementation_hash,
                        access_path_type=spec.access_path_type, access_path_detail=spec.access_path_detail,
                        status="MQL_ERROR", failure_category="MQL_EXECUTION_ERROR",
                        error_detail=m_res.get("error"), diagnostic_duration_ms=m_res["duration_ms"],
                    )
                else:
                    exp_rows = decode_typed_rows(sql_entry["rows"])
                    pool_raw = sql_entry.get("tie_pool_rows")
                    cmp = compare_result_sets(
                        exp_rows, m_res["rows"],
                        columns=qrec.expected_output_columns,
                        expected_types=qrec.expected_output_types,
                        ordering_mode=qrec.ordering_mode,
                        order_by_keys=qrec.order_by_keys,
                        allow_float_tol=qrec.uses_float_arithmetic,
                        abs_tol=abs_tol,
                        rel_tol=rel_tol,
                        max_examples=max_ex,
                        external_threshold=ext_thr,
                        limit_tie_pool_rows=decode_typed_rows(pool_raw) if pool_raw is not None else None,
                    )
                    if cmp.equivalent:
                        st_val: Any = "EQUIVALENT"
                        fcat = None
                        edet = None
                    elif not qrec.supported_for_benchmark or qrec.collation_sensitive:
                        st_val = "UNSUPPORTED"
                        fcat = "UNSUPPORTED_SEMANTIC_BEHAVIOR"
                        edet = qrec.support_notes
                    else:
                        st_val = "MISMATCH"
                        fcat = cmp.failure_category
                        edet = f"{cmp.failure_category} on {pc.case_id}"
                    res_obj = DifferentialCaseResult(
                        run_scope=scope_val, dataset=t.dataset, logical_id=t.representative_logical_id,
                        strategy_id=plan.strategy_id, physical_target_id=t.physical_target_id,
                        target_db_name=t.target_db_name, frozen_plan_sha256=plan_sha,
                        template_id=qrec.template_id, case_id=pc.case_id, operation_type="SELECT",
                        sql_sha256=qrec.sql_statement_hash, mql_sha256=qrec.mql_implementation_hash,
                        access_path_type=spec.access_path_type, access_path_detail=spec.access_path_detail,
                        status=st_val, failure_category=fcat,
                        expected_row_count=cmp.expected_row_count, actual_row_count=cmp.actual_row_count,
                        expected_fingerprint=cmp.expected_fingerprint, actual_fingerprint=cmp.actual_fingerprint,
                        matched_rows=cmp.matched_rows, missing_rows=cmp.missing_rows, unexpected_rows=cmp.unexpected_rows,
                        mismatched_field_values=cmp.mismatched_field_values,
                        duplicate_multiplicity_diffs=cmp.duplicate_multiplicity_diffs,
                        ordering_diffs=cmp.ordering_diffs, float_tolerance_used=cmp.float_tolerance_used,
                        diagnostic_duration_ms=m_res["duration_ms"], error_detail=edet,
                        representative_diffs=cmp.representative_diffs,
                    )
                exec_by_pid_case[(t.physical_target_id, pc.case_id)] = res_obj

        # 2. Expand strictly per logical entry (only reusing where deployment_fingerprint & target_db_name are identical; B3 -> INFEASIBLE_EXCLUDED)
        for le in logical_entries:
            ds_cases = [c for c in cases if c.dataset == le.dataset]
            if not le.eligible:
                for pc in ds_cases:
                    qrec = registry_by_id[pc.template_id]
                    all_results.append(
                        DifferentialCaseResult(
                            run_scope="supplemental" if pc.is_supplemental else "read_matrix",
                            dataset=le.dataset, logical_id=le.logical_id, strategy_id=le.strategy_id,
                            physical_target_id="INFEASIBLE_B3", target_db_name="NONE", frozen_plan_sha256=le.plan_sha256,
                            template_id=qrec.template_id, case_id=pc.case_id, operation_type="SELECT",
                            sql_sha256=qrec.sql_statement_hash, mql_sha256=qrec.mql_implementation_hash,
                            access_path_type="INFEASIBLE_B3", access_path_detail=le.structural_status,
                            status="INFEASIBLE_EXCLUDED", error_detail=le.structural_status,
                        )
                    )
                continue

            assert le.physical_target_id is not None
            pt = target_by_pid[le.physical_target_id]
            for pc in ds_cases:
                base = exec_by_pid_case[(pt.physical_target_id, pc.case_id)]
                all_results.append(
                    base.model_copy(
                        update={
                            "logical_id": le.logical_id,
                            "strategy_id": le.strategy_id,
                            "frozen_plan_sha256": le.plan_sha256,
                        }
                    )
                )
    finally:
        if own_cl:
            cl.close()

    return all_results, list(access_paths_seen.values())


def stage_a_capture_heldout_sql(
    registry_by_id: dict[str, QueryCorrespondenceRecord],
    cfg: VerificationConfig,
) -> dict[str, Any]:
    """MySQL Stage A: clone each dataset to `*_exp`, execute held-out schedule deterministically, save outputs."""
    cache_dir = PROJECT_ROOT / cfg.execution["cache_root"] / "heldout_refs"
    cache_dir.mkdir(parents=True, exist_ok=True)
    epoch = int(cfg.write_verification["deterministic_timestamp_epoch"])
    manifest: list[dict[str, Any]] = []

    for ds in ("northwind", "sakila", "tpch_sf001", "tpch_sf01"):
        sched_path = SCHEDULES_ROOT / ds / f"{ds}_read_heavy_heldout.jsonl"
        ops_raw = [json.loads(l) for l in sched_path.read_text(encoding="utf-8").splitlines() if l.strip()]
        cat = json.loads((CAT_DIR / f"{ds}.json").read_text(encoding="utf-8"))

        reset_experimental_mysql_db(ds)
        ops_with_ts = []
        for o in ops_raw:
            trec = registry_by_id[o["template_id"]]
            extra: dict[str, Any] = {"deterministic_epoch": epoch + int(o["seq_no"])}
            if trec.ordering_mode == "ORDERED_TIE_TOLERANT_LIMIT" and trec.has_limit and o.get("sql_text"):
                extra["tie_pool_sql"] = _strip_limit_for_tie_pool(o["sql_text"])
            ops_with_ts.append({**o, **extra})
        res = execute_mysql_write_or_mixed_ops(ds, ops_with_ts, catalog=cat, deterministic_epoch=epoch)

        packed_ops = []
        for orig_op, exec_op in zip(ops_with_ts, res["op_results"], strict=True):
            entry = {
                "op_id": orig_op["op_id"],
                "seq_no": orig_op["seq_no"],
                "deterministic_epoch": orig_op["deterministic_epoch"],
                "template_id": orig_op["template_id"],
                "operation_type": orig_op["operation_type"],
                "params": orig_op.get("params_summary") or {},
                "sql_sha256": registry_by_id[orig_op["template_id"]].sql_statement_hash,
                "status": exec_op["status"],
                "lastrowid": exec_op.get("lastrowid"),
                "affected_rows": exec_op.get("affected_rows", 0),
                "rows": encode_typed_rows(exec_op.get("rows", [])) if orig_op["operation_type"] == "SELECT" else [],
                "tie_pool_rows": encode_typed_rows(exec_op["tie_pool_rows"]) if exec_op.get("tie_pool_rows") is not None else None,
                "error": exec_op.get("error"),
            }
            packed_ops.append(entry)

        save_sql_cache_entry(
            cache_dir / f"{ds}_heldout.json.gz",
            {
                "dataset": ds,
                "schedule_file": str(sched_path.relative_to(PROJECT_ROOT)).replace("\\", "/"),
                "deterministic_epoch": epoch,
                "ops_count": len(packed_ops),
                "ops": packed_ops,
                "post_table_digests": res["table_digests"],
            },
        )
        manifest.append({
            "dataset": ds,
            "schedule_file": str(sched_path.relative_to(PROJECT_ROOT)).replace("\\", "/"),
            "ops_count": len(packed_ops),
            "sql_ok": sum(1 for o in packed_ops if o["status"] == "OK"),
            "sql_errors": sum(1 for o in packed_ops if o["status"] != "OK"),
        })
    return {"generated_at_utc": datetime.now(UTC).isoformat(), "schedules": manifest}


def stage_b_evaluate_heldout_schedules(
    registry_by_id: dict[str, QueryCorrespondenceRecord],
    cfg: VerificationConfig,
    *,
    client: MongoClient[dict[str, Any]] | None = None,
) -> tuple[list[DifferentialCaseResult], list[dict[str, Any]]]:
    """MongoDB Stage B: replay all 4 held-out schedules across B1, B2, B4, and predeclared B5 on scratch DBs."""
    cache_dir = PROJECT_ROOT / cfg.execution["cache_root"] / "heldout_refs"
    abs_tol = float(cfg.numeric_tolerance_policy["float_comparison"]["abs_tol"])
    rel_tol = float(cfg.numeric_tolerance_policy["float_comparison"]["rel_tol"])
    max_ex = int(cfg.execution["max_mismatch_examples_per_case"])

    heldout_map = json.loads((ART_OPT / "heldout_evaluation_mapping.json").read_text(encoding="utf-8"))
    b5_by_ds = {m["dataset"]: m["selected_deployment_plan"] for m in heldout_map["mappings"]}

    logical_entries, targets, _ = build_migration_matrix()
    target_by_pid = {t.physical_target_id: t for t in targets}
    le_by_lid = {e.logical_id: e for e in logical_entries}

    # Build distinct deployment runs for all 4 strategies x 4 datasets (reusing strictly when deployment_fingerprint matches)
    run_specs: list[tuple[str, list[str], Any, str]] = []
    seen_dep_ds: dict[tuple[str, str], int] = {}
    scratch_names: list[str] = []
    for ds in ("northwind", "sakila", "tpch_sf001", "tpch_sf01"):
        for lid in (f"{ds}/B1", f"{ds}/B2", f"{ds}/B4", b5_by_ds[ds]):
            le = le_by_lid[lid]
            assert le.physical_target_id is not None and le.deployment_fingerprint is not None
            dep_k = (ds, le.deployment_fingerprint)
            if dep_k in seen_dep_ds:
                run_specs[seen_dep_ds[dep_k]][1].append(lid)
                continue
            pt = target_by_pid[le.physical_target_id]
            tag = lid.replace("/", "_").replace("B5_read_heavy_fitting", "b5rh").replace("B5_analytical_fitting", "b5rh").lower()
            s_db = f"smig_exp_ho_{tag}"
            seen_dep_ds[dep_k] = len(run_specs)
            run_specs.append((ds, [lid], pt, s_db))
            scratch_names.append(s_db)

    grant_scratch_dbs_to_mig_writer(scratch_names)
    own_cl = client is None
    cl = client or connect_scoped_mig_writer()
    results: list[DifferentialCaseResult] = []
    state_checks: list[dict[str, Any]] = []

    try:
        for ds, covered_lids, pt, s_db in run_specs:
            rep_lid = covered_lids[0]
            plan, plan_meta = _load_plan_for_target(pt)
            plan_sha = str(plan_meta["plan_sha256"])
            cat = json.loads((CAT_DIR / f"{ds}.json").read_text(encoding="utf-8"))
            sql_ho = load_sql_cache_entry(cache_dir / f"{ds}_heldout.json.gz")
            t0 = time.perf_counter()

            clone_target_to_scratch(cl, source_db_name=pt.target_db_name, scratch_db_name=s_db, physical_fingerprint=pt.physical_fingerprint)
            per_lid_res: list[DifferentialCaseResult] = []
            try:
                scratch_db = cl[s_db]
                for op in sql_ho["ops"]:
                    tid = op["template_id"]
                    qrec = registry_by_id[tid]
                    op_type = op["operation_type"]
                    op_dt = datetime.fromtimestamp(int(op.get("deterministic_epoch", int(cfg.write_verification["deterministic_timestamp_epoch"]))), tz=UTC)
                    params = {k: (int(v) if qrec.parameter_types.get(k) == "int" else v) for k, v in (op["params"] or {}).items()}
                    if qrec.dataset_family == "sakila" and "rental_id" in params:
                        params["rental_id"] = int(params["rental_id"])

                    if op_type == "SELECT":
                        spec = dispatch_read_query(qrec.dataset_family, tid, params, plan)
                        m_res = execute_mongo_read_spec(cl, s_db, spec)
                        if op["status"] != "OK":
                            st_val: Any = "SQL_ERROR"
                            fcat = "SQL_EXECUTION_ERROR"
                            edet = op.get("error")
                            cmp_data: dict[str, Any] = {}
                        elif m_res["status"] != "OK":
                            st_val = "MQL_ERROR"
                            fcat = "MQL_EXECUTION_ERROR"
                            edet = m_res.get("error")
                            cmp_data = {}
                        else:
                            pool_raw = op.get("tie_pool_rows")
                            cmp = compare_result_sets(
                                decode_typed_rows(op["rows"]), m_res["rows"],
                                columns=qrec.expected_output_columns,
                                expected_types=qrec.expected_output_types,
                                ordering_mode=qrec.ordering_mode,
                                order_by_keys=qrec.order_by_keys,
                                allow_float_tol=qrec.uses_float_arithmetic,
                                abs_tol=abs_tol,
                                rel_tol=rel_tol,
                                max_examples=max_ex,
                                limit_tie_pool_rows=decode_typed_rows(pool_raw) if pool_raw is not None else None,
                            )
                            st_val = "EQUIVALENT" if cmp.equivalent else "MISMATCH"
                            fcat = cmp.failure_category
                            edet = None if cmp.equivalent else f"{cmp.failure_category} at seq_no={op['seq_no']}"
                            cmp_data = {
                                "expected_row_count": cmp.expected_row_count, "actual_row_count": cmp.actual_row_count,
                                "expected_fingerprint": cmp.expected_fingerprint, "actual_fingerprint": cmp.actual_fingerprint,
                                "matched_rows": cmp.matched_rows, "missing_rows": cmp.missing_rows,
                                "unexpected_rows": cmp.unexpected_rows, "mismatched_field_values": cmp.mismatched_field_values,
                                "duplicate_multiplicity_diffs": cmp.duplicate_multiplicity_diffs,
                                "ordering_diffs": cmp.ordering_diffs, "float_tolerance_used": cmp.float_tolerance_used,
                                "representative_diffs": cmp.representative_diffs,
                            }
                        per_lid_res.append(
                            DifferentialCaseResult(
                                run_scope="heldout_schedule", dataset=ds, logical_id=rep_lid,
                                strategy_id=plan.strategy_id, physical_target_id=pt.physical_target_id,
                                target_db_name=pt.target_db_name, frozen_plan_sha256=plan_sha,
                                template_id=tid, case_id=op["op_id"], operation_type="SELECT",
                                sql_sha256=op["sql_sha256"], mql_sha256=qrec.mql_implementation_hash,
                                access_path_type=spec.access_path_type, access_path_detail=spec.access_path_detail,
                                status=st_val, failure_category=fcat,
                                diagnostic_duration_ms=m_res["duration_ms"], error_detail=edet, **cmp_data,
                            )
                        )
                    else:
                        t_w0 = time.perf_counter()
                        mql_err: str | None = None
                        w_out: dict[str, Any] = {}
                        try:
                            w_out = execute_write_operation(
                                qrec.dataset_family, tid, params, scratch_db, plan,
                                deterministic_now_utc=op_dt,
                                assigned_auto_id=op.get("lastrowid"),
                            )
                        except Exception as exc:  # noqa: BLE001
                            mql_err = f"{type(exc).__name__}: {exc}"

                        sql_ok = op["status"] == "OK"
                        mql_ok = mql_err is None
                        if sql_ok and mql_ok and int(w_out.get("logical_affected_rows", -1)) == int(op.get("affected_rows", 0)):
                            st_w: Any = "EQUIVALENT"
                            fcat_w = None
                            edet_w = None
                        elif not sql_ok and not mql_ok:
                            st_w = "EQUIVALENT"
                            fcat_w = None
                            edet_w = f"Matched constraint error: SQL={op.get('error')} | MQL={mql_err}"
                        elif not mql_ok:
                            st_w = "MQL_ERROR"
                            fcat_w = "MQL_EXECUTION_ERROR"
                            edet_w = mql_err
                        else:
                            st_w = "MISMATCH"
                            fcat_w = "ROW_COUNT_MISMATCH"
                            edet_w = f"affected sql={op.get('affected_rows')} vs mql={w_out.get('logical_affected_rows')}"
                        per_lid_res.append(
                            DifferentialCaseResult(
                                run_scope="heldout_schedule", dataset=ds, logical_id=rep_lid,
                                strategy_id=plan.strategy_id, physical_target_id=pt.physical_target_id,
                                target_db_name=pt.target_db_name, frozen_plan_sha256=plan_sha,
                                template_id=tid, case_id=op["op_id"], operation_type=op_type,
                                sql_sha256=op["sql_sha256"], mql_sha256=qrec.mql_implementation_hash,
                                access_path_type=f"{plan.strategy_id}_WRITE_HANDLER",
                                access_path_detail=f"Manual write with {qrec.required_semantic_maintenance}",
                                status=st_w, failure_category=fcat_w,
                                expected_row_count=int(op.get("affected_rows", 0)),
                                actual_row_count=int(w_out.get("logical_affected_rows", 0)),
                                matched_rows=1 if st_w == "EQUIVALENT" else 0,
                                logical_affected_rows=int(w_out.get("logical_affected_rows", 0)),
                                physical_writes_executed=int(w_out.get("physical_writes_executed", 0)),
                                diagnostic_duration_ms=round((time.perf_counter() - t_w0) * 1000.0, 3),
                                error_detail=edet_w,
                            )
                        )

                mongo_digests = compute_mongo_table_digests(scratch_db, plan, cat)
                mismatched_tbls = [
                    {"table": tbl, "sql": sql_ho["post_table_digests"].get(tbl), "mongo": mongo_digests.get(tbl)}
                    for tbl in sorted(cat["tables"].keys())
                    if sql_ho["post_table_digests"].get(tbl) != mongo_digests.get(tbl)
                ]
                for clid in covered_lids:
                    cle = le_by_lid[clid]
                    for r in per_lid_res:
                        results.append(r.model_copy(update={"logical_id": clid, "strategy_id": cle.strategy_id, "frozen_plan_sha256": cle.plan_sha256}))
                    state_checks.append({
                        "dataset": ds,
                        "logical_id": clid,
                        "physical_target_id": pt.physical_target_id,
                        "tables_checked": len(cat["tables"]),
                        "mismatched_tables_count": len(mismatched_tbls),
                        "mismatched_tables": mismatched_tbls[:5],
                        "elapsed_sec": round(time.perf_counter() - t0, 3),
                        "status": "PASS" if not mismatched_tbls else "FAIL",
                    })
            finally:
                cleanup_scratch_mongo_db(cl, scratch_db_name=s_db, physical_fingerprint=pt.physical_fingerprint)
    finally:
        if own_cl:
            cl.close()

    return results, state_checks
