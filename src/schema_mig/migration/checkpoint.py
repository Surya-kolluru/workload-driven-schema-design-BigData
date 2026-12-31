"""Atomic durable migration checkpoint persistence & recovery helpers (Phase 6 — Section 17)."""
from __future__ import annotations

import os
from datetime import UTC, datetime
from pathlib import Path

from schema_mig.migration.models import MigrationCheckpoint, MigrationState


class CheckpointError(ValueError):
    """Raised when a checkpoint is corrupted, incompatible, or non-recoverable."""


def checkpoint_path(checkpoints_root: Path, target_db_name: str) -> Path:
    return checkpoints_root / f"{target_db_name}.checkpoint.json"


def save_checkpoint_atomic(
    checkpoints_root: Path,
    cp: MigrationCheckpoint,
) -> Path:
    """Atomically write checkpoint JSON with fsync + os.replace."""
    checkpoints_root.mkdir(parents=True, exist_ok=True)
    cp.updated_at_utc = datetime.now(UTC).isoformat()
    final_p = checkpoint_path(checkpoints_root, cp.target_db_name)
    tmp_p = checkpoints_root / f".tmp_{cp.target_db_name}.checkpoint.json"
    with tmp_p.open("w", encoding="utf-8") as fh:
        fh.write(cp.model_dump_json(indent=2))
        fh.flush()
        os.fsync(fh.fileno())
    os.replace(tmp_p, final_p)
    return final_p


def load_checkpoint(
    checkpoints_root: Path,
    target_db_name: str,
    *,
    expected_snapshot_fp: str | None = None,
    expected_plan_sha256: str | None = None,
    expected_physical_fp: str | None = None,
) -> MigrationCheckpoint | None:
    p = checkpoint_path(checkpoints_root, target_db_name)
    if not p.exists():
        return None
    try:
        cp = MigrationCheckpoint.model_validate_json(p.read_text(encoding="utf-8"))
    except Exception as exc:
        raise CheckpointError(f"CORRUPTED_CHECKPOINT {p}: {exc}") from exc

    if cp.target_db_name != target_db_name:
        raise CheckpointError(f"CHECKPOINT_TARGET_MISMATCH: {cp.target_db_name} != {target_db_name}")
    if expected_snapshot_fp and cp.snapshot_fingerprint != expected_snapshot_fp:
        raise CheckpointError(f"CHECKPOINT_SNAPSHOT_MISMATCH: {cp.snapshot_fingerprint} != {expected_snapshot_fp}")
    if expected_plan_sha256 and cp.plan_sha256 != expected_plan_sha256:
        raise CheckpointError(f"CHECKPOINT_PLAN_MISMATCH: {cp.plan_sha256} != {expected_plan_sha256}")
    if expected_physical_fp and cp.physical_fingerprint != expected_physical_fp:
        raise CheckpointError(f"CHECKPOINT_PHYSICAL_FP_MISMATCH: {cp.physical_fingerprint} != {expected_physical_fp}")
    return cp


def advance_checkpoint(
    checkpoints_root: Path,
    cp: MigrationCheckpoint,
    state: MigrationState,
    *,
    last_completed_collection: str | None = None,
    last_completed_batch: int | None = None,
    last_processed_key: str | None = None,
    batch_content_hash: str | None = None,
    acknowledged_docs_delta: int = 0,
    error_info: str | None = None,
    recovery_eligible: bool = True,
) -> MigrationCheckpoint:
    cp.state = state
    if last_completed_collection is not None:
        cp.last_completed_collection = last_completed_collection
    if last_completed_batch is not None:
        cp.last_completed_batch = last_completed_batch
    if last_processed_key is not None:
        cp.last_processed_key = last_processed_key
    if batch_content_hash is not None:
        cp.batch_content_hash = batch_content_hash
    cp.acknowledged_docs += acknowledged_docs_delta
    cp.error_info = error_info
    cp.recovery_eligible = recovery_eligible
    save_checkpoint_atomic(checkpoints_root, cp)
    return cp
