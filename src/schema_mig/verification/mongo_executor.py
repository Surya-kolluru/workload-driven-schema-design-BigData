"""MongoDB 8.0 hand-written MQL executor & isolated scratch target helper (Phase 7 — Sections 16, 18)."""
from __future__ import annotations

import time
from typing import Any

from pymongo import MongoClient
from pymongo.errors import PyMongoError

from queries.mql import MqlQuerySpec
from schema_mig.bson_feasibility.type_mapping import SHARED_CODEC_OPTIONS
from schema_mig.migration.target_provisioner import (
    OWNERSHIP_COLLECTION,
    OwnershipViolationError,
    connect_scoped_mig_writer,
    drop_owned_target_safely,
    ensure_scoped_mig_writer_user,
)


def execute_mongo_read_spec(
    client: MongoClient[dict[str, Any]],
    target_db_name: str,
    spec: MqlQuerySpec,
) -> dict[str, Any]:
    """Execute a manually authored MqlQuerySpec on MongoDB 8.0, materializing complete cursor results."""
    db = client[target_db_name]
    col = db.get_collection(spec.collection, codec_options=SHARED_CODEC_OPTIONS)
    t0 = time.perf_counter()
    try:
        if spec.mode == "find":
            cur = col.find(spec.find_filter, spec.find_projection, collation=spec.collation)
            if spec.find_sort:
                cur = cur.sort(spec.find_sort)
            if spec.find_limit is not None:
                cur = cur.limit(spec.find_limit)
            rows = list(cur)
        elif spec.mode == "aggregate":
            agg_kw: dict[str, Any] = {"allowDiskUse": True}
            if spec.collation is not None:
                agg_kw["collation"] = spec.collation
            cur = col.aggregate(spec.pipeline, **agg_kw)
            rows = list(cur)
        else:
            raise ValueError(f"Unsupported MqlQuerySpec mode: {spec.mode}")
        return {
            "status": "OK",
            "rows": rows,
            "row_count": len(rows),
            "duration_ms": round((time.perf_counter() - t0) * 1000.0, 3),
            "error": None,
        }
    except PyMongoError as exc:
        return {
            "status": "ERROR",
            "rows": [],
            "row_count": 0,
            "duration_ms": round((time.perf_counter() - t0) * 1000.0, 3),
            "error": f"{type(exc).__name__}: {exc}",
        }


def grant_scratch_dbs_to_mig_writer(scratch_db_names: list[str]) -> None:
    """Grant scoped mig_writer access on existing smig_* targets & test DBs PLUS explicit `smig_exp_*` scratch DBs."""
    from schema_mig.migration.plan_loader import build_migration_matrix
    _, targets, _ = build_migration_matrix()
    preserved_test_dbs = ["smig_repro_nw_b1", "smig_test_spool_nw"]
    all_allowed = [t.target_db_name for t in targets] + preserved_test_dbs + list(scratch_db_names)
    for s in scratch_db_names:
        if not s.startswith("smig_exp_"):
            raise OwnershipViolationError(f"Scratch Mongo DB must start with 'smig_exp_', got '{s}'")
    ensure_scoped_mig_writer_user(all_allowed)


def clone_target_to_scratch(
    client: MongoClient[dict[str, Any]],
    *,
    source_db_name: str,
    scratch_db_name: str,
    physical_fingerprint: str,
) -> None:
    """Clone an immutable migrated target DB to a disposable `smig_exp_*` scratch DB with indexes & validators."""
    if not scratch_db_name.startswith("smig_exp_"):
        raise OwnershipViolationError(f"Refusing non-scratch destination '{scratch_db_name}'")

    src = client[source_db_name]
    dst = client[scratch_db_name]
    for cn in list(dst.list_collection_names()):
        dst.drop_collection(cn)

    col_infos = {c["name"]: c for c in src.list_collections()}
    for cn in sorted(col_infos):
        info = col_infos[cn]
        opts = info.get("options", {})
        create_kw: dict[str, Any] = {}
        if "validator" in opts:
            create_kw["validator"] = opts["validator"]
            create_kw["validationLevel"] = opts.get("validationLevel", "strict")
            create_kw["validationAction"] = opts.get("validationAction", "error")
        dst.create_collection(cn, **create_kw)

        src_col = src.get_collection(cn, codec_options=SHARED_CODEC_OPTIONS)
        dst_col = dst.get_collection(cn, codec_options=SHARED_CODEC_OPTIONS)
        batch: list[dict[str, Any]] = []
        for doc in src_col.find({}):
            batch.append(doc)
            if len(batch) >= 500:
                dst_col.insert_many(batch, ordered=True)
                batch.clear()
        if batch:
            dst_col.insert_many(batch, ordered=True)

        if cn != OWNERSHIP_COLLECTION:
            for ix in src_col.list_indexes():
                if ix["name"] == "_id_":
                    continue
                keys = [(k, int(v) if isinstance(v, (int, float)) else v) for k, v in ix["key"].items()]
                dst_col.create_index(
                    keys,
                    name=ix["name"],
                    unique=bool(ix.get("unique", False)),
                    sparse=bool(ix.get("sparse", False)),
                )

    dst[OWNERSHIP_COLLECTION].update_one(
        {"_id": "project_ownership"},
        {"$set": {"target_db_name": scratch_db_name, "physical_fingerprint": physical_fingerprint, "project_owned": True}},
        upsert=True,
    )


def cleanup_scratch_mongo_db(
    client: MongoClient[dict[str, Any]] | None,
    *,
    scratch_db_name: str,
    physical_fingerprint: str,
) -> None:
    if not scratch_db_name.startswith("smig_exp_"):
        raise OwnershipViolationError(f"Refusing cleanup on non-scratch DB '{scratch_db_name}'")
    own_cl = client is None
    cl = client or connect_scoped_mig_writer()
    try:
        if scratch_db_name in cl.list_database_names():
            drop_owned_target_safely(cl, scratch_db_name, expected_physical_fp=physical_fingerprint)
    finally:
        if own_cl:
            cl.close()
