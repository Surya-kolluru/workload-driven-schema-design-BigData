"""Structured narrative and document IR for the B.Tech Project Report (22AIE312)."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from scripts.delivery.btech_tables import (
    FigureSpec,
    TableSpec,
    build_verified_figures,
    build_verified_tables,
    format_ieee_citation,
    parse_verified_bibtex,
)

PROJECT_META = {
    "title": "WORKLOAD-DRIVEN EMBED/REFERENCE SCHEMA DESIGN",
    "degree": "BACHELOR OF TECHNOLOGY IN COMPUTER SCIENCE AND ENGINEERING",
    "subject_code": "22AIE312",
    "subject_name": "Big Data",
    "students": [
        {"name": "K HIROSHINI", "reg_no": "CH.SC.U4AIE24026", "honorific": "Ms."},
        {"name": "K K SURYESH", "reg_no": "CH.SC.U4AIE24036", "honorific": "Mr."},
    ],
    "supervisor_name": "[SUPERVISOR NAME PLACEHOLDER]",
    "supervisor_designation": "[DESIGNATION, DEPARTMENT OF COMPUTER SCIENCE & ENGINEERING]",
    "chairperson_name": "[CHAIRPERSON NAME PLACEHOLDER]",
    "head_institution": "[HEAD OF INSTITUTION / DIRECTOR / PRINCIPAL PLACEHOLDERS]",
    "institution": "AMRITA VISHWA VIDYAPEETHAM",
    "school": "AMRITA SCHOOL OF COMPUTING",
    "campus": "CHENNAI – 601103",
    "submission_date": "[MONTH YEAR PLACEHOLDER]",
    "declaration_date": "[DATE PLACEHOLDER]",
}


@dataclass
class SectionDoc:
    front_matter: dict[str, Any]
    chapters: list[dict[str, Any]]
    references: list[str]
    tables: dict[int, TableSpec]
    figures: list[FigureSpec]


def _p(text: str) -> dict[str, Any]:
    return {"type": "para", "text": text}


def _h2(text: str) -> dict[str, Any]:
    return {"type": "h2", "text": text}


def _h3(text: str) -> dict[str, Any]:
    return {"type": "h3", "text": text}


def _bullets(items: list[tuple[str, str]]) -> dict[str, Any]:
    return {"type": "bullets", "items": items}


def _numbered(items: list[tuple[str, str]]) -> dict[str, Any]:
    return {"type": "numbered", "items": items}


def _eq(latex_math: str, caption: str = "") -> dict[str, Any]:
    return {"type": "equation", "math": latex_math, "caption": caption}


def _tbl(num: int) -> dict[str, Any]:
    return {"type": "table", "num": num}


def _fig(num: int) -> dict[str, Any]:
    return {"type": "figure", "num": num}


def build_report_ir(facts: dict[str, Any]) -> SectionDoc:
    """Assemble the complete front matter, 7 chapters, 22 tables, 22 figures, and 14 references."""
    tables = build_verified_tables(facts)
    figures = build_verified_figures()
    bib_entries = parse_verified_bibtex()
    references = [format_ieee_citation(e) for e in bib_entries]

    # Abstract (~341 words, single-page Roman iv)
    abstract_paras = [
        (
            "Migrating normalized relational databases to document stores such as MongoDB shifts join responsibility "
            "from declarative query optimizers to physical schema layout choices. Each foreign-key edge requires deciding "
            "between nesting child subdocuments inside parents to serve read-heavy queries locally and normalizing across "
            "collections via references to avoid write amplification, redundant storage, and violations of MongoDB's strict "
            "16,777,216-byte (16 MiB) BSON document limit. Existing structure-driven transformations, notably the conceptual "
            "TMSDRDND framework (Erraji, Maizate & Ouzzif, 2023), rely solely on Entity-Relationship cardinality without "
            "empirical query evidence, BSON feasibility guarantees, or post-migration adaptation."
        ),
        (
            "This project presents an end-to-end, locally executed framework implemented against MySQL 8.4.13 LTS, "
            "Apache Spark 3.5.8, and MongoDB 8.0.40 across four canonical datasets: sakila, northwind, tpch_sf001, and "
            "tpch_sf01 (1,003,983 source rows, 45 base tables, and 51 declared foreign keys). The system delivers five "
            "verified contributions: (N1) SQLGlot-backed PySpark workload mining over 20 captured general_log runs "
            "(12,760 operations, 68 canonical templates, zero dead letters); (N2) leak-free NNLS-calibrated multi-objective "
            "beam optimization matching exhaustive enumeration with 0.0 gap across 9 fixtures; (N3) exact bson.encode "
            "verification enforcing <= 16,777,216 bytes and 2.0x child-growth safety across all 16 workload-driven "
            "hybrid (B5) schemas while strictly rejecting structurally cyclic all-embedded (B3) plans; (N4) staged "
            "BSON-spool migration across 20 target databases passing 100.0% SQL-versus-hand-written-MQL equivalence over "
            "6,175 executed cases (while documenting 7 intentionally unsupported collation probes and excluding 215 infeasible "
            "B3 cases); and (N5) causal Jensen-Shannon drift detection (test F1 = 0.7143) with empirical candidate probing "
            "and projected conservative break-even analysis."
        ),
        (
            "Controlled held-out benchmarks (n = 10 paired blocks, Holm-adjusted Wilcoxon tests) reveal workload-dependent "
            "trade-offs: B5 achieves significant speedup on tpch_sf001 (1.0262x vs. reconstructed B1, p_holm = 0.0078) "
            "and 39.1%-58.8% smaller BSON volume than B1, matches B1/B2 inconclusively on sakila and tpch_sf01, and shows "
            "significant degradation on northwind (0.5286x vs. B1, p_holm = 0.0039) due to join/duplication costs. In a "
            "6-window live Northwind drift episode (240 ops), adaptive switching cut query latency by 18.14% (24,934.96 vs. "
            "30,459.40 ms) while total duration rose (66,162.34 ms) due to 41,226.97 ms transition and probing overhead, "
            "yielding a projected conservative break-even of 18 windows."
        ),
    ]

    symbols_list = [
        ("SQL", "Structured Query Language (Source: MySQL 8.4.13 LTS)"),
        ("NoSQL", "Non-Relational / Document-Oriented Data Store (Target: MongoDB 8.0.40)"),
        ("BSON", "Binary JSON Serialization Format (Hard Object Limit: 16,777,216 Bytes)"),
        ("MQL", "MongoDB Query Language (Hand-Written Evaluation Pipelines & CRUD)"),
        ("ETL", "Extract-Transform-Load Staged Migration Pipeline"),
        ("PK / FK", "Relational Primary Key / Foreign Key Constraint"),
        ("AST", "Abstract Syntax Tree (Parsed via SQLGlot MySQL Dialect)"),
        ("TMSDRDND", "Two-Layer Migration of Structured Databases to Document NoSQL Databases (TSRSN + MDRSN)"),
        ("B1", "Independent Faithful Reconstruction of Base-Paper TMSDRDND Methodology"),
        ("B2", "Structure-Driven Workload-Independent Mapping Heuristic Baseline"),
        ("B3", "All-Embedded Schema Baseline (Explicitly Marked INFEASIBLE on Cycles/Multi-Parent)"),
        ("B4", "All-Referenced Normalized Baseline (One Table to One Collection)"),
        ("B5", "Proposed Workload-Driven, BSON-Constrained Multi-Objective Hybrid Schema Design"),
        ("N1 - N5", "Five Core Research Contributions (Spark Miner, Optimizer, BSON Gate, Equivalence, Drift/Break-Even)"),
        ("C(S | W)", "Normalized Multi-Objective Schema Cost Objective Function"),
        ("lambda_r,w,d,s", "Objective Weights for Read, Write Amplification, Duplication, and Storage (0.25 Default)"),
        ("R_proxy, W_proxy", "Analytical Read Latency and Write Amplification Cost Proxies (ms)"),
        ("D_dup, S_est", "Extra Duplicated Payload Bytes and Estimated Logical BSON Storage (Bytes)"),
        ("NNLS", "Non-Negative Least Squares Empirical Latency Regression Solver"),
        ("JSD", "Symmetric Base-2 Jensen-Shannon Divergence Over Template/Relationship Distributions"),
        ("G_nom, G_cons", "Nominal (Median) and Conservative (Minimum) Per-Window Latency Savings (ms/win)"),
        ("BE_cons", "Conservative Break-Even Horizon Ceiling ceil((M + O) / G_cons) Windows"),
        ("p50 / p95 / p99", "50th (Median), 95th, and 99th Percentile Workload Wall-Clock Latencies"),
        ("IQR / CI", "Interquartile Range / 95% Paired Bootstrap Confidence Interval (10,000 Resamples)"),
        ("r_rb", "Wilcoxon Matched-Pairs Rank-Biserial Correlation Effect Size"),
    ]

    chapters = [
        # =====================================================================
        # CHAPTER 1
        # =====================================================================
        {
            "num": 1,
            "title": "INTRODUCTION",
            "blocks": [
                _h2("1.1 Relational-to-Document Database Migration"),
                _p(
                    "Relational database management systems (RDBMS) organize enterprise data in Third Normal Form (3NF) and "
                    "Boyce-Codd Normal Form (BCNF), eliminating update anomalies by splitting entities across normalized tables "
                    "connected via primary and foreign key constraints. While declarative SQL query engines optimize multi-table "
                    "joins transparently at runtime, modern cloud and analytical applications increasingly adopt document-oriented "
                    "NoSQL stores such as MongoDB for flexible schemas, hierarchical locality, and horizontal scalability. "
                    "Migrating an existing relational schema to MongoDB creates a fundamental structural design tension: "
                    "relational tables represent normalized graphs, whereas document collections favor self-contained trees."
                ),
                _p(
                    "Across every directed foreign-key relationship, an architect must choose between embedding child records "
                    "inside parent documents (denormalization) and storing normalized documents linked by foreign-key identifiers "
                    "(referencing). Embedding enables single-round-trip reads without server-side $lookup joins, but bloats parent "
                    "documents toward MongoDB's hard 16,777,216-byte BSON object limit, amplifies writes when subdocuments grow or "
                    "require updating across duplicated parents, and introduces consistency hazards. Conversely, referencing preserves "
                    "compact collections and update isolation at the expense of join overhead during read-heavy query paths."
                ),
                _h2("1.2 Problem Statement"),
                _p(
                    "Traditional relational-to-MongoDB migration frameworks determine embed-versus-reference mappings from static "
                    "Entity-Relationship (ER) cardinalities rather than actual database traffic. Notably, Erraji, Maizate, and "
                    "Ouzzif (2023) [1] formulate conceptual transformation rules (TMSDRDND) driven solely by structural association "
                    "patterns—such as universally duplicating child records on connected one-to-many relationships (Rule R4) without "
                    "inspecting query frequency, read/write ratios, update amplification, BSON object limits, or future data growth."
                ),
                _p(
                    "When real workloads vary across read-heavy, analytical, balanced, or write-heavy regimes, structure-only "
                    "schemas either over-embed (causing high storage inflation and heavy mutation overhead) or over-reference "
                    "(incurring avoidable join latency). Furthermore, unconstrained embedding on cyclic or multi-parent schemas produces "
                    "structurally infeasible layouts, unverified schema changes risk subtle semantic divergence between SQL and MongoDB "
                    "Query Language (MQL) outputs, and static offline migration choices become suboptimal when application workloads "
                    "shift over time."
                ),
                _h2("1.3 Motivation"),
                _bullets([
                    ("Query Workload Variation:", "Identical relational schemas exhibit opposing optimal layouts depending on whether operational queries perform parent-child lookups, isolated writes, or full aggregations."),
                    ("Read-Write Trade-offs & Write Amplification:", "Embedding and dual-collection duplication lower read join cost while forcing multi-copy updates and array push amplification during writes."),
                    ("Duplication & Storage Overhead:", "Unconstrained structural duplication inflated total logical BSON footprints by 39.1% to 58.8% in our empirical audit compared to workload-aware designs."),
                    ("Hard BSON 16 MiB Ceiling & Growth:", "A schema that satisfies the 16,777,216-byte BSON limit at migration time can cross the threshold as child cardinalities expand unless projected at design time."),
                    ("Differential Correctness Assurance:", "Performance benchmarks are invalid unless migrated collections and hand-written MQL queries are proven semantically equivalent to source SQL across nulls, composite keys, decimals, and ties."),
                    ("Migration Cost & Drift Re-Decision:", "Re-migrating live collections incurs substantial execution and probing cost; schema adaptation is justified only when measured latency savings recover switching cost within an acceptable horizon."),
                ]),
                _h2("1.4 Objectives"),
                _numbered([
                    ("Reproducible Environment & Canonical Data Provisioning:", "Provision an isolated Windows-local stack (MySQL 8.4.13 LTS, Apache Spark 3.5.8, MongoDB 8.0.40) and verify source-to-MySQL content parity across four relational databases."),
                    ("Spark-Based Workload Mining:", "Capture real MySQL general_log traces and mine canonical SQL templates, frequencies, read/write mixes, joins, and relationship profiles with zero dead letters."),
                    ("Calibrated Multi-Objective Optimization with Exact BSON Filtering:", "Formulate and optimize an empirical cost model minimizing read, write-amplification, duplication, and storage terms under strict 16,777,216-byte and 2.0x growth constraints."),
                    ("Staged Migration & Differential Equivalence Verification:", "Execute bounded-memory sequential ETL from MySQL to MongoDB and verify 100% SQL-vs.-hand-written-MQL equivalence prior to timing claims."),
                    ("Controlled Benchmarking & Adaptive Drift Extension:", "Evaluate baselines B1-B5 using statistical significance testing, ablation studies, and a causal drift-triggered re-decision loop with break-even gating."),
                ]),
                _h2("1.5 Research Contributions"),
                _bullets([
                    ("N1 — Spark-Based SQL Log Mining:", "Decoupled MySQL general_log parsing, SQLGlot AST canonicalization, and PySpark aggregation into relationship-level workload profiles with strict fitting/held-out separation."),
                    ("N2 — Multi-Objective Schema Optimization:", "Empirically NNLS-calibrated whole-schema template accounting paired with deterministic beam search matching exhaustive oracle optima (0.0 gap on 9 fixtures)."),
                    ("N3 — Exact BSON Feasibility & Document Growth Filter:", "Streaming bson.encode validation over 19 SQL types (<= 16,777,216 B, depth <= 100) and child_2x upper-bound safety screening."),
                    ("N4 — Differential SQL/MQL Verification Gate:", "Hand-written MQL library spanning 68 canonical templates and 4 edge probes verified via typed multiset/tie-pool canonicalization across 6,175 executed cases."),
                    ("N5 — Causal Drift Detection & Break-Even Re-Decision:", "No-future-leakage Jensen-Shannon divergence detector paired with empirical candidate probing, offline committed-write MongoDB transition, rollback safety, and break-even projection."),
                ]),
                _h2("1.6 Project Scope"),
                _p(
                    "The study evaluates relational-to-document migration strictly locally inside a single Windows 11 workstation "
                    "using fixed source engine MySQL 8.4.13 LTS, fixed target engine MongoDB 8.0.40, PySpark 3.5.8 in local[2] mode, "
                    "and Python 3.12.11 without remote Git repositories or cloud services. Datasets encompass sakila (47,268 rows), "
                    "northwind (3,308 rows), tpch_sf001 (86,805 rows), and tpch_sf01 (866,602 rows). Five schema strategies are "
                    "compared: B1 (independent faithful reconstruction of the Erraji et al. TMSDRDND methodology), B2 (workload-independent "
                    "structure heuristic), B3 (all-embedded, marked structurally INFEASIBLE without fallback), B4 (all-referenced "
                    "normalized), and B5 (proposed workload-driven hybrid). All MongoDB evaluation queries are strictly hand-written MQL."
                ),
                _h2("1.7 Organization of the Report"),
                _p(
                    "Chapter 2 audits Erraji, Maizate & Ouzzif (2023) [1], reviews 13 verified related publications [2]-[14], and "
                    "synthesizes the research gaps motivating N1-N5. Chapter 3 details canonical dataset validation, schema topology, "
                    "MySQL log capture, Spark mining, and partition isolation. Chapter 4 formalizes the mathematical cost, BSON, "
                    "growth, equivalence, drift, and break-even models. Chapter 5 presents the end-to-end software architecture and "
                    "implementation across all modules. Chapter 6 reports empirical results, differential equivalence, Wilcoxon-Holm "
                    "statistics, negative findings, ablations, and adaptive break-even behavior. Chapter 7 summarizes key findings, "
                    "scientific limitations, and future research directions."
                ),
            ],
        },
        # =====================================================================
        # CHAPTER 2
        # =====================================================================
        {
            "num": 2,
            "title": "LITERATURE REVIEW AND RESEARCH GAP",
            "blocks": [
                _h2("2.1 Relational-to-Document Database Migration"),
                _p(
                    "Systematic transformation from relational databases to NoSQL stores divides broadly into structure-driven rule "
                    "translators and model-driven reverse engineering frameworks. Early migration tools such as NoSQLayer (Rocha et al., "
                    "2015 [12]) automate relational metadata parsing and persistence mapping into document databases, while Alotaibi and "
                    "Pardede (2019 [8]) categorize deterministic cardinality-based rules mapping ER schemas onto document, column, and "
                    "graph backends. Reverse-engineering approaches such as Sevilla Ruiz et al. (2015 [14]) recover implicit versioned "
                    "schemas from existing NoSQL instances, and Yassine and Awad (2018 [13]) examine practical query-timing behaviors "
                    "during manual SQL-to-NoSQL migrations."
                ),
                _p(
                    "The primary base paper for this study—Erraji, Maizate, and Ouzzif (2023) [1], 'An Integral Approach for Complete "
                    "Migration from a Relational Database to MongoDB' (DOI: 10.46481/jnsps.2023.1089)—was inspected across its full "
                    "23-page PDF. The paper proposes the TMSDRDND pipeline comprising TSRSNLayer (structural rules R1-R6 plus semantic "
                    "Mongoose validators, indexes, views, and trigger translations) and MDRSNLayer (conceptual ETL mapping). Crucially, "
                    "Section 7 (p. 23) of the published paper explicitly leaves implementation of both layers as future work; hence, "
                    "baseline B1 in this study constitutes an independent reconstruction of the published TMSDRDND rules with "
                    "documented lossless adaptations (retaining payload-carrying M:N junctions via ASSOCIATION_COLLECTION and breaking "
                    "cyclic R2/R5 self-references via REFERENCE)."
                ),
                _h2("2.2 MongoDB Schema Design Patterns"),
                _p(
                    "Document schema design in MongoDB centers on choosing structural placement for relational cardinalities: one-to-one "
                    "(1:1), one-to-many (1:N), many-to-many (M:N), and recursive hierarchies. Embedding works naturally when the "
                    "embedded cardinality is bounded and read co-access is high. However, unbounded 1:N arrays risk monotonic document "
                    "growth, M:N associations force either duplicated entity snapshots or associative bridge collections, and recursive "
                    "self-references (such as Northwind employees.ReportsTo) cannot be fully nested without finite depth truncation. "
                    "As Gómez, Casallas, and Roncancio (2016 [10]; 2021 [11]) demonstrate, structural layout directly alters query execution "
                    "cost and storage utilization even inside schema-flexible document engines."
                ),
                _h2("2.3 Workload-Aware Schema Design"),
                _p(
                    "Workload-driven physical design incorporates statement frequencies, filter selectivity, and join paths directly "
                    "into schema synthesis. de Lima and dos Santos Mello (2015 [9]) advocate workload-guided logical design for document "
                    "stores, while DBSR (Reniers et al., 2020 [6]) and Bansal, Sachdeva, and Awasthi (2024 [5]) construct automated "
                    "workload-driven document schema advisors and recommenders. In wide-column databases, NoSE (Mior et al., 2016 [3], "
                    "2017 [2]) formulates binary integer programming over workload query plans to pick denormalized column families "
                    "within storage budgets. Chen, Davoudian, and Liu (2022 [4]) and SDAM (Namdeo & Suman, 2021 [7]) similarly optimize "
                    "aggregate-oriented NoSQL models against query workloads."
                ),
                _h2("2.4 Cost-Based Schema Optimization"),
                _p(
                    "Analytical schema advisors score candidate designs using weighted combinations of read traversal cost, write "
                    "amplification across redundant copies, logical duplication overhead, and storage capacity. Yet calibrating an "
                    "analytical cost proxy against an actual target engine remains challenging: micro-benchmark fits can diverge under "
                    "in-memory index locality, cache warming, or client-side sequential aggregation overheads unless validated on "
                    "held-out queries against realistic baseline strategies."
                ),
                _h2("2.5 BSON and Document-Size Constraints"),
                _p(
                    "MongoDB enforces a hard BSON object limit of 16,777,216 bytes (16 MiB) and a nesting depth cap of 100 levels. "
                    "Proxy heuristics that sum average relational row bytes systematically underestimate materialized BSON size because "
                    "they omit BSON type tags, NUL-terminated field keys, array-index key strings ('0', '1', ...), Decimal128/BinData "
                    "headers, and skewed per-parent fan-out tails. Enforcing hard BSON safety therefore requires exact document "
                    "serialization combined with growth-factor projections."
                ),
                _h2("2.6 Correctness and Differential Verification"),
                _p(
                    "Schema transformations frequently alter NULL-versus-missing semantics, decimal scale, timestamp timezone tags, "
                    "or multi-row write atomicity. Differential testing against live MySQL SQL using canonicalized multisets and "
                    "hand-written MQL provides strong empirical confidence across evaluated templates before comparing execution latency, "
                    "while honestly preserving unsupported relational semantics (such as MySQL case-insensitive collations) outside "
                    "claimed universal equivalence."
                ),
                _h2("2.7 Research Gap"),
                _p(
                    "Table 1 contrasts the verified literature audit across all 14 bibliographic entries in the project repository. "
                    "Uninspected full-PDF attributes of the 13 external works are strictly marked Not Inspected rather than extrapolated."
                ),
                _tbl(1),
                _p(
                    "Four structural gaps emerge directly from the base-paper inspection and prior art: (1) rule-based translators like "
                    "TMSDRDND ignore workload R/W mix, blindly duplicating children under Rule R4; (2) structure heuristics lack exact "
                    "bson.encode ceiling verification and cardinality-growth guards; (3) most migration studies omit post-load "
                    "differential SQL-vs.-MQL verification on hand-written queries; and (4) static one-shot design provides no causal "
                    "mechanism or break-even discipline when workloads shift after deployment."
                ),
                _h2("2.8 Proposed Research Direction"),
                _p(
                    "To close these gaps, the proposed system couples Apache Spark general_log mining (N1), NNLS-calibrated "
                    "multi-objective optimization (N2), exact 16 MiB BSON and 2.0x growth gating (N3), staged migration paired with "
                    "hand-written differential MQL verification (N4), and causal drift-triggered re-decision gated by conservative "
                    "migration break-even analysis (N5)."
                ),
            ],
        },
        # =====================================================================
        # CHAPTER 3
        # =====================================================================
        {
            "num": 3,
            "title": "DATASET DESCRIPTION AND PREPROCESSING",
            "blocks": [
                _h2("3.1 Dataset Overview"),
                _p(
                    "Four canonical MySQL 8.4.13 LTS databases span contrasting relational structures and cardinalities: sakila "
                    "(media rental OLTP), northwind (SQL Server-converted order/inventory ERP schema with rich M:N and self-referencing "
                    "links), tpch_sf001 (TPC-H-derived decision support at scale factor 0.01), and tpch_sf01 (scale factor 0.1). "
                    "Together they encompass 1,003,983 verified source rows across 45 base tables and 51 declared foreign keys (Table 2)."
                ),
                _tbl(2),
                _p(
                    "All four canonical schemas underwent independent source-to-MySQL content verification using deterministic "
                    "ordering, streaming extraction, and collision-free typed multiset hashing (canonicalize_value_typed), "
                    "distinguishing SQL NULL from literal strings, preserving DECIMAL scale, UTC timestamps, BLOB bytes, and WKB "
                    "spatial geometry."
                ),
                _h2("3.2 Relational Schema Catalog"),
                _p(
                    "The schema catalog extractor inspects MySQL INFORMATION_SCHEMA metadata to construct a typed relational "
                    "graph recording composite primary keys, foreign-key cardinality estimates (mean, p95, p99, and max child fan-out), "
                    "directed cycles, reflexive self-references, and bridge junction tables (Table 3)."
                ),
                _tbl(3),
                _p(
                    "Notably, sakila exhibits a store-staff bidirectional FK cycle (staff.store_id and store.manager_staff_id), "
                    "northwind contains a reflexive self-join on employees.ReportsTo alongside 3 composite-PK tables (including "
                    "orderdetails and customercustomerdemo), and both TPC-H schemas feature multi-parent ownership on lineitem "
                    "(referencing orders and partsupp). These structural properties explain why naive all-embedded schemas cannot "
                    "materialize acyclic trees."
                ),
                _h2("3.3 Workload Collection"),
                _p(
                    "To generate grounded query logs without modifying canonical databases, read/write workloads (read_heavy 90/10, "
                    "balanced 50/50, write_heavy 20/80) ran against isolated *_exp database copies using low-privilege user "
                    "workload_rw, while read-only analytical workloads executed against immutable canonical schemas via catalog_ro. "
                    "Across all three schema families, 68 manually reviewed SQL templates were defined (24 sakila, 22 northwind, "
                    "22 TPC-H-derived shared across SF 0.01 and SF 0.1; TPCH_W01-W08 are explicitly tagged as synthetic write extensions). "
                    "MySQL general_log captured every raw query stream cleanly across 20 runs before disabling logging in a finally block."
                ),
                _tbl(4),
                _fig(1),
                _h2("3.4 Spark Workload Mining"),
                _p(
                    "Raw MySQL general_log multi-line text logs were ingested by Apache Spark 3.5.8 in local[2] mode using a verified "
                    "pure-Java Hadoop LocalFS shim (localfs-noperm.jar) and dedicated Windows Python 3.12 worker wrapper. Every raw "
                    "event was reconciled into workload, admin, connection, ignored, or unclassified buckets—achieving 12,760 "
                    "workload parses with 0 dead letters (Figure 1). Worker tasks applied SQLGlot AST parsing (dialect='mysql'), "
                    "literal canonicalization, SHA-256 template fingerprinting, and broadcast catalog relationship mapping."
                ),
                _fig(2),
                _fig(3),
                _p(
                    "Figures 2 and 3 display mined canonical template frequency distributions and empirical read/write mixes across "
                    "captured runs. Relationship exposure profiles (Figure 4) record per-edge join reads, write-side FK mutations, "
                    "and updated-column frequencies across 255 relationship workload records (identifying 22 zero-access profiles). "
                    "Separately, replay-expanded scalability traces (REPLAY_EXPANDED_SYNTHETIC_LOG, Figure 5) demonstrate Spark mining "
                    "execution from 1k to 100k log statements while remaining strictly excluded from fitting and evaluation."
                ),
                _fig(4),
                _fig(5),
                _h2("3.5 Workload Partitioning"),
                _p(
                    "Strict experimental hygiene partitions the 20 captured traces into 16 FITTING workloads (4 mixes x 4 databases, "
                    "used exclusively for schema optimization) and 4 disjoint HELDOUT_EVALUATION workloads (*_read_heavy_heldout). "
                    "Unexecuted drift schedules (drift_a, drift_b, drift_c) and replay traces remain isolated for Phase 9 adaptive "
                    "validation. Calibration of MongoDB cost coefficients used purely synthetic micro-fixtures (split='fit'), enforcing "
                    "zero leakage into held-out evaluation."
                ),
                _h2("3.6 Data Integrity and Provenance"),
                _p(
                    "Every Phase 2-3 dataset artifact carries SHA-256 hashes, pre/post-execution canonical table multiset digests, "
                    "and explicit provenance tags distinguishing OBSERVED_LOG (actual MySQL log evidence), SYNTHETIC_WORKLOAD_DEFINITION "
                    "(seeded template schedules), ESTIMATED_STATISTIC (MySQL EXPLAIN histograms, explicitly flagging stale histograms "
                    "on tpch_sf01.lineitem queries TPCH_R08/R10/R11/R12/R13), REPLAY_EXPANDED_SYNTHETIC_LOG, and MEASURED_DATA_STATISTIC."
                ),
            ],
        },
        # =====================================================================
        # CHAPTER 4
        # =====================================================================
        {
            "num": 4,
            "title": "MATHEMATICAL MODELING AND FORMULATIONS",
            "blocks": [
                _h2("4.1 Relational Schema Graph"),
                _p(
                    "Let a normalized relational schema be represented as a directed labeled multigraph G = (T, E), where T is the "
                    "set of base tables and E = {e_1, ..., e_m} is the set of declared foreign-key relationships. Each table t in T "
                    "carries primary key columns PK(t), row cardinality N_t >= 0, column count c_t, and measured average SQL payload "
                    "width b_bar_t (bytes). Each directed edge e = (t_c -> t_p) links a child table t_c to parent table t_p with "
                    "empirical child fan-out statistics mu_e (mean), q95_e, q99_e, and f_max,e."
                ),
                _h2("4.2 Schema Mapping Representation"),
                _p(
                    "A migration plan maps each relationship e in E to a canonical discrete action a_e drawn from the action space A "
                    "summarized in Table 5. Coherent plans satisfy ownership acyclicity: no table may simultaneously serve as an "
                    "embedded child of two independent parents unless explicitly materialized via DUPLICATED_EMBEDDING, and cyclic "
                    "edges or self-references resolve to REFERENCE."
                ),
                _tbl(5),
                _h2("4.3 Workload Profile"),
                _p(
                    "Apache Spark mines each fitting workload W into canonical query templates u in U_W with observed count nu_u, "
                    "normalized execution frequency f_u, operation class op_u in {SELECT, INSERT, UPDATE, DELETE}, touched tables T_u, "
                    "and traversed relationship set E_u. Normalized frequency and per-relationship read/write intensity satisfy:"
                ),
                _eq(r"f_u = \frac{\nu_u}{\sum_{v \in U_W} \nu_v}, \qquad R_{\text{share}}(e) = \sum_{u:\, e \in E_u,\, \text{op}_u = \text{SELECT}} f_u"),
                _eq(r"W_{\text{share}}(e) = \sum_{u:\, e \in E_u,\, \text{op}_u \neq \text{SELECT}} f_u"),
                _h2("4.4 Multi-Objective Cost Function"),
                _p(
                    "In the production template-level evaluator (version 2.0.0-template-accounting), every candidate schema S = {a_e}_{e in E} "
                    "is evaluated across four raw components: template-level read latency proxy R(S, W) [ms], write amplification "
                    "latency proxy W_amp(S, W) [ms], redundant payload duplication D(S) [bytes], and logical BSON storage footprint S_est(S) "
                    "[bytes]. Let col(t, S) denote the root physical collection hosting table t under mapping S. Read and write "
                    "proxies accumulate across distinct physical traversals per template execution (preventing over-counting when two "
                    "foreign keys share a root collection):"
                ),
                _eq(r"R(S, W) = \sum_{u \in U_W,\, \text{op}_u = \text{SELECT}} \nu_u \cdot \tau_{\text{read}}\!\left(u, \text{root\_kb}(S), \{a_e\}_{e \in E_u}\right)"),
                _eq(r"W_{\text{amp}}(S, W) = \sum_{u \in U_W,\, \text{op}_u \neq \text{SELECT}} \nu_u \cdot \left( \tau_{\text{base}}(u, S) + \sum_{e \in E_u:\, a_e = \text{DUP\_EMB}} \left(\alpha_{\text{dup}} + \beta_{\text{copy}} \cdot \mu_e\right) \right)"),
                _p(
                    "Extra duplicated bytes D(S) sum payload replication strictly across DUPLICATED_EMBEDDING edges, while logical "
                    "storage S_est(S) adds BSON document/field header assumptions (or exact measured BSON bytes when available) plus "
                    "referenced index overhead:"
                ),
                _eq(r"D(S) = \sum_{e:\, a_e = \text{DUP\_EMB}} N_{t_c(e)} \cdot \bar{b}_{t_c(e)}"),
                _eq(r"S_{\text{est}}(S) = \sum_{t \in T} N_t \cdot \hat{b}_{\text{doc}}(t) + \sum_{e \in E} \Delta_{\text{idx/dup}}(e, a_e)"),
                _p(
                    "To balance heterogeneous units (milliseconds vs. bytes) cleanly across policies (Table 7), each component is "
                    "normalized against reference upper bounds M_k,ref(W) computed across the schema family for workload W, yielding "
                    "the scalarized global objective under default equal weights lambda_r = lambda_w = lambda_d = lambda_s = 0.25:"
                ),
                _eq(r"C(S \mid W) = \lambda_r \frac{R(S,W)}{R_{\text{ref}}(W)} + \lambda_w \frac{W_{\text{amp}}(S,W)}{W_{\text{ref}}(W)} + \lambda_d \frac{D(S)}{D_{\text{ref}}(W)} + \lambda_s \frac{S_{\text{est}}(S)}{S_{\text{ref}}(W)}"),
                _p(
                    "Latency coefficients alpha and beta are fitted via Non-Negative Least Squares (scipy.optimize.nnls) strictly "
                    "on synthetic micro-benchmark fixtures (split='fit'). Fits with train R^2 < 0.50 (specifically embedded array "
                    "child update, R^2 = 0.0818) are flagged unreliable and replaced by an empirical conservative fallback constant "
                    "(0.7444 ms), as itemized in Table 6."
                ),
                _tbl(6),
                _tbl(7),
                _h2("4.5 BSON Feasibility"),
                _p(
                    "BSON feasibility is enforced as a hard non-compensable admissibility constraint rather than a soft cost penalty. "
                    "Every materialized document d produced by exact UTC-aware BSON serialization (PyMongo bson.encode) must obey "
                    "both MongoDB's 16 MiB size ceiling and 100-level nesting limit:"
                ),
                _eq(r"\left|\operatorname{bson\_encode}(d;\, \text{tz\_aware}=\text{True},\, \text{tzinfo}=\text{UTC})\right| \le 16{,}777{,}216\text{ bytes}"),
                _eq(r"\operatorname{depth}(d) \le 100"),
                _p(
                    "Any candidate plan producing even a single document exceeding 16,777,216 bytes or depth 100 is rejected as "
                    "INFEASIBLE regardless of its proxy latency score C(S | W). Additionally, an advisory warning threshold of 80% "
                    "(13,421,772 bytes) is tracked as a pre-registered engineering safety policy (not a MongoDB engine error)."
                ),
                _h2("4.6 Growth Model"),
                _p(
                    "Because workloads append child rows over time, static size compliance is insufficient. For each collection hosting "
                    "embedded edges E_emb(t), the multi-edge growth model projects exact array-index key overhead (d_digits + 2 bytes per "
                    "string key '0', '1', '10', ...) under synthetic child growth factor g >= 1.0 (primary policy g = 2.0, diagnostic "
                    "stress g = 5.0) and payload factor p >= 1.0:"
                ),
                _eq(r"B_{\text{proj}}(d, g, p) = B_{\text{root}}(d) + \sum_{e \in E_{\text{emb}}(d)} \left[ p \cdot g \cdot \left( B_{\text{child},e}(d) + \Delta_{\text{arr\_key}}(k_e, g) \right) \right] \le 16{,}777{,}216"),
                _p(
                    "When fitting DML workloads yield strictly positive net child insert rates Delta_k > 0 along embedded edges, "
                    "predicted repetitions to the advisory threshold and hard limit follow directly from linear headroom; whenever "
                    "Delta_k <= 0, repetition-to-limit estimates remain explicitly undefined (null)."
                ),
                _h2("4.7 Global Schema Optimization"),
                _p(
                    "Selecting the globally optimal feasible schema solves the constrained combinatorial program:"
                ),
                _eq(r"\min_{S \in \mathcal{S}_{\text{coherent}}} C(S \mid W) \quad \text{subject to} \quad \max_{d \in S} |\operatorname{bson}(d)| \le 16{,}777{,}216,\;\; \max_{d \in S} B_{\text{proj}}(d, 2.0, 1.0) \le 16{,}777{,}216"),
                _p(
                    "Deterministic beam search (width B = 32) expands relationship assignments sequentially, pruning structurally "
                    "incoherent parent cycles, checking cumulative nested BSON footprints at each step, and ranking full plans "
                    "with the template-level evaluator (Section 4.4)."
                ),
                _h2("4.8 Differential Correctness"),
                _p(
                    "For every supported query template q with MySQL result bag R_SQL(q) and hand-written MQL result bag R_MQL(q), "
                    "differential equivalence holds iff typed canonicalized normal forms coincide after exact Decimal/float (1e-6), "
                    "UTC temporal, NULL-vs-missing, and deterministic ORDER BY tie-pool reconciliation:"
                ),
                _eq(r"\operatorname{Equiv}(q, S) = \mathbb{I}\!\left[ \Phi_{\text{canon}}\!\left(R_{\text{SQL}}(q)\right) = \Phi_{\text{canon}}\!\left(R_{\text{MQL}}(q, S)\right) \right], \qquad \text{RE}(S) = \frac{100}{|\mathcal{Q}_{\text{exec}}(S)|} \sum_{q \in \mathcal{Q}_{\text{exec}}(S)} \operatorname{Equiv}(q, S)"),
                _h2("4.9 Workload Drift"),
                _p(
                    "During adaptive operation over consecutive workload windows w = 0, 1, 2, ..., causal drift detection compares "
                    "window empirical distributions P_tmpl(w) and P_rel(w) against the active baseline distribution P_0 using "
                    "symmetric base-2 Jensen-Shannon divergence (bounded in [0, 1]), coupled with absolute read-ratio shift:"
                ),
                _eq(r"\operatorname{JSD}(P \parallel Q) = \frac{1}{2} D_{\text{KL}}(P \parallel M) + \frac{1}{2} D_{\text{KL}}(Q \parallel M), \quad M = \frac{1}{2}(P + Q)"),
                _eq(r"\text{Trigger}(w) = \mathbb{I}\!\left[ |w| \ge n_{\min} \;\wedge\; \left( \operatorname{JSD}_T(w) \ge \theta_T \;\vee\; |\Delta r_{\text{read}}(w)| \ge \theta_{rw} \;\vee\; \operatorname{JSD}_R(w) \ge \theta_R \right) \right]"),
                _p(
                    "Frozen detector settings enforce persistence p = 2 consecutive triggered windows, cooldown c = 2 suppressed "
                    "windows post-transition, n_min = 30 operations, theta_T = 0.14, theta_rw = 0.25, and theta_R = 0.12, while "
                    "raising TemporalLeakageError if any window index exceeds the causal boundary."
                ),
                _h2("4.10 Migration Break-Even"),
                _p(
                    "Upon causal drift confirmation, an adaptive candidate schema S_cand is synthesized solely from observed windows "
                    "<= w_trigger and evaluated via paired empirical latency probes (R = 3 interleaved pairs) yielding nominal (median) "
                    "and conservative (minimum) per-window latency gains:"
                ),
                _eq(r"G_{\text{nom}} = \operatorname{median}_{i=1..R} \left( L_{\text{cur},i} - L_{\text{cand},i} \right), \qquad G_{\text{cons}} = \min_{i=1..R} \left( L_{\text{cur},i} - L_{\text{cand},i} \right)"),
                _p(
                    "Given measured offline transition migration cost M and switching/probing overhead O, break-even horizons over "
                    "planning window count H are evaluated conservatively as:"
                ),
                _eq(r"\text{BE}_{\text{cons}} = \begin{cases} \left\lceil \dfrac{M + O}{G_{\text{cons}}} \right\rceil, & \text{if } G_{\text{cons}} > 0 \\[8pt] \infty, & \text{if } G_{\text{cons}} \le 0 \end{cases}, \qquad \text{Switch Approved} \iff \left(G_{\text{cons}} > 0\right) \wedge \left(\text{BE}_{\text{cons}} \le H\right)"),
            ],
        },
        # =====================================================================
        # CHAPTER 5
        # =====================================================================
        {
            "num": 5,
            "title": "SYSTEM ARCHITECTURE AND IMPLEMENTATION",
            "blocks": [
                _h2("5.1 Overall Architecture"),
                _p(
                    "The software platform spans 118 Python modules organized into 13 domain packages under src/schema_mig/, backed by "
                    "68 hand-written MQL template implementations under queries/mql/ and automated reproducible drivers under scripts/. "
                    "All heavy engines execute inside an isolated workspace on drive D: without modifying Windows host services, "
                    "pre-existing JDK 24, Anaconda Python, or system PATH settings (Table 8). Because host RAM totals 15.71 GB, "
                    "resource-intensive processes (MySQL 8.4, Spark JVM, MongoDB 8.0) run sequentially during migration and "
                    "workload capture to maintain stable memory headroom."
                ),
                _tbl(8),
                _fig(6),
                _p(
                    "Figure 6 illustrates the complete system pipeline progressing from relational MySQL schema extraction and general_log "
                    "capture through Apache Spark mining, cost calibration, exact BSON optimization, sequential staged ETL migration, "
                    "differential SQL/MQL verification, interleaved benchmarking, and causal adaptive re-decision."
                ),
                _h2("5.2 Dataset and Schema Catalog"),
                _p(
                    "Modules under src/schema_mig/datasets/ and src/schema_mig/catalog/ provision deterministic dataset loaders, "
                    "MySQL schema introspection via INFORMATION_SCHEMA, composite-key preservation, cardinality/fan-out histograms, "
                    "and typed multiset SHA-256 snapshot verification ensuring immutable canonical databases."
                ),
                _h2("5.3 Workload Mining Module"),
                _p(
                    "As shown in Figure 7, src/schema_mig/workloads/ and src/schema_mig/miner/ isolate mixed R/W runs onto *_exp "
                    "copies, manage MySQL general_log toggling safely with credential redaction, parse statements via SQLGlot in "
                    "PySpark 3.5.8 mapPartitions workers, resolve composite/reversed/self-referencing FK predicates against broadcast "
                    "catalogs, and export Parquet/CSV workload summaries without df.toPandas() dependencies."
                ),
                _fig(7),
                _h2("5.4 Baseline Strategy Engine"),
                _p(
                    "All five strategies (B1-B5) emit instances of a unified SchemaMappingPlan intermediate representation under "
                    "src/schema_mig/schema/ and src/schema_mig/baselines/ (Table 9). B1 faithfully reconstructs TMSDRDND rules R1-R6 "
                    "from Erraji et al. [1] with documented adaptations (ASSOCIATION_COLLECTION for attribute-bearing M:N junctions; "
                    "REFERENCE cycle breaks on R2/R5). B2 applies deterministic workload-independent structural safety heuristics. "
                    "B3 attempts naive all-embedding and explicitly records INFEASIBLE status upon detecting ownership cycles or dual "
                    "parents without silent fallback. B4 maps each base table 1:1 to a normalized collection. B5 invokes the workload-aware "
                    "optimizer under fitting workloads."
                ),
                _tbl(9),
                _h2("5.5 Cost Optimization Module"),
                _p(
                    "Under src/schema_mig/cost/ and src/schema_mig/optimizer/, synthetic calibration scripts fit MongoDB 8.0.40 operation "
                    "constants via NNLS, while deterministic beam search (Figure 8) evaluates template-level access summaries, filters "
                    "structurally incoherent edges, checks calibration-uncertainty rank stability, and produces frozen B5 schemas."
                ),
                _h2("5.6 BSON and Growth Engine"),
                _p(
                    "src/schema_mig/bson_feasibility/ constructs canonical target documents spanning all 19 observed SQL column types "
                    "(INTEGER, BIGINT, DECIMAL -> Decimal128, DATE/DATETIME -> UTC datetime, BLOB -> BinData, GEOMETRY -> WKB/SRID), "
                    "executes streaming row-by-row bson.encode size checks against 16,777,216 bytes and depth <= 100, and evaluates "
                    "synthetic 1.25x-5.0x growth projections."
                ),
                _fig(8),
                _h2("5.7 Migration Engine"),
                _p(
                    "The migration engine (src/schema_mig/migration/, Figure 9) avoids simultaneous MySQL+MongoDB memory contention "
                    "through two sequential stages: Stage A (MySQL active, MongoDB stopped) streams PK-ordered relational batches "
                    "into length-prefixed, SHA-256 checksummed .bsonbatch spools on D:; Stage B (MySQL stopped, MongoDB active) "
                    "creates collections with $jsonSchema validators, provisions uniform secondary/unique indexes, inserts batches with "
                    "checkpoint persistence, synchronizes duplicated embeddings, and verifies server $bsonSize sum == spool bytes."
                ),
                _fig(9),
                _h2("5.8 Differential Verification Engine"),
                _p(
                    "Implemented under src/schema_mig/verification/ and queries/mql/, the verification suite executes 68 hand-written "
                    "MQL templates plus 4 supplemental semantic probes against migrated MongoDB targets and compares canonicalized outputs "
                    "with MySQL SQL. Post-write table reconstruction and an intentional fault-correction log (fixing 571 initial "
                    "alignment defects FIX-01 through FIX-08 and preserving 7 SUP_NW_COLLATION unsupported probes) gate benchmark eligibility."
                ),
                _h2("5.9 Benchmarking Engine"),
                _p(
                    "Implemented under src/schema_mig/benchmark/, the confirmatory benchmark harness enforces general_log=OFF, executes "
                    "warm-up rounds, runs 10 paired interleaved held-out workload blocks across datasets, logs raw per-operation timestamps "
                    "for sleep-gap forensics, deduplicates physically identical B2/B4 targets, and computes exact Wilcoxon signed-rank, "
                    "Holm-Bonferroni adjusted p-values, rank-biserial effect sizes, and 10,000-resample paired bootstrap confidence intervals."
                ),
                _h2("5.10 Adaptive Schema Engine"),
                _p(
                    "The adaptive extension (src/schema_mig/adaptive/, Figure 10) executes causal window monitoring (CausalDriftDetector), "
                    "enforces strict no-future-leakage checks (TemporalLeakageError), generates distinct B5 candidates solely from "
                    "confirmed window statistics, runs 3-repetition empirical probes, transitions committed live MongoDB collections via "
                    "offline target reconstruction (using MongoDB documents directly rather than canonical MySQL, backfilling missing "
                    "__ref_* IDs from plan relationships, and fixing NW_W01 auto-increment IDs), verifies post-transition digests, and "
                    "evaluates conservative break-even approval with atomic cutover and rollback safety."
                ),
                _fig(10),
                _h2("5.11 Security and Data Integrity"),
                _p(
                    "System integrity relies on strict privilege separation (catalog_ro read-only access for extraction vs. workload_rw "
                    "on *_exp copies), SHA-256 verification of spool files and artifacts, pre/post-run canonical snapshot digest gates, "
                    "redacted MySQL log capture, and idempotent migration checkpoints tested against 24 fault-injection drills."
                ),
            ],
        },
        # =====================================================================
        # CHAPTER 6
        # =====================================================================
        {
            "num": 6,
            "title": "RESULTS AND DISCUSSION",
            "blocks": [
                _h2("6.1 Experimental Environment"),
                _p(
                    "All experiments ran locally on Windows 11 (Build 22631, 8 physical cores / 12 logical processors, 15.71 GB RAM; "
                    "live free RAM 2.37-3.17 GB during Spark and migration runs) using Python 3.12.11, Eclipse Temurin JDK 17.0.21.1, "
                    "PySpark 3.5.8, MySQL 8.4.13 LTS (256M InnoDB buffer pool), and MongoDB 8.0.40 (1 GB WiredTiger cache). "
                    "To verify software reliability prior to delivery, the repository test suite passed all 149 executed checks "
                    "(113 unit tests, 29 MySQL/Spark integration tests, and 7 MongoDB integration tests) with zero failures."
                ),
                _h2("6.2 Dataset and Workload Results"),
                _p(
                    "Source-to-MySQL content verification confirmed 100% parity across all 4 canonical databases (1,003,983 rows, "
                    "45 base tables, 51 FKs). Across 20 captured general_log executions (12,840 raw events), Apache Spark parsed all "
                    "12,760 workload statements with zero dead letters, achieving 100% template identification and relationship "
                    "recall across 255 relationship workload profiles (22 zero-access). Scalability runs on replay-expanded streams "
                    "remained bounded locally at sub-minute execution up to 100k log statements (Figure 5)."
                ),
                _h2("6.3 Baseline Schema Comparison"),
                _p(
                    "Table 10 summarizes structural and exact BSON classification for baselines B1-B4 across all four canonical datasets. "
                    "Three structural findings govern all subsequent benchmarks: (1) B3 (All-Embedded) is strictly INFEASIBLE across "
                    "every schema due to FK cycles (sakila, northwind) and multi-parent lineitem ownership (TPC-H), and was never "
                    "silently degraded to referencing; (2) B2 (Structure-Driven Heuristic), operating under strict cycle and "
                    "multi-parent safety rules without workload weights, converged cleanly to the identical normalized reference layout as B4 "
                    "on all four datasets (verified via physical SHA-256 fingerprint match); and (3) B1 (reconstructed TMSDRDND) mapped "
                    "connected 1:N edges via Rule R4 DUPLICATED_EMBEDDING, embedding child arrays inside parent collections while "
                    "retaining standalone child collections."
                ),
                _tbl(10),
                _fig(11),
                _h2("6.4 Exact BSON Feasibility"),
                _p(
                    "Figure 11 and Figure 12 confirm empirical NNLS micro-calibration and optimization accuracy: deterministic beam search "
                    "(v2.0.0-template-accounting) achieved exact 0.0 optimality gap across all 9 independent exhaustive-oracle fixtures "
                    "(Table 13). Full row-by-row exact bson.encode scans across all 16 workload-specific B5 plans (mapping to 7 "
                    "distinct physical representations, Table 11) confirmed 0 oversized documents, 0 encoding failures, 0 broken "
                    "references, and 0 duplicate inconsistencies—with maximum B5 document sizes reaching 1,428,984 B on sakila "
                    "(staff:1), 22,544 B on northwind (employees:5), 24,341 B on tpch_sf001, and 214,976 B on tpch_sf01 (Figure 13)."
                ),
                _tbl(11),
                _tbl(12),
                _tbl(13),
                _fig(12),
                _fig(13),
                _fig(14),
                _p(
                    "Under synthetic child_2x cardinality growth projection (Table 12, Figure 14), all 16 B5 schemas remained comfortably "
                    "feasible (highest 2.0x upper bound: 3,255,296 B on sakila, well below the 13,421,772 B 80% advisory threshold and "
                    "16,777,216 B hard cap). Conversely, diagnostic stress testing flagged genuine child_5x risk on baseline sakila/B1.staff "
                    "(up to 17,596,413 B) and rejected 4/4 synthetic overflow stress fixtures (17.11 MB to 29.14 MB) as well as 12/12 "
                    "Phase 5 stress boundary tests."
                ),
                _h2("6.5 Migration Results"),
                _p(
                    "Sequential staged ETL migrated 3,337,160 cumulative source rows across 20 target databases into 2.506 GB exact "
                    "persisted BSON (Table 14, Figure 15). Every migrated target satisfied server $bsonSize == spool_bytes (100% parity) "
                    "with zero broken references or duplicate copy drift, and survived all 24 fault-injection and checkpoint recovery drills."
                ),
                _tbl(14),
                _fig(15),
                _h2("6.6 Differential Correctness"),
                _p(
                    "Differential verification over 68 hand-written MQL templates and semantic probes established 100.0% result "
                    "equivalence across all 6,175 executed evaluation cases: 1,505 read-matrix executions, 350 sequential write/isolation "
                    "tests, and 4,320 held-out replay operations (Table 15, Figure 16). Eight initial implementation/alignment defect "
                    "classes (571 mismatches across FIX-01..FIX-08) were resolved transparently before gating benchmarks, while 215 B3 "
                    "cases remained explicitly excluded (infeasible) and 7 deliberate SUP_NW_COLLATION probes preserved UNSUPPORTED status. "
                    "This proves exact semantic equivalence strictly across the 6,175 executed test cases rather than claiming universal "
                    "SQL-to-MQL decidability."
                ),
                _tbl(15),
                _fig(16),
                _h2("6.7 Comparative Benchmarking"),
                _p(
                    "Primary confirmatory held-out evaluations ran over 10 paired interleaved blocks across feasible strategies "
                    "(B1, B2/B4 shared, B5) plus MySQL 8.4 reference latency (Table 16, Figure 17). Because B4 physically equals B2, "
                    "its 40 reused trials were excluded from duplicate hypothesis tests. Notice that single-host sequential MongoDB $lookup "
                    "and aggregation pipelines exhibit higher absolute latency than indexed relational MySQL on several small/analytical "
                    "templates—highlighting that NoSQL benefits depend heavily on schema locality and workload structure rather than "
                    "universal engine speed."
                ),
                _tbl(16),
                _fig(17),
                _p(
                    "Across logical BSON and physical WiredTiger + index footprints (Table 18, Figure 19), B5 consistently eliminated "
                    "the heavy Rule R4 duplication penalty of reconstructed B1: cutting logical BSON size by 39.07% (northwind), 48.14% "
                    "(sakila), 58.82% (tpch_sf001), and 58.40% (tpch_sf01), while reducing total WiredTiger + index disk usage on "
                    "tpch_sf01 by 50.41% (177.36 MB vs. 357.64 MB). Compared against normalized B2/B4, B5 used virtually identical storage "
                    "on TPC-H (+0.07% to +1.09% BSON) and moderate selective embedding overhead (+26.08% BSON) on sakila. Similarly, "
                    "sequential migration duration (Table 19, Figure 20, n = 3 descriptive repetitions) dropped by 62.19% on tpch_sf01 "
                    "relative to reconstructed B1 (312.74 s vs. 827.06 s). An isolated secondary analytical outlier "
                    "(SEC_BND_tpch_sf01_analytical_fitting_B02__B1, raw wall 13,597.70 s) was invalidated (valid_trial=False) after "
                    "log forensics traced 13,044.91 s of host OS sleep pauses, with both n = 2 valid and n = 3 inclusive sensitivity "
                    "medians preserved transparently."
                ),
                _tbl(18),
                _tbl(19),
                _fig(19),
                _fig(20),
                _h2("6.8 Statistical Analysis"),
                _p(
                    "Exact two-sided Wilcoxon signed-rank tests with Holm-Bonferroni correction across paired held-out blocks (n = 10) "
                    "and 10,000-resample bootstrap CIs (Table 17, Figure 18) yield a rigorous, mixed empirical picture:"
                ),
                _bullets([
                    ("Significant Win (tpch_sf001):", "B5 significantly outperforms reconstructed B1 (median paired speedup 1.0262x, 95% CI [1.0185, 1.0324], p_holm = 0.0078, r_rb = +0.964) and normalized B2 (1.0075x, p_holm = 0.0195)."),
                    ("Statistically Inconclusive (sakila & tpch_sf01):", "B5 shows favorable point estimates on sakila (1.0215x vs. B1, p_holm = 0.1680; 1.0885x vs. B2, p_holm = 0.1680) and tpch_sf01 vs. B1 (1.0996x paired speedup, p_holm = 0.1289), and tracks B2 tightly on tpch_sf01 (0.9958x, p_holm = 0.6953), failing to cross the alpha = 0.05 threshold at n = 10."),
                    ("Statistically Significant Degradation (northwind):", "Reconstructed B1 (12,070.0 ms) and normalized B2 (20,464.4 ms) both significantly outperform B5 (22,919.4 ms; B5 speedup 0.5286x vs. B1 and 0.9061x vs. B2, both p_holm = 0.0039, r_rb = -1.0) because B5's read_heavy choices retained referencing on dense multi-table joins where B1's duplicated arrays eliminated runtime lookups."),
                ]),
                _tbl(17),
                _fig(18),
                _h2("6.9 Ablation Studies"),
                _p(
                    "Proxy and constraint ablations (Table 20) establish the necessity of each optimization term. Dropping read cost "
                    "(no_read) collapses all 16 workload designs to fully referenced B4. Removing write-amplification or duplication "
                    "penalties spikes write proxy cost 3.67x on Northwind balanced traffic and +36.5% storage on Sakila. Crucially, "
                    "Ablation C confirms that removing either the exact 16 MiB ceiling or child_2x growth screen admits illegal or "
                    "near-future-overflow schemas (STRESS_01..04)."
                ),
                _tbl(20),
                _h2("6.10 Workload Drift and Adaptive Results"),
                _p(
                    "Provenance separation is enforced strictly for Contribution N5: offline replay evaluation over test episodes "
                    "yielded drift detection F1 = 0.7143 (precision 0.625, recall 0.8333, mean delay 1.0 window; REPLAY-DERIVED), "
                    "and 24 decision-level policy runs demonstrated that persistence (p=2) and cooldown (c=2) suppressed transient "
                    "oscillations that triggered unnecessary churn in drift-only baselines. In the controlled live Northwind 6-window "
                    "episode (W0-W5, 40 ops/window = 240 total MySQL-backed operations, OBSERVED), drift confirmed causally at W2 "
                    "(using strictly W <= 2 logs, Figure 21), selecting distinct candidate ADAPT_northwind_W02 (moving products->categories "
                    "and products->suppliers to DUPLICATED_EMBEDDING and territories->region to REFERENCE)."
                ),
                _fig(21),
                _fig(22),
                _tbl(21),
                _tbl(22),
                _p(
                    "Live committed-write Mongo-to-Mongo transition (TR_NW_COMMITTED_WRITES, 3,332 root docs) executed in M = 2,857.0 ms "
                    "(1.2 ms cutover; independent rollback drill passed with 0.0 s query interruption). While post-switch query execution "
                    "latency dropped 18.14% across the 6 windows (24,934.96 ms vs. 30,459.40 ms static), measured probe overhead "
                    "(36,933.44 ms live runtime; O = 37,606.79 ms combined optimization + 3x probe accounting) resulted in higher total "
                    "end-to-end episode duration (66,162.34 ms adaptive vs. 30,459.40 ms static). Applying the verified conservative gain "
                    "G_cons = 2,295.13 ms/window from 3 paired probes yields a PROJECTED break-even horizon of BE_cons = 18 windows "
                    "(<= H = 20, projected net savings +5,438.80 ms at W20, Figure 22, Table 22)—clearly labeled as projected beyond "
                    "the 6-window observation span, and distinguishing post-switch measured M (2.857 s) from pre-switch probe/Phase-6 "
                    "estimates (2.813 s / 4.312 s)."
                ),
                _h2("6.11 Discussion"),
                _p(
                    "Synthesizing the empirical record answers seven fundamental systems questions:"
                ),
                _bullets([
                    ("When Embedding Helps:", "Co-accessed parent-child reads with low write frequency (e.g., tpch_sf001 nation-supplier/customer locality) yield genuine lookup elimination without storage blowup."),
                    ("When Referencing Helps:", "Write-intensive or multi-parent schemas stay compact under normalized referencing, avoiding Rule R4's 39%-59% BSON bloat and heavy migration durations."),
                    ("Why B5 Lagged on Northwind:", "Equal weights (0.25 each) penalized small-table duplication overhead on Northwind more aggressively than real MongoDB $lookup overhead warranted on 3,308-row tables; micro-calibration underestimated multi-stage small-collection $lookup penalties relative to raw byte size."),
                    ("Impact of Workload & BSON Constraints:", "Workload R/W mixes directly steered 10 distinct physical B5 layouts across fitting regimes while exact bson.encode + 2x growth prevented structural cycles and boundary failures."),
                    ("Migration & Adaptive Economics:", "Re-decision is rarely free—short-lived drift episodes (< 18 windows on Northwind) lose economically once 40.5 s probing and transition costs are included, proving break-even gating essential in production."),
                ]),
            ],
        },
        # =====================================================================
        # CHAPTER 7
        # =====================================================================
        {
            "num": 7,
            "title": "CONCLUSION AND FUTURE SCOPE",
            "blocks": [
                _h2("7.1 Summary of Completed Contributions"),
                _p(
                    "This project delivered a complete, locally audited relational-to-MongoDB migration and schema optimization framework "
                    "covering all five target contributions (N1-N5) under strict provenance discipline and differential equivalence gating. "
                    "Spark workload mining processed 12,760 MySQL query-log operations with zero dead letters; NNLS-calibrated beam search "
                    "matched exhaustive oracle optima on all 9 fixtures; exact bson.encode plus child_2x screening cleared all 16 B5 plans "
                    "while refusing structurally cyclic B3 schemas; staged BSON-spool migration synchronized 20 MongoDB targets with 100% "
                    "server $bsonSize parity; hand-written MQL passed 6,175/6,175 executed equivalence checks; and the Phase 9 adaptive "
                    "loop verified causal W2 drift detection, safe committed-write transition, rollback, and conservative break-even "
                    "projection across 149/149 passing automated tests."
                ),
                _h2("7.2 Key Technical Takeaways"),
                _bullets([
                    ("Exact BSON Serialization Replaces Row Estimates:", "Only full UTC bson.encode traversal guarantees safety against nested key tags, Decimal128/BinData headers, and skewed fan-out tails."),
                    ("Blind Rule R4 Duplication Is Expensive:", "Independent reconstruction of TMSDRDND suffered 1.6x to 2.4x larger BSON footprints and 2.6x longer tpch_sf01 migration times than workload-aware B5."),
                    ("Honest Statistical Evaluation Prevents Overclaiming:", "Controlled Wilcoxon-Holm testing exposed where workload-driven B5 wins (tpch_sf001), ties inconclusively (sakila, tpch_sf01), or loses significantly (northwind), motivating improved small-table join cost modeling."),
                    ("Break-Even Gating Protects Against Churn:", "Measuring actual probing and migration overheads confirmed that short adaptive windows incur net cost unless drift persists beyond BE_cons = 18 windows."),
                ]),
                _h2("7.3 Methodological and Scope Limitations"),
                _bullets([
                    ("Single-Machine Sequential Constraints:", "Execution on a single 15.71 GB Windows 11 host required sequential database/Spark execution and bounded tpch_sf01 held-out blocks to 180 ops."),
                    ("Reconstructed Base Paper:", "B1 is an independent reconstruction of Erraji et al. [1] because p. 23 of the published paper left code unimplemented."),
                    ("Cost-Model Small-Table Underestimation:", "Linear NNLS micro-calibration underestimated $lookup overhead on dense small-cardinality schemas like northwind and showed poor R^2 (0.0818) on embedded array updates."),
                    ("Bounded MQL & Stale Histogram Scope:", "100.0% result equivalence applies strictly to the 6,175 executed cases with 7 SUP_NW_COLLATION probes preserved unsupported; stale MySQL EXPLAIN estimates occurred on 5 tpch_sf01 templates."),
                    ("Reduced Adaptive Episode Horizon:", "Live Northwind evaluation spanned 6 windows (240 ops); the 18-window break-even point is a conservative projection rather than an extended 20-window observation."),
                    ("Standalone MongoDB & Metadata-Only External Citations:", "Multi-document transactions were evaluated on standalone mongod rather than a replica set, and 13 of 14 bibliography entries rely on verified bibliographic metadata without local full-PDF audits."),
                ]),
                _h2("7.4 Future Research Directions"),
                _numbered([
                    ("Extended Multi-Horizon Live Evaluation & Scale:", "Execute 25+ live adaptive windows on larger TPC-H scale factors (SF >= 1.0) to empirically verify break-even crossing without projection."),
                    ("Join-Graph Calibration Refinement:", "Incorporate collection cardinality ratios and multi-hop $lookup latency terms into NNLS calibration to eliminate small-table join misranking observed on northwind."),
                    ("Replica-Set CDC Online Cutover:", "Deploy MongoDB replica sets with oplog / change-data-capture (CDC) tailing to achieve sub-millisecond dual-write migration without read/write freeze."),
                    ("Automated Plan-Guided Index Co-Design:", "Jointly optimize compound MongoDB indexes alongside embed/reference edge selection rather than fixing uniform index templates."),
                    ("Production Enterprise Log Validation & Full-PDF Literature Audit:", "Evaluate the framework on anonymized production SQL query logs and inspect full texts of the 13 external bibliographic studies."),
                ]),
            ],
        },
    ]

    return SectionDoc(
        front_matter={
            "abstract": abstract_paras,
            "symbols": symbols_list,
        },
        chapters=chapters,
        references=references,
        tables=tables,
        figures=figures,
    )
