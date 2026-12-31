"""Standalone CLI: extract generic MySQL 8.4 schema catalogs and Mermaid ER diagrams."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

from schema_mig.catalog.extractor import extract_catalog, render_mermaid_er  # noqa: E402
from schema_mig.datasets.db import connect_readonly, load_datasets_config  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser(description="Extract relational schema catalogs from MySQL 8.4")
    ap.add_argument("datasets", nargs="*", help="Subset of: sakila northwind tpch_sf001 tpch_sf01 (default: all)")
    args = ap.parse_args()

    cfg = load_datasets_config()
    targets = args.datasets or ["sakila", "northwind", "tpch_sf001", "tpch_sf01"]
    cat_dir = ROOT / "artifacts" / "datasets" / "catalogs"
    graph_dir = ROOT / "artifacts" / "datasets" / "schema_graphs"
    cat_dir.mkdir(parents=True, exist_ok=True)
    graph_dir.mkdir(parents=True, exist_ok=True)
    for name in targets:
        dcfg = cfg[name]
        conn = connect_readonly(dcfg["database"])
        try:
            cat = extract_catalog(conn, dcfg["database"], name, dcfg["version"])
        finally:
            conn.close()
        (cat_dir / f"{name}.json").write_text(json.dumps(cat, indent=2), encoding="utf-8")
        (graph_dir / f"{name}.mmd").write_text(render_mermaid_er(cat), encoding="utf-8")
        print(f"Extracted {name}: {cat['summary']['base_table_count']} tables, {cat['summary']['declared_fk_count']} FKs")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
