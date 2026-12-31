"""Duplicate representation consistency verification & isolated app-layer mutation primitives (Phase 6 — Section 19)."""
from __future__ import annotations

from typing import Any

from pymongo.database import Database


class ConsistencyError(ValueError):
    """Raised when duplicated embeddings or reference arrays violate expected consistency."""


def apply_update_duplicated_field(
    db: Database[dict[str, Any]],
    *,
    child_collection: str,
    child_id: dict[str, Any],
    parent_collection: str,
    parent_id: dict[str, Any],
    array_field: str,
    updates: dict[str, Any],
) -> dict[str, Any]:
    """Maintain BOTH normalized child doc AND duplicated embedded copy in parent array (app-layer).

    Note: Standalone MongoDB lacks multi-document ACID transactions across collections; callers must
    update root child first and embedded copy second, logging ops cleanly for write-cost modeling.
    """
    r1 = db[child_collection].update_one({"_id": child_id}, {"$set": updates})
    set_emb = {f"{array_field}.$[elem].{k}": v for k, v in updates.items()}
    r2 = db[parent_collection].update_one(
        {"_id": parent_id},
        {"$set": set_emb},
        array_filters=[{"elem._id": child_id}],
    )
    return {
        "op": "update_duplicated_field",
        "child_matched": r1.matched_count,
        "child_modified": r1.modified_count,
        "parent_matched": r2.matched_count,
        "parent_modified": r2.modified_count,
        "physical_writes_executed": 2,
        "atomic_multi_doc_tx": False,
    }


def apply_update_nonduplicated_field(
    db: Database[dict[str, Any]],
    *,
    target_collection: str,
    doc_id: dict[str, Any],
    updates: dict[str, Any],
) -> dict[str, Any]:
    """Update a non-duplicated scalar field on its root collection (1 physical write)."""
    r1 = db[target_collection].update_one({"_id": doc_id}, {"$set": updates})
    return {
        "op": "update_nonduplicated_field",
        "matched": r1.matched_count,
        "modified": r1.modified_count,
        "physical_writes_executed": 1,
    }


def apply_insert_child(
    db: Database[dict[str, Any]],
    *,
    parent_collection: str,
    parent_id: dict[str, Any],
    array_field: str,
    child_doc: dict[str, Any],
    child_root_collection: str | None = None,
) -> dict[str, Any]:
    """Insert child element into embedded array (plus optional root collection for DUPLICATED_EMBEDDING)."""
    writes = 0
    if child_root_collection is not None:
        db[child_root_collection].insert_one(child_doc)
        writes += 1
    r_p = db[parent_collection].update_one({"_id": parent_id}, {"$push": {array_field: child_doc}})
    writes += 1
    return {
        "op": "insert_child",
        "parent_modified": r_p.modified_count,
        "physical_writes_executed": writes,
        "duplicated_root_written": child_root_collection is not None,
    }


def apply_delete_child(
    db: Database[dict[str, Any]],
    *,
    parent_collection: str,
    parent_id: dict[str, Any],
    array_field: str,
    child_id: dict[str, Any],
    child_root_collection: str | None = None,
) -> dict[str, Any]:
    """Remove child element from embedded array (plus optional root collection for DUPLICATED_EMBEDDING)."""
    writes = 0
    if child_root_collection is not None:
        db[child_root_collection].delete_one({"_id": child_id})
        writes += 1
    r_p = db[parent_collection].update_one({"_id": parent_id}, {"$pull": {array_field: {"_id": child_id}}})
    writes += 1
    return {
        "op": "delete_child",
        "parent_modified": r_p.modified_count,
        "physical_writes_executed": writes,
    }


def apply_fk_reassignment(
    db: Database[dict[str, Any]],
    *,
    parent_collection: str,
    old_parent_id: dict[str, Any],
    new_parent_id: dict[str, Any],
    array_field: str,
    child_doc: dict[str, Any],
    child_root_collection: str | None = None,
    fk_updates: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Reassign FK across old parent ($pull) -> new parent ($push) [+ child root update if duplicated]."""
    writes = 0
    db[parent_collection].update_one({"_id": old_parent_id}, {"$pull": {array_field: {"_id": child_doc["_id"]}}})
    writes += 1
    db[parent_collection].update_one({"_id": new_parent_id}, {"$push": {array_field: child_doc}})
    writes += 1
    if child_root_collection is not None and fk_updates:
        db[child_root_collection].update_one({"_id": child_doc["_id"]}, {"$set": fk_updates})
        writes += 1
    return {
        "op": "fk_reassignment",
        "physical_writes_executed": writes,
        "atomic_multi_doc_tx": False,
    }


def apply_r1_ref_array_link(
    db: Database[dict[str, Any]],
    *,
    left_collection: str,
    left_id: dict[str, Any],
    left_array_field: str,
    right_pk_val: Any,
    right_collection: str,
    right_id: dict[str, Any],
    right_array_field: str,
    left_pk_val: Any,
) -> dict[str, Any]:
    """Add symmetric peer reference IDs on BOTH sides of a B1 BIDIRECTIONAL_REFERENCE_ARRAY."""
    db[left_collection].update_one({"_id": left_id}, {"$addToSet": {left_array_field: right_pk_val}})
    db[right_collection].update_one({"_id": right_id}, {"$addToSet": {right_array_field: left_pk_val}})
    return {
        "op": "r1_ref_array_link",
        "physical_writes_executed": 2,
        "atomic_multi_doc_tx": False,
    }
