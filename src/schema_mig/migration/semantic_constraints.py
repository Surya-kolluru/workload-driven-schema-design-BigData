"""Relational semantic enforcement classifier (Phase 6 — Sections 14 & 15)."""
from __future__ import annotations

import json
from typing import Any

from schema_mig.datasets.db import PROJECT_ROOT
from schema_mig.migration.models import SemanticRuleRecord
from schema_mig.schema.models import SchemaMappingPlan

VIS_REPORT = PROJECT_ROOT / "artifacts" / "datasets" / "metadata_visibility_report.json"


def classify_dataset_semantics(
    dataset: str,
    catalog: dict[str, Any],
    representative_plan: SchemaMappingPlan | None = None,
) -> tuple[list[SemanticRuleRecord], dict[str, Any]]:
    """Classify all 14 relational semantic categories explicitly without overclaiming native MongoDB checks."""
    vis_db: dict[str, Any] = {}
    if VIS_REPORT.exists():
        vis_db = json.loads(VIS_REPORT.read_text(encoding="utf-8")).get("databases", {}).get(dataset, {})
    triggers_list = catalog.get("triggers") or vis_db.get("triggers_verified_admin", [])
    routines_list = catalog.get("routines") or vis_db.get("routines_verified_admin", [])
    views_list = catalog.get("views", [])

    rules: list[SemanticRuleRecord] = [
        SemanticRuleRecord(
            dataset=dataset,
            category="primary_key_uniqueness",
            object_or_constraint="all base tables",
            enforcement_tier="UNIQUE_INDEX",
            detail="Enforced natively via unique _id AND unique ux_pk_* index on every root collection.",
        ),
        SemanticRuleRecord(
            dataset=dataset,
            category="unique_constraints",
            object_or_constraint="source UNIQUE indexes",
            enforcement_tier="UNIQUE_INDEX",
            detail="Preserved as MongoDB unique B-tree indexes on root collections; embedded arrays require app-layer check across parents.",
        ),
        SemanticRuleRecord(
            dataset=dataset,
            category="not_null",
            object_or_constraint="NOT NULL columns & __ref_*",
            enforcement_tier="NATIVE_VALIDATOR",
            detail="Enforced natively via $jsonSchema required + strict non-null bsonType (validationLevel=strict, action=error).",
        ),
        SemanticRuleRecord(
            dataset=dataset,
            category="foreign_key_integrity",
            object_or_constraint=f"{len(catalog.get('relationships', []))} declared FKs",
            enforcement_tier="APPLICATION_LAYER",
            detail="Snapshot FKs verified prior to migration; MongoDB $jsonSchema does NOT enforce cross-collection FK referential integrity.",
        ),
        SemanticRuleRecord(
            dataset=dataset,
            category="composite_foreign_keys",
            object_or_constraint="composite PK/FK tuples (e.g., lineitem->partsupp, order details)",
            enforcement_tier="APPLICATION_LAYER",
            detail="Static tuples & typed __ref_* objects preserved; runtime multi-col FK checks require application logic.",
        ),
        SemanticRuleRecord(
            dataset=dataset,
            category="default_values",
            object_or_constraint="SQL column defaults",
            enforcement_tier="SNAPSHOT_STATIC",
            detail="Materialized values preserved in migrated snapshot; runtime defaults must be populated by application inserts.",
        ),
        SemanticRuleRecord(
            dataset=dataset,
            category="check_constraints",
            object_or_constraint="SQL CHECK expressions",
            enforcement_tier="DEFERRED_UNSUPPORTED",
            detail="SQL CHECK clauses are not translated automatically; domain checks would require explicit application or $expr rules.",
        ),
        SemanticRuleRecord(
            dataset=dataset,
            category="generated_fields",
            object_or_constraint="virtual/stored generated columns",
            enforcement_tier="SNAPSHOT_STATIC",
            detail="Computed values materialized in extracted snapshot rows.",
        ),
        SemanticRuleRecord(
            dataset=dataset,
            category="auto_updated_timestamps",
            object_or_constraint="ON UPDATE CURRENT_TIMESTAMP (Sakila)",
            enforcement_tier="APPLICATION_LAYER",
            detail="Snapshot timestamps preserved as UTC BSON dates; ongoing auto-update requires application write primitives.",
        ),
        SemanticRuleRecord(
            dataset=dataset,
            category="trigger_behavior",
            object_or_constraint=f"{len(triggers_list)} source trigger(s)",
            enforcement_tier="DEFERRED_UNSUPPORTED",
            detail="SQL triggers (e.g., Sakila film_text sync, payment/rental timestamps) are documented in metadata and NOT auto-translated.",
        ),
        SemanticRuleRecord(
            dataset=dataset,
            category="stored_routine_behavior",
            object_or_constraint=f"{len(routines_list)} procedure(s)/function(s)",
            enforcement_tier="DEFERRED_UNSUPPORTED",
            detail="Stored procedures and functions are recorded in catalog metadata and deferred to application logic.",
        ),
        SemanticRuleRecord(
            dataset=dataset,
            category="view_semantics",
            object_or_constraint=f"{len(views_list)} view(s)",
            enforcement_tier="DEFERRED_UNSUPPORTED",
            detail="SQL views (e.g., Sakila 7 views) are preserved as metadata; hand-written MQL queries belong to Phase 7.",
        ),
        SemanticRuleRecord(
            dataset=dataset,
            category="spatial_operations",
            object_or_constraint="Sakila address.location (GEOMETRY SRID 0)" if dataset == "sakila" else "none",
            enforcement_tier="DEFERRED_UNSUPPORTED" if dataset == "sakila" else "SNAPSHOT_STATIC",
            detail=(
                "Raw WKB+SRID binary preserved losslessly; 2dsphere GeoJSON spatial-query equivalence NOT claimed."
                if dataset == "sakila"
                else "No spatial columns present."
            ),
        ),
        SemanticRuleRecord(
            dataset=dataset,
            category="collation_comparisons",
            object_or_constraint="MySQL utf8mb4_0900_ai_ci vs MongoDB simple binary",
            enforcement_tier="DEFERRED_UNSUPPORTED",
            detail="Target collections use default binary collation; case/accent-insensitive MySQL comparisons are noted as a semantic difference.",
        ),
    ]
    if representative_plan is not None and any(r.mapping_type == "DUPLICATED_EMBEDDING" for r in representative_plan.relationships):
        rules.append(
            SemanticRuleRecord(
                dataset=dataset,
                category="duplicate_consistency",
                object_or_constraint="DUPLICATED_EMBEDDING edges",
                enforcement_tier="APPLICATION_LAYER",
                detail="Standalone MongoDB deployment lacks replica-set multi-document transactions; maintenance requires ordered app-layer primitives + verification.",
            )
        )

    preserved_objects = {
        "dataset": dataset,
        "views_count": len(views_list),
        "view_names": [v["name"] if isinstance(v, dict) else str(v) for v in views_list],
        "triggers_count": len(triggers_list),
        "trigger_names": [t["name"] if isinstance(t, dict) else str(t) for t in triggers_list],
        "routines_count": len(routines_list),
        "routine_names": [r["name"] if isinstance(r, dict) else str(r) for r in routines_list],
    }
    return rules, preserved_objects
