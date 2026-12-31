"""Fail-closed Phase 8 Benchmark Eligibility Gate & common workload manifest (Phase 7 — Section 26)."""
from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from schema_mig.migration.plan_loader import build_migration_matrix
from schema_mig.verification.models import (
    BenchmarkEligibilityRecord,
    DifferentialCaseResult,
    QueryCorrespondenceRecord,
)


def build_benchmark_eligibility_registry(
    registry: list[QueryCorrespondenceRecord],
    read_results: list[DifferentialCaseResult],
    write_results: list[DifferentialCaseResult],
    heldout_results: list[DifferentialCaseResult],
    *,
    snapshot_verified: bool,
) -> tuple[list[BenchmarkEligibilityRecord], dict[str, Any]]:
    """Gate every `(logical_id, template_id)` combination strictly on 100% verified equivalence."""
    logical_entries, _targets, _stats = build_migration_matrix()

    read_by_key: dict[tuple[str, str], list[DifferentialCaseResult]] = {}
    for r in read_results + heldout_results:
        if r.operation_type == "SELECT":
            read_by_key.setdefault((r.logical_id, r.template_id), []).append(r)

    write_by_key: dict[tuple[str, str], list[DifferentialCaseResult]] = {}
    for w in write_results + heldout_results:
        if w.operation_type != "SELECT":
            write_by_key.setdefault((w.logical_id, w.template_id), []).append(w)

    reg_records: list[BenchmarkEligibilityRecord] = []
    target_by_lid = {e.logical_id: e for e in logical_entries}

    for entry in logical_entries:
        ds = entry.dataset
        lid = entry.logical_id
        for q in registry:
            if ds not in q.applicable_datasets:
                continue
            if not entry.eligible:
                reg_records.append(
                    BenchmarkEligibilityRecord(
                        dataset=ds,
                        logical_id=lid,
                        strategy_id=entry.strategy_id,
                        frozen_plan_sha256=entry.plan_sha256,
                        physical_target_id=None,
                        target_db_name=None,
                        template_id=q.template_id,
                        operation_type=q.operation_type,
                        mql_implementation_hash=q.mql_implementation_hash,
                        read_equivalence_status="NOT_APPLICABLE_INFEASIBLE",
                        write_equivalence_status="NOT_APPLICABLE_INFEASIBLE",
                        snapshot_verified=snapshot_verified,
                        semantic_support="STRUCTURALLY_INFEASIBLE_B3",
                        required_mutation_maintenance=[],
                        benchmark_eligible=False,
                        exclusion_reason=f"Excluded structurally infeasible plan: {entry.structural_status}",
                    )
                )
                continue

            if q.operation_type == "SELECT":
                cases = read_by_key.get((lid, q.template_id), [])
                if not cases:
                    r_stat = "UNEXECUTED"
                    elig = False
                    reason = "No read equivalence verification executed"
                elif any(c.status == "UNSUPPORTED" for c in cases) or not q.supported_for_benchmark:
                    r_stat = "UNSUPPORTED"
                    elig = False
                    reason = q.support_notes or "Unsupported semantic behavior"
                elif all(c.status == "EQUIVALENT" for c in cases):
                    r_stat = "PASS"
                    elig = bool(snapshot_verified)
                    reason = None if snapshot_verified else "Snapshot verification incomplete"
                else:
                    r_stat = "FAIL"
                    elig = False
                    reason = f"Failed read equivalence cases: {[c.case_id for c in cases if c.status != 'EQUIVALENT']}"
                w_stat = "N/A_READ"
            else:
                wcases = write_by_key.get((lid, q.template_id), [])
                # Note: For strategies sharing physical doc/deployment representation (or B5 contexts sharing underlying target),
                # resolve via logical_id directly (heldout/all strategies populated cleanly).
                if not wcases:
                    w_stat = "UNEXECUTED"
                    elig = False
                    reason = "No write equivalence verification executed"
                elif all(c.status == "EQUIVALENT" for c in wcases):
                    w_stat = "PASS"
                    elig = bool(snapshot_verified)
                    reason = None if snapshot_verified else "Snapshot verification incomplete"
                else:
                    w_stat = "FAIL"
                    elig = False
                    reason = f"Failed write equivalence cases: {[c.case_id for c in wcases if c.status != 'EQUIVALENT']}"
                r_stat = "N/A_WRITE"

            reg_records.append(
                BenchmarkEligibilityRecord(
                    dataset=ds,
                    logical_id=lid,
                    strategy_id=entry.strategy_id,
                    frozen_plan_sha256=entry.plan_sha256,
                    physical_target_id=target_by_lid[lid].physical_target_id,
                    target_db_name=target_by_lid[lid].target_db_name,
                    template_id=q.template_id,
                    operation_type=q.operation_type,
                    mql_implementation_hash=q.mql_implementation_hash,
                    read_equivalence_status=r_stat,
                    write_equivalence_status=w_stat,
                    snapshot_verified=snapshot_verified,
                    semantic_support="SUPPORTED_DETERMINISTIC" if q.supported_for_benchmark else "UNSUPPORTED",
                    required_mutation_maintenance=q.required_semantic_maintenance,
                    benchmark_eligible=elig,
                    exclusion_reason=reason,
                )
            )

    # Common comparable workload per dataset (only templates eligible across ALL 4 comparable strategies B1, B2, B4, B5_read_heavy_fitting)
    common_by_dataset: dict[str, Any] = {}
    for ds in ("northwind", "sakila", "tpch_sf001", "tpch_sf01"):
        lids = [f"{ds}/B1", f"{ds}/B2", f"{ds}/B4", f"{ds}/B5_read_heavy_fitting"]
        elig_sets: dict[str, set[str]] = {}
        for lid in lids:
            elig_sets[lid] = {
                r.template_id
                for r in reg_records
                if r.logical_id == lid and r.benchmark_eligible and not any(q.is_supplemental and q.template_id == r.template_id for q in registry)
            }
        common = sorted(set.intersection(*elig_sets.values())) if elig_sets else []
        all_ds_orig = sorted({q.template_id for q in registry if ds in q.applicable_datasets and not q.is_supplemental})
        common_by_dataset[ds] = {
            "comparable_logical_plans": lids,
            "excluded_infeasible": f"{ds}/B3",
            "total_workload_templates": len(all_ds_orig),
            "common_eligible_templates_count": len(common),
            "common_eligible_templates": common,
            "complete_workload_ready": len(common) == len(all_ds_orig),
        }

    manifest = {
        "generated_at_utc": datetime.now(UTC).isoformat(),
        "total_eligibility_entries": len(reg_records),
        "eligible_true_count": sum(1 for r in reg_records if r.benchmark_eligible),
        "infeasible_b3_excluded_count": sum(1 for r in reg_records if r.strategy_id == "B3"),
        "common_comparable_workloads": common_by_dataset,
    }
    return reg_records, manifest
