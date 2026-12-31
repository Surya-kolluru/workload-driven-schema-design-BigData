"""Final B5 plan validation ensuring strict fitting-only provenance & hard feasibility."""
from __future__ import annotations

from typing import Any

from schema_mig.bson_feasibility.constraints import evaluate_hard_constraints
from schema_mig.cost.features import assert_fitting_partition_only
from schema_mig.schema.models import SchemaMappingPlan


def validate_final_b5_plan(
    plan: SchemaMappingPlan,
    catalog: dict[str, Any],
    *,
    workload_tag: str,
    max_doc_bytes: int,
    max_nesting_depth: int,
    primary_growth_status: str,
    allowed_fitting: set[tuple[str, str]] | None = None,
) -> dict[str, Any]:
    """Fail-closed validator for final Phase 5 B5 schema plans."""
    assert_fitting_partition_only(plan.dataset, workload_tag, allowed_fitting)
    res = evaluate_hard_constraints(
        plan,
        catalog,
        max_doc_bytes=max_doc_bytes,
        max_nesting_depth=max_nesting_depth,
        primary_growth_status=primary_growth_status,
        uses_fitting_only=True,
    )
    return {
        "dataset": plan.dataset,
        "workload_tag": workload_tag,
        "strategy_id": plan.strategy_id,
        "status": "PASS" if res["feasible"] else "FAIL",
        "max_doc_bytes": max_doc_bytes,
        "max_nesting_depth": max_nesting_depth,
        "primary_growth_status": primary_growth_status,
        "violations": res["violations"],
    }
