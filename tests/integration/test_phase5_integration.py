"""Phase 5 fail-closed live integration tests against MySQL 8.4 and MongoDB 8.0.

Run MySQL and MongoDB tests sequentially:
  REQUIRE_MYSQL_INTEGRATION=1 pytest tests/integration/test_phase5_integration.py -k "not mongo" -v
  REQUIRE_MONGO_INTEGRATION=1 pytest tests/integration/test_phase5_integration.py -k "mongo" -v
"""
from __future__ import annotations

import json
import os

import pymysql
import pymysql.cursors
import pytest
from bson import BSON, Binary
from pymongo import MongoClient
from pymongo.errors import DocumentTooLarge, PyMongoError, WriteError

from schema_mig.bson_feasibility.document_builder import (
    _col_select_exprs,
    row_dict_to_bson_doc,
    stream_collection_documents,
)
from schema_mig.bson_feasibility.lineage import verify_row_round_trip
from schema_mig.bson_feasibility.size_calculator import (
    HARD_BSON_LIMIT_BYTES,
    encode_exact_bson_bytes,
)
from schema_mig.bson_feasibility.type_mapping import SHARED_CODEC_OPTIONS
from schema_mig.datasets.db import PROJECT_ROOT, connect_readonly
from schema_mig.schema.models import SchemaMappingPlan

CAT_DIR = PROJECT_ROOT / "artifacts" / "datasets" / "catalogs"
BASE_PLANS = PROJECT_ROOT / "artifacts" / "baselines" / "schema_plans"
OPT_PLANS = PROJECT_ROOT / "artifacts" / "optimizer" / "schema_plans"
MONGO_SECRETS = PROJECT_ROOT / "runtime" / "secrets" / "mongo_credentials.json"


def _mysql_up() -> bool:
    req = os.environ.get("REQUIRE_MYSQL_INTEGRATION", "").strip() == "1"
    try:
        c = connect_readonly("sakila")
        c.close()
        return True
    except (pymysql.MySQLError, OSError, RuntimeError, ValueError) as exc:
        if req:
            raise RuntimeError(f"REQUIRE_MYSQL_INTEGRATION=1 refusing silent skip: {exc}") from exc
        return False


def _mongo_up() -> bool:
    req = os.environ.get("REQUIRE_MONGO_INTEGRATION", "").strip() == "1"
    try:
        creds = json.loads(MONGO_SECRETS.read_text(encoding="utf-8"))
        cl = MongoClient(
            host="127.0.0.1", port=27017,
            username=creds["app_user"], password=creds["app_password"],
            authSource=creds["app_db"], serverSelectionTimeoutMS=3000,
        )
        cl.server_info()
        cl.close()
        return True
    except (PyMongoError, OSError, RuntimeError, ValueError) as exc:
        if req:
            raise RuntimeError(f"REQUIRE_MONGO_INTEGRATION=1 refusing silent skip: {exc}") from exc
        return False


@pytest.mark.skipif(not _mysql_up(), reason="MySQL 8.4 is not running")
def test_mysql_streaming_roundtrip_all_special_types() -> None:
    for ds, tbl in [
        ("sakila", "address"),      # GEOMETRY SRID 0 + TIMESTAMP
        ("sakila", "film"),         # YEAR, ENUM, SET, DECIMAL, TEXT
        ("sakila", "staff"),        # BLOB
        ("northwind", "employees"), # LONGBLOB, LONGTEXT, DATETIME, self-ref NULL
        ("northwind", "order details"),  # composite PK, DECIMAL(19,4), DOUBLE
        ("tpch_sf001", "lineitem"), # composite PK, DECIMAL(15,2), DATE
    ]:
        cat = json.loads((CAT_DIR / f"{ds}.json").read_text(encoding="utf-8"))
        tinfo = cat["tables"][tbl]
        exprs, _ = _col_select_exprs(tinfo)
        conn = connect_readonly(ds)
        try:
            with conn.cursor(pymysql.cursors.DictCursor) as cur:
                cur.execute(f"SELECT {', '.join(exprs)} FROM `{ds}`.`{tbl}` LIMIT 5")
                rows = cur.fetchall()
                assert rows
                for r in rows:
                    doc = row_dict_to_bson_doc(tbl, r, tinfo)
                    ok, diffs = verify_row_round_trip(r, doc, tinfo)
                    assert ok, f"{ds}.{tbl}: {diffs}"
                    sz, _ = encode_exact_bson_bytes(doc)
                    assert 0 < sz <= HARD_BSON_LIMIT_BYTES
        finally:
            conn.close()


@pytest.mark.skipif(not _mysql_up(), reason="MySQL 8.4 is not running")
def test_mysql_b1_duplicated_and_pure_r1_streaming() -> None:
    cat_nw = json.loads((CAT_DIR / "northwind.json").read_text(encoding="utf-8"))
    b1_nw = SchemaMappingPlan.model_validate_json((BASE_PLANS / "northwind" / "B1.json").read_text(encoding="utf-8"))
    emp_col = next(c for c in b1_nw.collections if c.collection_name == "employees")
    c_r = connect_readonly("northwind")
    c_a = connect_readonly("northwind")
    try:
        docs = list(stream_collection_documents(c_r, c_a, "northwind", cat_nw, b1_nw, emp_col, batch_size=50))
        assert len(docs) == 9
        # Verify both R1 pure ref array (employeeterritories_refs) and R4 duplicated orders[] present!
        assert all("employeeterritories_refs" in d and "orders" in d for d, _ in docs)
        assert sum(len(d["employeeterritories_refs"]) for d, _ in docs) == 49
        assert sum(len(d["orders"]) for d, _ in docs) == 830
    finally:
        c_r.close()
        c_a.close()


@pytest.mark.skipif(not _mysql_up(), reason="MySQL 8.4 is not running")
def test_mysql_final_b5_exact_bson_validation() -> None:
    p_path = OPT_PLANS / "sakila" / "B5_balanced_fitting.json"
    if not p_path.exists():
        pytest.skip("Optimizer plans not yet generated")
    cat = json.loads((CAT_DIR / "sakila.json").read_text(encoding="utf-8"))
    b5 = SchemaMappingPlan.model_validate_json(p_path.read_text(encoding="utf-8"))
    c_r = connect_readonly("sakila")
    c_a = connect_readonly("sakila")
    try:
        for col in b5.collections:
            cnt = 0
            for doc, _ in stream_collection_documents(c_r, c_a, "sakila", cat, b5, col, batch_size=250):
                sz, dp = encode_exact_bson_bytes(doc)
                assert sz <= HARD_BSON_LIMIT_BYTES and dp <= 100
                cnt += 1
            assert cnt == int(cat["tables"][col.root_table]["exact_row_count"])
    finally:
        c_r.close()
        c_a.close()


@pytest.mark.skipif(not _mongo_up(), reason="MongoDB 8.0 is not running")
def test_mongo_bson_exact_boundary_and_bsonsize() -> None:
    creds = json.loads(MONGO_SECRETS.read_text(encoding="utf-8"))
    client = MongoClient(
        host="127.0.0.1", port=27017,
        username=creds["app_user"], password=creds["app_password"],
        authSource=creds["app_db"], serverSelectionTimeoutMS=10000,
    )
    col_name = "p5_integ_boundary"
    try:
        db = client[creds["app_db"]]
        db.drop_collection(col_name)
        col = db[col_name]
        ov = len(BSON.encode({"_id": 1, "p": b""}, codec_options=SHARED_CODEC_OPTIONS))
        d_ok = {"_id": 1, "p": Binary(b"B" * (HARD_BSON_LIMIT_BYTES - ov))}
        d_over = {"_id": 2, "p": Binary(b"B" * (HARD_BSON_LIMIT_BYTES - ov + 1))}
        col.insert_one(d_ok)
        agg = list(col.aggregate([{"$match": {"_id": 1}}, {"$project": {"sz": {"$bsonSize": "$$ROOT"}}}]))
        assert int(agg[0]["sz"]) == HARD_BSON_LIMIT_BYTES
        with pytest.raises((DocumentTooLarge, WriteError)):
            col.insert_one(d_over)
        assert col.count_documents({"_id": 2}) == 0
        db.drop_collection(col_name)
    finally:
        client.close()


@pytest.mark.skipif(not _mysql_up(), reason="MySQL 8.4 is not running")
def test_mysql_frozen_b5_northwind_exact_and_manifest() -> None:
    from schema_mig.datasets.integrity import sha256_file

    mf_path = PROJECT_ROOT / "artifacts" / "optimizer" / "frozen_schema_manifest.json"
    if not mf_path.exists():
        pytest.skip("frozen_schema_manifest.json not yet generated")
    mf = json.loads(mf_path.read_text(encoding="utf-8"))
    assert mf["frozen_count"] == 16 and mf["all_exact_verified"] is True
    assert mf.get("objective_implementation_version") == "2.0.0-template-accounting"
    for entry in mf["plans"]:
        assert sha256_file(PROJECT_ROOT / entry["plan_file"]) == entry["plan_sha256"]
        assert entry["growth_feasibility"]["primary_2x_status"] == "GROWTH_SCENARIO_FEASIBLE"
        assert entry["exact_bson_verification"]["status"] == "CURRENT_EXACT_FEASIBLE"

    # Live exact scan of northwind/B5_balanced_fitting (contains DUPLICATED_EMBEDDING region->territories)
    cat = json.loads((CAT_DIR / "northwind.json").read_text(encoding="utf-8"))
    b5 = SchemaMappingPlan.model_validate_json((OPT_PLANS / "northwind" / "B5_balanced_fitting.json").read_text(encoding="utf-8"))
    c_r = connect_readonly("northwind")
    c_a = connect_readonly("northwind")
    try:
        tot = 0
        for col in b5.collections:
            for doc, _ in stream_collection_documents(c_r, c_a, "northwind", cat, b5, col, batch_size=250):
                sz, dp = encode_exact_bson_bytes(doc)
                assert sz <= HARD_BSON_LIMIT_BYTES and dp <= 100
                tot += 1
        assert tot == 3308
    finally:
        c_r.close()
        c_a.close()


@pytest.mark.skipif(not _mongo_up(), reason="MongoDB 8.0 is not running")
def test_mongo_composite_id_and_duplicate_key_rejection() -> None:
    from pymongo.errors import DuplicateKeyError

    creds = json.loads(MONGO_SECRETS.read_text(encoding="utf-8"))
    client = MongoClient(
        host="127.0.0.1", port=27017,
        username=creds["app_user"], password=creds["app_password"],
        authSource=creds["app_db"], serverSelectionTimeoutMS=10000,
    )
    col_name = "p5_integ_composite_id"
    try:
        db = client[creds["app_db"]]
        db.drop_collection(col_name)
        col = db[col_name]
        cid = {"t": "order details", "pk": [10248, 11]}
        col.insert_one({"_id": cid, "qty": 12})
        assert col.find_one({"_id": cid})["qty"] == 12
        with pytest.raises(DuplicateKeyError):
            col.insert_one({"_id": cid, "qty": 99})
        db.drop_collection(col_name)
    finally:
        client.close()
