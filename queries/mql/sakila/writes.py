"""Manually authored MongoDB 8 mutation handlers for Sakila (SAK_W01-SAK_W08)."""
from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from pymongo.database import Database

from queries.mql import (
    has_embedded_edge,
    init_collection_embedded_arrays,
    parse_dec128,
    plan_edge_map,
)
from schema_mig.migration.consistency import (
    apply_delete_child,
    apply_insert_child,
    apply_update_nonduplicated_field,
)
from schema_mig.schema.models import SchemaMappingPlan


class SakilaConstraintError(ValueError):
    """Raised when an application-layer FK RESTRICT or unique constraint blocks a write."""


def apply_sakila_write(
    template_id: str,
    params: dict[str, Any],
    db: Database[dict[str, Any]],
    plan: SchemaMappingPlan,
    *,
    deterministic_now_utc: datetime | None = None,
    assigned_auto_id: int | None = None,
) -> dict[str, Any]:
    edges = plan_edge_map(plan)
    now_dt = deterministic_now_utc or datetime.now(UTC)

    if template_id == "SAK_W01":
        if assigned_auto_id is None:
            raise ValueError("SAK_W01 requires assigned_auto_id for rental AUTO_INCREMENT parity")
        iid = int(params["inventory_id"])
        cid = int(params["customer_id"])
        sid = int(params["staff_id"])
        if not db["inventory"].find_one({"inventory_id": iid}, {"_id": 1}):
            raise SakilaConstraintError(f"FK_MISSING_PARENT inventory({iid})")
        if not db["customer"].find_one({"customer_id": cid}, {"_id": 1}):
            raise SakilaConstraintError(f"FK_MISSING_PARENT customer({cid})")
        if not db["staff"].find_one({"staff_id": sid}, {"_id": 1}):
            raise SakilaConstraintError(f"FK_MISSING_PARENT staff({sid})")

        # Emulate Sakila `rental_date` BEFORE INSERT trigger (SET NEW.rental_date = NOW()) & last_update
        doc = {
            "_id": {"t": "rental", "pk": int(assigned_auto_id)},
            "rental_id": int(assigned_auto_id),
            "rental_date": now_dt,
            "inventory_id": iid,
            "customer_id": cid,
            "return_date": None,
            "staff_id": sid,
            "last_update": now_dt,
            "__ref_inventory_id": {"t": "inventory", "pk": iid},
            "__ref_customer_id": {"t": "customer", "pk": cid},
            "__ref_staff_id": {"t": "staff", "pk": sid},
        }
        init_collection_embedded_arrays(doc, "rental", plan)
        db["rental"].insert_one(doc)
        writes = 1
        for ptab, pkv in (("customer", cid), ("inventory", iid), ("staff", sid)):
            arr = has_embedded_edge(edges, "rental", ptab)
            if arr:
                apply_insert_child(db, parent_collection=ptab, parent_id={"t": ptab, "pk": pkv}, array_field=arr, child_doc=doc, child_root_collection=None)
                writes += 1
        return {"template_id": template_id, "logical_affected_rows": 1, "physical_writes_executed": writes, "affected_pk": int(assigned_auto_id)}

    if template_id == "SAK_W02":
        rid = int(params["rental_id"])
        existing = db["rental"].find_one({"rental_id": rid})
        if not existing:
            return {"template_id": template_id, "logical_affected_rows": 0, "physical_writes_executed": 0, "affected_pk": rid}
        from queries.mql import parse_utc_dt
        new_rd = parse_utc_dt(params["return_date"])
        old_rd = existing.get("return_date")
        if old_rd is not None and old_rd.tzinfo is None:
            old_rd = old_rd.replace(tzinfo=UTC)
        if old_rd == new_rd:
            return {"template_id": template_id, "logical_affected_rows": 0, "physical_writes_executed": 0, "affected_pk": rid}
        upd = {"return_date": new_rd, "last_update": now_dt}
        res = apply_update_nonduplicated_field(db, target_collection="rental", doc_id=existing["_id"], updates=upd)
        writes = res["physical_writes_executed"]
        for ptab, fk in (("customer", "customer_id"), ("inventory", "inventory_id"), ("staff", "staff_id")):
            arr = has_embedded_edge(edges, "rental", ptab)
            if arr and existing.get(fk) is not None:
                db[ptab].update_one(
                    {"_id": {"t": ptab, "pk": existing[fk]}},
                    {"$set": {f"{arr}.$[el].{k}": v for k, v in upd.items()}},
                    array_filters=[{"el._id": existing["_id"]}],
                )
                writes += 1
        return {"template_id": template_id, "logical_affected_rows": res["modified"], "physical_writes_executed": writes, "affected_pk": rid}

    if template_id == "SAK_W03":
        if assigned_auto_id is None:
            raise ValueError("SAK_W03 requires assigned_auto_id for payment AUTO_INCREMENT parity")
        cid = int(params["customer_id"])
        sid = int(params["staff_id"])
        rid = int(params["rental_id"]) if params.get("rental_id") is not None else None
        if not db["customer"].find_one({"customer_id": cid}, {"_id": 1}):
            raise SakilaConstraintError(f"FK_MISSING_PARENT customer({cid})")
        if not db["staff"].find_one({"staff_id": sid}, {"_id": 1}):
            raise SakilaConstraintError(f"FK_MISSING_PARENT staff({sid})")
        if rid is not None and not db["rental"].find_one({"rental_id": rid}, {"_id": 1}):
            raise SakilaConstraintError(f"FK_MISSING_PARENT rental({rid})")

        # Emulate Sakila `payment_date` BEFORE INSERT trigger (SET NEW.payment_date = NOW())
        doc = {
            "_id": {"t": "payment", "pk": int(assigned_auto_id)},
            "payment_id": int(assigned_auto_id),
            "customer_id": cid,
            "staff_id": sid,
            "rental_id": rid,
            "amount": parse_dec128(params["amount"], scale=2),
            "payment_date": now_dt,
            "last_update": now_dt,
            "__ref_customer_id": {"t": "customer", "pk": cid},
            "__ref_staff_id": {"t": "staff", "pk": sid},
            "__ref_rental_id": {"t": "rental", "pk": rid} if rid is not None else None,
        }
        init_collection_embedded_arrays(doc, "payment", plan)
        db["payment"].insert_one(doc)
        writes = 1
        for ptab, pkv in (("customer", cid), ("staff", sid), ("rental", rid)):
            arr = has_embedded_edge(edges, "payment", ptab)
            if arr and pkv is not None:
                apply_insert_child(db, parent_collection=ptab, parent_id={"t": ptab, "pk": pkv}, array_field=arr, child_doc=doc, child_root_collection=None)
                writes += 1
        return {"template_id": template_id, "logical_affected_rows": 1, "physical_writes_executed": writes, "affected_pk": int(assigned_auto_id)}

    if template_id == "SAK_W04":
        pid = int(params["payment_id"])
        existing = db["payment"].find_one({"payment_id": pid})
        if not existing:
            return {"template_id": template_id, "logical_affected_rows": 0, "physical_writes_executed": 0, "affected_pk": pid}
        new_amt = parse_dec128(params["amount"], scale=2)
        if existing.get("amount") == new_amt:
            return {"template_id": template_id, "logical_affected_rows": 0, "physical_writes_executed": 0, "affected_pk": pid}
        upd = {"amount": new_amt, "last_update": now_dt}
        res = apply_update_nonduplicated_field(db, target_collection="payment", doc_id=existing["_id"], updates=upd)
        writes = res["physical_writes_executed"]
        for ptab, fk in (("customer", "customer_id"), ("staff", "staff_id"), ("rental", "rental_id")):
            arr = has_embedded_edge(edges, "payment", ptab)
            if arr and existing.get(fk) is not None:
                db[ptab].update_one(
                    {"_id": {"t": ptab, "pk": existing[fk]}},
                    {"$set": {f"{arr}.$[el].{k}": v for k, v in upd.items()}},
                    array_filters=[{"el._id": existing["_id"]}],
                )
                writes += 1
        return {"template_id": template_id, "logical_affected_rows": res["modified"], "physical_writes_executed": writes, "affected_pk": pid}

    if template_id == "SAK_W05":
        fid = int(params["film_id"])
        existing = db["film"].find_one({"film_id": fid})
        if not existing:
            return {"template_id": template_id, "logical_affected_rows": 0, "physical_writes_executed": 0, "affected_pk": fid}
        new_rr = parse_dec128(params["rental_rate"], scale=2)
        if existing.get("rental_rate") == new_rr:
            return {"template_id": template_id, "logical_affected_rows": 0, "physical_writes_executed": 0, "affected_pk": fid}
        upd = {"rental_rate": new_rr, "last_update": now_dt}
        res = apply_update_nonduplicated_field(db, target_collection="film", doc_id=existing["_id"], updates=upd)
        writes = res["physical_writes_executed"]
        # In B1 film->language can appear under language.film_by_language_id[] or film_by_original_language_id[]
        for r in plan.relationships:
            if r.child_table.lower() == "film" and r.mapping_type in ("EMBED_MANY", "DUPLICATED_EMBEDDING"):
                arr = r.target_field_path.split(".")[-1].removesuffix("[]")
                fk_c = r.fk_columns[0]
                if existing.get(fk_c) is not None:
                    db[r.parent_table.lower()].update_one(
                        {"_id": {"t": r.parent_table.lower(), "pk": existing[fk_c]}},
                        {"$set": {f"{arr}.$[el].{k}": v for k, v in upd.items()}},
                        array_filters=[{"el._id": existing["_id"]}],
                    )
                    writes += 1
        return {"template_id": template_id, "logical_affected_rows": res["modified"], "physical_writes_executed": writes, "affected_pk": fid}

    if template_id == "SAK_W06":
        cid = int(params["customer_id"])
        existing = db["customer"].find_one({"customer_id": cid})
        if not existing:
            return {"template_id": template_id, "logical_affected_rows": 0, "physical_writes_executed": 0, "affected_pk": cid}
        new_em = str(params["email"])
        if existing.get("email") == new_em:
            return {"template_id": template_id, "logical_affected_rows": 0, "physical_writes_executed": 0, "affected_pk": cid}
        upd = {"email": new_em, "last_update": now_dt}
        res = apply_update_nonduplicated_field(db, target_collection="customer", doc_id=existing["_id"], updates=upd)
        writes = res["physical_writes_executed"]
        for ptab, fk in (("address", "address_id"), ("store", "store_id")):
            arr = has_embedded_edge(edges, "customer", ptab)
            if arr and existing.get(fk) is not None:
                db[ptab].update_one(
                    {"_id": {"t": ptab, "pk": existing[fk]}},
                    {"$set": {f"{arr}.$[el].{k}": v for k, v in upd.items()}},
                    array_filters=[{"el._id": existing["_id"]}],
                )
                writes += 1
        return {"template_id": template_id, "logical_affected_rows": res["modified"], "physical_writes_executed": writes, "affected_pk": cid}

    if template_id == "SAK_W07":
        pid = int(params["payment_id"])
        existing = db["payment"].find_one({"payment_id": pid})
        if not existing:
            return {"template_id": template_id, "logical_affected_rows": 0, "physical_writes_executed": 0, "affected_pk": pid}
        r = db["payment"].delete_one({"_id": existing["_id"]})
        writes = r.deleted_count
        for ptab, fk in (("customer", "customer_id"), ("staff", "staff_id"), ("rental", "rental_id")):
            arr = has_embedded_edge(edges, "payment", ptab)
            if arr and existing.get(fk) is not None:
                apply_delete_child(db, parent_collection=ptab, parent_id={"t": ptab, "pk": existing[fk]}, array_field=arr, child_id=existing["_id"], child_root_collection=None)
                writes += 1
        return {"template_id": template_id, "logical_affected_rows": r.deleted_count, "physical_writes_executed": writes, "affected_pk": pid}

    if template_id == "SAK_W08":
        rid = int(params["rental_id"])
        existing = db["rental"].find_one({"rental_id": rid})
        if not existing:
            return {"template_id": template_id, "logical_affected_rows": 0, "physical_writes_executed": 0, "affected_pk": rid}
        # Emulate `fk_payment_rental ON DELETE SET NULL` on payment root + duplicated staff/customer copies!
        pmts = list(db["payment"].find({"rental_id": rid}))
        writes = 0
        if pmts:
            db["payment"].update_many({"rental_id": rid}, {"$set": {"rental_id": None, "__ref_rental_id": None}})
            writes += len(pmts)
            for pmt in pmts:
                for ptab, fk in (("customer", "customer_id"), ("staff", "staff_id")):
                    arr_p = has_embedded_edge(edges, "payment", ptab)
                    if arr_p and pmt.get(fk) is not None:
                        db[ptab].update_one(
                            {"_id": {"t": ptab, "pk": pmt[fk]}},
                            {"$set": {f"{arr_p}.$[el].rental_id": None, f"{arr_p}.$[el].__ref_rental_id": None}},
                            array_filters=[{"el._id": pmt["_id"]}],
                        )
                        writes += 1
        r = db["rental"].delete_one({"_id": existing["_id"]})
        writes += r.deleted_count
        for ptab, fk in (("customer", "customer_id"), ("inventory", "inventory_id"), ("staff", "staff_id")):
            arr = has_embedded_edge(edges, "rental", ptab)
            if arr and existing.get(fk) is not None:
                apply_delete_child(db, parent_collection=ptab, parent_id={"t": ptab, "pk": existing[fk]}, array_field=arr, child_id=existing["_id"], child_root_collection=None)
                writes += 1
        return {"template_id": template_id, "logical_affected_rows": r.deleted_count, "physical_writes_executed": writes, "affected_pk": rid}

    raise KeyError(f"Unknown Sakila write template: {template_id}")
