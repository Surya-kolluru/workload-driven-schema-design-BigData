# Technical Architecture Report — Workload-Driven Embed/Reference Schema Design

## 1. Execution Constraints & Engine Governance
Because the host workstation provides `15.71 GB` total RAM (`~1.9–3.9 GB` available headroom) and dual NVMe drives (`C:` hosting Windows + WSL2 `ext4.vhdx`, `D:` hosting project data), the architecture enforces three structural invariants:

1. **Fixed Database Engines:** MySQL `8.4.13` LTS (`127.0.0.1:3306`) is immutable source; MongoDB `8.0.40` (`127.0.0.1:27017`) is immutable target. Never run PostgreSQL or SQLite as migration databases.
2. **Strictly Sequential Heavy Services (`scripts/environment/`):** `start-mysql.ps1`, `stop-mysql.ps1`, `start-mongodb.ps1`, `stop-mongodb.ps1`, and PySpark `local[2]` (`driver_memory=1536m` or `1024m`) never run concurrently, preventing out-of-memory swapping while bounding MySQL `innodb_buffer_pool_size=256M` and MongoDB `wiredTigerCacheSizeGB=1`.
3. **`D:` Data & Scratch Containment:** All runtime binaries (`runtime/jdk17`, `runtime/mysql8`, `runtime/mongodb8`, `runtime/mongosh`), virtual environment (`.venv`), datasets, Spark scratch (`data/spark_scratch` + `localfs-noperm.jar`), and Stage A `.bsonbatch` spools reside on `<REPO_ROOT>/`, halting cleanly if free space drops below `10 GB`.

## 2. Five Visual Architecture Blueprints

![End-to-End Workload-Driven Schema Design Architecture](../figures/arch_01_system_overview.png)

![Apache Spark Workload Mining and NNLS Calibration Pipeline](../figures/arch_02_spark_cost_pipeline.png)

![Template-Level Multi-Objective Beam Search and Exact BSON 16 MiB Filter](../figures/arch_03_optimizer_bson_gate.png)

![Sequential Staged Migration and Differential Equivalence Gate](../figures/arch_04_migration_equivalence_gate.png)

![Causal Workload Drift Detection and Break-Even State Machine](../figures/arch_05_adaptive_loop.png)

## 3. Package Inventory & Responsibility Boundaries (`118` Modules Across `13` Packages)

| Package (`src/schema_mig/`) | Module Count | Key Python Modules & Responsibilities |
| --- | ---: | --- |
| `datasets/` | 6 | `db.py`, `integrity.py`, `loader.py`, `northwind_convert.py`, `validator.py` — Canonical Sakila/Northwind/TPC-H import, SQLite-free Northwind DDL/DML porting, $O(1)$-RAM commutative SHA-256 verification. |
| `catalog/` | 3 | `extractor.py`, `profiler.py` — `information_schema` extraction of PKs, composite keys, self-refs, nullability, and observed table fan-out quantiles. |
| `workloads/` | 7 | `templates.py`, `generator.py`, `capture.py`, `executor.py`, `snapshot.py`, `models.py` — `68` seeded templates, `general_log` guarded context capture (`OFF` post-run), read/write isolation. |
| `miner/` | 9 | `log_reader.py`, `sql_parser.py`, `canonicalizer.py`, `relationship_mapper.py`, `spark_pipeline.py`, `profiler.py`, `validator.py`, `models.py` — SQLGlot AST parsing, SHA-256 template fingerprinting, PySpark RDD/DataFrame profiling (`0` dead letters). |
| `schema/` | 4 | `models.py`, `graph.py`, `validator.py` — Shared `SchemaMappingPlan`, `CollectionSpec`, `RelationshipMappingRecord` contracts across `B1–B5`. |
| `baselines/` | 7 | `registry.py`, `base.py`, `integral.py` (`B1` reconstruction), `structure_driven.py` (`B2`), `all_embedded.py` (`B3` cycle/ownership check), `all_referenced.py` (`B4`). |
| `cost/` | 5 | `components.py`, `features.py`, `models.py`, `objective.py` — Calibrated `nnls` latency/duplication/storage predictors and dimensionless convex normalization. |
| `bson_feasibility/` | 10 | `type_mapping.py`, `identity.py`, `document_builder.py`, `size_calculator.py`, `growth.py`, `constraints.py`, `lineage.py`, `validator.py`, `models.py` — Lossless `19`-type BSON encoding (`CodecOptions(tz_aware=True, tzinfo=UTC)`), `16,777,216`-byte limit & `child_2x` projection. |
| `optimizer/` | 9 | `global_objective.py` (`2.0.0-template-accounting`), `search.py` (beam `B=16`), `candidates.py` (coherence check), `access_paths.py`, `repair.py`, `uncertainty.py`, `validator.py`, `models.py`. |
| `migration/` | 16 | `bson_spool.py`, `source_reader.py`, `bulk_loader.py`, `schema_validation.py`, `index_manager.py`, `consistency.py`, `integrity_verifier.py`, `recovery.py`, `checkpoint.py`, `target_provisioner.py`, `plan_loader.py`, `semantic_constraints.py`, `orchestrator.py`, `metrics.py`, `models.py`. |
| `verification/` | 15 | `query_registry.py`, `parameter_cases.py`, `canonicalizer.py`, `comparator.py`, `differential_runner.py`, `mutation_verifier.py`, `sql_executor.py`, `mongo_executor.py`, `snapshot_guard.py`, `adversarial_fixtures.py`, `correctness_gate.py`, `mismatch_diagnostics.py`, `metrics.py`, `models.py`. |
| `benchmark/` | 19 | `protocol.py`, `trial_scheduler.py`, `cache_policy.py`, `workload_runner.py`, `statistical_analysis.py`, `effect_sizes.py`, `ablation.py`, `prediction_validation.py`, `migration_benchmark.py`, `storage.py`, `resource_monitor.py`, `snapshot_manager.py`, `reporting.py`, `validator.py`, `models.py`. |
| `adaptive/` | 7 | `models.py`, `drift_detector.py`, `candidate_evaluator.py`, `transition_engine.py`, `breakeven.py`, `replay_eval.py` — Phase 9 (`N5`) causal detector, offline MongoDB transition, recovery & break-even engine. |

Plus `queries/mql/{sakila,northwind,tpch}/{reads.py,writes.py}` containing strictly hand-written MongoDB 8 aggregation pipelines and multi-collection consistency write handlers (`__init__.py` dispatches by `SchemaMappingPlan`).

## 4. Security, Privilege Isolation & Data Integrity Contracts

1. **MySQL Privilege Boundaries:** Extraction and schema inspection execute exclusively under least-privilege `catalog_ro` (`SELECT, SHOW VIEW` on project databases only); live workloads mutate only `*_exp` copies via `workload_rw`, preserving canonical SHA-256 table multisets.
2. **MongoDB Ownership & Scoped Writers:** `target_provisioner.py` stamps every created database (`smig_*`) with an `_smig_ownership` document carrying `physical_fingerprint`, `snapshot_fingerprint`, and completion state. Scoped `mig_writer` is denied `serverStatus`, `admin.system.users`, and non-project DB prefixes (`drop_owned_target_safely()` refuses any DB lacking ownership verification).
3. **Lossless `19`-Type BSON Encoding (`type_mapping.py`):** Maps SQL `DECIMAL` -> `Decimal128` (pinned scales `4` Northwind, `2` Sakila/TPC-H), `DATE` -> `{__sql_date__: 'YYYY-MM-DD'}`, `DATETIME`/`TIMESTAMP` -> UTC `BSON Date`, `BLOB`/`BINARY` -> `bson.Binary`, `GEOMETRY` -> `{wkb, srid}`, and explicit nullable foreign-key descriptors `__ref_<fk> = {'t': parent_table, 'pk': val}`.
4. **Strict `$jsonSchema` Validators (`schema_validation.py`):** Provisioned on every migrated collection (`validationLevel='strict'`, `validationAction='error'`) checking `_id` structure, scalar `bsonType`, required non-nullable fields, `__ref_*` descriptors, `BIDIRECTIONAL_REFERENCE_ARRAY`, and nested child object arrays.
5. **Uniform Cross-Baseline Index Policy (`UNIFORM_STRUCTURAL_AND_FK_POLICY_V1`):** `index_manager.py` provisions deterministic PK, single-column FK, `__ref_*`, and embedded subdoc `_id` indexes across all feasible baselines (`B1`, `B2`, `B4`, `B5`) without cherry-picking query-specific secondary indexes for `B5` alone.
6. **Staged Sequential `.bsonbatch` Spool Protocol (`bson_spool.py`, `checkpoint.py`):** Stage A streams batches (`max_docs=500`, `max_bytes=8 MiB`) written atomically via `.tmp_` rename + SHA-256 `.meta.json` sidecar on `D:`. Stage B verifies spool SHA-256s before `insert_many(ordered=True)` and asserts `sum($bsonSize) == exact_bson_bytes_spooled` (`2,506,497,154 B`, `0` delta).

## 5. Appendix: Mermaid Architectural Specifications (Markdown Native)
```mermaid
flowchart LR
  MySQL["MySQL 8.4 LTS (catalog_ro / workload_rw)"] -->|general_log| Miner["PySpark 3.5.8 + SQLGlot (N1)"]
  Miner --> Opt["Beam Optimizer 2.0.0 (N2)"]
  Opt --> BSON["Exact BSON 16 MiB + 2x Growth Gate (N3)"]
  BSON -->|Frozen B1-B5| Mig["Stage A Spool -> Stage B MongoDB 8.0.40"]
  Mig <-->|Manual MQL Gate N4| MQL["queries/mql/ (100% RE / 6,175 cases)"]
  Miner -->|Window Stream| Adapt["Causal Drift + Transition + Break-Even (N5)"]
  Adapt --> Mig
```

