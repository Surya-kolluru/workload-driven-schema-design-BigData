"""Bounded-memory MongoDB 8 bulk loader with exact BSON checks & idempotent batch recovery (Phase 6 — Section 16)."""
from __future__ import annotations

from typing import Any

from bson import BSON
from pymongo import WriteConcern
from pymongo.collection import Collection
from pymongo.errors import BulkWriteError, DuplicateKeyError

from schema_mig.bson_feasibility.size_calculator import (
    HARD_BSON_LIMIT_BYTES,
    MAX_NESTING_DEPTH,
    check_bson_boundary,
    compute_nesting_depth,
)
from schema_mig.bson_feasibility.type_mapping import SHARED_CODEC_OPTIONS
from schema_mig.migration.models import BulkWriteStats
from schema_mig.migration.recovery import reconcile_existing_batch_documents


class BulkLoadError(RuntimeError):
    """Raised when bulk insertion hits non-recoverable write, duplicate, or BSON violations."""


def split_batches_by_limits(
    docs: list[dict[str, Any]],
    *,
    max_docs_per_batch: int = 500,
    max_bytes_per_batch: int = 8_388_608,
    hard_limit_bytes: int = HARD_BSON_LIMIT_BYTES,
    max_depth: int = MAX_NESTING_DEPTH,
) -> list[list[dict[str, Any]]]:
    """Partition documents into bounded-memory batches checking exact BSON limit & nesting depth."""
    batches: list[list[dict[str, Any]]] = []
    cur: list[dict[str, Any]] = []
    cur_bytes = 0

    for doc in docs:
        depth = compute_nesting_depth(doc)
        sz = len(BSON.encode(doc, codec_options=SHARED_CODEC_OPTIONS))
        ok_b, reason = check_bson_boundary(sz, depth, hard_limit=hard_limit_bytes, max_depth=max_depth)
        if not ok_b:
            raise BulkLoadError(f"DOCUMENT_EXCEEDS_BSON_CONSTRAINT: {reason}")
        if cur and (len(cur) >= max_docs_per_batch or (cur_bytes + sz) > max_bytes_per_batch):
            batches.append(cur)
            cur = []
            cur_bytes = 0
        cur.append(doc)
        cur_bytes += sz

    if cur:
        batches.append(cur)
    return batches


def bulk_insert_batch_idempotent(
    col: Collection[dict[str, Any]],
    batch_docs: list[dict[str, Any]],
    stats: BulkWriteStats,
    *,
    write_concern_w: int | str = 1,
    ordered: bool = True,
    max_retries: int = 2,
    check_existing_first: bool = True,
) -> BulkWriteStats:
    """Insert one verified BSON batch cleanly with acknowledged write concern & conflict detection."""
    if not batch_docs:
        return stats
    col_wc = col.with_options(write_concern=WriteConcern(w=write_concern_w))
    stats.batches_total += 1
    stats.attempted_docs += len(batch_docs)

    to_insert = batch_docs
    if check_existing_first:
        to_insert, already_ok = reconcile_existing_batch_documents(col_wc, batch_docs)
        stats.already_verified_docs += already_ok
        if not to_insert:
            return stats

    attempt = 0
    while True:
        try:
            res = col_wc.insert_many(to_insert, ordered=ordered)
            n_ins = len(res.inserted_ids)
            stats.inserted_docs += n_ins
            stats.acknowledged_ops += n_ins
            return stats
        except DuplicateKeyError as exc:
            # Verify whether it's an idempotent retry of identical content or real key/content conflict
            to_insert, already_ok = reconcile_existing_batch_documents(col_wc, to_insert)
            stats.already_verified_docs += already_ok
            if not to_insert:
                return stats
            stats.failed_docs += len(to_insert)
            raise BulkLoadError(f"DUPLICATE_KEY_CONFLICT in '{col.name}': {exc}") from exc
        except BulkWriteError as bwe:
            details = bwe.details or {}
            n_ins = int(details.get("nInserted", 0))
            stats.inserted_docs += n_ins
            stats.acknowledged_ops += n_ins
            werrs = details.get("writeErrors", [])
            err_codes = {e.get("code") for e in werrs}
            # Validation errors (121) or duplicate keys (11000) do not benefit from blind retry
            if 121 in err_codes:
                stats.failed_docs += max(0, len(to_insert) - n_ins)
                raise BulkLoadError(f"SCHEMA_VALIDATION_ERROR in '{col.name}': {werrs[:2]}") from bwe
            if 11000 in err_codes:
                # Check partial-batch recovery: only accept already-inserted docs if identical!
                rem, already_ok = reconcile_existing_batch_documents(col_wc, to_insert)
                # Note: n_ins already counted docs from this call; adjust already_verified vs failed cleanly
                _ = rem
                stats.failed_docs += max(0, len(to_insert) - n_ins)
                raise BulkLoadError(f"PARTIAL_BULK_DUPLICATE_KEY in '{col.name}': nInserted={n_ins}, errors={werrs[:2]}") from bwe
            attempt += 1
            if attempt > max_retries:
                stats.failed_docs += max(0, len(to_insert) - n_ins)
                raise BulkLoadError(f"BULK_WRITE_FAILED after {attempt} retries in '{col.name}': {werrs[:2]}") from bwe
            stats.retried_batches += 1
            to_insert, already_ok = reconcile_existing_batch_documents(col_wc, to_insert)
            stats.already_verified_docs += already_ok
            if not to_insert:
                return stats
