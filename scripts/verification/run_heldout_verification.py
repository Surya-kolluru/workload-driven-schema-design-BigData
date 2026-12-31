"""Standalone runner for Phase 7 predeclared held-out read-heavy workload correctness."""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "src"))

from schema_mig.verification.differential_runner import (
    stage_a_capture_heldout_sql,
    stage_b_evaluate_heldout_schedules,
)
from schema_mig.verification.metrics import compute_equivalence_metrics
from schema_mig.verification.models import load_verification_config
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
        stage_a = stage_a_capture_heldout_sql(reg_by_id, cfg)
    finally:
        _ps("stop-mysql.ps1")

    _ps("start-mongodb.ps1")
    try:
        ho_res, ho_states = stage_b_evaluate_heldout_schedules(reg_by_id, cfg)
    finally:
        _ps("stop-mongodb.ps1")

    m = compute_equivalence_metrics(ho_res, exclude_supplemental=True)
    print("STAGE_A_HELDOUT:", stage_a["schedules"])
    print("HELDOUT_METRICS:", json.dumps(m, indent=2))
    print("HELDOUT_STATE_PASS:", all(s["status"] == "PASS" for s in ho_states))
    ok = m["supported_result_equivalence_pct"] == 100.0 and all(s["status"] == "PASS" for s in ho_states)
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
