"""B2 — Workload-Blind Structure-Driven FK-Topology Heuristic Baseline.

Controlled structural baseline (distinct from B1's TMSDRDND reconstruction).
Uses ONLY schema metadata, cardinality, fan-out bounds, junction detection, and
cycle detection — NEVER workload read/write frequencies.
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
from schema_mig.schema.models import RelationshipMappingRecord, SchemaMappingPlan


def _norm(s: str) -> str:
    return s.strip("`").lower()


class StructureDrivenBaseline(BaselineStrategy):
    strategy_id = "B2"
    strategy_name = "Structure-Driven FK-Topology Heuristic"
    strategy_version = "1.0.0"

    def __init__(
        self,
        *,
        embed_max_fanout: int = 10,
        embed_max_child_avg_payload_bytes: float = 512.0,
        embed_1to1_acyclic: bool = True,
    ) -> None:
        self.embed_max_fanout = embed_max_fanout
        self.embed_max_child_avg_payload_bytes = embed_max_child_avg_payload_bytes
        self.embed_1to1_acyclic = embed_1to1_acyclic

    def generate_plan(
        self,
        catalog: dict[str, Any],
        rel_profiles: dict[str, dict[str, Any]] | None = None,
        snapshot_fingerprint: str | None = None,
    ) -> SchemaMappingPlan:
        """`rel_profiles` may supply structural Phase 2 fan-out/payload stats ONLY (never workload freqs)."""
        p2 = rel_profiles or {}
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
        merged_children: set[str] = set()

        for rel in sorted(catalog.get("relationships", []), key=lambda r: r["relationship_id"]):
            rid = rel["relationship_id"]
            pt = _norm(rel["parent_table"])
            ct = _norm(rel["child_table"])
            is_self = bool(rel.get("is_self_reference")) or (pt == ct)
            is_junc = graph.is_junction(ct)
            is_1to1 = graph.is_unique_fk(rel) and not is_junc and not is_self
            st = p2.get(rid, {})
            obs_max_fo = st.get("max_fanout")
            child_bytes = st.get("child_avg_logical_payload_bytes")

            if is_self or rid in cyc_rels:
                mtype, reason = "REFERENCE", "Cycle or self-reference forced to REFERENCE."
                rule_id = "B2_CYCLE_REF"
            elif is_junc:
                mtype, reason = "ASSOCIATION_COLLECTION", "Junction table kept as ASSOCIATION_COLLECTION."
                rule_id = "B2_JUNC_ASSOC"
            elif ct in multi_own:
                mtype, reason = "REFERENCE", f"Shared child entity ({len(multi_own[ct])} parent FKs) -> REFERENCE."
                rule_id = "B2_SHARED_REF"
            elif graph.incoming_count(ct) > 0:
                mtype, reason = "REFERENCE", f"Non-leaf entity (referenced by {graph.incoming_count(ct)} child FKs) -> REFERENCE."
                rule_id = "B2_REFERENCED_PARENT_REF"
            elif is_1to1 and self.embed_1to1_acyclic:
                mtype, reason = "EMBED_ONE", "Acyclic non-shared 1:1 -> EMBED_ONE."
                rule_id = "B2_1TO1_EMBED"
            elif (
                obs_max_fo is not None
                and obs_max_fo <= self.embed_max_fanout
                and (child_bytes is None or child_bytes <= self.embed_max_child_avg_payload_bytes)
            ):
                mtype = "EMBED_MANY"
                reason = (
                    f"Low-fan-out acyclic 1:N (max_fanout={obs_max_fo} <= {self.embed_max_fanout}, "
                    f"avg_payload={child_bytes}) -> EMBED_MANY."
                )
                rule_id = "B2_1TON_EMBED"
            else:
                mtype = "REFERENCE"
                reason = (
                    f"High or unknown fan-out (max_fanout={obs_max_fo}, threshold={self.embed_max_fanout}) -> REFERENCE."
                )
                rule_id = "B2_1TON_REF"

            if mtype in ("EMBED_ONE", "EMBED_MANY"):
                suffix = "[]" if mtype == "EMBED_MANY" else ""
                collections_map[pt].embedded_paths.append(f"{pt}.{ct}{suffix}")
                collections_map[pt].source_tables = sorted(set(collections_map[pt].source_tables + [ct]))
                table_to_collections[ct] = [pt]
                merged_children.add(ct)
                target_col = pt
                field_path = f"{pt}.{ct}{suffix}"
                fstatus = "SIZE_CHECK_PENDING"
            else:
                collections_map[ct].reference_fields.append(",".join(rel["fk_columns"]))
                target_col = pt if mtype == "REFERENCE" else ct
                field_path = f"{ct}.{','.join(rel['fk_columns'])}"
                fstatus = "FEASIBLE_STRUCTURALLY"

            rel_records.append(
                RelationshipMappingRecord(
                    relationship_id=rid,
                    parent_table=rel["parent_table"],
                    child_table=rel["child_table"],
                    fk_columns=rel["fk_columns"],
                    referenced_columns=rel["referenced_columns"],
                    mapping_type=mtype,  # type: ignore[arg-type]
                    ownership_direction="parent_embeds_child" if mtype.startswith("EMBED") else "child_references_parent",
                    physical_representation=reason,
                    target_collection=target_col,
                    target_field_path=field_path,
                    is_nullable=bool(rel["is_nullable"]),
                    is_composite=bool(rel["is_composite"]),
                    is_self_reference=is_self,
                    is_junction_edge=is_junc,
                    rule_id=rule_id,
                    rule_classification="STRUCTURAL_HEURISTIC",
                    feasibility_status=fstatus,  # type: ignore[arg-type]
                    rationale=reason,
                )
            )

        final_cols = [c for tn, c in sorted(collections_map.items()) if tn not in merged_children]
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
            collections=final_cols,
            relationships=rel_records,
            lineage=build_lineage_from_collections(catalog, table_to_collections),
            special_type_notes=special_notes,
            deferred_semantic_requirements=deferred,
            decision_notes=[
                (
                    f"Frozen structural thresholds: embed_max_fanout={self.embed_max_fanout}, "
                    f"embed_max_child_avg_payload_bytes={self.embed_max_child_avg_payload_bytes}."
                ),
                "Strictly workload-blind; does not inspect read/write query frequencies.",
            ],
        )
