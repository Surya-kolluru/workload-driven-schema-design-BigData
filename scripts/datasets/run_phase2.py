"""End-to-end Phase 2 orchestrator: convert, load, validate, catalog, profile, and emit artifacts.

Run with:
  D:\\PROJECTS\\BigData\\.venv\\Scripts\\python.exe scripts\\datasets\\run_phase2.py
Requires MySQL 8.4 running (manages startup/shutdown automatically if --manage-mysql is passed).
"""
from __future__ import annotations

import argparse
import csv
import json
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import psutil

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

from schema_mig.catalog.extractor import extract_catalog, render_mermaid_er  # noqa: E402
from schema_mig.catalog.profiler import profile_relationships, profile_table_row_sizes  # noqa: E402
from schema_mig.datasets.db import (  # noqa: E402
    connect_readonly,
    ensure_readonly_catalog_user,
    load_datasets_config,
)
from schema_mig.datasets.integrity import sha256_file  # noqa: E402
from schema_mig.datasets.loader import load_northwind, load_sakila, load_tpch  # noqa: E402
from schema_mig.datasets.northwind_convert import convert_northwind  # noqa: E402
from schema_mig.datasets.validator import load_expected_counts_for_dataset, validate_database_integrity  # noqa: E402

ART = ROOT / "artifacts" / "datasets"
CAT_DIR = ART / "catalogs"
GRAPH_DIR = ART / "schema_graphs"


def _ps(name: str) -> None:
    subprocess.run(
        ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(ROOT / "scripts" / "environment" / name)],
        check=True,
    )


def _write_csv(path: Path, rows: list[dict[str, Any]], fieldnames: list[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=fieldnames)
        w.writeheader()
        for r in rows:
            w.writerow({k: (json.dumps(r[k]) if isinstance(r.get(k), (list, dict)) else r.get(k)) for k in fieldnames})


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--manage-mysql", action="store_true", help="Start and stop project MySQL 8.4 automatically")
    parser.add_argument("--force-reload", action="store_true", help="Reload even if database is already populated")
    args = parser.parse_args()

    ART.mkdir(parents=True, exist_ok=True)
    CAT_DIR.mkdir(parents=True, exist_ok=True)
    GRAPH_DIR.mkdir(parents=True, exist_ok=True)

    datasets_cfg = load_datasets_config()
    vm_before = psutil.virtual_memory()
    disk_d_before = psutil.disk_usage("D:\\")

    # 1. Convert official Microsoft Northwind instnwnd.sql -> derived MySQL 8.4 SQL
    nw_cfg = datasets_cfg["northwind"]
    nw_manifest = convert_northwind(
        ROOT / nw_cfg["raw_source"],
        ROOT / nw_cfg["derived_sql"],
        ROOT / nw_cfg["expected_counts_json"],
    )
    print(f"[northwind] converted official instnwnd.sql -> {nw_manifest['total_expected_rows']} expected rows")

    # Build acquisition report with real SHA-256 hashes
    acq_entries: list[dict[str, Any]] = []
    for key, cfg in datasets_cfg.items():
        raw_files = []
        raw_dir = ROOT / cfg["raw_dir"]
        if raw_dir.exists():
            for p in sorted(raw_dir.rglob("*")):
                if p.is_file():
                    raw_files.append(
                        {
                            "path": str(p.relative_to(ROOT)).replace("\\", "/"),
                            "size_bytes": p.stat().st_size,
                            "sha256": sha256_file(p),
                        }
                    )
        acq_entries.append(
            {
                "dataset": key,
                "display_name": cfg["display_name"],
                "publisher": cfg["publisher"],
                "version": cfg["version"],
                "source_url": cfg["source_url"],
                "license": cfg["license"],
                "published_checksum": cfg["published_checksum"],
                "generator": cfg["generator"],
                "adaptations": cfg["adaptations"],
                "acquired_at_utc": datetime.now(timezone.utc).isoformat(),
                "raw_files": raw_files,
            }
        )
    (ART / "acquisition_report.json").write_text(json.dumps({"datasets": acq_entries}, indent=2), encoding="utf-8")

    # Start MySQL if requested
    if args.manage_mysql:
        _ps("start-mysql.ps1")

    loading_results: dict[str, Any] = {}
    integrity_results: dict[str, Any] = {}
    dataset_summaries: list[dict[str, Any]] = []
    all_table_profiles: list[dict[str, Any]] = []
    all_rel_profiles: list[dict[str, Any]] = []
    manifest_datasets: dict[str, Any] = {}

    try:
        # 2. Load sequentially (keeps memory bounded)
        skip_loaded = not args.force_reload
        print("[load] sakila ...")
        loading_results["sakila"] = load_sakila(datasets_cfg["sakila"], force_skip_if_loaded=skip_loaded)
        print("[load] northwind ...")
        loading_results["northwind"] = load_northwind(datasets_cfg["northwind"], force_skip_if_loaded=skip_loaded)
        print("[load] tpch_sf001 ...")
        loading_results["tpch_sf001"] = load_tpch(datasets_cfg["tpch_sf001"], force_skip_if_loaded=skip_loaded)
        print("[load] tpch_sf01 ...")
        loading_results["tpch_sf01"] = load_tpch(datasets_cfg["tpch_sf01"], force_skip_if_loaded=skip_loaded)

        # Ensure dedicated SELECT-only catalog account
        ensure_readonly_catalog_user()

        # 3. Validate, extract catalog, profile tables & relationships (using read-only account!)
        for key in ["sakila", "northwind", "tpch_sf001", "tpch_sf01"]:
            cfg = datasets_cfg[key]
            db_name = cfg["database"]
            t_p = time.perf_counter()
            conn = connect_readonly(db_name)
            try:
                catalog = extract_catalog(conn, db_name, key, cfg["version"])
                expected_counts = load_expected_counts_for_dataset(cfg, ROOT)
                integrity = validate_database_integrity(conn, db_name, catalog, expected_counts, compute_checksums=True)
                tbl_sizes = profile_table_row_sizes(conn, db_name, catalog)
                rel_profs = profile_relationships(conn, db_name, catalog, tbl_sizes)
            finally:
                conn.close()

            # Attach row-size profiles to catalog JSON
            for tname, tp in tbl_sizes.items():
                catalog["tables"][tname]["logical_row_profile"] = tp

            (CAT_DIR / f"{key}.json").write_text(json.dumps(catalog, indent=2), encoding="utf-8")
            (GRAPH_DIR / f"{key}.mmd").write_text(render_mermaid_er(catalog), encoding="utf-8")
            integrity_results[key] = integrity
            all_rel_profiles.extend(rel_profs)

            total_phys = sum(
                v["physical_data_bytes"] + v["physical_index_bytes"] for v in catalog["tables"].values()
            )
            dataset_summaries.append(
                {
                    "dataset": key,
                    "database": db_name,
                    "base_tables": catalog["summary"]["base_table_count"],
                    "views": catalog["summary"]["view_count"],
                    "triggers": catalog["summary"]["trigger_count"],
                    "routines": catalog["summary"]["routine_count"],
                    "total_rows": catalog["summary"]["total_exact_rows"],
                    "declared_fks": catalog["summary"]["declared_fk_count"],
                    "composite_pk_tables": len(catalog["summary"]["composite_pk_tables"]),
                    "self_references": catalog["summary"]["self_reference_count"],
                    "cycles": catalog["summary"]["cycle_count"],
                    "junction_tables": catalog["summary"]["junction_table_count"],
                    "physical_total_bytes": total_phys,
                    "import_sec": loading_results[key].get("total_sec", 0.0),
                    "profile_sec": round(time.perf_counter() - t_p, 3),
                    "validation_status": integrity["status"],
                }
            )
            for tname, tmeta in sorted(catalog["tables"].items()):
                tp = tbl_sizes[tname]
                ic = integrity["tables"][tname]
                all_table_profiles.append(
                    {
                        "dataset": key,
                        "database": db_name,
                        "table_name": tname,
                        "engine": tmeta["engine"],
                        "expected_rows": ic["expected_rows"],
                        "exact_rows": tmeta["exact_row_count"],
                        "row_count_match": ic["row_count_match"],
                        "pk_columns": tmeta["primary_key"],
                        "is_composite_pk": tmeta["is_composite_pk"],
                        "pk_nulls": ic["pk_nulls"],
                        "pk_duplicates": ic["pk_duplicates"],
                        "unique_violations": ic["unique_violations"],
                        "physical_data_bytes": tmeta["physical_data_bytes"],
                        "physical_index_bytes": tmeta["physical_index_bytes"],
                        "avg_logical_payload_bytes": tp["avg_logical_payload_bytes"],
                        "max_logical_payload_bytes": tp["max_logical_payload_bytes"],
                        "min_logical_payload_bytes": tp["min_logical_payload_bytes"],
                        "special_column_count": len(tmeta["special_columns"]),
                        "canonical_data_sha256": ic["canonical_data_sha256"],
                    }
                )
            manifest_datasets[key] = {
                "database": db_name,
                "version": cfg["version"],
                "mysql_version": catalog["mysql_version"],
                "schema_fingerprint_sha256": catalog["schema_fingerprint_sha256"],
                "total_rows": catalog["summary"]["total_exact_rows"],
                "validation_status": integrity["status"],
                "catalog_path": f"artifacts/datasets/catalogs/{key}.json",
                "schema_graph_path": f"artifacts/datasets/schema_graphs/{key}.mmd",
            }
            print(
                f"[{key}] status={integrity['status']} rows={catalog['summary']['total_exact_rows']} "
                f"tables={catalog['summary']['base_table_count']} views={catalog['summary']['view_count']} "
                f"fks={catalog['summary']['declared_fk_count']} failures={integrity['failure_count']}"
            )
    finally:
        if args.manage_mysql:
            _ps("stop-mysql.ps1")

    vm_after = psutil.virtual_memory()
    disk_d_after = psutil.disk_usage("D:\\")

    overall_status = "PASS" if all(v["status"] == "PASS" for v in integrity_results.values()) else "FAIL"
    (ART / "loading_report.json").write_text(json.dumps(loading_results, indent=2), encoding="utf-8")
    (ART / "integrity_report.json").write_text(
        json.dumps({"overall_status": overall_status, "datasets": integrity_results}, indent=2), encoding="utf-8"
    )
    (ART / "relationship_profiles.json").write_text(
        json.dumps(
            {
                "percentile_method": "linear_interpolation_type7",
                "zero_child_parents_included_in_primary": True,
                "workload_frequencies_assigned": False,
                "relationships": all_rel_profiles,
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    (ART / "dataset_manifest.json").write_text(
        json.dumps(
            {
                "project": "Workload-Driven Embed/Reference Schema Design",
                "phase": "Phase 2 — Dataset Acquisition, Loading, Validation, and Profiling",
                "generated_at_utc": datetime.now(timezone.utc).isoformat(),
                "overall_status": overall_status,
                "resources": {
                    "ram_free_before_gb": round(vm_before.available / (1024**3), 2),
                    "ram_free_after_gb": round(vm_after.available / (1024**3), 2),
                    "disk_d_free_before_gb": round(disk_d_before.free / (1024**3), 2),
                    "disk_d_free_after_gb": round(disk_d_after.free / (1024**3), 2),
                },
                "datasets": manifest_datasets,
            },
            indent=2,
        ),
        encoding="utf-8",
    )

    _write_csv(
        ART / "dataset_summary.csv",
        dataset_summaries,
        list(dataset_summaries[0].keys()),
    )
    _write_csv(
        ART / "table_profiles.csv",
        all_table_profiles,
        list(all_table_profiles[0].keys()),
    )
    _write_csv(
        ART / "relationship_profiles.csv",
        all_rel_profiles,
        list(all_rel_profiles[0].keys()),
    )

    if overall_status != "PASS":
        print("PHASE 2 INTEGRITY VALIDATION FAILED!", file=sys.stderr)
        return 1
    print("PHASE 2 LOAD + VALIDATE + CATALOG + PROFILE: PASS")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
