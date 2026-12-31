"""Phase 8 live MongoDB 8.0 WiredTiger storage & index-size benchmark collector."""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "src"))

from schema_mig.benchmark.eligibility import analyze_deployment_equivalence
from schema_mig.benchmark.reporting import write_csv
from schema_mig.benchmark.storage import collect_storage_observations
from schema_mig.benchmark.throughput import compute_storage_reduction_pct
from schema_mig.migration.target_provisioner import connect_scoped_mig_writer

ART_BENCH = ROOT / "artifacts" / "benchmark"


def _ps(script_name: str) -> None:
    p = ROOT / "scripts" / "environment" / script_name
    r = subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(p)], check=False)
    if r.returncode != 0:
        raise RuntimeError(f"PowerShell script failed: {script_name} (exit {r.returncode})")


def main() -> int:
    dep_entries, _ = analyze_deployment_equivalence()
    _ps("start-mongodb.ps1")
    try:
        cl = connect_scoped_mig_writer()
        try:
            obs = collect_storage_observations(cl, dep_entries)
        finally:
            cl.close()
    finally:
        _ps("stop-mongodb.ps1")

    obs_dicts = [o.model_dump() for o in obs]
    write_csv(ART_BENCH / "storage_measurements.csv", obs_dicts)

    # Storage comparison vs B1, B2, B4 for B5_read_heavy_fitting per dataset
    comp_rows: list[dict[str, object]] = []
    by_lid = {o.logical_id: o for o in obs}
    for ds in ("northwind", "sakila", "tpch_sf001", "tpch_sf01"):
        b5_lid = f"{ds}/B5_read_heavy_fitting"
        b5 = by_lid[b5_lid]
        for ref_s in ("B1", "B2", "B4"):
            ref = by_lid[f"{ds}/{ref_s}"]
            comp_rows.append({
                "dataset": ds,
                "reference_strategy": ref_s,
                "candidate_strategy": "B5_read_heavy_fitting",
                "reused_ref_equivalent": ref.reused_equivalent_deployment,
                "ref_exact_bson_bytes": ref.exact_logical_bson_bytes,
                "cand_exact_bson_bytes": b5.exact_logical_bson_bytes,
                "bson_reduction_pct": round(compute_storage_reduction_pct(ref.exact_logical_bson_bytes, b5.exact_logical_bson_bytes), 4),
                "ref_wiredtiger_bytes": ref.wiredtiger_storage_size_bytes,
                "cand_wiredtiger_bytes": b5.wiredtiger_storage_size_bytes,
                "wt_reduction_pct": round(compute_storage_reduction_pct(ref.wiredtiger_storage_size_bytes, b5.wiredtiger_storage_size_bytes), 4),
                "ref_index_bytes": ref.total_index_size_bytes,
                "cand_index_bytes": b5.total_index_size_bytes,
                "index_reduction_pct": round(compute_storage_reduction_pct(ref.total_index_size_bytes, b5.total_index_size_bytes), 4),
                "ref_db_total_bytes": ref.db_total_size_bytes,
                "cand_db_total_bytes": b5.db_total_size_bytes,
                "db_total_reduction_pct": round(compute_storage_reduction_pct(ref.db_total_size_bytes, b5.db_total_size_bytes), 4),
            })
    write_csv(ART_BENCH / "storage_comparison.csv", comp_rows)
    print("STORAGE_OBS_ROWS:", len(obs_dicts), "COMP_ROWS:", len(comp_rows))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
