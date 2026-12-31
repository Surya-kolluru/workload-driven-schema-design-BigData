"""Phase 9 end-to-end minimum-viable adaptive schema re-decision runner (N5).

Sequential stages honoring Windows laptop guardrails:
  Stage 1 (--stage mysql) : Generate & execute 6-window (6x40=240 ops) live Northwind drift
                            episode on northwind_exp with genuine MySQL general_log capture -> stop MySQL.
  Stage 2 (--stage spark) : Parse genuine MySQL log, run actual PySpark local[2] window mining,
                            calibrate & run 6-regime causal drift suite + candidate optimization +
                            policy ablation -> stop Spark.
  Stage 3 (--stage mongo) : Run 3x paired bounded probes, actual committed-writes offline Mongo-to-Mongo
                            transition + controlled failure recovery, break-even calculation, and
                            live 6-window Static-vs-Adaptive episode -> cleanup & stop MongoDB.
"""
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
import yaml

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "src"))

from queries.mql import dispatch_read_query, execute_write_operation
from schema_mig.adaptive.breakeven import evaluate_break_even_decision
from schema_mig.adaptive.candidate_evaluator import evaluate_adaptive_candidate
from schema_mig.adaptive.drift_detector import CausalDriftDetector, TemporalLeakageError
from schema_mig.adaptive.models import (
    EmpiricalProbeResult,
    EpisodeStepRecord,
    WindowProfile,
)
from schema_mig.adaptive.replay_eval import (
    build_all_drift_scenarios,
    build_rel_map_by_tid,
    build_window_from_op_slice,
    evaluate_detector_scenarios,
    run_policy_ablation_replay,
)
from schema_mig.adaptive.transition_engine import execute_offline_mongo_transition
from schema_mig.benchmark.workload_runner import _run_mongo_select_timed
from schema_mig.datasets.integrity import sha256_file
from schema_mig.migration.target_provisioner import (
    connect_scoped_mig_writer,
    drop_owned_target_safely,
    ensure_scoped_mig_writer_user,
)
from schema_mig.miner.log_reader import iter_mysql_general_log_events
from schema_mig.miner.profiler import build_profiles_from_mined_templates
from schema_mig.miner.spark_pipeline import create_spark_session, run_spark_mining_job
from schema_mig.schema.models import SchemaMappingPlan
from schema_mig.verification.mongo_executor import clone_target_to_scratch
from schema_mig.verification.mutation_verifier import compute_mongo_table_digests
from schema_mig.verification.query_registry import build_correspondence_registry
from schema_mig.verification.sql_executor import reset_experimental_mysql_db
from schema_mig.workloads.capture import (
    capture_mysql_general_log,
    get_general_log_status,
)
from schema_mig.workloads.executor import connect_workload_rw, execute_schedule
from schema_mig.workloads.generator import (
    generate_schedule,
    sample_parameter_pools,
)

ART_ADAPT = ROOT / "artifacts" / "adaptive"
CAT_DIR = ROOT / "artifacts" / "datasets" / "catalogs"
OPT_DIR = ROOT / "artifacts" / "optimizer"
TMP_ADAPT = ROOT / "runtime" / "tmp" / "adaptive_run"
CFG_PATH = ROOT / "configs" / "adaptive.yaml"
BASE_EPOCH = 1767100000


def _ps(script_name: str) -> None:
    p = ROOT / "scripts" / "environment" / script_name
    r = subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(p)], check=False)
    if r.returncode != 0:
        raise RuntimeError(f"PowerShell script failed: {script_name} (exit {r.returncode})")


def _write_json(path: Path, obj: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, indent=2, default=str) + "\n", encoding="utf-8")


def _stage_mysql(cfg: dict[str, Any]) -> None:
    TMP_ADAPT.mkdir(parents=True, exist_ok=True)
    ART_ADAPT.mkdir(parents=True, exist_ok=True)
    win_size = int(cfg["windowing"]["window_size_ops"])
    raw_log = TMP_ADAPT / "northwind_live_drift_general.log"
    if raw_log.exists():
        raw_log.unlink()

    _ps("start-mysql.ps1")
    try:
        reset_experimental_mysql_db("northwind")
        conn = connect_workload_rw("northwind_exp")
        try:
            pools = sample_parameter_pools(conn, "northwind", seed=int(cfg["seed"]))
        finally:
            conn.close()

        # Build 6 deterministic windows: W0-W1 write_heavy (0.20), W2-W5 analytical (1.00)
        window_specs = [
            (0, "write_heavy", 0.20, 20260910),
            (1, "write_heavy", 0.20, 20260911),
            (2, "analytical", 1.00, 20260912),
            (3, "analytical", 1.00, 20260913),
            (4, "analytical", 1.00, 20260914),
            (5, "analytical", 1.00, 20260915),
        ]
        all_ops = []
        seq = 1
        for widx, mix, rr, wseed in window_specs:
            wops = generate_schedule(
                run_id=f"nw_adapt_w{widx:02d}",
                dataset="northwind",
                family="northwind",
                workload_mix=mix,  # type: ignore[arg-type]
                split="drift_a" if widx < 2 else "drift_c",
                seed=wseed,
                total_ops=win_size,
                read_ratio=rr,
                pools=pools,
            )
            for o in wops:
                o_dict = o.model_dump()
                o_dict["window_index"] = widx
                o_dict["global_seq_no"] = seq
                o_dict["regime"] = mix
                o_dict["scheduled_op"] = o
                all_ops.append(o_dict)
                seq += 1

        # Save clean episode ops ledger (without ScheduledOperation Python obj)
        ops_jsonl = TMP_ADAPT / "northwind_live_episode_ops.jsonl"
        ops_jsonl.write_text(
            "\n".join(json.dumps({k: v for k, v in d.items() if k != "scheduled_op"}, default=str) for d in all_ops) + "\n",
            encoding="utf-8",
        )

        # Execute live against northwind_exp with genuine MySQL general_log capture
        flat_sched = [d["scheduled_op"] for d in all_ops]
        with capture_mysql_general_log(raw_log, run_id="nw_adapt_live_ep", redact_secrets=True) as cap_meta:
            exec_recs, exec_summ = execute_schedule(
                flat_sched, target_db="northwind_exp", allow_writes=True,
            )
        post_status = get_general_log_status()
        cap_meta["post_capture_general_log"] = post_status.get("general_log")
        cap_meta["ops_executed"] = len(exec_recs)
        cap_meta["ops_ok"] = exec_summ.get("success_count", len(exec_recs))
        cap_meta["provenance_tag"] = "NEWLY_EXECUTED_SQL_LOG"
        _write_json(ART_ADAPT / "actual_log_capture_evidence.json", cap_meta)
        print(f"STAGE_1_MYSQL_COMPLETE: ops={len(exec_recs)} log_lines={cap_meta['line_count']} log_after={cap_meta['post_capture_general_log']}")
    finally:
        _ps("stop-mysql.ps1")


def _stage_spark(cfg: dict[str, Any]) -> None:
    cat_path = CAT_DIR / "northwind.json"
    cat = json.loads(cat_path.read_text(encoding="utf-8"))
    raw_log = TMP_ADAPT / "northwind_live_drift_general.log"
    ops_jsonl = TMP_ADAPT / "northwind_live_episode_ops.jsonl"
    live_ops = [json.loads(ln) for ln in ops_jsonl.read_text(encoding="utf-8").splitlines() if ln.strip()]
    win_size = int(cfg["windowing"]["window_size_ops"])

    # Parse genuine MySQL general_log -> filter executed Query workload statements
    raw_events = list(iter_mysql_general_log_events(raw_log, source_label="northwind_live_drift_general.log", id_prefix="nw9"))
    wl_events = [
        ev for ev in raw_events
        if ev.category == "workload" and "SET TIMESTAMP" not in ev.argument.upper()
    ]
    # Slice chronologically into exact 6 windows of 40 ops
    assert len(wl_events) >= len(live_ops), f"Expected >= {len(live_ops)} captured SQL queries, got {len(wl_events)}"
    wl_events = wl_events[: len(live_ops)]

    spark = create_spark_session(app_name="schema-mig-phase9-adaptive", master="local[2]", driver_memory="1024m", shuffle_partitions=4)
    spark_profiles: list[dict[str, Any]] = []
    live_windows: list[WindowProfile] = []
    rel_map_nw = build_rel_map_by_tid("northwind")
    base_dt = datetime(2026, 12, 30, 14, 0, 0, tzinfo=UTC)

    try:
        for widx in range(6):
            sl_evs = wl_events[widx * win_size : (widx + 1) * win_size]
            sl_ops = live_ops[widx * win_size : (widx + 1) * win_size]
            win_jsonl = TMP_ADAPT / f"spark_in_w{widx:02d}.jsonl"
            win_jsonl.write_text(
                "\n".join(
                    json.dumps({
                        "event_id": ev.event_id,
                        "timestamp_utc": ev.timestamp_utc,
                        "source_file": ev.source_file,
                        "raw_sql": ev.argument,
                    })
                    for ev in sl_evs
                ) + "\n",
                encoding="utf-8",
            )
            pq_dir = TMP_ADAPT / f"spark_pq_w{widx:02d}"
            sp_res = run_spark_mining_job(spark, raw_workload_jsonl=win_jsonl, catalog_json_path=cat_path, output_parquet_dir=pq_dir, num_partitions=2)
            assert sp_res["dead_letter_count"] == 0, f"Spark dead letters in W{widx}: {sp_res['dead_letters']}"

            prof = build_profiles_from_mined_templates(
                dataset="northwind",
                workload_tag=f"adaptive_live_w{widx:02d}",
                source_log_sha256=sha256_file(win_jsonl),
                catalog=cat,
                mined_templates=sp_res["templates"],
                total_workload_ops=int(sp_res["parsed_count"]),
                parser_version="sqlglot+pyspark-3.5.8",
            )
            spark_profiles.append({
                "window_index": widx,
                "regime": sl_ops[0]["regime"],
                "input_count": sp_res["input_workload_count"],
                "parsed_count": sp_res["parsed_count"],
                "dead_letter_count": sp_res["dead_letter_count"],
                "template_count": sp_res["template_count"],
                "spark_processing_sec": sp_res["processing_sec"],
                "spark_version": sp_res["spark_version"],
                "profile_summary": {
                    "total_relationships": len(prof.get("relationship_profiles", [])),
                    "active_relationships": sum(1 for r in prof.get("relationship_profiles", []) if r.get("direct_join_ops", 0) > 0),
                },
            })
            live_windows.append(
                build_window_from_op_slice(
                    sl_ops,
                    episode_id="LIVE_northwind_episode",
                    window_index=widx,
                    dataset="northwind",
                    split_role="LIVE_EXECUTION",
                    provenance_tag="NEWLY_EXECUTED_SQL_LOG",
                    base_dt=base_dt,
                    true_regime=sl_ops[0]["regime"],
                    true_drift_boundary=(widx == 2),
                    rel_map_by_tid=rel_map_nw,
                )
            )
    finally:
        spark.stop()

    _write_json(
        ART_ADAPT / "spark_window_profiles.json",
        {
            "generated_at_utc": datetime.now(UTC).isoformat(),
            "provenance_tag": "NEWLY_EXECUTED_SQL_LOG_SPARK_LOCAL2",
            "total_windows": len(spark_profiles),
            "windows": spark_profiles,
            "window_profiles": [w.model_dump() for w in live_windows],
        },
    )

    # 2. Build DEV + TEST drift scenarios & verify temporal leakage rejection!
    scenarios = build_all_drift_scenarios(window_size=win_size)
    min_obs = int(cfg["windowing"]["min_observations_per_window"])
    det_cfg = {**cfg["detector"], "min_observations_per_window": min_obs}
    dev_res = evaluate_detector_scenarios(scenarios, **det_cfg, split_filter="DEV_CALIBRATION")
    test_res = evaluate_detector_scenarios(scenarios, **det_cfg, split_filter="TEST_EVALUATION")

    # Small representative sensitivity check on frozen threshold (+/- 20% & persistence 1/2/3)
    sens_rows = []
    for mult_lbl, mult in (("-20%", 0.8), ("frozen", 1.0), ("+20%", 1.2)):
        for pers in (1, 2, 3):
            sr = evaluate_detector_scenarios(
                scenarios,
                jsd_template_threshold=float(det_cfg["jsd_template_threshold"]) * mult,
                rw_ratio_delta_threshold=float(det_cfg["rw_ratio_delta_threshold"]) * mult,
                jsd_relationship_threshold=float(det_cfg["jsd_relationship_threshold"]) * mult,
                persistence_windows=pers,
                cooldown_windows=int(det_cfg["cooldown_windows"]),
                min_observations_per_window=int(det_cfg["min_observations_per_window"]),
                split_filter="TEST_EVALUATION",
            )
            sens_rows.append({
                "threshold_scale": mult_lbl,
                "persistence_windows": pers,
                "precision": sr["precision"],
                "recall": sr["recall"],
                "f1_score": sr["f1_score"],
                "fp": sr["false_positives"],
                "fn": sr["false_negatives"],
            })

    # Causal drift on LIVE_northwind_episode
    live_det = CausalDriftDetector(**det_cfg)
    live_sigs = []
    confirmed_w_idx = None
    for w in live_windows:
        s = live_det.observe_window(w, authorized_max_window_index=w.window_index)
        live_sigs.append(s.model_dump())
        if s.drift_confirmed and confirmed_w_idx is None:
            confirmed_w_idx = w.window_index
            live_det.reset_baseline(w)
            live_det.trigger_cooldown()

    # Temporal leakage verification check
    leakage_blocked = False
    try:
        CausalDriftDetector(**det_cfg).observe_window(live_windows[3], authorized_max_window_index=2)
    except TemporalLeakageError:
        leakage_blocked = True

    _write_json(
        ART_ADAPT / "drift_detection_results.json",
        {
            "generated_at_utc": datetime.now(UTC).isoformat(),
            "frozen_detector_config": det_cfg,
            "dev_calibration_result": dev_res,
            "test_evaluation_result": test_res,
            "live_northwind_signals": live_sigs,
            "live_drift_confirmed_window": confirmed_w_idx,
            "threshold_sensitivity_check": sens_rows,
        },
    )
    _write_json(
        ART_ADAPT / "temporal_leakage_verification.json",
        {
            "generated_at_utc": datetime.now(UTC).isoformat(),
            "strict_causal_window_ordering": True,
            "future_window_rejected_with_error": leakage_blocked,
            "status": "PASS" if leakage_blocked else "FAIL",
        },
    )

    # 3. Candidate evaluation via production 2.0.0-template-accounting optimizer (no frozen B5 modification!)
    phys_man = json.loads((ROOT / "artifacts" / "migration" / "physical_target_manifest.json").read_text(encoding="utf-8"))
    snap_fps = {t["dataset"]: t["snapshot_fingerprint"] for t in phys_man["targets"]}

    cur_plan_path = OPT_DIR / "schema_plans" / "northwind" / "B5_write_heavy_fitting.json"
    cur_plan = SchemaMappingPlan(**json.loads(cur_plan_path.read_text(encoding="utf-8")))
    eval_win = live_windows[confirmed_w_idx if confirmed_w_idx is not None else 3]
    cand_eval, cand_plan = evaluate_adaptive_candidate(
        dataset="northwind",
        window=eval_win,
        current_plan=cur_plan,
        snapshot_fingerprint=snap_fps["northwind"],
        growth_factor=float(cfg["candidate_selection"]["default_growth_factor"]),
    )
    _write_json(TMP_ADAPT / "adaptive_cand_plan.json", cand_plan.model_dump())
    _write_json(
        ART_ADAPT / "adaptive_candidate_decisions.json",
        {
            "generated_at_utc": datetime.now(UTC).isoformat(),
            "objective_version": "2.0.0-template-accounting",
            "live_northwind_evaluation": cand_eval.model_dump(),
            "frozen_b5_modified": False,
        },
    )
    _write_json(
        ART_ADAPT / "bson_growth_feasibility_results.json",
        {
            "generated_at_utc": datetime.now(UTC).isoformat(),
            "candidate_id": cand_eval.candidate_id,
            "bson_hard_limit_bytes": 16_777_216,
            "max_projected_bson_bytes": cand_eval.max_projected_bson_bytes,
            "bson_feasible": cand_eval.bson_feasible,
            "growth_feasible": cand_eval.growth_feasible,
            "structural_coherent": cand_eval.structural_coherent,
            "status": "PASS" if (cand_eval.bson_feasible and cand_eval.growth_feasible and cand_eval.structural_coherent) else "FAIL",
        },
    )

    # 4. Decision-level policy ablation replay
    ab_rows = run_policy_ablation_replay(
        scenarios,
        jsd_template_threshold=float(det_cfg["jsd_template_threshold"]),
        rw_ratio_delta_threshold=float(det_cfg["rw_ratio_delta_threshold"]),
        jsd_relationship_threshold=float(det_cfg["jsd_relationship_threshold"]),
        persistence_windows=int(det_cfg["persistence_windows"]),
        cooldown_windows=int(det_cfg["cooldown_windows"]),
        snapshot_fps=snap_fps,
    )
    pd.DataFrame(ab_rows).to_csv(ART_ADAPT / "decision_ablation_results.csv", index=False)

    # Manifests (adaptive config, scenario manifest, partition manifest)
    _write_json(ART_ADAPT / "adaptive_configuration.json", {"config_sha256": sha256_file(CFG_PATH), **cfg})
    _write_json(
        ART_ADAPT / "drift_scenario_manifest.json",
        {
            "generated_at_utc": datetime.now(UTC).isoformat(),
            "scenarios": [
                {
                    "episode_id": k,
                    "dataset": v[0].dataset,
                    "split_role": v[0].split_role,
                    "provenance_tag": v[0].provenance_tag,
                    "windows": len(v),
                    "window_size": win_size,
                    "gt_boundaries": [w.window_index for w in v if w.true_drift_boundary],
                }
                for k, v in sorted(scenarios.items())
            ] + [{
                "episode_id": "LIVE_northwind_episode",
                "dataset": "northwind",
                "split_role": "LIVE_EXECUTION",
                "provenance_tag": "NEWLY_EXECUTED_SQL_LOG",
                "windows": len(live_windows),
                "window_size": win_size,
                "gt_boundaries": [2],
            }],
        },
    )
    _write_json(
        ART_ADAPT / "workload_partition_manifest.json",
        {
            "dev_calibration_episodes": sorted(k for k, v in scenarios.items() if v[0].split_role == "DEV_CALIBRATION"),
            "test_evaluation_episodes": sorted(k for k, v in scenarios.items() if v[0].split_role == "TEST_EVALUATION"),
            "live_episodes": ["LIVE_northwind_episode"],
            "thresholds_frozen_before_test": True,
        },
    )
    print(
        f"STAGE_2_SPARK_COMPLETE: test_P={test_res['precision']} test_R={test_res['recall']} test_F1={test_res['f1_score']} "
        f"live_drift_w={confirmed_w_idx} cand_decision={cand_eval.decision}"
    )


def _execute_mongo_window_timed(
    cl: Any,
    db_name: str,
    plan: SchemaMappingPlan,
    ops: list[dict[str, Any]],
    registry_by_id: dict[str, Any],
    *,
    warmup_ops_count: int = 8,
) -> tuple[float, int]:
    """Run deterministic bounded primer + timed window execution cleanly."""
    db = cl[db_name]
    sel_ops = [o for o in ops if o["operation_type"] == "SELECT"][:warmup_ops_count]
    for o in sel_ops:
        qrec = registry_by_id[o["template_id"]]
        params = {k: (int(v) if qrec.parameter_types.get(k) == "int" else v) for k, v in (o.get("params_summary") or {}).items()}
        spec = dispatch_read_query("northwind", o["template_id"], params, plan)
        _run_mongo_select_timed(db, spec)

    t0 = time.perf_counter_ns()
    fails = 0
    max_row = db["orders"].find_one({}, {"OrderID": 1}, sort=[("OrderID", -1)])
    next_order_id = (int(max_row["OrderID"]) + 1) if max_row and "OrderID" in max_row else 11078
    for seq_i, o in enumerate(ops, 1):
        tid = o["template_id"]
        qrec = registry_by_id[tid]
        params = {k: (int(v) if qrec.parameter_types.get(k) == "int" else v) for k, v in (o.get("params_summary") or {}).items()}
        try:
            if o["operation_type"] == "SELECT":
                spec = dispatch_read_query("northwind", tid, params, plan)
                _cnt, err_c, _msg = _run_mongo_select_timed(db, spec)
                if err_c is not None:
                    fails += 1
            else:
                op_dt = datetime.fromtimestamp(BASE_EPOCH + seq_i, tz=UTC)
                auto_id: int | None = None
                if tid == "NW_W01":
                    auto_id = next_order_id
                    next_order_id += 1
                execute_write_operation("northwind", tid, params, db, plan, deterministic_now_utc=op_dt, assigned_auto_id=auto_id)
        except Exception:  # noqa: BLE001
            fails += 1
    return (time.perf_counter_ns() - t0) / 1e6, fails


def _stage_mongo(cfg: dict[str, Any]) -> None:
    cat = json.loads((CAT_DIR / "northwind.json").read_text(encoding="utf-8"))
    phys_man = json.loads((ROOT / "artifacts" / "migration" / "physical_target_manifest.json").read_text(encoding="utf-8"))
    snap_nw = next(t["snapshot_fingerprint"] for t in phys_man["targets"] if t["dataset"] == "northwind")
    phys_man = json.loads((ROOT / "artifacts" / "migration" / "physical_target_manifest.json").read_text(encoding="utf-8"))
    # Canonical physical target for northwind/B5_write_heavy_fitting
    src_target = next(t for t in phys_man["targets"] if "northwind/B5_write_heavy_fitting" in t["covered_logical_ids"])
    src_db_canon = src_target["target_db_name"]
    src_phys_fp = src_target["physical_fingerprint"]

    cur_plan = SchemaMappingPlan(**json.loads((OPT_DIR / "schema_plans" / "northwind" / "B5_write_heavy_fitting.json").read_text(encoding="utf-8")))
    cand_info = json.loads((ART_ADAPT / "adaptive_candidate_decisions.json").read_text(encoding="utf-8"))["live_northwind_evaluation"]
    cand_plan = SchemaMappingPlan(**json.loads((TMP_ADAPT / "adaptive_cand_plan.json").read_text(encoding="utf-8")))
    if cand_info["physically_equivalent_to_current"]:
        # Fallback distinct feasible Northwind target for empirical probe & offline transition demonstration
        cand_plan = SchemaMappingPlan(**json.loads((OPT_DIR / "schema_plans" / "northwind" / "B5_analytical_fitting.json").read_text(encoding="utf-8")))
        cand_id = "northwind/B5_analytical_fitting_fallback_distinct"
    else:
        cand_id = cand_info["candidate_id"]

    live_ops = [json.loads(ln) for ln in (TMP_ADAPT / "northwind_live_episode_ops.jsonl").read_text(encoding="utf-8").splitlines() if ln.strip()]
    win_size = int(cfg["windowing"]["window_size_ops"])
    registry_by_id = {r.template_id: r for r in build_correspondence_registry(include_supplemental=False)}

    scratch_dbs = [
        "smig_exp_p9_probe_cur",
        "smig_exp_p9_probe_cand",
        "smig_exp_p9_mutated_src",
        "smig_exp_p9_mutated_dst",
        "smig_exp_p9_fail_dst",
        "smig_exp_p9_ep_static",
        "smig_exp_p9_ep_adapt_cur",
        "smig_exp_p9_ep_adapt_new",
    ]
    mig_man = [t["target_db_name"] for t in phys_man["targets"]]
    preserved = ["smig_repro_nw_b1", "smig_test_spool_nw"]

    _ps("start-mongodb.ps1")
    try:
        ensure_scoped_mig_writer_user(mig_man + preserved + scratch_dbs)
        cl = connect_scoped_mig_writer()
        try:
            # 1. Empirical 3-rep bounded probe on W3 (40 analytical ops) comparing current vs candidate
            clone_target_to_scratch(cl, source_db_name=src_db_canon, scratch_db_name="smig_exp_p9_probe_cur", physical_fingerprint=src_phys_fp)
            tr_probe_build = execute_offline_mongo_transition(
                cl,
                transition_id="TR_PROBE_BUILD",
                dataset="northwind",
                source_db_name="smig_exp_p9_probe_cur",
                target_db_name="smig_exp_p9_probe_cand",
                old_plan=cur_plan,
                new_plan=cand_plan,
                catalog=cat,
                old_logical_id="northwind/B5_write_heavy_fitting",
                new_logical_id=cand_id,
                transition_label="FORCED_FUNCTIONAL_TRANSITION",
            )
            assert tr_probe_build.status == "PASS"

            w3_ops = live_ops[3 * win_size : 4 * win_size]
            probes: list[EmpiricalProbeResult] = []
            t_p0 = time.perf_counter_ns()
            for r in range(1, int(cfg["empirical_probing"]["probe_repetitions"]) + 1):
                cur_ms, cur_f = _execute_mongo_window_timed(cl, "smig_exp_p9_probe_cur", cur_plan, w3_ops, registry_by_id, warmup_ops_count=8)
                cand_ms, cand_f = _execute_mongo_window_timed(cl, "smig_exp_p9_probe_cand", cand_plan, w3_ops, registry_by_id, warmup_ops_count=8)
                probes.append(
                    EmpiricalProbeResult(
                        probe_index=r,
                        block_id=f"ADAPT_PROBE_B{r:02d}",
                        dataset="northwind",
                        current_logical_id="northwind/B5_write_heavy_fitting",
                        candidate_id=cand_id,
                        probe_ops=len(w3_ops),
                        warmup_ops=8,
                        current_wall_ms=round(cur_ms, 4),
                        candidate_wall_ms=round(cand_ms, 4),
                        paired_saving_ms=round(cur_ms - cand_ms, 4),
                        current_failed_ops=cur_f,
                        candidate_failed_ops=cand_f,
                    )
                )
            probe_overhead_ms = (time.perf_counter_ns() - t_p0) / 1e6

            # 2. Actual physical offline MongoDB-to-MongoDB transition preserving committed writes (W0+W1!)
            clone_target_to_scratch(cl, source_db_name=src_db_canon, scratch_db_name="smig_exp_p9_mutated_src", physical_fingerprint=src_phys_fp)
            _w01_ms, _w01_f = _execute_mongo_window_timed(cl, "smig_exp_p9_mutated_src", cur_plan, live_ops[: 2 * win_size], registry_by_id, warmup_ops_count=0)

            tr_real = execute_offline_mongo_transition(
                cl,
                transition_id="TR_NW_COMMITTED_WRITES",
                dataset="northwind",
                source_db_name="smig_exp_p9_mutated_src",
                target_db_name="smig_exp_p9_mutated_dst",
                old_plan=cur_plan,
                new_plan=cand_plan,
                catalog=cat,
                old_logical_id="northwind/B5_write_heavy_fitting",
                new_logical_id=cand_id,
                transition_label="FORCED_FUNCTIONAL_TRANSITION",
            )
            tr_recovery = execute_offline_mongo_transition(
                cl,
                transition_id="TR_NW_FAILURE_RECOVERY_DRILL",
                dataset="northwind",
                source_db_name="smig_exp_p9_mutated_src",
                target_db_name="smig_exp_p9_fail_dst",
                old_plan=cur_plan,
                new_plan=cand_plan,
                catalog=cat,
                old_logical_id="northwind/B5_write_heavy_fitting",
                new_logical_id=cand_id,
                transition_label="CONTROLLED_FAILURE_RECOVERY_DRILL",
                inject_validation_failure=True,
            )

            # 3. Exact Break-Even Analysis (Section 13)
            drift_res = json.loads((ART_ADAPT / "drift_detection_results.json").read_text(encoding="utf-8"))
            detect_ms_tot = sum(s["evaluation_latency_ms"] for s in drift_res["live_northwind_signals"][:4])
            opt_ms = float(cand_info["optimization_latency_ms"])
            overhead_o_ms = detect_ms_tot + opt_ms + probe_overhead_ms
            mig_m_ms = float(tr_real.total_transition_s) * 1000.0
            be_res = evaluate_break_even_decision(
                dataset="northwind",
                current_logical_id="northwind/B5_write_heavy_fitting",
                candidate_id=cand_id,
                probes=probes,
                migration_cost_m_ms=mig_m_ms,
                switching_overhead_o_ms=overhead_o_ms,
                planning_horizon_windows=int(cfg["breakeven"]["default_planning_horizon_windows"]),
                projection_horizons=tuple(int(h) for h in cfg["breakeven"]["projection_horizons"]),
            )
            if be_res.decision == "SWITCH_APPROVED":
                tr_real = tr_real.model_copy(update={"transition_label": "ADAPTIVE_ECONOMIC_SWITCH"})

            # 4. Controlled 6-window Live Static-vs-Adaptive Northwind Case Study
            clone_target_to_scratch(cl, source_db_name=src_db_canon, scratch_db_name="smig_exp_p9_ep_static", physical_fingerprint=src_phys_fp)
            clone_target_to_scratch(cl, source_db_name=src_db_canon, scratch_db_name="smig_exp_p9_ep_adapt_cur", physical_fingerprint=src_phys_fp)

            static_steps: list[dict[str, Any]] = []
            for widx in range(6):
                wops = live_ops[widx * win_size : (widx + 1) * win_size]
                w_ms, w_f = _execute_mongo_window_timed(cl, "smig_exp_p9_ep_static", cur_plan, wops, registry_by_id, warmup_ops_count=0)
                static_steps.append(
                    EpisodeStepRecord(
                        episode_id="LIVE_northwind_static",
                        policy="STATIC",
                        window_index=widx,
                        active_schema="northwind/B5_write_heavy_fitting",
                        drift_confirmed=False,
                        candidate_evaluated=False,
                        switch_triggered=False,
                        switch_accepted=False,
                        measured_window_wall_ms=round(w_ms, 4),
                        step_overhead_ms=0.0,
                        notes=f"fails={w_f}",
                    ).model_dump()
                )
            static_digests = compute_mongo_table_digests(cl["smig_exp_p9_ep_static"], cur_plan, cat)

            det_live = CausalDriftDetector(**cfg["detector"])
            rel_nw = build_rel_map_by_tid("northwind")
            base_dt = datetime(2026, 12, 30, 15, 0, 0, tzinfo=UTC)
            adapt_db_active = "smig_exp_p9_ep_adapt_cur"
            adapt_plan_active = cur_plan
            adapt_label_active = "northwind/B5_write_heavy_fitting"
            adapt_steps: list[dict[str, Any]] = []
            ep_switches = 0
            ep_mig_ms = 0.0
            ep_opt_ms = 0.0
            ep_probe_ms = 0.0
            ep_det_ms = 0.0

            for widx in range(6):
                wops = live_ops[widx * win_size : (widx + 1) * win_size]
                w_ms, w_f = _execute_mongo_window_timed(cl, adapt_db_active, adapt_plan_active, wops, registry_by_id, warmup_ops_count=0)
                wp = build_window_from_op_slice(
                    wops, episode_id="LIVE_northwind_adaptive", window_index=widx, dataset="northwind",
                    split_role="LIVE_EXECUTION", provenance_tag="NEWLY_EXECUTED_SQL_LOG",
                    base_dt=base_dt, true_regime=wops[0]["regime"], true_drift_boundary=(widx == 2), rel_map_by_tid=rel_nw,
                )
                sig = det_live.observe_window(wp, authorized_max_window_index=widx)
                ep_det_ms += sig.evaluation_latency_ms
                c_eval_flag = False
                sw_trig = False
                sw_acc = False
                step_oh = sig.evaluation_latency_ms
                note = sig.reason

                if sig.drift_confirmed:
                    c_eval_flag = True
                    ev_ep, cp_ep = evaluate_adaptive_candidate(
                        dataset="northwind", window=wp, current_plan=adapt_plan_active, snapshot_fingerprint=snap_nw,
                    )
                    ep_opt_ms += ev_ep.optimization_latency_ms
                    step_oh += ev_ep.optimization_latency_ms
                    if ev_ep.decision == "PROCEED_TO_PROBE":
                        sw_trig = True
                        step_oh += probe_overhead_ms
                        ep_probe_ms += probe_overhead_ms
                        if be_res.decision == "SWITCH_APPROVED":
                            tr_ep = execute_offline_mongo_transition(
                                cl,
                                transition_id=f"TR_EP_W{widx:02d}",
                                dataset="northwind",
                                source_db_name=adapt_db_active,
                                target_db_name="smig_exp_p9_ep_adapt_new",
                                old_plan=adapt_plan_active,
                                new_plan=cp_ep,
                                catalog=cat,
                                old_logical_id=adapt_label_active,
                                new_logical_id=ev_ep.candidate_id,
                                transition_label="ADAPTIVE_ECONOMIC_SWITCH",
                            )
                            ep_mig_ms += tr_ep.total_transition_s * 1000.0
                            step_oh += tr_ep.total_transition_s * 1000.0
                            adapt_db_active = "smig_exp_p9_ep_adapt_new"
                            adapt_plan_active = cp_ep
                            adapt_label_active = ev_ep.candidate_id
                            ep_switches += 1
                            sw_acc = True
                            note = "SWITCHED"
                        else:
                            note = f"KEEP_CURRENT({be_res.decision})"
                    det_live.reset_baseline(wp)
                    det_live.trigger_cooldown()

                adapt_steps.append(
                    EpisodeStepRecord(
                        episode_id="LIVE_northwind_adaptive",
                        policy="FULL_ADAPTIVE",
                        window_index=widx,
                        active_schema=adapt_label_active,
                        drift_confirmed=sig.drift_confirmed,
                        candidate_evaluated=c_eval_flag,
                        switch_triggered=sw_trig,
                        switch_accepted=sw_acc,
                        measured_window_wall_ms=round(w_ms, 4),
                        step_overhead_ms=round(step_oh, 4),
                        notes=f"fails={w_f}; {note}",
                    ).model_dump()
                )
            adapt_digests = compute_mongo_table_digests(cl[adapt_db_active], adapt_plan_active, cat)
            final_state_eq = (static_digests == adapt_digests)

            _write_json(ART_ADAPT / "empirical_probe_timings.json", {"generated_at_utc": datetime.now(UTC).isoformat(), "probes": [p.model_dump() for p in probes], "total_probe_overhead_ms": round(probe_overhead_ms, 4)})
            _write_json(ART_ADAPT / "schema_transition_timings.json", {"generated_at_utc": datetime.now(UTC).isoformat(), "probe_build_transition": tr_probe_build.model_dump(), "committed_writes_transition": tr_real.model_dump(), "failure_recovery_drill": tr_recovery.model_dump()})
            _write_json(ART_ADAPT / "post_transition_integrity_results.json", {"committed_writes_preserved": tr_real.committed_writes_preserved, "logical_state_equivalent": tr_real.logical_state_equivalent, "reference_integrity_ok": tr_real.reference_integrity_ok, "max_doc_bson_bytes": tr_real.max_doc_bson_bytes, "recovery_active_db_preserved": tr_recovery.active_db_after == "smig_exp_p9_mutated_src", "status": "PASS" if (tr_real.status == "PASS" and tr_recovery.status == "ROLLED_BACK_SAFELY") else "FAIL"})
            _write_json(ART_ADAPT / "breakeven_results.json", {"generated_at_utc": datetime.now(UTC).isoformat(), **be_res.model_dump()})
            _write_json(
                ART_ADAPT / "static_vs_adaptive_results.json",
                {
                    "generated_at_utc": datetime.now(UTC).isoformat(),
                    "dataset": "northwind",
                    "windows": 6,
                    "ops_per_window": win_size,
                    "total_ops": 6 * win_size,
                    "static_query_execution_ms": round(sum(s["measured_window_wall_ms"] for s in static_steps), 4),
                    "adaptive_query_execution_ms": round(sum(s["measured_window_wall_ms"] for s in adapt_steps), 4),
                    "adaptive_detection_overhead_ms": round(ep_det_ms, 4),
                    "adaptive_optimization_overhead_ms": round(ep_opt_ms, 4),
                    "adaptive_probing_overhead_ms": round(ep_probe_ms, 4),
                    "adaptive_migration_overhead_ms": round(ep_mig_ms, 4),
                    "static_end_to_end_ms": round(sum(s["measured_window_wall_ms"] for s in static_steps), 4),
                    "adaptive_end_to_end_ms": round(sum(s["measured_window_wall_ms"] + s["step_overhead_ms"] for s in adapt_steps), 4),
                    "switches_executed": ep_switches,
                    "final_logical_state_equivalent": final_state_eq,
                    "static_steps": static_steps,
                    "adaptive_steps": adapt_steps,
                },
            )
            print(
                f"STAGE_3_MONGO_COMPLETE: G_nom={be_res.g_nominal_ms_per_window}ms G_cons={be_res.g_conservative_ms_per_window}ms "
                f"M={mig_m_ms:.1f}ms BE_cons={be_res.break_even_conservative_windows} decision={be_res.decision} "
                f"tr_real={tr_real.status} rec={tr_recovery.status} eq={final_state_eq}"
            )

            # Cleanup ALL scratch DBs cleanly
            for dbn in scratch_dbs:
                if dbn in cl.list_database_names():
                    drop_owned_target_safely(cl, dbn)
        finally:
            cl.close()
    finally:
        _ps("stop-mongodb.ps1")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--stage", choices=("all", "mysql", "spark", "mongo"), default="all")
    args = ap.parse_args()
    cfg = yaml.safe_load(CFG_PATH.read_text(encoding="utf-8"))
    if args.stage in ("all", "mysql"):
        _stage_mysql(cfg)
    if args.stage in ("all", "spark"):
        _stage_spark(cfg)
    if args.stage in ("all", "mongo"):
        _stage_mongo(cfg)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
