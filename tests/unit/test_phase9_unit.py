"""Phase 9 unit tests covering drift math, leakage protection, candidate feasibility, break-even & rollback."""
from __future__ import annotations

from datetime import UTC, datetime, timedelta
from unittest.mock import MagicMock

import pytest

from schema_mig.adaptive.breakeven import (
    INFINITE_LABEL,
    compute_break_even_windows,
    evaluate_break_even_decision,
)
from schema_mig.adaptive.candidate_evaluator import evaluate_adaptive_candidate
from schema_mig.adaptive.drift_detector import (
    CausalDriftDetector,
    TemporalLeakageError,
    compute_js_divergence,
    compute_rw_delta,
)
from schema_mig.adaptive.models import EmpiricalProbeResult, WindowProfile
from schema_mig.adaptive.transition_engine import execute_offline_mongo_transition


def _make_win(
    idx: int,
    *,
    templates: dict[str, int],
    rels: dict[str, int] | None = None,
    read_ops: int = 36,
    op_count: int = 40,
    regime: str = "STABLE",
) -> WindowProfile:
    t0 = datetime(2026, 12, 30, 12, 0, tzinfo=UTC) + timedelta(minutes=2 * idx)
    t1 = t0 + timedelta(minutes=1)
    return WindowProfile(
        episode_id="UNIT_EP",
        window_index=idx,
        dataset="northwind",
        split_role="TEST_EVALUATION",
        provenance_tag="SYNTHETIC_DETECTOR_FIXTURE",
        start_timestamp_utc=t0.isoformat(),
        end_timestamp_utc=t1.isoformat(),
        op_count=op_count,
        read_ops=read_ops,
        write_ops=op_count - read_ops,
        read_ratio=read_ops / max(1, op_count),
        template_counts=templates,
        relationship_counts=rels or {"rel_a": 10},
        true_regime=regime,
        true_drift_boundary=False,
    )


def test_drift_jsd_identical_and_disjoint_and_rw_delta() -> None:
    p = {"T1": 20, "T2": 20}
    q = {"T1": 20, "T2": 20}
    disj = {"T3": 20, "T4": 20}
    assert compute_js_divergence(p, q) == 0.0
    assert compute_js_divergence(p, disj) == 1.0
    assert compute_rw_delta(0.20, 0.95) == pytest.approx(0.75)


def test_persistent_drift_cooldown_and_min_obs() -> None:
    det = CausalDriftDetector(
        jsd_template_threshold=0.20,
        rw_ratio_delta_threshold=0.25,
        jsd_relationship_threshold=0.20,
        persistence_windows=2,
        cooldown_windows=2,
        min_observations_per_window=30,
    )
    w0 = _make_win(0, templates={"R1": 36, "W1": 4}, read_ops=36)
    assert det.observe_window(w0).reason == "BASELINE_INITIALIZED"

    # Transient 1-window spike should NOT confirm under persistence=2
    w1 = _make_win(1, templates={"W1": 36, "R1": 4}, read_ops=4)
    s1 = det.observe_window(w1)
    assert s1.raw_threshold_exceeded is True
    assert s1.drift_confirmed is False

    # Recover to stable -> streak resets
    w2 = _make_win(2, templates={"R1": 36, "W1": 4}, read_ops=36)
    s2 = det.observe_window(w2)
    assert s2.persistence_streak == 0
    assert s2.drift_confirmed is False

    # Two consecutive shifted windows confirm drift!
    w3 = _make_win(3, templates={"W1": 36, "R1": 4}, read_ops=4)
    w4 = _make_win(4, templates={"W1": 36, "R1": 4}, read_ops=4)
    assert det.observe_window(w3).drift_confirmed is False
    s4 = det.observe_window(w4)
    assert s4.drift_confirmed is True

    # Cooldown suppresses for 2 windows
    det.reset_baseline(w4)
    det.trigger_cooldown()
    w5 = _make_win(5, templates={"A1": 40}, read_ops=40)
    w6 = _make_win(6, templates={"A1": 40}, read_ops=40)
    assert det.observe_window(w5).reason == "COOLDOWN_SUPPRESSED"
    assert det.observe_window(w6).reason == "COOLDOWN_SUPPRESSED"

    # Insufficient observations never confirms
    w7 = _make_win(7, templates={"R1": 10}, read_ops=10, op_count=10)
    assert det.observe_window(w7).reason == "INSUFFICIENT_OBSERVATIONS"


def test_temporal_leakage_rejection() -> None:
    det = CausalDriftDetector(
        jsd_template_threshold=0.20,
        rw_ratio_delta_threshold=0.25,
        jsd_relationship_threshold=0.20,
    )
    w0 = _make_win(0, templates={"R1": 40})
    w1 = _make_win(1, templates={"R1": 40})
    det.observe_window(w0, authorized_max_window_index=0)
    with pytest.raises(TemporalLeakageError):
        det.observe_window(w1, authorized_max_window_index=0)
    with pytest.raises(TemporalLeakageError):
        det.observe_window(w0, authorized_max_window_index=5)


def test_equivalent_schema_and_candidate_feasibility() -> None:
    import json
    from pathlib import Path

    from schema_mig.schema.models import SchemaMappingPlan

    root = Path(__file__).resolve().parents[2]
    man = json.loads((root / "artifacts" / "datasets" / "dataset_manifest.json").read_text(encoding="utf-8"))
    snap_nw = man["datasets"]["northwind"]["schema_fingerprint_sha256"]
    bal_plan = SchemaMappingPlan(
        **json.loads((root / "artifacts" / "optimizer" / "schema_plans" / "northwind" / "B5_balanced_fitting.json").read_text(encoding="utf-8"))
    )
    # Build window matching balanced Northwind counts -> should cleanly compare or produce valid feasible check
    w_bal = _make_win(0, templates={"NW_R01": 20, "NW_W01": 20}, read_ops=20, op_count=40)
    ev, _cp = evaluate_adaptive_candidate(
        dataset="northwind", window=w_bal, current_plan=bal_plan, snapshot_fingerprint=snap_nw,
    )
    assert ev.bson_feasible is True
    assert ev.growth_feasible is True
    assert ev.structural_coherent is True
    assert ev.max_projected_bson_bytes < 16_777_216


def test_breakeven_arithmetic_negative_savings_and_horizon() -> None:
    assert compute_break_even_windows(g_ms_per_window=0.0, migration_cost_m_ms=5000.0, switching_overhead_o_ms=500.0) == INFINITE_LABEL
    assert compute_break_even_windows(g_ms_per_window=-120.0, migration_cost_m_ms=5000.0, switching_overhead_o_ms=500.0) == INFINITE_LABEL
    assert compute_break_even_windows(g_ms_per_window=500.0, migration_cost_m_ms=4200.0, switching_overhead_o_ms=100.0) == 9

    # Retains negative probe difference conservatively even when median is positive!
    probes_mixed = [
        EmpiricalProbeResult(probe_index=1, block_id="B1", dataset="northwind", current_logical_id="C", candidate_id="K", probe_ops=40, warmup_ops=8, current_wall_ms=1000.0, candidate_wall_ms=900.0, paired_saving_ms=100.0, current_failed_ops=0, candidate_failed_ops=0),
        EmpiricalProbeResult(probe_index=2, block_id="B2", dataset="northwind", current_logical_id="C", candidate_id="K", probe_ops=40, warmup_ops=8, current_wall_ms=1000.0, candidate_wall_ms=900.0, paired_saving_ms=100.0, current_failed_ops=0, candidate_failed_ops=0),
        EmpiricalProbeResult(probe_index=3, block_id="B3", dataset="northwind", current_logical_id="C", candidate_id="K", probe_ops=40, warmup_ops=8, current_wall_ms=900.0, candidate_wall_ms=950.0, paired_saving_ms=-50.0, current_failed_ops=0, candidate_failed_ops=0),
    ]
    be_neg = evaluate_break_even_decision(
        dataset="northwind", current_logical_id="C", candidate_id="K", probes=probes_mixed,
        migration_cost_m_ms=1000.0, switching_overhead_o_ms=100.0, planning_horizon_windows=20,
    )
    assert be_neg.g_nominal_ms_per_window == 100.0
    assert be_neg.g_conservative_ms_per_window == -50.0
    assert be_neg.break_even_conservative_windows == INFINITE_LABEL
    assert be_neg.decision == "KEEP_CURRENT_BREAK_EVEN_REJECTED"

    # Insufficient horizon check (positive savings but breaks even at 30 > 20)
    probes_slow = [
        EmpiricalProbeResult(probe_index=i, block_id=f"B{i}", dataset="northwind", current_logical_id="C", candidate_id="K", probe_ops=40, warmup_ops=8, current_wall_ms=1100.0, candidate_wall_ms=1000.0, paired_saving_ms=100.0, current_failed_ops=0, candidate_failed_ops=0)
        for i in (1, 2, 3)
    ]
    be_long = evaluate_break_even_decision(
        dataset="northwind", current_logical_id="C", candidate_id="K", probes=probes_slow,
        migration_cost_m_ms=2500.0, switching_overhead_o_ms=500.0, planning_horizon_windows=20,
    )
    assert be_long.break_even_conservative_windows == 30
    assert be_long.decision == "KEEP_CURRENT_BREAK_EVEN_REJECTED"

    # Approved when conservative savings recover within H=20
    be_ok = evaluate_break_even_decision(
        dataset="northwind", current_logical_id="C", candidate_id="K", probes=probes_slow,
        migration_cost_m_ms=800.0, switching_overhead_o_ms=200.0, planning_horizon_windows=20,
    )
    assert be_ok.break_even_conservative_windows == 10
    assert be_ok.net_benefit_conservative_by_horizon_ms["20"] == 1000.0
    assert be_ok.decision == "SWITCH_APPROVED"


def test_transition_engine_rejects_unowned_prefix() -> None:
    cl = MagicMock()
    dummy = MagicMock()
    with pytest.raises(PermissionError):
        execute_offline_mongo_transition(
            cl,
            transition_id="BAD",
            dataset="northwind",
            source_db_name="prod_unowned",
            target_db_name="smig_ok",
            old_plan=dummy,
            new_plan=dummy,
            catalog={},
            old_logical_id="A",
            new_logical_id="B",
        )
