# Phase 8 Report — Controlled Comparative Benchmarking (`PHASE8_PROTOCOL_V1_1_RESOURCE_SCOPED`)

**Status:** **`PHASE 8 VERIFIED PASS — APPROVED REVISED SCOPE`** (`run_phase8_qa.py`: `20/20` checks `true`, `57/57` artifacts, `20` PNG + `20` SVG plots, `140/140` tests PASS, `0` skipped, `QA_EXIT=0`).  
**Protocol:** Original `PHASE8_PROTOCOL_V1_ORIGINAL` archived in `artifacts/benchmark/protocol_archive/`; resource-scoped amendment documented in [protocol_amendment.json](file:///d:/PROJECTS/BigData/artifacts/benchmark/protocol_amendment.json) (`post_interim_observation_disclosure` explicit).

## Completed Experimental Coverage

- **Primary held-out MongoDB (`read_heavy_heldout`, unchanged V1):** `120 / 120` distinct trials (`4` datasets × `3` distinct deployments × `10` paired blocks, `2` full warm-up passes, `UNIFORM_STRUCTURAL_AND_FK_POLICY_V1`) + `40` reused `B4` entries (`B2 == B4` across all 4 datasets). `0` failed ops.
- **Secondary fitting MongoDB (`BOUNDED_FITTING_EXPLORATORY`, V1.1 amended):** `48 / 48` bounded `60`-op prefix differential qualifications **PASS** (`bad_tbls=0`), `144` scheduled trials (`143` valid + `1` conclusively interrupted `SEC_BND_tpch_sf01_analytical_fitting_B02__B1` preserved raw with `valid_trial=False` after `13,044.91 s` verified host suspend gaps in [external_interruption_report.json](file:///d:/PROJECTS/BigData/artifacts/benchmark/external_interruption_report.json)) + `48` reused `B4` entries.
- **Storage reconciliation:** `28` eligible logical deployments ↔ `18` distinct physical representations ↔ `20` deployed MongoDB targets (BSON deltas are measured representation differences).
- **Speedup definition:** Distinguishes paired trial speedup (`median(ref_i / B5_i)`, e.g. `1.0996×` on `tpch_sf01 B5 vs B1`) from ratio of strategy medians (`1.2334×`). Migration `n=3` timings report descriptive variability only (no significance claims).
- **MySQL 8.4 relational reference (`MYSQL_RELATIONAL_REFERENCE`):** `120 / 120` trials (`40` primary + `80` secondary, `69,200` ops, `general_log = OFF`, MongoDB stopped).
- **Fresh staged BSON-spool migrations:** `36 / 36` (`12` distinct primary targets × `3` fresh reps, all `integrity_status = PASS`, scratch DBs and spools cleaned up).
- **Live WiredTiger & index storage:** `28` eligible logical deployments across `20` canonical targets.
- **Execution-plan bottleneck observations:** `30 / 30` read-only `explain("executionStats")` observations across `SAK_R10/R13/R15/R16` and `TPCH_R08`–`R13` (`B1`/`B2`/`B5`), strictly outside timed trials.
- **Ablations & sensitivity:** Ablation A audited & corrected (normalized uniform within op class preserves exact `N=1000` & `R=0.900`, yields `0` changed relationships vs. frozen `B5` on `sakila` & `tpch_sf001`); Ablation B (`96` rows, `52`/`65` component-removal changes); Ablation C (`4/4` synthetic stress fixtures rejected); Ablation D (`26/26` adversarial fixtures detected); sensitivity sweeps (`56` rows).
- **Consolidated raw records:** `472` trial rows (`384` distinct executed + `88` explicit reused `B4`), `110,240` operation timing rows, `20` PNG + `20` SVG publication figures.

## Headline Findings (Honest, Uncherry-Picked)

- **`tpch_sf001` (primary `n=10`):** `B5` significantly faster than `B1` (`1.026×`, `+2.61%`, `p_holm = 0.0078`, `r_rb = +0.964`) and `B2(=B4)` (`1.008×`, `+1.20%`, `p_holm = 0.0195`, `r_rb = +0.818`).
- **`sakila` (primary `n=10`):** `B5` lower median (`168.9 s` vs. `B1` `172.9 s`, `B2` `183.8 s`), **inconclusive** under Holm-Wilcoxon (`p_holm = 0.1680`); `SAK_R13` (`IXSCAN` `fk_payment_rental` + 4 chained `$lookup`s, `~3.6 s/call`) dominates identically across strategies.
- **`tpch_sf01` (primary `n=10`):** `B5` `18.9%` lower median vs. `B1` (`256.6 s` vs. `316.5 s`, `p_holm = 0.1289`, inconclusive); `B2(=B4)` slightly edged `B5` (`248.9 s`, `p_holm = 0.6953`).
- **`northwind` (primary `n=10`):** **Significant degradation** — `B1` (`12.1 s`, `p_holm = 0.0039`, `r_rb = -1.000`) and `B2(=B4)` (`20.5 s`, `p_holm = 0.0039`, `r_rb = -1.000`) both outperformed `B5` (`22.9 s`).
- **Migration cost (`tpch_sf01`, `n=3` fresh):** `B5` migrated **`2.64×` faster** than `B1` (`312.7 s` vs. `827.1 s`) with `58.4%` less exact logical BSON (`475 MB` vs. `1.14 GB`).
- **Cost-model validation & negative findings:** Synthetic Phase 5 storage estimates had `+26%` (`northwind`), `+27–28%` (`sakila`), and `+44%` (`tpch_sf001`/`tpch_sf01`) relative error vs. exact BSON; bounded 60-op proxy R+W Spearman `rho` ranged from `-1.0` to `+1.0`.
- **Preserved laptop-suspend outlier:** `SEC_BND_tpch_sf01_analytical_fitting_B02__B1` (`13,597.7 s`, `10:01:50Z–13:48:20Z`) retained verbatim per `drop_slow_valid_trials = false` and disclosed explicitly.

See [performance_results.md](file:///d:/PROJECTS/BigData/docs/performance_results.md), [ablation_studies.md](file:///d:/PROJECTS/BigData/docs/ablation_studies.md), and [benchmark_limitations.md](file:///d:/PROJECTS/BigData/docs/benchmark_limitations.md).
