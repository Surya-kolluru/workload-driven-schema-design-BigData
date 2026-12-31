# Workload Generation, Capture & Apache Spark Mining

Project: **Workload-Driven Embed/Reference Schema Design**

## Provenance Classification

All artifacts produced by Phase 3 explicitly tag evidence provenance:

- `OBSERVED_LOG`: Actual MySQL 8.4 `general_log` captures and execution metrics from running the controlled workloads.
- `SYNTHETIC_WORKLOAD_DEFINITION`: Seeded template definitions, parameter sampling rules, and operation schedules (not production traffic).
- `ESTIMATED_STATISTIC`: MySQL `EXPLAIN FORMAT=JSON` row-scan estimates and selectivity ratios (`query_selectivity_profiles.csv`).
- `REPLAY_EXPANDED_SYNTHETIC_LOG`: Duplicated synthetic log streams with unique event IDs used strictly to measure Spark mining scalability (1k / 10k / 100k).
- `MEASURED_DATA_STATISTIC`: Exact Phase 2 SQL row counts and fan-out distributions linked during downstream optimization.

## Architecture Overview

1. **Snapshot Protection (`src/schema_mig/workloads/snapshot.py`):**
   - Canonical databases (`sakila`, `northwind`, `tpch_sf001`, `tpch_sf01`) remain immutable.
   - Mixed read/write workloads (`read_heavy`, `balanced`, `write_heavy`) execute exclusively against `*_exp` experimental copies using `workload_rw` (zero privileges on canonical DBs).
   - Read-only `analytical` workloads execute against canonical DBs using `catalog_ro`.
   - Collision-free typed multiset fingerprinting (`canonicalize_value_typed` + `compute_typed_multiset_checksum`) verifies pre- and post-execution canonical immutability (SQL `NULL` cannot collide with string `"<NULL>"`; `bool`, `int`, `Decimal`, `float`, `bytes`, `str`, and temporal types carry distinct prefixes).
2. **Template Library (`src/schema_mig/workloads/templates.py`, `queries/sql/`):**
   - **68 manually reviewed templates:** 24 Sakila (`22/22` FKs = 100%), 22 Northwind (`11/13` FKs = 84.6%; 2 omitted empty-table `customercustomerdemo` FKs), 22 TPC-H-derived (`8/8` FKs = 100%, reused across `SF=0.01` and `SF=0.1`).
   - TPC-H write templates (`TPCH_W01`–`TPCH_W08`) are explicitly labeled synthetic writes (not official TPC-H benchmark queries).
   - No template uses schema-qualified table names.
3. **Seeded Generator & MySQL Capture (`generator.py`, `executor.py`, `capture.py`):**
   - Deterministic seeded schedules for `read_heavy` (90/10), `balanced` (50/50), `write_heavy` (20/80), and `analytical` (100/0), plus separate `heldout` evaluation splits and saved (unexecuted) `drift_a`/`drift_b`/`drift_c` schedules prepared for **Phase 9** (workload drift & migration break-even analysis).
   - `general_log` is enabled strictly during each captured run on `D:` (`data/workloads/raw_logs/`) and always disabled in a `finally:` block, followed by SHA-256 hashing and credential-leak scanning.
   - Client-side execution ledger (`artifacts/workloads/execution_ledger.parquet`) is used strictly for **independent post-mining validation** — never fed into the miner as classification input.
4. **Apache Spark Workload Miner (`src/schema_mig/miner/`):**
   - Multi-line MySQL 8.4 `general_log` parser classifies every raw event into `workload`, `admin`, `connection`, `ignored`, or `unclassified` (zero silent drops).
   - Real Spark `local[2]` (`driver_memory=1024m`, Temurin JDK 17, `localfs-noperm.jar`, `pyspark_worker_win.cmd`) executes SQLGlot AST parsing (`dialect="mysql"`), literal canonicalization, structural template fingerprinting, and catalog-grounded FK relationship mapping inside Python workers (`mapPartitions` + broadcast catalog).
   - Enforces exact ordered composite FK tuple matching, reversed predicate matching, multi-FK disambiguation (`film.language_id` vs. `original_language_id`), self-joins (`employees.ReportsTo`), write-side FK exposure (`INSERT`/`UPDATE`/`DELETE`), and explicit zero-access relationship tracking.
   - Unparseable SQL routes to dead-letter records; non-FK join predicates route to `unresolved_relationships.json`.
   - Zero `df.toPandas()` or Pandas UDFs (avoids removed `distutils` path on Python 3.12).

## Known Limitations & Workaround Notes

- Captured logs represent **actual MySQL 8.4 logs of controlled synthetic workloads**, not real production enterprise traffic.
- `localfs-noperm.jar` skips POSIX `setPermission()` locally (single-user Windows dev only); data I/O and Parquet encoding remain unmodified Apache Spark/Parquet.
- `pyspark_worker_win.cmd` hardcodes `<REPO_ROOT>/` and writes tiny lifecycle markers to `runtime/logs/spark_worker_trace.log` without rotation; verified via `spark_regression_report.json` to preserve data integrity and propagate worker exceptions faithfully.
- Live RAM at execution time was `2.37–3.16 GB` available (below the preferred `4.0 GB`, above the `1.25 GB` safety floor); Spark ran safely with conservative `spark.driver.memory=1024m`.
- **Supported vs. Unsupported SQL Grammar:** Supported: single-statement MySQL `SELECT`, `INSERT`, `UPDATE`, `DELETE`, explicit `JOIN` (`INNER`/`LEFT`/`RIGHT`/`CROSS`), implicit `WHERE` equijoins, `GROUP BY`, `HAVING`, `ORDER BY`, `LIMIT`, CTEs, subqueries. Unsupported (routed to `unclassified` or `dead_letter`, never silently dropped): stored procedure `CALL`, multi-statement batches, DDL/admin statements, and malformed SQL.
- **Selectivity Caveat:** MySQL `EXPLAIN FORMAT=JSON` row-scan estimates on `tpch_sf01.lineitem` returned `1` on un-analyzed/stale histograms for `TPCH_R08`, `R10`, `R11`, `R12`, and `R13`; these are explicitly flagged `optimizer_estimate_reliable=false` in `artifacts/miner/selectivity_audit.json`.
- **Roadmap Alignment:** Workload-drift detection and migration break-even analysis belong to **Phase 9**. Primary base-paper (`10.46481/jnsps.2023.1089`) methodology verification remains `PENDING_PDF_VERIFICATION` before Phase 4 `B1` implementation.
