"""Coherent whole-schema candidate generation & `SchemaMappingPlan` builder (Phase 5)."""
from __future__ import annotations

from collections import defaultdict
from typing import Any

from schema_mig.baselines.base import (
    build_base_collection_spec,
    build_lineage_from_collections,
    collect_special_types_and_semantics,
)
from schema_mig.optimizer.models import SchemaAction
from schema_mig.schema.graph import SchemaGraph
from schema_mig.schema.models import (
    IndexSpec,
    RelationshipMappingRecord,
    SchemaMappingPlan,
)


def _norm(s: str) -> str:
    return s.strip("`").lower()


def eligible_actions_for_relationship(
    graph: SchemaGraph,
    rel: dict[str, Any],
    *,
    allow_duplicated_embedding: bool = True,
    allow_embed_one: bool = True,
    allow_embed_many: bool = True,
) -> list[SchemaAction]:
    """Return structurally implementable candidate actions for one declared FK relationship."""
    rid = rel["relationship_id"]
    pt = _norm(rel["parent_table"])
    ct = _norm(rel["child_table"])
    cyc_rels = graph.relationship_ids_in_cycles()
    is_self = bool(rel.get("is_self_reference")) or (pt == ct)
    is_junc = graph.is_junction(ct)
    is_1to1 = graph.is_unique_fk(rel) and not is_junc and not is_self

    if is_self or rid in cyc_rels:
        return ["REFERENCE"]
    if is_junc:
        return ["ASSOCIATION_COLLECTION", "REFERENCE"]

    actions: list[SchemaAction] = ["REFERENCE"]
    # Non-duplicated single-owner embedding is eligible only when child has a single parent FK
    # AND is a leaf (or handled carefully via transitive nesting in build_plan_from_actions).
    multi_own = graph.multiple_ownership_tables()
    if ct not in multi_own:
        if is_1to1 and allow_embed_one:
            actions.append("EMBED_ONE")
        elif allow_embed_many:
            actions.append("EMBED_MANY")
    if allow_duplicated_embedding and not is_1to1:
        actions.append("DUPLICATED_EMBEDDING")
    return actions


def compute_physical_representation_fingerprint(
    plan: SchemaMappingPlan,
    *,
    snapshot_fingerprint: str,
    type_mapping_sha256: str,
    document_builder_sha256: str,
    codec_options_str: str = "CodecOptions(tz_aware=True,tzinfo=UTC)",
) -> str:
    """Canonical physical-representation SHA-256 fingerprint for exact BSON scan reuse.

    Excludes workload tag/name ONLY when documents constructed are byte-for-byte identical.
    Changes to snapshot, dataset, collections, embedding paths, field mappings, identity
    encoding, reference descriptors, duplicate fields, type mapper, document builder, or
    codec options ALL strictly invalidate fingerprint reuse.
    """
    import hashlib
    import json

    payload = {
        "dataset": plan.dataset.lower(),
        "snapshot_fingerprint": snapshot_fingerprint,
        "type_mapping_sha256": type_mapping_sha256,
        "document_builder_sha256": document_builder_sha256,
        "codec_options": codec_options_str,
        "identity_format": "typed_dict_v1",
        "collections": sorted(
            (
                c.collection_name.lower(),
                c.root_table.lower(),
                tuple(c.primary_key_fields),
                tuple(sorted(c.embedded_paths)),
                tuple(sorted(c.reference_fields)),
                tuple(sorted(c.duplicated_fields)),
                tuple(c.required_fields),
                tuple(c.nullable_fields),
            )
            for c in plan.collections
        ),
        "relationships": sorted(
            (
                r.relationship_id,
                r.mapping_type,
                r.parent_table.lower(),
                r.child_table.lower(),
                tuple(r.fk_columns),
                tuple(r.referenced_columns),
                r.target_collection.lower(),
                r.target_field_path,
                tuple(r.duplicated_source_fields),
            )
            for r in plan.relationships
        ),
    }
    return hashlib.sha256(json.dumps(payload, sort_keys=True).encode("utf-8")).hexdigest()


def check_assignment_coherence(
    graph: SchemaGraph,
    actions: dict[str, SchemaAction],
) -> tuple[bool, str | None]:
    """Reject assignments with contradictory single-owner embedding or embedding cycles."""
    single_embed_parent: dict[str, str] = {}
    for rel in graph.relationships:
        rid = rel["relationship_id"]
        act = actions.get(rid, "REFERENCE")
        ct = _norm(rel["child_table"])
        pt = _norm(rel["parent_table"])
        if act in ("EMBED_ONE", "EMBED_MANY"):
            if ct in single_embed_parent and single_embed_parent[ct] != pt:
                return False, f"CONTRADICTORY_SINGLE_OWNERSHIP:{ct}"
            single_embed_parent[ct] = pt
            # Ensure no cycle in embed ownership chain
            cur = pt
            seen = {ct}
            while cur in single_embed_parent:
                if cur in seen:
                    return False, f"EMBED_OWNERSHIP_CYCLE:{ct}"
                seen.add(cur)
                cur = single_embed_parent[cur]
    # Ensure a child embedded away via single-owner EMBED_* is NOT targeted as a parent by
    # REFERENCE, ASSOCIATION_COLLECTION, or DUPLICATED_EMBEDDING (since those leave outgoing refs to `pt`!).
    for rel in graph.relationships:
        rid = rel["relationship_id"]
        act = actions.get(rid, "REFERENCE")
        pt = _norm(rel["parent_table"])
        if act in ("REFERENCE", "ASSOCIATION_COLLECTION", "DUPLICATED_EMBEDDING") and pt in single_embed_parent:
            return False, f"REFERENCE_TARGETS_EMBEDDED_AWAY_TABLE:{pt}"
    return True, None


def build_plan_from_actions(
    catalog: dict[str, Any],
    actions: dict[str, SchemaAction],
    *,
    strategy_id: str = "B5",
    strategy_name: str = "Proposed Workload-Driven Hybrid (Global N2+N3)",
    strategy_version: str = "1.0.0-phase5",
    snapshot_fingerprint: str | None = None,
    uses_workload: bool = True,
    decision_notes: list[str] | None = None,
) -> SchemaMappingPlan:
    """Materialize a coherent `SchemaMappingPlan` from an action assignment dict."""
    graph = SchemaGraph(catalog)
    special_notes, deferred = collect_special_types_and_semantics(catalog)
    collections_map = {
        _norm(tname): build_base_collection_spec(tname, tinfo, add_pk_unique_index=True)
        for tname, tinfo in sorted(catalog.get("tables", {}).items())
    }
    pair_fk_counts: dict[tuple[str, str], int] = defaultdict(int)
    for rel in catalog.get("relationships", []):
        pair_fk_counts[(_norm(rel["parent_table"]), _norm(rel["child_table"]))] += 1

    # Single-owner embed parent map for transitive root & nested path resolution
    single_parent_of: dict[str, str] = {}
    single_rel_of: dict[str, dict[str, Any]] = {}
    for rel in catalog.get("relationships", []):
        act = actions.get(rel["relationship_id"], "REFERENCE")
        if act in ("EMBED_ONE", "EMBED_MANY"):
            ct = _norm(rel["child_table"])
            single_parent_of[ct] = _norm(rel["parent_table"])
            single_rel_of[ct] = rel

    def _root_of(tbl: str) -> str:
        cur = tbl
        seen: set[str] = set()
        while cur in single_parent_of and cur not in seen:
            seen.add(cur)
            cur = single_parent_of[cur]
        return cur

    def _path_of(tbl: str, is_one: bool) -> str:
        chain = [tbl]
        cur = tbl
        seen: set[str] = set()
        while cur in single_parent_of and cur not in seen:
            seen.add(cur)
            cur = single_parent_of[cur]
            chain.append(cur)
        chain.reverse()
        parts = [chain[0]]
        for idx, node in enumerate(chain[1:], start=1):
            r_node = single_rel_of[node]
            pt_n = _norm(r_node["parent_table"])
            fk_tag = "_".join(_norm(c) for c in r_node["fk_columns"])
            seg = f"{node}_by_{fk_tag}" if pair_fk_counts[(pt_n, node)] > 1 else node
            suffix = "" if (idx == len(chain) - 1 and is_one) else "[]"
            parts.append(f"{seg}{suffix}")
        return ".".join(parts)

    table_to_collections: dict[str, list[str]] = {tn: [_root_of(tn)] for tn in collections_map}
    for tn in collections_map:
        rt = _root_of(tn)
        if rt != tn:
            collections_map[rt].source_tables = sorted(set(collections_map[rt].source_tables + [tn]))

    rel_records: list[RelationshipMappingRecord] = []
    must_keep: set[str] = set()

    for rel in sorted(catalog.get("relationships", []), key=lambda r: r["relationship_id"]):
        rid = rel["relationship_id"]
        pt = _norm(rel["parent_table"])
        ct = _norm(rel["child_table"])
        act = actions.get(rid, "REFERENCE")
        fk_tag = "_".join(_norm(c) for c in rel["fk_columns"])
        disambig = f"{ct}_by_{fk_tag}" if pair_fk_counts[(pt, ct)] > 1 else ct
        is_self = bool(rel.get("is_self_reference")) or (pt == ct)
        is_junc = graph.is_junction(ct)
        fk_fields = list(rel["fk_columns"])

        if act in ("EMBED_ONE", "EMBED_MANY"):
            root = _root_of(ct)
            tpath = _path_of(ct, is_one=(act == "EMBED_ONE"))
            if tpath not in collections_map[root].embedded_paths:
                collections_map[root].embedded_paths.append(tpath)
            must_keep.add(root)
            rel_records.append(
                RelationshipMappingRecord(
                    relationship_id=rid,
                    parent_table=rel["parent_table"],
                    child_table=rel["child_table"],
                    fk_columns=fk_fields,
                    referenced_columns=rel["referenced_columns"],
                    mapping_type=act,
                    ownership_direction="parent_embeds_child",
                    physical_representation=f"'{root}' embeds '{tpath}'",
                    target_collection=root,
                    target_field_path=tpath,
                    is_nullable=bool(rel["is_nullable"]),
                    is_composite=bool(rel["is_composite"]),
                    is_self_reference=is_self,
                    is_junction_edge=is_junc,
                    rule_id=f"OPT_{act}",
                    rule_classification="GLOBAL_WORKLOAD_OPTIMIZATION",
                    feasibility_status="EXACT_BSON_CHECK_PENDING",
                    rationale=f"Selected by global optimizer ({act})",
                )
            )
        elif act == "DUPLICATED_EMBEDDING":
            root = _root_of(pt)
            tpath = f"{root}.{disambig}[]"
            child_cols = [c["name"] for c in catalog["tables"].get(rel["child_table"], {}).get("columns", [])]
            if tpath not in collections_map[root].embedded_paths:
                collections_map[root].embedded_paths.append(tpath)
            for c in child_cols:
                dk = f"{disambig}.{c}"
                if dk not in collections_map[root].duplicated_fields:
                    collections_map[root].duplicated_fields.append(dk)
            collections_map[ct].reference_fields.append(",".join(fk_fields))
            if root not in table_to_collections[ct]:
                table_to_collections[ct].append(root)
            must_keep.update([root, ct])
            rel_records.append(
                RelationshipMappingRecord(
                    relationship_id=rid,
                    parent_table=rel["parent_table"],
                    child_table=rel["child_table"],
                    fk_columns=fk_fields,
                    referenced_columns=rel["referenced_columns"],
                    mapping_type="DUPLICATED_EMBEDDING",
                    ownership_direction="parent_embeds_child_array_plus_child_collection_ref",
                    physical_representation=f"'{root}' embeds '{disambig}[]' AND '{ct}' references '{pt}'",
                    target_collection=root,
                    target_field_path=tpath,
                    duplicated_source_fields=child_cols,
                    is_nullable=bool(rel["is_nullable"]),
                    is_composite=bool(rel["is_composite"]),
                    is_self_reference=is_self,
                    is_junction_edge=is_junc,
                    rule_id="OPT_DUPLICATED_EMBEDDING",
                    rule_classification="GLOBAL_WORKLOAD_OPTIMIZATION",
                    feasibility_status="EXACT_BSON_CHECK_PENDING",
                    rationale="Selected by global optimizer (DUPLICATED_EMBEDDING)",
                )
            )
        else:  # REFERENCE / ASSOCIATION_COLLECTION
            mtype: SchemaAction = "ASSOCIATION_COLLECTION" if act == "ASSOCIATION_COLLECTION" else "REFERENCE"
            collections_map[ct].reference_fields.append(",".join(fk_fields))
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
            target_col = _root_of(pt) if mtype == "REFERENCE" else ct
            must_keep.update([ct, _root_of(pt)])
            rel_records.append(
                RelationshipMappingRecord(
                    relationship_id=rid,
                    parent_table=rel["parent_table"],
                    child_table=rel["child_table"],
                    fk_columns=fk_fields,
                    referenced_columns=rel["referenced_columns"],
                    mapping_type=mtype,
                    ownership_direction="association_references_parent" if mtype == "ASSOCIATION_COLLECTION" else "child_references_parent",
                    physical_representation=f"collection '{ct}' stores FK field(s) {fk_fields} referencing '{pt}'",
                    target_collection=target_col,
                    target_field_path=f"{ct}.{','.join(fk_fields)}",
                    is_nullable=bool(rel["is_nullable"]),
                    is_composite=bool(rel["is_composite"]),
                    is_self_reference=is_self,
                    is_junction_edge=is_junc,
                    rule_id=f"OPT_{mtype}",
                    rule_classification="GLOBAL_WORKLOAD_OPTIMIZATION",
                    feasibility_status="FEASIBLE_STRUCTURALLY",
                    rationale=f"Selected by global optimizer ({mtype})",
                )
            )

    kept_cols = [c for tn, c in sorted(collections_map.items()) if (tn not in single_parent_of) or (tn in must_keep)]
    kept_names = {c.collection_name for c in kept_cols}
    for tn in list(table_to_collections):
        table_to_collections[tn] = sorted({c for c in table_to_collections[tn] if c in kept_names})

    return SchemaMappingPlan(
        dataset=str(catalog.get("dataset", "unknown")),
        snapshot_fingerprint=snapshot_fingerprint,
        strategy_id=strategy_id,
        strategy_name=strategy_name,
        strategy_version=strategy_version,
        uses_workload=uses_workload,
        deployable=True,
        production_ready=False,
        plan_validation_status="UNVALIDATED",
        structural_feasibility_status="FEASIBLE_STRUCTURALLY",
        bson_feasibility_status="EXACT_BSON_CHECK_PENDING",
        semantic_status="SEMANTIC_TRANSFORMATION_PENDING",
        feasibility_status="EXACT_BSON_CHECK_PENDING",
        collections=kept_cols,
        relationships=rel_records,
        lineage=build_lineage_from_collections(catalog, table_to_collections),
        special_type_notes=special_notes,
        deferred_semantic_requirements=deferred,
        decision_notes=decision_notes or [],
    )
