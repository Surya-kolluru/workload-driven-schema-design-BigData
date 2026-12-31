# Phase 6 MySQL-to-MongoDB Migration Engine (`schema_mig.migration`)

## Architecture & Execution Mode

Because host memory is `~15.71 GB` total (`~2.4–2.7 GB` available during execution), Phase 6 runs under **`STAGED_BSON_SPOOL_SEQUENTIAL`** (`configs/migration.yaml`), keeping Apache Spark stopped and never running MySQL `8.4.13` and MongoDB `8.0.40` simultaneously:

1. **Stage A (MySQL `8.4.13` ON, MongoDB OFF):**
   - Verifies read-only `catalog_ro` grants (`SELECT, SHOW VIEW` only) and `general_log = OFF`.
   - Verifies pre-extraction canonical multiset SHA-256 checksums across `sakila`, `northwind`, `tpch_sf001`, and `tpch_sf01`.
   - Extracts independent per-table typed canonical row digests into `runtime/tmp/source_digests/<dataset>.sqlite`.
   - Streams consistent-snapshot (`REPEATABLE READ`) relational rows via the **shared Phase 5 document builder** (`stream_collection_documents()`) into atomic length-prefixed `.bsonbatch` + SHA-256 `.meta.json` spool files on `<REPO_ROOT>/runtime\tmp\bson_spool\` (`max_docs_per_batch=500`, `max_bytes_per_batch=8 MiB`, `hard_bson_limit=16,777,216 B`, `max_depth=100`).
   - Re-checks post-extraction canonical multiset SHA-256 before gracefully stopping MySQL.
2. **Stage B (MongoDB `8.0.40` ON, MySQL OFF):**
   - Connects strictly via least-privilege `mig_writer` scoped to project-owned `smig_*` targets (`admin` and unrelated DBs blocked).
   - Verifies `_smig_ownership`, provisions collections with strict `$jsonSchema` validators (`validationLevel="strict"`, `validationAction="error"`), bulk-loads verified spool batches (`insert_many`, acknowledged write concern, ordered batches), provisions uniform cross-strategy indexes (`UNIFORM_STRUCTURAL_AND_FK_POLICY_V1`), and runs 100% persisted destination integrity verification (`verify_persisted_target_integrity()`).
   - Cleans temporary target spool batches only after full integrity verification passes (`>= 10 GB` free disk guardrail enforced).

## Frozen Plan Loader & Scope Guards

- Baselines `B1`/`B2`/`B4` verified against catalogs, `validate_schema_plan()`, and Phase 5 `baseline_feasibility_summary.csv`.
- Strict `B3` plans are explicitly rejected (`INFEASIBLE_PLAN_REJECTED`) and never silently rewritten as referencing.
- `B5` plans are loaded exclusively from [frozen_schema_manifest.json](../artifacts/selected_results/optimizer/frozen_schema_manifest.json) checking plan SHA-256, snapshot SHA-256, physical fingerprint, `type_mapping.py` SHA-256, `document_builder.py` SHA-256, codec, `2.0.0-template-accounting` objective version, exact BSON feasibility, and primary `2.0×` growth status.
- Timing definitions separate high-resolution monotonic stage components (`source_verification_s`, `plan_verification_s`, `target_provisioning_s`, `source_extraction_and_transform_s`, `bson_encoding_and_spool_write_s`, `spool_read_and_validation_s`, `bulk_insertion_s`, `index_creation_s`, `post_migration_verification_s`) from non-overlapping `wall_clock_total_s`. Phase 7 executes differential SQL/MQL equivalence (`schema_mig.verification` + `queries/mql/`) across all 20 targets before gating Phase 8 query/migration benchmarking.
