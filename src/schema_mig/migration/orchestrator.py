"""Two-stage sequential MySQL-to-MongoDB migration orchestrator with checkpoint recovery (Phase 6)."""
from __future__ import annotations

import json
import time
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from pymongo import MongoClient

from schema_mig.bson_feasibility.size_calculator import (
    HARD_BSON_LIMIT_BYTES,
    MAX_NESTING_DEPTH,
)
from schema_mig.datasets.db import PROJECT_ROOT
from schema_mig.migration.bson_spool import (
    cleanup_target_spool,
    iter_spool_collections_and_batches,
    write_atomic_bson_spool_batch,
)
from schema_mig.migration.bulk_loader import bulk_insert_batch_idempotent
from schema_mig.migration.checkpoint import advance_checkpoint, save_checkpoint_atomic
from schema_mig.migration.index_manager import provision_indexes_for_database
from schema_mig.migration.integrity_verifier import verify_persisted_target_integrity
from schema_mig.migration.metrics import (
    check_resource_guardrails,
    collect_storage_observations,
)
from schema_mig.migration.models import (
    BulkWriteStats,
    MigrationCheckpoint,
    MigrationRunSummary,
    PhysicalTargetSpec,
    StageTimings,
)
from schema_mig.migration.plan_loader import (
    load_and_verify_baseline_plan,
    load_and_verify_frozen_b5_plan,
)
from schema_mig.migration.recovery import prepare_resumable_checkpoint
from schema_mig.migration.source_reader import (
    extract_collection_stream,
    verify_readonly_grants_and_general_log,
)
from schema_mig.migration.target_provisioner import (
    OWNERSHIP_COLLECTION,
    provision_target_collections,
    verify_target_ownership,
)
from schema_mig.schema.models import SchemaMappingPlan

CAT_DIR = PROJECT_ROOT / "artifacts" / "datasets" / "catalogs"


def _utc_now() -> str:
    return datetime.now(UTC).isoformat()


def _load_plan_for_target(spec: PhysicalTargetSpec) -> tuple[SchemaMappingPlan, dict[str, Any]]:
    rep = spec.representative_logical_id
    ds, suffix = rep.split("/", 1)
    if suffix in ("B1", "B2", "B4"):
        return load_and_verify_baseline_plan(ds, suffix)
    if suffix.startswith("B5_"):
        return load_and_verify_frozen_b5_plan(ds, suffix.removeprefix("B5_"))
    raise ValueError(f"Unsupported representative logical id: {rep}")


def stage_extract_to_spool(
    spec: PhysicalTargetSpec,
    *,
    spool_root: Path,
    checkpoints_root: Path,
    parent_batch_size: int = 500,
    max_docs_per_batch: int = 500,
    max_bytes_per_batch: int = 8_388_608,
    min_free_disk_gb: float = 10.0,
) -> dict[str, Any]:
    """Stage A (MySQL ON, MongoDB OFF): Verify plan/source, extract & encode atomic verified BSON spool batches."""
    t_wall0 = time.perf_counter()
    check_resource_guardrails(min_free_disk_gb=min_free_disk_gb)
    run_id = f"mig_{spec.physical_target_id}_{uuid.uuid4().hex[:8]}"

    t0 = time.perf_counter()
    plan, _ = _load_plan_for_target(spec)
    cat = json.loads((CAT_DIR / f"{spec.dataset}.json").read_text(encoding="utf-8"))
    t_plan = round(time.perf_counter() - t0, 4)

    t0 = time.perf_counter()
    ro_info = verify_readonly_grants_and_general_log(spec.dataset)
    t_src_ver = round(time.perf_counter() - t0, 4)

    cp = MigrationCheckpoint(
        run_id=run_id,
        target_db_name=spec.target_db_name,
        dataset=spec.dataset,
        representative_logical_id=spec.representative_logical_id,
        state="PLAN_VERIFIED",
        snapshot_fingerprint=spec.snapshot_fingerprint,
        plan_sha256=spec.plan_sha256,
        physical_fingerprint=spec.physical_fingerprint,
    )
    save_checkpoint_atomic(checkpoints_root, cp)
    advance_checkpoint(checkpoints_root, cp, "EXTRACTING")

    # Ensure clean target spool dir before deterministic extraction
    cleanup_target_spool(spool_root, spec.target_db_name)

    tot_docs = 0
    tot_emb = 0
    tot_bytes = 0
    max_doc_b = 0
    col_batch_counts: dict[str, int] = {}
    t_ext_and_xfm = 0.0
    t_enc_and_spool = 0.0

    from bson import BSON

    from schema_mig.bson_feasibility.type_mapping import SHARED_CODEC_OPTIONS

    for col in sorted(plan.collections, key=lambda c: c.collection_name):
        cname = col.collection_name.lower()
        batch_seq = 0
        cur_docs: list[dict[str, Any]] = []
        cur_bytes = 0
        stream_iter = extract_collection_stream(
            spec.dataset, cat, plan, col, batch_size=parent_batch_size
        )

        while True:
            te0 = time.perf_counter()
            try:
                doc, emb_c = next(stream_iter)
            except StopIteration:
                t_ext_and_xfm += time.perf_counter() - te0
                break
            t_ext_and_xfm += time.perf_counter() - te0

            doc_sz = len(BSON.encode(doc, codec_options=SHARED_CODEC_OPTIONS))
            if cur_docs and (len(cur_docs) >= max_docs_per_batch or (cur_bytes + doc_sz) > max_bytes_per_batch):
                ts0 = time.perf_counter()
                bm = write_atomic_bson_spool_batch(
                    spool_root,
                    target_db_name=spec.target_db_name,
                    collection_name=cname,
                    batch_seq=batch_seq,
                    docs=cur_docs,
                    snapshot_fingerprint=spec.snapshot_fingerprint,
                    physical_fingerprint=spec.physical_fingerprint,
                    hard_limit=HARD_BSON_LIMIT_BYTES,
                    max_depth=MAX_NESTING_DEPTH,
                )
                t_enc_and_spool += time.perf_counter() - ts0
                tot_bytes += bm.total_bson_bytes
                max_doc_b = max(max_doc_b, bm.max_doc_bytes)
                batch_seq += 1
                cur_docs = []
                cur_bytes = 0

            cur_docs.append(doc)
            cur_bytes += doc_sz
            tot_docs += 1
            tot_emb += emb_c

        if cur_docs:
            ts0 = time.perf_counter()
            bm = write_atomic_bson_spool_batch(
                spool_root,
                target_db_name=spec.target_db_name,
                collection_name=cname,
                batch_seq=batch_seq,
                docs=cur_docs,
                snapshot_fingerprint=spec.snapshot_fingerprint,
                physical_fingerprint=spec.physical_fingerprint,
                hard_limit=HARD_BSON_LIMIT_BYTES,
                max_depth=MAX_NESTING_DEPTH,
            )
            t_enc_and_spool += time.perf_counter() - ts0
            tot_bytes += bm.total_bson_bytes
            max_doc_b = max(max_doc_b, bm.max_doc_bytes)
            batch_seq += 1

        col_batch_counts[cname] = batch_seq
        advance_checkpoint(
            checkpoints_root,
            cp,
            "TRANSFORMING",
            last_completed_collection=cname,
            last_completed_batch=batch_seq - 1,
        )

    return {
        "run_id": run_id,
        "spec": spec.model_dump(),
        "ro_info": ro_info,
        "root_docs_spooled": tot_docs,
        "embedded_occurrences": tot_emb,
        "exact_bson_bytes_spooled": tot_bytes,
        "max_doc_bytes_spooled": max_doc_b,
        "col_batch_counts": col_batch_counts,
        "timings_stage_a": {
            "source_verification_s": t_src_ver,
            "plan_verification_s": t_plan,
            "source_extraction_and_transform_s": round(t_ext_and_xfm, 4),
            "bson_encoding_and_spool_write_s": round(t_enc_and_spool, 4),
            "stage_a_wall_s": round(time.perf_counter() - t_wall0, 4),
        },
    }


def stage_load_index_and_verify(
    mongo_client: MongoClient[dict[str, Any]],
    spec: PhysicalTargetSpec,
    stage_a_info: dict[str, Any],
    *,
    spool_root: Path,
    source_digest_sqlite: Path,
    checkpoints_root: Path,
    cleanup_spool: bool = True,
    replace_existing: bool = False,
    min_free_disk_gb: float = 10.0,
) -> dict[str, Any]:
    """Stage B (MongoDB ON, MySQL OFF): Provision, bulk load verified spool batches, index, verify & clean up."""
    t_wall0 = time.perf_counter()
    res_snap = check_resource_guardrails(min_free_disk_gb=min_free_disk_gb)
    plan, _ = _load_plan_for_target(spec)
    cat = json.loads((CAT_DIR / f"{spec.dataset}.json").read_text(encoding="utf-8"))
    run_id = str(stage_a_info["run_id"])

    cp = prepare_resumable_checkpoint(
        checkpoints_root,
        spec.target_db_name,
        expected_snapshot_fp=spec.snapshot_fingerprint,
        expected_plan_sha256=spec.plan_sha256,
        expected_physical_fp=spec.physical_fingerprint,
    )
    if cp is None:
        cp = MigrationCheckpoint(
            run_id=run_id,
            target_db_name=spec.target_db_name,
            dataset=spec.dataset,
            representative_logical_id=spec.representative_logical_id,
            state="PLAN_VERIFIED",
            snapshot_fingerprint=spec.snapshot_fingerprint,
            plan_sha256=spec.plan_sha256,
            physical_fingerprint=spec.physical_fingerprint,
        )

    db = mongo_client[spec.target_db_name]

    # Idempotent fast-path: if target already verified COMPLETED and replace_existing=False, verify ownership & reuse!
    if not replace_existing:
        existing_own = verify_target_ownership(
            mongo_client,
            spec.target_db_name,
            expected_physical_fp=spec.physical_fingerprint,
            allow_fresh=True,
        )
        if existing_own and existing_own.completion_state == "COMPLETED" and existing_own.data_integrity_status == "PASS":
            integ = verify_persisted_target_integrity(
                db, spec, plan, cat, source_digest_sqlite=source_digest_sqlite, run_server_bsonsize=True
            )
            if integ["status"] == "PASS":
                storage_sum, col_storage = collect_storage_observations(
                    db, dataset=spec.dataset, physical_target_id=spec.physical_target_id, exact_logical_bson_bytes=integ["actual_local_bson_bytes"]
                )
                return {
                    "run_summary": MigrationRunSummary(
                        run_id=existing_own.run_id,
                        execution_mode="IDEMPOTENT_ALREADY_VERIFIED",
                        dataset=spec.dataset,
                        physical_target_id=spec.physical_target_id,
                        target_db_name=spec.target_db_name,
                        covered_logical_ids=spec.covered_logical_ids,
                        status="COMPLETED",
                        source_rows=spec.expected_source_rows,
                        root_docs_inserted=integ["actual_root_docs"],
                        embedded_occurrences=integ["embedded_occurrences"],
                        duplicate_occurrences=integ["duplicate_occurrences"],
                        exact_bson_bytes_spooled=stage_a_info["exact_bson_bytes_spooled"],
                        exact_bson_bytes_persisted=integ["actual_local_bson_bytes"],
                        max_doc_bytes_persisted=integ["actual_local_max_doc_bytes"],
                        server_bsonsize_bytes=integ["actual_server_bsonsize_bytes"],
                        integrity_status="PASS",
                    ).model_dump(),
                    "integrity_report": integ,
                    "storage_summary": storage_sum,
                    "collection_storage": col_storage,
                    "validators": {},
                    "indexes": {},
                    "index_diagnostics": [],
                }

    t0 = time.perf_counter()
    _, val_manifest = provision_target_collections(
        db, spec, plan, cat, run_id=run_id, replace_existing=replace_existing
    )
    t_prov = round(time.perf_counter() - t0, 4)
    advance_checkpoint(checkpoints_root, cp, "PROVISIONED")

    stats = BulkWriteStats()
    t_spool_read = 0.0
    t_bulk = 0.0
    advance_checkpoint(checkpoints_root, cp, "LOADING")

    for col in sorted(plan.collections, key=lambda c: c.collection_name):
        cname = col.collection_name.lower()
        target_col = db[cname]
        batch_iter = iter_spool_collections_and_batches(
            spool_root,
            spec.target_db_name,
            cname,
            expected_snapshot_fp=spec.snapshot_fingerprint,
            expected_physical_fp=spec.physical_fingerprint,
        )
        while True:
            tr0 = time.perf_counter()
            try:
                bm, docs, _ = next(batch_iter)
            except StopIteration:
                t_spool_read += time.perf_counter() - tr0
                break
            t_spool_read += time.perf_counter() - tr0

            tb0 = time.perf_counter()
            bulk_insert_batch_idempotent(
                target_col,
                docs,
                stats,
                write_concern_w=1,
                ordered=True,
                max_retries=2,
                check_existing_first=not replace_existing,
            )
            t_bulk += time.perf_counter() - tb0

            advance_checkpoint(
                checkpoints_root,
                cp,
                "LOADING",
                last_completed_collection=cname,
                last_completed_batch=bm.batch_seq,
                batch_content_hash=bm.batch_sha256,
                acknowledged_docs_delta=len(docs),
            )

    t0 = time.perf_counter()
    actual_indexes, idx_diags = provision_indexes_for_database(db, plan, cat)
    t_idx = round(time.perf_counter() - t0, 4)
    advance_checkpoint(checkpoints_root, cp, "INDEXING")

    t0 = time.perf_counter()
    integ = verify_persisted_target_integrity(
        db,
        spec,
        plan,
        cat,
        source_digest_sqlite=source_digest_sqlite,
        run_server_bsonsize=True,
    )
    t_ver = round(time.perf_counter() - t0, 4)

    if integ["status"] != "PASS":
        advance_checkpoint(
            checkpoints_root,
            cp,
            "FAILED",
            error_info=f"DESTINATION_INTEGRITY_FAILED: {integ}",
            recovery_eligible=False,
        )
        raise RuntimeError(f"POST_MIGRATION_INTEGRITY_FAILED on {spec.target_db_name}: {integ}")

    storage_sum, col_storage = collect_storage_observations(
        db,
        dataset=spec.dataset,
        physical_target_id=spec.physical_target_id,
        exact_logical_bson_bytes=integ["actual_local_bson_bytes"],
    )

    db[OWNERSHIP_COLLECTION].update_one(
        {"_id": "project_ownership"},
        {
            "$set": {
                "completion_state": "COMPLETED",
                "data_integrity_status": "PASS",
                "index_status": "PROVISIONED_VERIFIED",
                "updated_at_utc": _utc_now(),
            }
        },
    )
    advance_checkpoint(checkpoints_root, cp, "COMPLETED", error_info=None, recovery_eligible=False)

    if cleanup_spool:
        cleanup_target_spool(spool_root, spec.target_db_name)

    ta = stage_a_info["timings_stage_a"]
    stage_b_wall = time.perf_counter() - t_wall0
    wall_total = round(ta["stage_a_wall_s"] + stage_b_wall, 4)
    timings = StageTimings(
        source_verification_s=ta["source_verification_s"],
        plan_verification_s=ta["plan_verification_s"],
        target_provisioning_s=t_prov,
        source_extraction_and_transform_s=ta["source_extraction_and_transform_s"],
        bson_encoding_and_spool_write_s=ta["bson_encoding_and_spool_write_s"],
        spool_read_and_validation_s=round(t_spool_read, 4),
        bulk_insertion_s=round(t_bulk, 4),
        index_creation_s=t_idx,
        post_migration_verification_s=t_ver,
        wall_clock_total_s=wall_total,
        stage_sum_s=round(
            ta["source_verification_s"]
            + ta["plan_verification_s"]
            + t_prov
            + ta["source_extraction_and_transform_s"]
            + ta["bson_encoding_and_spool_write_s"]
            + t_spool_read
            + t_bulk
            + t_idx
            + t_ver,
            4,
        ),
    )

    summary = MigrationRunSummary(
        run_id=run_id,
        execution_mode="STAGED_BSON_SPOOL_SEQUENTIAL",
        dataset=spec.dataset,
        physical_target_id=spec.physical_target_id,
        target_db_name=spec.target_db_name,
        covered_logical_ids=spec.covered_logical_ids,
        status="COMPLETED",
        source_rows=spec.expected_source_rows,
        root_docs_inserted=integ["actual_root_docs"],
        embedded_occurrences=integ["embedded_occurrences"],
        duplicate_occurrences=integ["duplicate_occurrences"],
        exact_bson_bytes_spooled=stage_a_info["exact_bson_bytes_spooled"],
        exact_bson_bytes_persisted=integ["actual_local_bson_bytes"],
        max_doc_bytes_persisted=integ["actual_local_max_doc_bytes"],
        server_bsonsize_bytes=integ["actual_server_bsonsize_bytes"],
        timings=timings,
        bulk_stats=stats,
        integrity_status="PASS",
        metadata={"resources_at_load": res_snap},
    )
    return {
        "run_summary": summary.model_dump(),
        "integrity_report": integ,
        "storage_summary": storage_sum,
        "collection_storage": col_storage,
        "validators": val_manifest,
        "indexes": actual_indexes,
        "index_diagnostics": idx_diags,
    }
