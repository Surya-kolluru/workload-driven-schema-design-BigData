"""Phase 1 Task 1.6 MongoDB 8.0 + mongosh smoke test (credentials never printed)."""
from __future__ import annotations

import json
import os
import subprocess
from decimal import Decimal
from pathlib import Path
from urllib.parse import quote_plus

import bson
from bson.decimal128 import Decimal128
from pymongo import ASCENDING, MongoClient
from pymongo.errors import OperationFailure

ROOT = Path(__file__).resolve().parents[2]
SECRETS = ROOT / "runtime" / "secrets" / "mongo_credentials.json"
MONGOSH = ROOT / "runtime" / "mongosh" / "bin" / "mongosh.exe"
RESULT_PATH = ROOT / "artifacts" / "environment" / "mongodb_smoke_result.json"


def main() -> int:
    creds = json.loads(SECRETS.read_text(encoding="utf-8"))
    results: dict = {"status": "FAIL", "checks": {}}

    # 1. mongosh version & authenticated ping
    ms_ver = subprocess.check_output([str(MONGOSH), "--version"], text=True).strip()
    results["mongosh_version"] = ms_ver
    env = os.environ.copy()
    env["BD_MG_PW"] = creds["app_password"]
    ms_out = subprocess.check_output(
        [
            str(MONGOSH),
            f"mongodb://127.0.0.1:27017/{creds['app_db']}",
            "--username",
            creds["app_user"],
            "--password",
            env["BD_MG_PW"],
            "--authenticationDatabase",
            creds["app_db"],
            "--quiet",
            "--eval",
            "JSON.stringify({ok: db.runCommand({ping:1}).ok, version: db.version()})",
        ],
        env=env,
        text=True,
    ).strip()
    ms_json = json.loads(ms_out.splitlines()[-1])
    assert ms_json["ok"] == 1 and ms_json["version"].startswith("8.0.")
    results["server_version"] = ms_json["version"]
    results["checks"]["mongosh_auth_ping"] = "PASS"

    # 2. Verify unauthorized operation is rejected
    unauth = MongoClient("mongodb://127.0.0.1:27017/", serverSelectionTimeoutMS=5000)
    unauth_rejected = False
    try:
        list(unauth[creds["app_db"]]["smoke_customers"].find().limit(1))
    except OperationFailure:
        unauth_rejected = True
    finally:
        unauth.close()
    assert unauth_rejected, "Unauthenticated read unexpectedly succeeded!"
    results["checks"]["unauthorized_rejected"] = "PASS"

    # 3. Authenticated PyMongo client tests
    uri = (
        f"mongodb://{quote_plus(creds['app_user'])}:{quote_plus(creds['app_password'])}"
        f"@127.0.0.1:27017/{creds['app_db']}?authSource={creds['app_db']}"
    )
    client = MongoClient(uri, serverSelectionTimeoutMS=5000)
    try:
        db = client[creds["app_db"]]
        ping = db.command("ping")
        assert ping["ok"] == 1
        hello = db.command("hello")
        max_bson = hello["maxBsonObjectSize"]
        results["max_bson_object_size"] = max_bson
        assert max_bson == 16_777_216, f"Expected 16777216, got {max_bson}"
        results["checks"]["server_max_bson_16777216"] = "PASS"

        # Clean smoke collections
        cust = db["smoke_customers"]
        ords = db["smoke_orders"]
        cust.drop()
        ords.drop()

        # Embedded doc + array + Decimal128 + null
        cust.insert_many(
            [
                {"_id": 1, "name": "Alice", "note": "vip", "tags": ["a", "b"], "profile": {"tier": 1}},
                {"_id": 2, "name": "Bob", "note": None, "tags": ["b"], "profile": {"tier": 2}},
                {"_id": 3, "name": "Carol", "note": "new", "tags": [], "profile": {"tier": 3}},
            ]
        )
        ords.insert_many(
            [
                {"_id": 101, "cust_id": 1, "amount": Decimal128("120.50"), "discount": Decimal128("10.00")},
                {"_id": 102, "cust_id": 1, "amount": Decimal128("79.50"), "discount": None},
                {"_id": 103, "cust_id": 2, "amount": Decimal128("300.00"), "discount": Decimal128("0.00")},
                {"_id": 104, "cust_id": 3, "amount": Decimal128("50.00"), "discount": None},
            ]
        )
        # Update & delete
        ords.update_one({"_id": 104}, {"$set": {"amount": Decimal128("65.25")}})
        assert ords.find_one({"_id": 104})["amount"].to_decimal() == Decimal("65.25")
        ords.delete_one({"_id": 104})
        assert ords.count_documents({}) == 3
        results["checks"]["crud_embedded_arrays_decimal128_null"] = "PASS"

        # Index creation
        idx_name = ords.create_index([("cust_id", ASCENDING)], name="idx_cust_id")
        assert "idx_cust_id" in ords.index_information()
        results["checks"]["index_creation"] = idx_name

        # Referenced $lookup + aggregation pipeline (hand-written MQL)
        pipeline = [
            {"$lookup": {"from": "smoke_orders", "localField": "_id", "foreignField": "cust_id", "as": "orders"}},
            {
                "$project": {
                    "_id": 1,
                    "name": 1,
                    "cnt": {"$size": "$orders"},
                    "total": {"$sum": "$orders.amount"},
                }
            },
            {"$sort": {"_id": 1}},
        ]
        def as_dec(v):
            return v.to_decimal() if isinstance(v, Decimal128) else Decimal(v)

        agg = [(d["_id"], d["name"], d["cnt"], as_dec(d["total"])) for d in cust.aggregate(pipeline)]
        expected = [
            (1, "Alice", 2, Decimal("200.00")),
            (2, "Bob", 1, Decimal("300.00")),
            (3, "Carol", 0, Decimal("0")),
        ]
        assert agg == expected, f"$lookup agg mismatch: {agg}"
        results["checks"]["lookup_aggregation"] = "PASS"

        # Exact BSON byte-size calculation via PyMongo's bson module
        sample_doc = cust.find_one({"_id": 1})
        encoded = bson.encode(sample_doc)
        assert isinstance(encoded, bytes) and 0 < len(encoded) < max_bson
        results["bson_module"] = bson.__file__
        results["sample_doc_bson_bytes"] = len(encoded)
        results["checks"]["exact_bson_sizing"] = "PASS"
    finally:
        client.close()

    results["status"] = "PASS"
    RESULT_PATH.parent.mkdir(parents=True, exist_ok=True)
    RESULT_PATH.write_text(json.dumps(results, indent=2), encoding="utf-8")
    print(json.dumps(results, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
