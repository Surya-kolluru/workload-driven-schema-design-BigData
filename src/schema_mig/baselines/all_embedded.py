"""B3 — Strict All-Embedded Baseline (no silent reference substitution).

Attempts to embed every relationship. Reports cycles (`INFEASIBLE_CYCLE`) and
multiple-ownership conflicts (`INFEASIBLE_OWNERSHIP`) explicitly and marks
infeasible plans as `deployable=False`. Never silently falls back to referencing.
Exact 16,777,216-byte BSON verification is explicitly deferred to Phase 5 (`SIZE_CHECK_PENDING`).
"""
from __future__ import annotations

from collections import defaultdict
from typing import Any

from schema_mig.baselines.base import (
    BaselineStrategy,
    build_base_collection_spec,
    build_lineage_from_collections,
    collect_special_types_and_semantics,
)
from schema_mig.schema.graph import SchemaGraph
from schema_mig.schema.models import (
    InfeasibilityDiagnostic,
    RelationshipMappingRecord,
    SchemaMappingPlan,
)


def _norm(s: str) -> str:
    return s.strip("`").lower()


class AllEmbeddedBaseline(BaselineStrategy):
    strategy_id = "B3"
    strategy_name = "All-Embedded (strict; explicit infeasibility reporting)"
    strategy_version = "1.0.0"

    def generate_plan(
        self,
        catalog: dict[str, Any],
        rel_profiles: dict[str, dict[str, Any]] | None = None,
        snapshot_fingerprint: str | None = None,
    ) -> SchemaMappingPlan:
        _ = rel_profiles
        graph = SchemaGraph(catalog)
        cyc_rels = graph.relationship_ids_in_cycles()
        multi_own = graph.multiple_ownership_tables()
        special_notes, deferred = collect_special_types_and_semantics(catalog)

        collections_map = {
            _norm(tname): build_base_collection_spec(tname, tinfo, add_pk_unique_index=True)
            for tname, tinfo in sorted(catalog.get("tables", {}).items())
        }
        table_to_collections: dict[str, list[str]] = defaultdict(list)
        for tn in collections_map:
            table_to_collections[tn].append(tn)

        rel_records: list[RelationshipMappingRecord] = []
        diagnostics: list[InfeasibilityDiagnostic] = []
        has_cycle_inf = False
        has_own_inf = False

        for rel in sorted(catalog.get("relationships", []), key=lambda r: r["relationship_id"]):
            rid = rel["relationship_id"]
            pt = _norm(rel["parent_table"])
            ct = _norm(rel["child_table"])
            is_self = bool(rel.get("is_self_reference")) or (pt == ct)
            is_junc = graph.is_junction(ct)
            child_cols = [c["name"] for c in catalog["tables"].get(rel["child_table"], {}).get("columns", [])]

            if is_self or rid in cyc_rels:
                has_cycle_inf = True
                msg = (
                    f"INFEASIBLE_CYCLE: Strict embedding of '{pt} <- {ct}' ({','.join(rel['fk_columns'])}) "
                    "creates infinite recursion. No silent reference fallback applied."
                )
                diagnostics.append(
                    InfeasibilityDiagnostic(
                        category="STRUCTURAL",
                        code="INFEASIBLE_CYCLE",
                        relationship_ids=[rid],
                        tables=sorted({pt, ct}),
                        description=msg,
                    )
                )
                rel_records.append(
                    RelationshipMappingRecord(
                        relationship_id=rid,
                        parent_table=rel["parent_table"],
                        child_table=rel["child_table"],
                        fk_columns=rel["fk_columns"],
                        referenced_columns=rel["referenced_columns"],
                        mapping_type="INFEASIBLE",
                        ownership_direction="recursive_cycle",
                        physical_representation=msg,
                        target_collection=pt,
                        target_field_path=f"{pt}.{ct}[]",
                        is_nullable=bool(rel["is_nullable"]),
                        is_composite=bool(rel["is_composite"]),
                        is_self_reference=is_self,
                        is_junction_edge=is_junc,
                        rule_id="B3_STRICT_CYCLE",
                        rule_classification="STRICT_ALL_EMBEDDED",
                        feasibility_status="INFEASIBLE_CYCLE",
                        rationale=msg,
                    )
                )
            elif ct in multi_own:
                has_own_inf = True
                msg = (
                    f"INFEASIBLE_OWNERSHIP: '{ct}' has {len(multi_own[ct])} parent FKs; strict single-owner "
                    "embedding cannot avoid conflicting ownership/duplication without explicit referencing."
                )
                diagnostics.append(
                    InfeasibilityDiagnostic(
                        category="STRUCTURAL",
                        code="INFEASIBLE_OWNERSHIP",
                        relationship_ids=[rid],
                        tables=sorted({pt, ct}),
                        description=msg,
                    )
                )
                rel_records.append(
                    RelationshipMappingRecord(
                        relationship_id=rid,
                        parent_table=rel["parent_table"],
                        child_table=rel["child_table"],
                        fk_columns=rel["fk_columns"],
                        referenced_columns=rel["referenced_columns"],
                        mapping_type="INFEASIBLE",
                        ownership_direction="ambiguous_multiple_ownership",
                        physical_representation=msg,
                        target_collection=pt,
                        target_field_path=f"{pt}.{ct}[]",
                        duplicated_source_fields=child_cols,
                        is_nullable=bool(rel["is_nullable"]),
                        is_composite=bool(rel["is_composite"]),
                        is_junction_edge=is_junc,
                        rule_id="B3_STRICT_OWNERSHIP",
                        rule_classification="STRICT_ALL_EMBEDDED",
                        feasibility_status="INFEASIBLE_OWNERSHIP",
                        rationale=msg,
                    )
                )
            else:
                collections_map[pt].embedded_paths.append(f"{pt}.{ct}[]")
                collections_map[pt].source_tables = sorted(set(collections_map[pt].source_tables + [ct]))
                table_to_collections[ct] = [pt]
                rel_records.append(
                    RelationshipMappingRecord(
                        relationship_id=rid,
                        parent_table=rel["parent_table"],
                        child_table=rel["child_table"],
                        fk_columns=rel["fk_columns"],
                        referenced_columns=rel["referenced_columns"],
                        mapping_type="EMBED_MANY",
                        ownership_direction="parent_embeds_child_array",
                        physical_representation=f"'{pt}' embeds '{ct}[]' (exact 16 MiB BSON check pending Phase 5)",
                        target_collection=pt,
                        target_field_path=f"{pt}.{ct}[]",
                        is_nullable=bool(rel["is_nullable"]),
                        is_composite=bool(rel["is_composite"]),
                        rule_id="B3_EMBED",
                        rule_classification="STRICT_ALL_EMBEDDED",
                        feasibility_status="SIZE_CHECK_PENDING",
                        rationale="Acyclic single-owner relationship embedded; BSON size check deferred to Phase 5.",
                    )
                )

        if has_cycle_inf:
            overall_status = "INFEASIBLE_CYCLE"
            struct_status = "INFEASIBLE_CYCLE"
            bson_status = "NOT_APPLICABLE_INFEASIBLE"
            deployable = False
        elif has_own_inf:
            overall_status = "INFEASIBLE_OWNERSHIP"
            struct_status = "INFEASIBLE_OWNERSHIP"
            bson_status = "NOT_APPLICABLE_INFEASIBLE"
            deployable = False
        else:
            overall_status = "EXACT_BSON_CHECK_PENDING"
            struct_status = "FEASIBLE_STRUCTURALLY"
            bson_status = "EXACT_BSON_CHECK_PENDING"
            deployable = True

        diagnostics.append(
            InfeasibilityDiagnostic(
                category="SIZE_PENDING",
                code="EXACT_BSON_CHECK_PENDING",
                description="Exact 16,777,216-byte BSON document size & growth check deferred to Phase 5.",
            )
        )

        # Drop purely embedded-away collections ONLY on feasible single-owner acyclic plans
        # and resolve lineage + relationship target roots/paths transitively to the root collection.
        if deployable:
            parent_of: dict[str, str] = {
                _norm(r.child_table): _norm(r.parent_table)
                for r in rel_records
                if r.mapping_type in ("EMBED_ONE", "EMBED_MANY")
            }

            def _root_of(tbl: str) -> str:
                cur = tbl
                seen: set[str] = set()
                while cur in parent_of and cur not in seen:
                    seen.add(cur)
                    cur = parent_of[cur]
                return cur

            def _nested_path(tbl: str) -> str:
                chain = [tbl]
                cur = tbl
                seen: set[str] = set()
                while cur in parent_of and cur not in seen:
                    seen.add(cur)
                    cur = parent_of[cur]
                    chain.append(cur)
                chain.reverse()
                parts = [chain[0]] + [f"{c}[]" for c in chain[1:]]
                return ".".join(parts)

            for tn in list(collections_map):
                root = _root_of(tn)
                table_to_collections[tn] = [root]
                if root != tn:
                    collections_map[root].source_tables = sorted(set(collections_map[root].source_tables + [tn]))
            for r in rel_records:
                if r.mapping_type in ("EMBED_ONE", "EMBED_MANY"):
                    ct_n = _norm(r.child_table)
                    root = _root_of(ct_n)
                    npath = _nested_path(ct_n)
                    r.target_collection = root
                    r.target_field_path = npath
                    if npath not in collections_map[root].embedded_paths:
                        collections_map[root].embedded_paths.append(npath)
            kept_cols = [c for tn, c in sorted(collections_map.items()) if tn not in parent_of]
        else:
            kept_cols = sorted(collections_map.values(), key=lambda c: c.collection_name)

        return SchemaMappingPlan(
            dataset=str(catalog.get("dataset", "unknown")),
            snapshot_fingerprint=snapshot_fingerprint,
            strategy_id=self.strategy_id,
            strategy_name=self.strategy_name,
            strategy_version=self.strategy_version,
            uses_workload=False,
            deployable=deployable,
            production_ready=False,
            plan_validation_status="UNVALIDATED",
            structural_feasibility_status=struct_status,  # type: ignore[arg-type]
            bson_feasibility_status=bson_status,  # type: ignore[arg-type]
            semantic_status="SEMANTIC_TRANSFORMATION_PENDING",
            feasibility_status=overall_status,  # type: ignore[arg-type]
            collections=kept_cols,
            relationships=rel_records,
            lineage=build_lineage_from_collections(catalog, table_to_collections),
            special_type_notes=special_notes,
            deferred_semantic_requirements=deferred,
            infeasibility_diagnostics=diagnostics,
            decision_notes=[
                "Strict single-owner acyclic all-embedded convention: zero silent reference fallbacks.",
                "Infeasibility is scoped to strict single-owner acyclic embedding (not a universal claim over all denormalizations).",
                "Partial diagnostic plans marked deployable=False MUST NOT be benchmarked as valid schemas.",
            ],
        )
