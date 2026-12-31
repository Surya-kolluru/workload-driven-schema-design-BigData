"""Standalone CLI: load one or more project datasets into MySQL 8.4."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

from schema_mig.datasets.db import load_datasets_config  # noqa: E402
from schema_mig.datasets.loader import load_northwind, load_sakila, load_tpch  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser(description="Load canonical datasets into MySQL 8.4")
    ap.add_argument("datasets", nargs="*", help="Subset of: sakila northwind tpch_sf001 tpch_sf01 (default: all)")
    ap.add_argument("--force-reload", action="store_true", help="Reload even if database already populated")
    args = ap.parse_args()

    cfg = load_datasets_config()
    targets = args.datasets or ["sakila", "northwind", "tpch_sf001", "tpch_sf01"]
    results = {}
    for name in targets:
        if name not in cfg:
            raise SystemExit(f"Unknown dataset: {name}")
        if name == "sakila":
            results[name] = load_sakila(cfg[name], force_skip_if_loaded=not args.force_reload)
        elif name == "northwind":
            results[name] = load_northwind(cfg[name], force_skip_if_loaded=not args.force_reload)
        else:
            results[name] = load_tpch(cfg[name], force_skip_if_loaded=not args.force_reload)
    print(json.dumps(results, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
