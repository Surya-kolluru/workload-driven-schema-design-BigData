# Experimental Results Report — Phases 6–9 Verified Empirical Evidence

## 1. Primary Confirmatory Held-Out & MySQL Reference Benchmarks (`n=10` Blocks)

| Group | Dataset | Strategy | n | Min (ms) | p50 (ms) | p95 (ms) | p99 (ms) | Max (ms) | IQR (ms) |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| mysql_reference_primary | northwind | MYSQL_REF | 10 | 524.3 | 628.1 | 706.7 | 708.8 | 709.4 | 112.6 |
| mysql_reference_primary | sakila | MYSQL_REF | 10 | 3131.1 | 6577.0 | 13622.8 | 13795.4 | 13838.6 | 7385.6 |
| mysql_reference_primary | tpch_sf001 | MYSQL_REF | 10 | 5390.4 | 6186.4 | 11176.6 | 11509.2 | 11592.3 | 3343.7 |
| mysql_reference_primary | tpch_sf01 | MYSQL_REF | 10 | 16311.7 | 21360.8 | 31918.3 | 33240.3 | 33570.8 | 3824.0 |
| primary_heldout | northwind | B1 | 10 | 11574.3 | 12070.0 | 13051.5 | 13090.2 | 13099.8 | 901.1 |
| primary_heldout | northwind | B2 | 10 | 19838.8 | 20464.4 | 21458.3 | 21463.0 | 21464.2 | 1097.4 |
| primary_heldout | northwind | B5 | 10 | 21812.2 | 22919.4 | 23804.8 | 23990.3 | 24036.7 | 1037.3 |
| primary_heldout | sakila | B1 | 10 | 172118.8 | 172869.1 | 176027.5 | 176793.1 | 176984.4 | 1098.9 |
| primary_heldout | sakila | B2 | 10 | 170328.0 | 183824.9 | 185663.2 | 185917.3 | 185980.9 | 637.8 |
| primary_heldout | sakila | B5 | 10 | 167696.8 | 168875.6 | 183846.6 | 192739.3 | 194962.5 | 1130.0 |
| primary_heldout | tpch_sf001 | B1 | 10 | 52835.1 | 53394.2 | 53578.5 | 53581.8 | 53582.7 | 275.7 |
| primary_heldout | tpch_sf001 | B2 | 10 | 51784.8 | 52633.6 | 52881.2 | 52902.5 | 52907.9 | 557.7 |
| primary_heldout | tpch_sf001 | B5 | 10 | 51570.0 | 52002.5 | 52687.6 | 52819.4 | 52852.4 | 497.0 |
| primary_heldout | tpch_sf01 | B1 | 10 | 260130.6 | 316466.4 | 457869.7 | 528260.1 | 545857.7 | 57299.9 |
| primary_heldout | tpch_sf01 | B2 | 10 | 143809.4 | 248900.4 | 292641.7 | 296357.6 | 297286.6 | 38801.7 |
| primary_heldout | tpch_sf01 | B5 | 10 | 239445.4 | 256582.7 | 413566.7 | 492070.8 | 511696.8 | 34200.9 |

*Note: `B1` denotes our independent faithful reconstruction of Erraji et al. (2023). Reused `B4` trials (`B2==B4` verified identical physical deployments) are omitted from duplicate significance counting; `p99_stable=False` at `n=10`.*

![Primary Held-Out Latency Distributions](../figures/benchmark_01_heldout_workload_latency.png)

![Primary Confirmatory Paired Speedups and 95% Bootstrap CIs](../figures/benchmark_13_paired_speedup_cis.png)

## 2. External Host Sleep/Suspend Outlier Transparency (`Phase 8 Errata`)

- **Outlier Trial:** `SEC_BND_tpch_sf01_analytical_fitting_B02__B1` (`EXTERNAL_HOST_SUSPEND_INTERRUPTION_CONCLUSIVELY_ESTABLISHED`).
- **Raw Wall Time:** `13597.7 s` (`13597700.9071 ms`), containing `13044.91 s` across 2 OS suspend gaps (op 41 `TPCH_R08`: `10,806.45 s`; op 51 `TPCH_R06`: `2,238.46 s`).
- **Sensitivity Comparison:** Valid `n=2` stats -> `p50=308944.575 ms` (`217,455.83–400,433.32 ms`); Inclusive `n=3` sensitivity -> `p50=400433.32 ms` (`max=13597700.9071 ms`).

## 3. Paired Speedup vs. Strategy Median Ratio Clarification
Confirmatory tables report **median of paired block ratios** $\text{median}(L_{\text{ref},i} / L_{\text{B5},i})$ with `10,000`-resample bootstrap CIs (e.g., `tpch_sf01 B5 vs B1`: paired speedup = `1.0996x`, CI `[1.0753, 1.2929]`), whereas naive ratio of independent medians is `1.2334x` (`316,466.40 / 256,582.70`). Negative and inconclusive outcomes (`northwind` `0.5286x` / `0.9061x` at `p_holm=0.0039`; `sakila` `p_holm=0.1680`; `tpch_sf01` `p_holm=0.1289` vs `B1`) are preserved without selection.

## 4. Storage, Migration (`n=3` Descriptive), and Explain-Plan Highlights
- Logical-to-physical mapping reconciles **28 eligible logical configurations** -> **18 distinct physical representations** -> **20 deployed MongoDB targets** (`physical_target_manifest.json`).
- `tpch_sf01` WT+index DB size drops from `357.64 MB` (`B1`) to `177.36 MB` (`B5`, `-50.41%`); `n=3` descriptive staged migrations average `827.06 s` (`B1`), `293.29 s` (`B2/B4`), `312.74 s` (`B5`).
- `explain('executionStats')` proves `{__sql_date__: 'YYYY-MM-DD'}` wrappers bypass single-field scalar date indexes on `orders` (`150k` docs) and `lineitem` (`600.6k` docs), causing root `COLLSCAN`s on `TPCH_R08/09/10/12/13` (`runtime_bottleneck_analysis.json`).

![Physical WiredTiger Storage Across Strategies](../figures/benchmark_09_wiredtiger_physical_storage.png)

## 5. Phase 9 Empirical Probes, Transition & Break-Even Projection

| Probe Block | Current (ms) | Candidate (ms) | Paired Saving (ms) | Cur Fails | Cand Fails |
| --- | --- | --- | --- | --- | --- |
| ADAPT_PROBE_B01 | 6538.37 | 3982.51 | 2555.85 | 0 | 0 |
| ADAPT_PROBE_B02 | 6413.27 | 3735.85 | 2677.42 | 0 | 0 |
| ADAPT_PROBE_B03 | 6155.13 | 3860.00 | 2295.13 | 0 | 0 |

- **Probe Summary (`W3` analytical ops):** `G_nom = 2555.85 ms/win`, `G_cons = 2295.13 ms/win`, total probe overhead = `36933.44 ms`.
- **Measured Transition (`TR_NW_COMMITTED_WRITES`):** Migrated `3332` root docs in `2.857 s` (`M = 2,857.0 ms`, `cutover = 1.2 ms`), `logical_state_equivalent=True`, `reference_integrity_ok=True`; failure drill `ROLLED_BACK_SAFELY` (`0.0 s` active interruption).
- **Causality & Pre- vs. Post-Switch Cost Note:** Candidate selection used only causal `<= W2` observations, whereas `breakeven_results.json` plugged in measured `M = 2,857.0 ms` from `TR_NW_COMMITTED_WRITES`. Pre-switch estimates (`TR_PROBE_BUILD = 2,812.9 ms` or Phase 6 `4,312.3 ms`) project `18` and `19` windows (`<= 20`).
- **Projected vs. Observed Horizon:** **`BE_cons = 18` windows (`BE_nom = 16`) is a mathematical projection—NOT an observed 18-window run.** In the 6-window live replay, Adaptive cut query latency by **18.14%** (`30459.40 -> 24934.96 ms`) while total end-to-end cost (`66162.34 ms`) exceeded Static (`30459.40 ms`) due to probing/migration overheads (`41.23 s`).

![Phase 9 Break-Even Horizon Projection and Transition Breakdown](../figures/adaptive_05_migration_and_breakeven.png)

