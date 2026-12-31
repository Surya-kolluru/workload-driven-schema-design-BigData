# Phase 8 Benchmark Eligibility Gate & Common Workload Manifest (Phase 7)

Implemented in [correctness_gate.py](../src/schema_mig/verification/correctness_gate.py) and emitted to **benchmark_eligibility_registry.json** (`artifacts/verification/benchmark_eligibility_registry.json`, generated on full local pipeline run) and **benchmark_common_workload_manifest.json** (`artifacts/verification/benchmark_common_workload_manifest.json`, generated on full local pipeline run).

## Fail-Closed Gating Rule

Per workspace rules and **Contribution N4**, **no latency, storage-performance, or workload comparison claim is permitted in Phase 8 for any `(dataset, logical_id, template_id)` tuple that fails Phase 7 equivalence**. Every entry must simultaneously satisfy:

1. Structural feasibility (`INFEASIBLE_EXCLUDED` plans under `B3` are permanently `benchmark_eligible = False`, `read_equivalence_status = NOT_APPLICABLE_INFEASIBLE`).
2. `100%` `EQUIVALENT` status across all executed read cases and/or isolated write/held-out sequences for that `(logical_id, template_id)`.
3. Verified canonical MySQL snapshot immutability (`canonical_snapshot_verification.json` `status = PASS`) and verified persisted target integrity (`target_preflight_report.json` & `target_integrity_verification.json` `status = PASS`).
4. Explicit supported deterministic semantics (`UNSUPPORTED` semantic probes such as `SUP_NW_COLLATION` are blocked from latency claims).

## Phase 8 Comparable Workload Summary

Across all **752** evaluated `(dataset, logical_id, template_id)` registry tuples:
- **`651`** entries are `benchmark_eligible = True` (`100%` of eligible non-`B3` workload tuples).
- **`94`** `B3` entries are `benchmark_eligible = False` (`NOT_APPLICABLE_INFEASIBLE`).
- Remaining `7` blocked entries correspond to supplemental collation probe tuples (`SUP_NW_COLLATION`, `UNSUPPORTED`).

### Common Predeclared Held-Out Comparable Workloads (`complete_workload_ready = true` on all 4 Datasets)

| Dataset | Comparable Deployed Plans | Excluded Infeasible Plan | Eligible Common Workload Templates |
|---|---|---|---|
| `northwind` | `northwind/B1`, `northwind/B2`, `northwind/B4`, `northwind/B5_read_heavy_fitting` | `northwind/B3` | `22 / 22` (`NW_R01`–`NW_R14`, `NW_W01`–`NW_W08`) |
| `sakila` | `sakila/B1`, `sakila/B2`, `sakila/B4`, `sakila/B5_read_heavy_fitting` | `sakila/B3` | `24 / 24` (`SAK_R01`–`SAK_R16`, `SAK_W01`–`SAK_W08`) |
| `tpch_sf001` | `tpch_sf001/B1`, `tpch_sf001/B2`, `tpch_sf001/B4`, `tpch_sf001/B5_read_heavy_fitting` | `tpch_sf001/B3` | `22 / 22` (`TPCH_R01`–`TPCH_R14`, `TPCH_W01`–`TPCH_W08`) |
| `tpch_sf01` | `tpch_sf01/B1`, `tpch_sf01/B2`, `tpch_sf01/B4`, `tpch_sf01/B5_read_heavy_fitting` | `tpch_sf01/B3` | `22 / 22` (`TPCH_R01`–`TPCH_R14`, `TPCH_W01`–`TPCH_W08`) |

## Phase 8 Runtime Deployment Equivalence Finding

Independent canonical set-hash comparison of `index_manifest.json` (`{name, key, unique, sparse}` per collection) and `schema_validator_manifest.json` confirmed that **`B2` and `B4` are runtime-equivalent across all 4 canonical datasets** (`northwind`, `sakila`, `tpch_sf001`, `tpch_sf01`), yielding **`18` distinct runtime-equivalent deployments** out of `20` provisioned databases (`artifacts/benchmark/deployment_equivalence_manifest.json`). Reused `B4` observations are explicitly flagged and excluded from independent statistical hypothesis tests.
