"""Deterministic seeded SQL workload generator.

Generates reproducible operation schedules from real keys sampled from MySQL 8.4
for:
- read_heavy (90% reads / 10% writes)
- balanced   (50% reads / 50% writes)
- write_heavy (20% reads / 80% writes)
- analytical (100% read-only analytical/aggregation/multi-table joins)

Also supports `fitting`, `heldout`, `drift_a`, `drift_b`, `drift_c`, and `smoke` splits.
All synthetic inserts/deletes use tracked fresh keys so deletes respect FK constraints
and never touch unrelated canonical records.
"""
from __future__ import annotations

import random
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any

import pymysql

from schema_mig.workloads.models import (
    DatasetSplit,
    ScheduledOperation,
    SqlTemplate,
    WorkloadMixName,
)
from schema_mig.workloads.templates import get_templates_for_family


def _sql_lit(val: Any) -> str:
    """Safely format a Python scalar as a deterministic MySQL literal."""
    if val is None:
        return "NULL"
    if isinstance(val, bool):
        return "1" if val else "0"
    if isinstance(val, (int,)):
        return str(val)
    if isinstance(val, Decimal):
        return f"{val:.2f}"
    if isinstance(val, float):
        return f"{val:.4f}"
    if isinstance(val, date):
        return f"'{val.isoformat()}'"
    s = str(val).replace("\\", "\\\\").replace("'", "\\'")
    return f"'{s}'"


def sample_parameter_pools(conn: pymysql.Connection, family: str, *, seed: int) -> dict[str, Any]:
    """Query bounded, deterministic pools of real keys & domain values from MySQL."""
    rng = random.Random(seed)
    pools: dict[str, Any] = {}
    with conn.cursor() as cur:
        if family == "sakila":
            cur.execute("SELECT customer_id FROM customer ORDER BY customer_id")
            pools["customer_id"] = [int(r[0]) for r in cur.fetchall()]
            cur.execute("SELECT film_id FROM film ORDER BY film_id")
            pools["film_id"] = [int(r[0]) for r in cur.fetchall()]
            cur.execute("SELECT category_id FROM category ORDER BY category_id")
            pools["category_id"] = [int(r[0]) for r in cur.fetchall()]
            cur.execute("SELECT inventory_id FROM inventory ORDER BY inventory_id LIMIT 1000")
            pools["inventory_id"] = [int(r[0]) for r in cur.fetchall()]
            cur.execute("SELECT staff_id FROM staff ORDER BY staff_id")
            pools["staff_id"] = [int(r[0]) for r in cur.fetchall()]
            cur.execute("SELECT store_id FROM store ORDER BY store_id")
            pools["store_id"] = [int(r[0]) for r in cur.fetchall()]
            cur.execute("SELECT rental_id FROM rental ORDER BY rental_id LIMIT 1500")
            pools["rental_id"] = [int(r[0]) for r in cur.fetchall()]
            cur.execute("SELECT payment_id FROM payment ORDER BY payment_id LIMIT 1500")
            pools["payment_id"] = [int(r[0]) for r in cur.fetchall()]
            cur.execute(
                "SELECT AUTO_INCREMENT FROM INFORMATION_SCHEMA.TABLES WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'rental'"
            )
            r_ai = cur.fetchone()
            cur.execute("SELECT COALESCE(MAX(rental_id), 0) FROM rental")
            r_max = int(cur.fetchone()[0]) + 1
            pools["next_rental_id"] = max(int(r_ai[0]) if r_ai and r_ai[0] else 0, r_max)
            cur.execute(
                "SELECT AUTO_INCREMENT FROM INFORMATION_SCHEMA.TABLES WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'payment'"
            )
            p_ai = cur.fetchone()
            cur.execute("SELECT COALESCE(MAX(payment_id), 0) FROM payment")
            p_max = int(cur.fetchone()[0]) + 1
            pools["next_payment_id"] = max(int(p_ai[0]) if p_ai and p_ai[0] else 0, p_max)
            pools["rating"] = ["G", "PG", "PG-13", "R", "NC-17"]
        elif family == "northwind":
            cur.execute("SELECT CustomerID FROM customers ORDER BY CustomerID")
            pools["customer_id"] = [str(r[0]) for r in cur.fetchall()]
            cur.execute("SELECT DISTINCT Country FROM customers WHERE Country IS NOT NULL ORDER BY Country")
            pools["country"] = [str(r[0]) for r in cur.fetchall()]
            cur.execute("SELECT OrderID FROM orders ORDER BY OrderID")
            pools["order_id"] = [int(r[0]) for r in cur.fetchall()]
            cur.execute("SELECT CategoryID FROM categories ORDER BY CategoryID")
            pools["category_id"] = [int(r[0]) for r in cur.fetchall()]
            cur.execute("SELECT ProductID FROM products ORDER BY ProductID")
            pools["product_id"] = [int(r[0]) for r in cur.fetchall()]
            cur.execute("SELECT EmployeeID FROM employees ORDER BY EmployeeID")
            pools["employee_id"] = [int(r[0]) for r in cur.fetchall()]
            cur.execute("SELECT ShipperID FROM shippers ORDER BY ShipperID")
            pools["shipper_id"] = [int(r[0]) for r in cur.fetchall()]
            cur.execute("SELECT OrderID, ProductID FROM `order details` ORDER BY OrderID, ProductID LIMIT 1000")
            pools["order_detail_pk"] = [(int(r[0]), int(r[1])) for r in cur.fetchall()]
            cur.execute(
                "SELECT AUTO_INCREMENT FROM INFORMATION_SCHEMA.TABLES WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'orders'"
            )
            o_ai = cur.fetchone()
            cur.execute("SELECT COALESCE(MAX(OrderID), 0) FROM orders")
            o_max = int(cur.fetchone()[0]) + 1
            pools["next_order_id"] = max(int(o_ai[0]) if o_ai and o_ai[0] else 0, o_max)
        elif family == "tpch":
            cur.execute("SELECT c_custkey FROM customer ORDER BY c_custkey LIMIT 2000")
            pools["c_custkey"] = [int(r[0]) for r in cur.fetchall()]
            cur.execute("SELECT o_orderkey FROM orders ORDER BY o_orderkey LIMIT 2000")
            pools["o_orderkey"] = [int(r[0]) for r in cur.fetchall()]
            cur.execute("SELECT p_partkey FROM part ORDER BY p_partkey LIMIT 2000")
            pools["p_partkey"] = [int(r[0]) for r in cur.fetchall()]
            cur.execute("SELECT r_name FROM region ORDER BY r_name")
            pools["r_name"] = [str(r[0]).strip() for r in cur.fetchall()]
            cur.execute("SELECT DISTINCT p_brand FROM part ORDER BY p_brand")
            pools["p_brand"] = [str(r[0]).strip() for r in cur.fetchall()]
            cur.execute("SELECT DISTINCT c_mktsegment FROM customer ORDER BY c_mktsegment")
            pools["mktsegment"] = [str(r[0]).strip() for r in cur.fetchall()]
            cur.execute("SELECT ps_partkey, ps_suppkey FROM partsupp ORDER BY ps_partkey, ps_suppkey LIMIT 2000")
            pools["partsupp_pk"] = [(int(r[0]), int(r[1])) for r in cur.fetchall()]
            cur.execute("SELECT l_orderkey, l_linenumber FROM lineitem ORDER BY l_orderkey, l_linenumber LIMIT 2000")
            pools["lineitem_pk"] = [(int(r[0]), int(r[1])) for r in cur.fetchall()]
            cur.execute("SELECT COALESCE(MAX(o_orderkey), 0) FROM orders")
            pools["max_o_orderkey"] = int(cur.fetchone()[0])
            pools["next_o_orderkey"] = pools["max_o_orderkey"] + 100000
        else:
            raise ValueError(f"Unknown dataset family: {family}")

    # Deterministic shuffle check uses rng so sampling stays pure
    pools["_sample_rng_seed"] = rng.randint(1, 10**6)
    return pools


def _pick_weighted(rng: random.Random, templates: list[SqlTemplate]) -> SqlTemplate:
    weights = [t.weight for t in templates]
    return rng.choices(templates, weights=weights, k=1)[0]


def generate_schedule(
    *,
    run_id: str,
    dataset: str,
    family: str,
    workload_mix: WorkloadMixName,
    split: DatasetSplit,
    seed: int,
    total_ops: int,
    read_ratio: float,
    pools: dict[str, Any],
) -> list[ScheduledOperation]:
    """Generate a deterministic, FK-valid SQL operation schedule."""
    rng = random.Random(seed)
    family_templates = get_templates_for_family(family)

    if workload_mix == "analytical":
        read_pool = [t for t in family_templates if t.operation_type == "SELECT" and t.is_analytical]
        write_pool: list[SqlTemplate] = []
    else:
        read_pool = [t for t in family_templates if t.operation_type == "SELECT" and workload_mix in t.workload_classes]
        write_pool = [t for t in family_templates if t.operation_type != "SELECT" and workload_mix in t.workload_classes]

    if not read_pool:
        raise ValueError(f"No read templates for {family}/{workload_mix}")
    if read_ratio < 1.0 and not write_pool:
        raise ValueError(f"No write templates for {family}/{workload_mix}")

    target_reads = total_ops if read_ratio >= 1.0 else round(total_ops * read_ratio)
    target_writes = total_ops - target_reads
    op_kinds = ["R"] * target_reads + ["W"] * target_writes
    rng.shuffle(op_kinds)

    # Track synthetic rows created during THIS schedule so deletes/child-inserts remain valid
    synth_sak_rentals: list[int] = []
    synth_sak_rentals_with_payment: set[int] = set()
    synth_sak_payments: list[int] = []
    sak_next_rental = int(pools.get("next_rental_id", 100000))
    sak_next_payment = int(pools.get("next_payment_id", 100000))

    synth_nw_orders: list[int] = []
    synth_nw_order_prods: dict[int, set[int]] = {}
    synth_nw_details: list[tuple[int, int]] = []
    nw_next_order = int(pools.get("next_order_id", 20000))

    synth_tpch_orders: list[int] = []
    synth_tpch_order_linenum: dict[int, int] = {}
    synth_tpch_lineitems: list[tuple[int, int]] = []
    tpch_next_order = int(pools.get("next_o_orderkey", 1000000))

    ops: list[ScheduledOperation] = []
    for seq_no, kind in enumerate(op_kinds, start=1):
        if kind == "R":
            tpl = _pick_weighted(rng, read_pool)
        else:
            # Avoid picking DELETE/child INSERT when prerequisites haven't been created yet
            eligible = list(write_pool)
            if family == "sakila":
                deletable_r = [rid for rid in synth_sak_rentals if rid not in synth_sak_rentals_with_payment]
                if not synth_sak_payments:
                    eligible = [t for t in eligible if t.template_id != "SAK_W07"]
                if not deletable_r:
                    eligible = [t for t in eligible if t.template_id != "SAK_W08"]
            elif family == "northwind":
                if not synth_nw_orders:
                    eligible = [t for t in eligible if t.template_id not in ("NW_W02", "NW_W08")]
                else:
                    empty_orders = [oid for oid in synth_nw_orders if not synth_nw_order_prods.get(oid)]
                    if not empty_orders:
                        eligible = [t for t in eligible if t.template_id != "NW_W08"]
                if not synth_nw_details:
                    eligible = [t for t in eligible if t.template_id != "NW_W07"]
            elif family == "tpch":
                if not synth_tpch_orders:
                    eligible = [t for t in eligible if t.template_id not in ("TPCH_W02", "TPCH_W08")]
                else:
                    empty_orders = [oid for oid in synth_tpch_orders if synth_tpch_order_linenum.get(oid, 0) == 0]
                    if not empty_orders:
                        eligible = [t for t in eligible if t.template_id != "TPCH_W08"]
                if not synth_tpch_lineitems:
                    eligible = [t for t in eligible if t.template_id != "TPCH_W07"]
            tpl = _pick_weighted(rng, eligible)

        params: dict[str, Any] = {}
        tid = tpl.template_id
        # ---- Sakila ----
        if family == "sakila":
            if tid in ("SAK_R01", "SAK_R02", "SAK_R03", "SAK_R12"):
                params["customer_id"] = rng.choice(pools["customer_id"])
            elif tid in ("SAK_R04", "SAK_R06", "SAK_R08"):
                params["film_id"] = rng.choice(pools["film_id"])
            elif tid == "SAK_R05":
                params["rating"] = rng.choice(pools["rating"])
            elif tid == "SAK_R07":
                params["category_id"] = rng.choice(pools["category_id"])
            elif tid == "SAK_R09":
                params["store_id"] = rng.choice(pools["store_id"])
            elif tid == "SAK_R10":
                params["staff_id"] = rng.choice(pools["staff_id"])
                params["start_date"] = rng.choice(["2005-05-01", "2005-06-01", "2005-07-01"])
            elif tid == "SAK_R11":
                params["rental_id"] = rng.choice(pools["rental_id"])
            elif tid == "SAK_R13":
                params["start_date"] = rng.choice(["2005-05-01", "2005-06-01", "2005-07-01", "2005-08-01"])
            elif tid == "SAK_R15":
                sd = rng.choice([date(2005, 5, 1), date(2005, 6, 1), date(2005, 7, 1)])
                params["start_date"] = sd.isoformat()
                params["end_date"] = (sd + timedelta(days=30)).isoformat()
            elif tid == "SAK_R16":
                params["min_films"] = rng.choice([20, 25, 30, 35])
            elif tid == "SAK_W01":
                # Strictly monotonic synthetic rental_date to avoid unique key collision
                dd = 1 + (seq_no // 86400)
                rem = seq_no % 86400
                rdate = f"2026-01-{dd:02d} {rem // 3600:02d}:{(rem % 3600) // 60:02d}:{rem % 60:02d}"
                params = {
                    "rental_date": rdate,
                    "inventory_id": rng.choice(pools["inventory_id"]),
                    "customer_id": rng.choice(pools["customer_id"]),
                    "staff_id": rng.choice(pools["staff_id"]),
                }
                synth_sak_rentals.append(sak_next_rental)
                sak_next_rental += 1
            elif tid == "SAK_W02":
                rid = rng.choice(synth_sak_rentals) if synth_sak_rentals else rng.choice(pools["rental_id"])
                params = {"rental_id": rid, "return_date": f"2026-02-{(seq_no % 28) + 1:02d} 12:00:00"}
            elif tid == "SAK_W03":
                rid = rng.choice(synth_sak_rentals) if synth_sak_rentals else rng.choice(pools["rental_id"])
                if rid in synth_sak_rentals:
                    synth_sak_rentals_with_payment.add(rid)
                params = {
                    "customer_id": rng.choice(pools["customer_id"]),
                    "staff_id": rng.choice(pools["staff_id"]),
                    "rental_id": rid,
                    "amount": Decimal(rng.choice(["0.99", "2.99", "4.99", "5.99", "6.99"])),
                    "payment_date": f"2026-01-{(seq_no % 28) + 1:02d} 14:30:00",
                }
                synth_sak_payments.append(sak_next_payment)
                sak_next_payment += 1
            elif tid == "SAK_W04":
                pid = rng.choice(synth_sak_payments) if synth_sak_payments else rng.choice(pools["payment_id"])
                params = {"payment_id": pid, "amount": Decimal(rng.choice(["1.99", "3.99", "4.99", "7.99"]))}
            elif tid == "SAK_W05":
                params = {"film_id": rng.choice(pools["film_id"]), "rental_rate": Decimal(rng.choice(["0.99", "2.99", "4.99"]))}
            elif tid == "SAK_W06":
                cid = rng.choice(pools["customer_id"])
                params = {"customer_id": cid, "email": f"synth_{cid}_{seq_no}@example.local"}
            elif tid == "SAK_W07":
                pid = synth_sak_payments.pop()
                params = {"payment_id": pid}
            elif tid == "SAK_W08":
                deletable_r = [rid for rid in synth_sak_rentals if rid not in synth_sak_rentals_with_payment]
                rid = deletable_r[-1]
                synth_sak_rentals.remove(rid)
                params = {"rental_id": rid}

        # ---- Northwind ----
        elif family == "northwind":
            if tid in ("NW_R01", "NW_R02"):
                params["customer_id"] = rng.choice(pools["customer_id"])
            elif tid == "NW_R03":
                params["order_id"] = rng.choice(pools["order_id"])
            elif tid == "NW_R04":
                params["category_id"] = rng.choice(pools["category_id"])
            elif tid in ("NW_R05", "NW_R07"):
                params["employee_id"] = rng.choice(pools["employee_id"])
            elif tid == "NW_R08":
                params["shipper_id"] = rng.choice(pools["shipper_id"])
            elif tid == "NW_R09":
                params["product_id"] = rng.choice(pools["product_id"])
            elif tid == "NW_R10":
                params["start_date"] = rng.choice(["1996-07-01", "1997-01-01", "1997-07-01", "1998-01-01"])
            elif tid == "NW_R13":
                params["country"] = rng.choice(pools["country"])
            elif tid == "NW_R14":
                oid, pid = rng.choice(pools["order_detail_pk"])
                params = {"order_id": oid, "product_id": pid}
            elif tid == "NW_W01":
                params = {
                    "customer_id": rng.choice(pools["customer_id"]),
                    "employee_id": rng.choice(pools["employee_id"]),
                    "order_date": f"1998-05-{(seq_no % 28) + 1:02d} 00:00:00",
                    "shipper_id": rng.choice(pools["shipper_id"]),
                    "freight": Decimal(f"{rng.randint(5, 180)}.{rng.randint(0, 99):02d}"),
                    "ship_country": rng.choice(pools["country"]),
                }
                synth_nw_orders.append(nw_next_order)
                synth_nw_order_prods[nw_next_order] = set()
                nw_next_order += 1
            elif tid == "NW_W02":
                oid = rng.choice(synth_nw_orders)
                used = synth_nw_order_prods[oid]
                avail = [p for p in pools["product_id"] if p not in used]
                pid = rng.choice(avail) if avail else pools["product_id"][0]
                used.add(pid)
                synth_nw_details.append((oid, pid))
                params = {
                    "order_id": oid,
                    "product_id": pid,
                    "unit_price": Decimal(f"{rng.randint(5, 60)}.00"),
                    "quantity": rng.randint(1, 20),
                    "discount": rng.choice([0.0, 0.05, 0.1, 0.15]),
                }
            elif tid == "NW_W03":
                oid = rng.choice(synth_nw_orders) if synth_nw_orders else rng.choice(pools["order_id"])
                params = {
                    "order_id": oid,
                    "shipped_date": f"1998-06-{(seq_no % 28) + 1:02d} 00:00:00",
                    "freight": Decimal(f"{rng.randint(10, 200)}.50"),
                }
            elif tid == "NW_W04":
                oid, pid = rng.choice(synth_nw_details) if synth_nw_details else rng.choice(pools["order_detail_pk"])
                params = {"order_id": oid, "product_id": pid, "quantity": rng.randint(1, 30), "discount": rng.choice([0.0, 0.05, 0.1])}
            elif tid == "NW_W05":
                params = {
                    "product_id": rng.choice(pools["product_id"]),
                    "units_in_stock": rng.randint(0, 120),
                    "unit_price": Decimal(f"{rng.randint(8, 80)}.00"),
                }
            elif tid == "NW_W06":
                params = {"customer_id": rng.choice(pools["customer_id"]), "contact_name": f"Synth Contact {seq_no}"}
            elif tid == "NW_W07":
                oid, pid = synth_nw_details.pop()
                synth_nw_order_prods[oid].discard(pid)
                params = {"order_id": oid, "product_id": pid}
            elif tid == "NW_W08":
                empty_orders = [oid for oid in synth_nw_orders if not synth_nw_order_prods.get(oid)]
                oid = empty_orders[-1]
                synth_nw_orders.remove(oid)
                synth_nw_order_prods.pop(oid, None)
                params = {"order_id": oid}

        # ---- TPC-H ----
        elif family == "tpch":
            if tid in ("TPCH_R01", "TPCH_R02"):
                params["c_custkey"] = rng.choice(pools["c_custkey"])
            elif tid == "TPCH_R03":
                params["o_orderkey"] = rng.choice(pools["o_orderkey"])
            elif tid == "TPCH_R04":
                params["p_partkey"] = rng.choice(pools["p_partkey"])
            elif tid in ("TPCH_R05", "TPCH_R06"):
                params["r_name"] = rng.choice(pools["r_name"])
            elif tid == "TPCH_R07":
                pk, sk = rng.choice(pools["partsupp_pk"])
                params = {"ps_partkey": pk, "ps_suppkey": sk}
            elif tid == "TPCH_R08":
                params["ship_date"] = rng.choice(["1998-06-01", "1998-07-01", "1998-08-01", "1998-09-02"])
            elif tid == "TPCH_R09":
                params["mktsegment"] = rng.choice(pools["mktsegment"])
                params["order_date"] = rng.choice(["1995-01-15", "1995-03-15", "1995-05-15"])
            elif tid in ("TPCH_R10", "TPCH_R13"):
                yr = rng.choice([1993, 1994, 1995])
                mo = rng.choice([1, 4, 7, 10])
                sd = date(yr, mo, 1)
                ed = date(yr + (1 if mo == 10 else 0), 1 if mo == 10 else mo + 3, 1)
                params = {"start_date": sd.isoformat(), "end_date": ed.isoformat()}
            elif tid == "TPCH_R11":
                yr = rng.choice([1994, 1995, 1996])
                params = {"r_name": rng.choice(pools["r_name"]), "start_date": f"{yr}-01-01", "end_date": f"{yr + 1}-01-01"}
            elif tid == "TPCH_R12":
                yr = rng.choice([1994, 1995, 1996])
                dlow = rng.choice([Decimal("0.02"), Decimal("0.04"), Decimal("0.05")])
                params = {
                    "start_date": f"{yr}-01-01",
                    "end_date": f"{yr + 1}-01-01",
                    "disc_low": dlow,
                    "disc_high": dlow + Decimal("0.02"),
                    "max_qty": rng.choice([20, 24, 25]),
                }
            elif tid == "TPCH_R14":
                params["p_brand"] = rng.choice(pools["p_brand"])
            elif tid == "TPCH_W01":
                ok = tpch_next_order
                tpch_next_order += 1
                synth_tpch_orders.append(ok)
                synth_tpch_order_linenum[ok] = 0
                params = {
                    "o_orderkey": ok,
                    "c_custkey": rng.choice(pools["c_custkey"]),
                    "o_totalprice": Decimal(f"{rng.randint(1000, 95000)}.{rng.randint(0, 99):02d}"),
                    "o_orderdate": date(1998, 8, (seq_no % 28) + 1),
                }
            elif tid == "TPCH_W02":
                ok = rng.choice(synth_tpch_orders)
                ln = synth_tpch_order_linenum[ok] + 1
                synth_tpch_order_linenum[ok] = ln
                pk, sk = rng.choice(pools["partsupp_pk"])
                synth_tpch_lineitems.append((ok, ln))
                params = {
                    "o_orderkey": ok,
                    "ps_partkey": pk,
                    "ps_suppkey": sk,
                    "l_linenumber": ln,
                    "l_quantity": Decimal(f"{rng.randint(1, 50)}.00"),
                    "l_extendedprice": Decimal(f"{rng.randint(500, 50000)}.00"),
                    "l_discount": Decimal(rng.choice(["0.00", "0.02", "0.04", "0.06"])),
                    "l_shipdate": date(1998, 9, (seq_no % 28) + 1),
                    "l_commitdate": date(1998, 9, (seq_no % 28) + 1),
                    "l_receiptdate": date(1998, 10, (seq_no % 28) + 1),
                }
            elif tid == "TPCH_W03":
                ok = rng.choice(synth_tpch_orders) if synth_tpch_orders else rng.choice(pools["o_orderkey"])
                params = {
                    "o_orderkey": ok,
                    "o_orderstatus": rng.choice(["O", "F", "P"]),
                    "o_totalprice": Decimal(f"{rng.randint(1500, 90000)}.50"),
                }
            elif tid == "TPCH_W04":
                ok, ln = rng.choice(synth_tpch_lineitems) if synth_tpch_lineitems else rng.choice(pools["lineitem_pk"])
                params = {"l_orderkey": ok, "l_linenumber": ln, "l_quantity": Decimal(f"{rng.randint(1, 50)}.00"), "l_returnflag": rng.choice(["N", "R", "A"])}
            elif tid == "TPCH_W05":
                pk, sk = rng.choice(pools["partsupp_pk"])
                params = {"ps_partkey": pk, "ps_suppkey": sk, "ps_availqty": rng.randint(10, 9999), "ps_supplycost": Decimal(f"{rng.randint(10, 999)}.25")}
            elif tid == "TPCH_W06":
                params = {"c_custkey": rng.choice(pools["c_custkey"]), "c_acctbal": Decimal(f"{rng.randint(-500, 9500)}.00")}
            elif tid == "TPCH_W07":
                ok, ln = synth_tpch_lineitems.pop()
                synth_tpch_order_linenum[ok] = max(0, synth_tpch_order_linenum[ok] - 1)
                params = {"l_orderkey": ok, "l_linenumber": ln}
            elif tid == "TPCH_W08":
                empty_orders = [ok for ok in synth_tpch_orders if synth_tpch_order_linenum.get(ok, 0) == 0]
                ok = empty_orders[-1]
                synth_tpch_orders.remove(ok)
                synth_tpch_order_linenum.pop(ok, None)
                params = {"o_orderkey": ok}

        sql_formatted = tpl.sql_template.format(**{k: _sql_lit(v) for k, v in params.items()})
        ops.append(
            ScheduledOperation(
                op_id=f"{run_id}_{seq_no:05d}",
                run_id=run_id,
                dataset=dataset,
                dataset_family=family,
                workload_mix=workload_mix,
                split=split,
                seed=seed,
                seq_no=seq_no,
                template_id=tpl.template_id,
                operation_type=tpl.operation_type,
                sql_text=sql_formatted,
                params_summary={k: str(v) for k, v in params.items()},
                is_synthetic_write=tpl.is_synthetic_write,
            )
        )
    return ops


def save_schedule(ops: list[ScheduledOperation], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as fh:
        for op in ops:
            fh.write(op.model_dump_json() + "\n")


def load_schedule(path: Path) -> list[ScheduledOperation]:
    ops: list[ScheduledOperation] = []
    with path.open("r", encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if line:
                ops.append(ScheduledOperation.model_validate_json(line))
    return ops
