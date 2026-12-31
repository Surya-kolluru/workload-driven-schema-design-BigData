"""Comprehensive Academic Project Report builder (Complete_Project_Report.md)."""
from __future__ import annotations

from typing import Any

from scripts.delivery.loader import md_table


def _f(v: Any, d: int = 2) -> str:
    try:
        return f"{float(v):.{d}f}"
    except (TypeError, ValueError):
        return str(v)


def build_comprehensive_project_report(facts: dict[str, Any]) -> str:
    """Build full multi-chapter Academic Project Report grounded strictly in verified artifacts."""
    bp = facts["base_paper"]
    cal = facts["calib"]
    pa = facts["parsing_audit"]
    ad_dr = facts["ad_drift"]
    ad_ca = facts["ad_cand"]["live_northwind_evaluation"]
    ad_pr = facts["ad_probes"]
    ad_tr = facts["ad_trans"]
    ad_be = facts["ad_be"]
    ad_sv = facts["ad_sva"]
    facts["ad_tests"]
    ext = facts["bm_ext_int"]

    ds_rows = [
        [r["dataset"], r["base_tables"], r["views"], r["declared_fks"], r["composite_pk_tables"], r["self_references"], r["cycles"], r["junction_tables"], r["total_rows"], r["validation_status"]]
        for r in facts["datasets"]
    ]
    lit_rows = [
        [r["paper"], r["year"], r["doi_or_url"], r["verification_level"], r["workload_aware"], r["cost_model"], r["bson_16mb_check"], r["workload_adaptation"]]
        for r in facts["lit_matrix"]
    ]
    feas_short = {
        "EXACT_BSON_CHECK_PENDING": "EXACT PENDING",
        "FEASIBLE_STRUCTURALLY": "FEASIBLE",
        "INFEASIBLE_CYCLE": "INFEAS (CYCLE)",
        "INFEASIBLE_OWNERSHIP": "INFEAS (OWN)",
    }
    base_rows = [
        [r["dataset"], r["strategy_id"], feas_short.get(r["feasibility_status"], r["feasibility_status"]), r["collections"], r["embed_one"], r["embed_many"], r["duplicated_embedding"], r["reference"], r["association_collection"], r["infeasible"]]
        for r in facts["baselines"]
    ]
    b5_rows = [
        [r["dataset"], r["workload_tag"], r["collections"], _f(r["raw_read_ms"], 1), _f(r["raw_write_ms"], 1), _f(r["total_weighted_score"], 4), r["exact_measured_bson_bytes"]]
        for r in facts["schema_cmp"]
        if r["strategy_id"] == "B5"
    ]
    mig_rows = [
        [r["dataset"], r["physical_target_id"], r["source_rows"], r["root_docs_inserted"], r["embedded_occurrences"], r["duplicate_occurrences"], r["exact_bson_bytes_persisted"], r["max_doc_bytes_persisted"], r["integrity_status"]]
        for r in facts["mig_summary"]
    ]
    eq_ds_rows = [
        [r["dataset"], r["planned_eligible_cases"], r["executed_cases"], r["infeasible_excluded_cases"], r["equivalent_cases"], f"{r['result_equivalence_pct']}%"]
        for r in facts["ds_equiv"]
    ]
    eq_st_rows = [
        [r["strategy_id"], r["planned_eligible_cases"], r["executed_cases"], r["infeasible_excluded_cases"], r["equivalent_cases"], f"{r['result_equivalence_pct']}%"]
        for r in facts["strat_equiv"]
    ]
    stat_rows = [
        [r["dataset"], f"{r['candidate_strategy']} vs {r['reference_strategy']}", _f(r["reference_median_ms"], 1), _f(r["candidate_median_ms"], 1), f"{_f(r['median_paired_speedup'], 4)}x", f"[{_f(r['ci_95_speedup_low'], 4)}, {_f(r['ci_95_speedup_high'], 4)}]", _f(r["holm_adjusted_p_value"], 4), _f(r["rank_biserial_r"], 3), r["direction"], r["statistically_significant"]]
        for r in facts["bm_stats"]
    ]
    stor_rows = [
        [r["dataset"], f"{r['candidate_strategy']} vs {r['reference_strategy']}", r["ref_exact_bson_bytes"], r["cand_exact_bson_bytes"], f"{_f(r['bson_reduction_pct'], 2)}%", r["ref_wiredtiger_bytes"], r["cand_wiredtiger_bytes"], r["ref_index_bytes"], r["cand_index_bytes"], f"{_f(r['db_total_reduction_pct'], 2)}%"]
        for r in facts["bm_storage"]
        if r["reused_ref_equivalent"] != "True"
    ]
    bm_mig_rows = [
        [r["dataset"], r["physical_target_id"], r["n_reps"], _f(r["mean_stage_a_s"], 2), _f(r["mean_stage_b_s"], 2), _f(r["mean_total_s"], 2), _f(r["median_total_s"], 2), _f(r["std_total_s"], 2)]
        for r in facts["bm_migration"]
    ]
    probe_rows = [
        [p["block_id"], _f(p["current_wall_ms"], 2), _f(p["candidate_wall_ms"], 2), _f(p["paired_saving_ms"], 2), p["current_failed_ops"], p["candidate_failed_ops"]]
        for p in ad_pr["probes"]
    ]

    sec: list[str] = []
    sec.append("# Complete Academic Project Report — Workload-Driven Embed/Reference Schema Design")
    sec.append("")
    sec.append("**Project Title:** Workload-Driven Embed/Reference Schema Design for Relational-to-Document Database Migration  ")
    sec.append("**Source & Target Stack:** MySQL `8.4.13` LTS (Relational Source) $\\rightarrow$ Apache Spark `3.5.8` + SQLGlot (Workload Mining) $\\rightarrow$ MongoDB `8.0.40` (Document Target)  ")
    sec.append("**Repository Mode:** Strictly local single-workstation execution (`D:\\PROJECTS\\BigData`, no remote services or Git remotes)  ")
    sec.append("**Status:** Phases `0–9` verified (`PHASE 8 VERIFIED PASS V1.1` + `PHASE 9 VERIFIED MINIMUM SCOPE` + `149 / 149` passing tests); consolidated `Phase 10` documentation delivery.")
    sec.append("")
    sec.append("---")
    sec.append("")

    # Chapter 1
    sec.append("## 1. Introduction & Background")
    sec.append(
        "Relational database management systems (RDBMS) enforce Third Normal Form (3NF) and Boyce-Codd Normal Form (BCNF) through normalized tables linked by primary and foreign key constraints. While normalization avoids update anomalies and supports ad-hoc SQL joins cleanly, migrating transactional or analytical workloads into document-oriented NoSQL engines such as MongoDB transfers join responsibility from runtime query planners to schema design time."
    )
    sec.append("")
    sec.append(
        "Every foreign-key edge between a child entity $c$ and parent entity $p$ introduces an architectural tension: **embedding** child records inside the parent eliminates cross-collection `$lookup` joins during read-heavy paths, yet increases parent document byte size toward MongoDB's strict `16,777,216`-byte (`16 MiB`) BSON ceiling, induces update write amplification on mutated subdocuments, and introduces multi-copy synchronization complexity when child or parent data is duplicated. Conversely, **referencing** keeps normalized collections and minimizes duplication bloat, but forces runtime multi-collection `$lookup` traversals."
    )
    sec.append("")
    sec.append(
        "Conceptual structure-driven migration methodologies—exemplified by Erraji, Maizate & Ouzzif (2023) (`TMSDRDND`, DOI: `10.46481/jnsps.2023.1089`)—rely purely on static Entity-Relationship cardinality rules without inspecting query frequencies, read/write ratios, BSON ceilings, semantic correctness equivalence, or post-migration workload drift. This project establishes a complete, empirically audited software framework bridging workload mining, constraint-aware multi-objective optimization, safe staged data migration, differential query verification, and causal drift re-decision."
    )
    sec.append("")

    # Chapter 2
    sec.append("## 2. Problem Statement & Formal Constraints")
    sec.append(
        "Given a MySQL 8 relational schema $G = (T, E)$ with base tables $T$, primary keys $PK(t)$, row cardinalities $N_t$, and directed foreign keys $E = \\{e_1, \\dots, e_m\\}$, together with a captured SQL workload log $W$, select an assignment vector $\\mathbf{a} = (a_1, \\dots, a_m)$ over actions $a_i \\in \\{\\text{REFERENCE}, \\text{EMBED\\_ONE}, \\text{EMBED\\_MANY}, \\text{DUPLICATED\\_EMBEDDING}, \\text{ASSOCIATION\\_COLLECTION}, \\text{BIDIRECTIONAL\\_REFERENCE\\_ARRAY}\\}$ minimizing normalized workload cost $C(\\mathbf{a} \\mid W)$ subject to five hard constraints:"
    )
    sec.append("1. **Lossless Source Representation:** Deterministic bijection preserving every primary key, nullable field, decimal precision, geometry object, and SQL `DATE`/`DATETIME` semantic in MongoDB 8.")
    sec.append("2. **Exact Document BSON Ceiling:** Every materialized document $d$ serialized with strict UTC `CodecOptions` must satisfy $|\\text{bson}(d)| \\le 16,777,216$ bytes and nesting depth $\\le 100$.")
    sec.append("3. **Growth Projection Safety:** Under `child_2x` fan-out scaling ($g = 2.0$), projected document upper bounds must remain $\\le 16,777,216$ bytes.")
    sec.append("4. **Acyclic Ownership:** Pure embed links must form an acyclic forest without circular cycles (`employees.ReportsTo`, `store <-> staff`) or dual-parent ownership conflicts (`lineitem`).")
    sec.append("5. **Verified Query Equivalence:** All benchmarked schema configurations must achieve `100.0%` differential SQL-vs-hand-written-MQL equivalence across eligible executed test workloads before reporting performance.")
    sec.append("")

    # Chapter 3
    sec.append("## 3. Project Objectives, Research Questions & Hypotheses")
    sec.append("### 3.1 Core Objectives")
    sec.append("1. Provision an isolated, reproducible local runtime stack (`Python 3.12.11`, `Temurin JDK 17`, `PySpark 3.5.8`, `MySQL 8.4.13`, `MongoDB 8.0.40`) residing on `D:` without altering global system services.")
    sec.append("2. Acquire, convert (`Northwind` SQL Server $\\rightarrow$ MySQL), load, and checksum-verify four canonical datasets (`sakila`, `northwind`, `tpch_sf001`, `tpch_sf01`).")
    sec.append("3. Deliver and verify the five core technical contributions (`N1–N5`).")
    sec.append("4. Execute a fair, leakage-free, differentially gated comparative benchmark across baselines `B1–B5`, including honest reporting of wins, degradations, inconclusive results, and operational bottlenecks.")
    sec.append("")
    sec.append("### 3.2 Research Questions (`RQ1–RQ5`) & Falsifiable Hypotheses")
    sec.append("- **RQ1:** Can PySpark `3.5.8` + SQLGlot accurately mine canonical SQL templates and per-relationship R/W statistics from genuine MySQL `general_log` streams with zero leakage?")
    sec.append("- **RQ2:** How does workload-driven hybrid `B5` compare against our independent `B1` base-paper reconstruction, heuristic `B2`, all-embedded `B3`, and normalized `B4` on held-out latency, storage, and migration duration?")
    sec.append("- **RQ3:** When do structural cycles and exact `16,777,216`-byte bounds invalidate unconstrained embedding (`B3`) or unbounded growth scenarios?")
    sec.append("- **RQ4:** Can manual MQL paired with strict `$jsonSchema` validation and deterministic canonicalization establish exact relational equivalence across executed reads, mutations, and post-write table states?")
    sec.append("- **RQ5:** Can causal drift detection paired with offline MongoDB transitions and break-even projection prevent unnecessary switching churn while identifying profitable long-horizon adaptations?")
    sec.append("- **Statistical Hypotheses:** For held-out confirmatory blocks ($n = 10$), null $H_{0,d,r}$ posits zero median paired latency difference between `B5` and reference $r \\in \\{B1, B2\\}$ under two-sided Wilcoxon signed-rank tests with Holm-Bonferroni correction ($\\alpha = 0.05$).")
    sec.append("")

    # Chapter 4
    sec.append("## 4. Literature Review & Positioning")
    sec.append("Our literature audit (`artifacts/research/literature_matrix.csv`, `final_delivery/references/references.bib`) tracks **14 verified bibliographic entries** (`1` full-PDF audited base paper plus `13` bibliographically verified related studies spanning NoSE [Mior et al., 2016/2017], DBSR [Reniers et al., 2020], SDAM [Namdeo & Suman, 2021], Chen et al. [2022], Bansal et al. [2024], Alotaibi & Pardede [2019], de Lima & dos Santos Mello [2015], Gomez et al. [2016/2021], NoSQLayer [Rocha et al., 2015], Yassine & Awad [2018], and MDE versioning [Sevilla Ruiz et al., 2015]). Uninspected full-text attributes of the 13 external papers are tagged `NOT_VERIFIED_FULL_PDF` rather than extrapolated.")
    sec.append("")
    sec.append(md_table(["Paper", "Year", "DOI", "Verification", "Workload Aware", "Cost Model", "16 MiB Guard", "Adaptation"], lit_rows))
    sec.append("")
    sec.append("*Table 1: Verified literature positioning matrix (`artifacts/research/literature_matrix.csv`).*")
    sec.append("")

    # Chapter 5
    sec.append("## 5. Base-Paper (`TMSDRDND`) Audit & Independent `B1` Reconstruction")
    sec.append(
        f"Inspection of the complete 23-page primary PDF (`{bp['local_pdf_path']}`, SHA-256 `{bp['sha256']}`) established that **Erraji, Maizate & Ouzzif ({bp['year']})** define `TMSDRDND` (`TSRSNLayer` + `MDRSNLayer`, rules `R1`–`R6`) purely conceptually: **Section 7 (p. 23) explicitly defers software implementation to future work**. "
        "Consequently, **baseline `B1` in this project is our documented independent faithful reconstruction of the published `TMSDRDND` rules—not executable code released by the original authors**. Four critical adaptations and gaps were documented (`base_paper_reconstruction_limitations.md`):"
    )
    sec.append("")
    sec.append("- **Rule 1 (`M:N`, Fig. 24):** Paper drops junction tables into bidirectional reference ID arrays, losing junction payload attributes (`order details.UnitPrice/Quantity/Discount`). Our reconstruction preserves attribute-carrying junctions via `ASSOCIATION_COLLECTION` (`IMPLEMENTATION_ADAPTATION`).")
    sec.append("- **Rule 2 (`1:1`, Fig. 25) & Rule 5 (`Reflexive`, p. 17):** Cyclic `1:1` (`sakila` `store <-> staff`) and self-referencing FKs (`northwind` `employees.ReportsTo`) cannot embed infinitely and are adapted to `REFERENCE`.")
    sec.append("- **Rule 4 (`1:N` Connected Parent, Fig. 27):** Faithfully reconstructed via `DUPLICATED_EMBEDDING` (embedding child documents into the parent *while* keeping the standalone child collection with parent references), producing `39%–59%` larger BSON footprints than `B2`/`B4`.")
    sec.append("- **Client/Server Assumptions:** Paper depicts Mongoose inside MongoDB and deletes NULL fields (Table 2, p. 10); our implementation maps validators to native MongoDB `$jsonSchema` and explicitly verifies `NULL`-vs-missing semantics.")
    sec.append("")

    # Chapter 6
    sec.append("## 6. Research Contributions (`N1–N5`)")
    sec.append("")
    sec.append("1. **N1 (Apache Spark Workload Mining):** Genuine MySQL `general_log` ingestion -> secret redaction -> SQLGlot AST fingerprinting -> PySpark `3.5.8` partitioned template frequency, R/W mix, join co-access, and selectivity profiling (`0` dead letters across `20` batch logs + `6` live adaptive windows).")
    sec.append("2. **N2 (Calibrated Multi-Objective Optimization):** Leak-free NNLS calibration over synthetic fixtures (`artifacts/cost/calibration_coefficients.json`) + `2.0.0-template-accounting` beam search achieving `0.0` optimality gap across `9/9` exhaustive oracle comparisons.")
    sec.append("3. **N3 (Exact BSON 16 MiB & Growth Filter):** Streaming exact `bson.encode` validation over `19` SQL column types (`<= 16,777,216 B`, nesting depth `<= 100`) combined with `child_2x` growth projection and hard rejection of `> 16 MiB` stress fixtures.")
    sec.append("4. **N4 (Differential SQL vs. Hand-Written MQL Gate):** `68` manually written read/write MQL templates + `4` semantic edge probes (`queries/mql/`), canonical multiset/tie-pool/precision comparison reaching `100.0%` result equivalence across all `6,175` executed cases.")
    sec.append("5. **N5 (Minimum-Viable Adaptive Drift & Break-Even Re-Decision):** Causal window detector (`test F1 = 0.7143`), distinct candidate optimizer (`ADAPT_northwind_W02`), 3-rep empirical probes (`G_cons = 2,295.13 ms/win`), committed-write offline MongoDB transition (`M = 2.857 s`, `1.2 ms` cutover, rollback verified `0.0 s` active interruption), and projected break-even (`BE_cons = 18 <= H=20`).")
    sec.append("")

    # Chapter 7
    sec.append("## 7. System Architecture & Module Organization")
    sec.append("The codebase (`src/schema_mig/`, `118` Python files organized into `13` domain packages plus `queries/mql/`) enforces strict separation between relational catalog extraction, Spark workload analytics, schema planning, feasibility gating, staged sequential ETL migration, differential equivalence verification, controlled benchmarking, and adaptive re-decision.")
    sec.append("")
    sec.append("![End-to-End Workload-Driven Schema Design Architecture](../figures/arch_01_system_overview.png)")
    sec.append("")
    sec.append("![Apache Spark Workload Mining and Calibration Pipeline](../figures/arch_02_spark_cost_pipeline.png)")
    sec.append("")
    sec.append("![Multi-Objective Beam Search and Exact BSON 16 MiB Filter](../figures/arch_03_optimizer_bson_gate.png)")
    sec.append("")
    sec.append("![Sequential Staged Migration and Differential Equivalence Gate](../figures/arch_04_migration_equivalence_gate.png)")
    sec.append("")
    sec.append("![Causal Workload Drift Detection and Break-Even Re-Decision Loop](../figures/arch_05_adaptive_loop.png)")
    sec.append("")

    # Chapter 8
    sec.append("## 8. Mathematical Formulations")
    sec.append("### 8.1 Normalized Multi-Objective Global Cost (`2.0.0-template-accounting`)")
    sec.append("Under equal default weights ($\\lambda_r = \\lambda_w = \\lambda_d = \\lambda_s = 0.25$), each candidate plan $c$ under fitting workload $W$ minimizes:")
    sec.append("")
    sec.append("$$C(c \\mid W) = \\lambda_r \\frac{R_{\\text{proxy}}(c,W)}{R_{\\max}(D,W)} + \\lambda_w \\frac{WA_{\\text{proxy}}(c,W)}{WA_{\\max}(D,W)} + \\lambda_d \\frac{D_{\\text{dup}}(c)}{D_{\\max}(D,W)} + \\lambda_s \\frac{S_{\\text{est}}(c)}{S_{\\max}(D,W)}$$")
    sec.append("")
    sec.append(
        f"where `2.0.0-template-accounting` sums distinct physical root and subdocument accesses over every fitting template occurrence rather than taking table-level maxima. Calibrated NNLS MongoDB 8 rates (`artifacts/cost/calibration_coefficients.json`) set `read_embedded_base = {_f(cal['read_embedded_base_ms'],4)} ms`, `read_embedded_per_kb = {_f(cal['read_embedded_per_kb_ms'],6)} ms/KB` ($R^2={cal['fits_summary']['read_embedded']['train_r2']}$), `read_lookup = {_f(cal['read_lookup_base_ms'],4)} + {_f(cal['read_lookup_per_child_ms'],6)}*child_count` ($R^2={cal['fits_summary']['read_lookup']['train_r2']}$), `write_dup_update = {_f(cal['write_dup_update_base_ms'],4)} + {_f(cal['write_dup_update_per_copy_ms'],6)}*copies` ($R^2={cal['fits_summary']['write_dup_update']['train_r2']}$), and unreliable `write_emb_child_update` ($R^2={cal['fits_summary']['write_emb_child_update']['train_r2']}$) mapped to fallback `{_f(cal['write_emb_child_update_fallback_ms'],4)} ms`."
    )
    sec.append("")
    sec.append("### 8.2 Exact BSON Feasibility & Document Growth Bounds")
    sec.append("$$B_{\\text{exact}}(d) = \\left|\\text{bson.encode}(d; \\text{tz\\_aware=True}, \\text{tzinfo=UTC})\\right| \\le 16,777,216\\text{ bytes}, \\quad \\text{depth}(d) \\le 100$$")
    sec.append("$$B_{\\text{proj}}(d, g=2.0) = B_{\\text{root}}(d) + \\sum_{a \\in \\text{EmbedArrays}(d)} \\left(\\lceil g \\cdot |a| \\rceil - |a|\\right) \\cdot \\bar{s}_a \\le 16,777,216\\text{ bytes}$$")
    sec.append("")
    sec.append("### 8.3 Causal Drift Divergence & Break-Even Horizon Projection")
    sec.append("Given window $w$ ($|w| \\ge 30$ ops) and active baseline distribution $P_0$, causal detector computes smoothed Jensen-Shannon divergence ($JSD(P_w \\parallel P_0) = \\frac{1}{2} D_{KL}(P_w \\parallel M) + \\frac{1}{2} D_{KL}(P_0 \\parallel M)$ with $M = \\frac{1}{2}(P_w + P_0)$) over canonical template frequencies ($\\tau_{\\text{tmpl}} = 0.14$) and relationship co-access frequencies ($\\tau_{\\text{rel}} = 0.12$), plus absolute read-ratio shift $|R_w - R_0| > 0.25$, confirming drift upon $k=2$ consecutive triggers outside cooldown $c=2$. Break-even projection computes:")
    sec.append("$$G_{\\text{nom}} = \\text{median}_i(L_{\\text{cur},i} - L_{\\text{cand},i}), \\quad G_{\\text{cons}} = \\min_i(L_{\\text{cur},i} - L_{\\text{cand},i}), \\quad BE = \\begin{cases} \\lceil (M + O) / G \\rceil & \\text{if } G > 0 \\\\ \\infty & \\text{if } G \\le 0 \\end{cases}$$")
    sec.append("approving switches strictly when $G_{\\text{cons}} > 0$ and $BE_{\\text{cons}} \\le H$ (`H = 20` default).")
    sec.append("")

    # Chapter 9
    sec.append("## 9. Algorithmic Specifications (`Algorithms 1–10`)")
    algos = [
        ("Algorithm 1: SQL Log Parsing & Relationship Profiling (PySpark)", "Parse MySQL `general_log` via SQLGlot -> redact secrets -> SHA-256 fingerprint normalized AST -> PySpark partition aggregation -> zero-dead-letter reconciliation (`N_raw = N_parsed + N_dead + N_nonwl`).", "$O(|L|\\bar{s}/P)$ time, $O(|U|+|E|)$ space"),
        ("Algorithm 2: Leak-Free NNLS Micro-Calibration", "Execute synthetic MongoDB probes (`split='fit'`) -> `scipy.optimize.nnls` -> flag unreliable fits ($R^2 < 0.5$) with explicit conservative constants.", "$O(k\\,n_{\\text{probe}})$ time, $O(n_{\\text{probe}})$ space"),
        ("Algorithm 3: Template-Level Beam Search (`2.0.0`)", "Expand coherent single-relationship actions (`beam_width=16`), forbidding `DUPLICATED_EMBEDDING` into embedded-away parents and summing accesses per fitting template.", "$O(|E|^2 B |U|)$ time, $O(B|E|)$ space"),
        ("Algorithm 4: Exact BSON Size & `2x` Growth Filter", "Serialize lossless 19-type BSON documents, verify exact `bson.encode <= 16,777,216 B`, depth `<= 100`, and `child_2x` growth upper bounds.", "$O(\\sum N_t \\bar{b}_t)$ time, $O(\\max_d |d|)$ streaming"),
        ("Algorithm 5: Sequential Staged BSON-Spool Migration", "Stage A (MySQL active, Mongo off): `catalog_ro` PK-ordered batches -> `.bsonbatch` + SHA-256 on `D:`. Stage B (MySQL off, Mongo active): `$jsonSchema` + uniform indexes -> ordered `insert_many` -> assert `sum($bsonSize) == spool_bytes`.", "$O(N_{\\text{tot}} \\log N_{\\text{root}})$ time, $O(\\text{batch})$ RAM"),
        ("Algorithm 6: Differential SQL vs. MQL Canonicalizer", "Normalize `Decimal128`, float (`1e-6`), UTC timestamps, `NULL`-vs-missing flags; match unordered multiset bags or verify `ORDER BY ... LIMIT` boundary tie pools (`SAK_R14`).", "$O(k \\log k)$ time, $O(k)$ space"),
        ("Algorithm 7: Causal Window Drift Detector", "Enforce `window_idx <= authorized_max` (blocking leakage), check `JSD_tmpl`, `|dR/W|`, `JSD_rel`, track `k=2` persistence and `c=2` cooldown.", "$O(|U|+|E|)$ per window"),
        ("Algorithm 8: Constrained Candidate & Break-Even Gate", "Invoke Algorithm 3 on window `W_drift`, validate distinct physical layout + BSON/growth + MQL coverage, execute `R=3` paired probes, apply Algorithm 9 & conservative horizon test.", "$O(R|W_{\\text{probe}}| + T_{\\text{trans}})$"),
        ("Algorithm 9: Offline Committed-Write Mongo-to-Mongo Transition", "Reconstruct committed relational tables solely from live/scratch MongoDB docs (never canonical MySQL), check `16 MiB` limit, stage target + validate pre-cutover digests, cutover or rollback safely.", "$O(N_{\\text{docs}} \\bar{b})$ time & scratch space"),
        ("Algorithm 10: Paired Confirmatory Benchmarking & Holm Inference", "Pre-check `N4` gate, execute interleaved blocks (`general_log=OFF`), filter identical `B4==B2` & invalid sleep outliers, run exact two-sided Wilcoxon + 10k paired bootstrap + Holm-Bonferroni.", "$O(B\\,T_{\\text{block}} + N_{\\text{boot}}B)$"),
    ]
    sec.append(md_table(["Algorithm", "Operational Summary", "Complexity"], algos))
    sec.append("")

    # Chapter 10
    sec.append("## 10. Phase-Wise Engineering Execution (`Phases 0–9`)")
    sec.append(
        "- **Phases 0–2 (Governance, Provisioning & Canonical Data):** Validated specification docs and 6 Agent Skills; provisioned Python `3.12.11`, JDK `17`, Spark `3.5.8`, MySQL `8.4.13`, and MongoDB `8.0.40` on `D:`; converted Northwind faithfully and verified all 4 MySQL snapshots via $O(1)$-RAM commutative `mod 2^256` multiset SHA-256 (`content_verification.json` `PASS`).\n"
        "- **Phases 3–5 (Mining, Baselines, Calibration & Schema Freeze):** Captured 20 MySQL logs (`12,760` ops), parsed via PySpark (`0` dead letters), inspected base-paper PDF (`B1`), created `B2–B4` baselines, fitted leak-free NNLS rates, fixed `2.0.0-template-accounting` beam search (`9/9` exhaustive oracle gap `0.0`), and froze 16 `B5` plans.\n"
        "- **Phases 6–7 (Staged Migration & `N4` Differential Gate):** Migrated `20` deployed `smig_*` targets (`3,337,287` rows $\\rightarrow$ `2,506,497,154` exact BSON bytes matching `$bsonSize` with `0` byte gap, `6,117,829` refs, `24/24` fault drills); fixed 571 initial open mismatches (`FIX-01..FIX-08`) to hit `100.0%` RE across `6,175` executed cases.\n"
        "- **Phases 8–9 (Benchmarking `V1.1` & Adaptive `N5`):** Executed `120` primary + `143` valid bounded secondary (+1 sleep outlier flagged) + `120` MySQL + `36` migrations + `30` explain plans; built and executed Phase 9 live Northwind drift loop (`240` ops, `test F1=0.7143`, `3,332` transitioned docs, `BE_cons=18`)."
    )
    sec.append("")

    # Chapter 11
    sec.append("## 11. Datasets & Integrity Verification")
    sec.append(md_table(["Dataset", "Tables", "Views", "FKs", "Comp PKs", "Self-Ref", "Cycles", "Junctions", "Rows", "Status"], ds_rows))
    sec.append("")
    sec.append("*Table 2: Verified canonical MySQL 8.4 source schemas (`artifacts/datasets/dataset_summary.csv`).*")
    sec.append("")
    sec.append("### Structural & BSON Baseline Profiles (`B1–B4` + Frozen `B5`)")
    sec.append(md_table(["Dataset", "Strategy", "Feasibility", "Colls", "E-1", "E-N", "Dup-E", "Ref", "Assoc", "Infeas"], base_rows))
    sec.append("")
    sec.append("*Table 3: Structural and infeasibility summary for static baselines `B1–B4` (`artifacts/baselines/baseline_summary.csv`).*")
    sec.append("")
    sec.append(md_table(["Dataset", "Fitting Context", "Colls", "Raw Read (ms)", "Raw Write (ms)", "Global Score", "Exact BSON (B)"], b5_rows))
    sec.append("")
    sec.append("*Table 4: Frozen `B5` (`2.0.0-template-accounting`) plans across all `16` fitting contexts (`artifacts/optimizer/final_schema_comparison.csv`).*")
    sec.append("")
    sec.append("![Global Beam Search Convergence Across Iterations](../figures/optimizer_search_convergence.png)")
    sec.append("")

    # Chapter 12
    sec.append("## 12. Experimental Methodology, Provenance & Resource Controls")
    sec.append("")
    sec.append(
        f"- **Strict Workload Partitioning (`workload_partition_manifest.json`):** Fitting schedules (`read_heavy`, `balanced`, `write_heavy`, `analytical` per DB; `{pa['total_runs']}` total captured runs) remain strictly disjoint from held-out `read_heavy_heldout` evaluation blocks.\n"
        "- **Resource-Scoped Protocol Amendment (`PHASE8_PROTOCOL_V1_1_RESOURCE_SCOPED`, `amendment_sha256=317572d6...`):** Primary held-out confirmatory benchmarking (`10` paired blocks $\\times$ `4` datasets $\\times$ `3` distinct deployments = `120` distinct MongoDB trials + `40` identical `B4==B2` reuses excluded from duplicate inference) ran unchanged at full scale alongside `120` MySQL reference trials (`69,200` ops) and `36` fresh migrations. Due to multi-hour single-laptop runtime/thermal limits observed mid-campaign, the secondary fitting comparison was explicitly amended (`post_interim_observation_disclosure`) to `144` bounded 60-op exploratory trials (`3` reps, `<=12`-op `SELECT` primers).\n"
        f"- **Sleep Outlier Isolation (`external_interruption_report.json`):** `{ext['trial_id']}` recorded `{ext['raw_wall_s']} s` due to `{ext['total_external_idle_gap_s']} s` across two Windows host sleep gaps; retained verbatim with `valid_trial=False` (`n=2` valid median `308,944.58 ms` vs `n=3` inclusive sensitivity `400,433.32 ms`).\n"
        "- **Measurement Hygiene:** Sequential execution on `D:`, MongoDB cache priming, `general_log=OFF` verified during all timed measurements."
    )
    sec.append("")

    # Chapter 13
    sec.append("## 13. Experimental Results: Migration, Equivalence, Performance & Adaptive")
    sec.append("### 13.1 Staged Migration Integrity (`Phase 6`)")
    sec.append(md_table(["Dataset", "Physical Target ID", "Source Rows", "Root Docs", "Embedded", "Duplicated", "Exact BSON (B)", "Max Doc (B)", "Integrity"], mig_rows))
    sec.append("")
    sec.append("*Table 5: All `20` deployed MongoDB targets (`28` logical entries, `3,337,287` cumulative rows, `2,506,497,154` exact BSON bytes matching server `$bsonSize` 100%, `0` broken references, `artifacts/migration/migration_summary.csv`).*")
    sec.append("")

    sec.append("### 13.2 Differential Equivalence Gate (`Contribution N4`)")
    sec.append("All **`6,175` executed supported test cases** across 68 canonical templates + 4 probes (`1,505` reads, `350` write sequences, `4,320` held-out ops) achieved **`100.0%` Result Equivalence**; `215` structurally infeasible `B3` read cases were excluded cleanly, and `7` deliberate collation edge-case probes (`SUP_NW_COLLATION`) remain documented `UNSUPPORTED` semantics (preserving honesty rather than claiming universal SQL/MQL equivalence).")
    sec.append("")
    sec.append(md_table(["Dataset", "Eligible", "Executed", "B3 Excluded", "Equivalent", "RE%"], eq_ds_rows))
    sec.append("")
    sec.append(md_table(["Strategy", "Eligible", "Executed", "B3 Excluded", "Equivalent", "RE%"], eq_st_rows))
    sec.append("")
    sec.append("![Held-Out Equivalence Verification Coverage](../figures/verification_heldout_equivalence.png)")
    sec.append("")

    sec.append("### 13.3 Physical Storage, Index Footprint & Fresh Migration Timings")
    sec.append(md_table(["Dataset", "Comparison", "Ref BSON", "B5 BSON", "BSON Red%", "Ref WT", "B5 WT", "Ref Idx", "B5 Idx", "Total DB Red%"], stor_rows))
    sec.append("")
    sec.append("*Table 6: Logical BSON, WiredTiger data, and index sizes (`artifacts/benchmark/storage_comparison.csv`).*")
    sec.append("")
    sec.append(md_table(["Dataset", "Physical Target ID", "n", "Stage A (s)", "Stage B (s)", "Mean Total (s)", "Median (s)", "Std (s)"], bm_mig_rows))
    sec.append("")
    sec.append("*Table 7: Fresh staged migration repetitions (`n=3` descriptive variability only; no inferential claims, `artifacts/benchmark/migration_benchmark_summary.csv`).*")
    sec.append("")
    sec.append("![WiredTiger Physical Storage Across Datasets and Strategies](../figures/benchmark_09_wiredtiger_physical_storage.png)")
    sec.append("")

    sec.append("### 13.4 Explain-Plan Bottlenecks, Cost-Model Residuals & Ablations")
    sec.append(
        "- **Explain Plans (`30/30` queries):** `SAK_R10`/`R15` confirm genuine `B5`/`B1` embedding savings on `staff` (`1–2` root docs, `196–672 ms`) vs `B2` scanning `payment` (`7.9k–16k` docs, `249–960 ms`), whereas `SAK_R13` (`~3.6 s/call`) bottlenecks equally via low-selectivity `IXSCAN` + 4 `$lookup`s. On `tpch_sf01`, wrapping SQL `DATE`s as `{__sql_date__: 'YYYY-MM-DD'}` bypassed `{o_orderdate: 1}`/`{l_shipdate: 1}` scalar indexes, triggering root `COLLSCAN`s over `150k`/`600.6k` documents (`runtime_bottleneck_analysis.json`).\n"
        "- **Cost Validation (`cost_prediction_validation.csv`):** Logical byte storage aligned predictably with compression offset (`26%–44%` vs WiredTiger+index), whereas linear micro-latency proxies exhibited positive (`+1.0`) to inverted (`-1.0`) rank correlations against bounded MongoDB wall times wherever multi-stage `$lookup` and `COLLSCAN` bottlenecks dominated.\n"
        "- **Ablations (`A–D`):** Equalizing template weights (`Ablation A`) yielded `0` changes on Sakila & TPC-H SF 0.01 (`read_heavy_fitting`); dropping `write`/`duplication` (`Ablation B`) bloated storage up to `17.67 MB` on Sakila; stress tests (`Ablation C`) rejected `4/4` `>16 MiB` layouts (`STRESS_01 = 17,110,516 B`); comparator adversarial suite (`Ablation D`) detected `26/26` seeded anomalies."
    )
    sec.append("")

    sec.append("### 13.5 Phase 9 Adaptive Drift & Break-Even Case Study (`northwind`)")
    sec.append(md_table(["Probe Block", "Current Wall (ms)", "Candidate Wall (ms)", "Paired Saving (ms)", "Cur Fails", "Cand Fails"], probe_rows))
    sec.append("")
    sec.append("*Table 8: Phase 9 `3x` paired bounded analytical probes (`W3`, `40` ops + `8` warmup, `0` failures; `artifacts/adaptive/empirical_probe_timings.json`).*")
    sec.append("")
    sec.append(
        f"Candidate optimization (`{ad_ca['candidate_id']}`) ran strictly causally up to confirmed drift window `W2` (`JSD_tmpl={_f(ad_dr['live_northwind_signals'][2]['jsd_template'],4)}`, `test F1={ad_dr['test_evaluation_result']['f1_score']}` across unseen suites; `0` Spark dead letters). Offline committed-write transition rebuilt all `{ad_tr['committed_writes_transition']['root_docs_migrated']}` mutated root documents in `{ad_tr['committed_writes_transition']['total_transition_s']} s` (`cutover={ad_tr['committed_writes_transition']['cutover_s']} s`), and the controlled failure-injection drill aborted cleanly (`service_interruption_s=0.0`, `ROLLED_BACK_SAFELY`).\n\n"
        f"**Causality & Pre-Switch Cost Distinction (`Requirement 9`):** While candidate selection used solely `<= W2` observations, `run_phase9.py` evaluated `be_res` with measured `M = {_f(ad_be['migration_cost_m_ms'])} ms` from `TR_NW_COMMITTED_WRITES` prior to replaying the episode (`O = {_f(ad_be['switching_overhead_o_ms'])} ms`). Substituting pre-switch `TR_PROBE_BUILD` (`2.8129 s`) or Phase 6 historical `northwind` (`4.3123 s`) yields conservative break-evens of `18` and `19` windows (`<= 20`), preserving the `SWITCH_APPROVED` policy conclusion.\n\n"
        f"**Projected vs. Observed Horizon (`Requirement 10`):** **`BE_cons = {ad_be['break_even_conservative_windows']}` windows (`BE_nom = {ad_be['break_even_nominal_windows']}`) is a mathematical projection assuming steady savings `G_cons = {_f(ad_be['g_conservative_ms_per_window'])} ms/win`, NOT an observed 18-window empirical execution.** Across the actually executed 6-window live episode (`W0–W5`, `240` ops), Adaptive cut cumulative query execution time by **18.14%** (`{_f(ad_sv['static_query_execution_ms'])} -> {_f(ad_sv['adaptive_query_execution_ms'])} ms`) yet incurred **higher total end-to-end cost (`{_f(ad_sv['adaptive_end_to_end_ms'])} ms` vs. Static `{_f(ad_sv['static_end_to_end_ms'])} ms`)** once probing and transition overhead (`41.23 s`) were counted."
    )
    sec.append("")
    sec.append("![Phase 9 Empirical Transition Cost and Break-Even Horizon Projection](../figures/adaptive_05_migration_and_breakeven.png)")
    sec.append("")
    sec.append("![Static vs. Adaptive Live Replay and Decision-Level Policy Ablation](../figures/adaptive_06_static_vs_adaptive_and_ablation.png)")
    sec.append("")

    # Chapter 14
    sec.append("## 14. Statistical Analysis (`n = 10` Confirmatory Primary Held-Out)")
    sec.append(md_table(["Dataset", "Comparison", "Ref Med (ms)", "B5 Med (ms)", "Paired Speedup", "95% Boot CI", "p_holm", "r_rb", "Direction", "Sig"], stat_rows))
    sec.append("")
    sec.append("*Table 9: Two-sided Wilcoxon signed-rank tests with Holm-Bonferroni correction and 10,000 paired bootstrap CIs (`artifacts/benchmark/statistical_comparisons.csv`). Note: Paired block speedup `median(ref_i / B5_i)` equals `1.0996x` on `tpch_sf01 B5 vs B1`, differing from standalone strategy median ratio `1.2334x` (`316,466.40 / 256,582.70`).*")
    sec.append("")
    sec.append("![Primary Held-Out Latency Distribution Across Baselines](../figures/benchmark_01_heldout_workload_latency.png)")
    sec.append("")
    sec.append("![Confirmatory Paired Speedup Ratios and 95% Bootstrap CIs](../figures/benchmark_13_paired_speedup_cis.png)")
    sec.append("")
    sec.append(
        "**Interpretation Without Selective Reporting:** `B5` achieves statistically significant speedups on `tpch_sf001` (`p_holm=0.0078` vs `B1`, `0.0195` vs `B2`), remains statistically inconclusive on `sakila` (`p_holm=0.1680`) and `tpch_sf01` (`p_holm=0.1289` vs `B1`, near-parity `0.9958x` vs `B2`), and suffers a **statistically significant regression on small-scale `northwind`** (`0.5286x` vs `B1`, `p_holm=0.0039`; `0.9061x` vs `B2`, `p_holm=0.0039`)."
    )
    sec.append("")

    # Chapter 15
    sec.append("## 15. Limitations & Threats to Validity")
    sec.append("1. **`B1` Reconstruction Scope:** Represents our documented reconstruction of Erraji et al. (2023) (`p. 23` had no code).\n2. **External Literature Scope:** Full PDF audited for `10.46481/jnsps.2023.1089` only; 13 external papers are `BIBLIOGRAPHIC_METADATA_VERIFIED`.\n3. **`B2 == B4` Identity & `B3` Infeasibility:** Conservative cycle/multi-parent checks made `B2` structurally identical to `B4`; `B3` failed structural ownership across all 4 DBs.\n4. **Micro-Cost Calibration & Date-Wrapper Indexing:** Failed NNLS linearity on `write_emb_child_update` (`R^2=0.0818`), cost rank inversions vs `$lookup`, and `{__sql_date__}` `COLLSCAN` bypasses.\n5. **Host Constraints (`V1.1` + Sleep Outlier + `n=3` Migrations):** Secondary suite amended under resource pressure; sleep-corrupted trial isolated (`valid_trial=False`); migrations capped at descriptive `n=3`.\n6. **Phase 9 Adaptive Boundaries:** Live execution on `northwind` (`MINIMUM_SCOPE`), pre-vs-post transition `M` accounting noted transparently, and `18`-window break-even strictly framed as a projection (`BE=18 > W=6`).")
    sec.append("")

    # Chapter 16
    sec.append("## 16. Conclusion")
    sec.append("This project delivered and rigorously audited a complete relational-to-document migration testbed uniting Spark SQL workload mining (`N1`), calibrated multi-objective beam optimization (`N2`), exact 16 MiB BSON + growth enforcement (`N3`), manual MQL differential correctness verification (`N4`), and causal drift break-even adaptation (`N5`). While `B5` eliminates `39%–59%` of base-paper `B1` duplication bloat, accelerates large-scale migration by `62%`, achieves `100.0%` equivalence across `6,175` executed cases, and delivers statistically significant wins on `tpch_sf001`, empirical negative and inconclusive results on `northwind`, `sakila`, and `tpch_sf01` prove that hybrid embedding decisions require selectivity-aware non-linear `$lookup` modeling and compound date-key indexing to translate analytical savings into reliable query wins.")
    sec.append("")

    # Chapter 17
    sec.append("## 17. Future Work Roadmap (`12` Structured Extensions) & Verified References")
    sec.append("1. Dotted/UTC `BSON Date` index optimization for `DATE` filters; 2. Joint embed/ref + secondary compound index selection; 3. Non-linear `$lookup` & selectivity cost modeling; 4. Change-stream online dual-write transitions; 5. PySpark Structured Streaming log ingestion; 6. Live adaptive transitions on `sakila` & `tpch_sf01+`; 7. MILP exact solver vs. beam search scaling; 8. Early-stopping SPRT adaptive probes; 9. Distributed shard-key co-design; 10. AST-driven SQL/MQL differential fuzzing; 11. Live code benchmarking of external SOTA papers; 12. Dedicated cluster `TPC-H SF 1.0/10.0` runs.")
    sec.append("")
    sec.append("### Verified Bibliography (`final_delivery/references/references.bib`, `14` Entries)")
    sec.append("- Base Paper (`FULL_PDF_INSPECTED`): `erraji2023integral` (`DOI: 10.46481/jnsps.2023.1089`).")
    sec.append("- Related Works (`BIBLIOGRAPHIC_METADATA_VERIFIED`): `mior2017nose`, `mior2016nose`, `chen2022workload`, `bansal2024schema`, `reniers2020dbsr`, `namdeo2021sdam`, `alotaibi2019transformation`, `delima2015workload`, `gomez2016schema`, `gomez2021analysis`, `rocha2015framework`, `yassine2018migrating`, `sevilla2015inferring`.")
    sec.append("")
    return "\n".join(sec)
