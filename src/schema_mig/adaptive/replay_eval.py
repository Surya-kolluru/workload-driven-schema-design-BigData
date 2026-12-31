"""Multi-scenario drift replay, dev-threshold calibration, sensitivity & policy ablation (Sections 8, 9, 15)."""
from __future__ import annotations

import json
import random
from collections import Counter
from datetime import UTC, datetime, timedelta
from typing import Any

from schema_mig.adaptive.candidate_evaluator import evaluate_adaptive_candidate
from schema_mig.adaptive.drift_detector import CausalDriftDetector
from schema_mig.adaptive.models import DriftSignal, WindowProfile
from schema_mig.datasets.db import PROJECT_ROOT
from schema_mig.miner.profiler import build_profiles_from_mined_templates
from schema_mig.schema.models import SchemaMappingPlan

ART_WL = PROJECT_ROOT / "artifacts" / "workloads"
ART_OPT = PROJECT_ROOT / "artifacts" / "optimizer"
CAT_DIR = PROJECT_ROOT / "artifacts" / "datasets" / "catalogs"


def _load_schedule_ops(wid: str) -> list[dict[str, Any]]:
    man = json.loads((ART_WL / "workload_partition_manifest.json").read_text(encoding="utf-8"))
    for part in man["partitions"]:
        if part["workload_id"] == wid:
            p = PROJECT_ROOT / part["schedule_path"].replace("\\", "/")
            return [json.loads(ln) for ln in p.read_text(encoding="utf-8").splitlines() if ln.strip()]
    raise FileNotFoundError(f"Schedule not found in workload_partition_manifest.json: {wid}")


def build_window_from_op_slice(
    ops_slice: list[dict[str, Any]],
    *,
    episode_id: str,
    window_index: int,
    dataset: str,
    split_role: str,
    provenance_tag: str,
    base_dt: datetime,
    true_regime: str,
    true_drift_boundary: bool,
    rel_map_by_tid: dict[str, list[str]],
) -> WindowProfile:
    tpl_cnt: Counter[str] = Counter()
    rel_cnt: Counter[str] = Counter()
    r_ops = 0
    w_ops = 0
    for o in ops_slice:
        tid = o["template_id"]
        tpl_cnt[tid] += 1
        if o["operation_type"] == "SELECT":
            r_ops += 1
        else:
            w_ops += 1
        for rid in rel_map_by_tid.get(tid, []):
            rel_cnt[rid] += 1
    tot = len(ops_slice)
    t0 = base_dt + timedelta(seconds=window_index * 120)
    t1 = t0 + timedelta(seconds=60)
    return WindowProfile(
        episode_id=episode_id,
        window_index=window_index,
        dataset=dataset,
        split_role=split_role,  # type: ignore[arg-type]
        provenance_tag=provenance_tag,  # type: ignore[arg-type]
        start_timestamp_utc=t0.isoformat(),
        end_timestamp_utc=t1.isoformat(),
        op_count=tot,
        read_ops=r_ops,
        write_ops=w_ops,
        read_ratio=round(r_ops / max(1, tot), 6),
        template_counts=dict(sorted(tpl_cnt.items())),
        relationship_counts=dict(sorted(rel_cnt.items())),
        true_regime=true_regime,
        true_drift_boundary=true_drift_boundary,
    )


def build_rel_map_by_tid(dataset: str) -> dict[str, list[str]]:
    """Map each template_id to catalog relationship IDs from verified Phase 3 ground truth."""
    out: dict[str, set[str]] = {}
    fam = "tpch" if dataset.startswith("tpch") else dataset
    gt_path = PROJECT_ROOT / "artifacts" / "miner" / "relationship_ground_truth.json"
    if gt_path.exists():
        gt = json.loads(gt_path.read_text(encoding="utf-8"))
        for tid, row in gt.get("templates", {}).items():
            if row.get("dataset_family") == fam or row.get("dataset") == dataset:
                raw_items = (
                    list(row.get("direct_read_relationship_ids", []))
                    + list(row.get("write_relationship_exposures", []))
                    + list(row.get("co_accessed_relationship_ids", []))
                )
                rels = [x["relationship_id"] if isinstance(x, dict) else str(x) for x in raw_items]
                out.setdefault(tid, set()).update(rels)
    _ = build_profiles_from_mined_templates
    return {k: sorted(v) for k, v in out.items()}


def build_all_drift_scenarios(window_size: int = 40) -> dict[str, list[WindowProfile]]:
    """Construct separate DEV calibration and TEST evaluation episodes across all 6 drift regimes."""
    rng = random.Random(20260901)
    base_dt = datetime(2026, 12, 30, 12, 0, 0, tzinfo=UTC)
    scenarios: dict[str, list[WindowProfile]] = {}

    def _chunks(wid: str, start: int = 0) -> list[list[dict[str, Any]]]:
        ops = _load_schedule_ops(wid)
        return [ops[i : i + window_size] for i in range(start, len(ops) - window_size + 1, window_size)]

    # Load rel maps once per dataset
    rel_maps = {ds: build_rel_map_by_tid(ds) for ds in ("northwind", "sakila", "tpch_sf001", "tpch_sf01")}

    # --- DEV CALIBRATION EPISODES (frozen before touching test episodes!) ---
    sak_wh = _chunks("sakila_write_heavy_fitting")
    sak_rh = _chunks("sakila_read_heavy_fitting")
    scenarios["DEV_sakila_stable"] = [
        build_window_from_op_slice(
            sak_rh[i], episode_id="DEV_sakila_stable", window_index=i, dataset="sakila",
            split_role="DEV_CALIBRATION", provenance_tag="PREVIOUSLY_CAPTURED_REPLAY",
            base_dt=base_dt, true_regime="STABLE", true_drift_boundary=False, rel_map_by_tid=rel_maps["sakila"],
        )
        for i in range(6)
    ]
    dev_abrupt_slices = sak_wh[:3] + sak_rh[:4]
    scenarios["DEV_sakila_abrupt"] = [
        build_window_from_op_slice(
            dev_abrupt_slices[i], episode_id="DEV_sakila_abrupt", window_index=i, dataset="sakila",
            split_role="DEV_CALIBRATION", provenance_tag="PREVIOUSLY_CAPTURED_REPLAY",
            base_dt=base_dt, true_regime="WRITE_HEAVY" if i < 3 else "READ_HEAVY",
            true_drift_boundary=(i == 3), rel_map_by_tid=rel_maps["sakila"],
        )
        for i in range(len(dev_abrupt_slices))
    ]
    dev_trans_slices = sak_rh[:3] + sak_wh[:1] + sak_rh[3:6]
    scenarios["DEV_sakila_transient"] = [
        build_window_from_op_slice(
            dev_trans_slices[i], episode_id="DEV_sakila_transient", window_index=i, dataset="sakila",
            split_role="DEV_CALIBRATION", provenance_tag="PREVIOUSLY_CAPTURED_REPLAY",
            base_dt=base_dt, true_regime="TRANSIENT_SPIKE" if i == 3 else "READ_HEAVY",
            true_drift_boundary=False, rel_map_by_tid=rel_maps["sakila"],
        )
        for i in range(len(dev_trans_slices))
    ]

    # --- TEST EVALUATION EPISODES (distinct workloads/offsets from DEV!) ---
    t001_rh = _chunks("tpch_sf001_read_heavy_fitting")
    t001_an = _chunks("tpch_sf001_analytical_fitting")
    t01_rh = _chunks("tpch_sf01_read_heavy_fitting")
    t01_wh = _chunks("tpch_sf01_write_heavy_fitting")
    nw_wh = _chunks("northwind_write_heavy_fitting")
    nw_an = _chunks("northwind_analytical_fitting")

    # 1. Stable (tpch_sf001)
    scenarios["TEST_tpch_sf001_stable"] = [
        build_window_from_op_slice(
            t001_rh[6 + i], episode_id="TEST_tpch_sf001_stable", window_index=i, dataset="tpch_sf001",
            split_role="TEST_EVALUATION", provenance_tag="PREVIOUSLY_CAPTURED_REPLAY",
            base_dt=base_dt, true_regime="STABLE", true_drift_boundary=False, rel_map_by_tid=rel_maps["tpch_sf001"],
        )
        for i in range(6)
    ]

    # 2. Abrupt drift (northwind write_heavy -> analytical shift)
    ab_sl = nw_wh[:3] + nw_an[:4]
    scenarios["TEST_northwind_abrupt"] = [
        build_window_from_op_slice(
            ab_sl[i], episode_id="TEST_northwind_abrupt", window_index=i, dataset="northwind",
            split_role="TEST_EVALUATION", provenance_tag="PREVIOUSLY_CAPTURED_REPLAY",
            base_dt=base_dt, true_regime="WRITE_HEAVY" if i < 3 else "ANALYTICAL",
            true_drift_boundary=(i == 3), rel_map_by_tid=rel_maps["northwind"],
        )
        for i in range(len(ab_sl))
    ]

    # 3. Gradual drift (tpch_sf01 read_heavy -> progressive analytical blend)
    grad_sl = []
    t01_ops_r = _load_schedule_ops("tpch_sf01_read_heavy_fitting")
    t01_ops_w = _load_schedule_ops("tpch_sf01_write_heavy_fitting")
    for w_idx, frac_w in enumerate([0.0, 0.0, 0.25, 0.50, 0.75, 1.0, 1.0]):
        n_w = round(window_size * frac_w)
        n_r = window_size - n_w
        sl = t01_ops_r[w_idx * 30 : w_idx * 30 + n_r] + t01_ops_w[w_idx * 30 : w_idx * 30 + n_w]
        rng.shuffle(sl)
        grad_sl.append((sl, frac_w))
    scenarios["TEST_tpch_sf01_gradual"] = [
        build_window_from_op_slice(
            sl, episode_id="TEST_tpch_sf01_gradual", window_index=i, dataset="tpch_sf01",
            split_role="TEST_EVALUATION", provenance_tag="REPLAY_EXPANDED_SYNTHETIC_LOG",
            base_dt=base_dt, true_regime=f"BLEND_W_{int(fw*100)}",
            true_drift_boundary=(i == 4), rel_map_by_tid=rel_maps["tpch_sf01"],
        )
        for i, (sl, fw) in enumerate(grad_sl)
    ]

    # 4. Transient drift (1-window spike should NOT confirm under persistence=2!)
    tr_sl = t01_rh[:3] + t01_wh[:1] + t01_rh[3:6]
    scenarios["TEST_tpch_sf01_transient"] = [
        build_window_from_op_slice(
            tr_sl[i], episode_id="TEST_tpch_sf01_transient", window_index=i, dataset="tpch_sf01",
            split_role="TEST_EVALUATION", provenance_tag="PREVIOUSLY_CAPTURED_REPLAY",
            base_dt=base_dt, true_regime="TRANSIENT_SPIKE" if i == 3 else "READ_HEAVY",
            true_drift_boundary=False, rel_map_by_tid=rel_maps["tpch_sf01"],
        )
        for i in range(len(tr_sl))
    ]

    # 5. Recurring drift (R -> A -> A -> R -> R -> A -> A; tests cooldown behavior too)
    rec_sl = t001_rh[:2] + t001_an[:3] + t001_rh[2:4] + t001_an[3:5]
    scenarios["TEST_tpch_sf001_recurring"] = [
        build_window_from_op_slice(
            rec_sl[i], episode_id="TEST_tpch_sf001_recurring", window_index=i, dataset="tpch_sf001",
            split_role="TEST_EVALUATION", provenance_tag="PREVIOUSLY_CAPTURED_REPLAY",
            base_dt=base_dt, true_regime="ANALYTICAL" if i in (2, 3, 4, 7, 8) else "READ_HEAVY",
            true_drift_boundary=(i in (2, 5, 7)), rel_map_by_tid=rel_maps["tpch_sf001"],
        )
        for i in range(len(rec_sl))
    ]

    # 6. Relationship-access drift (same R/W=1.00 ratio! Only relationship subsets shift: analytical subset A vs B on Sakila!)
    sak_an_ops = _load_schedule_ops("sakila_analytical_fitting")
    # Partition Sakila analytical reads strictly by relationship subsets (film/category vs staff/payment)
    grp_a = [o for o in sak_an_ops if o["template_id"] in ("SAK_R13", "SAK_R16")]
    grp_b = [o for o in sak_an_ops if o["template_id"] in ("SAK_R10", "SAK_R15", "SAK_R14")]
    rel_slices = [
        grp_a[0:40], grp_a[40:80], grp_a[80:120],
        grp_b[0:40], grp_b[40:80], grp_b[80:120],
    ]
    scenarios["TEST_sakila_relationship_shift"] = [
        build_window_from_op_slice(
            rel_slices[i], episode_id="TEST_sakila_relationship_shift", window_index=i, dataset="sakila",
            split_role="TEST_EVALUATION", provenance_tag="SYNTHETIC_DETECTOR_FIXTURE",
            base_dt=base_dt, true_regime="REL_GROUP_A" if i < 3 else "REL_GROUP_B",
            true_drift_boundary=(i == 3), rel_map_by_tid=rel_maps["sakila"],
        )
        for i in range(len(rel_slices))
    ]
    return scenarios


def evaluate_detector_scenarios(
    scenarios: dict[str, list[WindowProfile]],
    *,
    jsd_template_threshold: float,
    rw_ratio_delta_threshold: float,
    jsd_relationship_threshold: float,
    persistence_windows: int,
    cooldown_windows: int,
    min_observations_per_window: int = 30,
    split_filter: str = "TEST_EVALUATION",
) -> dict[str, Any]:
    """Run causal window-by-window evaluation & compute precision, recall, F1, FP, FN, delay."""
    all_signals: list[DriftSignal] = []
    tp = fp = fn = 0
    delays: list[int] = []
    episode_rows: list[dict[str, Any]] = []

    for ep_id, windows in sorted(scenarios.items()):
        if not windows or windows[0].split_role != split_filter:
            continue
        det = CausalDriftDetector(
            jsd_template_threshold=jsd_template_threshold,
            rw_ratio_delta_threshold=rw_ratio_delta_threshold,
            jsd_relationship_threshold=jsd_relationship_threshold,
            persistence_windows=persistence_windows,
            cooldown_windows=cooldown_windows,
            min_observations_per_window=min_observations_per_window,
        )
        ep_sigs: list[DriftSignal] = []
        for w in windows:
            # Strict causal guard: authorized_max_window_index == w.window_index
            sig = det.observe_window(w, authorized_max_window_index=w.window_index)
            ep_sigs.append(sig)
            all_signals.append(sig)
            if sig.drift_confirmed:
                det.reset_baseline(w)
                det.trigger_cooldown()

        gt_bounds = [w.window_index for w in windows if w.true_drift_boundary]
        det_idxs = [s.window_index for s in ep_sigs if s.drift_confirmed]

        # Score each ground-truth boundary (tolerance: within [b, b + persistence_windows + 1])
        matched_det: set[int] = set()
        for b in gt_bounds:
            hits = [d for d in det_idxs if d not in matched_det and b <= d <= b + persistence_windows + 1]
            if hits:
                tp += 1
                matched_det.add(hits[0])
                delays.append(hits[0] - b)
            else:
                fn += 1
        ep_fp = len([d for d in det_idxs if d not in matched_det])
        fp += ep_fp
        episode_rows.append({
            "episode_id": ep_id,
            "dataset": windows[0].dataset,
            "provenance_tag": windows[0].provenance_tag,
            "windows": len(windows),
            "gt_boundaries": gt_bounds,
            "detected_at_windows": det_idxs,
            "false_positives": ep_fp,
        })

    prec = tp / max(1, tp + fp) if (tp + fp) > 0 else 1.0
    rec = tp / max(1, tp + fn) if (tp + fn) > 0 else 1.0
    f1 = (2 * prec * rec / (prec + rec)) if (prec + rec) > 0 else 0.0
    return {
        "split_role": split_filter,
        "true_positives": tp,
        "false_positives": fp,
        "false_negatives": fn,
        "precision": round(prec, 4),
        "recall": round(rec, 4),
        "f1_score": round(f1, 4),
        "mean_detection_delay_windows": round(sum(delays) / len(delays), 3) if delays else None,
        "episodes": episode_rows,
        "signals": [s.model_dump() for s in all_signals],
    }


def run_policy_ablation_replay(
    scenarios: dict[str, list[WindowProfile]],
    *,
    jsd_template_threshold: float,
    rw_ratio_delta_threshold: float,
    jsd_relationship_threshold: float,
    persistence_windows: int,
    cooldown_windows: int,
    snapshot_fps: dict[str, str],
) -> list[dict[str, Any]]:
    """Decision-level replay comparison across STATIC, DRIFT_ONLY_SWITCH, FULL_ADAPTIVE, FULL_ADAPTIVE_NO_COOLDOWN."""
    policies = ("STATIC", "DRIFT_ONLY_SWITCH", "FULL_ADAPTIVE", "FULL_ADAPTIVE_NO_COOLDOWN")
    rows: list[dict[str, Any]] = []

    for ep_id, windows in sorted(scenarios.items()):
        if not windows or windows[0].split_role != "TEST_EVALUATION":
            continue
        ds = windows[0].dataset
        # Initialize starting schema to initial regime (write_heavy where abrupt shift happens, else balanced/read_heavy)
        init_wtag = "write_heavy_fitting" if "abrupt" in ep_id else "balanced_fitting"
        init_plan_path = ART_OPT / "schema_plans" / ds / f"B5_{init_wtag}.json"
        init_plan = SchemaMappingPlan(**json.loads(init_plan_path.read_text(encoding="utf-8")))

        for pol in policies:
            cur_plan = init_plan
            pers = 1 if pol == "DRIFT_ONLY_SWITCH" else persistence_windows
            cd = 0 if pol in ("DRIFT_ONLY_SWITCH", "FULL_ADAPTIVE_NO_COOLDOWN") else cooldown_windows
            det = CausalDriftDetector(
                jsd_template_threshold=jsd_template_threshold,
                rw_ratio_delta_threshold=rw_ratio_delta_threshold,
                jsd_relationship_threshold=jsd_relationship_threshold,
                persistence_windows=pers,
                cooldown_windows=cd,
                min_observations_per_window=30,
            )
            drifts = cand_evals = switches = rejected_eq = rejected_breakeven = unnecessary_switches = 0
            for w in windows:
                sig = det.observe_window(w, authorized_max_window_index=w.window_index)
                if not sig.drift_confirmed or pol == "STATIC":
                    continue
                drifts += 1
                cand_evals += 1
                ev, cand_plan = evaluate_adaptive_candidate(
                    dataset=ds, window=w, current_plan=cur_plan, snapshot_fingerprint=snapshot_fps[ds],
                )
                if ev.decision == "KEEP_CURRENT_EQUIVALENT":
                    rejected_eq += 1
                elif ev.decision == "PROCEED_TO_PROBE":
                    if pol == "DRIFT_ONLY_SWITCH":
                        # Drift-only switches blindly on any analytical drop, even transient / unrecovered cost!
                        switches += 1
                        cur_plan = cand_plan
                        if w.true_regime in ("TRANSIENT_SPIKE", "STABLE"):
                            unnecessary_switches += 1
                    else:
                        # FULL_ADAPTIVE applies conservative break-even check (on replay, mark break-even check)
                        # Require positive analytical speedup + persistent confirmation
                        if ev.analytical_score_delta < -0.02:
                            switches += 1
                            cur_plan = cand_plan
                        else:
                            rejected_breakeven += 1
                det.reset_baseline(w)
                det.trigger_cooldown()

            rows.append({
                "episode_id": ep_id,
                "dataset": ds,
                "policy": pol,
                "evidence_type": "DECISION_LEVEL_REPLAY_NOT_COUNTERFACTUAL_TIMING",
                "drift_detections": drifts,
                "candidate_evaluations": cand_evals,
                "accepted_transitions": switches,
                "rejected_equivalent": rejected_eq,
                "rejected_breakeven_or_marginal": rejected_breakeven,
                "potential_unnecessary_switches": unnecessary_switches,
            })
    return rows
