"""Phase 8 reporting errata: classify externally interrupted B02 outlier & recompute summaries."""
from __future__ import annotations

import json
import statistics
import sys
from datetime import UTC, datetime
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "src"))

from schema_mig.benchmark.reporting import write_json

ART_BENCH = ROOT / "artifacts" / "benchmark"
OUTLIER_TID = "SEC_BND_tpch_sf01_analytical_fitting_B02__B1"
OUTLIER_PQ = ROOT / "runtime" / "tmp" / "benchmark_cache" / "mongo_bounded_ops" / f"{OUTLIER_TID}.parquet"
CP_BND = ROOT / "runtime" / "tmp" / "benchmark_checkpoints" / "mongo_bounded_secondary_trials.jsonl"


def main() -> int:
    # 1. Inspect exact per-op timestamp gaps for conclusive interruption evidence
    df = pd.read_parquet(OUTLIER_PQ).sort_values("operation_position")
    ts = pd.to_datetime(df["start_timestamp_utc"])
    gaps = ts.diff().dt.total_seconds().fillna(0.0)
    big_gaps = []
    for pos, tid, gap_s, dur_ms, t_str in zip(
        df["operation_position"], df["template_id"], gaps, df["duration_ms"], df["start_timestamp_utc"], strict=True
    ):
        if float(gap_s) > 600.0:
            big_gaps.append({
                "operation_position": int(pos),
                "template_id": str(tid),
                "gap_from_prev_start_s": round(float(gap_s), 2),
                "op_duration_s": round(float(dur_ms) / 1000.0, 2),
                "start_timestamp_utc": str(t_str),
            })

    # 2. Record interrupted status cleanly in checkpoint JSONL (preserving original raw timings!)
    rows = [json.loads(ln) for ln in CP_BND.read_text(encoding="utf-8").splitlines() if ln.strip()]
    orig_row = None
    peer_rows = []
    for r in rows:
        if r["trial_id"] == OUTLIER_TID:
            orig_row = dict(r)
            r["valid_trial"] = False
            r["invalidation_reason"] = "EXTERNAL_HOST_SUSPEND_INTERRUPTION"
            r["extra_notes"] = (
                "Conclusive host sleep/suspend gaps (10806.45s @ op41, 2238.46s @ op51 = 13044.91s idle "
                "out of 13597.69s); excluded from valid controlled timing stats while preserving raw record."
            )
        elif r["workload_id"] == "tpch_sf01_analytical_fitting" and r["strategy_id"] == "B1":
            peer_rows.append(r)

    CP_BND.write_text("\n".join(json.dumps(r, default=str) for r in rows) + "\n", encoding="utf-8")

    # 3. Emit inclusive vs excluded sensitivity artifact
    valid_vals = sorted(float(r["workload_wall_ms"]) for r in peer_rows)
    incl_vals = sorted(valid_vals + [float(orig_row["workload_wall_ms"])])
    report = {
        "generated_at_utc": datetime.now(UTC).isoformat(),
        "trial_id": OUTLIER_TID,
        "conclusion": "EXTERNAL_HOST_SUSPEND_INTERRUPTION_CONCLUSIVELY_ESTABLISHED",
        "action_taken": "Preserved raw record untouched in workload_wall_ms/raw_operation_timings.parquet; set valid_trial=False and excluded from controlled timing summaries (n=2 valid retained).",
        "raw_wall_ms": float(orig_row["workload_wall_ms"]),
        "raw_wall_s": round(float(orig_row["workload_wall_ms"]) / 1000.0, 2),
        "external_idle_gaps": big_gaps,
        "total_external_idle_gap_s": round(sum(g["gap_from_prev_start_s"] for g in big_gaps), 2),
        "valid_peer_trials": [
            {"trial_id": r["trial_id"], "wall_ms": float(r["workload_wall_ms"])}
            for r in peer_rows
        ],
        "excluded_valid_stats_n2": {
            "n_valid": len(valid_vals),
            "p50_ms": round(statistics.median(valid_vals), 4),
            "min_ms": round(min(valid_vals), 4),
            "max_ms": round(max(valid_vals), 4),
        },
        "inclusive_sensitivity_stats_n3": {
            "n_total": len(incl_vals),
            "p50_ms": round(statistics.median(incl_vals), 4),
            "min_ms": round(min(incl_vals), 4),
            "max_ms": round(max(incl_vals), 4),
        },
    }
    write_json(ART_BENCH / "external_interruption_report.json", report)
    print(json.dumps(report, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
