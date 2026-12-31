"""Structural & semantic validator for `SchemaMappingPlan` objects (common contract B1-B5)."""
from __future__ import annotations

from collections import Counter
from typing import Any

from schema_mig.schema.models import SchemaMappingPlan

_VALID_MAPPING_TYPES = frozenset({
    "EMBED_ONE",
    "EMBED_MANY",
    "REFERENCE",
    "REFERENCE_ARRAY",
    "BIDIRECTIONAL_REFERENCE_ARRAY",
    "DUPLICATED_EMBEDDING",
    "ASSOCIATION_COLLECTION",
    "UNSUPPORTED",
    "INFEASIBLE",
})


def _norm(s: str) -> str:
    return s.strip("`").lower()


def validate_schema_plan(plan: SchemaMappingPlan, catalog: dict[str, Any]) -> dict[str, Any]:
    """Validate completeness, lineage, references, field paths, and feasibility consistency."""
    errors: list[str] = []
    warnings: list[str] = []

    cat_tables = {_norm(k): v for k, v in catalog.get("tables", {}).items()}
    cat_rels = {_norm(r["relationship_id"]): r for r in catalog.get("relationships", [])}
    col_names = {_norm(c.collection_name) for c in plan.collections}

    # 1. Duplicate collection names check
    if len(col_names) != len(plan.collections):
        errors.append("Duplicate collection names detected")

    # 2. Every source table must appear in lineage with complete columns and valid kept targets
    lineage_by_tbl = {_norm(ln.source_table): ln for ln in plan.lineage}
    for tname, tinfo in sorted(cat_tables.items()):
        if tname not in lineage_by_tbl:
            errors.append(f"Missing source table in lineage: {tname}")
            continue
        ln = lineage_by_tbl[tname]
        if not ln.represented:
            errors.append(f"Source table marked unrepresented: {tname}")
        if not ln.target_collections:
            errors.append(f"Source table has no target collection: {tname}")
        for tc in ln.target_collections:
            if _norm(tc) not in col_names:
                errors.append(f"Lineage target collection '{tc}' for table '{tname}' does not exist in plan collections")
        expected_cols = {_norm(c["name"]) for c in tinfo.get("columns", [])}
        actual_cols = {_norm(c) for c in ln.source_columns}
        missing_cols = sorted(expected_cols - actual_cols)
        if missing_cols:
            errors.append(f"Missing source columns in lineage for {tname}: {missing_cols}")

    # 3. Every declared FK relationship must have an explicit mapping record matching catalog columns
    plan_rel_ids = [_norm(r.relationship_id) for r in plan.relationships]
    if len(plan_rel_ids) != len(set(plan_rel_ids)):
        errors.append("Duplicate relationship_id entries in plan")
    missing_rels = sorted(set(cat_rels) - set(plan_rel_ids))
    extra_rels = sorted(set(plan_rel_ids) - set(cat_rels))
    if missing_rels:
        errors.append(f"Missing declared relationships in plan: {missing_rels}")
    if extra_rels:
        errors.append(f"Unexpected unknown relationships in plan: {extra_rels}")

    # 4. Validate mapping types, target collections, field-path collisions, FK tuple fidelity & deployability
    has_infeasible_rel = False
    embed_paths_seen: list[tuple[str, str]] = []
    for r in plan.relationships:
        rid_n = _norm(r.relationship_id)
        if rid_n in cat_rels:
            crel = cat_rels[rid_n]
            if [_norm(x) for x in r.fk_columns] != [_norm(x) for x in crel["fk_columns"]]:
                errors.append(f"FK column tuple mismatch for {r.relationship_id}: {r.fk_columns} != {crel['fk_columns']}")
            if [_norm(x) for x in r.referenced_columns] != [_norm(x) for x in crel["referenced_columns"]]:
                errors.append(
                    f"Referenced column tuple mismatch for {r.relationship_id}: "
                    f"{r.referenced_columns} != {crel['referenced_columns']}"
                )

        if r.mapping_type not in _VALID_MAPPING_TYPES:
            errors.append(f"Unknown mapping_type '{r.mapping_type}' for {r.relationship_id}")
        if r.mapping_type in ("INFEASIBLE", "UNSUPPORTED"):
            has_infeasible_rel = True
            if r.mapping_type == "INFEASIBLE" and not r.feasibility_status.startswith("INFEASIBLE"):
                errors.append(f"INFEASIBLE relationship {r.relationship_id} has inconsistent status {r.feasibility_status}")

        if r.mapping_type in ("REFERENCE", "REFERENCE_ARRAY", "BIDIRECTIONAL_REFERENCE_ARRAY", "ASSOCIATION_COLLECTION"):
            tc = _norm(r.target_collection)
            if not tc or tc not in col_names:
                errors.append(f"Unresolvable target collection '{r.target_collection}' for {r.relationship_id}")
            if r.mapping_type == "ASSOCIATION_COLLECTION" and _norm(r.parent_table) not in col_names:
                errors.append(
                    f"ASSOCIATION_COLLECTION edge {r.relationship_id} references missing parent root '{r.parent_table}'"
                )

        if r.mapping_type in ("EMBED_ONE", "EMBED_MANY", "DUPLICATED_EMBEDDING"):
            if not r.target_field_path:
                errors.append(f"Empty embedding path for {r.relationship_id}")
            if _norm(r.target_collection) not in col_names:
                errors.append(f"Embedded target root collection '{r.target_collection}' missing for {r.relationship_id}")
            embed_paths_seen.append((_norm(r.target_collection), _norm(r.target_field_path)))
            if r.mapping_type == "DUPLICATED_EMBEDDING" and _norm(r.child_table) not in col_names:
                errors.append(
                    f"DUPLICATED_EMBEDDING (Rule 4) requires separate child collection '{r.child_table}' for {r.relationship_id}"
                )

    for (tcol, fpath), cnt in Counter(embed_paths_seen).items():
        if cnt > 1:
            errors.append(f"Duplicate embedding target_field_path '{fpath}' on collection '{tcol}' ({cnt}x)")

    for col in plan.collections:
        for ep, cnt in Counter(_norm(p) for p in col.embedded_paths).items():
            if cnt > 1:
                errors.append(f"Collection '{col.collection_name}' lists duplicate embedded_path '{ep}' ({cnt}x)")

    if has_infeasible_rel and plan.deployable:
        errors.append("Nondeployable plan (contains INFEASIBLE/UNSUPPORTED relationship) incorrectly marked deployable=True")
    if plan.feasibility_status.startswith("INFEASIBLE") and plan.deployable:
        errors.append("Plan with INFEASIBLE feasibility_status cannot be marked deployable=True")
    if plan.structural_feasibility_status.startswith("INFEASIBLE") and plan.deployable:
        errors.append("Plan with INFEASIBLE structural_feasibility_status cannot be marked deployable=True")
    if plan.uses_workload and plan.strategy_id in ("B1", "B2", "B3", "B4"):
        errors.append(f"Baseline {plan.strategy_id} must be workload-blind (uses_workload=False)")

    val_status = "PASS" if not errors else "FAIL"
    return {
        "status": val_status,
        "plan_validation_status": "PLAN_VALIDATION_PASS" if not errors else "PLAN_VALIDATION_FAIL",
        "structural_feasibility_status": plan.structural_feasibility_status,
        "bson_feasibility_status": plan.bson_feasibility_status,
        "semantic_status": plan.semantic_status,
        "strategy_id": plan.strategy_id,
        "dataset": plan.dataset,
        "deployable": plan.deployable,
        "production_ready": plan.production_ready,
        "errors": errors,
        "warnings": warnings,
        "collections_count": len(plan.collections),
        "relationships_count": len(plan.relationships),
    }


def validate_serialized_plan_json(raw_json: str, catalog: dict[str, Any]) -> dict[str, Any]:
    """Deserialize and validate a raw JSON schema plan, catching corruption cleanly."""
    from pydantic import ValidationError

    try:
        plan = SchemaMappingPlan.model_validate_json(raw_json)
    except (ValidationError, ValueError) as exc:
        return {
            "status": "FAIL",
            "plan_validation_status": "PLAN_VALIDATION_FAIL",
            "errors": [f"Corrupted SchemaMappingPlan JSON: {type(exc).__name__}: {exc}"],
        }
    return validate_schema_plan(plan, catalog)
