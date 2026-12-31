# Controlled Comparative Benchmarking Protocol (Phase 8)

Frozen specification in [benchmark.yaml](../configs/benchmark.yaml) and machine-readable fingerprint in **experimental_protocol.json** (`artifacts/benchmark/experimental_protocol.json`, generated on full local pipeline run) (`protocol_id = PHASE8_CONTROLLED_BENCHMARK_PROTOCOL_V1`).

## Experimental Design

- **Primary Held-Out Experiment (`primary_heldout`):**
  - Datasets: `northwind`, `sakila`, `tpch_sf001`, `tpch_sf01`
  - Strategies: `B1`, `B2`, `B4` (reusing identical `B2` deployment where verified), and predeclared `B5_read_heavy_fitting`
  - Design: `10` randomized complete blocks (`seed = 20260801`), `2` untimed warm-up passes, single-client sequential execution, complete cursor consumption.
- **Secondary Fitting Experiment — Amended under `PHASE8_PROTOCOL_V1_1_RESOURCE_SCOPED` (`secondary_bounded_exploratory`):**
  - Original V1 required `240` full-schedule MongoDB trials (`5` reps, `2` full warm-up passes) across `16` fitting workloads. Following interim runtime observations (`SAK_R13` ~`5.3–6.6 s/op` and TPC-H `SF 0.1` `{__sql_date__}` index-path mismatches), **the remaining secondary campaign was amended** (see **protocol_amendment.json** (`artifacts/benchmark/protocol_amendment.json`, generated on full local pipeline run) and archived V1 in `artifacts/benchmark/protocol_archive/`).
  - **Disclosure:** This amendment occurred **after** observing interim runtime and partial primary results; the amended study is **not** an unchanged preregistered full secondary campaign.
  - Revised rule: first `min(60, original_operation_count)` logical operations (`BOUNDED_FITTING_EXPLORATORY`), preserving original order, parameters, and op IDs (`16` workloads × `3` distinct deployments × `3` reps = **`144` distinct trials**, plus `48` reused `B4` entries).
  - Warm-up primer: deterministic sample of at most `12` eligible `SELECT` ops (`seed = 20260804`), strictly outside timed intervals.
  - Differential qualification: all `48/48` bounded `(workload, distinct strategy)` prefixes qualified against independent MySQL 8.4 references prior to timing (**secondary_correctness_gate.json** (`artifacts/benchmark/secondary_correctness_gate.json`, generated on full local pipeline run)).
  - Original `240`-trial full secondary MongoDB campaign is explicitly marked `SUPERSEDED_BY_RESOURCE_AMENDMENT`.
- **Separate Relational Reference (`MYSQL_RELATIONAL_REFERENCE`):**
  - MySQL `8.4.13` executing original SQL templates on isolated `*_exp` DBs (`general_log = OFF`, MongoDB stopped), `10` primary and `5` secondary repetitions. Clearly reported separately from `B1`–`B5`.
- **Migration Benchmarking (`migration_experiment`):**
  - `3` independent fresh staged BSON-spool repetitions per distinct primary comparison target (`12 × 3 = 36` fresh migrations), measuring extraction, encoding/spool, loading, indexing, and post-migration integrity verification sequentially.

## Controlled Warm-Cache & Snapshot Policy

Windows process restarts do not guarantee flushing the OS page cache. Phase 8 therefore uses **controlled warm-cache benchmarking** (`cold_cache_claimed = false`):
- Pure-read workloads execute `2` untimed full passes on the immutable restored snapshot.
- Mixed workloads capture an exact lossless `UndoJournal` during untimed dry-run qualification, restore exact pre-trial documents before every measured trial, execute `2` untimed `SELECT`-only cache primer passes (never mutating the measured starting snapshot), and then measure the complete ordered operation sequence with raw native PyMongo (`0` proxy overhead).
