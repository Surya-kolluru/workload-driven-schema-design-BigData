"""Manually authored MongoDB 8 read queries for TPC-H-derived datasets (TPCH_R01-TPCH_R14)."""
from __future__ import annotations

from typing import Any

from bson import Decimal128

from queries.mql import (
    MqlQuerySpec,
    has_embedded_edge,
    mql_round_half_up,
    parse_dec128,
    plan_edge_map,
)
from schema_mig.schema.models import SchemaMappingPlan


def build_tpch_read_query(
    template_id: str,
    params: dict[str, Any],
    plan: SchemaMappingPlan,
) -> MqlQuerySpec:
    edges = plan_edge_map(plan)
    strat = plan.strategy_id

    if template_id == "TPCH_R01":
        return MqlQuerySpec(
            template_id=template_id,
            collection="customer",
            mode="find",
            access_path_type="ROOT_POINT_FIND",
            access_path_detail="Point lookup on customer root collection",
            find_filter={"c_custkey": int(params["c_custkey"])},
            find_projection={"_id": 0, "c_custkey": 1, "c_name": 1, "c_mktsegment": 1, "c_acctbal": 1, "c_nationkey": 1},
            output_columns=["c_custkey", "c_name", "c_mktsegment", "c_acctbal", "c_nationkey"],
        )

    if template_id == "TPCH_R02":
        ckey = int(params["c_custkey"])
        emb_cust_ord = has_embedded_edge(edges, "orders", "customer")
        if emb_cust_ord:
            return MqlQuerySpec(
                template_id=template_id,
                collection="customer",
                mode="aggregate",
                access_path_type=f"{strat}_EMBEDDED_ACCESS",
                access_path_detail=f"Exploits customer.{emb_cust_ord}[] embedded orders (0 $lookup)",
                pipeline=[
                    {"$match": {"c_custkey": ckey}},
                    {"$unwind": f"${emb_cust_ord}"},
                    {"$sort": {f"{emb_cust_ord}.o_orderdate.__sql_date__": -1}},
                    {"$limit": 20},
                    {"$project": {
                        "_id": 0,
                        "c_custkey": "$c_custkey",
                        "c_name": "$c_name",
                        "o_orderkey": f"${emb_cust_ord}.o_orderkey",
                        "o_orderdate": f"${emb_cust_ord}.o_orderdate",
                        "o_orderstatus": f"${emb_cust_ord}.o_orderstatus",
                        "o_totalprice": f"${emb_cust_ord}.o_totalprice",
                    }},
                ],
                output_columns=["c_custkey", "c_name", "o_orderkey", "o_orderdate", "o_orderstatus", "o_totalprice"],
            )
        return MqlQuerySpec(
            template_id=template_id,
            collection="orders",
            mode="aggregate",
            access_path_type=f"{strat}_LOOKUP_ACCESS",
            access_path_detail="Normalized orders -> customer $lookup",
            pipeline=[
                {"$match": {"o_custkey": ckey}},
                {"$sort": {"o_orderdate.__sql_date__": -1}},
                {"$limit": 20},
                {"$lookup": {"from": "customer", "localField": "o_custkey", "foreignField": "c_custkey", "as": "cust"}},
                {"$unwind": "$cust"},
                {"$project": {
                    "_id": 0,
                    "c_custkey": "$cust.c_custkey",
                    "c_name": "$cust.c_name",
                    "o_orderkey": 1,
                    "o_orderdate": 1,
                    "o_orderstatus": 1,
                    "o_totalprice": 1,
                }},
            ],
            output_columns=["c_custkey", "c_name", "o_orderkey", "o_orderdate", "o_orderstatus", "o_totalprice"],
        )

    if template_id == "TPCH_R03":
        okey = int(params["o_orderkey"])
        emb_ord_li = has_embedded_edge(edges, "lineitem", "orders")
        if emb_ord_li:
            return MqlQuerySpec(
                template_id=template_id,
                collection="orders",
                mode="aggregate",
                access_path_type=f"{strat}_EMBEDDED_ACCESS",
                access_path_detail=f"Exploits orders.{emb_ord_li}[] embedded lineitems (0 $lookup)",
                pipeline=[
                    {"$match": {"o_orderkey": okey}},
                    {"$unwind": f"${emb_ord_li}"},
                    {"$sort": {f"{emb_ord_li}.l_linenumber": 1}},
                    {"$project": {
                        "_id": 0,
                        "o_orderkey": "$o_orderkey",
                        "o_orderdate": "$o_orderdate",
                        "l_linenumber": f"${emb_ord_li}.l_linenumber",
                        "l_partkey": f"${emb_ord_li}.l_partkey",
                        "l_suppkey": f"${emb_ord_li}.l_suppkey",
                        "l_quantity": f"${emb_ord_li}.l_quantity",
                        "l_extendedprice": f"${emb_ord_li}.l_extendedprice",
                        "l_discount": f"${emb_ord_li}.l_discount",
                    }},
                ],
                output_columns=["o_orderkey", "o_orderdate", "l_linenumber", "l_partkey", "l_suppkey", "l_quantity", "l_extendedprice", "l_discount"],
            )
        return MqlQuerySpec(
            template_id=template_id,
            collection="lineitem",
            mode="aggregate",
            access_path_type=f"{strat}_LOOKUP_ACCESS",
            access_path_detail="Normalized lineitem -> orders $lookup",
            pipeline=[
                {"$match": {"l_orderkey": okey}},
                {"$lookup": {"from": "orders", "localField": "l_orderkey", "foreignField": "o_orderkey", "as": "ord"}},
                {"$unwind": "$ord"},
                {"$sort": {"l_linenumber": 1}},
                {"$project": {
                    "_id": 0,
                    "o_orderkey": "$ord.o_orderkey",
                    "o_orderdate": "$ord.o_orderdate",
                    "l_linenumber": 1,
                    "l_partkey": 1,
                    "l_suppkey": 1,
                    "l_quantity": 1,
                    "l_extendedprice": 1,
                    "l_discount": 1,
                }},
            ],
            output_columns=["o_orderkey", "o_orderdate", "l_linenumber", "l_partkey", "l_suppkey", "l_quantity", "l_extendedprice", "l_discount"],
        )

    if template_id == "TPCH_R04":
        return MqlQuerySpec(
            template_id=template_id,
            collection="partsupp",
            mode="aggregate",
            access_path_type="ASSOCIATION_LOOKUP",
            access_path_detail="partsupp -> part & supplier $lookup",
            pipeline=[
                {"$match": {"ps_partkey": int(params["p_partkey"])}},
                {"$lookup": {"from": "part", "localField": "ps_partkey", "foreignField": "p_partkey", "as": "p"}},
                {"$unwind": "$p"},
                {"$lookup": {"from": "supplier", "localField": "ps_suppkey", "foreignField": "s_suppkey", "as": "s"}},
                {"$unwind": "$s"},
                {"$sort": {"ps_supplycost": 1}},
                {"$project": {
                    "_id": 0,
                    "p_partkey": "$p.p_partkey",
                    "p_name": "$p.p_name",
                    "p_brand": "$p.p_brand",
                    "ps_suppkey": 1,
                    "s_name": "$s.s_name",
                    "ps_availqty": 1,
                    "ps_supplycost": 1,
                }},
            ],
            output_columns=["p_partkey", "p_name", "p_brand", "ps_suppkey", "s_name", "ps_availqty", "ps_supplycost"],
        )

    if template_id == "TPCH_R05":
        r_name = str(params["r_name"])
        emb_reg_nat = has_embedded_edge(edges, "nation", "region")
        emb_nat_sup = has_embedded_edge(edges, "supplier", "nation")
        if emb_reg_nat and emb_nat_sup:
            return MqlQuerySpec(
                template_id=template_id,
                collection="region",
                mode="aggregate",
                access_path_type=f"{strat}_EMBEDDED_ACCESS",
                access_path_detail=f"Exploits region.{emb_reg_nat}[] + $lookup nation.{emb_nat_sup}[]",
                pipeline=[
                    {"$match": {"r_name": r_name}},
                    {"$unwind": f"${emb_reg_nat}"},
                    {"$lookup": {"from": "nation", "localField": f"{emb_reg_nat}.n_nationkey", "foreignField": "n_nationkey", "as": "nat"}},
                    {"$unwind": "$nat"},
                    {"$unwind": f"$nat.{emb_nat_sup}"},
                    {"$sort": {f"nat.{emb_nat_sup}.s_acctbal": -1}},
                    {"$limit": 25},
                    {"$project": {
                        "_id": 0,
                        "s_suppkey": f"$nat.{emb_nat_sup}.s_suppkey",
                        "s_name": f"$nat.{emb_nat_sup}.s_name",
                        "n_name": f"${emb_reg_nat}.n_name",
                        "r_name": "$r_name",
                        "s_acctbal": f"$nat.{emb_nat_sup}.s_acctbal",
                    }},
                ],
                output_columns=["s_suppkey", "s_name", "n_name", "r_name", "s_acctbal"],
            )
        if emb_reg_nat:
            return MqlQuerySpec(
                template_id=template_id,
                collection="region",
                mode="aggregate",
                access_path_type=f"{strat}_EMBEDDED_HYBRID_ACCESS",
                access_path_detail=f"Exploits region.{emb_reg_nat}[] -> supplier $lookup (saves 1 lookup)",
                pipeline=[
                    {"$match": {"r_name": r_name}},
                    {"$unwind": f"${emb_reg_nat}"},
                    {"$lookup": {"from": "supplier", "localField": f"{emb_reg_nat}.n_nationkey", "foreignField": "s_nationkey", "as": "s"}},
                    {"$unwind": "$s"},
                    {"$sort": {"s.s_acctbal": -1}},
                    {"$limit": 25},
                    {"$project": {
                        "_id": 0,
                        "s_suppkey": "$s.s_suppkey",
                        "s_name": "$s.s_name",
                        "n_name": f"${emb_reg_nat}.n_name",
                        "r_name": "$r_name",
                        "s_acctbal": "$s.s_acctbal",
                    }},
                ],
                output_columns=["s_suppkey", "s_name", "n_name", "r_name", "s_acctbal"],
            )
        return MqlQuerySpec(
            template_id=template_id,
            collection="region",
            mode="aggregate",
            access_path_type=f"{strat}_LOOKUP_ACCESS",
            access_path_detail="Normalized region -> nation -> supplier $lookup",
            pipeline=[
                {"$match": {"r_name": r_name}},
                {"$lookup": {"from": "nation", "localField": "r_regionkey", "foreignField": "n_regionkey", "as": "nat"}},
                {"$unwind": "$nat"},
                {"$lookup": {"from": "supplier", "localField": "nat.n_nationkey", "foreignField": "s_nationkey", "as": "s"}},
                {"$unwind": "$s"},
                {"$sort": {"s.s_acctbal": -1}},
                {"$limit": 25},
                {"$project": {
                    "_id": 0,
                    "s_suppkey": "$s.s_suppkey",
                    "s_name": "$s.s_name",
                    "n_name": "$nat.n_name",
                    "r_name": "$r_name",
                    "s_acctbal": "$s.s_acctbal",
                }},
            ],
            output_columns=["s_suppkey", "s_name", "n_name", "r_name", "s_acctbal"],
        )

    if template_id == "TPCH_R06":
        r_name = str(params["r_name"])
        emb_reg_nat = has_embedded_edge(edges, "nation", "region")
        if emb_reg_nat:
            return MqlQuerySpec(
                template_id=template_id,
                collection="region",
                mode="aggregate",
                access_path_type=f"{strat}_EMBEDDED_ACCESS",
                access_path_detail=f"Exploits region.{emb_reg_nat}[] -> customer $group + $round(avg, 6)",
                pipeline=[
                    {"$match": {"r_name": r_name}},
                    {"$unwind": f"${emb_reg_nat}"},
                    {"$lookup": {"from": "customer", "localField": f"{emb_reg_nat}.n_nationkey", "foreignField": "c_nationkey", "as": "c"}},
                    {"$unwind": "$c"},
                    {"$group": {
                        "_id": {"r_name": "$r_name", "n_name": f"${emb_reg_nat}.n_name"},
                        "cust_cnt": {"$sum": 1},
                        "avg_raw": {"$avg": "$c.c_acctbal"},
                    }},
                    {"$project": {"_id": 0, "r_name": "$_id.r_name", "n_name": "$_id.n_name", "cust_cnt": 1, "avg_bal": mql_round_half_up("$avg_raw", 6)}},
                    {"$sort": {"n_name": 1}},
                ],
                output_columns=["r_name", "n_name", "cust_cnt", "avg_bal"],
            )
        return MqlQuerySpec(
            template_id=template_id,
            collection="region",
            mode="aggregate",
            access_path_type=f"{strat}_LOOKUP_ACCESS",
            access_path_detail="Normalized region -> nation -> customer $group + $round(avg, 6)",
            pipeline=[
                {"$match": {"r_name": r_name}},
                {"$lookup": {"from": "nation", "localField": "r_regionkey", "foreignField": "n_regionkey", "as": "nat"}},
                {"$unwind": "$nat"},
                {"$lookup": {"from": "customer", "localField": "nat.n_nationkey", "foreignField": "c_nationkey", "as": "c"}},
                {"$unwind": "$c"},
                {"$group": {
                    "_id": {"r_name": "$r_name", "n_name": "$nat.n_name"},
                    "cust_cnt": {"$sum": 1},
                    "avg_raw": {"$avg": "$c.c_acctbal"},
                }},
                {"$project": {"_id": 0, "r_name": "$_id.r_name", "n_name": "$_id.n_name", "cust_cnt": 1, "avg_bal": mql_round_half_up("$avg_raw", 6)}},
                {"$sort": {"n_name": 1}},
            ],
            output_columns=["r_name", "n_name", "cust_cnt", "avg_bal"],
        )

    if template_id == "TPCH_R07":
        pk = int(params["ps_partkey"])
        sk = int(params["ps_suppkey"])
        emb_ps_li = has_embedded_edge(edges, "lineitem", "partsupp")
        if emb_ps_li:
            return MqlQuerySpec(
                template_id=template_id,
                collection="partsupp",
                mode="aggregate",
                access_path_type=f"{strat}_EMBEDDED_ACCESS",
                access_path_detail=f"Exploits partsupp.{emb_ps_li}[] embedded lineitems (0 $lookup)",
                pipeline=[
                    {"$match": {"ps_partkey": pk, "ps_suppkey": sk}},
                    {"$unwind": f"${emb_ps_li}"},
                    {"$sort": {f"{emb_ps_li}.l_shipdate.__sql_date__": -1}},
                    {"$limit": 25},
                    {"$project": {
                        "_id": 0,
                        "l_orderkey": f"${emb_ps_li}.l_orderkey",
                        "l_linenumber": f"${emb_ps_li}.l_linenumber",
                        "l_partkey": f"${emb_ps_li}.l_partkey",
                        "l_suppkey": f"${emb_ps_li}.l_suppkey",
                        "l_quantity": f"${emb_ps_li}.l_quantity",
                        "ps_availqty": "$ps_availqty",
                        "ps_supplycost": "$ps_supplycost",
                    }},
                ],
                output_columns=["l_orderkey", "l_linenumber", "l_partkey", "l_suppkey", "l_quantity", "ps_availqty", "ps_supplycost"],
            )
        return MqlQuerySpec(
            template_id=template_id,
            collection="lineitem",
            mode="aggregate",
            access_path_type=f"{strat}_LOOKUP_ACCESS",
            access_path_detail="Normalized lineitem composite FK -> partsupp $lookup",
            pipeline=[
                {"$match": {"l_partkey": pk, "l_suppkey": sk}},
                {"$sort": {"l_shipdate.__sql_date__": -1}},
                {"$limit": 25},
                {"$lookup": {"from": "partsupp", "localField": "__ref_l_partkey_l_suppkey", "foreignField": "_id", "as": "ps"}},
                {"$unwind": "$ps"},
                {"$project": {
                    "_id": 0,
                    "l_orderkey": 1,
                    "l_linenumber": 1,
                    "l_partkey": 1,
                    "l_suppkey": 1,
                    "l_quantity": 1,
                    "ps_availqty": "$ps.ps_availqty",
                    "ps_supplycost": "$ps.ps_supplycost",
                }},
            ],
            output_columns=["l_orderkey", "l_linenumber", "l_partkey", "l_suppkey", "l_quantity", "ps_availqty", "ps_supplycost"],
        )

    if template_id == "TPCH_R08":
        return MqlQuerySpec(
            template_id=template_id,
            collection="lineitem",
            mode="aggregate",
            access_path_type="SINGLE_COLLECTION_AGG",
            access_path_detail="TPC-H Q1 equivalent pricing summary on lineitem with Decimal128",
            pipeline=[
                {"$match": {"l_shipdate.__sql_date__": {"$lte": str(params["ship_date"])}}},
                {"$group": {
                    "_id": {"l_returnflag": "$l_returnflag", "l_linestatus": "$l_linestatus"},
                    "sum_qty": {"$sum": "$l_quantity"},
                    "sum_base_price": {"$sum": "$l_extendedprice"},
                    "sum_disc_price": {"$sum": {"$multiply": ["$l_extendedprice", {"$subtract": [Decimal128("1"), "$l_discount"]}]}},
                    "avg_disc_raw": {"$avg": "$l_discount"},
                    "count_order": {"$sum": 1},
                }},
                {"$project": {
                    "_id": 0,
                    "l_returnflag": "$_id.l_returnflag",
                    "l_linestatus": "$_id.l_linestatus",
                    "sum_qty": 1,
                    "sum_base_price": 1,
                    "sum_disc_price": 1,
                    "avg_disc": mql_round_half_up("$avg_disc_raw", 6),
                    "count_order": 1,
                }},
                {"$sort": {"l_returnflag": 1, "l_linestatus": 1}},
            ],
            output_columns=["l_returnflag", "l_linestatus", "sum_qty", "sum_base_price", "sum_disc_price", "avg_disc", "count_order"],
        )

    if template_id == "TPCH_R09":
        mkt = str(params["mktsegment"])
        odt = str(params["order_date"])
        return MqlQuerySpec(
            template_id=template_id,
            collection="orders",
            mode="aggregate",
            access_path_type=f"{strat}_LOOKUP_ACCESS",
            access_path_detail="orders -> customer & lineitem range aggregate (TPC-H Q3 pattern)",
            pipeline=[
                {"$match": {"o_orderdate.__sql_date__": {"$lt": odt}}},
                {"$lookup": {"from": "customer", "localField": "o_custkey", "foreignField": "c_custkey", "as": "c"}},
                {"$unwind": "$c"},
                {"$match": {"c.c_mktsegment": mkt}},
                {"$lookup": {"from": "lineitem", "localField": "o_orderkey", "foreignField": "l_orderkey", "as": "l"}},
                {"$unwind": "$l"},
                {"$match": {"l.l_shipdate.__sql_date__": {"$gt": odt}}},
                {"$group": {
                    "_id": {"l_orderkey": "$o_orderkey", "o_orderdate": "$o_orderdate", "o_shippriority": "$o_shippriority"},
                    "revenue": {"$sum": {"$multiply": ["$l.l_extendedprice", {"$subtract": [Decimal128("1"), "$l.l_discount"]}]}},
                }},
                {"$project": {"_id": 0, "l_orderkey": "$_id.l_orderkey", "revenue": 1, "o_orderdate": "$_id.o_orderdate", "o_shippriority": "$_id.o_shippriority"}},
                {"$sort": {"revenue": -1, "o_orderdate.__sql_date__": 1}},
                {"$limit": 10},
            ],
            output_columns=["l_orderkey", "revenue", "o_orderdate", "o_shippriority"],
        )

    if template_id == "TPCH_R10":
        sdt = str(params["start_date"])
        edt = str(params["end_date"])
        return MqlQuerySpec(
            template_id=template_id,
            collection="orders",
            mode="aggregate",
            access_path_type=f"{strat}_LOOKUP_ACCESS",
            access_path_detail="orders -> lineitem commit<receipt COUNT(DISTINCT o_orderkey) (TPC-H Q4 pattern)",
            pipeline=[
                {"$match": {"o_orderdate.__sql_date__": {"$gte": sdt, "$lt": edt}}},
                {"$lookup": {
                    "from": "lineitem",
                    "let": {"ok": "$o_orderkey"},
                    "pipeline": [
                        {"$match": {"$expr": {"$and": [{"$eq": ["$l_orderkey", "$$ok"]}, {"$lt": ["$l_commitdate.__sql_date__", "$l_receiptdate.__sql_date__"]}]}}},
                        {"$limit": 1},
                        {"$project": {"_id": 1}},
                    ],
                    "as": "hit",
                }},
                {"$match": {"hit.0": {"$exists": True}}},
                {"$group": {"_id": "$o_orderpriority", "order_count": {"$sum": 1}}},
                {"$project": {"_id": 0, "o_orderpriority": "$_id", "order_count": 1}},
                {"$sort": {"o_orderpriority": 1}},
            ],
            output_columns=["o_orderpriority", "order_count"],
        )

    if template_id == "TPCH_R11":
        r_name = str(params["r_name"])
        sdt = str(params["start_date"])
        edt = str(params["end_date"])
        return MqlQuerySpec(
            template_id=template_id,
            collection="region",
            mode="aggregate",
            access_path_type=f"{strat}_MULTI_HOP_JOIN",
            access_path_detail="region -> nation -> customer -> orders -> lineitem -> supplier (same nationkey)",
            pipeline=[
                {"$match": {"r_name": r_name}},
                {"$lookup": {"from": "nation", "localField": "r_regionkey", "foreignField": "n_regionkey", "as": "nat"}},
                {"$unwind": "$nat"},
                {"$lookup": {"from": "customer", "localField": "nat.n_nationkey", "foreignField": "c_nationkey", "as": "c"}},
                {"$unwind": "$c"},
                {"$lookup": {"from": "orders", "localField": "c.c_custkey", "foreignField": "o_custkey", "as": "o"}},
                {"$unwind": "$o"},
                {"$match": {"o.o_orderdate.__sql_date__": {"$gte": sdt, "$lt": edt}}},
                {"$lookup": {"from": "lineitem", "localField": "o.o_orderkey", "foreignField": "l_orderkey", "as": "l"}},
                {"$unwind": "$l"},
                {"$lookup": {"from": "partsupp", "localField": "l.__ref_l_partkey_l_suppkey", "foreignField": "_id", "as": "ps"}},
                {"$unwind": "$ps"},
                {"$lookup": {"from": "supplier", "localField": "ps.ps_suppkey", "foreignField": "s_suppkey", "as": "s"}},
                {"$unwind": "$s"},
                {"$match": {"$expr": {"$eq": ["$s.s_nationkey", "$nat.n_nationkey"]}}},
                {"$group": {"_id": "$nat.n_name", "revenue": {"$sum": {"$multiply": ["$l.l_extendedprice", {"$subtract": [Decimal128("1"), "$l.l_discount"]}]}}}},
                {"$project": {"_id": 0, "n_name": "$_id", "revenue": 1}},
                {"$sort": {"revenue": -1}},
            ],
            output_columns=["n_name", "revenue"],
        )

    if template_id == "TPCH_R12":
        sdt = str(params["start_date"])
        edt = str(params["end_date"])
        dlo = parse_dec128(params["disc_low"])
        dhi = parse_dec128(params["disc_high"])
        mq = parse_dec128(params["max_qty"])
        return MqlQuerySpec(
            template_id=template_id,
            collection="lineitem",
            mode="aggregate",
            access_path_type="EMPTY_AGG_SCALAR_FACET",
            access_path_detail="Uses $facet so empty match emits SQL 1-row {revenue: null} parity",
            pipeline=[
                {"$match": {
                    "l_shipdate.__sql_date__": {"$gte": sdt, "$lt": edt},
                    "l_discount": {"$gte": dlo, "$lte": dhi},
                    "l_quantity": {"$lt": mq},
                }},
                {"$facet": {"agg": [{"$group": {"_id": None, "revenue": {"$sum": {"$multiply": ["$l_extendedprice", "$l_discount"]}}}}]}},
                {"$project": {"_id": 0, "revenue": {"$cond": [{"$eq": [{"$size": "$agg"}, 0]}, None, {"$arrayElemAt": ["$agg.revenue", 0]}]}}},
            ],
            output_columns=["revenue"],
        )

    if template_id == "TPCH_R13":
        sdt = str(params["start_date"])
        edt = str(params["end_date"])
        return MqlQuerySpec(
            template_id=template_id,
            collection="orders",
            mode="aggregate",
            access_path_type=f"{strat}_LOOKUP_ACCESS",
            access_path_detail="orders -> lineitem (returnflag='R') & customer $group",
            pipeline=[
                {"$match": {"o_orderdate.__sql_date__": {"$gte": sdt, "$lt": edt}}},
                {"$lookup": {"from": "lineitem", "localField": "o_orderkey", "foreignField": "l_orderkey", "as": "l"}},
                {"$unwind": "$l"},
                {"$match": {"l.l_returnflag": "R"}},
                {"$lookup": {"from": "customer", "localField": "o_custkey", "foreignField": "c_custkey", "as": "c"}},
                {"$unwind": "$c"},
                {"$group": {
                    "_id": {"c_custkey": "$c.c_custkey", "c_name": "$c.c_name"},
                    "returned_lines": {"$sum": 1},
                    "lost_revenue": {"$sum": {"$multiply": ["$l.l_extendedprice", {"$subtract": [Decimal128("1"), "$l.l_discount"]}]}},
                }},
                {"$project": {"_id": 0, "c_custkey": "$_id.c_custkey", "c_name": "$_id.c_name", "returned_lines": 1, "lost_revenue": 1}},
                {"$sort": {"lost_revenue": -1}},
                {"$limit": 15},
            ],
            output_columns=["c_custkey", "c_name", "returned_lines", "lost_revenue"],
        )

    if template_id == "TPCH_R14":
        return MqlQuerySpec(
            template_id=template_id,
            collection="part",
            mode="aggregate",
            access_path_type=f"{strat}_LOOKUP_ACCESS",
            access_path_detail="part -> partsupp -> supplier -> nation $group + $round(avg, 6)",
            pipeline=[
                {"$match": {"p_brand": str(params["p_brand"])}},
                {"$lookup": {"from": "partsupp", "localField": "p_partkey", "foreignField": "ps_partkey", "as": "ps"}},
                {"$unwind": "$ps"},
                {"$lookup": {"from": "supplier", "localField": "ps.ps_suppkey", "foreignField": "s_suppkey", "as": "s"}},
                {"$unwind": "$s"},
                {"$lookup": {"from": "nation", "localField": "s.s_nationkey", "foreignField": "n_nationkey", "as": "n"}},
                {"$unwind": "$n"},
                {"$group": {
                    "_id": {"p_brand": "$p_brand", "n_name": "$n.n_name"},
                    "avg_raw": {"$avg": "$ps.ps_supplycost"},
                    "total_avail": {"$sum": "$ps.ps_availqty"},
                }},
                {"$project": {"_id": 0, "p_brand": "$_id.p_brand", "n_name": "$_id.n_name", "avg_cost": mql_round_half_up("$avg_raw", 6), "total_avail": 1}},
                {"$sort": {"avg_cost": 1}},
                {"$limit": 15},
            ],
            output_columns=["p_brand", "n_name", "avg_cost", "total_avail"],
        )

    raise KeyError(f"Unknown TPC-H read template: {template_id}")
