"""Phase 7 fail-closed live sequential integration tests for SQL/MQL equivalence.

Run sequentially (never concurrently due to ~15.7 GB host RAM):
  REQUIRE_MYSQL_INTEGRATION=1 pytest tests/integration/test_phase7_integration.py -k "not mongo" -v
  REQUIRE_MONGO_INTEGRATION=1 pytest tests/integration/test_phase7_integration.py -k "mongo" -v
"""
from __future__ import annotations

import json
import os
from datetime import UTC, datetime

import pymysql
import pytest
from pymongo import MongoClient
from pymongo.errors import PyMongoError

from queries.mql import dispatch_read_query, execute_write_operation
from queries.mql.northwind.writes import (
    ConstraintViolationError as NorthwindConstraintError,
)
from queries.mql.sakila.writes import SakilaConstraintError
from schema_mig.datasets.db import PROJECT_ROOT, connect_readonly
from schema_mig.migration.consistency import (
    apply_fk_reassignment,
    apply_r1_ref_array_link,
)
from schema_mig.migration.orchestrator import _load_plan_for_target
from schema_mig.migration.plan_loader import build_migration_matrix
from schema_mig.migration.target_provisioner import (
    connect_scoped_mig_writer,
    load_mongo_credentials,
)
from schema_mig.verification.comparator import compare_result_sets
from schema_mig.verification.mongo_executor import (
    cleanup_scratch_mongo_db,
    clone_target_to_scratch,
    execute_mongo_read_spec,
    grant_scratch_dbs_to_mig_writer,
)
from schema_mig.verification.parameter_cases import build_parameter_cases
from schema_mig.verification.query_registry import build_correspondence_registry
from schema_mig.verification.snapshot_guard import (
    capture_mysql_canonical_snapshots,
    verify_mongodb_deployed_targets,
)
from schema_mig.verification.sql_executor import (
    decode_typed_rows,
    execute_mysql_read_query,
    execute_mysql_write_or_mixed_ops,
    load_sql_cache_entry,
    reset_experimental_mysql_db,
)

CAT_DIR = PROJECT_ROOT / "artifacts" / "datasets" / "catalogs"
CACHE_READ = PROJECT_ROOT / "runtime" / "tmp" / "verification_cache" / "read_refs"


def _mysql_up() -> bool:
    req = os.environ.get("REQUIRE_MYSQL_INTEGRATION", "").strip() == "1"
    try:
        c = connect_readonly("northwind")
        c.close()
        return True
    except (pymysql.MySQLError, OSError, RuntimeError, ValueError) as exc:
        if req:
            raise RuntimeError(f"REQUIRE_MYSQL_INTEGRATION=1 refusing silent skip: {exc}") from exc
        return False


def _mongo_up() -> bool:
    req = os.environ.get("REQUIRE_MONGO_INTEGRATION", "").strip() == "1"
    try:
        creds = load_mongo_credentials()
        cl = MongoClient(
            host="127.0.0.1",
            port=27017,
            username=creds["app_user"],
            password=creds["app_password"],
            authSource=creds["app_db"],
            serverSelectionTimeoutMS=3000,
        )
        cl.server_info()
        cl.close()
        return True
    except (PyMongoError, OSError, RuntimeError, ValueError) as exc:
        if req:
            raise RuntimeError(f"REQUIRE_MONGO_INTEGRATION=1 refusing silent skip: {exc}") from exc
        return False


@pytest.mark.skipif(not _mysql_up(), reason="MySQL 8.4 is not running")
def test_mysql_phase7_snapshots_and_live_queries() -> None:
    snap = capture_mysql_canonical_snapshots()
    assert snap["status"] == "PASS"

    reg = {r.template_id: r for r in build_correspondence_registry(include_supplemental=True)}
    checks = [
        ("northwind", "NW_R03", {"order_id": 10248}),
        ("northwind", "NW_R06", {}),
        ("northwind", "NW_R11", {}),
        ("sakila", "SAK_R01", {"customer_id": 1}),
        ("sakila", "SAK_R14", {}),
        ("sakila", "SUP_SAK_GEOM", {"address_id": 1}),
        ("tpch_sf001", "TPCH_R07", {"ps_partkey": 1, "ps_suppkey": 2}),
        ("tpch_sf001", "TPCH_R12", {"start_date": "2030-01-01", "end_date": "2031-01-01", "disc_low": "0.05", "disc_high": "0.07", "max_qty": "24.00"}),
        ("tpch_sf01", "TPCH_R14", {"p_brand": "Brand#13"}),
    ]
    for ds, tid, params in checks:
        res = execute_mysql_read_query(ds, reg[tid].sql_template, params)
        assert res["status"] == "OK", f"SQL error on {ds}/{tid}: {res}"
        if tid == "TPCH_R12":
            assert res["row_count"] == 1 and res["rows"][0]["revenue"] is None
        elif tid == "SUP_SAK_GEOM":
            assert res["row_count"] == 1 and isinstance(res["rows"][0]["srid"], int)
            assert isinstance(res["rows"][0]["wkb"], (bytes, bytearray)) and len(res["rows"][0]["wkb"]) > 0
        else:
            assert res["row_count"] >= 1


@pytest.mark.skipif(not _mysql_up(), reason="MySQL 8.4 is not running")
def test_mysql_phase7_isolated_writes_and_canonical_preservation() -> None:
    reg = {r.template_id: r for r in build_correspondence_registry(include_supplemental=False)}
    cat = json.loads((CAT_DIR / "northwind.json").read_text(encoding="utf-8"))
    reset_experimental_mysql_db("northwind")
    ro_conn = connect_readonly("northwind")
    try:
        with ro_conn.cursor() as cur:
            cur.execute("SELECT Quantity, Discount FROM `order details` WHERE OrderID = 10248 AND ProductID = 11")
            orig_qty, orig_disc = cur.fetchone()
    finally:
        ro_conn.close()
    ops = [
        {"op_id": "it_nw_w04_noop", "template_id": "NW_W04", "operation_type": "UPDATE", "parameters": {"quantity": int(orig_qty), "discount": float(orig_disc), "order_id": 10248, "product_id": 11}},
        {"op_id": "it_nw_w04_real", "template_id": "NW_W04", "operation_type": "UPDATE", "parameters": {"quantity": int(orig_qty) + 1, "discount": 0.25, "order_id": 10248, "product_id": 11}},
        {"op_id": "it_nw_w08_invalid_fk", "template_id": "NW_W08", "operation_type": "DELETE", "parameters": {"order_id": 10248}},
    ]
    for op in ops:
        op["sql_template"] = reg[op["template_id"]].sql_template
    res = execute_mysql_write_or_mixed_ops("northwind", ops, catalog=cat, deterministic_epoch=1767000000)
    assert res["op_results"][0]["status"] == "OK" and res["op_results"][0]["affected_rows"] == 0
    assert res["op_results"][1]["status"] == "OK" and res["op_results"][1]["affected_rows"] == 1
    assert res["op_results"][2]["status"] == "ERROR" and "IntegrityError" in str(res["op_results"][2]["error"])

    # Canonical snapshot remains 100% immutable after experimental write test
    snap_after = capture_mysql_canonical_snapshots()
    assert snap_after["status"] == "PASS"


@pytest.mark.skipif(not _mongo_up(), reason="MongoDB 8.0 is not running")
def test_mongo_phase7_differential_read_equivalence_and_probes() -> None:
    cl = connect_scoped_mig_writer()
    try:
        pre = verify_mongodb_deployed_targets(cl)
        assert pre["status"] == "PASS" and pre["targets_verified"] == 20

        reg = build_correspondence_registry(include_supplemental=True)
        reg_by_id = {r.template_id: r for r in reg}
        cases = {c.case_id: c for c in build_parameter_cases(reg, seed=20260701)}
        _, targets, _ = build_migration_matrix()
        tgt_by_rep = {t.representative_logical_id: t for t in targets}
        for t in targets:
            for lid in t.covered_logical_ids:
                tgt_by_rep.setdefault(lid, t)

        verified_pairs = [
            ("northwind/B1", "northwind__NW_R06__self_join_null_ceo"),
            ("northwind/B1", "northwind__NW_R07__emp_2_territories"),
            ("northwind/B5_balanced_fitting", "northwind__NW_R03__multi_line_order"),
            ("northwind/B2", "northwind__NW_R04__cat_1_beverages"),
            ("northwind/B4", "northwind__NW_R10__broad_1996"),
            ("northwind/B1", "northwind__NW_R11__top_suppliers"),
            ("northwind/B5_analytical_fitting", "northwind__NW_R14__composite_pk_hit"),
            ("northwind/B1", "northwind__SUP_NW_BLOB_ASSOC__emp_1_blob_assoc"),
            ("sakila/B1", "sakila__SAK_R03__multi_row_payments"),
            ("sakila/B5_read_heavy_fitting", "sakila__SAK_R14__default_no_param"),
            ("sakila/B4", "sakila__SUP_SAK_GEOM__address_1_geom"),
            ("sakila/B2", "sakila__SUP_SAK_EMPTY_AGG__empty_agg_null_vs_zero"),
            ("tpch_sf001/B1", "tpch_sf001__TPCH_R07__composite_ps_hit"),
            ("tpch_sf001/B5_read_heavy_fitting", "tpch_sf001__TPCH_R12__empty_scalar_null_check"),
            ("tpch_sf01/B5_analytical_fitting", "tpch_sf01__TPCH_R14__brand_13"),
        ]
        for lid, case_id in verified_pairs:
            pc = cases[case_id]
            qrec = reg_by_id[pc.template_id]
            tgt = tgt_by_rep[lid]
            plan, _ = _load_plan_for_target(tgt)
            cached = load_sql_cache_entry(CACHE_READ / f"{case_id}.json.gz")
            exp_rows = decode_typed_rows(cached["rows"])
            tie_pool = decode_typed_rows(cached["tie_pool_rows"]) if cached.get("tie_pool_rows") else None

            spec = dispatch_read_query(qrec.dataset_family, pc.template_id, pc.parameters, plan)
            mres = execute_mongo_read_spec(cl, tgt.target_db_name, spec)
            assert mres["status"] == "OK", f"MQL error on {lid}/{case_id}: {mres}"

            comp = compare_result_sets(
                exp_rows,
                mres["rows"],
                columns=qrec.expected_output_columns,
                expected_types=qrec.expected_output_types,
                ordering_mode=qrec.ordering_mode,
                order_by_keys=qrec.order_by_keys,
                allow_float_tol=qrec.uses_float_arithmetic,
                limit_tie_pool_rows=tie_pool,
            )
            assert comp.equivalent, f"Unexpected mismatch on {lid}/{case_id}: {comp}"

        # Verify documented collation probe catches binary vs utf8mb4_0900_ai_ci discrepancy
        coll_pc = cases["northwind__SUP_NW_COLLATION__lowercase_collation_probe"]
        coll_tgt = tgt_by_rep["northwind/B1"]
        coll_plan, _ = _load_plan_for_target(coll_tgt)
        coll_cache = load_sql_cache_entry(CACHE_READ / f"{coll_pc.case_id}.json.gz")
        coll_spec = dispatch_read_query("northwind", "SUP_NW_COLLATION", coll_pc.parameters, coll_plan)
        coll_mres = execute_mongo_read_spec(cl, coll_tgt.target_db_name, coll_spec)
        coll_comp = compare_result_sets(decode_typed_rows(coll_cache["rows"]), coll_mres["rows"], columns=reg_by_id["SUP_NW_COLLATION"].expected_output_columns)
        assert not coll_comp.equivalent

        # Verify intentional wrong-PK query triggers differential failure loudly
        bad_pc = cases["northwind__NW_R01__point_alfki"]
        bad_cache = load_sql_cache_entry(CACHE_READ / f"{bad_pc.case_id}.json.gz")
        wrong_spec = dispatch_read_query("northwind", "NW_R01", {"customer_id": "SAVEA"}, coll_plan)
        wrong_mres = execute_mongo_read_spec(cl, coll_tgt.target_db_name, wrong_spec)
        wrong_comp = compare_result_sets(decode_typed_rows(bad_cache["rows"]), wrong_mres["rows"], columns=reg_by_id["NW_R01"].expected_output_columns)
        assert not wrong_comp.equivalent
    finally:
        cl.close()


@pytest.mark.skipif(not _mongo_up(), reason="MongoDB 8.0 is not running")
def test_mongo_phase7_write_isolation_sync_fk_and_recovery() -> None:
    cl = connect_scoped_mig_writer()
    _, targets, _ = build_migration_matrix()
    nw_b1 = next(t for t in targets if t.representative_logical_id == "northwind/B1")
    sak_b1 = next(t for t in targets if t.representative_logical_id == "sakila/B1")

    nw_scratch = "smig_exp_it_nw_b1"
    sak_scratch = "smig_exp_it_sak_b1"
    try:
        grant_scratch_dbs_to_mig_writer([nw_scratch, sak_scratch])
        clone_target_to_scratch(cl, source_db_name=nw_b1.target_db_name, scratch_db_name=nw_scratch, physical_fingerprint=nw_b1.physical_fingerprint)
        nw_plan, _ = _load_plan_for_target(nw_b1)
        nw_db = cl[nw_scratch]

        # 1. FK RESTRICT check on missing parent CustomerID
        with pytest.raises(NorthwindConstraintError, match="FK_MISSING_PARENT"):
            execute_write_operation(
                "northwind", "NW_W01",
                {"customer_id": "NOPE9", "employee_id": 1, "shipper_id": 1, "order_date": "1998-06-01", "freight": "5.00", "ship_country": "USA"},
                nw_db, nw_plan, assigned_auto_id=99001, deterministic_now_utc=datetime.now(UTC),
            )

        # 2. Interrupted R1 bidirectional write detection & symmetric recovery
        nw_db["employees"].update_one({"EmployeeID": 1}, {"$addToSet": {"employeeterritories_refs": "01581"}})
        assert 1 not in nw_db["territories"].find_one({"TerritoryID": "01581"})["employeeterritories_refs"]
        apply_r1_ref_array_link(
            nw_db,
            left_collection="employees", left_id={"t": "employees", "pk": 1}, left_array_field="employeeterritories_refs", right_pk_val="01581",
            right_collection="territories", right_id={"t": "territories", "pk": "01581"}, right_array_field="employeeterritories_refs", left_pk_val=1,
        )
        assert 1 in nw_db["territories"].find_one({"TerritoryID": "01581"})["employeeterritories_refs"]

        # 3. FK reassignment sync between embedded & root order copies
        orig = nw_db["orders"].find_one({"OrderID": 10248})
        assert orig is not None
        apply_fk_reassignment(
            nw_db,
            parent_collection="customers",
            old_parent_id={"t": "customers", "pk": orig["CustomerID"]},
            new_parent_id={"t": "customers", "pk": "ALFKI"},
            array_field="orders",
            child_doc={**orig, "CustomerID": "ALFKI", "__ref_CustomerID": {"t": "customers", "pk": "ALFKI"}},
            child_root_collection="orders",
            fk_updates={"CustomerID": "ALFKI", "__ref_CustomerID": {"t": "customers", "pk": "ALFKI"}},
        )
        assert nw_db["orders"].find_one({"OrderID": 10248})["CustomerID"] == "ALFKI"

        # 4. Sakila ON DELETE SET NULL emulation across root & embedded copies (SAK_W08)
        clone_target_to_scratch(cl, source_db_name=sak_b1.target_db_name, scratch_db_name=sak_scratch, physical_fingerprint=sak_b1.physical_fingerprint)
        sak_plan, _ = _load_plan_for_target(sak_b1)
        sak_db = cl[sak_scratch]
        now_dt = datetime(2026, 7, 1, 12, 0, 0, tzinfo=UTC)
        with pytest.raises(SakilaConstraintError, match="FK_MISSING_PARENT"):
            execute_write_operation(
                "sakila", "SAK_W01",
                {"inventory_id": 999999, "customer_id": 1, "staff_id": 1},
                sak_db, sak_plan, assigned_auto_id=99001, deterministic_now_utc=now_dt,
            )
        sample_pmt = sak_db["payment"].find_one({"rental_id": {"$ne": None}})
        assert sample_pmt is not None
        target_rid = int(sample_pmt["rental_id"])
        r_del = execute_write_operation("sakila", "SAK_W08", {"rental_id": target_rid}, sak_db, sak_plan, deterministic_now_utc=now_dt)
        assert r_del["logical_affected_rows"] == 1
        assert sak_db["rental"].find_one({"rental_id": target_rid}) is None
        pmt_after = sak_db["payment"].find_one({"payment_id": sample_pmt["payment_id"]})
        assert pmt_after is not None and pmt_after["rental_id"] is None

        # 5. Deployed canonical targets untouched
        post = verify_mongodb_deployed_targets(cl)
        assert post["status"] == "PASS"
    finally:
        cleanup_scratch_mongo_db(cl, scratch_db_name=nw_scratch, physical_fingerprint=nw_b1.physical_fingerprint)
        cleanup_scratch_mongo_db(cl, scratch_db_name=sak_scratch, physical_fingerprint=sak_b1.physical_fingerprint)
        cl.close()
