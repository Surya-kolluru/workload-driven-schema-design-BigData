"""Standalone CLI: compute exact SQL relationship fan-out and row-payload profiles."""
from __future__ import annotations

import argparse
import csv
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

from schema_mig.catalog.extractor import extract_catalog  # noqa: E402
from schema_mig.catalog.profiler import profile_relationships, profile_table_row_sizes  # noqa: E402
from schema_mig.datasets.db import connect_readonly, load_datasets_config  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser(description="Profile relationships and logical row sizes in MySQL 8.4")
    ap.add_argument("datasets", nargs="*", help="Subset of: sakila northwind tpch_sf001 tpch_sf01 (default: all)")
    args = ap.parse_args()

    cfg = load_datasets_config()
    targets = args.datasets or ["sakila", "northwind", "tpch_sf001", "tpch_sf01"]
    all_rels = []
    for name in targets:
        dcfg = cfg[name]
        conn = connect_readonly(dcfg["database"])
        try:
            cat = extract_catalog(conn, dcfg["database"], name, dcfg["version"])
            sz = profile_table_row_sizes(conn, dcfg["database"], cat)
            all_rels.extend(profile_relationships(conn, dcfg["database"], cat, sz))
        finally:
            conn.close()

    art = ROOT / "artifacts" / "datasets"
    art.mkdir(parents=True, exist_ok=True)
    (art / "relationship_profiles.json").write_text(
        json.dumps(
            {
                "percentile_method": "linear_interpolation_type7",
                "zero_child_parents_included_in_primary": True,
                "workload_frequencies_assigned": False,
                "relationships": all_rels,
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    if all_rels:
        fields = list(all_rels[0].keys())
        with (art / "relationship_profiles.csv").open("w", encoding="utf-8", newline="") as fh:
            w = csv.DictWriter(fh, fieldnames=fields)
            w.writeheader()
            for r in all_rels:
                w.writerow({k: (json.dumps(r[k]) if isinstance(r[k], (list, dict)) else r[k]) for k in fields})
    print(f"Profiled {len(all_rels)} declared FK relationships across {len(targets)} dataset(s).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
