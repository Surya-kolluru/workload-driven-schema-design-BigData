"""Uniform cross-strategy MongoDB 8 index policy, limitation validator & provisioner (Phase 6 — Section 18)."""
from __future__ import annotations

from typing import Any

from pymongo.database import Database
from pymongo.errors import OperationFailure

from schema_mig.schema.models import SchemaMappingPlan

INDEX_POLICY_ID = "UNIFORM_STRUCTURAL_AND_FK_POLICY_V1"


def _norm(s: str) -> str:
    return s.strip("`").lower()


def validate_index_spec(
    keys: list[tuple[str, int | str]],
    *,
    array_fields: set[str],
) -> tuple[bool, str | None]:
    """Validate MongoDB index limitations before creation (reject empty keys or parallel arrays)."""
    if not keys:
        return False, "EMPTY_INDEX_KEYS"
    array_prefixes_hit: set[str] = set()
    for field_path, _ in keys:
        for arr in array_fields:
            if field_path == arr or field_path.startswith(f"{arr}."):
                array_prefixes_hit.add(arr)
    if len(array_prefixes_hit) > 1:
        return False, f"UNSUPPORTED_MULTIKEY_PARALLEL_ARRAYS:{sorted(array_prefixes_hit)}"
    return True, None


def _add_index_spec(
    col_name: str,
    keys: list[tuple[str, int | str]],
    unique: bool,
    sparse: bool,
    tier: str,
    name: str,
    *,
    arr_fields: set[str],
    seen_sig: set[tuple[tuple[tuple[str, int | str], ...], bool]],
    col_specs: list[dict[str, Any]],
    diagnostics: list[dict[str, Any]],
    note: str = "",
) -> None:
    sig = (tuple(keys), bool(unique))
    if sig in seen_sig:
        diagnostics.append({"collection": col_name, "index": name, "status": "DEDUPLICATED_EQUIVALENT_KEYS", "keys": keys})
        return
    ok, reason = validate_index_spec(keys, array_fields=arr_fields)
    if not ok:
        diagnostics.append({"collection": col_name, "index": name, "status": "UNSUPPORTED_LIMITATION", "reason": reason, "keys": keys})
        return
    seen_sig.add(sig)
    caveat = note
    if any(k[0] == "location" for k in keys):
        caveat = "SQL SPATIAL index stored as opaque WKB envelope B-tree; 2dsphere spatial queries deferred."
    elif name == "idx_title_description":
        caveat = "SQL FULLTEXT index represented as composite ascending B-tree; SQL fulltext search semantics deferred."
    col_specs.append({
        "name": name,
        "keys": [list(k) for k in keys],
        "unique": bool(unique),
        "sparse": bool(sparse),
        "tier": tier,
        "note": caveat,
    })


def build_uniform_index_specs(
    plan: SchemaMappingPlan,
    catalog: dict[str, Any],
) -> tuple[dict[str, list[dict[str, Any]]], list[dict[str, Any]]]:
    """Build deterministic, fair cross-strategy index specifications for B1-B5 without held-out data."""
    _ = catalog
    col_map = {_norm(c.collection_name): c for c in plan.collections}
    specs_by_col: dict[str, list[dict[str, Any]]] = {}
    diagnostics: list[dict[str, Any]] = []

    for col_name, col in sorted(col_map.items()):
        arr_fields = {
            ep.split(".")[-1].removesuffix("[]")
            for ep in col.embedded_paths
            if ep.endswith("[]")
        }
        seen_sig: set[tuple[tuple[tuple[str, int | str], ...], bool]] = set()
        col_specs: list[dict[str, Any]] = []
        kw: dict[str, Any] = {
            "arr_fields": arr_fields,
            "seen_sig": seen_sig,
            "col_specs": col_specs,
            "diagnostics": diagnostics,
        }

        for ix in col.indexes:
            _add_index_spec(col_name, [(k[0], int(k[1])) for k in ix.keys], ix.unique, ix.sparse, "REQUIRED_STRUCTURAL", ix.name, **kw)

        for rr in sorted(plan.relationships, key=lambda r: r.relationship_id):
            if _norm(rr.child_table) == col_name and rr.mapping_type in (
                "REFERENCE",
                "ASSOCIATION_COLLECTION",
                "DUPLICATED_EMBEDDING",
            ):
                fk_keys: list[tuple[str, int | str]] = [(c, 1) for c in rr.fk_columns]
                fk_name = f"ix_fk_{col_name.replace(' ', '_')}_{'_'.join(rr.fk_columns)}"
                _add_index_spec(col_name, fk_keys, False, False, "REQUIRED_FK_STRUCTURAL", fk_name, **kw)
                rk = f"__ref_{'_'.join(rr.fk_columns)}"
                _add_index_spec(col_name, [(rk, 1)], False, True, "REQUIRED_FK_STRUCTURAL", f"ix_ref_{col_name.replace(' ', '_')}_{'_'.join(rr.fk_columns)}", **kw)

        for arr_f in sorted(arr_fields):
            _add_index_spec(col_name, [(f"{arr_f}._id", 1)], False, False, "OPTIONAL_STRUCTURAL_SUPPORT", f"ix_emb_{arr_f}_id", **kw)
        for rr in sorted(plan.relationships, key=lambda r: r.relationship_id):
            if rr.mapping_type == "BIDIRECTIONAL_REFERENCE_ARRAY" and _norm(rr.parent_table) == col_name:
                r1f = rr.target_field_path.split(".")[-1].removesuffix("[]")
                _add_index_spec(col_name, [(r1f, 1)], False, False, "REQUIRED_FK_STRUCTURAL", f"ix_r1_{r1f}", **kw)

        specs_by_col[col_name] = col_specs
    return specs_by_col, diagnostics


def provision_indexes_for_database(
    db: Database[dict[str, Any]],
    plan: SchemaMappingPlan,
    catalog: dict[str, Any],
) -> tuple[dict[str, list[dict[str, Any]]], list[dict[str, Any]]]:
    """Create all uniform indexes on MongoDB target and read back actual `listIndexes()`."""
    specs_by_col, diagnostics = build_uniform_index_specs(plan, catalog)
    actual_by_col: dict[str, list[dict[str, Any]]] = {}

    for col_name, specs in sorted(specs_by_col.items()):
        col = db[col_name]
        for sp in specs:
            keys_arg = [(k[0], k[1]) for k in sp["keys"]]
            try:
                col.create_index(keys_arg, name=sp["name"], unique=sp["unique"], sparse=sp["sparse"])
            except OperationFailure as exc:
                diagnostics.append({
                    "collection": col_name,
                    "index": sp["name"],
                    "status": "SERVER_INDEX_ERROR",
                    "error_code": exc.code,
                    "error": str(exc),
                })
                raise

        listed: list[dict[str, Any]] = []
        for idx_doc in col.list_indexes():
            listed.append({
                "name": idx_doc["name"],
                "key": dict(idx_doc["key"]),
                "unique": bool(idx_doc.get("unique", False)),
                "sparse": bool(idx_doc.get("sparse", False)),
            })
        actual_by_col[col_name] = listed

    return actual_by_col, diagnostics
