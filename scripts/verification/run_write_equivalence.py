"""Standalone runner for Phase 7 differential write-equivalence, sequence & recovery tests."""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "src"))

from schema_mig.verification.metrics import compute_equivalence_metrics
from schema_mig.verification.models import load_verification_config
from schema_mig.verification.mutation_verifier import (
    stage_a_capture_write_sequences,
    stage_b_evaluate_write_sequences_and_recovery,
)
from schema_mig.verification.query_registry import build_correspondence_registry


def _ps(script_name: str) -> None:
    p = ROOT / "scripts" / "environment" / script_name
    r = subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(p)], check=False)
    if r.returncode != 0:
        raise RuntimeError(f"{script_name} exited with {r.returncode}")


def main() -> int:
    cfg = load_verification_config()
    reg = build_correspondence_registry(include_supplemental=True)
    reg_by_id = {r.template_id: r for r in reg}

    _ps("start-mysql.ps1")
    try:
        stage_a = stage_a_capture_write_sequences(reg_by_id, cfg)
    finally:
        _ps("stop-mysql.ps1")

    _ps("start-mongodb.ps1")
    try:
        write_res, state_reps, recov = stage_b_evaluate_write_sequences_and_recovery(reg_by_id, cfg)
    finally:
        _ps("stop-mongodb.ps1")

    m = compute_equivalence_metrics(write_res, exclude_supplemental=True)
    print("STAGE_A_WRITES:", stage_a["datasets"])
    print("WRITE_METRICS:", json.dumps(m, indent=2))
    print("STATE_PASS:", all(s["status"] == "PASS" for s in state_reps), "RECOVERY:", recov["status"])
    ok = m["supported_result_equivalence_pct"] == 100.0 and all(s["status"] == "PASS" for s in state_reps) and recov["status"] == "PASS"
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
