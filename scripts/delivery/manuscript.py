"""Phase 10 manuscript, base-paper comparison, and limitations/future-work builders."""
from __future__ import annotations

from typing import Any

from scripts.delivery.loader import md_table


def _fmt_f(val: Any, digits: int = 2) -> str:
    try:
        return f"{float(val):.{digits}f}"
    except (TypeError, ValueError):
        return str(val)


def build_research_manuscript(facts: dict[str, Any]) -> str:
    """Build complete 31-section publication-ready Research_Manuscript.md from verified facts."""
    ds_rows = [
        [r["dataset"], r["base_tables"], r["declared_fks"], r["total_rows"], r["cycles"], r["junction_tables"], r["validation_status"]]
        for r in facts["datasets"]
    ]
    feas_short = {
        "EXACT_BSON_CHECK_PENDING": "EXACT PENDING",
        "FEASIBLE_STRUCTURALLY": "FEASIBLE",
        "INFEASIBLE_CYCLE": "INFEAS (CYCLE)",
        "INFEASIBLE_OWNERSHIP": "INFEAS (OWN)",
    }
    base_rows = [
        [
            r["dataset"],
            r["strategy_id"],
            feas_short.get(r["feasibility_status"], r["feasibility_status"]),
            r["collections"],
            r["embed_one"],
            r["embed_many"],
            r["duplicated_embedding"],
            r["reference"],
            r["association_collection"],
            r["infeasible"],
        ]
        for r in facts["baselines"]
    ]
    stat_rows = [
        [
            r["dataset"],
            f"{r['candidate_strategy']} vs {r['reference_strategy']}",
            _fmt_f(r["reference_median_ms"], 1),
            _fmt_f(r["candidate_median_ms"], 1),
            f"{_fmt_f(r['median_paired_speedup'], 4)}x",
            f"[{_fmt_f(r['ci_95_speedup_low'], 4)}, {_fmt_f(r['ci_95_speedup_high'], 4)}]",
            _fmt_f(r["holm_adjusted_p_value"], 4),
            _fmt_f(r["rank_biserial_r"], 3),
            r["direction"],
            r["statistically_significant"],
        ]
        for r in facts["bm_stats"]
    ]
    stor_rows = [
        [
            r["dataset"],
            f"{r['candidate_strategy']} vs {r['reference_strategy']}",
            r["ref_exact_bson_bytes"],
            r["cand_exact_bson_bytes"],
            f"{_fmt_f(r['bson_reduction_pct'], 2)}%",
            r["ref_wiredtiger_bytes"],
            r["cand_wiredtiger_bytes"],
            r["ref_index_bytes"],
            r["cand_index_bytes"],
        ]
        for r in facts["bm_storage"]
        if r["reused_ref_equivalent"] != "True"
    ]
    mig_rows = [
        [
            r["dataset"],
            r["physical_target_id"],
            r["n_reps"],
            r["source_rows"],
            r["exact_bson_bytes"],
            _fmt_f(r["mean_stage_a_s"], 2),
            _fmt_f(r["mean_stage_b_s"], 2),
            _fmt_f(r["mean_total_s"], 2),
            _fmt_f(r["std_total_s"], 2),
        ]
        for r in facts["bm_migration"]
    ]
    eq_rows = [
        [
            r["dataset"],
            r["planned_eligible_cases"],
            r["executed_cases"],
            r["infeasible_excluded_cases"],
            r["equivalent_cases"],
            f"{r['result_equivalence_pct']}%",
        ]
        for r in facts["ds_equiv"]
    ]
    strat_eq_rows = [
        [
            r["strategy_id"],
            r["planned_eligible_cases"],
            r["executed_cases"],
            r["infeasible_excluded_cases"],
            r["equivalent_cases"],
            f"{r['result_equivalence_pct']}%",
        ]
        for r in facts["strat_equiv"]
    ]
    lit_rows = [
        [
            r["paper"],
            r["year"],
            r["verification_level"],
            r["workload_aware"],
            r["cost_model"],
            r["bson_16mb_check"],
            r["workload_adaptation"],
        ]
        for r in facts["lit_matrix"]
    ]

    cal = facts["calib"]
    ad_dr = facts["ad_drift"]
    facts["ad_cand"]["live_northwind_evaluation"]
    facts["ad_probes"]
    ad_tr = facts["ad_trans"]
    ad_be = facts["ad_be"]
    ad_sv = facts["ad_sva"]
    facts["ad_tests"]
    facts["bm_ext_int"]

    lines: list[str] = []
    lines.append("# Workload-Driven, Constraint-Aware Embed/Reference Schema Design for Relational-to-Document Database Migration")
    lines.append("")
    lines.append("## 1. Title, Authorship & Metadata Note")
    lines.append("")
    lines.append("- **Title:** Workload-Driven, Constraint-Aware Embed/Reference Schema Design for Relational-to-Document Database Migration")
    lines.append("- **System Scope:** MySQL 8.4 LTS (`mysql_8`) $\\rightarrow$ MongoDB 8.0 (`mongodb_8`), PySpark 3.5.8 (`local[2]`), Local Reproducible Execution")
    lines.append("- **Base Paper Reference:** Abdelhak Erraji, Abderrahim Maizate, and Mohamed Ouzzif (2023), *\"An Integral Approach for Complete Migration from a Relational Database to MongoDB\"*, *Journal of the Nigerian Society of Physical Sciences*, 5(2):1089, DOI: `10.46481/jnsps.2023.1089` (locally verified full 23-page CC BY 4.0 PDF; author spelling confirmed as *Erraji*).")
    lines.append("- **Repository Governance Note:** Self-contained single-workstation research execution without external cloud services, remote repositories, or fabricated metrics. Negative, inconclusive, and resource-bounded results are reported transparently.")
    lines.append("")

    lines.append("## 2. Abstract")
    lines.append("")
    lines.append(
        "Migrating normalized relational databases into document-oriented stores such as MongoDB requires choosing, for every foreign-key relationship, between data embedding, cross-collection referencing, association collections, or selective duplicated embedding. "
        "Structure-only migration frameworks such as TMSDRDND (Erraji et al., 2023) transform entity-relationship schemas without inspecting query frequencies, write amplification, duplication storage overhead, physical BSON document size limits, or post-migration workload evolution. "
        "This paper presents an end-to-end, constraint-aware framework encompassing five technical contributions: "
        "(N1) Apache Spark (`3.5.8`) SQL log mining using SQLGlot canonicalization over genuine MySQL 8.4 general query logs (20 fitting/held-out runs totaling 12,760 operations with zero dead letters); "
        "(N2) a multi-objective embed/reference cost model combining calibrated non-negative least-squares (NNLS) read/write proxies, duplicated business bytes, and estimated logical storage under deterministic beam search with template-level accounting; "
        "(N3) exact per-document BSON validation enforced against MongoDB's hard 16,777,216-byte limit alongside 2x child growth projection; "
        "(N4) differential SQL-versus-hand-written-MQL equivalence gating spanning 68 templates plus 4 edge-case probes (achieving 100.0% result equivalence across all 6,175 eligible read, write, and held-out evaluations); and "
        "(N5) a causal, minimum-viable adaptive drift detector and empirical break-even re-decision engine with offline MongoDB-to-MongoDB committed-write transitions. "
        "Controlled comparative benchmarking across Sakila, Northwind, and TPC-H (SF 0.01 and SF 0.1; 120 primary held-out MongoDB trials, 143 valid bounded secondary trials, 120 MySQL reference runs, and 36 fresh staged migrations) demonstrates mixed, nuanced empirical evidence rather than universal dominance: "
        "proposed `B5` outperforms `B1` by up to 58.82% in exact BSON bytes and 51.96% in total physical MongoDB size on TPC-H, achieves statistically significant held-out latency speedups on `tpch_sf001` (`1.0262x` vs `B1`, `p_holm=0.0078`; `1.0075x` vs `B2`, `p_holm=0.0195`), produces statistically significant latency *degradation* on small-scale `northwind` (`0.5286x` vs `B1`, `p_holm=0.0039`) due to `$lookup` and index-path overheads under unmodeled join fan-out, and remains statistically inconclusive on `sakila` (`p_holm=0.1680`) and `tpch_sf01` (`p_holm=0.1289` vs `B1`). "
        "In adaptive live Northwind evaluation (240 MySQL-captured ops), workload drift from write-heavy to analytical reads is confirmed at `W2` with zero temporal leakage (`test F1=0.7143`), reducing query execution wall time by 18.14% (`30.46 s -> 24.93 s`) while requiring 18 conservative windows to amortize 40.46 s of probing and offline transition overhead (`2.857 s` migration, `1.2 ms` cutover lock)."
    )
    lines.append("")

    lines.append("## 3. Keywords")
    lines.append("")
    lines.append("Relational-to-Document Migration; MongoDB BSON 16 MiB Constraint; Apache Spark Workload Mining; Multi-Objective Schema Optimization; Differential SQL/MQL Testing; Concept Drift; Break-Even Re-Decision.")
    lines.append("")

    lines.append("## 4. Introduction & Motivation")
    lines.append("")
    lines.append(
        "Enterprise modernization frequently entails migrating operational or analytical schemas from normalized relational database management systems (MySQL 8) into flexible document databases (MongoDB 8). "
        "Unlike relational engines where 3NF/BCNF normalization prevents update anomalies and leaves join planning to a cost-based optimizer, document schemas physically co-locate or split related records at migration time. "
        "Embedding a frequently co-accessed one-to-many child collection inside its parent eliminates `$lookup` round-trips, yet inflates parent document sizes, duplicates nested attributes if shared across multiple parents, risks breaching MongoDB's immutable `16,777,216`-byte (`16 MiB`) BSON document limit, and induces write amplification whenever embedded fields are mutated. "
        "Conversely, all-referenced normalization (`1 table -> 1 collection`) minimizes redundancy and simplifies updates at the expense of multi-collection `$lookup` joins during analytical and OLTP read paths."
    )
    lines.append("")
    lines.append(
        "Prior rule-based literature—most notably Erraji, Maizate & Ouzzif (2023) (`TMSDRDND`)—derives MongoDB collections deterministically from relational cardinality topologies alone. Crucially, inspection of the primary PDF reveals that `TMSDRDND` provides zero executable implementation (`p. 23` defers implementation to future work), duplicates 1:N relationships with connected parents unconditionally into both parent arrays and standalone child collections (`Rule 4`, `Fig. 27`), omits payload attributes on many-to-many junctions (`Rule 1`, `Fig. 24`), and ignores query workloads, update frequencies, BSON ceilings, semantic correctness equivalence, and workload drift. "
        "We address these structural and empirical gaps with a reproducible, strictly constraint-aware engineering and evaluation testbed spanning Sakila, Northwind, and TPC-H (`SF 0.01`, `SF 0.1`)."
    )
    lines.append("")

    lines.append("## 5. Problem Definition & Formal Constraints")
    lines.append("")
    lines.append(
        "Given a source MySQL 8 schema graph $G = (T, E)$ of base tables $T$ with primary keys $PK(t)$, column types, row counts $N_t$, and directed foreign-key relationships $E = \\{e_1, \\dots, e_m\\}$ where $e_i = (c_i \\rightarrow p_i)$, together with a captured SQL workload log $W = \\{q_1, \\dots, q_n\\}$, the schema design problem selects an assignment vector $\\mathbf{a} = (a_1, \\dots, a_m)$ over mapping actions $a_i \\in \\{\\text{REFERENCE}, \\text{EMBED\\_ONE}, \\text{EMBED\\_MANY}, \\text{DUPLICATED\\_EMBEDDING}, \\text{ASSOCIATION\\_COLLECTION}, \\text{BIDIRECTIONAL\\_REFERENCE\\_ARRAY}\\}$ and collection roots $R \\subseteq T$ so as to minimize a multi-objective normalized proxy cost $C(\\mathbf{a} \\mid W)$ subject to:"
    )
    lines.append("")
    lines.append("1. **Lossless Source Representation:** Every relational tuple in every $t \\in T$ must be deterministically reconstructible from the migrated MongoDB state (`reconstruct(M(D, a)) = D`).")
    lines.append("2. **Exact Document-Level BSON Feasibility:** For every instantiated MongoDB document $d$ encoded under strict UTC `CodecOptions`, exact BSON byte length must satisfy $|\\text{bson}(d)| \\le 16,777,216$ bytes and nesting depth $\\le 100$.")
    lines.append("3. **Growth-Horizon Feasibility:** Under a projected child cardinality scaling policy ($g = 2.0\\times$ primary `child_2x`), projected maximum document byte size must satisfy $B_{\\text{proj}}(d, g) \\le 16,777,216$ bytes.")
    lines.append("4. **Acyclic Embedding Ownership:** Pure ownership embeddings (`EMBED_ONE` / `EMBED_MANY`) must form an acyclic forest without multi-parent ownership conflicts.")
    lines.append("5. **Differential Query Equivalence:** Any schema deployed to benchmarking must achieve 100% SQL-vs-hand-written-MQL equivalence across all supported read/write templates (explicitly bounded to verified canonical templates while preserving documented unsupported semantics).")
    lines.append("")

    lines.append("## 6. Research Questions & Falsifiable Hypotheses")
    lines.append("")
    lines.append("- **RQ1 (Log Mining Fidelity):** Can Apache Spark (`local[2]`) with SQLGlot AST canonicalization extract complete query templates and relationship-level R/W access profiles from genuine MySQL 8 general logs with <2% dead-letter loss and zero leakage between fitting and held-out splits?")
    lines.append("- **RQ2 (Multi-Objective & BSON Trade-offs):** To what extent does workload-driven hybrid selection (`B5`) improve held-out query latency, storage, and migration time compared to our independent reconstruction of the base paper (`B1`), structure-driven normalization (`B2`), and all-referenced (`B4`), and under what database scales or workload regimes does it fail to improve or even degrade performance?")
    lines.append("- **RQ3 (BSON Hard-Gate Necessity):** How frequently do all-embedded (`B3`) and unbounded parent growth violate structural acyclicity or the 16,777,216-byte BSON limit across real relational topologies and synthetic stress fixtures?")
    lines.append("- **RQ4 (Differential Equivalence):** Does hand-written MQL paired with strict `$jsonSchema`, `Decimal128` scale pinning, UTC timestamps, and collation matching preserve 100% relational semantics across the verified executed benchmark workloads, write mutations, and post-write table digests?")
    lines.append("- **RQ5 (Causal Drift & Break-Even Re-Decision):** Can causal window divergence detection ($JSD$, $|\\Delta R/W|$) trigger feasible candidate redesigns whose empirical paired-probe savings project break-even amortization within a planning horizon $H$?")
    lines.append("")
    lines.append(
        "**Hypotheses (Falsifiable):** Null hypotheses $H_{0,d,r}$ assert zero median paired latency difference between `B5` and reference $r \\in \\{B1, B2\\}$ on held-out workload blocks for dataset $d$ ($\\alpha = 0.05$ after Holm-Bonferroni correction across paired reference families). Rejecting $H_0$ in *either* direction (win or degradation) constitutes a valid empirical finding."
    )
    lines.append("")

    lines.append("## 7. Related Work & Verified Positioning")
    lines.append("")
    lines.append(
        "Table 1 summarizes our audited positioning across 14 publications (`references.bib`). Only Erraji, Maizate & Ouzzif (2023) received complete local 23-page full-PDF inspection; the remaining 13 related works carry `BIBLIOGRAPHIC_METADATA_VERIFIED` status with unverified full-text cells explicitly marked `NOT_VERIFIED_FULL_PDF` rather than inferred."
    )
    lines.append("")
    lines.append(md_table(["Publication", "Year", "Audit Status", "Workload Aware", "Cost Model", "16 MiB Guard", "Adaptation"], lit_rows))
    lines.append("")
    lines.append("*Table 1: Verified literature positioning (`artifacts/research/literature_matrix.csv`, `references.bib`).*")
    lines.append("")

    lines.append("## 8. Base Paper (`TMSDRDND`) Audit & Comparison")
    lines.append("")
    bp = facts["base_paper"]
    lines.append(
        f"Erraji, Maizate & Ouzzif ({bp['year']}, DOI `{bp['doi']}`) define a two-layer migration model (`TMSDRDND`): `TSRSNLayer` (normalizing relational schemas and handling null semantics) followed by `MDRSNLayer` (applying six relationship rules `R1`–`R6`, pp. 15–18). "
        f"Because the authors provide no software artifact (`p. 23` defers implementation to future work), **`B1` in this study is an independent faithful reconstruction with explicit integrity adaptations—not the original authors' executable binaries** (`artifacts/research/base_paper_reconstruction_limitations.md`). Key audit findings include: "
        "(1) *R1 lossy junction elimination* (Fig. 24 omits non-key junction attributes such as `order details.UnitPrice/Quantity/Discount`, necessitating our `ASSOCIATION_COLLECTION` adaptation); "
        "(2) *R4 mandatory duplicated embedding* (Fig. 27 pairs parent array embedding with standalone child collections, inflating Northwind/Sakila/TPC-H storage by 40%–143% relative to `B2`/`B4`); "
        "(3) *Underspecified reflexive R5* (delegating self-references without recursion cycle termination, adapted via `REFERENCE`); and "
        "(4) *Zero workload awareness, cost calibration, 16 MiB BSON checking, differential query gating, or drift re-decision*."
    )
    lines.append("")

    lines.append("## 9. System Overview & Architectural Design")
    lines.append("")
    lines.append(
        "The realized software stack (`src/schema_mig/`) is organized into ten strictly modular Python packages running inside an isolated `.venv` (CPython `3.12.11`) backed by portable Eclipse Temurin JDK `17.0.21.1+2`, PySpark `3.5.8`, MySQL `8.4.13` LTS, and MongoDB `8.0.40` (`mongosh 2.14.4`) on Windows `D:` storage. "
        "Heavy engines execute strictly sequentially via isolated service controllers (`start-mysql.ps1` / `start-mongodb.ps1`) with MySQL `general_log=OFF` enforced outside log-capture blocks and read-only (`catalog_ro`) vs. scoped write (`mig_writer`) database accounts."
    )
    lines.append("")

    lines.append("## 10. Phase-by-Phase Methodology (`Phases 1–9`)")
    lines.append("")
    lines.append(
        "Work progressed through nine verified milestones: "
        "(P1) Isolated runtime provisioning on `D:`; "
        "(P2) Deterministic dataset acquisition (`1,003,983` total rows across 45 tables, 51 declared FKs; Table 2) and independent source-to-destination content verification; "
        "(P3) Disjoint fitting/held-out SQL schedule synthesis, MySQL `general_log` capture, and PySpark SQL mining; "
        "(P4) Full PDF verification of `B1`, heuristic `B2`, infeasible `B3`, normalized `B4`, NNLS calibration on synthetic fixtures, and preliminary feature scoring; "
        "(P5) Lossless BSON document construction, exact 16 MiB + 2x growth gating, template-level `2.0.0` beam search, and exhaustive-oracle verification; "
        "(P6) Staged BSON-spool migration engine migrating 20 physical targets (`3,337,287` cumulative rows); "
        "(P7) Differential SQL-vs-hand-written-MQL verification gate; "
        "(P8) Resource-scoped (`V1.1`) comparative benchmarking, explain-plan audit, and ablations; and "
        "(P9) Causal drift detection, offline MongoDB transitions, break-even economics, and live adaptive replay."
    )
    lines.append("")
    lines.append(md_table(["Dataset", "Tables", "Declared FKs", "Total Rows", "Cycles", "Junctions", "Status"], ds_rows))
    lines.append("")
    lines.append("*Table 2: Verified canonical MySQL 8.4 source datasets (`artifacts/datasets/dataset_summary.csv`).*")
    lines.append("")

    lines.append("## 11. Contribution N1: Apache Spark SQL Workload Mining")
    lines.append("")
    pa = facts["parsing_audit"]
    lines.append(
        f"Across {pa['total_runs']} executed workloads (4 fitting + 1 held-out mix per dataset across 4 DBs, totaling 12,760 operations), genuine MySQL 8.4 `general_log` events were classified into workload, admin, connection, and ignored/unclassified buckets with 100.0% raw-to-parsed conservation and `0` dead-letter failures (`parsing_audit.json`). "
        "PySpark (`local[2]`, 1536 MB driver memory on `D:` scratch) normalizes literals to parameterized SQLGlot AST fingerprints, tracks statement R/W mixes, extracts join co-access edges and predicate selectivity cues, and outputs partitioned `query_templates.parquet` and `relationship_workload_profiles.parquet` (255 profiles, including 22 zero-access relationships). Strict provenance separation preserves `WORKLOAD_PARTITION_MANIFEST` integrity so held-out logs never leak into calibration or optimization."
    )
    lines.append("")

    lines.append("## 12. Contribution N2: Multi-Objective Cost Model & Optimization")
    lines.append("")
    lines.append("Candidate global schema plans $c$ under fitting workload $W$ minimize the dimensionless convex combination (`configs/cost_model.yaml`, equal default weights $\\lambda_r = \\lambda_w = \\lambda_d = \\lambda_s = 0.25$):")
    lines.append("")
    lines.append("$$C(c \\mid W) = \\lambda_r \\frac{R_{\\text{proxy}}(c,W)}{R_{\\max}(D,W)} + \\lambda_w \\frac{WA_{\\text{proxy}}(c,W)}{WA_{\\max}(D,W)} + \\lambda_d \\frac{D_{\\text{dup}}(c)}{D_{\\max}(D,W)} + \\lambda_s \\frac{S_{\\text{est}}(c)}{S_{\\max}(D,W)}$$")
    lines.append("")
    lines.append(
        f"Using scipy `nnls` strictly on leak-free synthetic MongoDB 8.0.40 fixtures (`artifacts/cost/calibration_coefficients.json`), calibrated coefficients were: `read_embedded_base = {_fmt_f(cal['read_embedded_base_ms'],4)} ms` ($R^2={cal['fits_summary']['read_embedded']['train_r2']}$), `read_lookup_base = {_fmt_f(cal['read_lookup_base_ms'],4)} ms` + `{_fmt_f(cal['read_lookup_per_child_ms'],4)} ms/child` ($R^2={cal['fits_summary']['read_lookup']['train_r2']}$), and `write_dup_update_base = {_fmt_f(cal['write_dup_update_base_ms'],4)} ms` + `{_fmt_f(cal['write_dup_update_per_copy_ms'],4)} ms/copy` ($R^2={cal['fits_summary']['write_dup_update']['train_r2']}$). "
        f"Notably, `write_emb_child_update` failed calibration ($R^2={cal['fits_summary']['write_emb_child_update']['train_r2']}$, marked `reliable=false`), triggering an explicit conservative fallback constant (`{_fmt_f(cal['write_emb_child_update_fallback_ms'],4)} ms`). "
        "Version `2.0.0-template-accounting` corrected `v1` max-per-table approximations by summing distinct physical root/subdoc access counts per template event. Deterministic beam search (`beam_width=16`, coherence checks preventing dangling duplicated embeddings into embedded-away parents) achieved `0.0` optimality gap across all 9 independent exhaustive-oracle verification fixtures (`exhaustive_oracle_comparison.json`)."
    )
    lines.append("")

    lines.append("## 13. Contribution N3: Exact BSON 16 MiB Limit & Growth Projection")
    lines.append("")
    lines.append(
        "Rather than approximating document lengths via average column widths, every generated schema passes a shared lossless `document_builder` (`19` mapped SQL types -> `Decimal128`, UTC `datetime`, WKB/SRID geometry, `Binary`, explicit `__ref_<fk>` descriptors) evaluated via `pymongo.bson.encode` against MongoDB's immutable hard ceiling of `16,777,216` bytes (`max_nesting_depth <= 100`). "
        "Under Phase 5's `v2` exact scan across all 10 distinct `B5` physical layouts (`16` logical contexts), max exact BSON sizes stayed well below 16 MiB (`22,544` B on Northwind, `1,428,984` B on Sakila, `24,341` B on TPC-H SF 0.01, and `214,930` B on TPC-H SF 0.1), with all `16/16` plans passing `child_2x` growth projection (worst `2x` upper bound `3,255,296` B on Sakila). Unbounded synthetic stress fixtures confirmed strict hard-limit rejection on documents exceeding `16,777,216` bytes (`STRESS_01` = `17,110,516` B -> rejected)."
    )
    lines.append("")

    lines.append("## 14. Baselines `B1–B5` & Structural Infeasibility")
    lines.append("")
    lines.append(md_table(["Dataset", "Strategy", "Feasibility Status", "Colls", "Embed-1", "Embed-N", "Dup-Embed", "Ref", "Assoc", "Infeas"], base_rows))
    lines.append("")
    lines.append("*Table 3: Structural and BSON baseline topologies (`artifacts/baselines/baseline_summary.csv`; abbreviations: `EXACT PENDING` = `EXACT_BSON_CHECK_PENDING`, `FEASIBLE` = `FEASIBLE_STRUCTURALLY`, `INFEAS (CYCLE)` = `INFEASIBLE_CYCLE`, `INFEAS (OWN)` = `INFEASIBLE_OWNERSHIP`).*")
    lines.append("")
    lines.append(
        "All-embedded `B3` was refused explicitly as structurally `INFEASIBLE` without silent fallback across all 4 datasets: cyclic FKs (`sakila`: `store<->staff`, `northwind`: `employees.ReportsTo` self-reference) and multi-parent ownership (`tpch`: `lineitem` owned by both `orders` and `partsupp`). Interestingly, heuristic `B2` converged identically to normalized `B4` (`all-referenced`) on every dataset because strict workload-independent cycle/multi-parent conservatism prevented unsafe greedy embedding, yielding identical physical fingerprints."
    )
    lines.append("")

    lines.append("## 15. Staged MySQL-to-MongoDB Migration Engine")
    lines.append("")
    lines.append(
        "To eliminate concurrent memory contention on a 15.71 GB RAM laptop, Phase 6 executed a `STAGED_BSON_SPOOL_SEQUENTIAL` pipeline: MySQL 8.4 extracts streamed via read-only `catalog_ro` (`SELECT, SHOW VIEW`) into SHA-256 checksummed binary BSON spools on `D:`, after which MySQL stops and MongoDB 8.0 (`mig_writer` scoped user) executes ordered `insert_many` batches, strict `$jsonSchema` validator provisioning, and uniform index construction (`_id`, single-col PK/FK, and `__ref_*`). "
        "Across 20 deployed `smig_*` targets covering 28 eligible logical configurations (4 excluded `B3`), `3,337,287` cumulative rows became `3,337,238` root documents (`49` purely embedded Northwind rows under `B1`) with `0` byte discrepancy against MongoDB's `$bsonSize` aggregation (`2,506,497,154` exact BSON bytes), `6,117,829` verified non-null references (`0` broken), `1,691,178` verified duplicated occurrences (`0` mismatches), and `24/24` failure-injection rollback tests passing."
    )
    lines.append("")

    lines.append("## 16. Contribution N4: Differential SQL vs. Hand-Written MQL Gate")
    lines.append("")
    lines.append(
        "Before running any latency benchmark, all 68 canonical query/mutation templates (`sakila` 16R/8W, `northwind` 14R/8W, `tpch` 14R/8W) plus 4 targeted edge-case probes were implemented **manually** in Python/PyMongo (`queries/mql/`, zero LLM or automatic SQL-to-MQL translation). "
        "Canonicalization handled unordered multiset vs. ordered `ORDER BY` bags, boundary timestamp tie pools (`SAK_R14` 183-row tie at `2006-02-14T15:16:03Z`), exact `Decimal128` scales (`FIX-05`), MySQL modified-vs-matched `UPDATE` semantics (`FIX-04`), strict `B1` array initialization (`FIX-03`), and case/accent-insensitive collation parity (`FIX-06`). "
        "After resolving all 571 initially failing open workload cases across 8 traced fixes (`FIX-01..FIX-08`), every eligible executed tuple achieved **100.0% Result Equivalence across the `6,175` evaluated workload cases** (Tables 4 & 5: `1,505/1,505` reads, `350/350` write sequences + post-mutation digests, `4,320/4,320` held-out replay operations) alongside `26/26` adversarial error fixtures. This finding bounds executed supported queries rather than claiming universal SQL/MQL equivalence: `215` structurally infeasible `B3` slots were excluded cleanly and `7` deliberate collation boundary probes (`SUP_NW_COLLATION`) remain documented `UNSUPPORTED` semantics (`semantic_limitation_report.json`)."
    )
    lines.append("")
    lines.append(md_table(["Dataset", "Eligible Cases", "Executed", "B3 Infeasible Excl.", "Equivalent", "RE%"], eq_rows))
    lines.append("")
    lines.append("*Table 4: Differential equivalence gate summary by dataset (`artifacts/verification/dataset_equivalence_summary.csv`).*")
    lines.append("")
    lines.append(md_table(["Strategy", "Eligible Cases", "Executed", "B3 Infeasible Excl.", "Equivalent", "RE%"], strat_eq_rows))
    lines.append("")
    lines.append("*Table 5: Differential equivalence gate summary by baseline strategy (`artifacts/verification/strategy_equivalence_summary.csv`).*")
    lines.append("")

    lines.append("## 17. Contribution N5: Causal Drift Detection & Break-Even Re-Decision")
    lines.append("")
    lines.append(
        "Phase 9 closed the adaptive loop under strict temporal causality (rejecting future-window access with `TemporalLeakageError`, verified `PASS`). Window $w$ is compared against active baseline $w_0$ using Jensen-Shannon divergence over template proportions ($JSD_{\\text{tmpl}} > 0.14$), read/write ratio shift ($|\\Delta R/W| > 0.25$), and relationship JSD ($JSD_{\\text{rel}} > 0.12$), requiring persistence $k=2$ consecutive windows and cooldown $c=2$. "
        "Frozen on 3 Sakila `DEV` episodes and tested on 6 unseen multi-dataset `TEST` episodes (abrupt, gradual, transient, recurring, stable, relationship shift), the detector achieved `precision=0.625, recall=0.8333, F1=0.7143`. "
        "Triggered on live Northwind drift (`W0–W1` write-heavy -> `W2–W5` analytical), candidate selection (`ADAPT_northwind_W02`) consumed strictly causal observations `<= W2` (`score 0.4052 -> 0.3811`, `max_projected=12,411 B <= 16 MiB`). Subsequent paired `W3` probes yielded `G_nom=2,555.85 ms/win` and conservative `G_cons=2,295.13 ms/win`; break-even analysis reported `M=2,857.0 ms` from the measured committed-writes transition (`TR_NW_COMMITTED_WRITES`, `3,332` root docs, `cutover=1.2 ms`)—whereas pre-switch staging (`TR_PROBE_BUILD=2.8129 s`) or Phase 6 historical `northwind` (`4.3123 s`) yield identical `SWITCH_APPROVED` outcomes (`18` or `19 <= H=20` projected windows). Crucially, **`BE_cons = 18` windows is a model projection**, not an observed 18-window run."
    )
    lines.append("")

    lines.append("## 18. Formal Algorithmic Suite (Algorithms 1–10)")
    lines.append("")
    algos = [
        ("Algorithm 1: SQL Log Canonicalization & Workload Profiling (Spark)",
         "Input: MySQL general_log + schema catalog G. Output: templates Parquet & relationship profiles JSON.",
         "Parse workload lines via SQLGlot -> normalize literals -> emit SHA-256 fingerprint -> reduce counts & R/W mix in PySpark partitions -> map join ASTs to catalog FK IDs -> verify N_raw = N_parsed + N_dead + N_nonwl.",
         "Time: $O(|L| \\cdot \\bar{s} / P)$; Space: $O(|U| + |E|)$ where $|U|$ is unique templates and $P$ Spark cores."),
        ("Algorithm 2: NNLS Multi-Objective Cost Calibration",
         "Input: Synthetic MongoDB 8 benchmark logs & sizes. Output: Calibrated rate vector theta >= 0 & reliability flags.",
         "Execute controlled embedded/lookup/duplicate/update micro-probes -> fit scipy.optimize.nnls per cost family -> evaluate held-out validation $R^2$ -> assign conservative fallback if $R^2 < 0.5$.",
         "Time: $O(k \\cdot n_{\\text{probe}})$; Space: $O(n_{\\text{probe}})$."),
        ("Algorithm 3: Template-Level Multi-Objective Beam Search (`2.0.0`)",
         "Input: Catalog G, fitting template events, weights lambda, beam width B=16. Output: Frozen optimal plan c*.",
         "Initialize beam with baseline assignments -> expand single-relationship actions -> enforce structural coherence (forbid DUPLICATED_EMBEDDING into embedded-away parents) -> aggregate read/write cost summed across distinct per-template root/subdoc occurrences -> retain top-B feasible states.",
         "Time: $O(|E|^2 \\cdot B \\cdot |U|)$; Space: $O(B \\cdot |E|)$."),
        ("Algorithm 4: Exact BSON Size & 2x Growth Feasibility Gate",
         "Input: Relational rows / sample + schema plan c + growth factor g=2.0. Output: Exact pass/fail & projected ceiling.",
         "Build canonical typed BSON docs -> call exact bson.encode -> verify bytes <= 16,777,216 and depth <= 100 -> scale embedded child array cardinalities by g -> reject immediately if any document or projection exceeds ceiling.",
         "Time: $O(\\sum_t N_t \\cdot \\bar{b}_t)$; Space: $O(\\max_d \\text{bytes}(d))$ (streaming)."),
        ("Algorithm 5: Staged BSON-Spool MySQL-to-MongoDB Migration",
         "Input: Read-only MySQL connection + frozen plan c. Output: Validated MongoDB target DB + digest receipt.",
         "Stage A (MySQL active, Mongo stopped): extract parent/child batches in deterministic PK order -> serialize BSON spools + SHA-256 on D:. Stage B (MySQL stopped, Mongo active): provision `$jsonSchema` & indexes -> bulk `insert_many` -> assert `sum($bsonSize) == spool_bytes` & 0 broken `__ref_*` links.",
         "Time: $O(N_{\\text{total}} \\log N_{\\text{root}})$; Space: $O(\\text{batch\\_size} \\cdot \\bar{b})$ RAM + $O(\\sum \\text{BSON})$ spool disk."),
        ("Algorithm 6: Differential SQL-vs-MQL Result Canonicalization",
         "Input: Typed MySQL cursor result R_sql & MQL result R_mql + spec. Output: PASS/FAIL boolean & exact first diff.",
         "Normalize Decimal128 precision, float tolerances (1e-6), UTC ISO timestamps, and NULL-vs-missing flags -> if unordered compare sorted multiset hashes; if ordered with LIMIT boundary ties verify Mongo tail belongs to SQL boundary tie pool.",
         "Time: $O(k \\log k)$ for $k$ output rows; Space: $O(k)$."),
        ("Algorithm 7: Causal Window Drift Detection",
         "Input: Window stream W_0, W_1, ..., thresholds (tau_tmpl, tau_rw, tau_rel, k=2, c=2). Output: Confirmed drift window w*.",
         "Reject if queried window timestamp precedes predecessor (leakage check) -> compute JSD_tmpl, |Delta R/W|, JSD_rel vs baseline w_0 -> increment streak if any threshold exceeded and n_ops >= min_obs -> confirm drift iff streak == k and cooldown == 0 -> reset cooldown.",
         "Time: $O(|U| + |E|)$ per window; Space: $O(|U| + |E|)$."),
        ("Algorithm 8: Constrained Adaptive Candidate & Break-Even Gate",
         "Input: Confirmed drift window profile, active DB/plan, planning horizon H=20. Output: SWITCH_APPROVED or KEEP_CURRENT.",
         "Run Algorithm 3 for W_drift -> reject if physically identical or fails Algorithm 4 or fails query coverage -> run R=3 paired bounded probes on cloned scratch DB -> compute G_cons = min(L_cur_i - L_cand_i) -> measure offline transition M -> approve iff G_cons > 0 and ceil((M+O)/G_cons) <= H.",
         "Time: $O(R \\cdot |W_{\\text{probe}}| + T_{\\text{trans}})$; Space: $O(\\text{DB size})$ scratch."),
        ("Algorithm 9: Offline Committed-Write Mongo-to-Mongo Transition",
         "Input: Live/scratch source MongoDB DB old_db + target plan c_new. Output: Cutover status & rollback guarantee.",
         "Reconstruct logical table rows strictly from persisted old_db documents (never re-reading canonical MySQL) -> compute pre-digest -> rebuild BSON docs -> check <= 16 MiB -> bulk load staging DB -> assert post-digest == pre-digest & 0 dangling refs -> cutover ownership record OR abort cleanly preserving old_db.",
         "Time: $O(N_{\\text{docs}} \\bar{b})$; Space: $O(N_{\\text{docs}} \\bar{b})$ in D: WiredTiger."),
        ("Algorithm 10: Paired Confirmatory Benchmarking & Holm Inference",
         "Input: B interleaved blocks x strategies. Output: Paired speedups, 10k bootstrap CIs, Wilcoxon & Holm p-values.",
         "Run pre-bench equivalence gate -> execute block-randomized trials with deterministic cache warmup & general_log=OFF -> exclude reused identical deployments (B2==B4) & externally interrupted invalid trials -> run exact two-sided Wilcoxon signed-rank + 10k paired bootstrap + Holm-Bonferroni correction.",
         "Time: $O(B \\cdot T_{\\text{block}} + N_{\\text{boot}} B)$; Space: $O(B \\cdot |W|)$."),
    ]
    for title, io, proc, comp in algos:
        lines.append(f"### {title}")
        lines.append(f"- **{io}**")
        lines.append(f"- **Procedure:** {proc}")
        lines.append(f"- **Complexity:** {comp}")
        lines.append("")

    lines.append("## 19. Experimental Setup & Reproducibility Controls")
    lines.append("")
    lines.append(
        "All experiments ran locally on Windows 11 (`i5-12450HX`, 15.71 GB RAM, NVMe `C:`/`D:` storage with >=10 GB free disk guard). "
        "Because exhaustive full-workload runs across all 4 secondary mixes and 4 datasets on MongoDB proved prohibitively slow for one laptop (exceeding multi-hour thermal/memory budgets), we transparently executed an explicit, SHA-256 archived **Resource-Scoped Protocol Amendment (`PHASE8_PROTOCOL_V1_1_RESOURCE_SCOPED`, `amendment_sha256=317572d6...`)**: "
        "(1) **Primary confirmatory held-out benchmark preserved untouched at full V1 scale:** 10 paired blocks x 4 datasets x 3 distinct deployments = 120 distinct MongoDB trials (+ 40 reused `B4` excluded from duplicate significance testing) paired with 120 MySQL 8.4 reference runs (69,200 ops); "
        "(2) **Secondary fitting workload-mix campaign scoped cleanly:** 48 bounded 60-op differential qualifications + 144 distinct 3-rep trials with deterministic 12-op `SELECT` warmup primers (`B4` reused cleanly). "
        "Furthermore, during automated secondary execution on `tpch_sf01`, Windows power management suspended the laptop mid-trial on `SEC_BND_tpch_sf01_analytical_fitting_B02__B1` (`13,597.7 s` total wall time containing `10,806.45 s` + `2,238.46 s` = `13,044.91 s` verified idle gaps; `external_interruption_report.json`). We preserved the raw Parquet/CSV record verbatim with `valid_trial=False` and evaluated sensitivity both excluding (`n=2`, median `308,944.58 ms`) and including (`n=3`, median `400,433.32 ms`) the outlier."
    )
    lines.append("")

    lines.append("## 20. Result Equivalence Gate Results")
    lines.append("")
    lines.append(
        "All `120/120` primary and `48/48` bounded secondary benchmark configurations passed 100.0% pre-benchmark SQL-vs-MQL equivalence with zero failed runtime operations across the 110,240 consolidated benchmark operation rows (`0` broken invariants; `7/752` tuples strictly excluded for deliberate `SUP_NW_COLLATION` mismatch demonstration and `94/752` for infeasible `B3`)."
    )
    lines.append("")

    lines.append("## 21. Primary Held-Out Latency & Throughput Results")
    lines.append("")
    lines.append(md_table(
        ["Dataset", "Comparison", "Ref Med (ms)", "B5 Med (ms)", "Paired Speedup", "95% Boot CI", "p_holm", "r_rb", "Winner", "Sig"],
        stat_rows,
    ))
    lines.append("")
    lines.append("*Table 6: Confirmatory held-out Wilcoxon signed-rank & 10,000-resample paired bootstrap results (`n=10` blocks, `artifacts/benchmark/statistical_comparisons.csv`). Note: We report exact median paired speedup `median(ref_i / B5_i)`, which differs modestly from ratio of strategy medians `median(ref) / median(B5)` (e.g., `1.0996x` paired vs `1.2334x` median-ratio on `tpch_sf01 B5 vs B1`).*")
    lines.append("")
    lines.append("![Primary Held-Out Paired Speedup Forest Plot with 95% Bootstrap CIs](../figures/benchmark_13_paired_speedup_cis.png)")
    lines.append("")
    lines.append("Crucially, results refute simplistic claims that hybrid schema selection always wins:")
    lines.append("- **Significant Positive Win (`tpch_sf001`):** `B5` outperforms `B1` (`1.0262x`, `p_holm=0.0078`) and `B2` (`1.0075x`, `p_holm=0.0195`), reducing tail bloat from `B1` redundant lineitem nesting.")
    lines.append("- **Statistically Inconclusive (`sakila`, `tpch_sf01`):** Although `B5` achieves favorable directional medians on `sakila` (`1.0215x` vs `B1`, `1.0885x` vs `B2`) and `tpch_sf01 vs B1` (`1.0996x`, median reduction `18.92%`), 10-block variance yields `p_holm = 0.1680` (`sakila`) and `0.1289` (`tpch_sf01 vs B1`); `B5 vs B2` on `tpch_sf01` is near parity (`0.9958x`, `p_holm=0.6953`).")
    lines.append("- **Statistically Significant Degradation (`northwind`):** `B5` is significantly slower than both `B1` (`0.5286x`, `-89.89%` latency increase, `p_holm=0.0039`) and `B2` (`0.9061x`, `p_holm=0.0039`).")
    lines.append("")

    lines.append("## 22. Secondary Bounded Fitting Exploration & Outlier Audit")
    lines.append("")
    lines.append(
        "Across `143` valid bounded secondary runs (`60`-op prefix, `3` reps), `B5` outperformed bloated `B1` on write-heavy workloads across Sakila (`1,096 ms` vs `3,925 ms`) and TPC-H (`134 ms` vs `200 ms`) while matching `B2` within noisy single-trial variance. On `(tpch_sf01, analytical_fitting, B1)`, `n=2` valid trials (`217.46 s`, `400.43 s`; median `308.94 s`) outpaced `B2` (`349.40 s`) while trailing `B5` (`188.85 s`); inclusive sensitivity with the sleep-interrupted trial raises `B1` median to `400.43 s` (`max=13,597.70 s`)."
    )
    lines.append("")

    lines.append("## 23. Physical Storage, Index Footprint & BSON Comparison")
    lines.append("")
    lines.append(md_table(["Dataset", "Comparison", "Ref BSON (B)", "B5 BSON (B)", "BSON Red%", "Ref WT (B)", "B5 WT (B)", "Ref Idx (B)", "B5 Idx (B)"], stor_rows))
    lines.append("")
    lines.append("*Table 7: Exact logical BSON vs WiredTiger on-disk data and index sizes (`artifacts/benchmark/storage_comparison.csv`).*")
    lines.append("")
    lines.append("Relative to base-paper `B1`, `B5` slashes exact logical BSON by **39.07% (Northwind)**, **48.14% (Sakila)**, **58.82% (TPC-H SF 0.01)**, and **58.40% (TPC-H SF 0.1)** (`357.64 MB -> 177.36 MB` total MongoDB DB size on `tpch_sf01`, a **50.41% physical reduction**). Compared with normalized `B2/B4`, `B5` trades modest selective duplication overheads (`+0.07%` to `+26.08%` logical BSON depending on dataset).")
    lines.append("")

    lines.append("## 24. Migration Performance & Stage Breakdown")
    lines.append("")
    lines.append(md_table(["Dataset", "Physical Target ID", "Reps", "Rows", "BSON Bytes", "Stage A (s)", "Stage B (s)", "Mean Total (s)", "Std (s)"], mig_rows))
    lines.append("")
    lines.append("*Table 8: Fresh end-to-end staged migration benchmarks (`artifacts/benchmark/migration_benchmark_summary.csv`; `n=3` descriptive variability only).*")
    lines.append("")
    lines.append(
        "On `tpch_sf01` (`866,602` rows), `B5` completes full staged extraction, bulk load, indexing, and verification in `312.74 s` (vs `827.06 s` for redundant `B1`, a 62.2% wall-time drop, and closely tracking `B2/B4` at `293.29 s`). Note that `n=3` repetitions establish descriptive variability rather than confirmatory hypothesis claims."
    )
    lines.append("")

    lines.append("## 25. Explain-Plan Bottleneck & Query-Path Analysis")
    lines.append("")
    lines.append(
        "Inspecting `30/30` live `explain('executionStats')` plans (`runtime_bottleneck_analysis.json`) reveals the exact mechanical causes behind primary latency outcomes: "
        "(1) **Northwind/TPC-H `$lookup` Cost vs B1 Parent Pre-Joining:** On Northwind read-heavy held-out, `B1` materialized nested order details inside `orders` (`total_bson=2.16 MB`), bypassing cross-collection joins on small hot collections, whereas `B5` favored `DUPLICATED_EMBEDDING` + references that left multi-hop `$lookup` paths slightly slower than `B2`'s compact cache footprint; "
        "(2) **Sakila `SAK_R10`/`SAK_R15` Embedding Win:** `B5`/`B1` started on `staff` (`1–2` root docs, `2` lookup records -> `196–672 ms`) vs `B2` scanning `7,990–16,044` `payment` docs (`249–960 ms`), yet `SAK_R13` dominated total batch time identically (`~3.6 s/call` via low-selectivity `IXSCAN` + 4 chained `$lookup`s); and "
        "(3) **`{__sql_date__}` Document-Wrapper Index Mismatch on TPC-H SF 0.1:** Wrapping SQL `DATE` columns as `{__sql_date__: 'YYYY-MM-DD'}` preserved lossless BSON semantics (`FIX` in Phase 5) yet bypassed scalar `{o_orderdate: 1}`/`{l_shipdate: 1}` indexes, forcing full root `COLLSCAN`s over 150,000 `orders` and 600,572 `lineitem` docs on `TPCH_R08/R09/R10/R12/R13` (`TPCH_R11` took `9.67 s` on `B1` vs `5.69 s` on `B5` and `4.68 s` on `B2`)."
    )
    lines.append("")

    lines.append("## 26. Cost-Model Validation & Residual Analysis")
    lines.append("")
    lines.append(
        "Comparing frozen `2.0.0` predicted proxy rankings against observed 60-op bounded secondary wall times (`cost_prediction_validation.csv`) highlights strong storage prediction reliability alongside imperfect micro-latency ranking transfer: "
        "exact logical storage prediction achieved consistent 26%–44% relative error vs WiredTiger+index disk sizes (due to Zstd compression and secondary B-tree index size exclusions explicitly documented in Phase 4), whereas latency rank correlations varied widely across datasets/mixes (e.g., $\\rho = +1.0$ on Northwind & Sakila analytical, yet $\\rho = -0.5$ to $-1.0$ on balanced/TPC-H read-heavy where MongoDB `$lookup` stage buffering and unindexed `{__sql_date__}` root scans dominated linear micro-calibration terms)."
    )
    lines.append("")

    lines.append("## 27. Ablation, Sensitivity & Stress-Test Studies")
    lines.append("")
    lines.append(
        "Structured ablations confirmed each design constraint's necessity: "
        "(A) **Uniform Frequency Ablation:** On Sakila and TPC-H SF 0.01 `read_heavy_fitting`, equalizing per-template weights (`N=1000`, `R=0.90`) produced `0` schema changes (`identical_to_frozen_b5=True`) because the read-heavy distribution was relatively flat across templates, demonstrating that structural co-access topology dominates when query frequencies are near-uniform; "
        "(B) **Component Removal (`96` proxy configs):** Dropping `write` or `duplication` terms on Northwind/Sakila shifted 1–5 relationships toward aggressive duplication (boosting storage up to `17.67 MB` on Sakila `read_only` vs `11.91 MB` full `B5`), whereas dropping `read` collapsed `B5` back into `B2/B4`; "
        "(C) **Stress BSON Boundary:** `4/4` oversized or unbounded growth stress fixtures (`17.11 MB` current, `>16 MiB` parent fan-out) were cleanly blocked (`constraint_rejected=True`); "
        "(D) **Adaptive Policy Ablation (`24` test replays):** `DRIFT_ONLY_SWITCH` incurred unnecessary churn (`24` drift triggers, `1` unnecessary transient switch on `tpch_sf01_transient`), whereas `FULL_ADAPTIVE` (`k=2`, `c=2`, break-even gate) eliminated spurious switches (`0` false transitions)."
    )
    lines.append("")

    lines.append("## 28. Adaptive Drift Re-Decision Live Case Study (`LIVE_northwind_episode`)")
    lines.append("")
    lines.append(
        f"Executing `240` live mixed/analytical operations (`6 x 40` ops) against `northwind_exp` with genuine MySQL 8.4 logging (`247` log lines, `0` Spark dead letters): "
        f"Window `W2` confirmed drift (`JSD_tmpl={_fmt_f(ad_dr['live_northwind_signals'][2]['jsd_template'],4)}`, `|Delta R/W|=0.80`), generating candidate `ADAPT_northwind_W02` (promoting `products->categories` and `products->suppliers` from `REFERENCE` to `DUPLICATED_EMBEDDING`, demoting `territories->region`). "
        f"Paired 3-rep empirical probes (`0` failed ops) measured current median `{_fmt_f(ad_be['l_current_median_ms'],2)} ms` vs candidate median `{_fmt_f(ad_be['l_candidate_median_ms'],2)} ms` (`G_cons={_fmt_f(ad_be['g_conservative_ms_per_window'],2)} ms/win`). "
        f"Offline MongoDB committed-write transition rebuilt all `{ad_tr['committed_writes_transition']['root_docs_migrated']}` root documents in `{ad_tr['committed_writes_transition']['total_transition_s']} s` (`cutover={ad_tr['committed_writes_transition']['cutover_s']} s`, `logical_state_equivalent=True`). Note that while candidate synthesis used strictly causal `<= W2` data, the prototype script (`run_phase9.py`) evaluated `be_res` with measured `M={_fmt_f(ad_be['migration_cost_m_ms'])} ms` from `TR_NW_COMMITTED_WRITES` prior to replaying the episode; pre-switch `TR_PROBE_BUILD` (`2.8129 s`) or Phase 6 `northwind` baseline (`4.3123 s`) project conservative break-even horizons of `18` and `19` windows (`<= 20`). "
        f"**Because the executed live episode spanned only `6` windows (`W0–W5`), cumulative switching costs (`{_fmt_f(ad_sv['adaptive_end_to_end_ms'],2)} ms` including probing and transition) exceeded Static (`{_fmt_f(ad_sv['static_end_to_end_ms'],2)} ms`) despite cutting query execution latency by 18.14% (`{_fmt_f(ad_sv['static_query_execution_ms'],2)} -> {_fmt_f(ad_sv['adaptive_query_execution_ms'],2)} ms`); the `18`-window break-even point (`Net_H20_cons=+{_fmt_f(ad_be['net_benefit_conservative_by_horizon_ms']['20'],2)} ms`) therefore remains an analytical projection rather than an observed multi-window run.**"
    )
    lines.append("")
    lines.append("![Adaptive Migration & Break-Even Horizon](../figures/adaptive_05_migration_and_breakeven.png)")
    lines.append("")

    lines.append("## 29. Consolidated Discussion & Key Engineering Lessons")
    lines.append("")
    lines.append(
        "Three core research lessons emerge from our multi-engine empirical evidence: "
        "(1) **Blind Structural Duplication (`B1`) Pays a Severe Write, Storage & Migration Tax:** Across every dataset `>3k` rows, `B1` inflated storage (`+39%` to `+59%` BSON) and tripled `tpch_sf01` migration latency (`827 s` vs `313 s`) solely due to `Rule 4`'s unconditional double storage; "
        "(2) **Unindexed Representation & Micro-Cost Calibration Gaps Explain Negative Results:** Because MongoDB `$lookup` cost scales nonlinearly with hash/spill thresholds and because `{__sql_date__}` nested objects hide date keys from single-field indexes, micro-benchmark NNLS models can over-estimate embedding gains on small warm-cache working sets (Northwind) or under-predict large-scan bottlenecks (TPC-H SF 0.1); and "
        "(3) **Break-Even Probing Must Count Inspection Overhead:** When empirical candidate verification consumes 37 s of probing plus 2.9 s of transition time, economic gating prevents thrashing over short bursts while safely unlocking gains once horizon exceeds ~18–20 windows."
    )
    lines.append("")

    lines.append("## 30. Threats to Validity")
    lines.append("")
    lines.append(
        "- **Internal Validity:** Single-laptop host jitter (`15.71 GB` RAM, thermal throttling, OS power states—evidenced by the captured 13,045 s Windows sleep outlier in secondary `B1`), buffered filesystem effects on `n=3` migration benchmarks, and `{__sql_date__}` index bypass affect absolute execution times, mitigated by paired interleaved randomized blocks (`B01–B10`), `valid_trial=False` isolation, and MySQL `general_log=OFF`."
    )
    lines.append(
        "- **External Validity:** Evaluation spans three canonical relational topologies up to TPC-H `SF 0.1` (`866,602` rows) on single-node standalone MongoDB 8.0 and MySQL 8.4; sharded cluster routing, replica-set write concerns, and `SF >= 1.0` scale behavior require future infrastructure."
    )
    lines.append(
        "- **Construct Validity:** Workloads originate from deterministic seeded templates captured through genuine MySQL logs rather than multi-tenant production enterprise traffic; cost weights are equal (`0.25`) rather than SLA-derived; and Phase 9 adaptive probing is verified on `northwind` only (`minimum viable scope`) with decision-level multi-dataset ablations separated explicitly from empirical timings."
    )
    lines.append(
        "- **Conclusion Validity:** Confirmatory claims are restricted exclusively to `n=10` primary Wilcoxon tests with Holm correction and 10k paired bootstrap intervals; `n=3` migration/probe runs are framed strictly as descriptive ranges; all inconclusive (`p_holm >= 0.05`) and negative (`northwind` degradation) outcomes are reported openly."
    )
    lines.append("")

    lines.append("## 31. Limitations, Future Work Roadmap & Conclusion")
    lines.append("")
    lines.append(
        "Twelve concrete engineering and algorithmic extensions define our future roadmap: "
        "(1) flatten `{__sql_date__}.__sql_date__` compound/dotted indexes or native UTC `BSON Date` storage for pure `DATE` fields; "
        "(2) workload-aware secondary composite index co-optimization coupled with schema selection; "
        "(3) cost-model recalibration incorporating `$lookup` selectivity and join cardinality curves rather than linear per-child constants; "
        "(4) live change-stream / oplog dual-write zero-downtime migration (extending Phase 9 offline transition); "
        "(5) continuous streaming Spark Structured Streaming log ingestion; "
        "(6) multi-dataset live adaptive episodes across Sakila & TPC-H SF 0.1+; "
        "(7) exact integer-programming (`MILP`) solver comparison against beam search on 100+ table enterprise schemas; "
        "(8) multi-parent co-partitioned sharding keys for distributed MongoDB clusters; "
        "(9) Bayesian adaptive probe budgeting (multi-armed bandit early stopping to cut the 37 s probing overhead `O`); "
        "(10) automated SQL-to-MQL differential fuzzing for complex correlated subqueries; "
        "(11) full-PDF retrieval and empirical code benchmark across all 13 external related algorithms (`literature_matrix.csv`); and "
        "(12) TPC-H `SF 1.0` / `SF 10.0` cluster evaluation."
    )
    lines.append("")
    lines.append(
        "**Conclusion:** Workload-driven, constraint-aware relational-to-document migration requires far more than structural ER transformation rules: exact BSON enforcement, Spark workload profiling, staged data integrity, hand-written differential correctness gating, and break-even-gated drift re-decision form an indispensable engineering foundation, while honest comparative benchmarking reveals exactly where naive linear cost proxies and representation-driven index bypasses must next be solved."
    )
    lines.append("")
    lines.append("### References (Verified BibTeX Keys)")
    lines.append("- Base Paper: `erraji2023integral` (`DOI: 10.46481/jnsps.2023.1089`).")
    lines.append("- Full 14-entry verified bibliography: see `final_delivery/references/references.bib`.")
    lines.append("")
    return "\n".join(lines)


def build_base_paper_comparison(facts: dict[str, Any]) -> str:
    """Build detailed comparison between Erraji et al. (2023) TMSDRDND and Proposed System."""
    bp = facts["base_paper"]
    comp_rows = [
        ["Workload Input", "None (static ER schema only)", "Spark 3.5.8 + SQLGlot over captured MySQL 8.4 logs (12,760 ops, 0 dead letters)", "Contribution N1"],
        ["Relationship Mapping", "6 structural rules R1-R6 (MDRSNLayer)", "Multi-objective calibrated beam search (`2.0.0-template-accounting`)", "Contribution N2"],
        ["Junction Attributes (R1)", "Dropped via bidirectional ID arrays (Fig. 24)", "Preserved via explicit `ASSOCIATION_COLLECTION` when non-key cols exist", "Integrity Fix"],
        ["1:N Connected Parent (R4)", "Unconditional `DUPLICATED_EMBEDDING` (Fig. 27)", "Cost-weighted choice among `REFERENCE`, `EMBED_MANY`, or `DUPLICATED_EMBEDDING`", "Storage/Write Win"],
        ["16 MiB BSON Limit", "Not modeled", "Exact per-doc `bson.encode <= 16,777,216 B` + 2x growth filter", "Contribution N3"],
        ["Null Semantics", "Deletes NULL fields (Table 2, p. 10)", "Typed nullable BSON + explicit `$jsonSchema` / canonicalized NULL checks", "Semantic Parity"],
        ["Query Correctness", "Conceptual only; zero executable MQL/implementation", "68 hand-written MQL templates + 4 probes; 100.0% RE across 6,175 executed cases", "Contribution N4"],
        ["Schema Adaptation", "None (one-shot static conceptual rules)", "Causal window JSD/RW drift + empirical probing + conservative break-even", "Contribution N5"],
        ["TPC-H SF 0.1 Storage", "1,141.37 MB exact BSON (357.64 MB WT+Idx)", "474.77 MB exact BSON (177.36 MB WT+Idx, -50.41% DB size)", "Measured Phase 8"],
        ["TPC-H SF 0.1 Migration", "827.06 s mean total (`n=3` staged)", "312.74 s mean total (`n=3` staged, -62.2% migration time)", "Measured Phase 8"],
    ]
    lines = [
        "# Base Paper (`TMSDRDND`) Audit & Comparative Synthesis",
        "",
        f"**Primary Citation:** {bp['authors'][0]}, {bp['authors'][1]} & {bp['authors'][2]} ({bp['year']}), *\"{bp['title']}\"*, *{bp['journal']}*, Vol. {bp['volume']}, Issue {bp['issue']}, Article {bp['article']}, DOI: `{bp['doi']}` (`{bp['verification_status']}`, {bp['page_count']} pages).",
        "",
        "## 1. Author Spelling & Primary PDF Verification",
        "",
        f"- **Author Verification Note:** {bp['author_spelling_note']}",
        f"- **Verified Archive:** `{bp['local_pdf_path']}` (`{bp['file_size_bytes']}` bytes, SHA-256 `{bp['sha256']}`).",
        f"- **Paper Implementation Status:** {bp['implementation_in_paper']}",
        "",
        "## 2. Faithful Baseline `B1` Rules vs. Reconstruction Adaptations",
        "",
        "| Rule / Aspect | Paper Rule (`TSRSN` + `MDRSN`) | Audit Finding from PDF | `B1` Implementation & Adaptation |",
        "| --- | --- | --- | --- |",
        "| `BP_REL_R1` (`M:N`) | Fig. 24 (p. 16): Bidirectional reference ID arrays; removes junction table | Drops junction attributes (e.g., `order details.UnitPrice`, `Quantity`, `Discount`) | Pure junctions use `BIDIRECTIONAL_REFERENCE_ARRAY`; attribute-carrying junctions adapted to `ASSOCIATION_COLLECTION` (`IMPLEMENTATION_ADAPTATION`) to preserve 100% source data |",
        "| `BP_REL_R2` (`1:1`) | Text embeds into larger entity; Fig. 25 embeds `(1,1)` into `(0,1)` | Cyclic `1:1` (e.g., `sakila` `store<->staff`) creates infinite embed recursion | Follows Fig. 25 for acyclic `1:1`; breaks cyclic `1:1` with `REFERENCE` explicitly logged |",
        "| `BP_REL_R3` (`1:N` isolated parent) | Fig. 26 (p. 17): Embed child array inside isolated parent | No separate child collection needed when child has no external links | Mapped faithfully to `EMBED_MANY` |",
        "| `BP_REL_R4` (`1:N` connected parent) | Fig. 27 (p. 17): Embed children into parent AND keep child collection referencing parent | Prose typo mentions *\"second transformation rule\"*; figure has minor `" + '"p6"' + "` ID typo | Faithfully emits `DUPLICATED_EMBEDDING` (distinct from workload-blind `B2`) |",
        "| `BP_REL_R5` (Reflexive) | p. 17: Delegates to binary rules | Recursive depth unhandled for arbitrary self-reference chains (`employees.ReportsTo`) | Adapted to `REFERENCE` (`IMPLEMENTATION_ADAPTATION`) |",
        "| `BP_REL_R6` (Non-binary) | Fig. 28 (p. 17): Separate association collection referencing participant entities | Applies only to genuine >=3-entity ternary/n-ary association entities | Mapped to `ASSOCIATION_COLLECTION` for genuine >=3-FK non-binary junctions |",
        "| Mongoose Validators & Nulls | Fig. 7 (p. 7), Table 2 (p. 10) | Depicts Mongoose inside server; deletes NULL attributes | Mapped to MongoDB 8 `$jsonSchema` strict validators + canonical NULL-aware SQL/MQL equivalence checks |",
        "",
        "## 3. Side-by-Side Architecture Comparison (`B1` vs. Proposed `B5` + `N1–N5`)",
        "",
        md_table(["Dimension", "Base Paper `B1` (`TMSDRDND`)", "Proposed Framework (`B5` + `N1–N5`)", "Evidence Class"], comp_rows),
        "",
        "## 4. Empirical Outcome Nuance",
        "",
        "While `B5` eliminates `B1`'s `39%–59%` BSON duplication bloat and cuts `tpch_sf01` migration runtime by `62%` while winning significantly on `tpch_sf001`, **`B1` significantly beat `B5` in raw query wall time on tiny warm-cache `northwind` (`12.07 s` vs `22.92 s`, `p_holm=0.0039`)** because `B1`'s unconditional `DUPLICATED_EMBEDDING` + `EMBED_MANY` pre-joined tiny hot documents that fit comfortably inside memory (`2.16 MB` total BSON), avoiding cross-collection `$lookup` hops.",
        "",
    ]
    return "\n".join(lines)


def build_limitations_and_future_work(facts: dict[str, Any]) -> str:
    """Build honest Limitations & 12-Item Future Work Roadmap report."""
    ext = facts["bm_ext_int"]
    lines = [
        "# Research Limitations & Future Work Roadmap",
        "",
        "## 1. Documented Limitations Across Phases 0–9",
        "",
        "1. **Base Paper Non-Executable State (`B1`):** Erraji et al. (2023) published conceptual diagrams only (`p. 23`); all `B1` benchmarks evaluate our independent faithful reconstruction and explicit integrity adaptations rather than official author code (`base_paper_reconstruction_limitations.md`).",
        "2. **Only Base Paper Full-PDF Audited (`13` External Papers Metadata-Only):** Only `10.46481/jnsps.2023.1089` had full local 23-page PDF audit; the 13 external related papers in `references.bib` carry `BIBLIOGRAPHIC_METADATA_VERIFIED` status with unverified internal cells explicitly marked `NOT_VERIFIED_FULL_PDF`.",
        "3. **Heuristic Convergence of `B2` and `B4`:** Under strict cycle-breaking and multi-parent safety without workload weights, structure-driven `B2` selected pure normalized references identical to `B4` across all 4 datasets (`physical_fingerprint` verified identical, preventing duplicate benchmarking but reducing distinct baseline variety).",
        "4. **All-Embedded `B3` Infeasibility:** `B3` failed structural acyclicity/ownership across all 4 datasets (`sakila`/`northwind` FK cycles; `tpch` dual ownership of `lineitem`) and was refused (`NOT_APPLICABLE_INFEASIBLE`) rather than silently patched.",
        "5. **Cost-Model Calibration & Rank-Correlation Gap:** `write_emb_child_update` failed synthetic NNLS linearity (`R^2=0.0818`), forcing a static fallback constant (`0.7444 ms`). Worse, post-hoc Spearman correlation between `2.0.0` proxy latency rankings and bounded 60-op MongoDB walls ranged widely (`rho = +1.0` to `-1.0`) because multi-stage `$lookup` buffering and index-path mismatches dwarf per-KB scan constants.",
        "6. **`{__sql_date__}` Document-Wrapper Index Bypass:** Wrapping SQL `DATE` fields as subdocuments `{__sql_date__: 'YYYY-MM-DD'}` preserved lossless relational dates in MongoDB 8 yet disabled structural single-field indexes (`{o_orderdate: 1}`, `{l_shipdate: 1}`), forcing `COLLSCAN`s on `150k`/`600k` TPC-H SF 0.1 documents (`runtime_bottleneck_analysis.json`).",
        "7. **Northwind Held-Out Latency Regression (`0.5286x` vs `B1`, `0.9061x` vs `B2`):** On small in-memory Northwind (`3,308` rows), optimizer penalties on duplication/storage outweighed small-dataset join elimination benefits.",
        "8. **Primary Statistical Inconclusiveness on Sakila (`p_holm=0.1680`) and TPC-H SF 0.1 (`p_holm=0.1289` vs `B1`):** Large `10`-block variance on slow multi-hop analytical queries left medium/large positive median differences below statistical significance.",
        f"9. **Resource-Scoped Amendment (`V1 -> V1.1`) & Sleep Interruption:** Full 240-trial secondary execution exceeded single-laptop thermal/time bounds and was transparently scoped to 144 bounded 60-op trials (`amendment_sha256`). One `tpch_sf01` trial (`{ext['trial_id']}`) captured `13,044.91 s` of Windows host sleep (`valid_trial=False`, preserved raw with `n=2` vs `n=3` sensitivity).",
        "10. **Descriptive Migration Sample Size (`n=3`):** Three fresh migrations per primary target verify deterministic reproducibility and descriptive variance only; no inferential migration tests are claimed.",
        "11. **Synthetic Workload, Causality & Single-Dataset Live Drift Scope:** Workloads derive from seeded MySQL templates rather than production multi-tenant enterprise traffic; Phase 9 live SQL->Spark->Mongo transitions ran on `northwind` (`minimum viable scope`), while multi-dataset policy ablations ran at decision-level replay (`DECISION_LEVEL_REPLAY_NOT_COUNTERFACTUAL_TIMING`). Moreover, while candidate selection (`<= W2`) was strictly causal, `breakeven_results.json` reported standalone measured `M=2,857.0 ms` from `TR_NW_COMMITTED_WRITES` prior to replay (pre-switch `TR_PROBE_BUILD=2.8129 s` and Phase 6 `4.3123 s` estimates yield comparable projected horizons of `18` and `19` windows).",
        "12. **Adaptive Probing Overhead (`36.93 s`) vs Short Horizons:** Dual-DB 3-rep probing dominates switching cost (`O = 37.61 s` vs transition `M = 2.86 s`), making switching unprofitable for bursts shorter than the projected `18`-window horizon (observed live episode spanned `6` windows with higher total end-to-end cost).",
        "",
        "## 2. Structured 12-Item Future Work Roadmap",
        "",
        "| Priority | Extension Item | Technical Mechanism | Expected Impact |",
        "| --- | --- | --- | --- |",
        "| F1 | Native UTC / Dotted `{__sql_date__}` Indexing | Index `field.__sql_date__` or map pure SQL `DATE` to UTC midnight `BSON Date` | Eliminates TPC-H SF 0.1 `COLLSCAN` bottleneck on `TPCH_R08/R09/R10/R12/R13` |",
        "| F2 | Joint Schema + Secondary Compound Index Co-Optimization | Co-select equality/sort/range compound indexes alongside embed/ref decisions | Prevents `MISSING_INDEX(payment_date)` bottlenecks observed in `SAK_R10` |",
        "| F3 | Non-Linear `$lookup` & Selectivity-Aware Cost Calibration | Fit piecewise/tree cost models incorporating predicate selectivity and `$lookup` spill curves | Fixes Northwind/TPC-H rank-correlation inversions (`rho = -1.0 -> positive`) |",
        "| F4 | Change-Stream Zero-Downtime Online Transition | Dual-write buffer + MongoDB change streams + incremental catch-up before pointer swap | Eliminates offline write pause (`cutover` lock + bulk rebuild window) |",
        "| F5 | Continuous PySpark Structured Streaming Log Ingestion | Replace discrete log batches with stateful watermarked Structured Streaming windows | Real-time continuous drift tracking over high-throughput production logs |",
        "| F6 | Multi-Dataset Live Adaptive Episodes (Sakila, TPC-H SF 0.1+) | Execute full MySQL->Spark->Mongo offline transitions across complex multi-cycle & 866k-row DBs | Validates scaling laws of `M` vs `G` at large scale |",
        "| F7 | Exact MILP Solver vs. Beam Search Benchmark | Formulate integer linear program over coherent subtrees in PuLP/OR-Tools | Quantifies optimality vs wall-clock trade-off beyond 50-table schemas |",
        "| F8 | Bandit / Sequential Early-Stopping Probe Scheduler | SPRT / Hoeffding adaptive races between current & candidate DBs | Cuts `36.9 s` empirical probe overhead `O` by 50%–75% when difference is clear |",
        "| F9 | Workload-Driven Shard Key & Replica-Set Co-Design | Extend cost objective with distributed scatter-gather and cross-shard transaction penalties | Generalizes single-node MongoDB 8 design to sharded clusters |",
        "| F10 | Automated Differential SQL/MQL Property Fuzzer | AST-guided random predicate/aggregation/null fuzzing beyond 68 fixed templates | Broadens semantic correctness guarantees for unseen production queries |",
        "| F11 | Full-PDF Acquisition & Live Code Comparison of Literature | Implement and benchmark SDAM, DBSR, and Bansal et al. against `B5` on same snapshots | Establishes head-to-head SOTA comparisons beyond `B1–B4` |",
        "| F12 | Large-Scale TPC-H `SF 1.0` & `SF 10.0` Evaluation | Multi-node NVMe server provisioning (64+ GB RAM) | Removes laptop memory ceilings and `V1.1` secondary truncation |",
        "",
    ]
    return "\n".join(lines)
