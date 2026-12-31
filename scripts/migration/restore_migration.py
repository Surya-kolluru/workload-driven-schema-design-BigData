"""Safely restore, reset, or verify determinism of a project-owned MongoDB target (Phase 6)."""
from __future__ import annotations

import argparse
import json
import subprocess
from pathlib import Path

from schema_mig.datasets.db import PROJECT_ROOT
from schema_mig.migration.orchestrator import (
    stage_extract_to_spool,
    stage_load_index_and_verify,
)
from schema_mig.migration.plan_loader import build_migration_matrix
from schema_mig.migration.source_reader import build_source_digest_sqlite
from schema_mig.migration.target_provisioner import (
    connect_scoped_mig_writer,
    drop_owned_target_safely,
    ensure_scoped_mig_writer_user,
)

START_MYSQL = PROJECT_ROOT / "scripts" / "environment" / "start-mysql.ps1"
STOP_MYSQL = PROJECT_ROOT / "scripts" / "environment" / "stop-mysql.ps1"
START_MONGO = PROJECT_ROOT / "scripts" / "environment" / "start-mongodb.ps1"
STOP_MONGO = PROJECT_ROOT / "scripts" / "environment" / "stop-mongodb.ps1"


def _ps(script: Path) -> None:
    res = subprocess.run(
        ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(script)],
        check=False, capture_output=True, text=True,
    )
    if res.returncode != 0:
        raise RuntimeError(f"{script.name} failed (rc={res.returncode}): {res.stderr}")


def main() -> int:
    ap = argparse.ArgumentParser(description="Restore or reset a project-owned MongoDB migration target")
    ap.add_argument("--logical-id", required=True, help="e.g. northwind/B1")
    ap.add_argument("--reset-only", action="store_true", help="Drop owned target collections cleanly without re-migrating")
    args = ap.parse_args()

    _, targets, _ = build_migration_matrix()
    spec = next((t for t in targets if args.logical_id in t.covered_logical_ids), None)
    if spec is None:
        raise SystemExit(f"Unknown or ineligible logical target '{args.logical_id}'")

    spool_root = PROJECT_ROOT / "runtime" / "tmp" / "bson_spool"
    cp_root = PROJECT_ROOT / "runtime" / "tmp" / "migration_checkpoints"
    dig_path = PROJECT_ROOT / "runtime" / "tmp" / "source_digests" / f"{spec.dataset}.sqlite"

    _ps(START_MONGO)
    try:
        ensure_scoped_mig_writer_user([t.target_db_name for t in targets])
        cl = connect_scoped_mig_writer()
        try:
            if cl[spec.target_db_name].list_collection_names():
                drop_owned_target_safely(cl, spec.target_db_name, expected_physical_fp=spec.physical_fingerprint)
        finally:
            cl.close()
    finally:
        _ps(STOP_MONGO)

    if args.reset_only:
        print(json.dumps({"target_db_name": spec.target_db_name, "action": "RESET_COMPLETE"}))
        return 0

    _ps(START_MYSQL)
    try:
        if not dig_path.exists():
            build_source_digest_sqlite(spec.dataset, dig_path)
        stage_a = stage_extract_to_spool(spec, spool_root=spool_root, checkpoints_root=cp_root)
    finally:
        _ps(STOP_MYSQL)

    _ps(START_MONGO)
    try:
        cl = connect_scoped_mig_writer()
        try:
            res = stage_load_index_and_verify(
                cl, spec, stage_a, spool_root=spool_root, source_digest_sqlite=dig_path, checkpoints_root=cp_root,
                cleanup_spool=True, replace_existing=True,
            )
        finally:
            cl.close()
    finally:
        _ps(STOP_MONGO)

    print(json.dumps(res["run_summary"], indent=2))
    return 0 if res["run_summary"]["integrity_status"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
