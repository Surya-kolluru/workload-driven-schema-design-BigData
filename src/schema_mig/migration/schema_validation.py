"""MongoDB 8.0 strict `$jsonSchema` collection validator builder (Phase 6 — Section 14)."""
from __future__ import annotations

from typing import Any

from schema_mig.schema.models import CollectionSpec, SchemaMappingPlan


def _norm(s: str) -> str:
    return s.strip("`").lower()


def _sql_type_to_bson_json_types(sql_dtype: str, *, nullable: bool) -> list[str] | str:
    dt = sql_dtype.lower().strip()
    if dt in ("int", "smallint", "mediumint", "tinyint", "bigint", "year"):
        base: list[str] = ["int", "long"]
    elif dt == "decimal":
        base = ["decimal"]
    elif dt in ("double", "float"):
        base = ["double", "int", "long"]
    elif dt in ("varchar", "char", "text", "mediumtext", "longtext", "enum"):
        base = ["string"]
    elif dt == "set":
        base = ["array"]
    elif dt in ("blob", "tinyblob", "mediumblob", "longblob", "binary", "varbinary"):
        base = ["binData"]
    elif dt == "bit":
        base = ["binData", "int", "long"]
    elif dt == "date":
        base = ["object"]
    elif dt in ("datetime", "timestamp"):
        base = ["date", "object"]
    elif dt == "geometry":
        base = ["object"]
    else:
        base = ["string"]

    if nullable:
        return base + ["null"]
    return base[0] if len(base) == 1 else base


def _table_scalar_properties(
    tinfo: dict[str, Any],
    *,
    required_out: list[str] | None = None,
) -> dict[str, Any]:
    props: dict[str, Any] = {
        "_id": {
            "bsonType": "object",
            "required": ["t", "pk"],
            "properties": {"t": {"bsonType": "string"}},
        }
    }
    if required_out is not None and "_id" not in required_out:
        required_out.append("_id")
    for c in tinfo.get("columns", []):
        cn = c["name"]
        nullable = bool(c.get("is_nullable", False))
        props[cn] = {"bsonType": _sql_type_to_bson_json_types(c["data_type"], nullable=nullable)}
        if not nullable and required_out is not None and cn not in required_out:
            required_out.append(cn)
    return props


def build_collection_validator(
    plan: SchemaMappingPlan,
    col_spec: CollectionSpec,
    catalog: dict[str, Any],
) -> dict[str, Any]:
    """Generate deterministic MongoDB 8 `$jsonSchema` validator for a migrated root collection."""
    cat_tables = {_norm(k): v for k, v in catalog.get("tables", {}).items()}
    root_t = _norm(col_spec.root_table)
    root_tinfo = cat_tables[root_t]
    req_fields: list[str] = []
    props = _table_scalar_properties(root_tinfo, required_out=req_fields)

    # Explicit typed reference descriptors (__ref_<fk>)
    for rr in plan.relationships:
        if _norm(rr.child_table) == root_t and rr.mapping_type in ("REFERENCE", "ASSOCIATION_COLLECTION", "DUPLICATED_EMBEDDING"):
            rk = f"__ref_{'_'.join(rr.fk_columns)}"
            props[rk] = {"bsonType": ["object", "null"] if rr.is_nullable else "object"}
            if rk not in req_fields:
                req_fields.append(rk)

    # R1 bidirectional reference ID arrays
    r1_seen: set[str] = set()
    for rr in plan.relationships:
        if rr.mapping_type == "BIDIRECTIONAL_REFERENCE_ARRAY" and _norm(rr.parent_table) == root_t:
            fname = rr.target_field_path.split(".")[-1].removesuffix("[]")
            if fname not in r1_seen:
                r1_seen.add(fname)
                props[fname] = {"bsonType": "array"}
                if fname not in req_fields:
                    req_fields.append(fname)

    # Direct embedded / duplicated child arrays or single subdocs
    for rr in plan.relationships:
        if (
            _norm(rr.target_collection) == root_t
            and _norm(rr.parent_table) == root_t
            and rr.mapping_type in ("EMBED_ONE", "EMBED_MANY", "DUPLICATED_EMBEDDING")
        ):
            fname = rr.target_field_path.split(".")[-1].removesuffix("[]")
            ct_n = _norm(rr.child_table)
            c_req: list[str] = []
            c_props = _table_scalar_properties(cat_tables[ct_n], required_out=c_req)
            if rr.mapping_type == "EMBED_ONE":
                props[fname] = {
                    "bsonType": ["object", "null"],
                    "required": c_req,
                    "properties": c_props,
                }
            else:
                props[fname] = {
                    "bsonType": "array",
                    "items": {
                        "bsonType": "object",
                        "required": c_req,
                        "properties": c_props,
                    },
                }
            if fname not in req_fields:
                req_fields.append(fname)

    return {
        "validator": {
            "$jsonSchema": {
                "bsonType": "object",
                "required": req_fields,
                "properties": props,
            }
        },
        "validationLevel": "strict",
        "validationAction": "error",
    }
