"""Verify an existing migrated MongoDB target against independent canonical MySQL digests."""
from __future__ import annotations

import argparse
import json
import subprocess
from pathlib import Path

from schema_mig.datasets.db import PROJECT_ROOT
from schema_mig.migration.integrity_verifier import verify_persisted_target_integrity
from schema_mig.migration.orchestrator import _load_plan_for_target
from schema_mig.migration.plan_loader import build_migration_matrix
from schema_mig.migration.source_reader import build_source_digest_sqlite
from schema_mig.migration.target_provisioner import (
    connect_scoped_mig_writer,
    verify_target_ownership,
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
    ap = argparse.ArgumentParser(description="Independently verify an existing migrated MongoDB target")
    ap.add_argument("--logical-id", required=True, help="e.g. northwind/B1 or sakila/B5_balanced_fitting")
    args = ap.parse_args()

    _, targets, _ = build_migration_matrix()
    spec = next((t for t in targets if args.logical_id in t.covered_logical_ids), None)
    if spec is None:
        raise SystemExit(f"Unknown or ineligible logical target '{args.logical_id}'")

    dig_path = PROJECT_ROOT / "runtime" / "tmp" / "source_digests" / f"{spec.dataset}.sqlite"
    if not dig_path.exists():
        _ps(START_MYSQL)
        try:
            build_source_digest_sqlite(spec.dataset, dig_path)
        finally:
            _ps(STOP_MYSQL)

    plan, _ = _load_plan_for_target(spec)
    cat = json.loads((PROJECT_ROOT / "artifacts" / "datasets" / "catalogs" / f"{spec.dataset}.json").read_text(encoding="utf-8"))

    _ps(START_MONGO)
    try:
        cl = connect_scoped_mig_writer()
        try:
            verify_target_ownership(cl, spec.target_db_name, expected_physical_fp=spec.physical_fingerprint, allow_fresh=False)
            rep = verify_persisted_target_integrity(cl[spec.target_db_name], spec, plan, cat, source_digest_sqlite=dig_path, run_server_bsonsize=True)
        finally:
            cl.close()
    finally:
        _ps(STOP_MONGO)

    print(json.dumps({k: v for k, v in rep.items() if k != "reconstructed_row_counts_by_table"}, indent=2))
    return 0 if rep["status"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
