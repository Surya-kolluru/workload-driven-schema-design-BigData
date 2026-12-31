"""Phase 8 preflight: freeze protocol, audit admission & deployment equivalence, build trial schedule."""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "src"))

from schema_mig.benchmark.eligibility import (
    analyze_deployment_equivalence,
    verify_phase8_admission,
)
from schema_mig.benchmark.models import load_benchmark_config
from schema_mig.benchmark.protocol import (
    collect_environment_manifest,
    freeze_experimental_protocol,
)
from schema_mig.benchmark.reporting import write_json
from schema_mig.benchmark.resource_monitor import enforce_resource_guardrails
from schema_mig.benchmark.trial_scheduler import (
    build_trial_schedule,
    verify_schedule_integrity,
)

ART_BENCH = ROOT / "artifacts" / "benchmark"


def main() -> int:
    cfg = load_benchmark_config()
    res = enforce_resource_guardrails(
        min_free_disk_gb=float(cfg.resource_guardrails["min_free_disk_gb"]),
        min_free_ram_gb=float(cfg.resource_guardrails["min_free_ram_gb"]),
    )
    print("PREFLIGHT_RESOURCES:", res)

    protocol = freeze_experimental_protocol(cfg)
    env_mf = collect_environment_manifest()
    admission = verify_phase8_admission()
    if admission["status"] != "PASS":
        write_json(ART_BENCH / "admission_verification.json", admission)
        print("ADMISSION_FAILED:", admission)
        return 1

    dep_entries, dep_summary = analyze_deployment_equivalence()
    schedule = build_trial_schedule(cfg, dep_entries)
    sched_stats = verify_schedule_integrity(schedule)

    write_json(ART_BENCH / "experimental_protocol.json", protocol)
    write_json(ART_BENCH / "benchmark_configuration.json", cfg.model_dump())
    write_json(ART_BENCH / "environment_manifest.json", env_mf)
    write_json(ART_BENCH / "admission_verification.json", admission)
    write_json(ART_BENCH / "deployment_equivalence_manifest.json", dep_summary)
    write_json(
        ART_BENCH / "trial_schedule.json",
        {
            "protocol_sha256": protocol["protocol_sha256"],
            "stats": sched_stats,
            "trials": [t.model_dump() for t in schedule],
        },
    )
    print("PROTOCOL_SHA256:", protocol["protocol_sha256"])
    print("ADMISSION:", admission["status"])
    print("DEPLOYMENT_EQUIVALENCE:", {
        "distinct": dep_summary["distinct_runtime_equivalent_deployments"],
        "reused_groups": [g["members"] for g in dep_summary["reused_groups"]],
    })
    print("SCHEDULE_STATS:", sched_stats)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
