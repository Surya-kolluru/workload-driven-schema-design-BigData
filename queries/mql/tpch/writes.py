"""Manually authored MongoDB 8 mutation handlers for TPC-H-derived datasets (TPCH_W01-TPCH_W08)."""
from __future__ import annotations

from datetime import datetime
from typing import Any

from pymongo.database import Database

from queries.mql import (
    has_embedded_edge,
    init_collection_embedded_arrays,
    parse_dec128,
    plan_edge_map,
)
from schema_mig.bson_feasibility.type_mapping import sql_value_to_bson
from schema_mig.migration.consistency import (
    apply_delete_child,
    apply_insert_child,
    apply_update_nonduplicated_field,
)
from schema_mig.schema.models import SchemaMappingPlan


class TpchConstraintError(ValueError):
    """Raised when an application-layer FK RESTRICT or PK uniqueness check fails."""


def apply_tpch_write(
    template_id: str,
    params: dict[str, Any],
    db: Database[dict[str, Any]],
    plan: SchemaMappingPlan,
    *,
    deterministic_now_utc: datetime | None = None,
    assigned_auto_id: int | None = None,
) -> dict[str, Any]:
    _ = deterministic_now_utc, assigned_auto_id
    edges = plan_edge_map(plan)

    if template_id == "TPCH_W01":
        okey = int(params["o_orderkey"])
        ckey = int(params["c_custkey"])
        if not db["customer"].find_one({"c_custkey": ckey}, {"_id": 1}):
            raise TpchConstraintError(f"FK_MISSING_PARENT customer({ckey})")
        doc = {
            "_id": {"t": "orders", "pk": okey},
            "o_orderkey": okey,
            "o_custkey": ckey,
            "o_orderstatus": "O",
            "o_totalprice": parse_dec128(params["o_totalprice"], scale=2),
            "o_orderdate": sql_value_to_bson(params["o_orderdate"], "date"),
            "o_orderpriority": "3-MEDIUM",
            "o_clerk": "Clerk#000000001",
            "o_shippriority": 0,
            "o_comment": "synthetic workload order",
            "__ref_o_custkey": {"t": "customer", "pk": ckey},
        }
        init_collection_embedded_arrays(doc, "orders", plan)
        db["orders"].insert_one(doc)
        writes = 1
        arr = has_embedded_edge(edges, "orders", "customer")
        if arr:
            apply_insert_child(db, parent_collection="customer", parent_id={"t": "customer", "pk": ckey}, array_field=arr, child_doc=doc, child_root_collection=None)
            writes += 1
        return {"template_id": template_id, "logical_affected_rows": 1, "physical_writes_executed": writes, "affected_pk": okey}

    if template_id == "TPCH_W02":
        okey = int(params["o_orderkey"])
        pk = int(params["ps_partkey"])
        sk = int(params["ps_suppkey"])
        ln = int(params["l_linenumber"])
        if not db["orders"].find_one({"o_orderkey": okey}, {"_id": 1}):
            raise TpchConstraintError(f"FK_MISSING_PARENT orders({okey})")
        if not db["partsupp"].find_one({"ps_partkey": pk, "ps_suppkey": sk}, {"_id": 1}):
            raise TpchConstraintError(f"FK_MISSING_PARENT partsupp({pk},{sk})")
        doc = {
            "_id": {"t": "lineitem", "pk": [okey, ln]},
            "l_orderkey": okey,
            "l_partkey": pk,
            "l_suppkey": sk,
            "l_linenumber": ln,
            "l_quantity": parse_dec128(params["l_quantity"], scale=2),
            "l_extendedprice": parse_dec128(params["l_extendedprice"], scale=2),
            "l_discount": parse_dec128(params["l_discount"], scale=2),
            "l_tax": parse_dec128("0.05", scale=2),
            "l_returnflag": "N",
            "l_linestatus": "O",
            "l_shipdate": sql_value_to_bson(params["l_shipdate"], "date"),
            "l_commitdate": sql_value_to_bson(params["l_commitdate"], "date"),
            "l_receiptdate": sql_value_to_bson(params["l_receiptdate"], "date"),
            "l_shipinstruct": "DELIVER IN PERSON",
            "l_shipmode": "TRUCK",
            "l_comment": "synthetic lineitem",
            "__ref_l_orderkey": {"t": "orders", "pk": okey},
            "__ref_l_partkey_l_suppkey": {"t": "partsupp", "pk": [pk, sk]},
        }
        init_collection_embedded_arrays(doc, "lineitem", plan)
        db["lineitem"].insert_one(doc)
        writes = 1
        arr_o = has_embedded_edge(edges, "lineitem", "orders")
        if arr_o:
            apply_insert_child(db, parent_collection="orders", parent_id={"t": "orders", "pk": okey}, array_field=arr_o, child_doc=doc, child_root_collection=None)
            writes += 1
        arr_ps = has_embedded_edge(edges, "lineitem", "partsupp")
        if arr_ps:
            apply_insert_child(db, parent_collection="partsupp", parent_id={"t": "partsupp", "pk": [pk, sk]}, array_field=arr_ps, child_doc=doc, child_root_collection=None)
            writes += 1
        return {"template_id": template_id, "logical_affected_rows": 1, "physical_writes_executed": writes, "affected_pk": [okey, ln]}

    if template_id == "TPCH_W03":
        okey = int(params["o_orderkey"])
        existing = db["orders"].find_one({"o_orderkey": okey})
        if not existing:
            return {"template_id": template_id, "logical_affected_rows": 0, "physical_writes_executed": 0, "affected_pk": okey}
        upd = {"o_orderstatus": str(params["o_orderstatus"]), "o_totalprice": parse_dec128(params["o_totalprice"], scale=2)}
        res = apply_update_nonduplicated_field(db, target_collection="orders", doc_id=existing["_id"], updates=upd)
        writes = res["physical_writes_executed"]
        arr = has_embedded_edge(edges, "orders", "customer")
        if arr and existing.get("o_custkey") is not None:
            db["customer"].update_one(
                {"_id": {"t": "customer", "pk": existing["o_custkey"]}},
                {"$set": {f"{arr}.$[el].{k}": v for k, v in upd.items()}},
                array_filters=[{"el._id": existing["_id"]}],
            )
            writes += 1
        return {"template_id": template_id, "logical_affected_rows": res["modified"], "physical_writes_executed": writes, "affected_pk": okey}

    if template_id == "TPCH_W04":
        okey = int(params["l_orderkey"])
        ln = int(params["l_linenumber"])
        existing = db["lineitem"].find_one({"l_orderkey": okey, "l_linenumber": ln})
        if not existing:
            return {"template_id": template_id, "logical_affected_rows": 0, "physical_writes_executed": 0, "affected_pk": [okey, ln]}
        upd = {"l_quantity": parse_dec128(params["l_quantity"], scale=2), "l_returnflag": str(params["l_returnflag"])}
        res = apply_update_nonduplicated_field(db, target_collection="lineitem", doc_id=existing["_id"], updates=upd)
        writes = res["physical_writes_executed"]
        arr_o = has_embedded_edge(edges, "lineitem", "orders")
        if arr_o:
            db["orders"].update_one({"_id": {"t": "orders", "pk": okey}}, {"$set": {f"{arr_o}.$[el].{k}": v for k, v in upd.items()}}, array_filters=[{"el._id": existing["_id"]}])
            writes += 1
        arr_ps = has_embedded_edge(edges, "lineitem", "partsupp")
        if arr_ps:
            db["partsupp"].update_one(
                {"_id": {"t": "partsupp", "pk": [existing["l_partkey"], existing["l_suppkey"]]}},
                {"$set": {f"{arr_ps}.$[el].{k}": v for k, v in upd.items()}},
                array_filters=[{"el._id": existing["_id"]}],
            )
            writes += 1
        return {"template_id": template_id, "logical_affected_rows": res["modified"], "physical_writes_executed": writes, "affected_pk": [okey, ln]}

    if template_id == "TPCH_W05":
        pk = int(params["ps_partkey"])
        sk = int(params["ps_suppkey"])
        r = db["partsupp"].update_one(
            {"ps_partkey": pk, "ps_suppkey": sk},
            {"$set": {"ps_availqty": int(params["ps_availqty"]), "ps_supplycost": parse_dec128(params["ps_supplycost"], scale=2)}},
        )
        return {"template_id": template_id, "logical_affected_rows": r.modified_count, "physical_writes_executed": 1 if r.matched_count else 0, "affected_pk": [pk, sk]}

    if template_id == "TPCH_W06":
        ckey = int(params["c_custkey"])
        existing = db["customer"].find_one({"c_custkey": ckey})
        if not existing:
            return {"template_id": template_id, "logical_affected_rows": 0, "physical_writes_executed": 0, "affected_pk": ckey}
        upd = {"c_acctbal": parse_dec128(params["c_acctbal"], scale=2)}
        res = apply_update_nonduplicated_field(db, target_collection="customer", doc_id=existing["_id"], updates=upd)
        writes = res["physical_writes_executed"]
        arr_n = has_embedded_edge(edges, "customer", "nation")
        if arr_n and existing.get("c_nationkey") is not None:
            db["nation"].update_one(
                {"_id": {"t": "nation", "pk": existing["c_nationkey"]}},
                {"$set": {f"{arr_n}.$[el].c_acctbal": upd["c_acctbal"]}},
                array_filters=[{"el._id": existing["_id"]}],
            )
            writes += 1
        return {"template_id": template_id, "logical_affected_rows": res["modified"], "physical_writes_executed": writes, "affected_pk": ckey}

    if template_id == "TPCH_W07":
        okey = int(params["l_orderkey"])
        ln = int(params["l_linenumber"])
        existing = db["lineitem"].find_one({"l_orderkey": okey, "l_linenumber": ln})
        if not existing:
            return {"template_id": template_id, "logical_affected_rows": 0, "physical_writes_executed": 0, "affected_pk": [okey, ln]}
        r = db["lineitem"].delete_one({"_id": existing["_id"]})
        writes = r.deleted_count
        arr_o = has_embedded_edge(edges, "lineitem", "orders")
        if arr_o:
            apply_delete_child(db, parent_collection="orders", parent_id={"t": "orders", "pk": okey}, array_field=arr_o, child_id=existing["_id"], child_root_collection=None)
            writes += 1
        arr_ps = has_embedded_edge(edges, "lineitem", "partsupp")
        if arr_ps:
            apply_delete_child(db, parent_collection="partsupp", parent_id={"t": "partsupp", "pk": [existing["l_partkey"], existing["l_suppkey"]]}, array_field=arr_ps, child_id=existing["_id"], child_root_collection=None)
            writes += 1
        return {"template_id": template_id, "logical_affected_rows": r.deleted_count, "physical_writes_executed": writes, "affected_pk": [okey, ln]}

    if template_id == "TPCH_W08":
        okey = int(params["o_orderkey"])
        existing = db["orders"].find_one({"o_orderkey": okey})
        if not existing:
            return {"template_id": template_id, "logical_affected_rows": 0, "physical_writes_executed": 0, "affected_pk": okey}
        if db["lineitem"].find_one({"l_orderkey": okey}, {"_id": 1}):
            raise TpchConstraintError(f"FK_RESTRICT_CHILD_EXISTS lineitem(l_orderkey={okey})")
        r = db["orders"].delete_one({"_id": existing["_id"]})
        writes = r.deleted_count
        arr = has_embedded_edge(edges, "orders", "customer")
        if arr and existing.get("o_custkey") is not None:
            apply_delete_child(db, parent_collection="customer", parent_id={"t": "customer", "pk": existing["o_custkey"]}, array_field=arr, child_id=existing["_id"], child_root_collection=None)
            writes += 1
        return {"template_id": template_id, "logical_affected_rows": r.deleted_count, "physical_writes_executed": writes, "affected_pk": okey}

    raise KeyError(f"Unknown TPC-H write template: {template_id}")
