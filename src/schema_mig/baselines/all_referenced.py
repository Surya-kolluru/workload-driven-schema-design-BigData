"""B4 — All-Referenced Normalized Baseline (1 table -> 1 collection, 1 row -> 1 doc)."""
from __future__ import annotations

from typing import Any

from schema_mig.baselines.base import (
    BaselineStrategy,
    build_base_collection_spec,
    build_lineage_from_collections,
    collect_special_types_and_semantics,
)
from schema_mig.schema.graph import SchemaGraph
from schema_mig.schema.models import (
    IndexSpec,
    RelationshipMappingRecord,
    SchemaMappingPlan,
)


def _norm(s: str) -> str:
    return s.strip("`").lower()


class AllReferencedBaseline(BaselineStrategy):
    strategy_id = "B4"
    strategy_name = "All-Referenced (normalized 1-table -> 1-collection)"
    strategy_version = "1.0.0"

    def generate_plan(
        self,
        catalog: dict[str, Any],
        rel_profiles: dict[str, dict[str, Any]] | None = None,
        snapshot_fingerprint: str | None = None,
    ) -> SchemaMappingPlan:
        _ = rel_profiles
        graph = SchemaGraph(catalog)
        special_notes, deferred = collect_special_types_and_semantics(catalog)

        collections_map = {
            _norm(tname): build_base_collection_spec(tname, tinfo, add_pk_unique_index=True)
            for tname, tinfo in sorted(catalog.get("tables", {}).items())
        }
        table_to_collections = {tn: [tn] for tn in collections_map}
        rel_records: list[RelationshipMappingRecord] = []

        for rel in sorted(catalog.get("relationships", []), key=lambda r: r["relationship_id"]):
            rid = rel["relationship_id"]
            pt = _norm(rel["parent_table"])
            ct = _norm(rel["child_table"])
            is_self = bool(rel.get("is_self_reference")) or (pt == ct)
            is_junc = graph.is_junction(ct)
            mtype = "ASSOCIATION_COLLECTION" if is_junc else "REFERENCE"

            fk_fields = list(rel["fk_columns"])
            collections_map[ct].reference_fields.append(",".join(fk_fields))
            # Add relationship-supporting index definition
            idx_name = f"ix_fk_{ct.replace(' ', '_')}_{'_'.join(fk_fields)}"
            if not any(i.name == idx_name for i in collections_map[ct].indexes):
                collections_map[ct].indexes.append(
                    IndexSpec(
                        name=idx_name,
                        keys=[(c, 1) for c in fk_fields],
                        unique=False,
                        purpose=f"Support reference lookup from '{ct}' to '{pt}'",
                    )
                )

            rel_records.append(
                RelationshipMappingRecord(
                    relationship_id=rid,
                    parent_table=rel["parent_table"],
                    child_table=rel["child_table"],
                    fk_columns=fk_fields,
                    referenced_columns=rel["referenced_columns"],
                    mapping_type=mtype,  # type: ignore[arg-type]
                    ownership_direction="association_references_parent" if is_junc else "child_references_parent",
                    physical_representation=f"collection '{ct}' stores FK field(s) {fk_fields} referencing '{pt}'",
                    target_collection=pt if mtype == "REFERENCE" else ct,
                    target_field_path=f"{ct}.{','.join(fk_fields)}",
                    is_nullable=bool(rel["is_nullable"]),
                    is_composite=bool(rel["is_composite"]),
                    is_self_reference=is_self,
                    is_junction_edge=is_junc,
                    rule_id="B4_ASSOC" if is_junc else "B4_REF",
                    rule_classification="NORMALIZED_REFERENCE",
                    feasibility_status="FEASIBLE_STRUCTURALLY",
                    rationale="Normalized 1-table -> 1-collection mapping; preserves all PKs, composite keys, nulls, cycles & payloads.",
                )
            )

        return SchemaMappingPlan(
            dataset=str(catalog.get("dataset", "unknown")),
            snapshot_fingerprint=snapshot_fingerprint,
            strategy_id=self.strategy_id,
            strategy_name=self.strategy_name,
            strategy_version=self.strategy_version,
            uses_workload=False,
            deployable=True,
            production_ready=False,
            plan_validation_status="UNVALIDATED",
            structural_feasibility_status="FEASIBLE_STRUCTURALLY",
            bson_feasibility_status="EXACT_BSON_CHECK_PENDING",
            semantic_status="SEMANTIC_TRANSFORMATION_PENDING",
            feasibility_status="FEASIBLE_STRUCTURALLY",
            collections=sorted(collections_map.values(), key=lambda c: c.collection_name),
            relationships=rel_records,
            lineage=build_lineage_from_collections(catalog, table_to_collections),
            special_type_notes=special_notes,
            deferred_semantic_requirements=deferred,
            decision_notes=[
                "Strict normalized 1-table -> 1-collection baseline; zero hidden embedding.",
                "Explicit null field policy preserves SQL NULL semantics.",
            ],
        )
