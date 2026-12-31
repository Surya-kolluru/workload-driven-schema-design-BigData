# Query Equivalence Summary & Contribution N4 Results (Phase 7)

Implements **Contribution N4** across all **68** original canonical SQL templates (`sakila`: 16R/8W, `northwind`: 14R/8W, `tpch`: 14R/8W) plus **4** supplemental semantic probes (`SUP_SAK_GEOM`, `SUP_SAK_EMPTY_AGG`, `SUP_NW_BLOB_ASSOC`, `SUP_NW_COLLATION`) using **exclusively hand-written MQL** ([queries/mql/](../queries/mql/__init__.py)).

## Verification Coverage & Result Equivalence (Unclipped)

All eligible combinations across the **20 deployed MongoDB targets** (comprising 18 distinct physical document layouts and 20 distinct index-level deployment targets; all 4 `B3` all-embedded targets excluded explicitly as structurally `INFEASIBLE_EXCLUDED`) were verified sequentially (`MySQL 8.4.13` -> D: Stage A cache -> `MongoDB 8.0.40`):

| Evaluation Scope | Planned Eligible Cases | Executed Cases | Equivalent Cases | Infeasible Excluded (`B3`) | Open Mismatches | Coverage (%) | Result Equivalence (%) |
|---|---:|---:|---:|---:|---:|---:|---:|
| Read Matrix (Canonical + Edge + Fitting Samples) | 1,505 | 1,505 | 1,505 | 215 | 0 | 100.0 | 100.0 |
| Write Sequences (`*_W01`–`*_W08` + Isolation/FK/Cascade) | 350 | 350 | 350 | 0 | 0 | 100.0 | 100.0 |
| Held-Out Read-Heavy Replay Schedules (`*_read_heavy_heldout`) | 4,320 | 4,320 | 4,320 | 0 | 0 | 100.0 | 100.0 |
| **Combined Workload Scope** | **6,175** | **6,175** | **6,175** | **215** | **0** | **100.0** | **100.0** |

## Strategy-Level & Dataset-Level Summaries

- **By Strategy** ([strategy_equivalence_summary.csv](../artifacts/selected_results/verification/strategy_equivalence_summary.csv)):
  - `B1`: `1,345 / 1,345` (`100.0%` coverage, `100.0%` RE)
  - `B2`: `1,345 / 1,345` (`100.0%` coverage, `100.0%` RE)
  - `B3`: `0 / 0` eligible (`215` `infeasible_excluded_cases`, `0.0%` coverage, `0.0%` RE)
  - `B4`: `1,345 / 1,345` (`100.0%` coverage, `100.0%` RE)
  - `B5` (across all 16 workload-specific/fitting contexts): `2,140 / 2,140` (`100.0%` coverage, `100.0%` RE)
- **By Dataset** ([dataset_equivalence_summary.csv](../artifacts/selected_results/verification/dataset_equivalence_summary.csv)):
  - `northwind`: `1,620 / 1,620` (`46` `B3` infeasible excluded, `100.0%`)
  - `sakila`: `1,711 / 1,711` (`60` `B3` infeasible excluded, `100.0%`)
  - `tpch_sf001`: `1,662 / 1,662` (`53` `B3` infeasible excluded, `100.0%`)
  - `tpch_sf01`: `1,182 / 1,182` (`56` `B3` infeasible excluded, `100.0%`)

## Post-Mutation Database State, Recovery & Adversarial Detection

- **Full Post-Mutation State Parity** (**mutation_state_verification.json** (`artifacts/verification/mutation_state_verification.json`, generated on full local pipeline run)): All **20** write-sequence experimental targets and all **16** held-out post-replay database states achieved **0** mismatched tables across every reconstructed base table (`all_passed = true`).
- **Interrupted Multi-Document Recovery** (**mutation_recovery_report.json** (`artifacts/verification/mutation_recovery_report.json`, generated on full local pipeline run)): Confirmed temporary mid-write asymmetry on standalone MongoDB followed by idempotent restoration to exact source parity (`status = PASS`).
- **Adversarial Comparator Fixtures**: `26 / 26` injected defect fixtures detected (`100%`).
- **Initial Defect Transparency** (**initial_mismatch_snapshot.json** (`artifacts/verification/initial_mismatch_snapshot.json`, generated on full local pipeline run), **failure_correction_log.json** (`artifacts/verification/failure_correction_log.json`, generated on full local pipeline run)): `571` initial workload mismatches across 8 root causes (`FIX-01`–`FIX-08`) plus `7` intentional `SUP_NW_COLLATION` `UNSUPPORTED` semantic probes were honestly logged prior to repair and resolved cleanly (`0` remaining open workload mismatches).
