# System Architecture — Workload-Driven Embed/Reference Schema Design

**Status:** Active research implementation (Phases 0–7 accepted; Phase 8 `VERIFIED PASS — APPROVED REVISED SCOPE` under `PHASE8_PROTOCOL_V1_1_RESOURCE_SCOPED`; Phase 9 workload-drift re-decision pending).
**Base Paper:** Erraji, Maizate & Ouzzif (2023), `DOI: 10.46481/jnsps.2023.1089` (full 23-page PDF verified at `references/base_paper/original_paper.pdf`).
**Fixed Stack:** MySQL 8 (source) → Apache Spark (log mining) → MongoDB 8 (target).
**Runtime Provisioning:** Completed in Phase 1 (portable local stack on `D:`).

## 1. High-Level Pipeline

```text
[Sakila / Northwind / TPC-H]
            │
            ▼
  ┌───────────────────┐
  │  MySQL 8 (Source) │◄── Canonical SQL queries & workload logs*
  └─────────┬─────────┘    (*planned: generated from canonical templates
            │               and captured from MySQL; pending confirmation)
            ▼
  ┌───────────────────┐
  │ Spark Log Miner   │──► Canonical query templates &
  │ (local mode)      │    per-relationship workload profiles
  └─────────┬─────────┘
            ▼
  ┌───────────────────┐
  │ Multi-Objective   │──► Candidate embed/reference scores
  │ Cost Model        │    (read, write amp, duplication, storage)
  └─────────┬─────────┘
            ▼
  ┌───────────────────┐
  │ BSON 16 MB Filter │──► Document-growth projection & hard
  │ & Growth Guard    │    16 MB feasibility enforcement
  └─────────┬─────────┘
            ▼
  ┌───────────────────┐
  │ Schema Decisions  │──► B1, B2, B3, B4, B5 plans
  └─────────┬─────────┘
            ▼
  ┌───────────────────┐
  │ Migration Engine  │──► Timed ETL & index creation
  │ MySQL 8 -> Mongo8 │    into MongoDB 8
  └─────────┬─────────┘
            ▼
  ┌───────────────────┐
  │ MongoDB 8 (Target)│
  └─────────┬─────────┘
            │
            ▼
  ┌───────────────────┐     ┌──────────────────────────────┐
  │ Hand-Written MQL  │────►│ Differential Equivalence Gate│
  │ Evaluation Suite  │     │ (MySQL 8 SQL vs MongoDB 8)   │
  └─────────┬─────────┘     └──────────────────────────────┘
            │
            ▼
  ┌───────────────────┐
  │ Benchmark & Drift │──► Latency, storage, migration time,
  │ Re-Decision Engine│    drift detection & break-even analysis
  └───────────────────┘
```

## 2. Core Components

1. **Source Relational Layer (`MySQL 8`)**

   - Holds validated **Sakila**, **Northwind**, and **TPC-H** schemas and data.
   - Provides catalog metadata (tables, PK/FK constraints, row counts, column types, cardinality estimates).
   - Serves as the ground-truth execution engine for SQL equivalence checks and (pending confirmation) SQL query log capture.
2. **Spark-Based SQL Log Miner**

   - Runs Apache Spark in local mode to parse and aggregate captured MySQL 8 SQL logs.
   - Extracts canonical query templates (normalized literals, structural fingerprints, join edges, filter/sort/aggregation clauses).
   - Outputs per-relationship workload profiles: read count, write/update count, join co-access frequency, selectivity cues, and fan-out exposure.
3. **Baseline & Hybrid Schema Selector (`B1`–`B5`)**

   - Produces deterministic schema mapping specifications for:
     - **B1**: Integral/base-paper migration (faithful verified `TMSDRDND` rules; `PENDING_PDF_VERIFICATION`)
     - **B2**: Structure-driven mapping (documented, workload-independent FK-topology heuristic, distinct from `B1`)
     - **B3**: All-embedded (report infeasible cycles/BSON violations explicitly as `INFEASIBLE`; never silently substitute referencing)
     - **B4**: All-referenced (normalized 1-table → 1-collection)
     - **B5**: Proposed workload-driven hybrid
   - Only **B5** consumes mined workload profiles, the multi-objective cost model, and growth-aware BSON feasibility decisions together.
4. **Multi-Objective Cost Model**

   - Scores candidate embed vs. reference placements per relationship across:
     - Read cost (reduced joins/`$lookup` vs. single-document reads)
     - Write amplification (fan-out updates across duplicated embedded subdocuments)
     - Duplication factor
     - Estimated storage footprint
   - Uses explicit, configurable objective weights so sensitivity and ablation studies remain reproducible.
5. **BSON 16 MB Feasibility Filter & Document-Growth Projection**

   - Computes baseline and projected serialized BSON document sizes (using exact BSON sizing semantics rather than rough character counts).
   - Projects growth over a configurable horizon using cardinality/fan-out distributions (including upper-tail behavior).
   - Hard-rejects any candidate embedding that violates MongoDB's **16 MB (16,777,216 bytes)** limit (or configured safety margin) and emits a structured rejection log.
6. **Migration Engine (`MySQL 8` → `MongoDB 8`)**

   - Transforms relational rows according to each baseline's schema plan (`B1`–`B5`).
   - Bulk loads documents into MongoDB 8 and builds target indexes.
   - Records migration wall-clock time (extract, transform, load, index phases separately) and storage metrics.
7. **Differential SQL-vs-MQL Equivalence Gate**

   - Runs paired canonical **MySQL 8 SQL** queries and **hand-written MongoDB 8 MQL** queries.
   - Canonicalizes result sets (row/document ordering, float tolerance, `NULL`/missing field rules, type/date formatting).
   - Fails closed on any mismatch and records structured diffs.
8. **Workload-Drift & Break-Even Analyzer (Phase 9)**

   - Monitors workload profiles across sequential phases (e.g., Phase A → Phase B).
   - Detects drift exceeding defined thresholds and triggers re-decision via the cost model and BSON 16 MB filter.
   - Computes break-even migration point comparing one-time re-migration cost against projected per-operation/per-window savings.

## 3. Proposed Package Boundaries, Artifact Contracts & Test Structure

Proposed neutral Python package layout (not created yet):

```text
src/schema_mig/
  catalog/       # MySQL 8 metadata extraction & FK/cardinality profiling
  workloads/     # Seeded canonical templates, Phase A/B drift, MySQL log capture
  miner/         # PySpark local-mode + sqlglot AST canonicalization & parse audit
  cost_model/    # Phase 4/5 cost components, calibration loading & fitting template/edge loaders
  bson_feasibility/ # Phase 5 lossless relational->BSON representation, exact 16 MiB & 2x growth
  optimizer/     # Phase 5 template-level global objective (2.0.0), beam search, freeze manifest
  baselines/     # B1 (base paper), B2 (structure), B3 (all-embed), B4 (all-ref), B5 (hybrid)
  migrator/      # Batched MySQL 8 -> MongoDB 8 ETL + index builder + phase timers
  equivalence/   # Differential MySQL 8 SQL vs hand-written MongoDB 8 MQL verifier
  drift/         # Drift detector, re-decision trigger, break-even calculator
  benchmark/     # Warm-up/repeat harness, storage stats, stats/CIs/effect sizes, plots
  migration/     # Phase 6 staged MySQL 8 -> MongoDB 8 ETL, BSON spool, strict validators, uniform indexes, recovery & integrity verification (implemented)
  equivalence/   # Phase 7 differential MySQL 8 SQL vs hand-written MongoDB 8 MQL verifier (upcoming)
  benchmark/     # Phase 8 controlled warm-cache latency, storage, 3x migration, stats, CIs, ablations & 20 plots (implemented)
  drift/         # Phase 9 workload-drift detector, re-decision trigger, break-even calculator (upcoming)
tests/
  unit/          # Fast DB-free tests (AST, parse audit, cost monotonicity, BSON boundary, drift)
  integration/   # DB-backed tests (ETL reconciliation, SQL vs MQL equivalence, Spark round-trip)
queries/
  sql/           # Canonical MySQL 8 SQL templates
  mql/           # Hand-written MongoDB 8 MQL pipelines (no auto-generated MQL)
```

### Artifact Contracts (Planned Outputs on `D:`)

| Artifact                                                                 | Producer                           | Required Key Fields                                                                                                                                                                                                                                                                               |
| ------------------------------------------------------------------------ | ---------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `catalog.json`                                                         | `catalog/`                       | Tables, PK/FK/composite keys, types, null rates, fan-out (`min`/`p50`/`p95`/`p99`/`max`), dataset checksums                                                                                                                                                                             |
| `templates.parquet` / `dead_letter.parquet`                          | `miner/`                         | Template fingerprint, SQL pattern, statement type, frequency, parse audit (`raw = parsed + ignored + dead_letter`)                                                                                                                                                                              |
| `relationship_profiles.json`                                           | `miner/`                         | Per-FK read/write counts, join co-access, selectivity cues, provenance tag (`OBSERVED`/`SYNTHETIC`)                                                                                                                                                                                           |
| `cost_breakdown.json` / `feasibility_report.json`                    | `cost_model/` + `feasibility/` | Objective terms, explicit weights/assumptions, exact BSON bytes, projected bytes, `FEASIBLE`/`INFEASIBLE` status                                                                                                                                                                              |
| `migration_metrics.json`                                               | `migrator/`                      | Per-phase timings (`extract`, `transform`, `bulk_load`, `index_build`), row/doc counts, index bytes                                                                                                                                                                                       |
| `equivalence_report.json`                                              | `equivalence/`                   | Per-`(dataset, baseline, query)` `PASS`/`FAIL`, result equivalence percentage, diff diagnostics                                                                                                                                                                                             |
| `raw_latencies.csv` / `storage_summary.csv` / `stats_summary.json` | `benchmark/`                     | Raw warm-up & measured trials, cache policy, `general_log=OFF` flag, `p50`/`p95`/`p99`/IQR, CIs, effect sizes                                                                                                                                                                             |
| `drift_decision.json` / `experiment_log.md`                          | `drift/` + `benchmark/`        | Divergence metric, break-even ops/horizon, failed runs, negative results, threats to validity                                                                                                                                                                                                     |
| Artifact                                                                 | Producer                           | Required Key Fields                                                                                                                                                                                                                                                                               |
| ---                                                                      | ---                                | ---                                                                                                                                                                                                                                                                                               |
| `catalog.json`                                                         | `catalog/`                       | Tables, PK/FK/composite keys, types, null rates, fan-out (`min`/`p50`/`p95`/`p99`/`max`), dataset checksums                                                                                                                                                                             |
| `templates.parquet` / `dead_letter.parquet`                          | `miner/`                         | Template fingerprint, SQL pattern, statement type, frequency, parse audit (`raw = parsed + ignored + dead_letter`)                                                                                                                                                                              |
| `relationship_profiles.json`                                           | `miner/`                         | Per-FK read/write counts, join co-access, selectivity cues, provenance tag (`OBSERVED`/`SYNTHETIC`)                                                                                                                                                                                           |
| `cost_breakdown.json` / `feasibility_report.json`                    | `cost_model/` + `feasibility/` | Objective terms, explicit weights/assumptions, exact BSON bytes, projected bytes, `FEASIBLE`/`INFEASIBLE` status                                                                                                                                                                              |
| `migration_run_manifest.json` / `destination_integrity_report.json`  | `migration/`                     | Per-target `smig_*` DBs, stage timings, WiredTiger stats, 100% persisted reconstruction, `$bsonSize`, refs, dups (see [migration_engine.md](../docs/migration_engine.md), [target_database_registry.md](../docs/target_database_registry.md)) |
| `query_correspondence_registry.json` / `benchmark_eligibility_registry.json` | `verification/` + `queries/mql/` | Phase 7: 68 canonical templates + 4 supplemental probes, manual MQL hashes, RE%, held-out equivalence, and Phase 8 eligibility gate (see [query_equivalence.md](../docs/query_equivalence.md), [benchmark_eligibility.md](../docs/benchmark_eligibility.md)) |
| `raw_latencies.csv` / `storage_summary.csv` / `stats_summary.json` | `benchmark/`                     | Phase 8: Raw warm-up & measured trials, cache policy, `general_log=OFF` flag, `p50`/`p95`/`p99`/IQR, CIs, effect sizes, plus `external_interruption_report.json` (see [performance_results.md](../docs/performance_results.md)) |
| `drift_detection_results.json` / `breakeven_results.json` / `phase9_report.md` | `adaptive/`                      | Phase 9 (`N5`): Causal window divergence (`JSD`, `R/W`), `2.0.0` candidate eval, 3-rep empirical probes, committed-writes Mongo transition/rollback (`transition_engine.py`), break-even horizons, and live replay evaluation |

## 4. Environment & Runtime Boundary (Phase 1 Verified)

Historical read-only environment observations (do not treat older snapshots as current measurements):

- **Host:** Windows 11 Home (`10.0.22631`), CPU `i5-12450HX`, ~15.71 GB total RAM.
- **Snapshot `2026-12-27`:** Free RAM ~5.21 GB; `C:` ~45.80 GB free; `D:` ~54.88 GB free.
- **Snapshot `2026-12-28` (pre-provisioning):** Free RAM ~2.52–3.01 GB; `C:` ~51.96 GB free; `D:` ~54.88 GB free.
- **Snapshot `2026-12-28` (post-Phase 1, all DB services stopped):** Free RAM ~3.12–3.17 GB; `C:` ~51.77 GB free; `D:` ~47.77 GB free; active listeners on `3306`/`33060`/`27017`: `0`.
- **Verified isolated local runtimes (all on `D:`, zero global env/service changes):**
  - Python `3.12.11` venv at `.venv` (`requirements.lock` SHA-256 verified, 36 packages with hashes, `uv pip check` passed; PyMongo built-in `bson`).
  - Portable **Eclipse Temurin JDK `17.0.21.1+2`** at `runtime/jdk17` (session-scoped `JAVA_HOME`; host JDK 24 preserved).
  - **PySpark `3.5.8`** (`local[2]`, `1536m`, `127.0.0.1`, scratch on `data/spark_scratch`, pure-Java `runtime/hadoop_shim/localfs-noperm.jar`, worker launcher `scripts/environment/pyspark_worker_win.cmd`).
  - **MySQL `8.4.13` LTS** at `runtime/mysql8` (`127.0.0.1:3306`, `datadir` on `runtime/data/mysql`, `innodb_buffer_pool_size=256M`, `mysqlx=OFF`, `general_log=OFF` default; legacy `C:\ProgramData\MySQL` untouched).
  - **MongoDB `8.0.40`** at `runtime/mongodb8` + **`mongosh 2.14.4`** at `runtime/mongosh` (`127.0.0.1:27017`, `dbPath` on `runtime/data/mongo`, `wiredTigerCacheSizeGB=1`, `authorization=enabled`, verified `maxBsonObjectSize=16,777,216`).
- **WSL2 / Docker:** `Ubuntu` (WSL 2, `Stopped`, `ext4.vhdx` ~14.15 GB on `C:`), untouched; Docker not installed.
- **Details & evidence:** See `artifacts/environment/environment_manifest.json`, `download_integrity.json`, `smoke_test_results.json`, and `environment_report.md`.

## 5. Storage & Resource Principles

- Keep project files, datasets, scratch/shuffle directories, and database data files on **`D:`** where supported to avoid exhausting **`C:`**.
- Run heavy stages sequentially when RAM pressure is high (e.g., Spark mining separate from MongoDB 8 benchmarking).
- Disable MySQL 8 `general_log` during timed benchmark runs.
- No GitHub, remote repositories, pushes, PRs, or CI workflows.
