"""Run Phase 8 Ablations A (decision/plan), B (component removal), C (BSON/growth stress), D (N4 audit) & Sensitivity."""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "src"))

from schema_mig.benchmark.ablation import (
    run_ablation_a_uniform_frequency,
    run_ablation_b_objective_components,
    run_ablation_c_bson_growth_constraints,
    run_ablation_d_correctness_gate,
    run_sensitivity_sweeps,
)
from schema_mig.benchmark.models import load_benchmark_config
from schema_mig.benchmark.reporting import write_csv, write_json

ART_BENCH = ROOT / "artifacts" / "benchmark"


def main() -> int:
    cfg = load_benchmark_config()

    ab_a = run_ablation_a_uniform_frequency(cfg)
    ab_b = run_ablation_b_objective_components(cfg)
    ab_c = run_ablation_c_bson_growth_constraints()
    ab_d = run_ablation_d_correctness_gate()
    sens = run_sensitivity_sweeps(cfg)

    write_json(
        ART_BENCH / "ablation_configuration.json",
        {
            "ablation_a": cfg.ablation_a,
            "ablation_b": cfg.ablation_b,
            "sensitivity": cfg.sensitivity,
            "frozen_b5_preserved": True,
        },
    )
    write_json(ART_BENCH / "ablation_schema_manifest.json", ab_a["plans"])
    write_json(ART_BENCH / "ablation_correctness_report.json", {"ablation_d_audit": ab_d, "ablation_a_status": "PENDING_LIVE_QUALIFICATION_IF_DISTINCT"})

    flat_rows: list[dict[str, object]] = []
    for r in ab_a["variants"]:
        flat_rows.append({
            "ablation_group": "A_UNIFORM_FREQUENCY",
            "variant": "uniform_1_per_template",
            "dataset": r["dataset"],
            "workload_tag": r["workload_tag"],
            "changed_vs_frozen_b5": r["changed_relationships_count"],
            "identical_to_frozen_b5": r["identical_to_frozen_b5"],
            "weighted_score": r["uniform_weighted_score"],
            "proxy_read_ms": r["proxy_raw_read_ms"],
            "proxy_write_ms": r["proxy_raw_write_ms"],
            "proxy_storage_bytes": r["proxy_raw_storage_bytes"],
            "constraint_rejected": False,
            "evidence_type": r["evidence_type"],
        })
    for r in ab_b:
        flat_rows.append({
            "ablation_group": "B_OBJECTIVE_COMPONENT",
            "variant": r["variant"],
            "dataset": r["dataset"],
            "workload_tag": r["workload_tag"],
            "changed_vs_frozen_b5": r["changed_vs_frozen_b5_count"],
            "identical_to_frozen_b5": (r["changed_vs_frozen_b5_count"] == 0),
            "weighted_score": r["weighted_score"],
            "proxy_read_ms": r["proxy_read_ms"],
            "proxy_write_ms": r["proxy_write_ms"],
            "proxy_storage_bytes": r["proxy_storage_bytes"],
            "constraint_rejected": False,
            "evidence_type": r["evidence_type"],
        })
    for r in ab_c:
        flat_rows.append({
            "ablation_group": "C_BSON_GROWTH_CONSTRAINT",
            "variant": r["fixture_id"],
            "dataset": "synthetic_stress",
            "workload_tag": r["constraint_triggered"],
            "changed_vs_frozen_b5": 1 if r["rejected_by_gate"] else 0,
            "identical_to_frozen_b5": False,
            "weighted_score": "",
            "proxy_read_ms": "",
            "proxy_write_ms": "",
            "proxy_storage_bytes": r["current_exact_bson_bytes"],
            "constraint_rejected": r["rejected_by_gate"],
            "evidence_type": r["evidence_type"],
        })

    write_csv(ART_BENCH / "ablation_results.csv", flat_rows)
    write_csv(ART_BENCH / "sensitivity_results.csv", sens)
    print("ABLATION_A:", [{k: v for k, v in x.items() if k != "changed_relationships"} for x in ab_a["variants"]])
    print("ABLATION_B_ROWS:", len(ab_b), "CHANGED:", sum(1 for r in ab_b if r["changed_vs_frozen_b5_count"] > 0))
    print("ABLATION_C_REJECTED:", sum(1 for r in ab_c if r["rejected_by_gate"]), "/", len(ab_c))
    print("ABLATION_D_ADVERSARIAL:", ab_d["adversarial_detected"], "/", ab_d["adversarial_total"])
    print("SENSITIVITY_ROWS:", len(sens))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
