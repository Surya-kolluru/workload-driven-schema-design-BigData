"""Phase 8 repeated 3x fresh staged BSON-spool migration benchmark (12 distinct primary targets x 3 = 36 migrations)."""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path
from typing import Any

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "src"))

from schema_mig.benchmark.eligibility import analyze_deployment_equivalence
from schema_mig.benchmark.migration_benchmark import (
    ensure_mig_writer_grants_for_bench_dbs,
    run_migration_stage_a_rep,
    run_migration_stage_b_rep,
    select_distinct_primary_migration_targets,
)
from schema_mig.benchmark.models import load_benchmark_config
from schema_mig.benchmark.reporting import write_csv
from schema_mig.migration.target_provisioner import connect_scoped_mig_writer

ART_BENCH = ROOT / "artifacts" / "benchmark"


def _ps(script_name: str) -> None:
    p = ROOT / "scripts" / "environment" / script_name
    r = subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(p)], check=False)
    if r.returncode != 0:
        raise RuntimeError(f"PowerShell script failed: {script_name} (exit {r.returncode})")


def _load_done(cp_path: Path) -> dict[tuple[str, int], dict[str, Any]]:
    done: dict[tuple[str, int], dict[str, Any]] = {}
    if not cp_path.exists():
        return done
    for ln in cp_path.read_text(encoding="utf-8").splitlines():
        if not ln.strip():
            continue
        obj = json.loads(ln)
        if obj.get("integrity_status") == "PASS":
            done[(obj["physical_target_id"], int(obj["rep_index"]))] = obj
    return done


def _append(cp_path: Path, obj: dict[str, Any]) -> None:
    cp_path.parent.mkdir(parents=True, exist_ok=True)
    with cp_path.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(obj, default=str) + "\n")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--resume", action="store_true")
    ap.add_argument("--datasets", nargs="*", default=None, help="Optional subset of datasets.")
    args = ap.parse_args()

    cfg = load_benchmark_config()
    reps = int(cfg.migration_experiment["fresh_repetitions_per_primary_target"])
    spool_root = ROOT / str(cfg.migration_experiment["spool_root"])
    cp_dir = ROOT / str(cfg.resource_guardrails["checkpoint_dir"])
    cp_path = cp_dir / "migration_reps.jsonl"
    mig_cp_root = cp_dir / "mig_internal"

    dep_entries, _ = analyze_deployment_equivalence()
    targets = select_distinct_primary_migration_targets(dep_entries)
    if args.datasets:
        targets = [(e, s) for e, s in targets if s.dataset in set(args.datasets)]

    # Pre-grant mig_writer for all scratch migration DBs
    scratch_names = [
        f"smig_bench_mig_{spec.dataset}_{spec.physical_target_id.split('_')[-1]}_r{r}"
        for _ent, spec in targets
        for r in range(1, reps + 1)
    ]

    done = _load_done(cp_path) if args.resume else {}
    print(f"MIGRATION_PLAN: {len(targets)} distinct targets x {reps} reps = {len(targets)*reps} (already done={len(done)})")

    # Run per repetition sequentially (Stage A MySQL ON -> Stop MySQL -> Stage B MongoDB ON -> Stop MongoDB)
    # Keeping disk footprint bounded (only 1 rep of tpch_sf01 spool on D: at any time!).
    for rep in range(1, reps + 1):
        pending_specs = [(ent, spec) for ent, spec in targets if (spec.physical_target_id, rep) not in done]
        if not pending_specs:
            continue

        print(f"=== MIGRATION REP {rep}/{reps}: STAGE A ({len(pending_specs)} targets) ===")
        stage_a_results: list[tuple[Any, dict[str, Any]]] = []
        _ps("start-mysql.ps1")
        try:
            for _ent, spec in pending_specs:
                sa = run_migration_stage_a_rep(spec, rep_index=rep, spool_root=spool_root, cp_root=mig_cp_root)
                stage_a_results.append((spec, sa))
                print(f"  STAGE_A: {spec.physical_target_id} r{rep} -> {sa['stage_a_wall_s']:.2f}s ({sa['extract_info']['exact_bson_bytes_spooled']} B)")
        finally:
            _ps("stop-mysql.ps1")

        print(f"=== MIGRATION REP {rep}/{reps}: STAGE B ({len(stage_a_results)} targets) ===")
        _ps("start-mongodb.ps1")
        try:
            ensure_mig_writer_grants_for_bench_dbs(scratch_names)
            cl = connect_scoped_mig_writer()
            try:
                for spec, sa in stage_a_results:
                    sb = run_migration_stage_b_rep(cl, spec, sa, cleanup_after=True)
                    _append(cp_path, sb)
                    done[(spec.physical_target_id, rep)] = sb
                    print(f"  STAGE_B: {spec.physical_target_id} r{rep} -> {sb['stage_b_wall_s']:.2f}s total={sb['end_to_end_stage_sum_s']:.2f}s status={sb['integrity_status']}")
            finally:
                cl.close()
        finally:
            _ps("stop-mongodb.ps1")

    # Emit final migration CSV artifacts
    all_reps = list(done.values())
    all_reps.sort(key=lambda r: (r["dataset"], r["physical_target_id"], int(r["rep_index"])))

    trial_rows: list[dict[str, Any]] = []
    stage_rows: list[dict[str, Any]] = []
    for r in all_reps:
        t = r["timings"]
        trial_rows.append({
            "dataset": r["dataset"],
            "physical_target_id": r["physical_target_id"],
            "canonical_target_db": r["canonical_target_db"],
            "rep_index": r["rep_index"],
            "source_rows": r["source_rows"],
            "target_root_docs": r["target_root_docs"],
            "exact_bson_bytes": r["exact_bson_bytes"],
            "integrity_status": r["integrity_status"],
            "stage_a_wall_s": r["stage_a_wall_s"],
            "stage_b_wall_s": r["stage_b_wall_s"],
            "end_to_end_stage_sum_s": r["end_to_end_stage_sum_s"],
            "rows_per_sec": round(r["source_rows"] / max(1e-6, r["end_to_end_stage_sum_s"]), 2),
        })
        stage_rows.append({
            "dataset": r["dataset"],
            "physical_target_id": r["physical_target_id"],
            "rep_index": r["rep_index"],
            **t,
        })

    # Summary grouped by physical_target_id
    summary_rows: list[dict[str, Any]] = []
    by_pid: dict[str, list[dict[str, Any]]] = {}
    for r in all_reps:
        by_pid.setdefault(r["physical_target_id"], []).append(r)
    for pid, grp in sorted(by_pid.items()):
        totals = np.asarray([float(x["end_to_end_stage_sum_s"]) for x in grp], dtype=np.float64)
        sa_arr = np.asarray([float(x["stage_a_wall_s"]) for x in grp], dtype=np.float64)
        sb_arr = np.asarray([float(x["stage_b_wall_s"]) for x in grp], dtype=np.float64)
        summary_rows.append({
            "dataset": grp[0]["dataset"],
            "physical_target_id": pid,
            "n_reps": len(grp),
            "all_integrity_pass": all(x["integrity_status"] == "PASS" for x in grp),
            "source_rows": grp[0]["source_rows"],
            "exact_bson_bytes": grp[0]["exact_bson_bytes"],
            "mean_stage_a_s": round(float(np.mean(sa_arr)), 4),
            "mean_stage_b_s": round(float(np.mean(sb_arr)), 4),
            "mean_total_s": round(float(np.mean(totals)), 4),
            "median_total_s": round(float(np.median(totals)), 4),
            "min_total_s": round(float(np.min(totals)), 4),
            "max_total_s": round(float(np.max(totals)), 4),
            "std_total_s": round(float(np.std(totals, ddof=1)) if len(totals) >= 2 else 0.0, 4),
            "variability_note": "n=3 supports descriptive variability only (no strong inferential claim).",
        })

    write_csv(ART_BENCH / "migration_trial_timings.csv", trial_rows)
    write_csv(ART_BENCH / "migration_stage_breakdown.csv", stage_rows)
    write_csv(ART_BENCH / "migration_benchmark_summary.csv", summary_rows)
    print(f"MIGRATION_BENCH_COMPLETE: reps={len(trial_rows)} targets={len(summary_rows)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
