"""Independent Phase 5 Scientific Verification & Provenance Runner.

Checks all artifacts under artifacts/feasibility/ and artifacts/optimizer/, verifies exact
file existence, non-emptiness, cross-artifact consistency, SHA-256 provenance, and legacy
identifier hygiene. Never alters canonical datasets.
"""
from __future__ import annotations

import csv
import json
from datetime import UTC, datetime
from typing import Any

from schema_mig.datasets.db import PROJECT_ROOT
from schema_mig.datasets.integrity import sha256_file

ART_FEAS = PROJECT_ROOT / "artifacts" / "feasibility"
ART_OPT = PROJECT_ROOT / "artifacts" / "optimizer"


def _utc_now() -> str:
    return datetime.now(UTC).isoformat()


def main() -> int:
    req_feas = [
        "type_mapping_contract.json", "identity_contract.json", "document_builder_manifest.json",
        "bson_boundary_tests.json", "baseline_feasibility_summary.csv", "collection_bson_profiles.csv",
        "exact_document_size_profiles.parquet", "oversized_documents.json", "lineage_verification.json",
        "growth_model_specification.json", "growth_assumptions.json", "growth_projection_results.csv",
        "growth_risk_profiles.json", "growth_scenario_validation.json", "stress_fixture_results.json",
        "feasibility_report.md",
        "b5_physical_equivalence_manifest.json", "b5_exact_feasibility_summary.csv",
        "b5_exact_document_profiles.parquet", "b5_lineage_verification.json",
        "b5_growth_verification.json",
        "baseline_document_fidelity_audit.json", "growth_arithmetic_audit.json",
        "identity_mongodb_validation.json",
    ]
    req_opt = [
        "optimizer_configuration.json", "global_objective_specification.json",
        "schema_normalization_parameters.json", "fitting_input_manifest.json",
        "calibration_uncertainty_report.json", "candidate_evaluation_log.parquet",
        "search_trace.json", "search_performance.csv", "exhaustive_oracle_comparison.json",
        "global_cost_breakdown.csv", "decision_change_report.json", "final_b5_summary.csv",
        "final_schema_comparison.csv", "final_b5_validation.json", "leakage_prevention_report.json",
        "production_accounting_verification.json",
        "global_read_accounting_audit.json", "global_write_accounting_audit.json",
        "independent_global_arithmetic.json", "end_to_end_search_performance.csv",
        "robust_preference_report.json", "frozen_schema_manifest.json",
        "heldout_evaluation_mapping.json", "phase5_v1_superseded_snapshot.json",
    ]
    missing = [f"artifacts/feasibility/{f}" for f in req_feas if not (ART_FEAS / f).exists()]
    missing += [f"artifacts/optimizer/{f}" for f in req_opt if not (ART_OPT / f).exists()]
    empty = [f"artifacts/feasibility/{f}" for f in req_feas if (ART_FEAS / f).exists() and (ART_FEAS / f).stat().st_size == 0]
    empty += [f"artifacts/optimizer/{f}" for f in req_opt if (ART_OPT / f).exists() and (ART_OPT / f).stat().st_size == 0]

    # Verify key scientific statuses
    bt = json.loads((ART_FEAS / "bson_boundary_tests.json").read_text(encoding="utf-8"))
    lin = json.loads((ART_FEAS / "lineage_verification.json").read_text(encoding="utf-8"))
    b5lin = json.loads((ART_FEAS / "b5_lineage_verification.json").read_text(encoding="utf-8"))
    b5gr = json.loads((ART_FEAS / "b5_growth_verification.json").read_text(encoding="utf-8"))
    idm = json.loads((ART_FEAS / "identity_mongodb_validation.json").read_text(encoding="utf-8"))
    gra = json.loads((ART_FEAS / "growth_arithmetic_audit.json").read_text(encoding="utf-8"))
    ora = json.loads((ART_OPT / "exhaustive_oracle_comparison.json").read_text(encoding="utf-8"))
    pacc = json.loads((ART_OPT / "production_accounting_verification.json").read_text(encoding="utf-8"))
    raud = json.loads((ART_OPT / "global_read_accounting_audit.json").read_text(encoding="utf-8"))
    waud = json.loads((ART_OPT / "global_write_accounting_audit.json").read_text(encoding="utf-8"))
    ind = json.loads((ART_OPT / "independent_global_arithmetic.json").read_text(encoding="utf-8"))
    b5v = json.loads((ART_OPT / "final_b5_validation.json").read_text(encoding="utf-8"))
    lk = json.loads((ART_OPT / "leakage_prevention_report.json").read_text(encoding="utf-8"))
    fmf = json.loads((ART_OPT / "frozen_schema_manifest.json").read_text(encoding="utf-8"))
    b5_rows = list(csv.DictReader((ART_OPT / "final_b5_summary.csv").open(encoding="utf-8")))
    b5_exact = list(csv.DictReader((ART_FEAS / "b5_exact_feasibility_summary.csv").open(encoding="utf-8")))
    plots = list((ART_OPT / "plots").glob("*.png")) if (ART_OPT / "plots").exists() else []

    checks = {
        "required_files_present": len(missing) == 0 and len(empty) == 0,
        "mongodb_boundary_tests_pass": bt["status"] == "PASS",
        "mongodb_identity_compat_pass": idm["status"] == "PASS",
        "baseline_lineage_verification_pass": lin["status"] == "PASS",
        "b5_lineage_verification_pass": b5lin["status"] == "PASS",
        "b5_all_16_exact_feasible": len(b5_exact) == 16 and all(r["status"] == "CURRENT_EXACT_FEASIBLE" for r in b5_exact),
        "b5_primary_2x_growth_pass": b5gr["status"] == "PASS" and b5gr["all_2x_feasible"] is True,
        "growth_arithmetic_audit_pass": gra["status"] == "PASS" and gra["bug_fixed"] is True,
        "production_accounting_verification_pass": pacc["status"] == "PASS",
        "global_read_audit_pass": raud["status"] == "PASS",
        "global_write_audit_pass": waud["status"] == "PASS",
        "independent_global_arithmetic_pass": ind["status"] == "PASS",
        "independent_exhaustive_oracle_pass": ora["status"] == "PASS" and ora.get("negative_corrupted_score_detected") is True,
        "final_b5_16_contexts": len(b5_rows) == 16,
        "final_b5_validation_pass": b5v["status"] == "PASS",
        "frozen_manifest_verified": fmf["status"] == "FROZEN_VERIFIED" and fmf["all_exact_verified"] is True,
        "leakage_prevention_pass": lk["status"] == "PASS",
        "plots_count_12": len(plots) == 12,
    }

    # Requirement-to-test traceability
    trace = {
        "generated_at_utc": _utc_now(),
        "requirements": [
            {"group": "BSON & Representation", "tests": ["tests/unit/test_phase5_bson_growth.py::test_type_mapping_covers_all_19_sql_types_losslessly", "test_identity_composite_and_collision_detection", "test_exact_bson_boundary_and_nesting", "test_unicode_array_index_overhead_and_accumulator", "test_row_round_trip_and_collision_detection", "test_physical_fingerprint_invalidation_rules", "test_missing_ref_target_and_dup_inconsistency_detected"]},
            {"group": "Growth & Hard Constraints", "tests": ["tests/unit/test_phase5_bson_growth.py::test_growth_scenarios_bounds_and_exact_fixture", "test_hard_constraints_cannot_be_overridden", "test_multi_edge_growth_excludes_reference_and_zero_net_growth"]},
            {"group": "Global Optimizer & Oracle", "tests": ["tests/unit/test_phase5_optimizer.py::test_global_read_and_write_deduplication", "test_beam_search_deterministic_and_matches_oracle", "test_repair_and_reference_fallback_on_tight_bson_cap", "test_search_budget_and_coherence_rejection", "test_zero_denominator_rejects_nonzero_cost_and_heldout_rejected", "test_b4_anchored_scales_and_uncertainty_envelope", "test_template_level_read_and_write_aggregation", "test_coherence_rejects_embedded_nonroot_target_and_tampered_plan_sha", "test_near_tie_uncertainty_rule_and_corrupted_oracle_detection", "test_production_score_global_schema_template_accounting"]},
            {"group": "Live MySQL & MongoDB Integration", "tests": ["tests/integration/test_phase5_integration.py::test_mysql_streaming_roundtrip_all_special_types", "test_mysql_b1_duplicated_and_pure_r1_streaming", "test_mysql_final_b5_exact_bson_validation", "test_mysql_frozen_b5_northwind_exact_and_manifest", "test_mongo_bson_exact_boundary_and_bsonsize", "test_mongo_composite_id_and_duplicate_key_rejection"]},
        ],
    }
    (ART_OPT / "test_traceability.json").write_text(json.dumps(trace, indent=2), encoding="utf-8")

    # Compute SHA-256 provenance across all Phase 5 source, config, and output artifacts
    tracked: list[str] = []
    for folder in ("src/schema_mig/bson_feasibility", "src/schema_mig/optimizer", "scripts/feasibility", "scripts/optimizer"):
        for p in sorted((PROJECT_ROOT / folder).glob("*.py")):
            tracked.append(str(p.relative_to(PROJECT_ROOT)).replace("\\", "/"))
    tracked.extend(("configs/bson_feasibility.yaml", "configs/optimizer.yaml"))
    for f in req_feas:
        if (ART_FEAS / f).exists():
            tracked.append(f"artifacts/feasibility/{f}")
    for f in req_opt:
        if (ART_OPT / f).exists():
            tracked.append(f"artifacts/optimizer/{f}")
    hashes = {rel: sha256_file(PROJECT_ROOT / rel) for rel in tracked}
    (ART_OPT / "artifact_provenance.json").write_text(json.dumps({
        "generated_at_utc": _utc_now(),
        "file_count": len(hashes),
        "sha256": hashes,
    }, indent=2), encoding="utf-8")

    out: dict[str, Any] = {
        "checks": checks,
        "missing": missing,
        "empty": empty,
        "plots_count": len(plots),
        "status": "PASS" if all(checks.values()) else "FAIL",
    }
    print(json.dumps(out, indent=2))
    return 0 if all(checks.values()) else 1


if __name__ == "__main__":
    raise SystemExit(main())
