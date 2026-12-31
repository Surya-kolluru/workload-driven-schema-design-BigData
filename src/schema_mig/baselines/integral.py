"""B1 — Integral Base-Paper Migration Baseline (TMSDRDND reconstruction).

Faithfully reconstructs the verified 23-page paper:
Erraji, Maizate & Ouzzif (2023), J. Nig. Soc. Phys. Sci. 5:1089, DOI: 10.46481/jnsps.2023.1089.

Strictly workload-blind (`uses_workload=False`). Never consults workload frequencies
or B5's cost objective. Every relationship mapping carries exact `rule_id` and
`rule_classification` traced to `artifacts/research/base_paper_rule_matrix.json`.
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
    RelationshipMappingRecord,
    SchemaMappingPlan,
)


def _norm(s: str) -> str:
    return s.strip("`").lower()


class IntegralBaseline(BaselineStrategy):
    strategy_id = "B1"
    strategy_name = "Integral Base-Paper Migration (TMSDRDND reconstruction)"
    strategy_version = "1.0.0-pdf-verified"

    def __init__(self, *, preserve_junction_payload_via_assoc: bool = True) -> None:
        self.preserve_junction_payload_via_assoc = preserve_junction_payload_via_assoc

    def generate_plan(
        self,
        catalog: dict[str, Any],
        rel_profiles: dict[str, dict[str, Any]] | None = None,
        snapshot_fingerprint: str | None = None,
    ) -> SchemaMappingPlan:
        _ = rel_profiles  # B1 is strictly workload-blind and ignores observed workload stats
        graph = SchemaGraph(catalog)
        cyc_rels = graph.relationship_ids_in_cycles()
        special_notes, deferred = collect_special_types_and_semantics(catalog)
        deferred.extend([
            "BP_STRUCT_NULL: Table 2 (p. 10) suggests omitting NULL fields; Phase 6/7 tracks explicit NULL vs omitted semantics.",
            "BP_STRUCT_CONSTR: Mongoose validators approximated via MongoDB $jsonSchema, unique indexes, and Python app-layer checks.",
            "BP_SEM_JOIN: Iterative restriction JS join script (p. 21) superseded by hand-written MQL $lookup evaluation (Phase 7).",
        ])

        collections_map = {
            _norm(tname): build_base_collection_spec(tname, tinfo, add_pk_unique_index=True)
            for tname, tinfo in sorted(catalog.get("tables", {}).items())
        }
        table_to_collections: dict[str, list[str]] = defaultdict(list)
        for tn in collections_map:
            table_to_collections[tn].append(tn)

        rel_records: list[RelationshipMappingRecord] = []
        decision_notes: list[str] = [
            "Reconstructed directly from Erraji, Maizate & Ouzzif (2023), DOI 10.46481/jnsps.2023.1089 (PDF verified).",
            "Paper conclusion (p. 23) leaves executable implementation as future work; B1 records every adaptation explicitly.",
        ]

        # Precompute multi-FK table pairs so embedded paths never collide (e.g., film.language_id vs original_language_id)
        pair_fk_counts: dict[tuple[str, str], int] = defaultdict(int)
        for rel in catalog.get("relationships", []):
            pair_fk_counts[(_norm(rel["parent_table"]), _norm(rel["child_table"]))] += 1

        # Classify tables merged away solely by pure R1 / R2 / R3
        merged_children: set[str] = set()
        # Track explicit endpoint parents for pure binary junctions (R1)
        r1_junction_parents: dict[str, set[str]] = defaultdict(set)
        # Track all tables that participate as root targets (embedded/duplicated/referenced/assoc parent)
        must_keep_tables: set[str] = set()

        for rel in sorted(catalog.get("relationships", []), key=lambda r: r["relationship_id"]):
            rid = rel["relationship_id"]
            pt = _norm(rel["parent_table"])
            ct = _norm(rel["child_table"])
            fk_tag = "_".join(_norm(c) for c in rel["fk_columns"])
            disambig = f"{ct}_by_{fk_tag}" if pair_fk_counts[(pt, ct)] > 1 else ct
            is_self = bool(rel.get("is_self_reference")) or (pt == ct)
            is_junc = graph.is_junction(ct)
            junc_arity = graph.outgoing_count(ct) if is_junc else 0
            p_degree = graph.parent_degree(pt)
            is_1to1 = graph.is_unique_fk(rel) and not is_junc and not is_self

            if is_self:
                # Rule 5 (p. 17): reflexive delegates to binary rules; infinite embed impossible -> adaptation REFERENCE
                rel_records.append(
                    RelationshipMappingRecord(
                        relationship_id=rid,
                        parent_table=rel["parent_table"],
                        child_table=rel["child_table"],
                        fk_columns=rel["fk_columns"],
                        referenced_columns=rel["referenced_columns"],
                        mapping_type="REFERENCE",
                        ownership_direction="child_references_self_parent",
                        physical_representation=f"{ct}.{rel['fk_columns'][0]} -> {ct}._pk",
                        target_collection=ct,
                        target_field_path=f"{ct}.{','.join(rel['fk_columns'])}",
                        is_nullable=bool(rel["is_nullable"]),
                        is_composite=bool(rel["is_composite"]),
                        is_self_reference=True,
                        rule_id="BP_REL_R5",
                        rule_classification="UNDERSPECIFIED",
                        feasibility_status="FEASIBLE_STRUCTURALLY",
                        rationale="R5 (p. 17) delegates reflexive relations to binary rules; recursive embedding adapted to REFERENCE.",
                    )
                )
                collections_map[ct].reference_fields.append(",".join(rel["fk_columns"]))
                must_keep_tables.add(ct)

            elif is_junc and junc_arity >= 3:
                # Rule 6 (pp. 17-18, Fig. 28): non-binary association -> independent collection
                rel_records.append(
                    RelationshipMappingRecord(
                        relationship_id=rid,
                        parent_table=rel["parent_table"],
                        child_table=rel["child_table"],
                        fk_columns=rel["fk_columns"],
                        referenced_columns=rel["referenced_columns"],
                        mapping_type="ASSOCIATION_COLLECTION",
                        ownership_direction="association_references_parent",
                        physical_representation=f"collection '{ct}' holds FK ref to '{pt}' + association attrs",
                        target_collection=ct,
                        target_field_path=f"{ct}.{','.join(rel['fk_columns'])}",
                        is_nullable=bool(rel["is_nullable"]),
                        is_composite=bool(rel["is_composite"]),
                        is_junction_edge=True,
                        rule_id="BP_REL_R6",
                        rule_classification="DIRECTLY_SPECIFIED",
                        feasibility_status="FEASIBLE_STRUCTURALLY",
                        rationale=f"R6 (Fig. 28, pp. 17-18): non-binary ({junc_arity}-ary) association kept as independent collection.",
                    )
                )
                collections_map[ct].reference_fields.append(",".join(rel["fk_columns"]))
                must_keep_tables.update([ct, pt])

            elif is_junc:
                # Rule 1 (p. 16, Fig. 24): binary M:N -> bidirectional reference ID arrays
                # Adaptation: if junction carries non-key business payload, preserve via ASSOCIATION_COLLECTION
                has_payload = graph.junction_has_payload(ct)
                if has_payload and self.preserve_junction_payload_via_assoc:
                    rel_records.append(
                        RelationshipMappingRecord(
                            relationship_id=rid,
                            parent_table=rel["parent_table"],
                            child_table=rel["child_table"],
                            fk_columns=rel["fk_columns"],
                            referenced_columns=rel["referenced_columns"],
                            mapping_type="ASSOCIATION_COLLECTION",
                            ownership_direction="association_references_parent",
                            physical_representation=f"collection '{ct}' preserved (has non-FK attributes omitted by Fig. 24)",
                            target_collection=ct,
                            target_field_path=f"{ct}.{','.join(rel['fk_columns'])}",
                            is_nullable=bool(rel["is_nullable"]),
                            is_composite=bool(rel["is_composite"]),
                            is_junction_edge=True,
                            rule_id="BP_REL_R1",
                            rule_classification="IMPLEMENTATION_ADAPTATION",
                            feasibility_status="FEASIBLE_STRUCTURALLY",
                            rationale=(
                                "R1 (Fig. 24, p. 16) specifies bidirectional reference arrays omitting junction attributes; "
                                f"adapted to ASSOCIATION_COLLECTION to preserve non-key attributes on '{ct}'."
                            ),
                        )
                    )
                    collections_map[ct].reference_fields.append(",".join(rel["fk_columns"]))
                    must_keep_tables.update([ct, pt])
                else:
                    rel_records.append(
                        RelationshipMappingRecord(
                            relationship_id=rid,
                            parent_table=rel["parent_table"],
                            child_table=rel["child_table"],
                            fk_columns=rel["fk_columns"],
                            referenced_columns=rel["referenced_columns"],
                            mapping_type="BIDIRECTIONAL_REFERENCE_ARRAY",
                            ownership_direction="bidirectional_ref_arrays",
                            physical_representation=f"ID arrays between '{pt}' and peer endpoint of '{ct}' (junction collection dropped per Fig. 24)",
                            target_collection=pt,
                            target_field_path=f"{pt}.{ct}_refs",
                            is_nullable=bool(rel["is_nullable"]),
                            is_composite=bool(rel["is_composite"]),
                            is_junction_edge=True,
                            rule_id="BP_REL_R1",
                            rule_classification="INTERPRETED_FROM_EXAMPLE",
                            feasibility_status="EXACT_BSON_CHECK_PENDING",
                            rationale="R1 (Fig. 24, p. 16): pure binary M:N mapped to bidirectional reference ID arrays; junction removed.",
                        )
                    )
                    collections_map[pt].reference_fields.append(f"{ct}_refs")
                    r1_junction_parents[ct].add(pt)
                    must_keep_tables.add(pt)
                    merged_children.add(ct)

            elif is_1to1:
                # Rule 2 (p. 16, Fig. 25): 1:1 embed (break cycles explicitly with adaptation note)
                if rid in cyc_rels:
                    rel_records.append(
                        RelationshipMappingRecord(
                            relationship_id=rid,
                            parent_table=rel["parent_table"],
                            child_table=rel["child_table"],
                            fk_columns=rel["fk_columns"],
                            referenced_columns=rel["referenced_columns"],
                            mapping_type="REFERENCE",
                            ownership_direction="child_references_parent",
                            physical_representation=f"cycle break: '{ct}' references '{pt}'",
                            target_collection=pt,
                            target_field_path=f"{ct}.{','.join(rel['fk_columns'])}",
                            is_nullable=bool(rel["is_nullable"]),
                            is_composite=bool(rel["is_composite"]),
                            rule_id="BP_REL_R2",
                            rule_classification="IMPLEMENTATION_ADAPTATION",
                            feasibility_status="FEASIBLE_STRUCTURALLY",
                            rationale="R2 (Fig. 25, p. 16) embeds 1:1, but mutual cycle requires REFERENCE adaptation.",
                        )
                    )
                    collections_map[ct].reference_fields.append(",".join(rel["fk_columns"]))
                    must_keep_tables.update([ct, pt])
                else:
                    emb_path = f"{pt}.{disambig}"
                    rel_records.append(
                        RelationshipMappingRecord(
                            relationship_id=rid,
                            parent_table=rel["parent_table"],
                            child_table=rel["child_table"],
                            fk_columns=rel["fk_columns"],
                            referenced_columns=rel["referenced_columns"],
                            mapping_type="EMBED_ONE",
                            ownership_direction="parent_embeds_child_subdoc",
                            physical_representation=f"'{pt}' embeds '{disambig}' subdocument (optional={rel['is_nullable']})",
                            target_collection=pt,
                            target_field_path=emb_path,
                            is_nullable=bool(rel["is_nullable"]),
                            is_composite=bool(rel["is_composite"]),
                            rule_id="BP_REL_R2",
                            rule_classification="INTERPRETED_FROM_EXAMPLE",
                            feasibility_status="EXACT_BSON_CHECK_PENDING",
                            rationale="R2 (Fig. 25, p. 16): acyclic 1:1 embedded as single subdocument.",
                        )
                    )
                    collections_map[pt].embedded_paths.append(emb_path)
                    collections_map[pt].source_tables = sorted(set(collections_map[pt].source_tables + [ct]))
                    must_keep_tables.add(pt)
                    if pt not in table_to_collections[ct]:
                        table_to_collections[ct].append(pt)
                    merged_children.add(ct)

            elif p_degree <= 1:
                # Rule 3 (p. 17, Fig. 26): 1:N where 'one' side participates in NO other relation -> EMBED_MANY
                emb_path = f"{pt}.{disambig}[]"
                rel_records.append(
                    RelationshipMappingRecord(
                        relationship_id=rid,
                        parent_table=rel["parent_table"],
                        child_table=rel["child_table"],
                        fk_columns=rel["fk_columns"],
                        referenced_columns=rel["referenced_columns"],
                        mapping_type="EMBED_MANY",
                        ownership_direction="parent_embeds_child_array",
                        physical_representation=f"'{pt}' embeds array of '{disambig}' documents (1 collection)",
                        target_collection=pt,
                        target_field_path=emb_path,
                        is_nullable=bool(rel["is_nullable"]),
                        is_composite=bool(rel["is_composite"]),
                        rule_id="BP_REL_R3",
                        rule_classification="DIRECTLY_SPECIFIED",
                        feasibility_status="EXACT_BSON_CHECK_PENDING",
                        rationale="R3 (Fig. 26, p. 17): 1:N with isolated 'one' side (degree=1) -> EMBED_MANY.",
                    )
                )
                collections_map[pt].embedded_paths.append(emb_path)
                collections_map[pt].source_tables = sorted(set(collections_map[pt].source_tables + [ct]))
                must_keep_tables.add(pt)
                if pt not in table_to_collections[ct]:
                    table_to_collections[ct].append(pt)
                merged_children.add(ct)

            else:
                # Rule 4 (p. 17, Fig. 27): 1:N where 'one' side DOES participate in another relation!
                # Fig. 27 literally emits TWO collections: parent embedding child array AND separate child referencing parent!
                if rid in cyc_rels:
                    rel_records.append(
                        RelationshipMappingRecord(
                            relationship_id=rid,
                            parent_table=rel["parent_table"],
                            child_table=rel["child_table"],
                            fk_columns=rel["fk_columns"],
                            referenced_columns=rel["referenced_columns"],
                            mapping_type="REFERENCE",
                            ownership_direction="child_references_parent",
                            physical_representation=f"cycle break: '{ct}' references '{pt}'",
                            target_collection=pt,
                            target_field_path=f"{ct}.{','.join(rel['fk_columns'])}",
                            is_nullable=bool(rel["is_nullable"]),
                            is_composite=bool(rel["is_composite"]),
                            rule_id="BP_REL_R4",
                            rule_classification="IMPLEMENTATION_ADAPTATION",
                            feasibility_status="FEASIBLE_STRUCTURALLY",
                            rationale="R4 (Fig. 27, p. 17) duplicates embedding, but cyclic FK requires REFERENCE cycle break.",
                        )
                    )
                    collections_map[ct].reference_fields.append(",".join(rel["fk_columns"]))
                    must_keep_tables.update([ct, pt])
                else:
                    child_cols = [c["name"] for c in catalog["tables"].get(rel["child_table"], {}).get("columns", [])]
                    emb_path = f"{pt}.{disambig}[]"
                    rel_records.append(
                        RelationshipMappingRecord(
                            relationship_id=rid,
                            parent_table=rel["parent_table"],
                            child_table=rel["child_table"],
                            fk_columns=rel["fk_columns"],
                            referenced_columns=rel["referenced_columns"],
                            mapping_type="DUPLICATED_EMBEDDING",
                            ownership_direction="parent_embeds_child_array_plus_child_collection_ref",
                            physical_representation=(
                                f"2 collections (Fig. 27): '{pt}' embeds '{disambig}[]' AND '{ct}' collection references '{pt}'"
                            ),
                            target_collection=pt,
                            target_field_path=emb_path,
                            duplicated_source_fields=child_cols,
                            is_nullable=bool(rel["is_nullable"]),
                            is_composite=bool(rel["is_composite"]),
                            rule_id="BP_REL_R4",
                            rule_classification="INTERPRETED_FROM_EXAMPLE",
                            feasibility_status="EXACT_BSON_CHECK_PENDING",
                            rationale=(
                                f"R4 (Fig. 27, p. 17): connected 'one' side (degree={p_degree} > 1) -> "
                                "DUPLICATED_EMBEDDING (parent embeds child array + separate child collection referencing parent)."
                            ),
                        )
                    )
                    collections_map[pt].embedded_paths.append(emb_path)
                    for c in child_cols:
                        dup_key = f"{disambig}.{c}"
                        if dup_key not in collections_map[pt].duplicated_fields:
                            collections_map[pt].duplicated_fields.append(dup_key)
                    collections_map[ct].reference_fields.append(",".join(rel["fk_columns"]))
                    must_keep_tables.update([pt, ct])
                    if pt not in table_to_collections[ct]:
                        table_to_collections[ct].append(pt)

        # Assign exact endpoint lineage for pure R1 junctions whose standalone collections disappear
        for jct, parents in r1_junction_parents.items():
            table_to_collections[jct] = sorted(parents)

        # Keep collections ONLY if not purely merged away OR required as root by another rule/mapping
        final_collections = [
            col for tn, col in sorted(collections_map.items())
            if (tn not in merged_children) or (tn in must_keep_tables) or bool(col.embedded_paths) or bool(col.reference_fields)
        ]
        kept_names = {c.collection_name for c in final_collections}

        # Re-sync lineage strictly to kept collections (removing dropped standalone roots)
        for tn in list(table_to_collections.keys()):
            kept_targets = sorted({c for c in table_to_collections[tn] if c in kept_names})
            if not kept_targets and tn in kept_names:
                kept_targets = [tn]
            table_to_collections[tn] = kept_targets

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
            feasibility_status="EXACT_BSON_CHECK_PENDING",
            collections=sorted(final_collections, key=lambda c: c.collection_name),
            relationships=rel_records,
            lineage=build_lineage_from_collections(catalog, table_to_collections),
            special_type_notes=special_notes,
            deferred_semantic_requirements=deferred,
            decision_notes=decision_notes,
        )
