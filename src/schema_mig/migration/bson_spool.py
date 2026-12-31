"""Atomic lossless BSON spool writer/reader for staged MySQL-to-MongoDB migration."""
from __future__ import annotations

import hashlib
import os
import shutil
from collections.abc import Iterator
from pathlib import Path
from typing import Any

from bson import BSON

from schema_mig.bson_feasibility.size_calculator import (
    HARD_BSON_LIMIT_BYTES,
    MAX_NESTING_DEPTH,
    check_bson_boundary,
    compute_nesting_depth,
)
from schema_mig.bson_feasibility.type_mapping import SHARED_CODEC_OPTIONS
from schema_mig.migration.models import SpoolBatchMeta

CODEC_DESC = "CodecOptions(tz_aware=True,tzinfo=UTC)"


class SpoolIntegrityError(ValueError):
    """Raised when a BSON spool batch fails hash, completeness, or snapshot validation."""


def _col_spool_dir(spool_root: Path, target_db: str, collection_name: str) -> Path:
    safe_c = collection_name.replace(" ", "__")
    return spool_root / target_db / safe_c


def write_atomic_bson_spool_batch(
    spool_root: Path,
    *,
    target_db_name: str,
    collection_name: str,
    batch_seq: int,
    docs: list[dict[str, Any]],
    snapshot_fingerprint: str,
    physical_fingerprint: str,
    hard_limit: int = HARD_BSON_LIMIT_BYTES,
    max_depth: int = MAX_NESTING_DEPTH,
) -> SpoolBatchMeta:
    """Encode docs with `bson.BSON.encode`, validate size/depth, and atomically commit spool batch + meta."""
    cdir = _col_spool_dir(spool_root, target_db_name, collection_name)
    cdir.mkdir(parents=True, exist_ok=True)
    data_name = f"batch_{batch_seq:06d}.bsonbatch"
    meta_name = f"batch_{batch_seq:06d}.meta.json"
    data_final = cdir / data_name
    meta_final = cdir / meta_name
    data_tmp = cdir / f".tmp_{data_name}"
    meta_tmp = cdir / f".tmp_{meta_name}"

    buf = bytearray()
    total_bytes = 0
    max_doc_b = 0
    h = hashlib.sha256()

    for doc in docs:
        depth = compute_nesting_depth(doc)
        raw = BSON.encode(doc, codec_options=SHARED_CODEC_OPTIONS)
        sz = len(raw)
        ok_b, reason = check_bson_boundary(sz, depth, hard_limit=hard_limit, max_depth=max_depth)
        if not ok_b:
            raise SpoolIntegrityError(f"SPOOL_BOUNDARY_VIOLATION: {reason}")
        rec = sz.to_bytes(4, "little") + raw
        buf.extend(rec)
        h.update(rec)
        total_bytes += sz
        max_doc_b = max(max_doc_b, sz)

    batch_sha = h.hexdigest()
    meta = SpoolBatchMeta(
        target_db_name=target_db_name,
        collection_name=collection_name,
        batch_seq=batch_seq,
        snapshot_fingerprint=snapshot_fingerprint,
        physical_fingerprint=physical_fingerprint,
        codec_options=CODEC_DESC,
        doc_count=len(docs),
        total_bson_bytes=total_bytes,
        max_doc_bytes=max_doc_b,
        batch_sha256=batch_sha,
        data_file=data_name,
        completed=True,
    )

    with data_tmp.open("wb") as fh:
        fh.write(buf)
        fh.flush()
        os.fsync(fh.fileno())
    os.replace(data_tmp, data_final)

    with meta_tmp.open("w", encoding="utf-8") as mf:
        mf.write(meta.model_dump_json(indent=2))
        mf.flush()
        os.fsync(mf.fileno())
    os.replace(meta_tmp, meta_final)
    return meta


def list_verified_collection_batches(
    spool_root: Path,
    *,
    target_db_name: str,
    collection_name: str,
    expected_snapshot_fp: str,
    expected_physical_fp: str,
) -> list[SpoolBatchMeta]:
    """Enumerate and strictly validate contiguous sequence of spool batches for a collection."""
    cdir = _col_spool_dir(spool_root, target_db_name, collection_name)
    if not cdir.exists():
        return []

    # Reject dangling tmp files indicating interrupted write!
    dangling = [p.name for p in cdir.glob(".tmp_*")]
    if dangling:
        raise SpoolIntegrityError(f"INCOMPLETE_SPOOL_TEMP_FILES: {dangling}")

    # Every .bsonbatch must have matching .meta.json and vice versa
    data_files = {p.name for p in cdir.glob("batch_*.bsonbatch")}
    meta_files = sorted(cdir.glob("batch_*.meta.json"))
    if len(data_files) != len(meta_files):
        raise SpoolIntegrityError(
            f"ORPHAN_SPOOL_FILES in {cdir}: data={len(data_files)} meta={len(meta_files)}"
        )

    metas: list[SpoolBatchMeta] = []
    seen_seqs: set[int] = set()
    for mp in meta_files:
        m = SpoolBatchMeta.model_validate_json(mp.read_text(encoding="utf-8"))
        if not m.completed:
            raise SpoolIntegrityError(f"INCOMPLETE_BATCH_FLAG: {mp}")
        if m.snapshot_fingerprint != expected_snapshot_fp:
            raise SpoolIntegrityError(
                f"SPOOL_SNAPSHOT_MISMATCH: {m.snapshot_fingerprint} != {expected_snapshot_fp}"
            )
        if m.physical_fingerprint != expected_physical_fp:
            raise SpoolIntegrityError(
                f"SPOOL_PHYSICAL_FP_MISMATCH: {m.physical_fingerprint} != {expected_physical_fp}"
            )
        if m.codec_options != CODEC_DESC:
            raise SpoolIntegrityError(f"SPOOL_CODEC_MISMATCH: {m.codec_options}")
        if m.batch_seq in seen_seqs:
            raise SpoolIntegrityError(f"DUPLICATE_BATCH_SEQ: {m.batch_seq}")
        seen_seqs.add(m.batch_seq)
        dp = cdir / m.data_file
        if not dp.exists():
            raise SpoolIntegrityError(f"MISSING_SPOOL_DATA_FILE: {dp}")
        metas.append(m)

    metas.sort(key=lambda x: x.batch_seq)
    expected_seqs = list(range(len(metas)))
    if [m.batch_seq for m in metas] != expected_seqs:
        raise SpoolIntegrityError(
            f"MISSING_OR_GAP_BATCH_SEQUENCE: got {[m.batch_seq for m in metas]}, expected {expected_seqs}"
        )
    return metas


def read_and_verify_spool_batch(
    spool_root: Path,
    meta: SpoolBatchMeta,
) -> tuple[list[dict[str, Any]], int]:
    """Read, verify SHA-256 + byte lengths + doc count, and decode BSON documents cleanly."""
    cdir = _col_spool_dir(spool_root, meta.target_db_name, meta.collection_name)
    dp = cdir / meta.data_file
    raw_all = dp.read_bytes()
    actual_sha = hashlib.sha256(raw_all).hexdigest()
    if actual_sha != meta.batch_sha256:
        raise SpoolIntegrityError(
            f"CORRUPTED_SPOOL_BATCH {dp}: expected sha {meta.batch_sha256}, got {actual_sha}"
        )

    docs: list[dict[str, Any]] = []
    pos = 0
    total_bson = 0
    while pos < len(raw_all):
        if pos + 4 > len(raw_all):
            raise SpoolIntegrityError(f"TRUNCATED_SPOOL_HEADER in {dp} at byte {pos}")
        sz = int.from_bytes(raw_all[pos:pos + 4], "little")
        pos += 4
        if pos + sz > len(raw_all):
            raise SpoolIntegrityError(f"TRUNCATED_SPOOL_DOC in {dp} at byte {pos}")
        doc_bytes = raw_all[pos:pos + sz]
        pos += sz
        docs.append(BSON(doc_bytes).decode(codec_options=SHARED_CODEC_OPTIONS))
        total_bson += sz

    if len(docs) != meta.doc_count or total_bson != meta.total_bson_bytes:
        raise SpoolIntegrityError(
            f"SPOOL_COUNT_OR_BYTE_MISMATCH in {dp}: docs={len(docs)}/{meta.doc_count}, bytes={total_bson}/{meta.total_bson_bytes}"
        )
    return docs, total_bson


def iter_spool_collections_and_batches(
    spool_root: Path,
    target_db_name: str,
    collection_name: str,
    *,
    expected_snapshot_fp: str,
    expected_physical_fp: str,
) -> Iterator[tuple[SpoolBatchMeta, list[dict[str, Any]], int]]:
    metas = list_verified_collection_batches(
        spool_root,
        target_db_name=target_db_name,
        collection_name=collection_name,
        expected_snapshot_fp=expected_snapshot_fp,
        expected_physical_fp=expected_physical_fp,
    )
    for m in metas:
        docs, b_total = read_and_verify_spool_batch(spool_root, m)
        yield m, docs, b_total


def cleanup_target_spool(spool_root: Path, target_db_name: str) -> bool:
    """Safely remove ONLY temporary spool folder owned by `target_db_name` under `spool_root`."""
    if not target_db_name.startswith("smig_") and not target_db_name.startswith("test_"):
        raise ValueError(f"REFUSING_UNSAFE_CLEANUP: '{target_db_name}'")
    tdir = (spool_root / target_db_name).resolve()
    root_res = spool_root.resolve()
    if root_res not in tdir.parents:
        raise ValueError(f"PATH_ESCAPE_REFUSED: {tdir}")
    if tdir.exists():
        shutil.rmtree(tdir)
        return True
    return False
