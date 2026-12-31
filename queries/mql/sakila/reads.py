"""Manually authored MongoDB 8 read queries for Sakila (SAK_R01-SAK_R16 + SUP_SAK_GEOM, SUP_SAK_EMPTY_AGG)."""
from __future__ import annotations

from typing import Any

from queries.mql import MqlQuerySpec, has_embedded_edge, parse_utc_dt, plan_edge_map
from schema_mig.schema.models import SchemaMappingPlan


def build_sakila_read_query(
    template_id: str,
    params: dict[str, Any],
    plan: SchemaMappingPlan,
) -> MqlQuerySpec:
    edges = plan_edge_map(plan)
    strat = plan.strategy_id

    if template_id == "SAK_R01":
        return MqlQuerySpec(
            template_id=template_id,
            collection="customer",
            mode="find",
            access_path_type="ROOT_POINT_FIND",
            access_path_detail="Point lookup on customer root collection",
            find_filter={"customer_id": int(params["customer_id"])},
            find_projection={"_id": 0, "customer_id": 1, "first_name": 1, "last_name": 1, "email": 1, "active": 1, "store_id": 1, "address_id": 1},
            output_columns=["customer_id", "first_name", "last_name", "email", "active", "store_id", "address_id"],
        )

    if template_id == "SAK_R02":
        cid = int(params["customer_id"])
        emb_cust_rent = has_embedded_edge(edges, "rental", "customer")
        if emb_cust_rent:
            return MqlQuerySpec(
                template_id=template_id,
                collection="customer",
                mode="aggregate",
                access_path_type=f"{strat}_EMBEDDED_ACCESS",
                access_path_detail=f"Exploits customer.{emb_cust_rent}[] -> inventory -> film (saves 1 $lookup)",
                pipeline=[
                    {"$match": {"customer_id": cid}},
                    {"$unwind": f"${emb_cust_rent}"},
                    {"$sort": {f"{emb_cust_rent}.rental_date": -1}},
                    {"$limit": 20},
                    {"$lookup": {"from": "inventory", "localField": f"{emb_cust_rent}.inventory_id", "foreignField": "inventory_id", "as": "inv"}},
                    {"$unwind": "$inv"},
                    {"$lookup": {"from": "film", "localField": "inv.film_id", "foreignField": "film_id", "as": "film"}},
                    {"$unwind": "$film"},
                    {"$project": {
                        "_id": 0,
                        "customer_id": "$customer_id",
                        "last_name": "$last_name",
                        "rental_id": f"${emb_cust_rent}.rental_id",
                        "rental_date": f"${emb_cust_rent}.rental_date",
                        "return_date": f"${emb_cust_rent}.return_date",
                        "title": "$film.title",
                    }},
                ],
                output_columns=["customer_id", "last_name", "rental_id", "rental_date", "return_date", "title"],
            )
        return MqlQuerySpec(
            template_id=template_id,
            collection="rental",
            mode="aggregate",
            access_path_type=f"{strat}_LOOKUP_ACCESS",
            access_path_detail="Normalized rental -> customer, inventory -> film $lookup",
            pipeline=[
                {"$match": {"customer_id": cid}},
                {"$sort": {"rental_date": -1}},
                {"$limit": 20},
                {"$lookup": {"from": "customer", "localField": "customer_id", "foreignField": "customer_id", "as": "cust"}},
                {"$unwind": "$cust"},
                {"$lookup": {"from": "inventory", "localField": "inventory_id", "foreignField": "inventory_id", "as": "inv"}},
                {"$unwind": "$inv"},
                {"$lookup": {"from": "film", "localField": "inv.film_id", "foreignField": "film_id", "as": "film"}},
                {"$unwind": "$film"},
                {"$project": {
                    "_id": 0,
                    "customer_id": "$cust.customer_id",
                    "last_name": "$cust.last_name",
                    "rental_id": 1,
                    "rental_date": 1,
                    "return_date": 1,
                    "title": "$film.title",
                }},
            ],
            output_columns=["customer_id", "last_name", "rental_id", "rental_date", "return_date", "title"],
        )

    if template_id == "SAK_R03":
        cid = int(params["customer_id"])
        emb_cust_pmt = has_embedded_edge(edges, "payment", "customer")
        if emb_cust_pmt:
            return MqlQuerySpec(
                template_id=template_id,
                collection="customer",
                mode="aggregate",
                access_path_type=f"{strat}_EMBEDDED_ACCESS",
                access_path_detail=f"Exploits customer.{emb_cust_pmt}[] embedded payments (0 $lookup)",
                pipeline=[
                    {"$match": {"customer_id": cid}},
                    {"$unwind": f"${emb_cust_pmt}"},
                    {"$sort": {f"{emb_cust_pmt}.payment_date": -1}},
                    {"$limit": 25},
                    {"$project": {
                        "_id": 0,
                        "customer_id": "$customer_id",
                        "email": "$email",
                        "payment_id": f"${emb_cust_pmt}.payment_id",
                        "amount": f"${emb_cust_pmt}.amount",
                        "payment_date": f"${emb_cust_pmt}.payment_date",
                    }},
                ],
                output_columns=["customer_id", "email", "payment_id", "amount", "payment_date"],
            )
        return MqlQuerySpec(
            template_id=template_id,
            collection="payment",
            mode="aggregate",
            access_path_type=f"{strat}_LOOKUP_ACCESS",
            access_path_detail="Normalized payment -> customer $lookup",
            pipeline=[
                {"$match": {"customer_id": cid}},
                {"$sort": {"payment_date": -1}},
                {"$limit": 25},
                {"$lookup": {"from": "customer", "localField": "customer_id", "foreignField": "customer_id", "as": "cust"}},
                {"$unwind": "$cust"},
                {"$project": {"_id": 0, "customer_id": "$cust.customer_id", "email": "$cust.email", "payment_id": 1, "amount": 1, "payment_date": 1}},
            ],
            output_columns=["customer_id", "email", "payment_id", "amount", "payment_date"],
        )

    if template_id == "SAK_R04":
        return MqlQuerySpec(
            template_id=template_id,
            collection="film",
            mode="aggregate",
            access_path_type=f"{strat}_LOOKUP_ACCESS",
            access_path_detail="film -> language $lookup on language_id",
            pipeline=[
                {"$match": {"film_id": int(params["film_id"])}},
                {"$lookup": {"from": "language", "localField": "language_id", "foreignField": "language_id", "as": "lang"}},
                {"$unwind": "$lang"},
                {"$project": {"_id": 0, "film_id": 1, "title": 1, "rating": 1, "rental_rate": 1, "replacement_cost": 1, "language_name": "$lang.name"}},
            ],
            output_columns=["film_id", "title", "rating", "rental_rate", "replacement_cost", "language_name"],
        )

    if template_id == "SAK_R05":
        return MqlQuerySpec(
            template_id=template_id,
            collection="film",
            mode="aggregate",
            access_path_type="NULLABLE_FK_LEFT_LOOKUP",
            access_path_detail="film LEFT JOIN language on nullable original_language_id ($ifNull explicit None)",
            pipeline=[
                {"$match": {"rating": str(params["rating"])}},
                {"$sort": {"film_id": 1}},
                {"$limit": 50},
                {"$lookup": {"from": "language", "localField": "original_language_id", "foreignField": "language_id", "as": "ol"}},
                {"$unwind": {"path": "$ol", "preserveNullAndEmptyArrays": True}},
                {"$project": {"_id": 0, "film_id": 1, "title": 1, "original_language_name": {"$ifNull": ["$ol.name", None]}}},
            ],
            output_columns=["film_id", "title", "original_language_name"],
        )

    if template_id == "SAK_R06":
        return MqlQuerySpec(
            template_id=template_id,
            collection="film_actor",
            mode="aggregate",
            access_path_type="ASSOCIATION_LOOKUP",
            access_path_detail="film_actor -> film & actor $lookup",
            pipeline=[
                {"$match": {"film_id": int(params["film_id"])}},
                {"$lookup": {"from": "film", "localField": "film_id", "foreignField": "film_id", "as": "f"}},
                {"$unwind": "$f"},
                {"$lookup": {"from": "actor", "localField": "actor_id", "foreignField": "actor_id", "as": "a"}},
                {"$unwind": "$a"},
                {"$sort": {"a.last_name": 1, "a.first_name": 1}},
                {"$project": {"_id": 0, "film_id": "$f.film_id", "title": "$f.title", "actor_id": "$a.actor_id", "first_name": "$a.first_name", "last_name": "$a.last_name"}},
            ],
            output_columns=["film_id", "title", "actor_id", "first_name", "last_name"],
        )

    if template_id == "SAK_R07":
        return MqlQuerySpec(
            template_id=template_id,
            collection="film_category",
            mode="aggregate",
            access_path_type="ASSOCIATION_LOOKUP",
            access_path_detail="film_category -> category & film $lookup",
            pipeline=[
                {"$match": {"category_id": int(params["category_id"])}},
                {"$lookup": {"from": "category", "localField": "category_id", "foreignField": "category_id", "as": "c"}},
                {"$unwind": "$c"},
                {"$lookup": {"from": "film", "localField": "film_id", "foreignField": "film_id", "as": "f"}},
                {"$unwind": "$f"},
                {"$sort": {"f.rental_rate": -1, "f.title": 1}},
                {"$limit": 30},
                {"$project": {"_id": 0, "category_name": "$c.name", "film_id": "$f.film_id", "title": "$f.title", "rental_rate": "$f.rental_rate"}},
            ],
            output_columns=["category_name", "film_id", "title", "rental_rate"],
        )

    if template_id == "SAK_R08":
        fid = int(params["film_id"])
        emb_film_inv = has_embedded_edge(edges, "inventory", "film")
        if emb_film_inv:
            return MqlQuerySpec(
                template_id=template_id,
                collection="film",
                mode="aggregate",
                access_path_type=f"{strat}_EMBEDDED_ACCESS",
                access_path_detail=f"Exploits film.{emb_film_inv}[] + $lookup store",
                pipeline=[
                    {"$match": {"film_id": fid}},
                    {"$unwind": f"${emb_film_inv}"},
                    {"$lookup": {"from": "store", "localField": f"{emb_film_inv}.store_id", "foreignField": "store_id", "as": "st"}},
                    {"$unwind": "$st"},
                    {"$group": {"_id": {"store_id": f"${emb_film_inv}.store_id", "film_id": "$film_id", "title": "$title"}, "copies": {"$sum": 1}}},
                    {"$project": {"_id": 0, "store_id": "$_id.store_id", "film_id": "$_id.film_id", "title": "$_id.title", "copies": 1}},
                ],
                output_columns=["store_id", "film_id", "title", "copies"],
            )
        return MqlQuerySpec(
            template_id=template_id,
            collection="inventory",
            mode="aggregate",
            access_path_type=f"{strat}_LOOKUP_ACCESS",
            access_path_detail="Normalized inventory -> film & store $lookup",
            pipeline=[
                {"$match": {"film_id": fid}},
                {"$lookup": {"from": "film", "localField": "film_id", "foreignField": "film_id", "as": "f"}},
                {"$unwind": "$f"},
                {"$lookup": {"from": "store", "localField": "store_id", "foreignField": "store_id", "as": "st"}},
                {"$unwind": "$st"},
                {"$group": {"_id": {"store_id": "$store_id", "film_id": "$f.film_id", "title": "$f.title"}, "copies": {"$sum": 1}}},
                {"$project": {"_id": 0, "store_id": "$_id.store_id", "film_id": "$_id.film_id", "title": "$_id.title", "copies": 1}},
            ],
            output_columns=["store_id", "film_id", "title", "copies"],
        )

    if template_id == "SAK_R09":
        sid = int(params["store_id"])
        emb_addr_store = has_embedded_edge(edges, "store", "address")
        emb_city_ctry = has_embedded_edge(edges, "city", "country")
        if emb_addr_store and emb_city_ctry:
            return MqlQuerySpec(
                template_id=template_id,
                collection="address",
                mode="aggregate",
                access_path_type=f"{strat}_EMBEDDED_HYBRID_ACCESS",
                access_path_detail=f"Exploits address.{emb_addr_store}[] + country.{emb_city_ctry}[]",
                pipeline=[
                    {"$unwind": f"${emb_addr_store}"},
                    {"$match": {f"{emb_addr_store}.store_id": sid}},
                    {"$lookup": {"from": "staff", "localField": f"{emb_addr_store}.manager_staff_id", "foreignField": "staff_id", "as": "st"}},
                    {"$unwind": "$st"},
                    {"$lookup": {"from": "address", "localField": "st.address_id", "foreignField": "address_id", "as": "sta"}},
                    {"$unwind": "$sta"},
                    {"$lookup": {
                        "from": "country",
                        "let": {"cid": "$city_id"},
                        "pipeline": [
                            {"$unwind": f"${emb_city_ctry}"},
                            {"$match": {"$expr": {"$eq": [f"${emb_city_ctry}.city_id", "$$cid"]}}},
                            {"$project": {"_id": 0, "city": f"${emb_city_ctry}.city", "country": "$country"}},
                        ],
                        "as": "cc",
                    }},
                    {"$unwind": "$cc"},
                    {"$project": {
                        "_id": 0,
                        "store_id": f"${emb_addr_store}.store_id",
                        "staff_id": "$st.staff_id",
                        "last_name": "$st.last_name",
                        "store_addr": "$address",
                        "staff_addr": "$sta.address",
                        "city": "$cc.city",
                        "country": "$cc.country",
                    }},
                ],
                output_columns=["store_id", "staff_id", "last_name", "store_addr", "staff_addr", "city", "country"],
            )
        return MqlQuerySpec(
            template_id=template_id,
            collection="store",
            mode="aggregate",
            access_path_type=f"{strat}_LOOKUP_ACCESS",
            access_path_detail="store -> staff -> two distinct address lookups (sa, sta) -> city -> country",
            pipeline=[
                {"$match": {"store_id": sid}},
                {"$lookup": {"from": "staff", "localField": "manager_staff_id", "foreignField": "staff_id", "as": "st"}},
                {"$unwind": "$st"},
                {"$lookup": {"from": "address", "localField": "address_id", "foreignField": "address_id", "as": "sa"}},
                {"$unwind": "$sa"},
                {"$lookup": {"from": "address", "localField": "st.address_id", "foreignField": "address_id", "as": "sta"}},
                {"$unwind": "$sta"},
                {"$lookup": {"from": "city", "localField": "sa.city_id", "foreignField": "city_id", "as": "ci"}},
                {"$unwind": "$ci"},
                {"$lookup": {"from": "country", "localField": "ci.country_id", "foreignField": "country_id", "as": "co"}},
                {"$unwind": "$co"},
                {"$project": {
                    "_id": 0,
                    "store_id": 1,
                    "staff_id": "$st.staff_id",
                    "last_name": "$st.last_name",
                    "store_addr": "$sa.address",
                    "staff_addr": "$sta.address",
                    "city": "$ci.city",
                    "country": "$co.country",
                }},
            ],
            output_columns=["store_id", "staff_id", "last_name", "store_addr", "staff_addr", "city", "country"],
        )

    if template_id == "SAK_R10":
        stid = int(params["staff_id"])
        sdt = parse_utc_dt(params["start_date"])
        emb_staff_pmt = has_embedded_edge(edges, "payment", "staff")
        if emb_staff_pmt:
            return MqlQuerySpec(
                template_id=template_id,
                collection="staff",
                mode="aggregate",
                access_path_type=f"{strat}_EMBEDDED_ACCESS",
                access_path_detail=f"Exploits staff.{emb_staff_pmt}[] embedded payments -> store $lookup",
                pipeline=[
                    {"$match": {"staff_id": stid}},
                    {"$unwind": f"${emb_staff_pmt}"},
                    {"$match": {f"{emb_staff_pmt}.payment_date": {"$gte": sdt}}},
                    {"$lookup": {"from": "store", "localField": "store_id", "foreignField": "store_id", "as": "st"}},
                    {"$unwind": "$st"},
                    {"$group": {
                        "_id": {"staff_id": "$staff_id", "last_name": "$last_name", "store_id": "$st.store_id"},
                        "payment_cnt": {"$sum": 1},
                        "total_amount": {"$sum": f"${emb_staff_pmt}.amount"},
                    }},
                    {"$project": {"_id": 0, "staff_id": "$_id.staff_id", "last_name": "$_id.last_name", "store_id": "$_id.store_id", "payment_cnt": 1, "total_amount": 1}},
                ],
                output_columns=["staff_id", "last_name", "store_id", "payment_cnt", "total_amount"],
            )
        return MqlQuerySpec(
            template_id=template_id,
            collection="payment",
            mode="aggregate",
            access_path_type=f"{strat}_LOOKUP_ACCESS",
            access_path_detail="Normalized payment -> staff -> store $lookup",
            pipeline=[
                {"$match": {"staff_id": stid, "payment_date": {"$gte": sdt}}},
                {"$lookup": {"from": "staff", "localField": "staff_id", "foreignField": "staff_id", "as": "sf"}},
                {"$unwind": "$sf"},
                {"$lookup": {"from": "store", "localField": "sf.store_id", "foreignField": "store_id", "as": "st"}},
                {"$unwind": "$st"},
                {"$group": {
                    "_id": {"staff_id": "$sf.staff_id", "last_name": "$sf.last_name", "store_id": "$st.store_id"},
                    "payment_cnt": {"$sum": 1},
                    "total_amount": {"$sum": "$amount"},
                }},
                {"$project": {"_id": 0, "staff_id": "$_id.staff_id", "last_name": "$_id.last_name", "store_id": "$_id.store_id", "payment_cnt": 1, "total_amount": 1}},
            ],
            output_columns=["staff_id", "last_name", "store_id", "payment_cnt", "total_amount"],
        )

    if template_id == "SAK_R11":
        rid = int(params["rental_id"])
        emb_rent_pmt = has_embedded_edge(edges, "payment", "rental")
        if emb_rent_pmt:
            return MqlQuerySpec(
                template_id=template_id,
                collection="rental",
                mode="aggregate",
                access_path_type=f"{strat}_EMBEDDED_LEFT_JOIN",
                access_path_detail=f"Exploits rental.{emb_rent_pmt}[] with preserveNullAndEmptyArrays=true + staff $lookup",
                pipeline=[
                    {"$match": {"rental_id": rid}},
                    {"$lookup": {"from": "staff", "localField": "staff_id", "foreignField": "staff_id", "as": "st"}},
                    {"$unwind": "$st"},
                    {"$unwind": {"path": f"${emb_rent_pmt}", "preserveNullAndEmptyArrays": True}},
                    {"$project": {
                        "_id": 0,
                        "rental_id": 1,
                        "rental_date": 1,
                        "staff_id": 1,
                        "staff_name": "$st.last_name",
                        "payment_id": {"$ifNull": [f"${emb_rent_pmt}.payment_id", None]},
                        "amount": {"$ifNull": [f"${emb_rent_pmt}.amount", None]},
                    }},
                ],
                output_columns=["rental_id", "rental_date", "staff_id", "staff_name", "payment_id", "amount"],
            )
        return MqlQuerySpec(
            template_id=template_id,
            collection="rental",
            mode="aggregate",
            access_path_type=f"{strat}_LOOKUP_LEFT_JOIN",
            access_path_detail="rental -> staff + LEFT JOIN payment ($ifNull explicit None)",
            pipeline=[
                {"$match": {"rental_id": rid}},
                {"$lookup": {"from": "staff", "localField": "staff_id", "foreignField": "staff_id", "as": "st"}},
                {"$unwind": "$st"},
                {"$lookup": {"from": "payment", "localField": "rental_id", "foreignField": "rental_id", "as": "pmt"}},
                {"$unwind": {"path": "$pmt", "preserveNullAndEmptyArrays": True}},
                {"$project": {
                    "_id": 0,
                    "rental_id": 1,
                    "rental_date": 1,
                    "staff_id": 1,
                    "staff_name": "$st.last_name",
                    "payment_id": {"$ifNull": ["$pmt.payment_id", None]},
                    "amount": {"$ifNull": ["$pmt.amount", None]},
                }},
            ],
            output_columns=["rental_id", "rental_date", "staff_id", "staff_name", "payment_id", "amount"],
        )

    if template_id == "SAK_R12":
        cid = int(params["customer_id"])
        emb_city_ctry = has_embedded_edge(edges, "city", "country")
        if emb_city_ctry:
            return MqlQuerySpec(
                template_id=template_id,
                collection="customer",
                mode="aggregate",
                access_path_type=f"{strat}_EMBEDDED_HYBRID_ACCESS",
                access_path_detail=f"customer -> store + address + country.{emb_city_ctry}[] (saves 1 lookup)",
                pipeline=[
                    {"$match": {"customer_id": cid}},
                    {"$lookup": {"from": "store", "localField": "store_id", "foreignField": "store_id", "as": "st"}},
                    {"$unwind": "$st"},
                    {"$lookup": {"from": "address", "localField": "address_id", "foreignField": "address_id", "as": "addr"}},
                    {"$unwind": "$addr"},
                    {"$lookup": {
                        "from": "country",
                        "let": {"city_id": "$addr.city_id"},
                        "pipeline": [
                            {"$unwind": f"${emb_city_ctry}"},
                            {"$match": {"$expr": {"$eq": [f"${emb_city_ctry}.city_id", "$$city_id"]}}},
                            {"$project": {"_id": 0, "city": f"${emb_city_ctry}.city", "country": "$country"}},
                        ],
                        "as": "cc",
                    }},
                    {"$unwind": "$cc"},
                    {"$project": {
                        "_id": 0,
                        "customer_id": 1,
                        "first_name": 1,
                        "last_name": 1,
                        "store_id": "$st.store_id",
                        "address": "$addr.address",
                        "district": "$addr.district",
                        "city": "$cc.city",
                        "country": "$cc.country",
                    }},
                ],
                output_columns=["customer_id", "first_name", "last_name", "store_id", "address", "district", "city", "country"],
            )
        return MqlQuerySpec(
            template_id=template_id,
            collection="customer",
            mode="aggregate",
            access_path_type=f"{strat}_LOOKUP_ACCESS",
            access_path_detail="Normalized customer -> store, address -> city -> country $lookup",
            pipeline=[
                {"$match": {"customer_id": cid}},
                {"$lookup": {"from": "store", "localField": "store_id", "foreignField": "store_id", "as": "st"}},
                {"$unwind": "$st"},
                {"$lookup": {"from": "address", "localField": "address_id", "foreignField": "address_id", "as": "addr"}},
                {"$unwind": "$addr"},
                {"$lookup": {"from": "city", "localField": "addr.city_id", "foreignField": "city_id", "as": "ci"}},
                {"$unwind": "$ci"},
                {"$lookup": {"from": "country", "localField": "ci.country_id", "foreignField": "country_id", "as": "co"}},
                {"$unwind": "$co"},
                {"$project": {
                    "_id": 0,
                    "customer_id": 1,
                    "first_name": 1,
                    "last_name": 1,
                    "store_id": "$st.store_id",
                    "address": "$addr.address",
                    "district": "$addr.district",
                    "city": "$ci.city",
                    "country": "$co.country",
                }},
            ],
            output_columns=["customer_id", "first_name", "last_name", "store_id", "address", "district", "city", "country"],
        )

    if template_id == "SAK_R13":
        sdt = parse_utc_dt(params["start_date"])
        return MqlQuerySpec(
            template_id=template_id,
            collection="payment",
            mode="aggregate",
            access_path_type=f"{strat}_LOOKUP_ACCESS",
            access_path_detail="payment -> rental -> inventory -> film -> film_category -> category 6-table join",
            pipeline=[
                {"$match": {"payment_date": {"$gte": sdt}, "rental_id": {"$ne": None}}},
                {"$lookup": {"from": "rental", "localField": "rental_id", "foreignField": "rental_id", "as": "r"}},
                {"$unwind": "$r"},
                {"$lookup": {"from": "inventory", "localField": "r.inventory_id", "foreignField": "inventory_id", "as": "i"}},
                {"$unwind": "$i"},
                {"$lookup": {"from": "film_category", "localField": "i.film_id", "foreignField": "film_id", "as": "fc"}},
                {"$unwind": "$fc"},
                {"$lookup": {"from": "category", "localField": "fc.category_id", "foreignField": "category_id", "as": "cat"}},
                {"$unwind": "$cat"},
                {"$group": {"_id": "$cat.name", "rental_cnt": {"$sum": 1}, "revenue": {"$sum": "$amount"}}},
                {"$project": {"_id": 0, "category_name": "$_id", "rental_cnt": 1, "revenue": 1}},
                {"$sort": {"revenue": -1}},
                {"$limit": 10},
            ],
            output_columns=["category_name", "rental_cnt", "revenue"],
        )

    if template_id == "SAK_R14":
        return MqlQuerySpec(
            template_id=template_id,
            collection="rental",
            mode="aggregate",
            access_path_type=f"{strat}_LOOKUP_ACCESS",
            access_path_detail="rental (return_date == null) -> customer & inventory -> film",
            pipeline=[
                {"$match": {"return_date": None}},
                {"$sort": {"rental_date": 1}},
                {"$limit": 40},
                {"$lookup": {"from": "customer", "localField": "customer_id", "foreignField": "customer_id", "as": "c"}},
                {"$unwind": "$c"},
                {"$lookup": {"from": "inventory", "localField": "inventory_id", "foreignField": "inventory_id", "as": "i"}},
                {"$unwind": "$i"},
                {"$lookup": {"from": "film", "localField": "i.film_id", "foreignField": "film_id", "as": "f"}},
                {"$unwind": "$f"},
                {"$project": {"_id": 0, "rental_id": 1, "rental_date": 1, "customer_id": "$c.customer_id", "last_name": "$c.last_name", "title": "$f.title"}},
            ],
            output_columns=["rental_id", "rental_date", "customer_id", "last_name", "title"],
        )

    if template_id == "SAK_R15":
        sdt = parse_utc_dt(params["start_date"])
        edt = parse_utc_dt(params["end_date"])
        emb_staff_pmt = has_embedded_edge(edges, "payment", "staff")
        if emb_staff_pmt:
            return MqlQuerySpec(
                template_id=template_id,
                collection="staff",
                mode="aggregate",
                access_path_type=f"{strat}_EMBEDDED_ACCESS",
                access_path_detail=f"Exploits staff.{emb_staff_pmt}[] -> store (saves 1 $lookup, exact Decimal128 round scale 6)",
                pipeline=[
                    {"$unwind": f"${emb_staff_pmt}"},
                    {"$match": {f"{emb_staff_pmt}.payment_date": {"$gte": sdt, "$lt": edt}}},
                    {"$lookup": {"from": "store", "localField": "store_id", "foreignField": "store_id", "as": "st"}},
                    {"$unwind": "$st"},
                    {"$group": {
                        "_id": "$st.store_id",
                        "tx_count": {"$sum": 1},
                        "total_revenue": {"$sum": f"${emb_staff_pmt}.amount"},
                        "avg_raw": {"$avg": f"${emb_staff_pmt}.amount"},
                    }},
                    {"$project": {"_id": 0, "store_id": "$_id", "tx_count": 1, "total_revenue": 1, "avg_payment": {"$round": ["$avg_raw", 6]}}},
                    {"$sort": {"store_id": 1}},
                ],
                output_columns=["store_id", "tx_count", "total_revenue", "avg_payment"],
            )
        return MqlQuerySpec(
            template_id=template_id,
            collection="payment",
            mode="aggregate",
            access_path_type=f"{strat}_LOOKUP_ACCESS",
            access_path_detail="Normalized payment -> staff -> store + $round(avg, 6)",
            pipeline=[
                {"$match": {"payment_date": {"$gte": sdt, "$lt": edt}}},
                {"$lookup": {"from": "staff", "localField": "staff_id", "foreignField": "staff_id", "as": "sf"}},
                {"$unwind": "$sf"},
                {"$lookup": {"from": "store", "localField": "sf.store_id", "foreignField": "store_id", "as": "st"}},
                {"$unwind": "$st"},
                {"$group": {"_id": "$st.store_id", "tx_count": {"$sum": 1}, "total_revenue": {"$sum": "$amount"}, "avg_raw": {"$avg": "$amount"}}},
                {"$project": {"_id": 0, "store_id": "$_id", "tx_count": 1, "total_revenue": 1, "avg_payment": {"$round": ["$avg_raw", 6]}}},
                {"$sort": {"store_id": 1}},
            ],
            output_columns=["store_id", "tx_count", "total_revenue", "avg_payment"],
        )

    if template_id == "SAK_R16":
        min_f = int(params["min_films"])
        return MqlQuerySpec(
            template_id=template_id,
            collection="film_actor",
            mode="aggregate",
            access_path_type="ASSOCIATION_HAVING_GROUP",
            access_path_detail="film_actor -> actor & film $group + HAVING film_cnt >= min_films",
            pipeline=[
                {"$lookup": {"from": "actor", "localField": "actor_id", "foreignField": "actor_id", "as": "a"}},
                {"$unwind": "$a"},
                {"$lookup": {"from": "film", "localField": "film_id", "foreignField": "film_id", "as": "f"}},
                {"$unwind": "$f"},
                {"$group": {
                    "_id": {"actor_id": "$a.actor_id", "first_name": "$a.first_name", "last_name": "$a.last_name"},
                    "film_cnt": {"$sum": 1},
                    "avg_raw": {"$avg": "$f.rental_rate"},
                }},
                {"$match": {"film_cnt": {"$gte": min_f}}},
                {"$project": {
                    "_id": 0,
                    "actor_id": "$_id.actor_id",
                    "first_name": "$_id.first_name",
                    "last_name": "$_id.last_name",
                    "film_cnt": 1,
                    "avg_rate": {"$round": ["$avg_raw", 6]},
                }},
                {"$sort": {"film_cnt": -1, "actor_id": 1}},
                {"$limit": 20},
            ],
            output_columns=["actor_id", "first_name", "last_name", "film_cnt", "avg_rate"],
        )

    if template_id == "SUP_SAK_GEOM":
        return MqlQuerySpec(
            template_id=template_id,
            collection="address",
            mode="aggregate",
            access_path_type="GEOMETRY_WKB_ENVELOPE_CHECK",
            access_path_detail="Reads lossless SRID + raw WKB from address.location envelope",
            pipeline=[
                {"$match": {"address_id": int(params["address_id"])}},
                {"$project": {"_id": 0, "address_id": 1, "srid": "$location.srid", "wkb": "$location.wkb"}},
            ],
            output_columns=["address_id", "srid", "wkb"],
        )

    if template_id == "SUP_SAK_EMPTY_AGG":
        cid = int(params["customer_id"])
        return MqlQuerySpec(
            template_id=template_id,
            collection="payment",
            mode="aggregate",
            access_path_type="EMPTY_AGG_SCALAR_FACET",
            access_path_detail="Uses $facet so 0 matched payments emits SQL scalar row {cnt:0, nonnull:0, total:null}",
            pipeline=[
                {"$match": {"customer_id": cid}},
                {"$facet": {
                    "agg": [
                        {"$group": {
                            "_id": None,
                            "cnt": {"$sum": 1},
                            "nonnull_rental_cnt": {"$sum": {"$cond": [{"$ne": ["$rental_id", None]}, 1, 0]}},
                            "total_amount": {"$sum": "$amount"},
                        }}
                    ]
                }},
                {"$project": {
                    "_id": 0,
                    "cnt": {"$cond": [{"$eq": [{"$size": "$agg"}, 0]}, 0, {"$arrayElemAt": ["$agg.cnt", 0]}]},
                    "nonnull_rental_cnt": {"$cond": [{"$eq": [{"$size": "$agg"}, 0]}, 0, {"$arrayElemAt": ["$agg.nonnull_rental_cnt", 0]}]},
                    "total_amount": {"$cond": [{"$eq": [{"$size": "$agg"}, 0]}, None, {"$arrayElemAt": ["$agg.total_amount", 0]}]},
                }},
            ],
            output_columns=["cnt", "nonnull_rental_cnt", "total_amount"],
        )

    raise KeyError(f"Unknown Sakila read template: {template_id}")
