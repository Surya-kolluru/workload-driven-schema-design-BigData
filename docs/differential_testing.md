# Differential SQL vs. MQL Verification Architecture (Phase 7)

Implements **Contribution N4** in [src/schema_mig/verification/](../src/schema_mig/verification/__init__.py) and [scripts/verification/](../scripts/verification/run_all_verifications.py).

## Sequential Resource-Safe Two-Stage Execution

Because host RAM is ~15.71 GB total and Phase 1–6 rules forbid concurrent heavy database servers, Phase 7 runs strictly sequentially:

1. **Stage A (MySQL `8.4.13` ON, MongoDB OFF, Spark OFF):**
   - Captures canonical dataset pre/post snapshots via `capture_mysql_canonical_snapshots()` (`catalog_ro`, `general_log = OFF`, exact Phase 6 `overall_multiset_sha256` match).
   - Executes all read parameter cases across `sakila`, `northwind`, `tpch_sf001`, and `tpch_sf01`, persisting typed JSON-gzip outputs (`__sql_date__`, `__sql_decimal__`, `__sql_datetime__`, `__sql_bytes__`) to `<REPO_ROOT>/runtime\tmp\verification_cache\read_refs\`.
   - Clones isolated MySQL experimental scratch DBs (`*_exp`) via `reset_experimental_mysql_db()` to capture write/mixed sequences (`SAK_W01–W08`, `NW_W01–W08`, `TPCH_W01–W08`), post-mutation full-table canonical SHA-256 digests, and held-out SQL schedule executions.
   - Verifies canonical MySQL snapshot immutability before stopping `mysqld`.

2. **Stage B (MongoDB `8.0.40` ON, MySQL OFF, Spark OFF):**
   - Re-verifies target ownership (`_smig_ownership`), Phase 5/6 frozen plan SHA-256 digests, and all 20 deployed MongoDB targets (`sakila`, `northwind`, `tpch_sf001`, `tpch_sf01` × eligible strategies).
   - Evaluates the read matrix against immutable deployed `smig_*` DBs, cloning isolated `smig_exp_*` scratch DBs only for write sequences, recovery crash/resume verification, and held-out replay schedules.
   - Re-verifies persisted target integrity on all 20 `smig_*` databases before stopping `mongod`.

## Four Comparator Ordering & Streaming Modes

Implemented in [comparator.py](../src/schema_mig/verification/comparator.py):

- `UNORDERED_MULTISET`: Exact multiset equality (including duplicate multiplicity); switches automatically to disk-backed SQLite streaming hash buckets (`_compare_large_multiset_sqlite`) above `25,000` rows to keep Python RAM bounded.
- `ORDERED`: Index-by-index strict sequence comparison (`ORDER BY` with deterministic tie-breakers).
- `ORDERED_TIE_TOLERANT_LIMIT`: Enforces exact sort-key ordering while validating that `LIMIT N` tie-boundary rows match MySQL's boundary tie pool without mutating the canonical SQL template (`SAK_R14`).
- `SCALAR_SINGLE_ROW`: Enforces SQL's empty-input scalar aggregate single-row invariant (`[{revenue: NULL}]`) so an empty MongoDB `$group` (`[]`) is flagged as `AGGREGATE_MISMATCH` (`TPCH_R12`).

## 26 Adversarial Comparator & Guard Fixtures

[adversarial_fixtures.py](../src/schema_mig/verification/adversarial_fixtures.py) injects 26 known faults (`FIELD_VALUE_MISMATCH`, `DUPLICATE_MULTIPLICITY_MISMATCH`, `NULL_SEMANTICS_MISMATCH`, `AGGREGATE_MISMATCH`, empty-join loss, decimal drift `0.0001`, float tolerance boundary, sub-ms timestamp drift, trailing whitespace/case squashing, tie violation, stale duplicated copy, partial write state, tampered frozen-plan SHA-256, and snapshot mismatch) verifying 100% detection (`26 / 26`).
