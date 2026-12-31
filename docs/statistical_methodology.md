# Statistical Methodology & Effect-Size Analysis (Phase 8)

Implemented in [statistical_analysis.py](../src/schema_mig/benchmark/statistical_analysis.py), [effect_sizes.py](../src/schema_mig/benchmark/effect_sizes.py), [latency.py](../src/schema_mig/benchmark/latency.py), and [prediction_validation.py](../src/schema_mig/benchmark/prediction_validation.py).

## Independent Experimental Unit

- The confirmatory unit of analysis is the **paired complete workload trial block** (`n = 10` for the unchanged primary held-out comparison under `PHASE8_PROTOCOL_V1_ORIGINAL`).
- Secondary bounded fitting runs (`BOUNDED_FITTING_EXPLORATORY`, `n = 3` blocks, `60`-op prefix) under `PHASE8_PROTOCOL_V1_1_RESOURCE_SCOPED` are **strictly excluded from confirmatory hypothesis tests and Holm-Bonferroni families**, and are reported descriptively only (individual values, medians, min/max, IQR).
- Primary and bounded secondary observations are **never** pooled in the same statistical test.
- Individual operations inside a single workload run are **never** treated as independent observations for hypothesis tests.
- Reused equivalent deployments (`B4` sharing identical document layout, canonical index SET, and validators with `B2`) are excluded from hypothesis tests and Holm-Bonferroni family counts.

## Hypothesis Tests, Correction & Confidence Intervals

- **Significance level:** `alpha = 0.05` (two-sided).
- **Test:** Paired Wilcoxon signed-rank test on block-level `baseline_wall_ms - b5_wall_ms`. When zero nonzero differences exist, no p-value is fabricated (`ALL_ZERO_DIFFERENCES`).
- **Multiple-Comparison Adjustment:** Exact step-down **Holm-Bonferroni** within each predeclared confirmatory comparison family (`primary_heldout_<dataset>`).
- **Bootstrap Confidence Intervals:** `10,000` paired-block bootstrap resamples (`seed = 20260802`), resampling paired blocks together for median latency difference (`baseline - B5`) and median speedup (`baseline / B5`).
- **Effect Size:** Paired **rank-biserial correlation** $r_{\text{rb}} = (W^+ - W^-) / (W^+ + W^-)$ with magnitude bands (`NEGLIGIBLE` `< 0.147`, `SMALL` `< 0.33`, `MEDIUM` `< 0.474`, `LARGE` `>= 0.474`). Cliff's delta is implemented strictly for independent-sample analyses.
- **Percentile Method:** Linear interpolation (`numpy.percentile(..., method="linear")`); `p99` estimates from `n < 100` trials are explicitly flagged `p99_stable = false`.
- **Outliers:** Never removed via IQR filtering or slowness; trials may only be invalidated for documented execution/correctness/resource failures.
