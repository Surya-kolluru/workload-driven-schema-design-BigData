"""Deterministic candidate repair for BSON overflow, nesting depth & growth violations."""
from __future__ import annotations

from schema_mig.optimizer.models import RepairEvent, SchemaAction
from schema_mig.schema.graph import SchemaGraph


def _norm(s: str) -> str:
    return s.strip("`").lower()


def repair_actions_for_collection_violation(
    graph: SchemaGraph,
    actions: dict[str, SchemaAction],
    offending_collection: str,
    constraint_code: str,
    *,
    fanout_by_rel: dict[str, float] | None = None,
) -> tuple[dict[str, SchemaAction], RepairEvent | None]:
    """Convert the highest-fan-out embedding edge targeting `offending_collection` to REFERENCE."""
    target_n = _norm(offending_collection)
    fo = fanout_by_rel or {}
    emb_rels = [
        r for r in graph.relationships
        if _norm(r["parent_table"]) == target_n
        and actions.get(r["relationship_id"], "REFERENCE") in ("EMBED_ONE", "EMBED_MANY", "DUPLICATED_EMBEDDING")
    ]
    if not emb_rels:
        # Also look for any embedded edge anywhere in the schema as last resort
        emb_rels = [
            r for r in graph.relationships
            if actions.get(r["relationship_id"], "REFERENCE") in ("EMBED_ONE", "EMBED_MANY", "DUPLICATED_EMBEDDING")
        ]
    if not emb_rels:
        return dict(actions), None

    # Prefer repairing DUPLICATED_EMBEDDING or highest-fan-out edge deterministically
    def _rank(r: dict) -> tuple[int, float, str]:
        act = actions[r["relationship_id"]]
        dup_pri = 0 if act == "DUPLICATED_EMBEDDING" else 1
        return (dup_pri, -float(fo.get(r["relationship_id"], 0.0)), r["relationship_id"])

    chosen = min(emb_rels, key=_rank)
    rid = chosen["relationship_id"]
    orig_act = actions[rid]
    repaired = dict(actions)
    repaired[rid] = "ASSOCIATION_COLLECTION" if graph.is_junction(chosen["child_table"]) else "REFERENCE"
    ev = RepairEvent(
        relationship_id=rid,
        original_action=orig_act,
        repaired_action=repaired[rid],
        constraint_code=constraint_code,
        offending_collection=target_n,
        detail=f"Repaired {rid} from {orig_act} -> {repaired[rid]} due to {constraint_code} on '{target_n}'.",
    )
    return repaired, ev
