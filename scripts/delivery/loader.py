"""Verified artifact loader and Markdown table helpers for Phase 10 final delivery."""
from __future__ import annotations

import csv
import json
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
ART = ROOT / "artifacts"


def read_json(rel_path: str) -> Any:
    return json.loads((ART / rel_path).read_text(encoding="utf-8"))


def read_csv(rel_path: str) -> list[dict[str, str]]:
    with (ART / rel_path).open("r", encoding="utf-8", newline="") as fh:
        return list(csv.DictReader(fh))


def read_text(rel_path: str) -> str:
    return (ART / rel_path).read_text(encoding="utf-8")


def md_table(headers: list[str], rows: list[list[Any]]) -> str:
    lines = [
        "| " + " | ".join(headers) + " |",
        "| " + " | ".join(["---"] * len(headers)) + " |",
    ]
    for r in rows:
        vals = [str(v).replace("\n", " ").replace("|", "/") for v in r]
        lines.append("| " + " | ".join(vals) + " |")
    return "\n".join(lines)


def load_all_verified_facts() -> dict[str, Any]:
    """Load authoritative verified outputs across Phases 1-9 without inventing numbers."""
    facts: dict[str, Any] = {
        "datasets": read_csv("datasets/dataset_summary.csv"),
        "content_ver": read_json("datasets/content_verification.json"),
        "parsing_audit": read_json("miner/parsing_audit.json"),
        "miner_prov": read_json("miner/artifact_provenance.json"),
        "baselines": read_csv("baselines/baseline_summary.csv"),
        "feasibility_base": read_csv("feasibility/baseline_feasibility_summary.csv"),
        "calib": read_json("cost/calibration_coefficients.json"),
        "weights": read_json("cost/objective_weights.json"),
        "cost_spec": read_json("cost/cost_model_specification.json"),
        "schema_cmp": read_csv("optimizer/final_schema_comparison.csv"),
        "frozen_manifest": read_json("optimizer/frozen_schema_manifest.json"),
        "b5_growth": read_json("feasibility/b5_growth_verification.json"),
        "exhaustive_oracle": read_json("optimizer/exhaustive_oracle_comparison.json"),
        "mig_summary": read_csv("migration/migration_summary.csv"),
        "mig_repro": read_json("migration/migration_reproducibility.json"),
        "mig_run": read_json("migration/migration_run_manifest.json"),
        "ds_equiv": read_csv("verification/dataset_equivalence_summary.csv"),
        "strat_equiv": read_csv("verification/strategy_equivalence_summary.csv"),
        "fix_log": read_json("verification/failure_correction_log.json"),
        "bm_heldout": read_csv("benchmark/heldout_benchmark_summary.csv"),
        "bm_fitting": read_csv("benchmark/fitting_benchmark_summary.csv"),
        "bm_speedup": read_csv("benchmark/speedup_comparison.csv"),
        "bm_stats": read_csv("benchmark/statistical_comparisons.csv"),
        "bm_storage": read_csv("benchmark/storage_comparison.csv"),
        "bm_migration": read_csv("benchmark/migration_benchmark_summary.csv"),
        "bm_scale": read_csv("benchmark/scale_comparison.csv"),
        "bm_cost_val": read_csv("benchmark/cost_prediction_validation.csv"),
        "bm_ablation": read_csv("benchmark/ablation_results.csv"),
        "bm_ext_int": read_json("benchmark/external_interruption_report.json"),
        "bm_bottlenecks": read_json("benchmark/runtime_bottleneck_analysis.json"),
        "bm_findings": read_json("benchmark/research_findings.json"),
        "ad_capture": read_json("adaptive/actual_log_capture_evidence.json"),
        "ad_spark": read_json("adaptive/spark_window_profiles.json"),
        "ad_drift": read_json("adaptive/drift_detection_results.json"),
        "ad_cand": read_json("adaptive/adaptive_candidate_decisions.json"),
        "ad_bson": read_json("adaptive/bson_growth_feasibility_results.json"),
        "ad_probes": read_json("adaptive/empirical_probe_timings.json"),
        "ad_trans": read_json("adaptive/schema_transition_timings.json"),
        "ad_pti": read_json("adaptive/post_transition_integrity_results.json"),
        "ad_be": read_json("adaptive/breakeven_results.json"),
        "ad_sva": read_json("adaptive/static_vs_adaptive_results.json"),
        "ad_leak": read_json("adaptive/temporal_leakage_verification.json"),
        "ad_ablation": read_csv("adaptive/decision_ablation_results.csv"),
        "ad_tests": read_json("adaptive/test_results.json"),
        "base_paper": read_json("research/base_paper_manifest.json"),
        "lit_matrix": read_csv("research/literature_matrix.csv"),
        "env_manifest": read_json("environment/environment_manifest.json"),
        "adv_fixtures": read_json("verification/adversarial_fixture_results.json"),
        "mig_inj": read_json("migration/failure_injection_report.json"),
        "stress_res": read_json("feasibility/stress_fixture_results.json"),
    }
    return facts
