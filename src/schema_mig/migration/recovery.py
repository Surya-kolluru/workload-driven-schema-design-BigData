"""Resumable recovery validation & idempotent batch conflict detection (Phase 6 — Section 17)."""
from __future__ import annotations

from pathlib import Path
from typing import Any

from bson import BSON
from pymongo.collection import Collection

from schema_mig.bson_feasibility.type_mapping import SHARED_CODEC_OPTIONS
from schema_mig.migration.checkpoint import CheckpointError, load_checkpoint
from schema_mig.migration.models import MigrationCheckpoint


class UnexpectedDestinationContentError(ValueError):
    """Raised when an existing document at destination does not match expected source BSON."""


def prepare_resumable_checkpoint(
    checkpoints_root: Path,
    target_db_name: str,
    *,
    expected_snapshot_fp: str,
    expected_plan_sha256: str,
    expected_physical_fp: str,
) -> MigrationCheckpoint | None:
    """Validate durable checkpoint eligibility before resuming a failed/interrupted migration."""
    cp = load_checkpoint(
        checkpoints_root,
        target_db_name,
        expected_snapshot_fp=expected_snapshot_fp,
        expected_plan_sha256=expected_plan_sha256,
        expected_physical_fp=expected_physical_fp,
    )
    if cp is None:
        return None
    if not cp.recovery_eligible or cp.state == "BLOCKED":
        raise CheckpointError(
            f"CHECKPOINT_NOT_RECOVERABLE: state={cp.state}, err={cp.error_info}"
        )
    return cp


def reconcile_existing_batch_documents(
    col: Collection[dict[str, Any]],
    batch_docs: list[dict[str, Any]],
) -> tuple[list[dict[str, Any]], int]:
    """Check destination `_id`s before retrying partial/resumed batch (zero blind overwrite!).

    Returns `(remaining_docs_to_insert, already_verified_identical_count)`.
    Raises `UnexpectedDestinationContentError` if any existing doc differs byte-for-byte in BSON.
    """
    ids = [d["_id"] for d in batch_docs]
    existing_by_raw_id: dict[bytes, dict[str, Any]] = {}
    for cur_doc in col.find({"_id": {"$in": ids}}):
        rid = BSON.encode({"_id": cur_doc["_id"]}, codec_options=SHARED_CODEC_OPTIONS)
        existing_by_raw_id[rid] = cur_doc

    if not existing_by_raw_id:
        return batch_docs, 0

    to_insert: list[dict[str, Any]] = []
    verified_cnt = 0
    for d in batch_docs:
        rid = BSON.encode({"_id": d["_id"]}, codec_options=SHARED_CODEC_OPTIONS)
        ex = existing_by_raw_id.get(rid)
        if ex is None:
            to_insert.append(d)
        else:
            exp_b = BSON.encode(d, codec_options=SHARED_CODEC_OPTIONS)
            act_b = BSON.encode(ex, codec_options=SHARED_CODEC_OPTIONS)
            if exp_b != act_b:
                raise UnexpectedDestinationContentError(
                    f"DESTINATION_CONTENT_MISMATCH for _id={d['_id']} in '{col.name}'"
                )
            verified_cnt += 1
    return to_insert, verified_cnt
