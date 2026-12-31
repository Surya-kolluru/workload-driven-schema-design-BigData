"""Manually authored MongoDB 8 (MQL) query and mutation library for B1, B2, B4, and B5.

Strict research guarantee: ZERO automatic SQL-to-MQL translation. Every `find`,
aggregation pipeline, and multi-step write handler in `queries/mql/` is hand-written
for the target MongoDB 8 collections, embedded arrays, duplicated copies, and `R1`
bidirectional reference arrays.
"""
from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any, Literal

from bson import Decimal128

from schema_mig.schema.models import SchemaMappingPlan


@dataclass(frozen=True)
class MqlQuerySpec:
    template_id: str
    collection: str
    mode: Literal["find", "aggregate"]
    access_path_type: str
    access_path_detail: str
    pipeline: list[dict[str, Any]] = field(default_factory=list)
    find_filter: dict[str, Any] = field(default_factory=dict)
    find_projection: dict[str, Any] | None = None
    find_sort: list[tuple[str, int]] | None = None
    find_limit: int | None = None
    output_columns: list[str] = field(default_factory=list)
    collation: dict[str, Any] | None = None


def parse_utc_dt(value: Any) -> datetime:
    if isinstance(value, datetime):
        return value if value.tzinfo is not None else value.replace(tzinfo=UTC)
    s = str(value).strip()
    if len(s) == 10:
        return datetime.strptime(s, "%Y-%m-%d").replace(tzinfo=UTC)
    s = s.removesuffix("Z")
    return datetime.fromisoformat(s).replace(tzinfo=UTC)


def parse_dec128(value: Any, *, scale: int | None = None) -> Decimal128:
    if isinstance(value, Decimal128) and scale is None:
        return value
    d = value.to_decimal() if isinstance(value, Decimal128) else Decimal(str(value))
    if scale is not None:
        q = Decimal(1).scaleb(-scale)
        d = d.quantize(q)
    return Decimal128(str(d))


def mql_round_half_up(expr: Any, places: int = 6) -> dict[str, Any]:
    """Pure MQL Decimal128 ROUND_HALF_UP matching MySQL 8.4 AVG(DECIMAL) rounding semantics."""
    scale = Decimal128(str(10 ** places))
    half = Decimal128("0.5")
    scaled = {"$multiply": [expr, scale]}
    return {
        "$cond": [
            {"$gte": [expr, Decimal128("0")]},
            {"$divide": [{"$trunc": [{"$add": [scaled, half]}, 0]}, scale]},
            {"$divide": [{"$trunc": [{"$subtract": [scaled, half]}, 0]}, scale]},
        ]
    }


def init_collection_embedded_arrays(doc: dict[str, Any], collection_name: str, plan: SchemaMappingPlan) -> None:
    """Initialize required empty arrays for embedded children & R1 peer arrays matching strict $jsonSchema."""
    cname_l = collection_name.lower()
    for col in plan.collections:
        if col.collection_name.lower() == cname_l:
            for ep in col.embedded_paths:
                arr_name = ep.split(".")[-1].removesuffix("[]")
                doc.setdefault(arr_name, [])
    for rr in plan.relationships:
        if rr.mapping_type == "BIDIRECTIONAL_REFERENCE_ARRAY" and rr.parent_table.lower() == cname_l:
            arr_name = rr.target_field_path.split(".")[-1].removesuffix("[]")
            doc.setdefault(arr_name, [])


def plan_edge_map(plan: SchemaMappingPlan) -> dict[tuple[str, str], list[dict[str, Any]]]:
    """Index relationships by `(child_table_lower, parent_table_lower)` for access-path dispatch."""
    out: dict[tuple[str, str], list[dict[str, Any]]] = {}
    for r in plan.relationships:
        key = (r.child_table.lower(), r.parent_table.lower())
        out.setdefault(key, []).append({
            "mapping_type": r.mapping_type,
            "target_field_path": r.target_field_path,
            "fk_columns": list(r.fk_columns),
            "referenced_columns": list(r.referenced_columns),
        })
    return out


def has_embedded_edge(edges: dict[tuple[str, str], list[dict[str, Any]]], child: str, parent: str) -> str | None:
    """Return array field name if `(child -> parent)` is embedded via EMBED_MANY or DUPLICATED_EMBEDDING."""
    for item in edges.get((child.lower(), parent.lower()), []):
        if item["mapping_type"] in ("EMBED_MANY", "DUPLICATED_EMBEDDING"):
            return str(item["target_field_path"]).split(".")[-1].removesuffix("[]")
    return None


def has_r1_ref_array(edges: dict[tuple[str, str], list[dict[str, Any]]], child: str, parent: str) -> str | None:
    """Return peer reference array field name on `parent` if mapped via BIDIRECTIONAL_REFERENCE_ARRAY."""
    for item in edges.get((child.lower(), parent.lower()), []):
        if item["mapping_type"] == "BIDIRECTIONAL_REFERENCE_ARRAY":
            return str(item["target_field_path"]).split(".")[-1].removesuffix("[]")
    return None


def file_sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def dispatch_read_query(
    dataset_family: str,
    template_id: str,
    params: dict[str, Any],
    plan: SchemaMappingPlan,
) -> MqlQuerySpec:
    """Dispatch to the hand-written family read implementation using verified frozen plan access paths."""
    if dataset_family == "northwind":
        from queries.mql.northwind.reads import build_northwind_read_query
        return build_northwind_read_query(template_id, params, plan)
    if dataset_family == "sakila":
        from queries.mql.sakila.reads import build_sakila_read_query
        return build_sakila_read_query(template_id, params, plan)
    if dataset_family == "tpch":
        from queries.mql.tpch.reads import build_tpch_read_query
        return build_tpch_read_query(template_id, params, plan)
    raise ValueError(f"Unsupported dataset family: {dataset_family}")


def execute_write_operation(
    dataset_family: str,
    template_id: str,
    params: dict[str, Any],
    db: Any,
    plan: SchemaMappingPlan,
    *,
    deterministic_now_utc: datetime | None = None,
    assigned_auto_id: int | None = None,
) -> dict[str, Any]:
    """Dispatch to the hand-written family mutation implementation on an experimental MongoDB target."""
    if dataset_family == "northwind":
        from queries.mql.northwind.writes import apply_northwind_write
        return apply_northwind_write(
            template_id, params, db, plan,
            deterministic_now_utc=deterministic_now_utc,
            assigned_auto_id=assigned_auto_id,
        )
    if dataset_family == "sakila":
        from queries.mql.sakila.writes import apply_sakila_write
        return apply_sakila_write(
            template_id, params, db, plan,
            deterministic_now_utc=deterministic_now_utc,
            assigned_auto_id=assigned_auto_id,
        )
    if dataset_family == "tpch":
        from queries.mql.tpch.writes import apply_tpch_write
        return apply_tpch_write(
            template_id, params, db, plan,
            deterministic_now_utc=deterministic_now_utc,
            assigned_auto_id=assigned_auto_id,
        )
    raise ValueError(f"Unsupported dataset family: {dataset_family}")
