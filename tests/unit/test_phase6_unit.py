"""Comprehensive DB-free unit & negative tests for Phase 6 migration engine (Sections 26 & 27)."""
from __future__ import annotations

import json
import sqlite3
from pathlib import Path

import pytest
from bson import Binary
from pymongo.errors import BulkWriteError, DuplicateKeyError

from schema_mig.bson_feasibility.document_builder import row_dict_to_bson_doc
from schema_mig.bson_feasibility.size_calculator import HARD_BSON_LIMIT_BYTES
from schema_mig.bson_feasibility.type_mapping import sql_value_to_bson
from schema_mig.migration.bson_spool import (
    SpoolIntegrityError,
    cleanup_target_spool,
    list_verified_collection_batches,
    read_and_verify_spool_batch,
    write_atomic_bson_spool_batch,
)
from schema_mig.migration.bulk_loader import (
    BulkLoadError,
    bulk_insert_batch_idempotent,
    split_batches_by_limits,
)
from schema_mig.migration.checkpoint import (
    CheckpointError,
    advance_checkpoint,
    load_checkpoint,
    save_checkpoint_atomic,
)
from schema_mig.migration.index_manager import (
    build_uniform_index_specs,
    validate_index_spec,
)
from schema_mig.migration.metrics import check_resource_guardrails
from schema_mig.migration.models import (
    BulkWriteStats,
    MigrationCheckpoint,
    StageTimings,
)
from schema_mig.migration.plan_loader import (
    PlanVerificationError,
    build_migration_matrix,
    load_and_verify_baseline_plan,
    load_and_verify_frozen_b5_plan,
    make_target_db_name,
)
from schema_mig.migration.recovery import prepare_resumable_checkpoint
from schema_mig.migration.schema_validation import build_collection_validator
from schema_mig.migration.semantic_constraints import classify_dataset_semantics
from schema_mig.migration.source_reader import hash_reconstructed_sql_row
from schema_mig.migration.target_provisioner import OwnershipViolationError
from schema_mig.schema.models import SchemaMappingPlan


def test_frozen_plan_loading_and_rejections(tmp_path: Path) -> None:
    # 1. Valid frozen plan loads cleanly
    plan, meta = load_and_verify_frozen_b5_plan("northwind", "balanced_fitting")
    assert plan.strategy_id == "B5" and meta["expected_root_docs"] == 3308

    # 2. Tampered frozen plan SHA-256 rejected
    tampered = tmp_path / "tampered_b5.json"
    tampered.write_text(plan.model_dump_json() + "\n// tampered", encoding="utf-8")
    with pytest.raises(PlanVerificationError, match="MODIFIED_FROZEN_PLAN_SHA256"):
        load_and_verify_frozen_b5_plan("northwind", "balanced_fitting", plan_override_path=tampered)

    # 3. Unknown strategy rejected
    with pytest.raises(PlanVerificationError, match="UNKNOWN_STRATEGY_ID"):
        load_and_verify_baseline_plan("northwind", "B9")

    # 4. Infeasible B3 plan rejected loudly (never substituted!)
    with pytest.raises(PlanVerificationError, match="INFEASIBLE_PLAN_REJECTED"):
        load_and_verify_baseline_plan("sakila", "B3")

    # 5. Snapshot mismatch inside manifest rejected
    mf_orig = json.loads(Path("artifacts/optimizer/frozen_schema_manifest.json").read_text(encoding="utf-8"))
    mf_orig["plans"][0]["snapshot_fingerprint"] = "0" * 64
    bad_mf = tmp_path / "bad_manifest.json"
    bad_mf.write_text(json.dumps(mf_orig), encoding="utf-8")
    e0 = mf_orig["plans"][0]
    with pytest.raises(PlanVerificationError, match="SNAPSHOT_FINGERPRINT_MISMATCH"):
        load_and_verify_frozen_b5_plan(e0["dataset"], e0["fitting_workload"], manifest_path=bad_mf)


def test_migration_matrix_equivalence_and_naming() -> None:
    _logical, targets, stats = build_migration_matrix()
    assert stats["total_logical_entries"] == 32
    assert stats["eligible_logical_entries"] == 28
    assert stats["infeasible_b3_entries"] == 4
    assert stats["distinct_physical_document_representations"] == 18
    assert len(targets) == stats["distinct_deployment_targets_under_uniform_policy"]
    # Invalid long or dot target DB names rejected
    with pytest.raises(ValueError, match="Invalid MongoDB target"):
        make_target_db_name("sakila", "b1", "bad.name", "123456")
    assert len(make_target_db_name("tpch_sf01", "b5_anal", "abcdef", "123456")) < 64


def test_bson_spool_atomicity_and_corruption_detection(tmp_path: Path) -> None:
    docs = [{"_id": {"t": "p", "pk": i}, "v": f"row_{i}"} for i in range(5)]
    bm = write_atomic_bson_spool_batch(
        tmp_path, target_db_name="smig_test_db", collection_name="items", batch_seq=0,
        docs=docs, snapshot_fingerprint="snap1", physical_fingerprint="pfp1",
    )
    metas = list_verified_collection_batches(
        tmp_path, target_db_name="smig_test_db", collection_name="items",
        expected_snapshot_fp="snap1", expected_physical_fp="pfp1",
    )
    assert len(metas) == 1
    out_docs, out_bytes = read_and_verify_spool_batch(tmp_path, bm)
    assert out_docs == docs and out_bytes == bm.total_bson_bytes

    # Snapshot mismatch rejected
    with pytest.raises(SpoolIntegrityError, match="SPOOL_SNAPSHOT_MISMATCH"):
        list_verified_collection_batches(
            tmp_path, target_db_name="smig_test_db", collection_name="items",
            expected_snapshot_fp="wrong_snap", expected_physical_fp="pfp1",
        )

    # Corrupted spool batch bytes caught by SHA-256
    cdir = tmp_path / "smig_test_db" / "items"
    dp = cdir / bm.data_file
    dp.write_bytes(dp.read_bytes()[:-1] + b"\xff")
    with pytest.raises(SpoolIntegrityError, match="CORRUPTED_SPOOL_BATCH"):
        read_and_verify_spool_batch(tmp_path, bm)

    # Dangling temp file rejected as incomplete
    (cdir / ".tmp_batch_000001.bsonbatch").write_bytes(b"partial")
    with pytest.raises(SpoolIntegrityError, match="INCOMPLETE_SPOOL_TEMP_FILES"):
        list_verified_collection_batches(
            tmp_path, target_db_name="smig_test_db", collection_name="items",
            expected_snapshot_fp="snap1", expected_physical_fp="pfp1",
        )
    (cdir / ".tmp_batch_000001.bsonbatch").unlink()

    # Oversized document (>16 MiB) rejected inside spool writer
    with pytest.raises(SpoolIntegrityError, match="SPOOL_BOUNDARY_VIOLATION"):
        write_atomic_bson_spool_batch(
            tmp_path, target_db_name="smig_test_db", collection_name="huge", batch_seq=0,
            docs=[{"_id": 1, "b": Binary(b"x" * HARD_BSON_LIMIT_BYTES)}],
            snapshot_fingerprint="snap1", physical_fingerprint="pfp1",
        )

    assert cleanup_target_spool(tmp_path, "smig_test_db") is True
    with pytest.raises(ValueError, match="REFUSING_UNSAFE_CLEANUP"):
        cleanup_target_spool(tmp_path, "sakila")


def test_checkpoint_lifecycle_corruption_and_recovery(tmp_path: Path) -> None:
    cp = MigrationCheckpoint(
        run_id="r1", target_db_name="smig_test_cp", dataset="northwind",
        representative_logical_id="northwind/B1", snapshot_fingerprint="s1",
        plan_sha256="p1", physical_fingerprint="pf1",
    )
    save_checkpoint_atomic(tmp_path, cp)
    advance_checkpoint(tmp_path, cp, "LOADING", last_completed_collection="orders", last_completed_batch=2, acknowledged_docs_delta=500)
    loaded = load_checkpoint(tmp_path, "smig_test_cp", expected_snapshot_fp="s1", expected_plan_sha256="p1", expected_physical_fp="pf1")
    assert loaded is not None and loaded.state == "LOADING" and loaded.acknowledged_docs == 500

    resumable = prepare_resumable_checkpoint(tmp_path, "smig_test_cp", expected_snapshot_fp="s1", expected_plan_sha256="p1", expected_physical_fp="pf1")
    assert resumable is not None and resumable.last_completed_batch == 2

    # Plan mismatch detected
    with pytest.raises(CheckpointError, match="CHECKPOINT_PLAN_MISMATCH"):
        load_checkpoint(tmp_path, "smig_test_cp", expected_plan_sha256="wrong")

    # Corrupted checkpoint JSON detected
    cp_file = tmp_path / "smig_test_cp.checkpoint.json"
    cp_file.write_text("{corrupt", encoding="utf-8")
    with pytest.raises(CheckpointError, match="CORRUPTED_CHECKPOINT"):
        load_checkpoint(tmp_path, "smig_test_cp")


def test_validators_indexes_semantics_and_resource_guardrails() -> None:
    cat = json.loads(Path("artifacts/datasets/catalogs/sakila.json").read_text(encoding="utf-8"))
    plan = SchemaMappingPlan.model_validate_json(Path("artifacts/optimizer/schema_plans/sakila/B5_balanced_fitting.json").read_text(encoding="utf-8"))
    addr_col = next(c for c in plan.collections if c.collection_name == "address")
    val = build_collection_validator(plan, addr_col, cat)
    assert val["validationLevel"] == "strict" and val["validationAction"] == "error"
    assert "location" in val["validator"]["$jsonSchema"]["required"]

    specs_by_col, diags = build_uniform_index_specs(plan, cat)
    assert specs_by_col.get("address")
    assert isinstance(diags, list)

    # Parallel array compound index rejected explicitly!
    ok_idx, reason = validate_index_spec([("arr1.a", 1), ("arr2.b", 1)], array_fields={"arr1", "arr2"})
    assert ok_idx is False and "UNSUPPORTED_MULTIKEY_PARALLEL_ARRAYS" in (reason or "")

    # Semantic classification covers 14+ categories accurately
    rules, objs = classify_dataset_semantics("sakila", cat, plan)
    assert len(rules) >= 14 and objs["views_count"] == 7 and objs["triggers_count"] == 6

    # Unsupported type & field collision rejected
    with pytest.raises(ValueError, match="Unsupported SQL data type"):
        sql_value_to_bson("abc", "xml")
    with pytest.raises(ValueError, match="FIELD_PATH_COLLISION"):
        row_dict_to_bson_doc("t", {"id": 1, "_id": 1}, {"primary_key": ["id"], "columns": [{"name": "_id", "data_type": "int"}]})

    # Resource disk guardrail
    with pytest.raises(RuntimeError, match="LOW_DISK_GUARDRAIL_TRIGGERED"):
        check_resource_guardrails(min_free_disk_gb=999999.0)


def test_batch_splitting_timings_and_mocked_partial_bulk_failure() -> None:
    docs = [{"_id": i, "payload": "a" * 300} for i in range(10)]
    batches = split_batches_by_limits(docs, max_docs_per_batch=100, max_bytes_per_batch=900)
    assert len(batches) >= 3 and sum(len(b) for b in batches) == 10

    tm = StageTimings(source_extraction_and_transform_s=1.2, bulk_insertion_s=0.8, wall_clock_total_s=2.0, stage_sum_s=2.0)
    assert tm.wall_clock_total_s == 2.0

    # Mocked collection triggering BulkWriteError(code=11000) and DuplicateKeyError
    class _FakeCol:
        name = "fake_col"

        def with_options(self, **_: object) -> _FakeCol:
            return self

        def find(self, *_: object, **__: object) -> list[dict[str, object]]:
            return []

        def insert_many(self, *_: object, **__: object) -> None:
            raise BulkWriteError({"nInserted": 1, "writeErrors": [{"code": 11000, "errmsg": "dup"}]})

    st = BulkWriteStats()
    with pytest.raises(BulkLoadError, match="PARTIAL_BULK_DUPLICATE_KEY"):
        bulk_insert_batch_idempotent(_FakeCol(), [{"_id": 1}, {"_id": 2}], st)  # type: ignore[arg-type]
    assert st.inserted_docs == 1 and st.failed_docs == 1

    class _DupCol(_FakeCol):
        def insert_many(self, *_: object, **__: object) -> None:
            raise DuplicateKeyError("dup_conflict")

    with pytest.raises(BulkLoadError, match="DUPLICATE_KEY_CONFLICT"):
        bulk_insert_batch_idempotent(_DupCol(), [{"_id": 9}], BulkWriteStats())  # type: ignore[arg-type]


def test_typed_fingerprinting_and_unowned_prefix_rejection() -> None:
    tinfo = {"columns": [{"name": "a", "data_type": "int"}, {"name": "b", "data_type": "varchar"}]}
    h_val = hash_reconstructed_sql_row(tinfo, {"a": 1, "b": None})
    h_chg = hash_reconstructed_sql_row(tinfo, {"a": 1, "b": "changed"})
    assert h_val != h_chg

    # Unowned DB name fails before touching server
    from pymongo import MongoClient
    cl = MongoClient(host="127.0.0.1", port=27017, serverSelectionTimeoutMS=50)
    try:
        from schema_mig.migration.target_provisioner import verify_target_ownership
        with pytest.raises(OwnershipViolationError, match="UNOWNED_DB_PREFIX_REJECTED"):
            verify_target_ownership(cl, "random_user_db")
    finally:
        cl.close()

    # Keep sqlite import check deterministic
    assert sqlite3.sqlite_version
