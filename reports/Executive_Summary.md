# Executive Summary — Workload-Driven Embed/Reference Schema Design

## 1. Mission & Fixed Research Scope
This project designs, implements, verifies, and empirically benchmarks a reproducible framework for migrating normalized **MySQL `8.4.13` LTS** relational schemas (`sakila`, `northwind`, `tpch_sf001`, `tpch_sf01`; `45` base tables, `51` declared FKs, `1,003,983` total rows) to **MongoDB `8.0.40`** (`16,777,216`-byte hard BSON ceiling) under five schema strategies (`B1`–`B5`), hand-written MQL evaluation (`queries/mql/`), and strictly local execution. Note that **`B1` (`TMSDRDND`, DOI `10.46481/jnsps.2023.1089`) is our audited independent faithful reconstruction with documented integrity adaptations**, because Erraji et al. (2023) left executable implementation as future work (`p. 23`).

## 2. Five Delivered Contributions (`N1–N5`)
| ID | Contribution | Realized Capability & Verified Metrics | Status |
| --- | --- | --- | --- |
| N1 | Spark SQL Workload Mining | PySpark `3.5.8` + SQLGlot over genuine MySQL `general_log` across `20` workloads (`12,760` ops, `255` relationship profiles, `0` dead letters, strict fitting/held-out split) | COMPLETE_VERIFIED |
| N2 | Multi-Objective Cost Model & Beam Search | Leak-free `nnls` calibration; template-level `2.0.0` beam search (`0.0` optimality gap across `9/9` exhaustive-oracle fixtures); equal-weight normalization (`0.25` x 4) | COMPLETE_VERIFIED |
| N3 | Exact 16 MiB BSON & Growth Gate | Lossless 19-type `document_builder` checked via `bson.encode <= 16,777,216 B` across all `10` distinct `B5` layouts + `2x` child growth (`16/16` feasible) + `12/12` stress checks | COMPLETE_VERIFIED |
| N4 | Differential SQL vs. Hand-Written MQL Gate | `68` templates + `4` probes across all `20` deployed targets (`1,505/1,505` reads, `350/350` writes, `4,320/4,320` held-out ops -> `100.0%` RE across all `6,175` executed cases; `7` documented unsupported collation probes preserved) | COMPLETE_VERIFIED |
| N5 | Causal Drift & Break-Even Re-Decision | Causal JSD/`|Delta R/W|` (`test F1=0.7143`), `ADAPT_northwind_W02` (`12,411 B`), 3x probe `G_cons=2295.13 ms/win`, offline `M=2857.00 ms` (`1.2 ms` cutover), projected `BE_cons=18 <= 20` | VERIFIED_MINIMUM_SCOPE |

## 3. Bottom-Line Empirical Findings (Balanced & Unvarnished)
- **Result Equivalence (Executed Scope Only):** `100.0%` RE across all `6,175` executed workload cases (`215` structurally infeasible `B3` read cases excluded; `7` intentional `SUP_NW_COLLATION` probes preserved as `UNSUPPORTED`).
- **Physical Storage & Migration Wins vs. Reconstructed `B1`:** `B5` eliminates `B1` `Rule 4` duplication bloat, cutting exact BSON bytes by **39.07%–58.82%**, MongoDB WT+index storage on `tpch_sf01` by **50.41%** (`357.64 MB -> 177.36 MB`), and `tpch_sf01` staged migration duration by **62.2%** (`827.06 s -> 312.74 s`, descriptive `n=3`).
- **Mixed Confirmatory Held-Out Latency (`n=10` Wilcoxon + Holm):**
  - `tpch_sf001`: **Statistically Significant Win** (`1.0262x` vs `B1`, `p_holm=0.0078`; `1.0075x` vs `B2`, `p_holm=0.0195`).
  - `sakila` & `tpch_sf01`: **Inconclusive** (`p_holm=0.1680` on Sakila; `1.0996x` paired / `18.92%` median reduction vs `B1` on `tpch_sf01` at `p_holm=0.1289`, near parity `0.9958x` vs `B2`).
  - `northwind`: **Statistically Significant Degradation** (`0.5286x` vs `B1`, `p_holm=0.0039`; `0.9061x` vs `B2`, `p_holm=0.0039`) because `B1` embeds fit inside warm cache on 3,308 tiny rows while unmodeled `$lookup` penalties penalize `B5`.
- **Adaptive Short-Horizon Reality vs. Projected Horizon:** Candidate selection used strictly causal `<= W2` observations, whereas standalone `TR_NW_COMMITTED_WRITES` supplied measured `M=2,857.0 ms` (`pre-switch` estimates yield `18–19` windows). **The `18`-window conservative break-even is an analytical projection—not an observed multi-window run**: over the executed `6`-window live episode, Adaptive cut query latency by **18.14%** (`30459.40 -> 24934.96 ms`) while incurring higher total end-to-end cost (`66162.34 ms` vs. Static `30459.40 ms`).
- **Software & Test Health:** `ruff` clean (`exit 0`); `149/149` executed tests passing (`113` unit + `29` MySQL/Spark + `7` MongoDB, `0` skipped).

