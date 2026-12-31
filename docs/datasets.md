# Datasets & Workload Specification — Workload-Driven Embed/Reference Schema Design

**Status:** Planning specification (documentation only; no implementation started).  
**Source Engine:** MySQL 8 (fixed).  
**Target Engine:** MongoDB 8 (fixed).

## 1. Fixed Datasets

| Dataset | Domain / Profile | Primary Schema Characteristics | Role in Research |
|---|---|---|---|
| **Sakila** | Video rental store (OLTP) | Moderate relational graph (~16 tables) with 1:N (`customer`→`rental`→`payment`) and M:N (`film`↔`actor`, `film`↔`category`) relationships. | Fast end-to-end equivalence testing; tests M:N embed vs. reference and update amplification on shared entities (e.g., `film`, `actor`, `address`). |
| **Northwind** | Small business orders (OLTP) | Classic order-management schema (~11–14 tables) with composite keys (`order_details`), self-referencing `employees`, `NULL` values, and price snapshots. | Unit/edge-case validation for `NULL`/missing field handling, composite keys, self-references, and historical vs. referenced attribute duplication. |
| **TPC-H** | Decision support / analytics (OLAP) | 8-table star/snowflake-like benchmark (`lineitem`, `orders`, `partsupp`, `customer`, `part`, `supplier`, `nation`, `region`) with strong skew and large fan-out. | Primary scalability, storage, latency, migration-time, and document-growth stress benchmark. |

### 1.1 TPC-H Scale Factor(s) — **LOADED (NON-OFFICIAL SCALED RESEARCH)**

- **`tpch_sf001` (`SF=0.01`, development):** `86,805` exact rows (`43.23 MB` on disk in MySQL 8.4.13).
- **`tpch_sf01` (`SF=0.1`, primary controlled experiments):** `866,602` exact rows (`225.53 MB` on disk in MySQL 8.4.13).
- **Offline generator:** Isolated `runtime\tpch_gen_venv` (`duckdb==2.0.1`, `tpch v2.0.1 core`); DuckDB is never used as a query engine or result oracle.
- **Note:** Scaled-down TPC-H-derived datasets for research experiments — not official TPC benchmark metrics.
- See [data_dictionary.md](../docs/data_dictionary.md) and `artifacts/datasets/` for exact SHA-256 hashes, row counts, catalogs, and fan-out profiles.

## 2. Workload Logs & Provenance (Confirmation Required Before Implementation)

- **Planned approach:** Generate reproducible SQL workloads from **canonical query templates** covering each dataset (OLTP point/range reads, multi-table joins, aggregations, and write/update mixes), and **capture the executed SQL logs from MySQL 8** for ingestion into Spark.
- **Status:** **Requires explicit user confirmation before implementation.**
- **Provenance separation:** Every dataset/workload artifact must tag:
  - `OBSERVED`: Query statistics actually mined by Spark from captured MySQL 8 logs or measured DB outputs.
  - `SYNTHETIC`: Seeded canonical template mixes, arrival schedules, and Phase A → Phase B drift transitions.
  - `ASSUMPTION`: Growth rates, horizons, safety margins, and cost-model weights.
- **Capture vs. timing isolation:** Enable MySQL 8 `general_log` (FILE on `D:`) **only** during log-capture runs; keep it **OFF** during timed latency benchmarks.
- Workload suites should support at least two phases (Phase A and Phase B) for each target drift experiment to evaluate workload-drift-triggered re-decision and migration break-even analysis.

## 3. Hand-Written MQL Evaluation Queries

- Every canonical SQL query evaluated in the differential equivalence gate and latency benchmarks will be paired with a **hand-written MQL** query/aggregation pipeline for MongoDB 8.
- Auto-generated MQL is explicitly **out of scope**.
- Each dataset/baseline mapping must document equivalent semantics for:
  - Sorting / tie-breaking and multiset equality
  - Floating-point comparison tolerance
  - `NULL` vs. missing fields
  - Date/time and decimal precision normalization

## 4. Planned Validation Checks (For Task 3)

Once **MySQL 8** is provisioned in Task 2 and datasets are loaded in Task 3, validate each dataset with:

1. **Checksum & version verification**: Record source archive/dump version, origin, and SHA-256 hashes for local reproducibility.
2. **Schema & row-count check**: Verify expected table lists and exact row counts after import into MySQL 8.
3. **Integrity check**: Confirm primary key uniqueness and zero orphaned foreign keys.
4. **Distribution & cardinality profile**: Record per-relationship fan-out statistics (mean, median, `p95`, `p99`, max) and row byte sizes as inputs to document-growth projection.
5. **BSON 16 MiB (`16,777,216`-byte) stress fixture**: Define a reproducible growth scenario (pending scale/horizon approval) to deterministically verify that the feasibility filter rejects unsafe embeds.
