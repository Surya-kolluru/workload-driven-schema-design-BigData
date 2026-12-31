# Phase 8 Comparative Performance Results (`PHASE8_PROTOCOL_V1_1_RESOURCE_SCOPED`)

> **Protocol Scope Notice:** The primary held-out comparison (`n = 10` paired complete blocks, `120` distinct MongoDB trials + `40` reused `B4` + `40` separate `MYSQL_RELATIONAL_REFERENCE` trials) executed **100% unchanged** under `PHASE8_PROTOCOL_V1_ORIGINAL`. Secondary fitting workloads were amended after interim runtime observations to `BOUNDED_FITTING_EXPLORATORY` (`60`-op prefixes, `n = 3` paired blocks, `144` distinct MongoDB trials + `48` reused `B4`) and are reported descriptively only. See **protocol_amendment.json** (`artifacts/benchmark/protocol_amendment.json`, generated on full local pipeline run).

## 1. Primary Held-Out Results (`read_heavy_heldout`, `n = 10` Paired Blocks)

Under `UNIFORM_STRUCTURAL_AND_FK_POLICY_V1`, `B2` and `B4` share identical physical layouts, canonical index sets, and `$jsonSchema` validators across all 4 datasets; `B4` reuses `B2`'s measurements and is excluded from duplicate hypothesis testing. `B3` remains `STRUCTURALLY_INFEASIBLE` (`NOT_APPLICABLE`).

| Dataset | `B1` `p50` (ms) | `B2(=B4)` `p50` (ms) | `B5` `p50` (ms) | `MYSQL_REF` `p50` (ms)* | `B5 vs B1` Speedup `[95% CI]` | `p_holm` / `r_rb` | `B5 vs B2` Speedup `[95% CI]` | `p_holm` / `r_rb` | Verdict |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---|
| `northwind` (`300` ops) | `12,070.0` | `20,464.4` | `22,919.4` | `628.1` | **`0.529×`** `[0.512, 0.561]` | `0.0039` / `-1.000` | **`0.906×`** `[0.855, 0.936]` | `0.0039` / `-1.000` | **Degradation (`B1` & `B2` sig. faster)** |
| `sakila` (`300` ops) | `172,869.1` | `183,824.9` | `168,875.6` | `6,577.0` | `1.022×` `[1.018, 1.035]` | `0.1680` / `+0.636` | `1.089×` `[1.079, 1.094]` | `0.1680` / `+0.636` | Inconclusive (Holm-Wilcoxon) |
| `tpch_sf001` (`300` ops) | `53,394.2` | `52,633.6` | `52,002.5` | `6,186.4` | **`1.026×`** `[1.019, 1.032]` | `0.0078` / `+0.964` | **`1.008×`** `[1.000, 1.014]` | `0.0195` / `+0.818` | **Significant `B5` win (modest)** |
| `tpch_sf01` (`180` ops) | `316,466.4` | `248,900.4` | `256,582.7` | `21,360.8` | `1.100×` `[1.075, 1.293]` | `0.1289` / `+0.673` | `0.996×` `[0.816, 1.085]` | `0.6953` / `-0.164` | Inconclusive (`B2` slightly lower med.) |

*\*`MYSQL_REF` is reported strictly as a separate relational reference (native InnoDB ACID transactions vs. standalone MongoDB `8.0.40`). All `p99` values from `n = 10` carry `p99_stable = false`.*

## 2. Key Negative & Nuanced Findings

- **`northwind` Degradation:** `B5_read_heavy_fitting` was **significantly slower** than both `B1` (`-89.9%`, `p_holm = 0.0039`, `r_rb = -1.000`) and `B2(=B4)` (`-12.0%`, `p_holm = 0.0039`, `r_rb = -1.000`). On this small schema (`3,308` rows), `B1`'s aggressive embeddings fit easily under 16 MiB and avoid lookup overhead that `B5` incurs.
- **`tpch_sf01` High Variance & `B2` Edge:** Although `B5` achieved an `18.9%` lower median than `B1` (`256.6 s` vs. `316.5 s`), block variance kept Holm-Wilcoxon inconclusive (`p_holm = 0.1289`), and `B2(=B4)` edged `B5` slightly (`248.9 s` vs. `256.6 s`, `p_holm = 0.6953`).
- **`sakila` Masking:** `SAK_R13` alone (`3.58–3.65 s` per call via `fk_payment_rental` low-selectivity `IXSCAN` + 4 chained `$lookup`s) dominates `~68%` of `sakila` held-out wall time identically across `B1`/`B2`/`B5`, limiting observable schema separation.
- **Cost-Model Calibration Discrepancy (Honest Negative Result):** Frozen `2.0.0-template-accounting` analytical storage estimates differ from exact serialized BSON by **`+26%` (`northwind`)**, **`+27–28%` (`sakila`)**, and **`+44%` (`tpch_sf001`/`tpch_sf01`)** relative error. On bounded 60-op exploratory workloads, Spearman `rho` between proxy R+W and observed latency ranged from **`-1.0` to `+1.0`**, confirming synthetic calibration does **not** reliably predict MongoDB multi-hop `$lookup` / `{__sql_date__}` `COLLSCAN` rankings.

- **Speedup Definitions Distinguished:** Confirmatory reporting separates **paired trial speedup** ($\mathrm{median}(T_{\mathrm{ref},i} / T_{B5,i})$ reported in [statistical_comparisons.csv](../artifacts/selected_results/benchmark/statistical_comparisons.csv), e.g., `1.0996×` for `tpch_sf01 B5 vs B1`) from the **ratio of strategy medians** ($\mathrm{median}(T_{\mathrm{ref}}) / \mathrm{median}(T_{B5})$ reported in **speedup_comparison.csv** (`artifacts/benchmark/speedup_comparison.csv`, generated on full local pipeline run), `1.2334×`). Both metrics appear with matching formulas rather than conflating them.

## 3. Physical Storage & Index Footprint (`B5_read_heavy_fitting` vs. Baselines)

**Deployment Reconciliation:** `32` total planned entries (`4` datasets × `8` configurations) → `4` `B3` excluded `INFEASIBLE` → **`28` eligible logical deployments** → **`18` distinct physical representations** (`B2` and `B4` share identical representations across all `4` datasets; `B5_balanced_fitting` == `B5_write_heavy_fitting` on `northwind`, `sakila`, `tpch_sf001`; and `tpch_sf01` shares one `B5` representation across all `4` mixes) mapped across **`20` deployed MongoDB targets**. Exact BSON size differences are **measured representation differences**, not statistical claims.

| Dataset | Strategy | Root Docs | Exact Logical BSON (B) | WiredTiger Storage (B) | Index Size (B) |
|---|---|---:|---:|---:|---:|
| `northwind` | `B1` | `3,259` | `2,155,843` | `860,160` | `1,306,624` |
| `northwind` | `B2(=B4)` | `3,308` | `1,286,848` | `638,976` | `1,339,392` |
| `northwind` | `B5` | `3,308` | `1,313,585` | `647,168` | `1,380,352` |
| `sakila` | `B1` | `47,268` | `31,708,434` | `7,032,832` | `5,918,720` |
| `sakila` | `B2(=B4)` | `47,268` | `13,042,813` | `2,830,336` | `4,644,864` |
| `sakila` | `B5` | `47,268` | `16,444,685` | `3,465,216` | `4,927,488` |
| `tpch_sf001` | `B1` | `86,805` | `114,353,808` | `27,332,608` | `7,913,472` |
| `tpch_sf001` | `B2(=B4)` | `86,805` | `47,054,147` | `10,805,248` | `6,070,272` |
| `tpch_sf001` | `B5` | `86,805` | `47,087,148` | `10,809,344` | `6,111,232` |
| `tpch_sf01` | `B1` | `866,602` | `1,141,368,019` | `282,394,624` | `75,190,272` |
| `tpch_sf01` | `B2(=B4)` | `866,602` | `469,668,271` | `117,141,504` | `57,290,752` |
| `tpch_sf01` | `B5` | `866,602` | `474,766,799` | `119,767,040` | `57,540,608` |

## 4. Repeated Fresh Staged Migration Times (`n = 3` Reps, `36/36` `PASS`)

*`n = 3` supports descriptive variability reporting only.*

| Dataset | `B1` Mean `[min, max]` (s) | `B2(=B4)` Mean `[min, max]` (s) | `B5` Mean `[min, max]` (s) |
|---|---:|---:|---:|
| `northwind` | `4.31` `[3.89, 4.70]` | `4.31` `[3.69, 4.63]` | `4.31` `[3.69, 4.88]` |
| `sakila` | `27.09` `[24.99, 29.98]` | `15.19` `[13.94, 16.47]` | `17.23` `[15.67, 19.11]` |
| `tpch_sf001` | `64.38` `[57.47, 72.67]` | `30.61` `[26.72, 33.95]` | `30.66` `[27.47, 33.61]` |
| `tpch_sf01` | **`827.06`** `[739.29, 907.28]` | **`293.29`** `[275.76, 327.63]` | **`312.74`** `[280.97, 332.51]` |

On `tpch_sf01`, `B5` avoids `B1`'s `1.14 GB` embedded/duplicated bloat, migrating **`2.64×` faster** than `B1` (`312.7 s` vs. `827.1 s`) with **`58.4%` less exact logical BSON**.

## 5. `BOUNDED_FITTING_EXPLORATORY` Highlights (`60`-op Prefix, `n = 3`, Descriptive Only)

Full per-workload valid medians, min/max, IQR, and individual trial times reside in **fitting_benchmark_summary.csv** (`artifacts/benchmark/fitting_benchmark_summary.csv`, generated on full local pipeline run) (`143 / 144` valid controlled runs). Per-operation timestamp audit of `SEC_BND_tpch_sf01_analytical_fitting_B02__B1` (**external_interruption_report.json** (`artifacts/benchmark/external_interruption_report.json`, generated on full local pipeline run)) conclusively established two external host sleep/suspend gaps (`10,806.45 s` before op 41 and `2,238.46 s` before op 51 = `13,044.91 s` idle out of `13,597.69 s`). Its raw record is preserved with `valid_trial = False` (`EXTERNAL_HOST_SUSPEND_INTERRUPTION`): excluding it leaves `n = 2` valid (`217,455.8 ms` and `400,433.3 ms`, valid `p50 = 308,944.6 ms` vs. `B2 = 349,404.0 ms`, `B5 = 188,851.1 ms`), while inclusive `n = 3` sensitivity gives `p50 = 400,433.3 ms` (`max = 13,597,700.9 ms`).

## 6. Execution-Plan Bottleneck Observations (`explain("executionStats")`)

From **query_execution_plan_observations.json** (`artifacts/benchmark/query_execution_plan_observations.json`, generated on full local pipeline run) (`30/30` collected outside timed trials):
- `SAK_R13`: `IXSCAN` on `fk_payment_rental` (`16,044` docs/keys → `12,577` passed) + 4 chained `$lookup`s (`3,575–3,653 ms`, identical across `B1`/`B2`/`B5`).
- `SAK_R10` / `SAK_R15`: `B1`/`B5` exploit `staff.payment[]` (`1–2` root docs, `2` lookup stage records, `633–672 ms` / `196–226 ms`) vs. `B2` scanning `payment` (`7,990` / `16,044` docs, `4` lookup stage records, `960 ms` / `249 ms`).
- `TPCH_R08`–`R10`, `R12`, `R13`: root `COLLSCAN` (`150,000` `orders` or `600,572` `lineitem` docs) due to `{__sql_date__}` wrapper index-path mismatch; `TPCH_R09` passes `76,482/150,000` orders (`10.9–12.5 s`).
- `TPCH_R11` (6-hop `$lookup`, `12` lookup stage records): slowest on `B1` (`9,673 ms`) vs. `B5` (`5,692 ms`) and `B2` (`4,684 ms`).

*Note: All 20 reproducible PNG + SVG figures live under `artifacts/benchmark/plots/`.*
