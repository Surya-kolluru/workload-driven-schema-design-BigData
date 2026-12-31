"""Independent Phase 9 Verification & Artifact Provenance QA (Section 18)."""
from __future__ import annotations

import json
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "src"))

from schema_mig.datasets.integrity import sha256_file

ART_ADAPT = ROOT / "artifacts" / "adaptive"

REQUIRED_FILES = [
    "adaptive_configuration.json",
    "drift_scenario_manifest.json",
    "workload_partition_manifest.json",
    "actual_log_capture_evidence.json",
    "spark_window_profiles.json",
    "drift_detection_results.json",
    "adaptive_candidate_decisions.json",
    "bson_growth_feasibility_results.json",
    "empirical_probe_timings.json",
    "schema_transition_timings.json",
    "post_transition_integrity_results.json",
    "breakeven_results.json",
    "static_vs_adaptive_results.json",
    "decision_ablation_results.csv",
    "temporal_leakage_verification.json",
    "test_results.json",
    "artifact_provenance.json",
    "phase9_report.md",
]


def main() -> int:
    tracked = ["configs/adaptive.yaml"]
    for folder in ("src/schema_mig/adaptive", "scripts/adaptive"):
        for p in sorted((ROOT / folder).glob("*.py")):
            tracked.append(str(p.relative_to(ROOT)).replace("\\", "/"))
    for f in REQUIRED_FILES:
        if f != "artifact_provenance.json" and (ART_ADAPT / f).exists():
            tracked.append(f"artifacts/adaptive/{f}")
    hashes = {rel: sha256_file(ROOT / rel) for rel in sorted(set(tracked))}
    (ART_ADAPT / "artifact_provenance.json").write_text(
        json.dumps({"generated_at_utc": datetime.now(UTC).isoformat(), "file_count": len(hashes), "sha256": hashes}, indent=2) + "\n",
        encoding="utf-8",
    )

    missing = [f for f in REQUIRED_FILES if not (ART_ADAPT / f).exists()]
    empty = [f for f in REQUIRED_FILES if (ART_ADAPT / f).exists() and (ART_ADAPT / f).stat().st_size == 0]
    pngs = list((ART_ADAPT / "plots").glob("*.png")) if (ART_ADAPT / "plots").exists() else []
    svgs = list((ART_ADAPT / "plots").glob("*.svg")) if (ART_ADAPT / "plots").exists() else []

    cap = json.loads((ART_ADAPT / "actual_log_capture_evidence.json").read_text(encoding="utf-8"))
    sp = json.loads((ART_ADAPT / "spark_window_profiles.json").read_text(encoding="utf-8"))
    dr = json.loads((ART_ADAPT / "drift_detection_results.json").read_text(encoding="utf-8"))
    bg = json.loads((ART_ADAPT / "bson_growth_feasibility_results.json").read_text(encoding="utf-8"))
    pr = json.loads((ART_ADAPT / "empirical_probe_timings.json").read_text(encoding="utf-8"))
    pti = json.loads((ART_ADAPT / "post_transition_integrity_results.json").read_text(encoding="utf-8"))
    tl = json.loads((ART_ADAPT / "temporal_leakage_verification.json").read_text(encoding="utf-8"))
    sva = json.loads((ART_ADAPT / "static_vs_adaptive_results.json").read_text(encoding="utf-8"))
    tres = json.loads((ART_ADAPT / "test_results.json").read_text(encoding="utf-8"))

    checks: dict[str, bool] = {
        "required_artifacts_present": (len(missing) == 0 and len(empty) == 0),
        "plots_6_png_and_svg": (len(pngs) == 6 and len(svgs) == 6),
        "actual_sql_log_capture_verified": (cap.get("ops_executed") == 240 and cap.get("log_disabled_after_run") is True),
        "spark_window_profiling_zero_dead_letters": (sp.get("total_windows") == 6 and all(w["dead_letter_count"] == 0 for w in sp["windows"])),
        "drift_detection_confirmed_live": (dr.get("live_drift_confirmed_window") is not None),
        "candidate_feasibility_verified": (bg.get("status") == "PASS"),
        "empirical_probes_3_complete": (len(pr.get("probes", [])) == 3),
        "physical_transition_and_recovery_pass": (pti.get("status") == "PASS"),
        "static_vs_adaptive_live_complete": (sva.get("final_logical_state_equivalent") is True),
        "temporal_leakage_guard_pass": (tl.get("status") == "PASS"),
        "tests_pass_zero_skipped": (
            tres["unit_suite"]["failed"] == 0
            and tres["mysql_integration_suite"]["failed"] == 0
            and tres["mysql_integration_suite"]["skipped"] == 0
            and tres["mongodb_integration_suite"]["failed"] == 0
            and tres["mongodb_integration_suite"]["skipped"] == 0
        ),
    }
    status = "PHASE9_VERIFIED_MINIMUM_SCOPE" if all(checks.values()) else "PHASE9_PARTIAL_VERIFICATION"
    out: dict[str, Any] = {
        "generated_at_utc": datetime.now(UTC).isoformat(),
        "classification": status,
        "checks": checks,
        "missing": missing,
        "empty": empty,
        "plots": {"png": len(pngs), "svg": len(svgs)},
    }
    print(json.dumps(out, indent=2))
    return 0 if status == "PHASE9_VERIFIED_MINIMUM_SCOPE" else 1


if __name__ == "__main__":
    raise SystemExit(main())
