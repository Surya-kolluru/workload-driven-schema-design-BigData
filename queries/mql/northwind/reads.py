"""Manually authored MongoDB 8 read queries for Northwind (NW_R01-NW_R14 + SUP_NW_BLOB_ASSOC, SUP_NW_COLLATION)."""
from __future__ import annotations

from typing import Any

from queries.mql import (
    MqlQuerySpec,
    has_embedded_edge,
    has_r1_ref_array,
    parse_utc_dt,
    plan_edge_map,
)
from schema_mig.schema.models import SchemaMappingPlan


def build_northwind_read_query(
    template_id: str,
    params: dict[str, Any],
    plan: SchemaMappingPlan,
) -> MqlQuerySpec:
    edges = plan_edge_map(plan)
    strat = plan.strategy_id

    if template_id == "NW_R01":
        return MqlQuerySpec(
            template_id=template_id,
            collection="customers",
            mode="find",
            access_path_type="ROOT_POINT_FIND",
            access_path_detail="Direct point lookup on customers root collection",
            find_filter={"CustomerID": str(params["customer_id"])},
            find_projection={"_id": 0, "CustomerID": 1, "CompanyName": 1, "ContactName": 1, "City": 1, "Country": 1},
            output_columns=["CustomerID", "CompanyName", "ContactName", "City", "Country"],
        )

    if template_id == "NW_R02":
        cust_id = str(params["customer_id"])
        emb_orders = has_embedded_edge(edges, "orders", "customers")
        if emb_orders:
            return MqlQuerySpec(
                template_id=template_id,
                collection="customers",
                mode="aggregate",
                access_path_type=f"{strat}_EMBEDDED_ACCESS",
                access_path_detail=f"Exploits customers.{emb_orders}[] embedded array (0 $lookup)",
                pipeline=[
                    {"$match": {"CustomerID": cust_id}},
                    {"$unwind": f"${emb_orders}"},
                    {"$sort": {f"{emb_orders}.OrderDate": -1}},
                    {"$limit": 20},
                    {"$project": {
                        "_id": 0,
                        "CustomerID": "$CustomerID",
                        "CompanyName": "$CompanyName",
                        "OrderID": f"${emb_orders}.OrderID",
                        "OrderDate": f"${emb_orders}.OrderDate",
                        "ShippedDate": f"${emb_orders}.ShippedDate",
                        "Freight": f"${emb_orders}.Freight",
                    }},
                ],
                output_columns=["CustomerID", "CompanyName", "OrderID", "OrderDate", "ShippedDate", "Freight"],
            )
        return MqlQuerySpec(
            template_id=template_id,
            collection="orders",
            mode="aggregate",
            access_path_type=f"{strat}_LOOKUP_ACCESS",
            access_path_detail="Normalized orders -> customers $lookup via ix_fk/idx_CustomerID",
            pipeline=[
                {"$match": {"CustomerID": cust_id}},
                {"$sort": {"OrderDate": -1}},
                {"$limit": 20},
                {"$lookup": {"from": "customers", "localField": "CustomerID", "foreignField": "CustomerID", "as": "cust"}},
                {"$unwind": "$cust"},
                {"$project": {
                    "_id": 0,
                    "CustomerID": "$cust.CustomerID",
                    "CompanyName": "$cust.CompanyName",
                    "OrderID": 1,
                    "OrderDate": 1,
                    "ShippedDate": 1,
                    "Freight": 1,
                }},
            ],
            output_columns=["CustomerID", "CompanyName", "OrderID", "OrderDate", "ShippedDate", "Freight"],
        )

    if template_id == "NW_R03":
        oid = int(params["order_id"])
        return MqlQuerySpec(
            template_id=template_id,
            collection="order details",
            mode="aggregate",
            access_path_type="NORMALIZED_ASSOCIATION_LOOKUP",
            access_path_detail="order details association collection -> orders & products $lookup",
            pipeline=[
                {"$match": {"OrderID": oid}},
                {"$lookup": {"from": "orders", "localField": "OrderID", "foreignField": "OrderID", "as": "ord"}},
                {"$unwind": "$ord"},
                {"$lookup": {"from": "products", "localField": "ProductID", "foreignField": "ProductID", "as": "prod"}},
                {"$unwind": "$prod"},
                {"$sort": {"ProductID": 1}},
                {"$project": {
                    "_id": 0,
                    "OrderID": "$ord.OrderID",
                    "OrderDate": "$ord.OrderDate",
                    "ProductID": "$ProductID",
                    "ProductName": "$prod.ProductName",
                    "UnitPrice": "$UnitPrice",
                    "Quantity": "$Quantity",
                    "Discount": "$Discount",
                }},
            ],
            output_columns=["OrderID", "OrderDate", "ProductID", "ProductName", "UnitPrice", "Quantity", "Discount"],
        )

    if template_id == "NW_R04":
        cid = int(params["category_id"])
        emb_cat_prod = has_embedded_edge(edges, "products", "categories")
        if emb_cat_prod:
            return MqlQuerySpec(
                template_id=template_id,
                collection="categories",
                mode="aggregate",
                access_path_type=f"{strat}_EMBEDDED_ACCESS",
                access_path_detail=f"Exploits categories.{emb_cat_prod}[] embedded products + single $lookup to suppliers",
                pipeline=[
                    {"$match": {"CategoryID": cid}},
                    {"$unwind": f"${emb_cat_prod}"},
                    {"$lookup": {"from": "suppliers", "localField": f"{emb_cat_prod}.SupplierID", "foreignField": "SupplierID", "as": "sup"}},
                    {"$unwind": "$sup"},
                    {"$sort": {f"{emb_cat_prod}.ProductName": 1}},
                    {"$project": {
                        "_id": 0,
                        "ProductID": f"${emb_cat_prod}.ProductID",
                        "ProductName": f"${emb_cat_prod}.ProductName",
                        "UnitPrice": f"${emb_cat_prod}.UnitPrice",
                        "UnitsInStock": f"${emb_cat_prod}.UnitsInStock",
                        "CategoryName": "$CategoryName",
                        "SupplierName": "$sup.CompanyName",
                    }},
                ],
                output_columns=["ProductID", "ProductName", "UnitPrice", "UnitsInStock", "CategoryName", "SupplierName"],
                collation={"locale": "en", "strength": 1},
            )
        return MqlQuerySpec(
            template_id=template_id,
            collection="products",
            mode="aggregate",
            access_path_type=f"{strat}_LOOKUP_ACCESS",
            access_path_detail="Normalized products -> categories & suppliers $lookup",
            pipeline=[
                {"$match": {"CategoryID": cid}},
                {"$lookup": {"from": "categories", "localField": "CategoryID", "foreignField": "CategoryID", "as": "cat"}},
                {"$unwind": "$cat"},
                {"$lookup": {"from": "suppliers", "localField": "SupplierID", "foreignField": "SupplierID", "as": "sup"}},
                {"$unwind": "$sup"},
                {"$sort": {"ProductName": 1}},
                {"$project": {
                    "_id": 0,
                    "ProductID": 1,
                    "ProductName": 1,
                    "UnitPrice": 1,
                    "UnitsInStock": 1,
                    "CategoryName": "$cat.CategoryName",
                    "SupplierName": "$sup.CompanyName",
                }},
            ],
            output_columns=["ProductID", "ProductName", "UnitPrice", "UnitsInStock", "CategoryName", "SupplierName"],
            collation={"locale": "en", "strength": 1},
        )

    if template_id == "NW_R05":
        eid = int(params["employee_id"])
        emb_emp_ord = has_embedded_edge(edges, "orders", "employees")
        if emb_emp_ord:
            return MqlQuerySpec(
                template_id=template_id,
                collection="employees",
                mode="aggregate",
                access_path_type=f"{strat}_EMBEDDED_ACCESS",
                access_path_detail=f"Exploits employees.{emb_emp_ord}[] embedded orders (0 $lookup; matches INNER JOIN by unwinding)",
                pipeline=[
                    {"$match": {"EmployeeID": eid}},
                    {"$unwind": f"${emb_emp_ord}"},
                    {"$group": {
                        "_id": "$EmployeeID",
                        "LastName": {"$first": "$LastName"},
                        "Title": {"$first": "$Title"},
                        "order_cnt": {"$sum": 1},
                        "total_freight": {"$sum": f"${emb_emp_ord}.Freight"},
                    }},
                    {"$project": {
                        "_id": 0,
                        "EmployeeID": "$_id",
                        "LastName": 1,
                        "Title": 1,
                        "order_cnt": 1,
                        "total_freight": 1,
                    }},
                ],
                output_columns=["EmployeeID", "LastName", "Title", "order_cnt", "total_freight"],
            )
        return MqlQuerySpec(
            template_id=template_id,
            collection="orders",
            mode="aggregate",
            access_path_type=f"{strat}_LOOKUP_ACCESS",
            access_path_detail="Normalized orders -> employees $lookup + $group",
            pipeline=[
                {"$match": {"EmployeeID": eid}},
                {"$lookup": {"from": "employees", "localField": "EmployeeID", "foreignField": "EmployeeID", "as": "emp"}},
                {"$unwind": "$emp"},
                {"$group": {
                    "_id": "$emp.EmployeeID",
                    "LastName": {"$first": "$emp.LastName"},
                    "Title": {"$first": "$emp.Title"},
                    "order_cnt": {"$sum": 1},
                    "total_freight": {"$sum": "$Freight"},
                }},
                {"$project": {"_id": 0, "EmployeeID": "$_id", "LastName": 1, "Title": 1, "order_cnt": 1, "total_freight": 1}},
            ],
            output_columns=["EmployeeID", "LastName", "Title", "order_cnt", "total_freight"],
        )

    if template_id == "NW_R06":
        return MqlQuerySpec(
            template_id=template_id,
            collection="employees",
            mode="aggregate",
            access_path_type="SELF_JOIN_LEFT_LOOKUP",
            access_path_detail="employees self-$lookup via ReportsTo with preserveNullAndEmptyArrays=true",
            pipeline=[
                {"$lookup": {"from": "employees", "localField": "ReportsTo", "foreignField": "EmployeeID", "as": "mgr"}},
                {"$unwind": {"path": "$mgr", "preserveNullAndEmptyArrays": True}},
                {"$sort": {"EmployeeID": 1}},
                {"$project": {
                    "_id": 0,
                    "EmployeeID": 1,
                    "employee_name": "$LastName",
                    "ReportsTo": 1,
                    "manager_name": {"$ifNull": ["$mgr.LastName", None]},
                }},
            ],
            output_columns=["EmployeeID", "employee_name", "ReportsTo", "manager_name"],
        )

    if template_id == "NW_R07":
        eid = int(params["employee_id"])
        r1_field = has_r1_ref_array(edges, "employeeterritories", "employees")
        if r1_field:
            return MqlQuerySpec(
                template_id=template_id,
                collection="employees",
                mode="aggregate",
                access_path_type="B1_R1_BIDIRECTIONAL_ARRAY",
                access_path_detail=f"Exploits B1 employees.{r1_field} R1 peer ID array -> territories -> region",
                pipeline=[
                    {"$match": {"EmployeeID": eid}},
                    {"$unwind": f"${r1_field}"},
                    {"$lookup": {"from": "territories", "localField": r1_field, "foreignField": "TerritoryID", "as": "terr"}},
                    {"$unwind": "$terr"},
                    {"$lookup": {"from": "region", "localField": "terr.RegionID", "foreignField": "RegionID", "as": "reg"}},
                    {"$unwind": "$reg"},
                    {"$sort": {"terr.TerritoryID": 1}},
                    {"$project": {
                        "_id": 0,
                        "EmployeeID": 1,
                        "LastName": 1,
                        "TerritoryID": "$terr.TerritoryID",
                        "TerritoryDescription": "$terr.TerritoryDescription",
                        "RegionDescription": "$reg.RegionDescription",
                    }},
                ],
                output_columns=["EmployeeID", "LastName", "TerritoryID", "TerritoryDescription", "RegionDescription"],
            )
        emb_terr = has_embedded_edge(edges, "territories", "region")
        if emb_terr:
            return MqlQuerySpec(
                template_id=template_id,
                collection="employeeterritories",
                mode="aggregate",
                access_path_type=f"{strat}_EMBEDDED_HYBRID_ACCESS",
                access_path_detail=f"employeeterritories -> employees + region.{emb_terr}[] embedded region lookup",
                pipeline=[
                    {"$match": {"EmployeeID": eid}},
                    {"$lookup": {"from": "employees", "localField": "EmployeeID", "foreignField": "EmployeeID", "as": "emp"}},
                    {"$unwind": "$emp"},
                    {"$lookup": {
                        "from": "region",
                        "let": {"tid": "$TerritoryID"},
                        "pipeline": [
                            {"$unwind": f"${emb_terr}"},
                            {"$match": {"$expr": {"$eq": [f"${emb_terr}.TerritoryID", "$$tid"]}}},
                            {"$project": {"_id": 0, "TerritoryID": f"${emb_terr}.TerritoryID", "TerritoryDescription": f"${emb_terr}.TerritoryDescription", "RegionDescription": "$RegionDescription"}},
                        ],
                        "as": "tr",
                    }},
                    {"$unwind": "$tr"},
                    {"$sort": {"tr.TerritoryID": 1}},
                    {"$project": {
                        "_id": 0,
                        "EmployeeID": "$emp.EmployeeID",
                        "LastName": "$emp.LastName",
                        "TerritoryID": "$tr.TerritoryID",
                        "TerritoryDescription": "$tr.TerritoryDescription",
                        "RegionDescription": "$tr.RegionDescription",
                    }},
                ],
                output_columns=["EmployeeID", "LastName", "TerritoryID", "TerritoryDescription", "RegionDescription"],
            )
        return MqlQuerySpec(
            template_id=template_id,
            collection="employeeterritories",
            mode="aggregate",
            access_path_type=f"{strat}_LOOKUP_ACCESS",
            access_path_detail="employeeterritories -> employees, territories, region normalized $lookup",
            pipeline=[
                {"$match": {"EmployeeID": eid}},
                {"$lookup": {"from": "employees", "localField": "EmployeeID", "foreignField": "EmployeeID", "as": "emp"}},
                {"$unwind": "$emp"},
                {"$lookup": {"from": "territories", "localField": "TerritoryID", "foreignField": "TerritoryID", "as": "terr"}},
                {"$unwind": "$terr"},
                {"$lookup": {"from": "region", "localField": "terr.RegionID", "foreignField": "RegionID", "as": "reg"}},
                {"$unwind": "$reg"},
                {"$sort": {"terr.TerritoryID": 1}},
                {"$project": {
                    "_id": 0,
                    "EmployeeID": "$emp.EmployeeID",
                    "LastName": "$emp.LastName",
                    "TerritoryID": "$terr.TerritoryID",
                    "TerritoryDescription": "$terr.TerritoryDescription",
                    "RegionDescription": "$reg.RegionDescription",
                }},
            ],
            output_columns=["EmployeeID", "LastName", "TerritoryID", "TerritoryDescription", "RegionDescription"],
        )

    if template_id == "NW_R08":
        sid = int(params["shipper_id"])
        emb_ship_ord = has_embedded_edge(edges, "orders", "shippers")
        if emb_ship_ord:
            return MqlQuerySpec(
                template_id=template_id,
                collection="shippers",
                mode="aggregate",
                access_path_type=f"{strat}_EMBEDDED_ACCESS",
                access_path_detail=f"Exploits shippers.{emb_ship_ord}[] embedded array (0 $lookup)",
                pipeline=[
                    {"$match": {"ShipperID": sid}},
                    {"$unwind": f"${emb_ship_ord}"},
                    {"$group": {
                        "_id": "$ShipperID",
                        "CompanyName": {"$first": "$CompanyName"},
                        "shipped_orders": {"$sum": 1},
                        "avg_freight": {"$avg": f"${emb_ship_ord}.Freight"},
                    }},
                    {"$project": {
                        "_id": 0,
                        "ShipperID": "$_id",
                        "CompanyName": 1,
                        "shipped_orders": 1,
                        "avg_freight": {"$round": ["$avg_freight", 8]},
                    }},
                ],
                output_columns=["ShipperID", "CompanyName", "shipped_orders", "avg_freight"],
            )
        return MqlQuerySpec(
            template_id=template_id,
            collection="orders",
            mode="aggregate",
            access_path_type=f"{strat}_LOOKUP_ACCESS",
            access_path_detail="Normalized orders -> shippers $lookup + $group",
            pipeline=[
                {"$match": {"ShipVia": sid}},
                {"$lookup": {"from": "shippers", "localField": "ShipVia", "foreignField": "ShipperID", "as": "sh"}},
                {"$unwind": "$sh"},
                {"$group": {
                    "_id": "$sh.ShipperID",
                    "CompanyName": {"$first": "$sh.CompanyName"},
                    "shipped_orders": {"$sum": 1},
                    "avg_freight": {"$avg": "$Freight"},
                }},
                {"$project": {"_id": 0, "ShipperID": "$_id", "CompanyName": 1, "shipped_orders": 1, "avg_freight": {"$round": ["$avg_freight", 8]}}},
            ],
            output_columns=["ShipperID", "CompanyName", "shipped_orders", "avg_freight"],
        )

    if template_id == "NW_R09":
        pid = int(params["product_id"])
        return MqlQuerySpec(
            template_id=template_id,
            collection="order details",
            mode="aggregate",
            access_path_type="NORMALIZED_ASSOCIATION_LOOKUP",
            access_path_detail="order details -> products $lookup comparing historical vs current UnitPrice",
            pipeline=[
                {"$match": {"ProductID": pid}},
                {"$lookup": {"from": "products", "localField": "ProductID", "foreignField": "ProductID", "as": "prod"}},
                {"$unwind": "$prod"},
                {"$match": {"$expr": {"$ne": ["$UnitPrice", "$prod.UnitPrice"]}}},
                {"$sort": {"OrderID": 1}},
                {"$limit": 25},
                {"$project": {
                    "_id": 0,
                    "OrderID": 1,
                    "ProductID": 1,
                    "ProductName": "$prod.ProductName",
                    "historical_price": "$UnitPrice",
                    "current_price": "$prod.UnitPrice",
                }},
            ],
            output_columns=["OrderID", "ProductID", "ProductName", "historical_price", "current_price"],
        )

    if template_id == "NW_R10":
        sdt = parse_utc_dt(params["start_date"])
        emb_cat_prod = has_embedded_edge(edges, "products", "categories")
        if emb_cat_prod:
            return MqlQuerySpec(
                template_id=template_id,
                collection="categories",
                mode="aggregate",
                access_path_type=f"{strat}_EMBEDDED_ACCESS",
                access_path_detail=f"Exploits categories.{emb_cat_prod}[] -> order details -> orders (saves 1 $lookup)",
                pipeline=[
                    {"$unwind": f"${emb_cat_prod}"},
                    {"$lookup": {"from": "order details", "localField": f"{emb_cat_prod}.ProductID", "foreignField": "ProductID", "as": "od"}},
                    {"$unwind": "$od"},
                    {"$lookup": {"from": "orders", "localField": "od.OrderID", "foreignField": "OrderID", "as": "ord"}},
                    {"$unwind": "$ord"},
                    {"$match": {"ord.OrderDate": {"$gte": sdt}}},
                    {"$group": {
                        "_id": {"CategoryID": "$CategoryID", "CategoryName": "$CategoryName"},
                        "net_sales": {
                            "$sum": {
                                "$multiply": [
                                    {"$toDouble": "$od.UnitPrice"},
                                    {"$toDouble": "$od.Quantity"},
                                    {"$subtract": [1.0, "$od.Discount"]},
                                ]
                            }
                        },
                        "order_ids": {"$addToSet": "$ord.OrderID"},
                    }},
                    {"$project": {
                        "_id": 0,
                        "CategoryID": "$_id.CategoryID",
                        "CategoryName": "$_id.CategoryName",
                        "net_sales": 1,
                        "order_cnt": {"$size": "$order_ids"},
                    }},
                    {"$sort": {"net_sales": -1}},
                ],
                output_columns=["CategoryID", "CategoryName", "net_sales", "order_cnt"],
            )
        return MqlQuerySpec(
            template_id=template_id,
            collection="orders",
            mode="aggregate",
            access_path_type=f"{strat}_LOOKUP_ACCESS",
            access_path_detail="Normalized orders -> order details -> products -> categories $lookup",
            pipeline=[
                {"$match": {"OrderDate": {"$gte": sdt}}},
                {"$lookup": {"from": "order details", "localField": "OrderID", "foreignField": "OrderID", "as": "od"}},
                {"$unwind": "$od"},
                {"$lookup": {"from": "products", "localField": "od.ProductID", "foreignField": "ProductID", "as": "prod"}},
                {"$unwind": "$prod"},
                {"$lookup": {"from": "categories", "localField": "prod.CategoryID", "foreignField": "CategoryID", "as": "cat"}},
                {"$unwind": "$cat"},
                {"$group": {
                    "_id": {"CategoryID": "$cat.CategoryID", "CategoryName": "$cat.CategoryName"},
                    "net_sales": {
                        "$sum": {
                            "$multiply": [
                                {"$toDouble": "$od.UnitPrice"},
                                {"$toDouble": "$od.Quantity"},
                                {"$subtract": [1.0, "$od.Discount"]},
                            ]
                        }
                    },
                    "order_ids": {"$addToSet": "$OrderID"},
                }},
                {"$project": {
                    "_id": 0,
                    "CategoryID": "$_id.CategoryID",
                    "CategoryName": "$_id.CategoryName",
                    "net_sales": 1,
                    "order_cnt": {"$size": "$order_ids"},
                }},
                {"$sort": {"net_sales": -1}},
            ],
            output_columns=["CategoryID", "CategoryName", "net_sales", "order_cnt"],
        )

    if template_id == "NW_R11":
        emb_sup_prod = has_embedded_edge(edges, "products", "suppliers")
        if emb_sup_prod:
            return MqlQuerySpec(
                template_id=template_id,
                collection="suppliers",
                mode="aggregate",
                access_path_type=f"{strat}_EMBEDDED_ACCESS",
                access_path_detail=f"Exploits suppliers.{emb_sup_prod}[] -> order details (saves 1 $lookup)",
                pipeline=[
                    {"$unwind": f"${emb_sup_prod}"},
                    {"$lookup": {"from": "order details", "localField": f"{emb_sup_prod}.ProductID", "foreignField": "ProductID", "as": "od"}},
                    {"$unwind": "$od"},
                    {"$group": {
                        "_id": {"SupplierID": "$SupplierID", "CompanyName": "$CompanyName", "Country": "$Country"},
                        "units_sold": {"$sum": "$od.Quantity"},
                    }},
                    {"$project": {"_id": 0, "SupplierID": "$_id.SupplierID", "CompanyName": "$_id.CompanyName", "Country": "$_id.Country", "units_sold": 1}},
                    {"$sort": {"units_sold": -1}},
                    {"$limit": 15},
                ],
                output_columns=["SupplierID", "CompanyName", "Country", "units_sold"],
            )
        return MqlQuerySpec(
            template_id=template_id,
            collection="order details",
            mode="aggregate",
            access_path_type=f"{strat}_LOOKUP_ACCESS",
            access_path_detail="Normalized order details -> products -> suppliers $lookup",
            pipeline=[
                {"$lookup": {"from": "products", "localField": "ProductID", "foreignField": "ProductID", "as": "prod"}},
                {"$unwind": "$prod"},
                {"$lookup": {"from": "suppliers", "localField": "prod.SupplierID", "foreignField": "SupplierID", "as": "sup"}},
                {"$unwind": "$sup"},
                {"$group": {
                    "_id": {"SupplierID": "$sup.SupplierID", "CompanyName": "$sup.CompanyName", "Country": "$sup.Country"},
                    "units_sold": {"$sum": "$Quantity"},
                }},
                {"$project": {"_id": 0, "SupplierID": "$_id.SupplierID", "CompanyName": "$_id.CompanyName", "Country": "$_id.Country", "units_sold": 1}},
                {"$sort": {"units_sold": -1}},
                {"$limit": 15},
            ],
            output_columns=["SupplierID", "CompanyName", "Country", "units_sold"],
        )

    if template_id == "NW_R12":
        return MqlQuerySpec(
            template_id=template_id,
            collection="orders",
            mode="aggregate",
            access_path_type=f"{strat}_LOOKUP_ACCESS",
            access_path_detail="Root orders (ShippedDate == null) -> customers & employees $lookup",
            pipeline=[
                {"$match": {"ShippedDate": None}},
                {"$lookup": {"from": "customers", "localField": "CustomerID", "foreignField": "CustomerID", "as": "cust"}},
                {"$unwind": "$cust"},
                {"$lookup": {"from": "employees", "localField": "EmployeeID", "foreignField": "EmployeeID", "as": "emp"}},
                {"$unwind": "$emp"},
                {"$sort": {"OrderDate": 1}},
                {"$project": {"_id": 0, "OrderID": 1, "OrderDate": 1, "CompanyName": "$cust.CompanyName", "employee_name": "$emp.LastName"}},
            ],
            output_columns=["OrderID", "OrderDate", "CompanyName", "employee_name"],
        )

    if template_id == "NW_R13":
        ctry = str(params["country"])
        emb_cust_ord = has_embedded_edge(edges, "orders", "customers")
        if emb_cust_ord:
            return MqlQuerySpec(
                template_id=template_id,
                collection="customers",
                mode="aggregate",
                access_path_type=f"{strat}_EMBEDDED_ACCESS",
                access_path_detail=f"Exploits customers.{emb_cust_ord}[] -> order details",
                pipeline=[
                    {"$match": {"Country": ctry}},
                    {"$unwind": f"${emb_cust_ord}"},
                    {"$lookup": {"from": "order details", "localField": f"{emb_cust_ord}.OrderID", "foreignField": "OrderID", "as": "od"}},
                    {"$unwind": "$od"},
                    {"$group": {
                        "_id": {"CustomerID": "$CustomerID", "CompanyName": "$CompanyName", "Country": "$Country"},
                        "total_spend": {
                            "$sum": {
                                "$multiply": [
                                    {"$toDouble": "$od.UnitPrice"},
                                    {"$toDouble": "$od.Quantity"},
                                    {"$subtract": [1.0, "$od.Discount"]},
                                ]
                            }
                        },
                    }},
                    {"$project": {"_id": 0, "CustomerID": "$_id.CustomerID", "CompanyName": "$_id.CompanyName", "Country": "$_id.Country", "total_spend": 1}},
                    {"$sort": {"total_spend": -1}},
                    {"$limit": 10},
                ],
                output_columns=["CustomerID", "CompanyName", "Country", "total_spend"],
            )
        return MqlQuerySpec(
            template_id=template_id,
            collection="customers",
            mode="aggregate",
            access_path_type=f"{strat}_LOOKUP_ACCESS",
            access_path_detail="Normalized customers -> orders -> order details $lookup",
            pipeline=[
                {"$match": {"Country": ctry}},
                {"$lookup": {"from": "orders", "localField": "CustomerID", "foreignField": "CustomerID", "as": "ord"}},
                {"$unwind": "$ord"},
                {"$lookup": {"from": "order details", "localField": "ord.OrderID", "foreignField": "OrderID", "as": "od"}},
                {"$unwind": "$od"},
                {"$group": {
                    "_id": {"CustomerID": "$CustomerID", "CompanyName": "$CompanyName", "Country": "$Country"},
                    "total_spend": {
                        "$sum": {
                            "$multiply": [
                                {"$toDouble": "$od.UnitPrice"},
                                {"$toDouble": "$od.Quantity"},
                                {"$subtract": [1.0, "$od.Discount"]},
                            ]
                        }
                    },
                }},
                {"$project": {"_id": 0, "CustomerID": "$_id.CustomerID", "CompanyName": "$_id.CompanyName", "Country": "$_id.Country", "total_spend": 1}},
                {"$sort": {"total_spend": -1}},
                {"$limit": 10},
            ],
            output_columns=["CustomerID", "CompanyName", "Country", "total_spend"],
        )

    if template_id == "NW_R14":
        return MqlQuerySpec(
            template_id=template_id,
            collection="order details",
            mode="find",
            access_path_type="COMPOSITE_PK_POINT_FIND",
            access_path_detail="Composite _id point lookup on `order details`",
            find_filter={"OrderID": int(params["order_id"]), "ProductID": int(params["product_id"])},
            find_projection={"_id": 0, "OrderID": 1, "ProductID": 1, "UnitPrice": 1, "Quantity": 1, "Discount": 1},
            output_columns=["OrderID", "ProductID", "UnitPrice", "Quantity", "Discount"],
        )

    if template_id == "SUP_NW_BLOB_ASSOC":
        eid = int(params["employee_id"])
        r1_field = has_r1_ref_array(edges, "employeeterritories", "employees")
        if r1_field:
            return MqlQuerySpec(
                template_id=template_id,
                collection="employees",
                mode="aggregate",
                access_path_type="B1_R1_ASSOC_LEFT_JOIN",
                access_path_detail=f"B1 employees.{r1_field} LEFT JOIN parity + binary Photo byteSize",
                pipeline=[
                    {"$match": {"EmployeeID": eid}},
                    {"$unwind": {"path": f"${r1_field}", "preserveNullAndEmptyArrays": True}},
                    {"$project": {
                        "_id": 0,
                        "EmployeeID": 1,
                        "photo_bytes": {"$binarySize": "$Photo"},
                        "CustomerTypeID": None,
                    }},
                ],
                output_columns=["EmployeeID", "photo_bytes", "CustomerTypeID"],
            )
        return MqlQuerySpec(
            template_id=template_id,
            collection="employees",
            mode="aggregate",
            access_path_type=f"{strat}_ASSOC_LEFT_JOIN",
            access_path_detail="employees LEFT JOIN employeeterritories + binary Photo byteSize",
            pipeline=[
                {"$match": {"EmployeeID": eid}},
                {"$lookup": {"from": "employeeterritories", "localField": "EmployeeID", "foreignField": "EmployeeID", "as": "et"}},
                {"$unwind": {"path": "$et", "preserveNullAndEmptyArrays": True}},
                {"$project": {"_id": 0, "EmployeeID": 1, "photo_bytes": {"$binarySize": "$Photo"}, "CustomerTypeID": None}},
            ],
            output_columns=["EmployeeID", "photo_bytes", "CustomerTypeID"],
        )

    if template_id == "SUP_NW_COLLATION":
        return MqlQuerySpec(
            template_id=template_id,
            collection="customers",
            mode="find",
            access_path_type="COLLATION_PROBE_BINARY_FILTER",
            access_path_detail="MongoDB default binary comparison intentionally exposed vs utf8mb4_0900_ai_ci",
            find_filter={"Country": str(params["country"])},
            find_projection={"_id": 0, "CustomerID": 1, "CompanyName": 1, "Country": 1},
            find_sort=[("CustomerID", 1)],
            output_columns=["CustomerID", "CompanyName", "Country"],
        )

    raise KeyError(f"Unknown Northwind read template: {template_id}")
