"""Manually authored MongoDB 8 mutation handlers for Northwind (NW_W01-NW_W08)."""
from __future__ import annotations

from datetime import datetime
from typing import Any

from pymongo.database import Database

from queries.mql import (
    has_embedded_edge,
    init_collection_embedded_arrays,
    parse_dec128,
    parse_utc_dt,
    plan_edge_map,
)
from schema_mig.migration.consistency import (
    apply_delete_child,
    apply_insert_child,
    apply_update_nonduplicated_field,
)
from schema_mig.schema.models import SchemaMappingPlan


class ConstraintViolationError(ValueError):
    """Raised when an application-layer FK RESTRICT or uniqueness rule rejects a mutation."""


def apply_northwind_write(
    template_id: str,
    params: dict[str, Any],
    db: Database[dict[str, Any]],
    plan: SchemaMappingPlan,
    *,
    deterministic_now_utc: datetime | None = None,
    assigned_auto_id: int | None = None,
) -> dict[str, Any]:
    _ = deterministic_now_utc
    edges = plan_edge_map(plan)

    if template_id == "NW_W01":
        if assigned_auto_id is None:
            raise ValueError("NW_W01 requires synchronized assigned_auto_id for OrderID AUTO_INCREMENT parity")
        cid = str(params["customer_id"])
        eid = int(params["employee_id"])
        sid = int(params["shipper_id"])
        # App-layer FK checks matching MySQL RESTRICT
        if not db["customers"].find_one({"CustomerID": cid}, {"_id": 1}):
            raise ConstraintViolationError(f"FK_MISSING_PARENT customers({cid})")
        if not db["employees"].find_one({"EmployeeID": eid}, {"_id": 1}):
            raise ConstraintViolationError(f"FK_MISSING_PARENT employees({eid})")
        if not db["shippers"].find_one({"ShipperID": sid}, {"_id": 1}):
            raise ConstraintViolationError(f"FK_MISSING_PARENT shippers({sid})")

        doc = {
            "_id": {"t": "orders", "pk": int(assigned_auto_id)},
            "OrderID": int(assigned_auto_id),
            "CustomerID": cid,
            "EmployeeID": eid,
            "OrderDate": parse_utc_dt(params["order_date"]),
            "RequiredDate": None,
            "ShippedDate": None,
            "ShipVia": sid,
            "Freight": parse_dec128(params["freight"], scale=4),
            "ShipName": None,
            "ShipAddress": None,
            "ShipCity": None,
            "ShipRegion": None,
            "ShipPostalCode": None,
            "ShipCountry": str(params["ship_country"]),
            "__ref_CustomerID": {"t": "customers", "pk": cid},
            "__ref_EmployeeID": {"t": "employees", "pk": eid},
            "__ref_ShipVia": {"t": "shippers", "pk": sid},
        }
        init_collection_embedded_arrays(doc, "orders", plan)
        writes = 0
        # Insert root collection doc if B1 orders->customers/employees/shippers aren't dropping root
        db["orders"].insert_one(doc)
        writes += 1
        for ptab, pk_v in (("customers", cid), ("employees", eid), ("shippers", sid)):
            arr = has_embedded_edge(edges, "orders", ptab)
            if arr:
                apply_insert_child(
                    db,
                    parent_collection=ptab,
                    parent_id={"t": ptab, "pk": pk_v},
                    array_field=arr,
                    child_doc=doc,
                    child_root_collection=None,
                )
                writes += 1
        return {"template_id": template_id, "logical_affected_rows": 1, "physical_writes_executed": writes, "affected_pk": int(assigned_auto_id)}

    if template_id == "NW_W02":
        oid = int(params["order_id"])
        pid = int(params["product_id"])
        if not db["orders"].find_one({"OrderID": oid}, {"_id": 1}):
            raise ConstraintViolationError(f"FK_MISSING_PARENT orders({oid})")
        if not db["products"].find_one({"ProductID": pid}, {"_id": 1}):
            raise ConstraintViolationError(f"FK_MISSING_PARENT products({pid})")
        doc = {
            "_id": {"t": "order details", "pk": [oid, pid]},
            "OrderID": oid,
            "ProductID": pid,
            "UnitPrice": parse_dec128(params["unit_price"], scale=4),
            "Quantity": int(params["quantity"]),
            "Discount": float(params["discount"]),
            "__ref_OrderID": {"t": "orders", "pk": oid},
            "__ref_ProductID": {"t": "products", "pk": pid},
        }
        db["order details"].insert_one(doc)
        return {"template_id": template_id, "logical_affected_rows": 1, "physical_writes_executed": 1, "affected_pk": [oid, pid]}

    if template_id == "NW_W03":
        oid = int(params["order_id"])
        existing = db["orders"].find_one({"OrderID": oid})
        if not existing:
            return {"template_id": template_id, "logical_affected_rows": 0, "physical_writes_executed": 0, "affected_pk": oid}
        upd = {"ShippedDate": parse_utc_dt(params["shipped_date"]), "Freight": parse_dec128(params["freight"], scale=4)}
        res = apply_update_nonduplicated_field(db, target_collection="orders", doc_id=existing["_id"], updates=upd)
        writes = res["physical_writes_executed"]
        for ptab, fk_col in (("customers", "CustomerID"), ("employees", "EmployeeID"), ("shippers", "ShipVia")):
            arr = has_embedded_edge(edges, "orders", ptab)
            if arr and existing.get(fk_col) is not None:
                db[ptab].update_one(
                    {"_id": {"t": ptab, "pk": existing[fk_col]}},
                    {"$set": {f"{arr}.$[el].{k}": v for k, v in upd.items()}},
                    array_filters=[{"el._id": existing["_id"]}],
                )
                writes += 1
        return {"template_id": template_id, "logical_affected_rows": res["modified"], "physical_writes_executed": writes, "affected_pk": oid}

    if template_id == "NW_W04":
        oid = int(params["order_id"])
        pid = int(params["product_id"])
        r = db["order details"].update_one(
            {"OrderID": oid, "ProductID": pid},
            {"$set": {"Quantity": int(params["quantity"]), "Discount": float(params["discount"])}},
        )
        return {"template_id": template_id, "logical_affected_rows": r.modified_count, "physical_writes_executed": 1 if r.matched_count else 0, "affected_pk": [oid, pid]}

    if template_id == "NW_W05":
        pid = int(params["product_id"])
        existing = db["products"].find_one({"ProductID": pid})
        if not existing:
            return {"template_id": template_id, "logical_affected_rows": 0, "physical_writes_executed": 0, "affected_pk": pid}
        upd = {"UnitsInStock": int(params["units_in_stock"]), "UnitPrice": parse_dec128(params["unit_price"], scale=4)}
        res = apply_update_nonduplicated_field(db, target_collection="products", doc_id=existing["_id"], updates=upd)
        writes = res["physical_writes_executed"]
        for ptab, fk_col in (("categories", "CategoryID"), ("suppliers", "SupplierID")):
            arr = has_embedded_edge(edges, "products", ptab)
            if arr and existing.get(fk_col) is not None:
                db[ptab].update_one(
                    {"_id": {"t": ptab, "pk": existing[fk_col]}},
                    {"$set": {f"{arr}.$[el].{k}": v for k, v in upd.items()}},
                    array_filters=[{"el._id": existing["_id"]}],
                )
                writes += 1
        return {"template_id": template_id, "logical_affected_rows": res["modified"], "physical_writes_executed": writes, "affected_pk": pid}

    if template_id == "NW_W06":
        cid = str(params["customer_id"])
        res = apply_update_nonduplicated_field(
            db,
            target_collection="customers",
            doc_id={"t": "customers", "pk": cid},
            updates={"ContactName": str(params["contact_name"])},
        )
        return {"template_id": template_id, "logical_affected_rows": res["modified"], "physical_writes_executed": 1 if res["matched"] else 0, "affected_pk": cid}

    if template_id == "NW_W07":
        oid = int(params["order_id"])
        pid = int(params["product_id"])
        r = db["order details"].delete_one({"OrderID": oid, "ProductID": pid})
        return {"template_id": template_id, "logical_affected_rows": r.deleted_count, "physical_writes_executed": 1 if r.deleted_count else 0, "affected_pk": [oid, pid]}

    if template_id == "NW_W08":
        oid = int(params["order_id"])
        existing = db["orders"].find_one({"OrderID": oid})
        if not existing:
            return {"template_id": template_id, "logical_affected_rows": 0, "physical_writes_executed": 0, "affected_pk": oid}
        if db["order details"].find_one({"OrderID": oid}, {"_id": 1}):
            raise ConstraintViolationError(f"FK_RESTRICT_CHILD_EXISTS order details(OrderID={oid})")
        r = db["orders"].delete_one({"_id": existing["_id"]})
        writes = r.deleted_count
        for ptab, fk_col in (("customers", "CustomerID"), ("employees", "EmployeeID"), ("shippers", "ShipVia")):
            arr = has_embedded_edge(edges, "orders", ptab)
            if arr and existing.get(fk_col) is not None:
                apply_delete_child(
                    db,
                    parent_collection=ptab,
                    parent_id={"t": ptab, "pk": existing[fk_col]},
                    array_field=arr,
                    child_id=existing["_id"],
                    child_root_collection=None,
                )
                writes += 1
        return {"template_id": template_id, "logical_affected_rows": r.deleted_count, "physical_writes_executed": writes, "affected_pk": oid}

    raise KeyError(f"Unknown Northwind write template: {template_id}")
