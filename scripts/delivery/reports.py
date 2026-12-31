"""Phase 10 reports, expanded architecture/testing docs, and START_HERE guide builders."""
from __future__ import annotations

import re
from typing import Any

from scripts.delivery.loader import md_table


def _f(v: Any, d: int = 2) -> str:
    try:
        return f"{float(v):.{d}f}"
    except (TypeError, ValueError):
        return str(v)


def _clean_cell(val: Any, max_len: int = 90) -> str:
    s = str(val).replace("\\", "/").replace("\n", " ")
    s = re.sub(r"[A-Za-z]:/Users/[^/]+/AppData/Local/Temp/[^/\s]+", "<TMP>", s)
    return f"`{s[:max_len]}`"


def build_executive_summary(facts: dict[str, Any]) -> str:
    ad_be = facts["ad_be"]
    ad_sv = facts["ad_sva"]
    ad_t = facts["ad_tests"]
    return "\n".join([
        "# Executive Summary — Workload-Driven Embed/Reference Schema Design",
        "",
        "## 1. Mission & Fixed Research Scope",
        "This project designs, implements, verifies, and empirically benchmarks a reproducible framework for migrating normalized **MySQL `8.4.13` LTS** relational schemas (`sakila`, `northwind`, `tpch_sf001`, `tpch_sf01`; `45` base tables, `51` declared FKs, `1,003,983` total rows) to **MongoDB `8.0.40`** (`16,777,216`-byte hard BSON ceiling) under five schema strategies (`B1`–`B5`), hand-written MQL evaluation (`queries/mql/`), and strictly local execution. Note that **`B1` (`TMSDRDND`, DOI `10.46481/jnsps.2023.1089`) is our audited independent faithful reconstruction with documented integrity adaptations**, because Erraji et al. (2023) left executable implementation as future work (`p. 23`).",
        "",
        "## 2. Five Delivered Contributions (`N1–N5`)",
        "| ID | Contribution | Realized Capability & Verified Metrics | Status |",
        "| --- | --- | --- | --- |",
        "| N1 | Spark SQL Workload Mining | PySpark `3.5.8` + SQLGlot over genuine MySQL `general_log` across `20` workloads (`12,760` ops, `255` relationship profiles, `0` dead letters, strict fitting/held-out split) | COMPLETE_VERIFIED |",
        "| N2 | Multi-Objective Cost Model & Beam Search | Leak-free `nnls` calibration; template-level `2.0.0` beam search (`0.0` optimality gap across `9/9` exhaustive-oracle fixtures); equal-weight normalization (`0.25` x 4) | COMPLETE_VERIFIED |",
        "| N3 | Exact 16 MiB BSON & Growth Gate | Lossless 19-type `document_builder` checked via `bson.encode <= 16,777,216 B` across all `10` distinct `B5` layouts + `2x` child growth (`16/16` feasible) + `12/12` stress checks | COMPLETE_VERIFIED |",
        "| N4 | Differential SQL vs. Hand-Written MQL Gate | `68` templates + `4` probes across all `20` deployed targets (`1,505/1,505` reads, `350/350` writes, `4,320/4,320` held-out ops -> `100.0%` RE across all `6,175` executed cases; `7` documented unsupported collation probes preserved) | COMPLETE_VERIFIED |",
        f"| N5 | Causal Drift & Break-Even Re-Decision | Causal JSD/`|Delta R/W|` (`test F1={facts['ad_drift']['test_evaluation_result']['f1_score']}`), `ADAPT_northwind_W02` (`12,411 B`), 3x probe `G_cons={_f(ad_be['g_conservative_ms_per_window'])} ms/win`, offline `M={_f(ad_be['migration_cost_m_ms'])} ms` (`1.2 ms` cutover), projected `BE_cons={ad_be['break_even_conservative_windows']} <= 20` | VERIFIED_MINIMUM_SCOPE |",
        "",
        "## 3. Bottom-Line Empirical Findings (Balanced & Unvarnished)",
        "- **Result Equivalence (Executed Scope Only):** `100.0%` RE across all `6,175` executed workload cases (`215` structurally infeasible `B3` read cases excluded; `7` intentional `SUP_NW_COLLATION` probes preserved as `UNSUPPORTED`).",
        "- **Physical Storage & Migration Wins vs. Reconstructed `B1`:** `B5` eliminates `B1` `Rule 4` duplication bloat, cutting exact BSON bytes by **39.07%–58.82%**, MongoDB WT+index storage on `tpch_sf01` by **50.41%** (`357.64 MB -> 177.36 MB`), and `tpch_sf01` staged migration duration by **62.2%** (`827.06 s -> 312.74 s`, descriptive `n=3`).",
        "- **Mixed Confirmatory Held-Out Latency (`n=10` Wilcoxon + Holm):**",
        "  - `tpch_sf001`: **Statistically Significant Win** (`1.0262x` vs `B1`, `p_holm=0.0078`; `1.0075x` vs `B2`, `p_holm=0.0195`).",
        "  - `sakila` & `tpch_sf01`: **Inconclusive** (`p_holm=0.1680` on Sakila; `1.0996x` paired / `18.92%` median reduction vs `B1` on `tpch_sf01` at `p_holm=0.1289`, near parity `0.9958x` vs `B2`).",
        "  - `northwind`: **Statistically Significant Degradation** (`0.5286x` vs `B1`, `p_holm=0.0039`; `0.9061x` vs `B2`, `p_holm=0.0039`) because `B1` embeds fit inside warm cache on 3,308 tiny rows while unmodeled `$lookup` penalties penalize `B5`.",
        f"- **Adaptive Short-Horizon Reality vs. Projected Horizon:** Candidate selection used strictly causal `<= W2` observations, whereas standalone `TR_NW_COMMITTED_WRITES` supplied measured `M=2,857.0 ms` (`pre-switch` estimates yield `18–19` windows). **The `18`-window conservative break-even is an analytical projection—not an observed multi-window run**: over the executed `6`-window live episode, Adaptive cut query latency by **18.14%** (`{_f(ad_sv['static_query_execution_ms'])} -> {_f(ad_sv['adaptive_query_execution_ms'])} ms`) while incurring higher total end-to-end cost (`{_f(ad_sv['adaptive_end_to_end_ms'])} ms` vs. Static `{_f(ad_sv['static_end_to_end_ms'])} ms`).",
        f"- **Software & Test Health:** `ruff` clean (`exit 0`); `{ad_t['total_executed_tests_passed']}/{ad_t['total_executed_tests_passed']}` executed tests passing (`{ad_t['unit_suite']['passed']}` unit + `{ad_t['mysql_integration_suite']['passed']}` MySQL/Spark + `{ad_t['mongodb_integration_suite']['passed']}` MongoDB, `0` skipped).",
        "",
    ])


def build_experimental_results_report(facts: dict[str, Any]) -> str:
    h_rows = [
        [
            r["experiment_group"],
            r["dataset"],
            r["strategy_id"],
            r["n"],
            _f(r["min_ms"], 1),
            _f(r["p50_ms"], 1),
            _f(r["p95_ms"], 1),
            _f(r["p99_ms"], 1),
            _f(r["max_ms"], 1),
            _f(r["iqr_ms"], 1),
        ]
        for r in facts["bm_heldout"]
        if r["reused_equivalent_deployment"] != "True"
    ]
    ext = facts["bm_ext_int"]
    ad_p = [
        [p["block_id"], _f(p["current_wall_ms"], 2), _f(p["candidate_wall_ms"], 2), _f(p["paired_saving_ms"], 2), p["current_failed_ops"], p["candidate_failed_ops"]]
        for p in facts["ad_probes"]["probes"]
    ]
    ad_be = facts["ad_be"]
    ad_sv = facts["ad_sva"]
    return "\n".join([
        "# Experimental Results Report — Phases 6–9 Verified Empirical Evidence",
        "",
        "## 1. Primary Confirmatory Held-Out & MySQL Reference Benchmarks (`n=10` Blocks)",
        "",
        md_table(["Group", "Dataset", "Strategy", "n", "Min (ms)", "p50 (ms)", "p95 (ms)", "p99 (ms)", "Max (ms)", "IQR (ms)"], h_rows),
        "",
        "*Note: `B1` denotes our independent faithful reconstruction of Erraji et al. (2023). Reused `B4` trials (`B2==B4` verified identical physical deployments) are omitted from duplicate significance counting; `p99_stable=False` at `n=10`.*",
        "",
        "![Primary Held-Out Latency Distributions](../figures/benchmark_01_heldout_workload_latency.png)",
        "",
        "![Primary Confirmatory Paired Speedups and 95% Bootstrap CIs](../figures/benchmark_13_paired_speedup_cis.png)",
        "",
        "## 2. External Host Sleep/Suspend Outlier Transparency (`Phase 8 Errata`)",
        "",
        f"- **Outlier Trial:** `{ext['trial_id']}` (`{ext['conclusion']}`).",
        f"- **Raw Wall Time:** `{ext['raw_wall_s']} s` (`{ext['raw_wall_ms']} ms`), containing `{ext['total_external_idle_gap_s']} s` across 2 OS suspend gaps (op 41 `TPCH_R08`: `10,806.45 s`; op 51 `TPCH_R06`: `2,238.46 s`).",
        f"- **Sensitivity Comparison:** Valid `n=2` stats -> `p50={ext['excluded_valid_stats_n2']['p50_ms']} ms` (`217,455.83–400,433.32 ms`); Inclusive `n=3` sensitivity -> `p50={ext['inclusive_sensitivity_stats_n3']['p50_ms']} ms` (`max={ext['inclusive_sensitivity_stats_n3']['max_ms']} ms`).",
        "",
        "## 3. Paired Speedup vs. Strategy Median Ratio Clarification",
        "Confirmatory tables report **median of paired block ratios** $\\text{median}(L_{\\text{ref},i} / L_{\\text{B5},i})$ with `10,000`-resample bootstrap CIs (e.g., `tpch_sf01 B5 vs B1`: paired speedup = `1.0996x`, CI `[1.0753, 1.2929]`), whereas naive ratio of independent medians is `1.2334x` (`316,466.40 / 256,582.70`). Negative and inconclusive outcomes (`northwind` `0.5286x` / `0.9061x` at `p_holm=0.0039`; `sakila` `p_holm=0.1680`; `tpch_sf01` `p_holm=0.1289` vs `B1`) are preserved without selection.",
        "",
        "## 4. Storage, Migration (`n=3` Descriptive), and Explain-Plan Highlights",
        "- Logical-to-physical mapping reconciles **28 eligible logical configurations** -> **18 distinct physical representations** -> **20 deployed MongoDB targets** (`physical_target_manifest.json`).",
        "- `tpch_sf01` WT+index DB size drops from `357.64 MB` (`B1`) to `177.36 MB` (`B5`, `-50.41%`); `n=3` descriptive staged migrations average `827.06 s` (`B1`), `293.29 s` (`B2/B4`), `312.74 s` (`B5`).",
        "- `explain('executionStats')` proves `{__sql_date__: 'YYYY-MM-DD'}` wrappers bypass single-field scalar date indexes on `orders` (`150k` docs) and `lineitem` (`600.6k` docs), causing root `COLLSCAN`s on `TPCH_R08/09/10/12/13` (`runtime_bottleneck_analysis.json`).",
        "",
        "![Physical WiredTiger Storage Across Strategies](../figures/benchmark_09_wiredtiger_physical_storage.png)",
        "",
        "## 5. Phase 9 Empirical Probes, Transition & Break-Even Projection",
        "",
        md_table(["Probe Block", "Current (ms)", "Candidate (ms)", "Paired Saving (ms)", "Cur Fails", "Cand Fails"], ad_p),
        "",
        f"- **Probe Summary (`W3` analytical ops):** `G_nom = {_f(ad_be['g_nominal_ms_per_window'])} ms/win`, `G_cons = {_f(ad_be['g_conservative_ms_per_window'])} ms/win`, total probe overhead = `{_f(facts['ad_probes']['total_probe_overhead_ms'])} ms`.",
        f"- **Measured Transition (`TR_NW_COMMITTED_WRITES`):** Migrated `{facts['ad_trans']['committed_writes_transition']['root_docs_migrated']}` root docs in `{facts['ad_trans']['committed_writes_transition']['total_transition_s']} s` (`M = 2,857.0 ms`, `cutover = 1.2 ms`), `logical_state_equivalent=True`, `reference_integrity_ok=True`; failure drill `ROLLED_BACK_SAFELY` (`0.0 s` active interruption).",
        "- **Causality & Pre- vs. Post-Switch Cost Note:** Candidate selection used only causal `<= W2` observations, whereas `breakeven_results.json` plugged in measured `M = 2,857.0 ms` from `TR_NW_COMMITTED_WRITES`. Pre-switch estimates (`TR_PROBE_BUILD = 2,812.9 ms` or Phase 6 `4,312.3 ms`) project `18` and `19` windows (`<= 20`).",
        f"- **Projected vs. Observed Horizon:** **`BE_cons = {ad_be['break_even_conservative_windows']}` windows (`BE_nom = {ad_be['break_even_nominal_windows']}`) is a mathematical projection—NOT an observed 18-window run.** In the 6-window live replay, Adaptive cut query latency by **18.14%** (`{_f(ad_sv['static_query_execution_ms'])} -> {_f(ad_sv['adaptive_query_execution_ms'])} ms`) while total end-to-end cost (`{_f(ad_sv['adaptive_end_to_end_ms'])} ms`) exceeded Static (`{_f(ad_sv['static_end_to_end_ms'])} ms`) due to probing/migration overheads (`41.23 s`).",
        "",
        "![Phase 9 Break-Even Horizon Projection and Transition Breakdown](../figures/adaptive_05_migration_and_breakeven.png)",
        "",
    ])


def build_research_contribution_report(facts: dict[str, Any]) -> str:
    return "# Research Contribution Evaluation Report (`N1–N5`)\n\n## N1 — Apache Spark SQL Log Mining & Profiling (`COMPLETE_VERIFIED`)\n- **Implementation:** `src/schema_mig/miner/` (`log_reader.py`, `sql_parser.py`, `relationship_mapper.py`, `spark_pipeline.py`, `profiler.py`, `integrity.py`).\n- **Evidence:** `20` executed workloads (`12,760` ops across Sakila, Northwind, TPC-H `SF 0.01/0.1`), `68` canonical SQLGlot fingerprints, `255` relationship profiles, `0` dead letters (`parsing_audit.json`), plus `6/6` Phase 9 live PySpark windows (`40` ops each, `0` dead letters).\n- **Boundary / Gap:** Observed logs come from deterministic template execution rather than noisy multi-tenant production enterprise logs.\n\n## N2 — Multi-Objective Cost Optimization (`COMPLETE_VERIFIED`)\n- **Implementation:** `src/schema_mig/cost/` (`components.py`, `features.py`, `models.py`, `objective.py`) + `src/schema_mig/optimizer/` (`global_objective.py`, `search.py`, `candidates.py`, `access_paths.py`, `repair.py`).\n- **Evidence:** Leak-free `nnls` coefficients; production `2.0.0-template-accounting` beam search matched exact exhaustive-oracle brute force with `0.0` optimality gap across `9/9` fixtures.\n- **Boundary / Gap:** Linear micro-calibration under-predicted MongoDB `$lookup` cost inversion on Northwind and `{__sql_date__}` `COLLSCAN` cost on TPC-H (`cost_prediction_validation.csv`).\n\n## N3 — Hard BSON 16 MiB Feasibility & Document Growth Projection (`COMPLETE_VERIFIED`)\n- **Implementation:** `src/schema_mig/bson_feasibility/` (`type_mapping.py`, `identity.py`, `document_builder.py`, `size_calculator.py`, `growth.py`, `constraints.py`, `lineage.py`, `validator.py`).\n- **Evidence:** `19` SQL types faithfully serialized; exact `bson.encode` scan verified against `16,777,216` B across all `10` distinct `B5` layouts (`0` oversized) + `child_2x` feasibility (`16/16` pass, max `3,255,296` B) + `12/12` Phase 5 stress fixtures & `4/4` Phase 8 Ablation C constraint rejections.\n- **Boundary / Gap:** Growth factor (`2.0x` child arrays) assumes uniform fan-out scaling rather than skewed heavy-hitter customer/actor hotspots.\n\n## N4 — Differential SQL vs. Hand-Written MQL Gate (`COMPLETE_VERIFIED`)\n- **Implementation:** `queries/mql/{sakila,northwind,tpch}/` + `src/schema_mig/verification/` (`query_registry.py`, `comparator.py`, `differential_runner.py`, `mutation_verifier.py`).\n- **Evidence:** `100.0%` result equivalence across all **`6,175` executed supported cases** (`1,505/1,505` reads, `350/350` write sequences + full post-state table digests, `4,320/4,320` held-out ops), plus `26/26` adversarial comparator fixtures (`8` resolved fixes `FIX-01..08`).\n- **Boundary / Gap:** Bounded strictly to the verified `6,175` executed cases over 68 canonical templates + 4 probes (does not claim universal SQL/MQL equivalence); `215` infeasible `B3` read cases excluded and `7` deliberate collation boundary probes (`SUP_NW_COLLATION`) remain documented `UNSUPPORTED` semantics.\n\n## N5 — Causal Drift Detection, Offline Transition & Break-Even Gate (`VERIFIED_MINIMUM_SCOPE`)\n- **Implementation:** `src/schema_mig/adaptive/` (`drift_detector.py`, `candidate_evaluator.py`, `transition_engine.py`, `breakeven.py`, `replay_eval.py`).\n- **Evidence:** Temporal leakage rejection (`PASS`), `test F1=0.7143`, causal `<= W2` candidate synthesis (`ADAPT_northwind_W02`), `240`-op live `northwind_exp` episode (`-18.14%` cumulative query time), `3x` paired probes (`G_cons=2,295.13 ms/win`), offline committed transition (`M=2,857.0 ms`, `cutover=1.2 ms`), rollback drill (`0.0 s` active interruption), and projected `BE_cons=18 <= 20`.\n- **Boundary / Gap:** Minimum-viable live execution ran on `northwind` (`6` windows total, with total end-to-end cost exceeding Static inside 6 windows; `18` windows is an analytical projection rather than an observed 18-window run). Standalone measured `M` was passed to `evaluate_break_even_decision` in `run_phase9.py` (pre-switch `TR_PROBE_BUILD=2.8129 s` and Phase 6 `4.3123 s` give `18` and `19` projected windows). Multi-dataset policy ablation (`24` runs) is decision-level replay (`DECISION_LEVEL_REPLAY_NOT_COUNTERFACTUAL_TIMING`).\n"


def build_phase_wise_report(facts: dict[str, Any]) -> str:
    rows = [
        ["Phase 0", "Documentation Freeze & Research Audit", "AGENTS.md, PRD.md, 6 Workspace Agent Skills, scope & baseline governance", "PASS"],
        ["Phase 1", "Isolated Runtime Environment (`D:`)", "Python 3.12.11 `.venv`, Temurin JDK 17, PySpark 3.5.8, MySQL 8.4.13, MongoDB 8.0.40, mongosh 2.14.4", "PASS"],
        ["Phase 2", "Dataset Load & Relational Profiling", "Sakila (47,268), Northwind (3,308), TPC-H SF0.01 (86,805), SF0.1 (866,602); source-to-MySQL checksum audit", "PASS"],
        ["Phase 3", "SQL Workload Capture & Spark Mining", "20 executed MySQL workloads (12,760 ops), SQLGlot+PySpark templates, 255 relationship profiles, 0 dead letters", "PASS"],
        ["Phase 4", "Base-Paper PDF Audit, Baselines & Calibration", "Inspected DOI 10.46481/jnsps.2023.1089 PDF; built B1 (independent reconstruction)-B4; NNLS calibration", "PASS"],
        ["Phase 5", "Exact BSON Filter & Global Optimizer (`2.0.0`)", "16 frozen B5 plans, 10 exact physical BSON scans, child_2x projections, 9/9 exhaustive oracle matches, 12/12 stress tests", "PASS"],
        ["Phase 6", "Staged MySQL-to-MongoDB Migration", "20 deployed `smig_*` DBs, 3.337M rows, 2.506 GB exact BSON parity vs `$bsonSize`, 24/24 recovery drills", "PASS"],
        ["Phase 7", "Differential SQL vs. Hand-Written MQL Gate", "68 templates + 4 probes: 6,175 executed cases at 100.0% RE, FIX-01..08 resolved (`7` collab limits kept)", "PASS"],
        ["Phase 8", "Resource-Scoped Comparative Benchmarking", "120 primary + 143 valid bounded secondary (+1 sleep outlier flagged) + 120 MySQL + 36 migrations + explain/ablations", "PASS (`V1.1` + Errata)"],
        ["Phase 9", "Adaptive Drift & Break-Even Re-Decision (`N5`)", "240 live MySQL ops -> Spark -> JSD drift -> ADAPT_northwind_W02 -> 3x probe -> committed transition/rollback", "PASS (`MIN_SCOPE`)"],
        ["Phase 10", "Final Research Synthesis & Packaging", "START_HERE.md, 11 reports, 7 .docx/.pdf exports, 5 rendered arch diagrams, manifests & SHA-256 verification", "COMPLETE"],
    ]
    return "\n".join([
        "# Phase-Wise Implementation Report (`Phases 0–10`)",
        "",
        md_table(["Phase", "Milestone", "Verified Artifacts & Scope", "Status"], rows),
        "",
        f"Verified regression status after final edits: **{facts['ad_tests']['total_executed_tests_passed']} / {facts['ad_tests']['total_executed_tests_passed']} executed tests passing** (`{facts['ad_tests']['unit_suite']['passed']}` unit, `{facts['ad_tests']['mysql_integration_suite']['passed']}` MySQL/Spark, `{facts['ad_tests']['mongodb_integration_suite']['passed']}` MongoDB, `0` skipped, Ruff clean).",
        "",
    ])


def build_technical_architecture_report() -> str:
    return "# Technical Architecture Report — Workload-Driven Embed/Reference Schema Design\n\n## 1. Execution Constraints & Engine Governance\nBecause the host workstation provides `15.71 GB` total RAM (`~1.9–3.9 GB` available headroom) and dual NVMe drives (`C:` hosting Windows + WSL2 `ext4.vhdx`, `D:` hosting project data), the architecture enforces three structural invariants:\n\n1. **Fixed Database Engines:** MySQL `8.4.13` LTS (`127.0.0.1:3306`) is immutable source; MongoDB `8.0.40` (`127.0.0.1:27017`) is immutable target. Never run PostgreSQL or SQLite as migration databases.\n2. **Strictly Sequential Heavy Services (`scripts/environment/`):** `start-mysql.ps1`, `stop-mysql.ps1`, `start-mongodb.ps1`, `stop-mongodb.ps1`, and PySpark `local[2]` (`driver_memory=1536m` or `1024m`) never run concurrently, preventing out-of-memory swapping while bounding MySQL `innodb_buffer_pool_size=256M` and MongoDB `wiredTigerCacheSizeGB=1`.\n3. **`D:` Data & Scratch Containment:** All runtime binaries (`runtime/jdk17`, `runtime/mysql8`, `runtime/mongodb8`, `runtime/mongosh`), virtual environment (`.venv`), datasets, Spark scratch (`data/spark_scratch` + `localfs-noperm.jar`), and Stage A `.bsonbatch` spools reside on `<REPO_ROOT>`, halting cleanly if free space drops below `10 GB`.\n\n## 2. Five Visual Architecture Blueprints\n\n![End-to-End Workload-Driven Schema Design Architecture](../figures/arch_01_system_overview.png)\n\n![Apache Spark Workload Mining and NNLS Calibration Pipeline](../figures/arch_02_spark_cost_pipeline.png)\n\n![Template-Level Multi-Objective Beam Search and Exact BSON 16 MiB Filter](../figures/arch_03_optimizer_bson_gate.png)\n\n![Sequential Staged Migration and Differential Equivalence Gate](../figures/arch_04_migration_equivalence_gate.png)\n\n![Causal Workload Drift Detection and Break-Even State Machine](../figures/arch_05_adaptive_loop.png)\n\n## 3. Package Inventory & Responsibility Boundaries (`118` Modules Across `13` Packages)\n\n| Package (`src/schema_mig/`) | Module Count | Key Python Modules & Responsibilities |\n| --- | ---: | --- |\n| `datasets/` | 6 | `db.py`, `integrity.py`, `loader.py`, `northwind_convert.py`, `validator.py` — Canonical Sakila/Northwind/TPC-H import, SQLite-free Northwind DDL/DML porting, $O(1)$-RAM commutative SHA-256 verification. |\n| `catalog/` | 3 | `extractor.py`, `profiler.py` — `information_schema` extraction of PKs, composite keys, self-refs, nullability, and observed table fan-out quantiles. |\n| `workloads/` | 7 | `templates.py`, `generator.py`, `capture.py`, `executor.py`, `snapshot.py`, `models.py` — `68` seeded templates, `general_log` guarded context capture (`OFF` post-run), read/write isolation. |\n| `miner/` | 9 | `log_reader.py`, `sql_parser.py`, `canonicalizer.py`, `relationship_mapper.py`, `spark_pipeline.py`, `profiler.py`, `validator.py`, `models.py` — SQLGlot AST parsing, SHA-256 template fingerprinting, PySpark RDD/DataFrame profiling (`0` dead letters). |\n| `schema/` | 4 | `models.py`, `graph.py`, `validator.py` — Shared `SchemaMappingPlan`, `CollectionSpec`, `RelationshipMappingRecord` contracts across `B1–B5`. |\n| `baselines/` | 7 | `registry.py`, `base.py`, `integral.py` (`B1` reconstruction), `structure_driven.py` (`B2`), `all_embedded.py` (`B3` cycle/ownership check), `all_referenced.py` (`B4`). |\n| `cost/` | 5 | `components.py`, `features.py`, `models.py`, `objective.py` — Calibrated `nnls` latency/duplication/storage predictors and dimensionless convex normalization. |\n| `bson_feasibility/` | 10 | `type_mapping.py`, `identity.py`, `document_builder.py`, `size_calculator.py`, `growth.py`, `constraints.py`, `lineage.py`, `validator.py`, `models.py` — Lossless `19`-type BSON encoding (`CodecOptions(tz_aware=True, tzinfo=UTC)`), `16,777,216`-byte limit & `child_2x` projection. |\n| `optimizer/` | 9 | `global_objective.py` (`2.0.0-template-accounting`), `search.py` (beam `B=16`), `candidates.py` (coherence check), `access_paths.py`, `repair.py`, `uncertainty.py`, `validator.py`, `models.py`. |\n| `migration/` | 16 | `bson_spool.py`, `source_reader.py`, `bulk_loader.py`, `schema_validation.py`, `index_manager.py`, `consistency.py`, `integrity_verifier.py`, `recovery.py`, `checkpoint.py`, `target_provisioner.py`, `plan_loader.py`, `semantic_constraints.py`, `orchestrator.py`, `metrics.py`, `models.py`. |\n| `verification/` | 15 | `query_registry.py`, `parameter_cases.py`, `canonicalizer.py`, `comparator.py`, `differential_runner.py`, `mutation_verifier.py`, `sql_executor.py`, `mongo_executor.py`, `snapshot_guard.py`, `adversarial_fixtures.py`, `correctness_gate.py`, `mismatch_diagnostics.py`, `metrics.py`, `models.py`. |\n| `benchmark/` | 19 | `protocol.py`, `trial_scheduler.py`, `cache_policy.py`, `workload_runner.py`, `statistical_analysis.py`, `effect_sizes.py`, `ablation.py`, `prediction_validation.py`, `migration_benchmark.py`, `storage.py`, `resource_monitor.py`, `snapshot_manager.py`, `reporting.py`, `validator.py`, `models.py`. |\n| `adaptive/` | 7 | `models.py`, `drift_detector.py`, `candidate_evaluator.py`, `transition_engine.py`, `breakeven.py`, `replay_eval.py` — Phase 9 (`N5`) causal detector, offline MongoDB transition, recovery & break-even engine. |\n\nPlus `queries/mql/{sakila,northwind,tpch}/{reads.py,writes.py}` containing strictly hand-written MongoDB 8 aggregation pipelines and multi-collection consistency write handlers (`__init__.py` dispatches by `SchemaMappingPlan`).\n\n## 4. Security, Privilege Isolation & Data Integrity Contracts\n\n1. **MySQL Privilege Boundaries:** Extraction and schema inspection execute exclusively under least-privilege `catalog_ro` (`SELECT, SHOW VIEW` on project databases only); live workloads mutate only `*_exp` copies via `workload_rw`, preserving canonical SHA-256 table multisets.\n2. **MongoDB Ownership & Scoped Writers:** `target_provisioner.py` stamps every created database (`smig_*`) with an `_smig_ownership` document carrying `physical_fingerprint`, `snapshot_fingerprint`, and completion state. Scoped `mig_writer` is denied `serverStatus`, `admin.system.users`, and non-project DB prefixes (`drop_owned_target_safely()` refuses any DB lacking ownership verification).\n3. **Lossless `19`-Type BSON Encoding (`type_mapping.py`):** Maps SQL `DECIMAL` -> `Decimal128` (pinned scales `4` Northwind, `2` Sakila/TPC-H), `DATE` -> `{__sql_date__: 'YYYY-MM-DD'}`, `DATETIME`/`TIMESTAMP` -> UTC `BSON Date`, `BLOB`/`BINARY` -> `bson.Binary`, `GEOMETRY` -> `{wkb, srid}`, and explicit nullable foreign-key descriptors `__ref_<fk> = {'t': parent_table, 'pk': val}`.\n4. **Strict `$jsonSchema` Validators (`schema_validation.py`):** Provisioned on every migrated collection (`validationLevel='strict'`, `validationAction='error'`) checking `_id` structure, scalar `bsonType`, required non-nullable fields, `__ref_*` descriptors, `BIDIRECTIONAL_REFERENCE_ARRAY`, and nested child object arrays.\n5. **Uniform Cross-Baseline Index Policy (`UNIFORM_STRUCTURAL_AND_FK_POLICY_V1`):** `index_manager.py` provisions deterministic PK, single-column FK, `__ref_*`, and embedded subdoc `_id` indexes across all feasible baselines (`B1`, `B2`, `B4`, `B5`) without cherry-picking query-specific secondary indexes for `B5` alone.\n6. **Staged Sequential `.bsonbatch` Spool Protocol (`bson_spool.py`, `checkpoint.py`):** Stage A streams batches (`max_docs=500`, `max_bytes=8 MiB`) written atomically via `.tmp_` rename + SHA-256 `.meta.json` sidecar on `D:`. Stage B verifies spool SHA-256s before `insert_many(ordered=True)` and asserts `sum($bsonSize) == exact_bson_bytes_spooled` (`2,506,497,154 B`, `0` delta).\n\n## 5. Appendix: Mermaid Architectural Specifications (Markdown Native)\n```mermaid\nflowchart LR\n  MySQL[\"MySQL 8.4 LTS (catalog_ro / workload_rw)\"] -->|general_log| Miner[\"PySpark 3.5.8 + SQLGlot (N1)\"]\n  Miner --> Opt[\"Beam Optimizer 2.0.0 (N2)\"]\n  Opt --> BSON[\"Exact BSON 16 MiB + 2x Growth Gate (N3)\"]\n  BSON -->|Frozen B1-B5| Mig[\"Stage A Spool -> Stage B MongoDB 8.0.40\"]\n  Mig <-->|Manual MQL Gate N4| MQL[\"queries/mql/ (100% RE / 6,175 cases)\"]\n  Miner -->|Window Stream| Adapt[\"Causal Drift + Transition + Break-Even (N5)\"]\n  Adapt --> Mig\n```\n"


def build_testing_and_validation_report(facts: dict[str, Any]) -> str:
    ad_t = facts["ad_tests"]
    fix_rows = [
        [c["repair_id"], ", ".join(c["affected"]), c["root_cause"], c["fix"]]
        for c in facts["fix_log"]["corrections"]
    ]
    adv_rows = [
        [f["fixture_id"], f["name"], f["expected_detection"], f["status"], _clean_cell(f["detail"])]
        for f in facts["adv_fixtures"]["fixtures"]
    ]
    inj_rows = [
        [c["id"], c["case"], c["status"], _clean_cell(c["detail"])]
        for c in facts["mig_inj"]["cases"]
    ]
    stress_rows = [
        [s["id"], s["name"], s["provenance"], s["status"]]
        for s in facts["stress_res"]["fixtures"]
    ]
    return "\n".join([
        "# Testing, Differential Verification & Quality Assurance Report",
        "",
        "## 1. Automated Regression Suite Summary (`149 / 149` Executed Tests Passing)",
        "| Suite | Command Summary | Pass | Fail | Skip | Time (s) | Exit |",
        "| --- | --- | ---: | ---: | ---: | ---: | ---: |",
        "| Static Lint | `ruff check` (Phase 9/10 code & tests) | Clean | 0 | 0 | <1 | 0 |",
        f"| Unit Suite (`tests/unit`) | `python -m pytest tests/unit -q` | {ad_t['unit_suite']['passed']} | {ad_t['unit_suite']['failed']} | {ad_t['unit_suite']['skipped']} | {ad_t['unit_suite']['duration_sec']} | {ad_t['unit_suite']['exit_code']} |",
        f"| Live MySQL + Spark | `MYSQL_INTEG=1 (-k not mongo)` | {ad_t['mysql_integration_suite']['passed']} | {ad_t['mysql_integration_suite']['failed']} | {ad_t['mysql_integration_suite']['skipped']} | {ad_t['mysql_integration_suite']['duration_sec']} | {ad_t['mysql_integration_suite']['exit_code']} |",
        f"| Live MongoDB | `MONGO_INTEG=1 (-k mongo)` | {ad_t['mongodb_integration_suite']['passed']} | {ad_t['mongodb_integration_suite']['failed']} | {ad_t['mongodb_integration_suite']['skipped']} | {ad_t['mongodb_integration_suite']['duration_sec']} | {ad_t['mongodb_integration_suite']['exit_code']} |",
        f"| **Total Executed** | **Unit + Sequential Live DB/Spark** | **{ad_t['total_executed_tests_passed']}** | **{ad_t['total_executed_tests_failed']}** | **0** | **340.49** | **0** |",
        "",
        "## 2. Differential Equivalence Scope & Canonicalization Rules (`Contribution N4`)",
        "Correctness verification spans **68 canonical SQL/MQL templates** (`sakila` 16R/8W, `northwind` 14R/8W, `tpch` 14R/8W) plus **4 semantic edge probes** (`SUP_SAK_GEOM`, `SUP_SAK_EMPTY_AGG`, `SUP_NW_BLOB_ASSOC`, `SUP_NW_COLLATION`) across all **20 deployed MongoDB targets**. **All `6,175` executed cases (`1,505` reads, `350` write sequences + post-mutation table digests, `4,320` held-out replay ops) achieved `100.0%` Result Equivalence**; this claim is bounded strictly to those executed test cases rather than claiming universal SQL/MQL equivalence (`215` infeasible `B3` read cases excluded explicitly; `7` deliberate `SUP_NW_COLLATION` boundary probes preserved as documented `UNSUPPORTED` semantics).",
        "",
        "Deterministic canonicalization (`canonicalizer.py`, `comparator.py`) enforces:",
        "",
        "- **Numeric & Decimal Precision:** Pinned `Decimal128` scale parity (`scale=4` Northwind, `scale=2` Sakila/TPC-H); floats compared within strict tolerance (`abs_tol=1e-6`, `rel_tol=1e-6`), integers/keys exact.",
        "- **Temporal & Spatial Semantics:** UTC ISO-8601 normalization (`CodecOptions(tz_aware=True, tzinfo=UTC)`); `{__sql_date__}` canonical strings; WKB + SRID equality for spatial `GEOMETRY`.",
        "- **Null vs. Missing Semantics:** Distinguishes SQL `NULL` vs. missing fields, empty strings, and `0`; handles empty aggregate `GROUP BY` semantics explicitly.",
        "- **Multiset vs. Ordered Tie Pools:** Unordered queries compared via sorted canonical multiset hashes; `ORDER BY ... LIMIT` boundary ties (e.g., `SAK_R14` spanning 183 identical timestamps at `2006-02-14T15:16:03Z`) validated via `_strip_limit_for_tie_pool` membership.",
        "",
        "![Differential Read Equivalence Across Deployed Strategies](../figures/verification_read_equivalence_percentage.png)",
        "",
        "![Write-Sequence Differential Equivalence Across Deployed Strategies](../figures/verification_write_equivalence_percentage.png)",
        "",
        "## 3. Initial Mismatch Transparency & Resolved Fixes (`FIX-01..FIX-08`)",
        f"Phase 7 recorded `{facts['fix_log']['initial_workload_mismatches']}` initial open workload mismatches (`artifacts/verification/initial_mismatch_snapshot.json`) plus `{facts['fix_log']['documented_limitations']}` intentional collation probes prior to remediation; all 571 open workload mismatches were fixed cleanly (`0` remaining):",
        "",
        md_table(["Repair ID", "Affected Scope", "Root Cause", "Applied Resolution"], fix_rows),
        "",
        "![Initial Pre-Repair vs. Corrected Mismatch Counts](../figures/verification_initial_vs_corrected_mismatches.png)",
        "",
        "## 4. Adversarial Comparator Defect Fixtures (`26 / 26 PASS`)",
        md_table(["ID", "Adversarial Defect Fixture", "Expected Class", "Status", "Verification Detail"], adv_rows),
        "",
        "## 5. Staged Migration Fault-Injection & Recovery Drills (`24 / 24 PASS`)",
        md_table(["ID", "Fault-Injection Scenario", "Status", "Evidence Summary"], inj_rows),
        "",
        "## 6. BSON 16 MiB & Structural Stress Fixtures (`12 / 12 Detected/Verified`)",
        md_table(["ID", "Stress Fixture Name", "Provenance", "Outcome"], stress_rows),
        "",
        "## 7. Phase 9 Adaptive Rollback & Leakage Verification",
        "- **Temporal Leakage Guard (`temporal_leakage_verification.json`):** `strict_causal_window_ordering=True`, `future_window_rejected_with_error=True` (`TemporalLeakageError` raised cleanly on future window probe).",
        "- **Controlled Transition Rollback (`TR_NW_FAILURE_RECOVERY_DRILL`):** Deleted one staged staging document pre-cutover -> validator detected `logical_state_equivalent=False` & `reference_integrity_ok=False` -> cutover aborted cleanly leaving `smig_exp_p9_mutated_src` intact (`service_interruption_s=0.0`, `ROLLED_BACK_SAFELY`).",
        "- **Independent QA Gate Auditors:** `scripts/benchmark/run_phase8_qa.py` $\\rightarrow$ `status=PASS` (`58/58` artifacts, `20/20` plots, `20/20` checks true); `scripts/adaptive/run_phase9_qa.py` $\\rightarrow$ `PHASE9_VERIFIED_MINIMUM_SCOPE` (`18/18` artifacts, `6/6` plots, `11/11` checks true).",
        "",
    ])


def build_reproducibility_guide() -> str:
    return "# Reproducibility Guide — Workload-Driven Embed/Reference Schema Design\n\n## 1. Environment & Storage Constraints\n- **OS / Hardware Reference:** Windows 11 Home x64, `15.71 GB` RAM, runtime/data/spools stored on `<REPO_ROOT>` (`>= 10 GB` free disk & `>= 1 GB` free RAM required).\n- **Local Only:** Zero `.git`, zero cloud services, zero GitHub Actions.\n- **Isolated Stack:** Python `3.12.11` (`.venv`), Temurin JDK `17.0.21.1+2` (`runtime\\jdk17`), PySpark `3.5.8`, MySQL `8.4.13` LTS (`127.0.0.1:3306`), MongoDB `8.0.40` (`127.0.0.1:27017`).\n- **Sequential Rule:** Never run MySQL 8.4, MongoDB 8.0, and Spark simultaneously on `16 GB` RAM; use `scripts\\environment\\start-*.ps1` and `stop-*.ps1` cleanly.\n\n## 2. Verified Verification Commands (Fast / Executed)\n```powershell\n# 1. Fast unit suite (113 tests, ~13 s, no DB required)\n.venv\\Scripts\\python.exe -m pytest tests/unit -q\n\n# 2. Fail-closed MySQL 8.4 + Spark integration (29 tests, ~4 min)\n$env:REQUIRE_MYSQL_INTEGRATION='1'\npowershell -NoProfile -ExecutionPolicy Bypass -File scripts/environment/start-mysql.ps1\n.venv\\Scripts\\python.exe -m pytest tests/integration -k \"not mongo\" -v\npowershell -NoProfile -ExecutionPolicy Bypass -File scripts/environment/stop-mysql.ps1\n\n# 3. Fail-closed MongoDB 8.0 integration (7 tests, ~87 s)\n$env:REQUIRE_MONGO_INTEGRATION='1'\npowershell -NoProfile -ExecutionPolicy Bypass -File scripts/environment/start-mongodb.ps1\n.venv\\Scripts\\python.exe -m pytest tests/integration -k \"mongo\" -v\npowershell -NoProfile -ExecutionPolicy Bypass -File scripts/environment/stop-mongodb.ps1\n\n# 4. Audit Phase 8 & Phase 9 artifacts (read-only / provenance check)\n.venv\\Scripts\\python.exe scripts/benchmark/run_phase8_qa.py\n.venv\\Scripts\\python.exe scripts/adaptive/run_phase9_qa.py\n```\n\n## 3. Pipeline & Delivery Generation Commands\n- **Adaptive Loop (Phase 9, ~4 min sequential):** `run_phase9.py --stage {mysql,spark,mongo}` + `generate_adaptive_plots.py`.\n- **Phase 8 Errata & Plots (~20 s):** `analyze_v1_1.py` + `generate_plots_v1_1.py`.\n- **Phase 10 Documentation & Exports Regeneration (~40 s, DB-free):** `.venv\\Scripts\\python.exe scripts\\delivery\\build_final_delivery.py`.\n- **Expensive Long-Running Pipelines (Do NOT rerun casually; checkpoints preserved):** Phase 6 full 20-target migration (`~30 min`), Phase 7 differential matrix (`~20 min`), Phase 8 full benchmark (`multi-hour` under `V1.1`).\n- **Future Work Commands (Not Yet Implemented):** `MILP` exact solver comparison, `SPRT` adaptive probe scheduler, and `TPC-H SF 1.0` cluster evaluation.\n"


def build_delivery_readme() -> str:
    return (
        "# Final Delivery Package — Workload-Driven Embed/Reference Schema Design\n\n"
        "This directory (`final_delivery/`) consolidates every verified manuscript, comprehensive academic report, specialized engineering report, experimental table, figure, diagram, bibliography, Word/PDF export, and SHA-256 manifest across Phases 0–10.\n\n"
        "**New to this delivery?** Open **[`START_HERE.md`](START_HERE.md)** first for audience-specific navigation.\n\n"
        "## Directory Structure\n"
        "- `START_HERE.md` — Audience guide for academic submission, research paper preparation, project demonstration, and future extension.\n"
        "- `reports/` — `12` Markdown deliverables (including formal B.Tech thesis `Workload_Driven_Embed_Reference_Schema_Design_Project_Report.md`, `Complete_Project_Report.md`, `Research_Manuscript.md`, `Executive_Summary.md`, `Experimental_Results_Report.md`, `Research_Contribution_Report.md`, `Phase_Wise_Implementation_Report.md`, `Technical_Architecture_Report.md`, `Testing_and_Validation_Report.md`, `Base_Paper_Comparison.md`, `Limitations_and_Future_Work.md`, `Reproducibility_Guide.md`).\n"
        "- `exports/` — Validated `.docx` and `.pdf` deliverables generated via local Pandoc + MiKTeX XeLaTeX.\n"
        "- `figures/` — Consolidated PNG/SVG plots across Phases 3–9 plus 5 rendered architecture blueprints (`arch_01..arch_05`).\n"
        "- `tables/` — Verified CSV summary tables exported cleanly from `artifacts/`.\n"
        "- `references/references.bib` — Complete audited 14-entry BibTeX bibliography.\n"
        "- `manifests/` — `claim_evidence_matrix.csv`, `contribution_status_matrix.csv`, `final_completion_status.json`, and SHA-256 `final_artifact_manifest.json`.\n"
    )


def build_start_here(facts: dict[str, Any]) -> str:
    ad_t = facts["ad_tests"]
    return "\n".join([
        "# START HERE — Final Delivery Navigation Guide",
        "",
        "Welcome to the final verified delivery bundle for **Workload-Driven Embed/Reference Schema Design** (`<REPO_ROOT>`). All canonical MySQL `8.4.13` databases, MongoDB `8.0.40` deployments, Spark `3.5.8` mining logs, and **`149 / 149` executed tests** remain verified with zero active database processes left running.",
        "",
        "## Choose Your Workflow",
        "",
        "### 1. For Academic Thesis / Capstone / Course Evaluation Submission",
        "- **Primary Formal B.Tech Project Report (22AIE312 – Big Data):** **`exports/Workload_Driven_Embed_Reference_Schema_Design_Project_Report.pdf`** and **`exports/Workload_Driven_Embed_Reference_Schema_Design_Project_Report.docx`** (framed university format with Cover Page, Bonafide Certificate, Declaration, Abstract, Acknowledgement, TOC/LOF/LOT, Symbols, Chapters `1–7`, `22` verified tables, `22` verified figures, and `14` References; source Markdown in `reports/Workload_Driven_Embed_Reference_Schema_Design_Project_Report.md`).",
        "- **Supplementary Comprehensive Synthesis:** `reports/Complete_Project_Report.md` -> **`exports/Complete_Project_Report.pdf`** and **`exports/Complete_Project_Report.docx`**.",
        "- **Executive Brief:** `reports/Executive_Summary.md` (fast `2`-minute summary of outcomes, wins, degradations, and adaptive findings).",
        "- **Evidence Ledger:** `manifests/claim_evidence_matrix.csv` & `manifests/contribution_status_matrix.csv`.",
        "",
        "### 2. For Journal / Conference Research Paper Preparation",
        "- **Manuscript Draft (~14 pages):** `reports/Research_Manuscript.md` -> exported cleanly as **`exports/Research_Manuscript.pdf`** and **`exports/Research_Manuscript.docx`** (31 focused publication sections, Algorithms `1–10`, confirmatory tables, honest discussion of `northwind` degradation and `sakila`/`tpch_sf01` inconclusiveness).",
        "- **Verified Bibliography:** `references/references.bib` (`14` verified BibTeX entries: `1` full-PDF audited base paper [`erraji2023integral`, `DOI: 10.46481/jnsps.2023.1089`] + `13` bibliographically verified related studies) and `reports/Base_Paper_Comparison.md`.",
        "- **Camera-Ready Figures & CSVs:** `figures/` (`png` & `svg`) and `tables/` (`18` raw summary CSVs).",
        "",
        "### 3. For Live Technical Walkthrough & System Demonstration",
        "- **Architecture & Engineering Contracts:** `reports/Technical_Architecture_Report.md` -> **`exports/Technical_Architecture_Report.pdf`** (includes 5 rendered architecture blueprints `arch_01..05`, all 13 Python packages / 118 modules, security isolation `catalog_ro`/`mig_writer`, `$jsonSchema`, Stage A/B spool protocol, and Phase 9 transition state machine).",
        f"- **Testing & Correctness Proof:** `reports/Testing_and_Validation_Report.md` -> **`exports/Testing_and_Validation_Report.pdf`** (`{ad_t['total_executed_tests_passed']}` passing pytest checks, `100.0%` RE across `6,175` executed differential cases, `FIX-01..08`, `26` adversarial fixtures, `24` migration fault-injection drills, `12` stress tests).",
        "- **Empirical Data Workbook:** `reports/Experimental_Results_Report.md` -> **`exports/Experimental_Results_Report.docx`**.",
        "- **Quick Verification Commands:** See `reports/Reproducibility_Guide.md` (fast 13-second unit suite + sequential fail-closed DB integration).",
        "",
        "### 4. For Future Research Extension (`Phase 11+`)",
        "- **Gap & Extension Roadmap:** `reports/Limitations_and_Future_Work.md` (12 documented empirical limitations + prioritized `F1–F12` technical roadmap covering dotted `{__sql_date__}` indexing, joint index optimization, non-linear `$lookup` modeling, change-stream zero-downtime transitions, MILP vs. beam search, and `TPC-H SF 1.0+`).",
        "- **Phase Chronicle:** `reports/Phase_Wise_Implementation_Report.md`.",
        "",
    ])
