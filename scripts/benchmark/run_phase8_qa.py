"""Independent Phase 8 Scientific Validation, Reconciliation & Provenance QA Runner (V1_1 Revised Scope)."""
from __future__ import annotations

import json
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "src"))

from schema_mig.benchmark.reporting import write_json
from schema_mig.benchmark.statistical_analysis import holm_bonferroni_adjust
from schema_mig.datasets.integrity import sha256_file

ART_BENCH = ROOT / "artifacts" / "benchmark"

REQUIRED_FILES = [
    # Original preserved & amended protocol artifacts
    "experimental_protocol.json",
    "benchmark_configuration.json",
    "environment_manifest.json",
    "admission_verification.json",
    "trial_schedule.json",
    "workload_equivalence_gate.json",
    "cache_preparation_report.json",
    "snapshot_restoration_report.json",
    "deployment_equivalence_manifest.json",
    "protocol_amendment.json",
    "completed_trial_preservation.json",
    "revised_trial_schedule.json",
    "secondary_bounded_schedule_manifest.json",
    "secondary_correctness_gate.json",
    "primary_completion_report.json",
    "runtime_bottleneck_analysis.json",
    "query_execution_plan_observations.json",
    "ablation_frequency_audit.json",
    "experiment_scope_comparison.csv",
    "protocol_deviation_report.json",
    "external_interruption_report.json",
    # Core measured & statistical artifacts
    "raw_operation_timings.parquet",
    "raw_trial_timings.csv",
    "latency_summary.csv",
    "per_template_latency.csv",
    "throughput_summary.csv",
    "read_write_latency_summary.csv",
    "heldout_benchmark_summary.csv",
    "fitting_benchmark_summary.csv",
    "resource_measurements.parquet",
    "failed_trials.jsonl",
    "storage_measurements.csv",
    "storage_comparison.csv",
    "migration_trial_timings.csv",
    "migration_stage_breakdown.csv",
    "migration_benchmark_summary.csv",
    "result_equivalence_gate.csv",
    "bson_feasibility_summary.csv",
    "speedup_comparison.csv",
    "statistical_comparisons.csv",
    "bootstrap_confidence_intervals.csv",
    "effect_size_report.csv",
    "multiple_comparison_correction.json",
    "cost_prediction_validation.csv",
    "prediction_residuals.csv",
    "ablation_configuration.json",
    "ablation_schema_manifest.json",
    "ablation_results.csv",
    "ablation_correctness_report.json",
    "sensitivity_results.csv",
    "scale_comparison.csv",
    "research_findings.json",
    "threats_to_validity.md",
    "leakage_prevention_report.json",
    "test_traceability.json",
    "test_results.json",
    "artifact_provenance.json",
    "phase8_report.md",
]


def main() -> int:
    # 1. Refresh artifact_provenance.json (excluding self-hash)
    tracked: list[str] = ["configs/benchmark.yaml"]
    for folder in ("src/schema_mig/benchmark", "scripts/benchmark"):
        for p in sorted((ROOT / folder).glob("*.py")):
            tracked.append(str(p.relative_to(ROOT)).replace("\\", "/"))
    for f in REQUIRED_FILES:
        if f != "artifact_provenance.json" and (ART_BENCH / f).exists():
            tracked.append(f"artifacts/benchmark/{f}")
    for arch in sorted((ART_BENCH / "protocol_archive").glob("*")):
        tracked.append(str(arch.relative_to(ROOT)).replace("\\", "/"))
    hashes = {rel: sha256_file(ROOT / rel) for rel in sorted(set(tracked))}
    write_json(
        ART_BENCH / "artifact_provenance.json",
        {
            "generated_at_utc": datetime.now(UTC).isoformat(),
            "protocol_id": "PHASE8_PROTOCOL_V1_1_RESOURCE_SCOPED",
            "file_count": len(hashes),
            "sha256": hashes,
        },
    )

    missing = [f for f in REQUIRED_FILES if not (ART_BENCH / f).exists()]
    empty = [f for f in REQUIRED_FILES if f != "failed_trials.jsonl" and (ART_BENCH / f).exists() and (ART_BENCH / f).stat().st_size == 0]
    pngs = list((ART_BENCH / "plots").glob("*.png")) if (ART_BENCH / "plots").exists() else []
    svgs = list((ART_BENCH / "plots").glob("*.svg")) if (ART_BENCH / "plots").exists() else []

    checks: dict[str, bool] = {}
    checks["required_artifacts_present"] = (len(missing) == 0 and len(empty) == 0)
    checks["plots_20_png_and_svg"] = (len(pngs) == 20 and len(svgs) == 20)

    proto = json.loads((ART_BENCH / "experimental_protocol.json").read_text(encoding="utf-8"))
    amend = json.loads((ART_BENCH / "protocol_amendment.json").read_text(encoding="utf-8"))
    adm = json.loads((ART_BENCH / "admission_verification.json").read_text(encoding="utf-8"))
    eq_gate = json.loads((ART_BENCH / "workload_equivalence_gate.json").read_text(encoding="utf-8"))
    sec_gate = json.loads((ART_BENCH / "secondary_correctness_gate.json").read_text(encoding="utf-8"))
    leak = json.loads((ART_BENCH / "leakage_prevention_report.json").read_text(encoding="utf-8"))
    rev_sched = json.loads((ART_BENCH / "revised_trial_schedule.json").read_text(encoding="utf-8"))

    checks["original_protocol_archived_hash_match"] = (
        proto["config_sha256"] == sha256_file(ROOT / "configs" / "benchmark.yaml")
        and amend["original_protocol_sha256"] == proto["protocol_sha256"]
    )
    checks["admission_pass"] = (adm["status"] == "PASS")
    checks["all_full_workload_sequences_equivalent"] = (eq_gate["status"] == "PASS" and eq_gate["all_passed"] is True)
    checks["all_48_bounded_sequences_equivalent"] = (
        sec_gate["status"] == "PASS" and sec_gate["all_passed"] is True and sec_gate["total_qualified"] == 48
    )
    checks["leakage_prevention_pass"] = (leak["status"] == "PASS")

    # 2. Reconcile raw_trial_timings.csv strictly against revised_trial_schedule.json
    trials_df = pd.read_csv(ART_BENCH / "raw_trial_timings.csv")
    expected_tids = [t["trial_id"] for t in rev_sched["trials"]]
    actual_tids = trials_df["trial_id"].tolist()
    checks["no_duplicate_trial_ids"] = (len(actual_tids) == len(set(actual_tids)))
    checks["exact_revised_schedule_coverage"] = (set(actual_tids) == set(expected_tids))

    distinct_df = trials_df[~trials_df["reused_equivalent_deployment"].astype(bool)]
    prim_cnt = len(distinct_df[distinct_df["experiment_group"] == "primary_heldout"])
    bnd_cnt = len(distinct_df[distinct_df["experiment_group"] == "secondary_bounded_exploratory"])
    my_cnt = len(distinct_df[distinct_df["experiment_group"].isin(["mysql_reference_primary", "mysql_reference_secondary"])])
    checks["primary_120_distinct_complete"] = (prim_cnt == 120)
    checks["bounded_secondary_144_distinct_complete"] = (bnd_cnt == 144)
    checks["mysql_reference_120_complete"] = (my_cnt == 120)

    ops_df = pd.read_parquet(ART_BENCH / "raw_operation_timings.parquet")
    checks["ops_sum_reconciles_with_distinct_trials"] = (len(ops_df) == int(distinct_df["total_ops"].sum()))
    checks["zero_failed_ops_recorded"] = (int(ops_df["success"].sum()) == len(ops_df))

    # 3. Independently verify Holm-Bonferroni adjustment arithmetic & exclusion of B4 / n=3 bounded
    stats_df = pd.read_csv(ART_BENCH / "statistical_comparisons.csv")
    holm_ok = True
    for _fam, grp in stats_df.groupby("comparison_family"):
        raw_p = [None if pd.isna(v) else float(v) for v in grp["raw_p_value"]]
        rep_h = [None if pd.isna(v) else float(v) for v in grp["holm_adjusted_p_value"]]
        exp_h = holm_bonferroni_adjust(raw_p)
        for a, b in zip(rep_h, exp_h, strict=True):
            if a is None and b is None:
                continue
            if a is None or b is None or abs(a - b) > 1e-6:
                holm_ok = False
    checks["holm_adjustment_verified"] = holm_ok
    checks["reused_b4_excluded_from_stats"] = all(stats_df["reference_strategy"] != "B4")
    checks["bounded_n3_excluded_from_confirmatory_stats"] = all(stats_df["comparison_family"].str.startswith("primary_heldout_"))

    # 4. Verify B3 strictly NOT_APPLICABLE & migration 3x fresh reps passed
    req_csv = pd.read_csv(ART_BENCH / "result_equivalence_gate.csv")
    b3_r = req_csv[req_csv["strategy_id"] == "B3"]
    checks["b3_strictly_not_applicable"] = (len(b3_r) == 1 and str(b3_r["result_equivalence_pct"].iloc[0]) == "NOT_APPLICABLE")

    mig_sum = pd.read_csv(ART_BENCH / "migration_benchmark_summary.csv")
    checks["migration_3x_fresh_12_targets_pass"] = (
        len(mig_sum) == 12 and all(mig_sum["n_reps"] == 3) and bool(mig_sum["all_integrity_pass"].all())
    )

    # 5. Verify fresh test suite (zero skipped, zero failed)
    tres = json.loads((ART_BENCH / "test_results.json").read_text(encoding="utf-8"))
    checks["test_suite_pass_zero_skipped"] = (
        tres["unit_suite"]["failed"] == 0
        and tres["mysql_integration_suite"]["failed"] == 0
        and tres["mysql_integration_suite"]["skipped"] == 0
        and tres["mongodb_integration_suite"]["failed"] == 0
        and tres["mongodb_integration_suite"]["skipped"] == 0
    )

    out: dict[str, Any] = {
        "generated_at_utc": datetime.now(UTC).isoformat(),
        "protocol_id": "PHASE8_PROTOCOL_V1_1_RESOURCE_SCOPED",
        "status": "PASS" if all(checks.values()) else "FAIL",
        "counts": {
            "required_artifacts": len(REQUIRED_FILES),
            "missing": len(missing),
            "primary_distinct": prim_cnt,
            "bounded_secondary_distinct": bnd_cnt,
            "mysql_reference": my_cnt,
            "ops_rows": len(ops_df),
        },
        "checks": checks,
        "missing": missing,
        "empty": empty,
        "plots": {"png": len(pngs), "svg": len(svgs)},
    }
    print(json.dumps(out, indent=2))
    return 0 if out["status"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
