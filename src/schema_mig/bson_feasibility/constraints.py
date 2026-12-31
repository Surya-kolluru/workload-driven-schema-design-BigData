"""Hard optimization & feasibility constraint checker (Phase 5 — Section 21)."""
from __future__ import annotations

from typing import Any

from schema_mig.bson_feasibility.size_calculator import (
    HARD_BSON_LIMIT_BYTES,
    MAX_NESTING_DEPTH,
)
from schema_mig.schema.graph import SchemaGraph
from schema_mig.schema.models import SchemaMappingPlan
from schema_mig.schema.validator import validate_schema_plan


def evaluate_hard_constraints(
    plan: SchemaMappingPlan,
    catalog: dict[str, Any],
    *,
    max_doc_bytes: int | None = None,
    max_nesting_depth: int | None = None,
    primary_growth_status: str | None = None,
    uses_fitting_only: bool = True,
    hard_limit_bytes: int = HARD_BSON_LIMIT_BYTES,
    nesting_limit: int = MAX_NESTING_DEPTH,
) -> dict[str, Any]:
    """Evaluate all 13 hard constraints; cost score can NEVER override any violation."""
    violations: list[dict[str, str]] = []

    val = validate_schema_plan(plan, catalog)
    if val["status"] != "PASS":
        for err in val["errors"]:
            violations.append({"code": "STRUCTURAL_OR_LINEAGE", "detail": err})

    graph = SchemaGraph(catalog)
    cyc_rels = graph.relationship_ids_in_cycles()
    for r in plan.relationships:
        if r.relationship_id in cyc_rels and r.mapping_type in ("EMBED_ONE", "EMBED_MANY", "DUPLICATED_EMBEDDING"):
            violations.append({"code": "RECURSIVE_CYCLE_EMBED", "detail": f"{r.relationship_id} embeds across cycle"})
        if r.is_self_reference and r.mapping_type in ("EMBED_ONE", "EMBED_MANY", "DUPLICATED_EMBEDDING"):
            violations.append({"code": "SELF_REF_EMBED", "detail": f"{r.relationship_id} embeds self-reference"})

    if max_doc_bytes is not None and max_doc_bytes > hard_limit_bytes:
        violations.append({
            "code": "CURRENT_BSON_LIMIT_EXCEEDED",
            "detail": f"max_doc_bytes={max_doc_bytes} > {hard_limit_bytes}",
        })
    if max_nesting_depth is not None and max_nesting_depth > nesting_limit:
        violations.append({
            "code": "NESTING_DEPTH_EXCEEDED",
            "detail": f"max_nesting_depth={max_nesting_depth} > {nesting_limit}",
        })
    if primary_growth_status == "GROWTH_SCENARIO_INFEASIBLE":
        violations.append({
            "code": "PRIMARY_GROWTH_INFEASIBLE",
            "detail": "Projected primary 2x growth scenario exceeds 16,777,216 B hard BSON limit",
        })
    if not uses_fitting_only:
        violations.append({
            "code": "UNAUTHORIZED_NON_FITTING_INPUT",
            "detail": "Plan relied on non-fitting/held-out/drift/replay data",
        })

    return {
        "feasible": len(violations) == 0,
        "violation_count": len(violations),
        "violations": violations,
    }
