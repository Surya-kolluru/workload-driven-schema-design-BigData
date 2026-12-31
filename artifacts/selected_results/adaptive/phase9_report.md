# Phase 9 Minimum-Viable Adaptive Schema Re-Decision Report (N5)

**Project:** Workload-Driven Embed/Reference Schema Design  
**Scope Executed:** Minimum-viable end-to-end adaptive re-decision loop on `northwind` (`B5_write_heavy_fitting` -> `ADAPT_northwind_W02`) plus multi-dataset causal drift calibration/evaluation (`sakila`, `northwind`, `tpch_sf001`, `tpch_sf01`).  
**Verification Status:** Pending final `run_phase9_qa.py` check recorded in QA output; 149/149 unit and fail-closed live MySQL/Spark/MongoDB integration tests passed.

---

## 1. Live Drift Episode & Genuine MySQL Log Capture

- **Database:** `northwind_exp` (canonical `northwind` untouched; reset idempotently before execution).
- **Schedule:** `6` chronological windows of `40` operations (`240` operations total):
  - `W0–W1` (`split=drift_a`): `write_heavy` (`read_ratio=0.20`, synthetic mixed `NW_R*`/`NW_W*` workload).
  - `W2–W5` (`split=drift_c`): `analytical` (`read_ratio=1.00`, read-heavy analytical shift).
- **MySQL 8.4 General Log Capture:** Enabled solely for capture window (`2026-12-30T16:36:38Z`–`16:36:39Z`), capturing `247` lines (`67,052` bytes, SHA-256 `41ad15e7d3201c1ce191289b7c95dd551e4ef363ee4a3ec6514e8a4bd3234185`, `PASS_NO_SECRETS`, `240/240` executed OK, `general_log=OFF` verified afterward).

## 2. Apache Spark `local[2]` Window Profiling

- All `6` live windows (`40` ops/window) were parsed cleanly by `run_spark_mining_job` (Apache Spark `3.5.8` + SQLGlot) with **`0` dead letters**.
- Active relationships grew from `6/13` in `W0` to `7/13` in `W1–W5`; Spark per-window runtime ranged from `3.920 s` (`W3`) to `10.422 s` (`W0`, cold JVM warmup).

## 3. Causal Drift Detector Calibration, Leakage Guard & Test Suite

- **Detector Parameters (frozen from `DEV_CALIBRATION` before running `TEST_EVALUATION`):** `jsd_template_threshold = 0.14`, `rw_ratio_delta_threshold = 0.25`, `jsd_relationship_threshold = 0.12`, `persistence_windows = 2`, `cooldown_windows = 2`, `min_observations_per_window = 30`.
- **Temporal Leakage Verification:** `strict_causal_window_ordering=True`, `future_window_rejected_with_error=True` (`PASS`).
- **DEV Calibration (`3` Sakila episodes):** `TP=1, FP=3, FN=0` (`precision=0.25, recall=1.0, F1=0.40, mean_delay=0.0`).
- **Held-Out TEST Evaluation (`6` episodes across Northwind, Sakila, TPC-H SF 0.01/0.1):** `precision = 0.625`, `recall = 0.8333`, `F1 = 0.7143` (`FP=3, FN=1` with persistence `2`; threshold sensitivity `-20%` yielded `F1=0.6667`, `+20%` yielded `F1=0.7143`, persistence `1` yielded `F1=0.4706`, persistence `3` yielded `F1=0.50`).
- **Live Northwind Episode (`LIVE_northwind_episode`):** `W0` initialized baseline, `W1` flagged `PENDING_PERSISTENCE(1/2)` (`jsd_template=0.1897`), and **`W2` confirmed drift** (`jsd_template=0.8896`, `abs_rw_delta=0.8`, persistence `2/2`), suppressing `W3–W4` via cooldown.

## 4. Candidate Generation, Exact BSON/Growth & Production Cost Model

- Triggered at `W2`, the production beam-search optimizer (`2.0.0-template-accounting`) selected `ADAPT_northwind_W02` in `673.28 ms`:
  - **Analytical score improvement:** `0.405197 -> 0.381117` (`delta = -0.02408`).
  - **Schema changes (3/13 relationships):** `products -> categories` (`REFERENCE -> DUPLICATED_EMBEDDING`), `products -> suppliers` (`REFERENCE -> DUPLICATED_EMBEDDING`), and `territories -> region` (`DUPLICATED_EMBEDDING -> REFERENCE`).
  - **Distinct physical fingerprint:** verified (`0185e09d...` vs current `33176d6a...`); frozen `B5` plans untouched (`frozen_b5_modified=false`).
  - **Projected 2x Growth BSON Check:** `max_projected_bson_bytes = 12,411` bytes (`<= 16,777,216` bytes, `bson_feasible=true`, `growth_feasible=true`, `structural_coherent=true`).

## 5. Paired Bounded Probes, Physical Transition, Recovery & Break-Even Decision

- **3x Paired Empirical Probes (`ADAPT_PROBE_B01..B03`, `40` analytical ops + `8` warmup ops each, `0` failed ops):**
  - Current (`B5_write_heavy_fitting`) walls: `6538.37 ms`, `6413.27 ms`, `6155.13 ms` (median `6413.2734 ms`).
  - Candidate (`ADAPT_northwind_W02`) walls: `3982.51 ms`, `3735.85 ms`, `3860.00 ms` (median `3859.9991 ms`).
  - Paired savings: `2555.854 ms`, `2677.4236 ms`, `2295.1295 ms` -> `G_nom = 2555.854 ms/window`, `G_cons = 2295.1295 ms/window`.
- **Committed-Writes Offline Mongo-to-Mongo Transition (`TR_NW_COMMITTED_WRITES`, `3332` root docs including `24` live inserted orders/rows):**
  - `total_transition_s = 2.857 s` (`M = 2857.0 ms`), `cutover_s = 0.0012 s` (`1.2 ms` interruption), `max_doc_bson_bytes = 22,544` bytes, `committed_writes_preserved = true`, `logical_state_equivalent = true`, `reference_integrity_ok = true` (`PASS`).
- **Controlled Failure-Recovery Drill (`TR_NW_FAILURE_RECOVERY_DRILL`):** Corrupted staging target detected before cutover (`logical_state_equivalent=false`, `reference_integrity_ok=false`); staging rejected with `service_interruption_s = 0.0 s` and active DB preserved on `smig_exp_p9_mutated_src` (`ROLLED_BACK_SAFELY`).
- **Break-Even Analysis (`H = 20` planning horizon):**
  - Transition + switching probing overhead: `M = 2857.0 ms`, `O = 37606.7858 ms` (`M+O = 40463.79 ms`).
  - Break-even windows: `16` (nominal) and `18` (conservative) `<= H=20` -> **`SWITCH_APPROVED`** (`Net_H20_cons = +5,438.80 ms`, `Net_H50_cons = +74,292.69 ms`, `Net_H100_cons = +189,049.16 ms`; negative over short horizons `H=5, 10`).

## 6. Static vs. Adaptive Live Replay & Honest Overhead Accounting

- **6-Window Live Northwind Replay (`240` ops total):**
  - Query execution time alone: Static `30,459.40 ms` vs Adaptive `24,934.96 ms` (**`18.14%` lower cumulative query execution time**, switching at `W2`; identical `W1` `fails=2` on FK-restricted order deletes matching MySQL RESTRICT semantics, `final_logical_state_equivalent=true`).
  - **Full End-to-End Accounting (Honest Short-Horizon Tradeoff):** Adaptive end-to-end total including `0.48 ms` detection + `1,355.16 ms` optimization + `36,933.44 ms` 3-rep empirical dual-DB probing + `2,938.30 ms` offline transition equals **`66,162.34 ms`** vs Static **`30,459.40 ms`** over `6` windows, because `6` windows is below the conservative `18`-window break-even point.
- **Decision-Level Policy Ablation (`6` Test Episodes, `24` runs):** Reported explicitly as `DECISION_LEVEL_REPLAY_NOT_COUNTERFACTUAL_TIMING` in `decision_ablation_results.csv`; `DRIFT_ONLY_SWITCH` triggered `24` drift events across all episodes including `1` unnecessary switch on `TEST_tpch_sf01_transient`, whereas `FULL_ADAPTIVE` avoided spurious transient/stable switches (`0` unnecessary switches).

## 7. Verification Summary & Artifacts

- **Unit Suite:** `113 passed, 0 failed` (`13.33 s`).
- **Live Integration Suites (fail-closed, sequential):** `29 passed, 0 failed, 0 skipped` (`REQUIRE_MYSQL_INTEGRATION=1` + Spark check, `240.31 s`); `7 passed, 0 failed, 0 skipped` (`REQUIRE_MONGO_INTEGRATION=1`, `86.85 s`).
- **Adaptive Visualizations:** `6` PNG + `6` SVG charts in `artifacts/adaptive/plots/`.
