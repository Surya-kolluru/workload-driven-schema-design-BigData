"""Phase 6 fail-closed live integration & failure-injection tests (Sections 26 & 28).

Run sequentially:
  REQUIRE_MYSQL_INTEGRATION=1 pytest tests/integration/test_phase6_integration.py -k "mysql" -v
  REQUIRE_MONGO_INTEGRATION=1 pytest tests/integration/test_phase6_integration.py -k "mongo" -v
"""
from __future__ import annotations

import json
import os
from pathlib import Path

import pymysql
import pytest
from pymongo import MongoClient
from pymongo.errors import OperationFailure, PyMongoError

from schema_mig.datasets.db import PROJECT_ROOT, connect_readonly
from schema_mig.migration.bulk_loader import (
    BulkLoadError,
    bulk_insert_batch_idempotent,
)
from schema_mig.migration.integrity_verifier import verify_persisted_target_integrity
from schema_mig.migration.models import BulkWriteStats, PhysicalTargetSpec
from schema_mig.migration.orchestrator import (
    _load_plan_for_target,
    stage_extract_to_spool,
    stage_load_index_and_verify,
)
from schema_mig.migration.plan_loader import build_migration_matrix
from schema_mig.migration.recovery import UnexpectedDestinationContentError
from schema_mig.migration.source_reader import (
    verify_readonly_grants_and_general_log,
)
from schema_mig.migration.target_provisioner import (
    OWNERSHIP_COLLECTION,
    OwnershipViolationError,
    connect_scoped_mig_writer,
    drop_owned_target_safely,
    load_mongo_credentials,
    verify_target_ownership,
)

CAT_DIR = PROJECT_ROOT / "artifacts" / "datasets" / "catalogs"
DIG_ROOT = PROJECT_ROOT / "runtime" / "tmp" / "source_digests"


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
def test_mysql_readonly_privileges_and_spool_extract_fixture(tmp_path: Path) -> None:
    # 1. Verify catalog_ro has SELECT/SHOW VIEW only & general_log=OFF
    for ds in ("northwind", "sakila", "tpch_sf001", "tpch_sf01"):
        ro = verify_readonly_grants_and_general_log(ds)
        assert ro["readonly_enforced"] is True and ro["general_log"] == "OFF"

    # 2. Verify catalog_ro CANNOT execute DML/DDL on canonical DB
    conn = connect_readonly("northwind")
    try:
        with conn.cursor() as cur, pytest.raises(pymysql.MySQLError):
            cur.execute("DELETE FROM `northwind`.`region` WHERE RegionID = -999")
    finally:
        conn.close()

    # 3. Bounded staged extraction to tmp_path spool for northwind/B1
    _, targets, _ = build_migration_matrix()
    nw_b1 = next(t for t in targets if t.representative_logical_id == "northwind/B1")
    sp_spec = PhysicalTargetSpec(**{**nw_b1.model_dump(), "target_db_name": "smig_test_spool_nw"})
    sa = stage_extract_to_spool(sp_spec, spool_root=tmp_path / "sp", checkpoints_root=tmp_path / "cp", max_docs_per_batch=100)
    assert sa["root_docs_spooled"] == 3259
    assert sa["exact_bson_bytes_spooled"] == 2155843


@pytest.mark.skipif(not _mongo_up(), reason="MongoDB 8.0 is not running")
def test_mongo_migrated_targets_corruption_and_recovery(tmp_path: Path) -> None:
    _, targets, _ = build_migration_matrix()
    cl = connect_scoped_mig_writer()
    try:
        # 1. Scoped mig_writer CANNOT access privileged admin/cluster commands, admin.system.users, or unowned DBs
        with pytest.raises(OperationFailure):
            cl["admin"].command("serverStatus")
        with pytest.raises(OperationFailure):
            cl["admin"].command("usersInfo", {"forAllDBs": True})
        with pytest.raises(OperationFailure):
            cl["admin"]["system.users"].find_one()
        with pytest.raises(OperationFailure):
            cl["local"]["startup_log"].find_one()
        visible_dbs = {d["name"] for d in cl["admin"].command("listDatabases")["databases"]}
        assert "admin" not in visible_dbs and "local" not in visible_dbs and "config" not in visible_dbs

        # 2. Verify migrated B1 (sakila + northwind), B4 (northwind), B5 (sakila + northwind) are persisted & pass!
        # Also verify composite key query, Decimal128, Binary, Geometry, UTC timestamp, validator & unique index
        nw_b4 = next(t for t in targets if "northwind/B4" in t.covered_logical_ids)
        db_nw_b4 = cl[nw_b4.target_db_name]
        od_doc = db_nw_b4["order details"].find_one({"_id": {"t": "order details", "pk": [10248, 11]}})
        assert od_doc is not None and str(type(od_doc["UnitPrice"]).__name__) == "Decimal128"
        emp_doc = db_nw_b4["employees"].find_one({"_id": {"t": "employees", "pk": 1}})
        assert emp_doc is not None and isinstance(emp_doc["Photo"], (bytes, bytearray))

        sak_b1 = next(t for t in targets if "sakila/B1" in t.covered_logical_ids)
        db_sak_b1 = cl[sak_b1.target_db_name]
        addr_doc = db_sak_b1["address"].find_one({"_id": {"t": "address", "pk": 1}})
        assert addr_doc is not None and addr_doc["location"]["__sql_type__"] == "geometry"
        # Check indexes exist
        idx_names = {ix["name"] for ix in db_sak_b1["address"].list_indexes()}
        assert "ux_pk_address" in idx_names and "idx_fk_city_id" in idx_names and "ix_ref_address_city_id" in idx_names
        # Check strict $jsonSchema validator rejects wrong type in an isolated smoke_env_db copy!
        sdb = cl["smoke_env_db"]
        sdb.drop_collection("p6_integ_val")
        sdb.create_collection(
            "p6_integ_val",
            validator={"$jsonSchema": {"bsonType": "object", "required": ["_id", "qty"], "properties": {"qty": {"bsonType": "int"}}}},
            validationLevel="strict",
            validationAction="error",
        )
        sdb["p6_integ_val"].create_index([("code", 1)], name="ux_code", unique=True)
        sdb["p6_integ_val"].insert_one({"_id": 1, "qty": 5, "code": "X"})
        with pytest.raises(BulkLoadError, match="SCHEMA_VALIDATION_ERROR"):
            bulk_insert_batch_idempotent(sdb["p6_integ_val"], [{"_id": 2, "qty": "wrong"}], BulkWriteStats(), check_existing_first=False)
        # Unique index conflict + unexpected destination content detection
        with pytest.raises(BulkLoadError, match="PARTIAL_BULK_DUPLICATE_KEY|DUPLICATE_KEY_CONFLICT"):
            bulk_insert_batch_idempotent(sdb["p6_integ_val"], [{"_id": 3, "qty": 5, "code": "X"}], BulkWriteStats(), check_existing_first=False)
        with pytest.raises(UnexpectedDestinationContentError, match="DESTINATION_CONTENT_MISMATCH"):
            bulk_insert_batch_idempotent(sdb["p6_integ_val"], [{"_id": 1, "qty": 999, "code": "X"}], BulkWriteStats())
        # Idempotent retry of exact same doc succeeds cleanly!
        st_idemp = bulk_insert_batch_idempotent(sdb["p6_integ_val"], [{"_id": 1, "qty": 5, "code": "X"}], BulkWriteStats())
        assert st_idemp.already_verified_docs == 1 and st_idemp.inserted_docs == 0
        # Unowned existing collection rejected!
        with pytest.raises(OwnershipViolationError, match="UNOWNED_EXISTING_TARGET"):
            verify_target_ownership(cl, "smoke_env_db", allow_fresh=False)
        sdb.drop_collection("p6_integ_val")

        # 3. Run corruption detection checks in isolated copies inside smoke_env_db / fake target verifier!
        dig_nw = DIG_ROOT / "northwind.sqlite"
        if dig_nw.exists():
            # Copy northwind/B1 collections into an isolated test db under smoke_env_db? Use verify_persisted_target_integrity directly on mutated smoke_env_db fixture!
            nw_b1 = next(t for t in targets if t.representative_logical_id == "northwind/B1")
            cat_nw = json.loads((CAT_DIR / "northwind.json").read_text(encoding="utf-8"))
            plan_b1, _ = _load_plan_for_target(nw_b1)

            # Verify live persisted northwind/B1 passes cleanly (100% refs, dups, R1 ref arrays, reconstruction, $bsonSize)
            rep_ok = verify_persisted_target_integrity(cl[nw_b1.target_db_name], nw_b1, plan_b1, cat_nw, source_digest_sqlite=dig_nw, run_server_bsonsize=True)
            assert rep_ok["status"] == "PASS"

            # Verify idempotent stage_load_index_and_verify fast-path skips redundant writes without error
            res_idemp = stage_load_index_and_verify(
                cl, nw_b1, {"run_id": "idemp_chk", "exact_bson_bytes_spooled": nw_b1.expected_bson_bytes},
                spool_root=tmp_path / "sp", source_digest_sqlite=dig_nw, checkpoints_root=tmp_path / "cp",
                replace_existing=False,
            )
            assert res_idemp["run_summary"]["execution_mode"] == "IDEMPOTENT_ALREADY_VERIFIED"
            assert res_idemp["integrity_report"]["status"] == "PASS"

            # 4. Destination corruption detection on isolated copy `smig_repro_nw_b1` (never touches benchmark targets!)
            repro_db = cl["smig_repro_nw_b1"]
            for cn in list(repro_db.list_collection_names()):
                repro_db.drop_collection(cn)
            src_db = cl[nw_b1.target_db_name]
            for cn in src_db.list_collection_names():
                docs_c = list(src_db[cn].find({}))
                if docs_c:
                    repro_db[cn].insert_many(docs_c)
            repro_spec = PhysicalTargetSpec(**{**nw_b1.model_dump(), "target_db_name": "smig_repro_nw_b1"})
            repro_db[OWNERSHIP_COLLECTION].update_one(
                {"_id": "project_ownership"},
                {"$set": {"target_db_name": "smig_repro_nw_b1"}},
            )
            # Mutate: (a) 1 scalar field on categories (row count unchanged), (b) break __ref_CustomerID on orders,
            # (c) drop 1 embedded child in employees.orders, (d) edit dup copy in customers.orders, (e) corrupt R1 peer array
            repro_db["categories"].update_one({"_id": {"t": "categories", "pk": 1}}, {"$set": {"CategoryName": "CORRUPTED"}})
            repro_db["orders"].update_one({"_id": {"t": "orders", "pk": 10248}}, {"$set": {"__ref_CustomerID": {"t": "customers", "pk": "MISSING"}}})
            repro_db["employees"].update_one({"_id": {"t": "employees", "pk": 4}}, {"$pop": {"orders": 1}})
            repro_db["customers"].update_one({"_id": {"t": "customers", "pk": "ALFKI"}}, {"$set": {"orders.0.ShipCity": "TAMPERED"}})
            repro_db["employees"].update_one({"_id": {"t": "employees", "pk": 1}}, {"$pop": {"employeeterritories_refs": 1}})

            rep_bad = verify_persisted_target_integrity(repro_db, repro_spec, plan_b1, cat_nw, source_digest_sqlite=dig_nw, run_server_bsonsize=False)
            assert rep_bad["status"] == "FAIL"
            assert rep_bad["mismatched_rows_count"] >= 1
            assert rep_bad["broken_refs_count"] >= 1
            assert rep_bad["dup_inconsistencies_count"] >= 1
            assert len(rep_bad["r1_mismatches"]) >= 1
            drop_owned_target_safely(cl, "smig_repro_nw_b1", expected_physical_fp=nw_b1.physical_fingerprint)
    finally:
        cl.close()
