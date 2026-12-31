"""Template-level access-path & write-maintenance analyzer (Phase 5 — Production Accounting).

Computes whole-schema logical read accesses, lookup traversals, and physical write
mutations directly from fitting `TemplateAccessEvent` records WITHOUT max-per-table
collapsing and WITHOUT false merging across distinct table aliases or access paths.
"""
from __future__ import annotations

from collections import defaultdict
from typing import Any

from schema_mig.cost.models import CostCoefficients, RelationshipCostInput
from schema_mig.optimizer.models import SchemaAction, TemplateAccessEvent


def _norm(s: str) -> str:
    return s.strip("`").lower()


def _uf_find(uf: dict[tuple[str, str], tuple[str, str]], x: tuple[str, str]) -> tuple[str, str]:
    while uf[x] != x:
        uf[x] = uf[uf[x]]
        x = uf[x]
    return x


def _uf_union_parent_child(
    uf: dict[tuple[str, str], tuple[str, str]],
    pnode: tuple[str, str],
    cnode: tuple[str, str],
) -> None:
    rp, rc = _uf_find(uf, pnode), _uf_find(uf, cnode)
    if rp != rc:
        uf[rc] = rp


def resolve_root_collection_for_table(
    table: str,
    actions: dict[str, SchemaAction],
    rel_map: dict[str, RelationshipCostInput],
) -> str:
    """Follow single-owner EMBED_ONE/EMBED_MANY ownership edges to find a table's root collection."""
    parent_of: dict[str, str] = {}
    for rid, act in actions.items():
        if act in ("EMBED_ONE", "EMBED_MANY") and rid in rel_map:
            parent_of[_norm(rel_map[rid].child_table)] = _norm(rel_map[rid].parent_table)
    cur = _norm(table)
    seen: set[str] = set()
    while cur in parent_of and cur not in seen:
        seen.add(cur)
        cur = parent_of[cur]
    return cur


def deduplicate_workload_by_query_template(
    inputs: list[RelationshipCostInput],
) -> dict[str, Any]:
    """Synthesize conservative edge-summary table counts (retained for legacy callers ONLY)."""
    parent_reads: dict[str, int] = defaultdict(int)
    child_reads: dict[str, int] = defaultdict(int)
    table_updates: dict[str, int] = defaultdict(int)
    table_inserts: dict[str, int] = defaultdict(int)
    table_deletes: dict[str, int] = defaultdict(int)
    table_fk_updates: dict[str, int] = defaultdict(int)
    for inp in inputs:
        pt, ct = _norm(inp.parent_table), _norm(inp.child_table)
        parent_reads[pt] = max(parent_reads[pt], inp.parent_only_read_ops)
        child_reads[ct] = max(child_reads[ct], inp.child_only_read_ops)
        table_updates[pt] = max(table_updates[pt], inp.parent_update_ops)
        table_updates[ct] = max(table_updates[ct], inp.child_update_ops)
        table_inserts[ct] = max(table_inserts[ct], inp.child_insert_ops)
        table_deletes[ct] = max(table_deletes[ct], inp.child_delete_ops)
        table_fk_updates[ct] = max(table_fk_updates[ct], inp.fk_column_update_ops)
    all_t = sorted(set(parent_reads) | set(child_reads) | set(table_updates) | set(table_inserts) | set(table_deletes))
    single = {t: max(parent_reads.get(t, 0), child_reads.get(t, 0)) for t in all_t}
    return {
        "single_table_reads": single,
        "table_updates": dict(table_updates),
        "table_inserts": dict(table_inserts),
        "table_deletes": dict(table_deletes),
        "table_fk_updates": dict(table_fk_updates),
        "deduplicated_read_count": sum(single.values()) + sum(i.direct_join_ops for i in inputs),
        "deduplicated_write_count": sum(table_updates.values()) + sum(table_inserts.values()) + sum(table_deletes.values()),
    }


def synthesize_template_events_from_inputs(
    inputs: list[RelationshipCostInput],
) -> list[TemplateAccessEvent]:
    """Build conservative synthetic TemplateAccessEvent objects ONLY when real templates are absent."""
    if not inputs:
        return []
    ds, wl = inputs[0].dataset, inputs[0].workload_tag
    events: list[TemplateAccessEvent] = []
    seen_single_read: set[str] = set()
    seen_upd: set[str] = set()
    seen_ins: set[str] = set()
    seen_del: set[str] = set()

    for inp in inputs:
        pt, ct = _norm(inp.parent_table), _norm(inp.child_table)
        if inp.direct_join_ops > 0:
            events.append(TemplateAccessEvent(
                dataset=ds, workload_tag=wl,
                template_fingerprint=f"synth_join_{inp.relationship_id}",
                statement_type="SELECT", exec_count=inp.direct_join_ops,
                table_occurrences=[(pt, pt), (ct, ct)],
                traversals=[{
                    "relationship_id": inp.relationship_id,
                    "parent_table": pt, "child_table": ct,
                    "parent_alias": pt, "child_alias": ct,
                    "join_type": "JOIN",
                }],
            ))
        for tbl, cnt in ((pt, inp.parent_only_read_ops), (ct, inp.child_only_read_ops)):
            if cnt > 0 and tbl not in seen_single_read:
                seen_single_read.add(tbl)
                events.append(TemplateAccessEvent(
                    dataset=ds, workload_tag=wl, template_fingerprint=f"synth_read_{tbl}",
                    statement_type="SELECT", exec_count=cnt, table_occurrences=[(tbl, tbl)],
                ))
        if inp.parent_update_ops > 0 and pt not in seen_upd:
            seen_upd.add(pt)
            events.append(TemplateAccessEvent(
                dataset=ds, workload_tag=wl, template_fingerprint=f"synth_upd_{pt}",
                statement_type="UPDATE", exec_count=inp.parent_update_ops, write_target_table=pt,
            ))
        if inp.child_update_ops > 0 and ct not in seen_upd:
            seen_upd.add(ct)
            events.append(TemplateAccessEvent(
                dataset=ds, workload_tag=wl, template_fingerprint=f"synth_upd_{ct}",
                statement_type="UPDATE", exec_count=inp.child_update_ops, write_target_table=ct,
                updated_columns=sorted(k.split(".")[-1].lower() for k in inp.updated_column_freqs),
            ))
        if inp.child_insert_ops > 0 and ct not in seen_ins:
            seen_ins.add(ct)
            events.append(TemplateAccessEvent(
                dataset=ds, workload_tag=wl, template_fingerprint=f"synth_ins_{ct}",
                statement_type="INSERT", exec_count=inp.child_insert_ops, write_target_table=ct,
            ))
        if inp.child_delete_ops > 0 and ct not in seen_del:
            seen_del.add(ct)
            events.append(TemplateAccessEvent(
                dataset=ds, workload_tag=wl, template_fingerprint=f"synth_del_{ct}",
                statement_type="DELETE", exec_count=inp.child_delete_ops, write_target_table=ct,
            ))
        if inp.fk_column_update_ops > 0:
            events.append(TemplateAccessEvent(
                dataset=ds, workload_tag=wl, template_fingerprint=f"synth_fkupd_{inp.relationship_id}",
                statement_type="UPDATE", exec_count=inp.fk_column_update_ops,
                write_target_table=ct, updated_columns=[c.lower() for c in inp.fk_columns],
            ))
    return events


def compute_template_access_summary(
    template_events: list[TemplateAccessEvent],
    actions: dict[str, SchemaAction],
    inputs: list[RelationshipCostInput],
    coeffs: CostCoefficients,
    root_doc_kb: dict[str, float],
) -> dict[str, Any]:
    """Compute exact template-level physical read & write costs + logical access counts.

    - Sums every distinct SELECT template (never max-collapses disjoint templates).
    - Merges `(table, alias)` occurrences bridged by EMBED_ONE/EMBED_MANY/DUPLICATED_EMBEDDING
      within one query so shared root documents incur ONE root read, while preserving
      separate aliases (e.g., `sa` vs `sta` or self-joins `e` vs `m`) and distinct FK traversals.
    - Sums separate INSERT, UPDATE, and DELETE write templates; accounts for normalized root
      writes, single-embedded parent updates, duplicated-copy maintenance ONLY when updated
      columns overlap duplicated fields, and old-parent + new-parent updates on FK reassignment.
    """
    rel_map = {i.relationship_id: i for i in inputs}
    emb_child_upd_c = (
        coeffs.write_emb_child_update_fallback_ms
        if not coeffs.write_emb_child_update_reliable
        else coeffs.write_emb_child_update_base_ms
    )

    single_emb_parent_of: dict[str, str] = {}
    dup_edges_by_child: dict[str, list[RelationshipCostInput]] = defaultdict(list)
    dup_edges_by_parent: dict[str, list[RelationshipCostInput]] = defaultdict(list)
    rels_by_child: dict[str, list[RelationshipCostInput]] = defaultdict(list)

    for inp in inputs:
        act = actions.get(inp.relationship_id, "REFERENCE")
        pt, ct = _norm(inp.parent_table), _norm(inp.child_table)
        rels_by_child[ct].append(inp)
        if act in ("EMBED_ONE", "EMBED_MANY"):
            single_emb_parent_of[ct] = pt
        elif act == "DUPLICATED_EMBEDDING":
            dup_edges_by_child[ct].append(inp)
            dup_edges_by_parent[pt].append(inp)

    raw_read_ms = 0.0
    raw_write_ms = 0.0
    logical_root_accesses = 0
    lookup_traversals = 0
    logical_writes = 0
    dup_sync_ops = 0
    fk_reassignment_ops = 0

    for ev in template_events:
        freq = int(ev.exec_count)
        if freq <= 0:
            continue
        stmt = ev.statement_type.upper()

        if stmt == "SELECT":
            # Build (table, alias) occurrence nodes preserving distinct aliases!
            nodes: list[tuple[str, str]] = []
            for tbl, al in ev.table_occurrences:
                nd = (_norm(tbl), _norm(al or tbl))
                if nd not in nodes:
                    nodes.append(nd)
            for tr in ev.traversals:
                pn = (_norm(tr.get("parent_table", "")), _norm(tr.get("parent_alias") or tr.get("parent_table", "")))
                cn = (_norm(tr.get("child_table", "")), _norm(tr.get("child_alias") or tr.get("child_table", "")))
                if pn[0] and pn not in nodes:
                    nodes.append(pn)
                if cn[0] and cn not in nodes:
                    nodes.append(cn)

            if not nodes:
                continue

            parent_uf: dict[tuple[str, str], tuple[str, str]] = {n: n for n in nodes}

            for tr in ev.traversals:
                rid = tr["relationship_id"]
                act = actions.get(rid, "REFERENCE")
                pn = (_norm(tr.get("parent_table", "")), _norm(tr.get("parent_alias") or tr.get("parent_table", "")))
                cn = (_norm(tr.get("child_table", "")), _norm(tr.get("child_alias") or tr.get("child_table", "")))
                if act in ("EMBED_ONE", "EMBED_MANY", "DUPLICATED_EMBEDDING"):
                    if pn in parent_uf and cn in parent_uf:
                        _uf_union_parent_child(parent_uf, pn, cn)
                else:
                    # Separate referenced/junction traversal -> explicit lookup cost per traversal occurrence
                    rel_i = rel_map.get(rid)
                    fo = rel_i.mean_fanout if rel_i is not None else 1.0
                    raw_read_ms += freq * (coeffs.read_lookup_base_ms + coeffs.read_lookup_per_child_ms * fo)
                    lookup_traversals += freq

            # Group into physical connected root components
            comps: list[tuple[str, str]] = []
            seen_roots: set[tuple[str, str]] = set()
            for nd in nodes:
                r = _uf_find(parent_uf, nd)
                if r not in seen_roots:
                    seen_roots.add(r)
                    comps.append(r)

            logical_root_accesses += freq * len(comps)
            for comp_tbl, _ in comps:
                phys_root = resolve_root_collection_for_table(comp_tbl, actions, rel_map)
                dkb = root_doc_kb.get(phys_root, 0.25)
                raw_read_ms += freq * (coeffs.read_embedded_base_ms + coeffs.read_embedded_per_kb_ms * dkb)

        elif stmt in ("INSERT", "UPDATE", "DELETE"):
            tgt = _norm(ev.write_target_table)
            if not tgt:
                continue
            logical_writes += freq
            is_single_emb = tgt in single_emb_parent_of
            dup_parents_for_tgt = dup_edges_by_child.get(tgt, [])
            dup_children_of_tgt = dup_edges_by_parent.get(tgt, [])
            upd_cols = {c.split(".")[-1].lower() for c in ev.updated_columns}

            if stmt in ("INSERT", "DELETE"):
                if is_single_emb:
                    raw_write_ms += freq * coeffs.write_emb_ins_del_ms
                else:
                    raw_write_ms += freq * coeffs.write_ref_ins_del_ms
                    # One embedded-array push/pull per distinct parent collection holding duplicated copies
                    distinct_dup_roots = {_norm(r.parent_table) for r in dup_parents_for_tgt}
                    if distinct_dup_roots:
                        raw_write_ms += freq * len(distinct_dup_roots) * coeffs.write_emb_ins_del_ms
                        dup_sync_ops += freq * len(distinct_dup_roots)

            else:  # UPDATE
                reassigned_edges = [
                    r for r in rels_by_child.get(tgt, [])
                    if {fk.lower() for fk in r.fk_columns} & upd_cols
                ]
                if reassigned_edges:
                    fk_reassignment_ops += freq

                # Root document update (when tgt is its own root collection)
                if not is_single_emb:
                    raw_write_ms += freq * coeffs.write_single_ref_update_ms
                else:
                    # Child is single-embedded: charge embedded update (unless purely FK reassignment moves it)
                    if not reassigned_edges or (upd_cols - {fk.lower() for r in reassigned_edges for fk in r.fk_columns}):
                        raw_write_ms += freq * emb_child_upd_c

                # FK reassignment across embedded/duplicated edges mutates BOTH old parent & new parent!
                for r in reassigned_edges:
                    act = actions.get(r.relationship_id, "REFERENCE")
                    if act in ("EMBED_ONE", "EMBED_MANY", "DUPLICATED_EMBEDDING"):
                        raw_write_ms += freq * (2.0 * coeffs.write_emb_ins_del_ms)
                        if act == "DUPLICATED_EMBEDDING":
                            dup_sync_ops += freq

                # Duplicate-copy maintenance when tgt is child in DUPLICATED_EMBEDDING (child rows copied into parent)
                reassigned_rids = {r.relationship_id for r in reassigned_edges}
                for r in dup_parents_for_tgt:
                    if r.relationship_id in reassigned_rids:
                        continue  # Already billed old+new parent array move above
                    spec_cols = ev.duplicated_fields_by_rel.get(r.relationship_id)
                    if spec_cols is not None and upd_cols:
                        norm_spec = {c.split(".")[-1].lower() for c in spec_cols}
                        if not (upd_cols & norm_spec):
                            continue  # Updated column is NOT duplicated -> zero extra sync!
                    raw_write_ms += freq * emb_child_upd_c
                    dup_sync_ops += freq

                # Optional parent-side duplicated-column sync (ONLY when schema explicitly lists parent fields in dup map)
                for r in dup_children_of_tgt:
                    if r.relationship_id not in ev.duplicated_fields_by_rel:
                        continue
                    norm_p_dups = {
                        c.lower() for c in ev.duplicated_fields_by_rel[r.relationship_id]
                        if "." not in c or c.split(".")[0].lower() == tgt
                    }
                    # Strip optional table prefix before comparing with upd_cols
                    bare_p_dups = {c.split(".")[-1].lower() for c in norm_p_dups}
                    if upd_cols and not (upd_cols & bare_p_dups):
                        continue
                    raw_write_ms += freq * (
                        coeffs.write_dup_update_base_ms + coeffs.write_dup_update_per_copy_ms * r.mean_fanout
                    )
                    dup_sync_ops += freq

    return {
        "raw_read_ms": round(raw_read_ms, 6),
        "raw_write_ms": round(raw_write_ms, 6),
        "logical_root_accesses": logical_root_accesses,
        "lookup_traversals": lookup_traversals,
        "logical_writes": logical_writes,
        "dup_sync_ops": dup_sync_ops,
        "fk_reassignment_ops": fk_reassignment_ops,
    }


def aggregate_template_level_access(
    template_events: list[dict[str, Any]],
    actions: dict[str, SchemaAction],
    rel_map: dict[str, RelationshipCostInput],
) -> dict[str, Any]:
    """Legacy dict-event helper retained for Phase 5 initial QA unit compatibility."""
    total_root_reads = 0
    total_lookup_ops = 0
    total_logical_writes = 0
    total_dup_sync_writes = 0
    total_nondup_writes = 0

    for ev in template_events:
        freq = int(ev["exec_count"])
        stmt = str(ev["statement_type"]).upper()
        if stmt == "SELECT":
            roots_touched: set[str] = set()
            for tbl in ev.get("tables", []):
                roots_touched.add(resolve_root_collection_for_table(tbl, actions, rel_map))
            total_root_reads += freq * len(roots_touched)
            for rid in ev.get("traversals", []):
                if actions.get(rid, "REFERENCE") in ("REFERENCE", "ASSOCIATION_COLLECTION"):
                    total_lookup_ops += freq
        elif stmt in ("INSERT", "UPDATE", "DELETE"):
            total_logical_writes += freq
            tgt_tbl = str(ev.get("target_table", "")).lower()
            upd_cols = {c.lower() for c in ev.get("updated_columns", [])}
            if stmt == "UPDATE":
                dup_affected = False
                for rid, act in actions.items():
                    if act != "DUPLICATED_EMBEDDING" or rid not in rel_map:
                        continue
                    rel_i = rel_map[rid]
                    if rel_i.parent_table.lower() == tgt_tbl:
                        dup_cols_set = {c.lower() for c in ev.get("duplicated_parent_columns", {}).get(rid, [])}
                        if dup_cols_set:
                            if upd_cols & dup_cols_set:
                                dup_affected = True
                        else:
                            dup_affected = True
                if dup_affected:
                    total_dup_sync_writes += freq
                else:
                    total_nondup_writes += freq

    return {
        "total_root_reads": total_root_reads,
        "total_lookup_ops": total_lookup_ops,
        "total_logical_writes": total_logical_writes,
        "total_dup_sync_writes": total_dup_sync_writes,
        "total_nondup_writes": total_nondup_writes,
    }
