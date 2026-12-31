# Document Growth Projection Model — Phase 5 (N3)

Implemented in `src/schema_mig/bson_feasibility/growth.py` with pre-registered policy in `configs/bson_feasibility.yaml`.

## Distinction of Evidence Provenance

- **`OBSERVED_CURRENT`:** Exact `bson.BSON.encode` measurements across 100% of current canonical rows.
- **`SYNTHETIC_SCENARIO`:** Analytical lower/upper bounds under synthetic growth factors (`1.25×`, `1.5×`, `2.0×`, `5.0×`, payload `+25%`/`+50%`, combined nested `2.0×`).
- **Workload-repetition counts:** Derived from controlled fitting DML net inserts (never interpreted as real daily/monthly/yearly calendar growth rates).

## Exact Array-Index Key Overhead

BSON encodes array elements as string keys `'0'`, `'1'`, `'10'`, ... plus type byte and NUL terminator (`digits + 2` bytes per element). `_array_index_key_overhead_bytes()` computes this overhead exactly across digit boundaries.

## Pre-Registered Policy

- Hard limit: `16,777,216` bytes (`CURRENT_EXACT_INFEASIBLE` if exceeded).
- Advisory safety threshold: `80%` (`13,421,772` bytes — assumption, not MongoDB limit).
- Primary enforced scenario for final `B5` selection: **`2.0×` child growth**.
- Diagnostic stress scenario: **`5.0×` child growth**.

## Multi-Edge Embedded Filtering & QA Correction

`project_multi_edge_collection_growth()` strictly filters to relationships **actually embedded** in the target collection (`EMBED_ONE`, `EMBED_MANY`, `DUPLICATED_EMBEDDING`) and only sums net committed inserts across those embedded edges; when net inserts `<= 0`, `reps_to_advisory_threshold` and `reps_to_hard_limit` remain `null` (unavailable).

- **Fixed defect:** The initial runner used `incoming[0]` on `northwind/B1.employees` (`employees -> employees`, a `REFERENCE` edge containing a `22,051 B` `Photo` BLOB), erroneously inflating `child_5x` to `13,963,670 B`. On the actual largest document (`employees(int:4)`, `77,174 B`, `156` embedded `orders[]`), concrete `5×` synthesis (`780` orders) measures **`296,638 B`** (`GROWTH_SCENARIO_FEASIBLE`; `growth_arithmetic_audit.json`).
- **Remaining genuine baseline risk (`1 / 256` baseline scenarios):** `sakila/B1.staff` at `child_5x` (`2,794,007 B` current → est. `13,473,455 B`, upper `17,596,413 B > 16,777,216 B`; `reps_to_advisory=666`, `reps_to_hard_limit=876`).
- **Final `B5` primary `2.0×` verification (**b5_growth_verification.json** (`artifacts/feasibility/b5_growth_verification.json`, generated on full local pipeline run)):** All `16 / 16` final `v2_template` `B5` plans pass primary `child_2x` growth (`GROWTH_SCENARIO_FEASIBLE`, max `2×` upper bound `3,255,296 B` on `sakila`, well below `13,421,772 B` advisory and `16,777,216 B` hard limit).
