"""Comprehensive DB-free unit tests with manually verified statistical fixtures (Phase 8 — Section 30)."""
from __future__ import annotations

import json
import math
from pathlib import Path

from schema_mig.benchmark.effect_sizes import (
    cliffs_delta,
    interpret_rank_biserial,
    paired_rank_biserial_correlation,
)
from schema_mig.benchmark.eligibility import (
    analyze_deployment_equivalence,
    verify_phase8_admission,
)
from schema_mig.benchmark.latency import compute_latency_stats
from schema_mig.benchmark.models import (
    ScheduledTrial,
    TrialTimingSummary,
    load_benchmark_config,
)
from schema_mig.benchmark.prediction_validation import (
    compute_error_metrics,
    compute_rank_agreement,
)
from schema_mig.benchmark.protocol import freeze_experimental_protocol
from schema_mig.benchmark.statistical_analysis import (
    apply_holm_within_families,
    evaluate_paired_comparison,
    holm_bonferroni_adjust,
    paired_block_bootstrap_ci,
)
from schema_mig.benchmark.throughput import (
    compute_latency_reduction_pct,
    compute_speedup,
    compute_storage_reduction_pct,
    compute_throughput_improvement_pct,
    compute_throughput_ops_per_sec,
    geometric_mean_positive,
)
from schema_mig.benchmark.trial_scheduler import (
    build_trial_schedule,
    verify_schedule_integrity,
)
from schema_mig.benchmark.validator import validate_trial_accounting


def test_protocol_freeze_and_admission_gate() -> None:
    cfg = load_benchmark_config()
    p1 = freeze_experimental_protocol(cfg)
    p2 = freeze_experimental_protocol(cfg)
    assert p1["config_sha256"] == p2["config_sha256"]
    assert p1["primary_experiment"]["measured_repetitions"] == 10
    assert p1["cache_policy"]["cold_cache_claimed"] is False
    assert p1["outlier_and_exclusion_policy"]["iqr_outlier_removal"] is False

    adm = verify_phase8_admission()
    assert adm["status"] == "PASS"
    assert adm["schedules_verified"] == 20
    assert adm["checks"]["manual_mql_only"] is True
    assert adm["checks"]["b3_strictly_excluded"] is True


def test_deployment_equivalence_and_deterministic_paired_schedule() -> None:
    deps, summary = analyze_deployment_equivalence()
    assert summary["distinct_runtime_equivalent_deployments"] == 18
    assert summary["infeasible_b3_entries"] == 4
    # Every B4 entry across all 4 datasets must reuse its identical B2 deployment
    b4_ents = [d for d in deps if d.strategy_id == "B4"]
    assert len(b4_ents) == 4 and all(d.reused_equivalent_deployment for d in b4_ents)

    cfg = load_benchmark_config()
    s1 = build_trial_schedule(cfg, deps)
    s2 = build_trial_schedule(cfg, deps)
    assert [t.model_dump() for t in s1] == [t.model_dump() for t in s2]
    stats = verify_schedule_integrity(s1)
    assert stats["primary_heldout_distinct"] == 120
    assert stats["primary_heldout_reused"] == 40
    assert stats["secondary_fitting_distinct"] == 240
    assert stats["secondary_fitting_reused"] == 80
    # Reused entries never count inside distinct primary blocks
    prim_b1 = [t for t in s1 if t.block_id == "PRIM_northwind_B01" and not t.reused_equivalent_deployment]
    assert {t.strategy_id for t in prim_b1} == {"B1", "B2", "B5"}


def test_manual_latency_throughput_speedup_and_negative_improvements() -> None:
    # Linear percentile fixture: [10, 20, 30, 40, 50]
    st = compute_latency_stats([50.0, 10.0, 30.0, 40.0, 20.0], percentile_method="linear", min_stable_p99_n=100)
    assert st["n"] == 5
    assert st["min_ms"] == 10.0 and st["max_ms"] == 50.0
    assert st["mean_ms"] == 30.0 and st["p50_ms"] == 30.0
    assert st["iqr_ms"] == 20.0
    assert st["p95_ms"] == 48.0 and st["p99_ms"] == 49.6
    assert math.isclose(st["std_ms"], math.sqrt(250.0), abs_tol=1e-3)
    assert st["p99_stable"] is False

    assert compute_throughput_ops_per_sec(300, 1500.0) == 200.0
    assert compute_speedup(200.0, 100.0) == 2.0
    assert compute_speedup(100.0, 200.0) == 0.5  # negative improvement preserved!
    assert compute_latency_reduction_pct(100.0, 125.0) == -25.0
    assert compute_throughput_improvement_pct(200.0, 150.0) == -25.0
    assert compute_storage_reduction_pct(1000.0, 1200.0) == -20.0
    assert math.isclose(geometric_mean_positive([2.0, 8.0]) or 0.0, 4.0, abs_tol=1e-12)
    assert geometric_mean_positive([2.0, -1.0]) is None


def test_manual_effect_sizes_holm_bootstrap_and_wilcoxon() -> None:
    # Manual paired rank-biserial: diffs = [+10, +20, -5, +15] -> abs [10,20,5,15] -> ranks [2,4,1,3]
    # W+ = 2+4+3 = 9, W- = 1 -> r_rb = (9 - 1) / 10 = +0.8
    r_rb = paired_rank_biserial_correlation([10.0, 20.0, -5.0, 15.0])
    assert r_rb is not None and math.isclose(r_rb, 0.8, abs_tol=1e-12)
    assert interpret_rank_biserial(0.8) == "LARGE"
    assert paired_rank_biserial_correlation([0.0, 0.0]) is None

    # Manual Cliff's delta: A=[10, 20], B=[15, 25] -> pairs: (10,15)<,(10,25)<,(20,15)>,(20,25)< => (1-3)/4 = -0.5
    cd = cliffs_delta([10.0, 20.0], [15.0, 25.0])
    assert cd is not None and math.isclose(cd, -0.5, abs_tol=1e-12)

    # Manual Holm-Bonferroni: raw=[0.01, 0.04, 0.03] -> sorted [0.01(x3=0.03), 0.03(x2=0.06), 0.04(x1=0.06 monotonic max)]
    adj = holm_bonferroni_adjust([0.01, 0.04, 0.03])
    assert adj == [0.03, 0.06, 0.06]
    assert holm_bonferroni_adjust([None, 0.02, None]) == [None, 0.02, None]

    # Bootstrap reproducibility
    ref = [100.0, 102.0, 99.0, 101.0, 103.0, 98.0, 100.0, 104.0, 101.0, 99.0]
    cand = [80.0, 81.0, 79.0, 82.0, 80.0, 78.0, 81.0, 83.0, 79.0, 80.0]
    ci1 = paired_block_bootstrap_ci(ref, cand, n_resamples=2000, seed=42)
    ci2 = paired_block_bootstrap_ci(ref, cand, n_resamples=2000, seed=42)
    assert ci1 == ci2 and ci1[0] > 0.0 and ci1[2] > 1.0

    # Zero-difference case never fabricates p-value
    zrow = evaluate_paired_comparison(
        comparison_family="fam_z", dataset="northwind", workload_id="w", reference_strategy="B1", candidate_strategy="B5",
        ref_block_ms=[10.0, 10.0, 10.0], cand_block_ms=[10.0, 10.0, 10.0], n_resamples=500,
    )
    assert zrow.raw_p_value is None and "ALL_ZERO_DIFFERENCES" in zrow.test_note

    # Valid paired comparison + Holm adjustment
    srow1 = evaluate_paired_comparison(
        comparison_family="f1", dataset="sakila", workload_id="w", reference_strategy="B1", candidate_strategy="B5",
        ref_block_ms=ref, cand_block_ms=cand, n_resamples=1000, seed=7,
    )
    srow2 = evaluate_paired_comparison(
        comparison_family="f1", dataset="sakila", workload_id="w", reference_strategy="B2", candidate_strategy="B5",
        ref_block_ms=cand, cand_block_ms=ref, n_resamples=1000, seed=7,
    )
    adj_rows = apply_holm_within_families([srow1, srow2], alpha=0.05)
    assert adj_rows[0].direction == "B5_FASTER" and adj_rows[0].statistically_significant is True
    assert adj_rows[1].direction == "B2_FASTER" and adj_rows[1].latency_reduction_pct < 0.0


def test_prediction_validation_and_trial_accounting_guards() -> None:
    ra_perf = compute_rank_agreement([1.0, 2.0, 3.0], [10.0, 20.0, 30.0])
    assert ra_perf["spearman_rho"] == 1.0 and ra_perf["kendall_tau"] == 1.0 and ra_perf["pairwise_agreement"] == 1.0
    ra_inv = compute_rank_agreement([1.0, 2.0, 3.0], [30.0, 20.0, 10.0])
    assert ra_inv["spearman_rho"] == -1.0 and ra_inv["pairwise_agreement"] == 0.0
    em = compute_error_metrics([10.0, 20.0], [12.0, 18.0])
    assert em["mae"] == 2.0 and em["rmse"] == 2.0

    # Trial accounting catches duplicates, missing trials, and zero durations
    st_t = ScheduledTrial(
        trial_id="T1", experiment_group="primary_heldout", block_id="B1", block_index=1, order_within_block=1,
        seed=1, dataset="northwind", workload_id="nw", workload_mix="read_heavy",
        schedule_path="x", schedule_sha256="a" * 64, strategy_id="B1", logical_id="northwind/B1",
        deployment_group="g", target_db_name="db", physical_target_id="p", plan_sha256="b" * 64,
        snapshot_fingerprint="c" * 64, is_pure_read=True, warmup_passes=2,
    )
    rec_ok = TrialTimingSummary(
        trial_id="T1", block_id="B1", experiment_group="primary_heldout", dataset="northwind", strategy_id="B1",
        logical_id="northwind/B1", deployment_group="g", workload_id="nw", workload_mix="read_heavy", engine="mongodb",
        starting_state_fingerprint="c" * 64, warmup_passes=2, restore_duration_ms=0.0, cache_prep_duration_ms=1.0,
        start_timestamp_utc="2026-12-29T00:00:00Z", end_timestamp_utc="2026-12-29T00:00:01Z",
        total_ops=10, read_ops=10, write_ops=0, successful_ops=10, failed_ops=0,
        workload_wall_ns=1_000_000, workload_wall_ms=1.0, sum_op_ms=1.0, ops_per_sec=10000.0,
        logical_rows_returned=10, logical_rows_modified=0, physical_document_mutations=0,
    )
    assert validate_trial_accounting([st_t], [rec_ok])["status"] == "PASS"
    assert validate_trial_accounting([st_t], [rec_ok, rec_ok])["status"] == "FAIL"  # duplicate!
    assert validate_trial_accounting([st_t], [])["status"] == "FAIL"  # missing!
    assert validate_trial_accounting([st_t], [rec_ok.model_copy(update={"workload_wall_ns": 0})])["status"] == "FAIL"


def test_ablation_and_artifact_leakage_isolation() -> None:
    ab_p = Path("artifacts/benchmark/ablation_results.csv")
    assert ab_p.exists()
    ab_cfg = json.loads(Path("artifacts/benchmark/ablation_configuration.json").read_text(encoding="utf-8"))
    assert ab_cfg["frozen_b5_preserved"] is True
    # Frozen B5 plan manifest must still match Phase 5 hashes untouched
    adm = verify_phase8_admission()
    assert adm["checks"]["frozen_plans_intact"] is True
    assert adm["checks"]["heldout_predeclared_mapping"] is True
