"""Standalone runner for Phase 7 differential read-equivalence verification (Stage A -> Stage B)."""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "src"))

from schema_mig.verification.differential_runner import (
    stage_a_capture_read_references,
    stage_b_evaluate_read_matrix,
)
from schema_mig.verification.metrics import compute_equivalence_metrics
from schema_mig.verification.models import load_verification_config
from schema_mig.verification.parameter_cases import build_parameter_cases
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
    cases = build_parameter_cases(reg, seed=int(cfg.random_seeds["parameter_case_seed"]))

    _ps("start-mysql.ps1")
    try:
        stage_a = stage_a_capture_read_references(cases, reg_by_id, cfg)
    finally:
        _ps("stop-mysql.ps1")

    _ps("start-mongodb.ps1")
    try:
        read_res, _paths = stage_b_evaluate_read_matrix(cases, reg_by_id, cfg)
    finally:
        _ps("stop-mongodb.ps1")

    m = compute_equivalence_metrics(read_res, exclude_supplemental=True)
    print("STAGE_A:", stage_a["ok"], "/", stage_a["total_read_cases_captured"])
    print("READ_MATRIX_METRICS:", json.dumps(m, indent=2))
    return 0 if m["supported_result_equivalence_pct"] == 100.0 and m["coverage_pct"] == 100.0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
