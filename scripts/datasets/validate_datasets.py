"""Standalone CLI: independently validate integrity of loaded MySQL 8.4 datasets."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

from schema_mig.catalog.extractor import extract_catalog  # noqa: E402
from schema_mig.datasets.db import connect_readonly, load_datasets_config  # noqa: E402
from schema_mig.datasets.validator import load_expected_counts_for_dataset, validate_database_integrity  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser(description="Validate integrity of loaded MySQL 8.4 datasets")
    ap.add_argument("datasets", nargs="*", help="Subset of: sakila northwind tpch_sf001 tpch_sf01 (default: all)")
    ap.add_argument("--no-checksums", action="store_true", help="Skip streaming canonical SHA-256 checksums")
    args = ap.parse_args()

    cfg = load_datasets_config()
    targets = args.datasets or ["sakila", "northwind", "tpch_sf001", "tpch_sf01"]
    all_ok = True
    summary = {}
    for name in targets:
        dcfg = cfg[name]
        conn = connect_readonly(dcfg["database"])
        try:
            cat = extract_catalog(conn, dcfg["database"], name, dcfg["version"])
            exp = load_expected_counts_for_dataset(dcfg, ROOT)
            res = validate_database_integrity(conn, dcfg["database"], cat, exp, compute_checksums=not args.no_checksums)
        finally:
            conn.close()
        summary[name] = {"status": res["status"], "failure_count": res["failure_count"], "failures": res["failures"]}
        if res["status"] != "PASS":
            all_ok = False
    print(json.dumps(summary, indent=2))
    return 0 if all_ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
