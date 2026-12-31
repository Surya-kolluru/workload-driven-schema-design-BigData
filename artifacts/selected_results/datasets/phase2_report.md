# Phase 2 Report — Dataset Acquisition, Loading, Validation, Profiling & Scientific QA

**Status:** **PHASE 2 VERIFIED PASS** (`2026-12-28`)  
**Workspace:** `D:\PROJECTS\BigData` (local-only; zero Git initialization; MongoDB & Spark stopped during MySQL operations; MySQL stopped gracefully afterward)

## 1. Loaded & Independently Verified Canonical Databases (MySQL 8.4.13 LTS)

| Dataset | Database | Base Tables | Views | Triggers (Admin) | Routines (Admin) | Exact Rows | Declared FKs | Cycles | On-Disk Size | Content SHA-256 Match |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---|
| Sakila | `sakila` | 16 | 7 | 6 | 6 | 47,268 | 22 | 1 | 24.20 MB | **PASS (16/16)** |
| Northwind (Microsoft Official) | `northwind` | 13 | 0 | 0 | 0 | 3,308 | 13 | 1 | 2.45 MB | **PASS (13/13)** |
| TPC-H Derived (`SF=0.01`) | `tpch_sf001` | 8 | 0 | 0 | 0 | 86,805 | 8 | 0 | 43.23 MB | **PASS (8/8)** |
| TPC-H Derived (`SF=0.1`) | `tpch_sf01` | 8 | 0 | 0 | 0 | 866,602 | 8 | 0 | 225.53 MB | **PASS (8/8)** |
| **Total** | **4 DBs** | **45** | **7** | **6** | **6** | **1,003,983** | **51** | **2** | **295.41 MB** | **PASS (45/45)** |

- Independent raw-source-to-destination `O(1)` commutative SHA-256 multiset sum (`mod 2^256`) matched **45/45 base tables (`1,003,983` rows)**.
- Northwind audit verified all `17` binary BLOBs (`8` `categories.Picture` + `9` `employees.Photo`), `658` historical order-price rows differing from current `products.UnitPrice`, self-ref NULL root `Andrew Fuller (id=2)`, escaped quote `"59 rue de l'Abbaye"`, and `Discount` float range `[0.0, 0.25]`.
- Independent direct MySQL SQL recomputation matched **8/8** representative relationship profiles exactly (`mean`, `median`, `p90`, `p95`, `p99`, `max`, `zero_child_parents`, `null_or_partial_refs`, `orphan_count`).
- All **26/26** pytest tests passed (`13` unit + `13` integration/negative, `0` failed, `0` skipped).

## 2. Generated Artifacts (`artifacts/datasets/`)
- `dataset_manifest.json`, `acquisition_report.json`, `loading_report.json`, `integrity_report.json`
- `content_verification.json`, `northwind_conversion_audit.json`, `metadata_visibility_report.json`, `relationship_verification.json`, `snapshot_reproducibility.json`
- `dataset_summary.csv`, `table_profiles.csv`, `relationship_profiles.csv`, `relationship_profiles.json`
- `catalogs/{sakila,northwind,tpch_sf001,tpch_sf01}.json`, `schema_graphs/{sakila,northwind,tpch_sf001,tpch_sf01}.mmd`
- `test_results.json`, `phase2_report.md`
- `data/processed/tpch_generator_manifest.json`

## 3. Tracked Limitations
1. Phase 1 Spark Hadoop filesystem shim (`localfs-noperm.jar`) and Python worker launcher (`pyspark_worker_win.cmd`) require regression testing before Phase 3.
2. Spark-to-Pandas / Pandas UDF compatibility remains unverified (`distutils` removed in Python 3.12).
3. MySQL 8.4 archive MD5 verification is Oracle/CDN MD5, not publisher-published SHA-256.
4. Primary PDF inspection of `DOI: 10.46481/jnsps.2023.1089` remains **`PENDING_PDF_VERIFICATION`** before `B1` implementation.
5. `catalog_ro` (`SELECT, SHOW VIEW`) intentionally lacks trigger/routine privileges; controlled admin read-only inspection confirms Sakila has `6` triggers and `6` routines (`metadata_visibility_report.json`).
6. `INFORMATION_SCHEMA.TABLES.DATA_LENGTH` immediately after bulk load reflects un-analyzed estimates; exact on-disk `.ibd` byte totals are reported above.
