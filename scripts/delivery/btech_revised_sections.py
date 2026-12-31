"""Humanized, publication-grade Front Matter and Chapters 1-7 for the REVISED B.Tech report."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from scripts.delivery.btech_revised_tables import (
    RevisedFigureSpec,
    RevisedTableSpec,
    build_revised_figures,
    build_revised_tables,
)
from scripts.delivery.btech_tables import format_ieee_citation, parse_verified_bibtex

PROJECT_META = {
    "title": "WORKLOAD-DRIVEN EMBED/REFERENCE SCHEMA DESIGN",
    "degree": "BACHELOR OF TECHNOLOGY IN COMPUTER SCIENCE AND ENGINEERING",
    "subject_code": "22AIE312",
    "subject_name": "Big Data",
    "students": [
        {"name": "K HIROSHINI", "reg_no": "CH.SC.U4AIE24026", "honorific": "Ms."},
        {"name": "K K SURYESH", "reg_no": "CH.SC.U4AIE24036", "honorific": "Mr."},
    ],
    "supervisor_name": "Dr. G. Bharati Mohan",
    "supervisor_designation": "Project Supervisor",
    "chairperson_title": "Chairperson, Department of Computer Science and Engineering",
    "institution": "AMRITA VISHWA VIDYAPEETHAM",
    "school": "AMRITA SCHOOL OF COMPUTING",
    "campus": "CHENNAI – 601103",
    "submission_date": "December 2026",
    "declaration_date": "31 December 2026",
}


@dataclass
class RevisedSectionDoc:
    front_matter: dict[str, Any]
    chapters: list[dict[str, Any]]
    references: list[str]
    tables: dict[int, RevisedTableSpec]
    figures: list[RevisedFigureSpec]


def _p(text: str) -> dict[str, Any]:
    return {"type": "para", "text": text}


def _h2(text: str) -> dict[str, Any]:
    return {"type": "h2", "text": text}


def _bullets(items: list[tuple[str, str]]) -> dict[str, Any]:
    return {"type": "bullets", "items": items}


def _numbered(items: list[tuple[str, str]]) -> dict[str, Any]:
    return {"type": "numbered", "items": items}


def _eq(latex_math: str, explain: list[tuple[str, str]] | None = None) -> dict[str, Any]:
    return {"type": "equation", "math": latex_math, "explain": explain or []}


def _tbl(num: int) -> dict[str, Any]:
    return {"type": "table", "num": num}


def _fig(num: int) -> dict[str, Any]:
    return {"type": "figure", "num": num}


def build_revised_report_ir(facts: dict[str, Any]) -> RevisedSectionDoc:
    """Assemble the humanized revised report IR grounded in verified workspace artifacts."""
    tables = build_revised_tables(facts)
    figures = build_revised_figures()
    references = [format_ieee_citation(e) for e in parse_verified_bibtex()]

    # Natural 7-part Abstract (~315 words)
    abstract_paras = [
        (
            "Migrating a normalized relational database into a document store such as MongoDB shifts join execution "
            "from a runtime query optimizer to physical document design. For every foreign-key relationship, an engineer "
            "must decide whether to embed child records inside parent documents for single-round-trip reads or reference "
            "them across separate collections to limit write amplification, storage duplication, and exposure to MongoDB's "
            "16,777,216-byte (16 MiB) BSON document ceiling. Existing structure-driven migration methodologies rely primarily "
            "on static Entity-Relationship cardinalities rather than actual query traffic, leaving real workloads vulnerable to "
            "over-duplication, sub-optimal joins, and unguarded document growth."
        ),
        (
            "To address this gap, we designed and implemented an end-to-end workload-driven relational-to-document schema "
            "design framework linking MySQL 8.4, Apache Spark 3.5.8, and MongoDB 8.0.40. The system mines MySQL general "
            "query logs in Spark using SQLGlot parsing to extract query templates, read/write mixes, and relationship access "
            "profiles. A multi-objective beam search optimizer, calibrated against empirical MongoDB operation costs, selects "
            "hybrid embed-and-reference layouts subject to exact BSON serialization checks and 2.0x child cardinality growth "
            "projections. Migrated schemas are then validated through differential SQL-versus-hand-written-MQL testing before "
            "performance evaluation."
        ),
        (
            "We evaluated five strategies (reconstructed base-paper rules B1, structure-driven B2, all-embedded B3, "
            "normalized B4, and proposed hybrid B5) across four datasets (Sakila, Northwind, and TPC-H SF 0.01/0.1; 1,003,983 "
            "source rows) using 68 query templates and 12,760 mined operations. B3 proved structurally infeasible on all four "
            "schemas due to cycles or multi-parent ownership, whereas all B5 plans remained within the 16 MiB BSON ceiling and "
            "passed all 6,175 executed differential equivalence checks. On held-out workloads, B5 achieved 39.1% to 58.8% "
            "lower logical BSON volume than B1 and a statistically significant speedup on TPC-H SF 0.01 (1.0262x, p_holm = "
            "0.0078), performed comparably on Sakila and TPC-H SF 0.1, and degraded on Northwind (0.5286x vs. B1, p_holm = "
            "0.0039) due to join overhead on small tables. In a reduced-scope six-window Northwind adaptive case study, "
            "Jensen-Shannon-based drift re-decision cut query latency by 18.14% while increasing total episode time to "
            "66,162.34 ms due to switching overhead, yielding a projected break-even horizon of 18 windows."
        ),
    ]

    symbols_list = [
        ("SQL", "Structured Query Language (MySQL 8.4.13 LTS source)"),
        ("NoSQL", "Non-Relational Document Store (MongoDB 8.0.40 target)"),
        ("BSON", "Binary JSON Serialization Format (16,777,216-byte hard ceiling)"),
        ("MQL", "MongoDB Query Language (hand-written evaluation pipelines)"),
        ("ETL", "Extract-Transform-Load Staged Migration Pipeline"),
        ("PK / FK", "Primary Key / Foreign Key Relational Constraint"),
        ("AST", "Abstract Syntax Tree (parsed via SQLGlot MySQL dialect)"),
        ("TMSDRDND", "Two-Layer Migration Methodology (Erraji et al., 2023 [1])"),
        ("B1", "Independent Reconstruction of Base-Paper TMSDRDND Rules"),
        ("B2", "Structure-Driven Workload-Independent Mapping Heuristic"),
        ("B3", "All-Embedded Schema Strategy (infeasible on cyclic/multi-parent graphs)"),
        ("B4", "All-Referenced Normalized Baseline (one table per collection)"),
        ("B5", "Proposed Workload-Driven, BSON-Constrained Hybrid Schema Design"),
        ("N1 - N5", "Five Core Project Contributions (Mining, Cost/Beam, BSON/Growth, Equivalence, Drift)"),
        ("C(S | W)", "Normalized Multi-Objective Schema Cost Function"),
        ("lambda_r,w,d,s", "Normalized Weights for Read, Write, Duplication, and Storage (0.25 default)"),
        ("R(S, W), W(S, W)", "Estimated Read Latency and Write Amplification Costs (ms)"),
        ("D(S), S(S)", "Redundant Payload Duplication and Logical Storage Footprint (bytes)"),
        ("NNLS", "Non-Negative Least Squares Latency Regression Solver"),
        ("JSD", "Symmetric Base-2 Jensen-Shannon Divergence Over Workload Distributions"),
        ("G_nom, G_cons", "Nominal (Median) and Conservative (Minimum) Per-Window Latency Gain (ms/win)"),
        ("BE_cons", "Conservative Break-Even Horizon ceil((M + O) / G_cons) Windows"),
        ("p50 / p95 / p99", "Median, 95th, and 99th Percentile Workload Wall-Clock Latencies"),
        ("IQR / CI", "Interquartile Range / 95% Paired Bootstrap Confidence Interval"),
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
                _p(
                    "Selecting the physical document layout during a relational-to-NoSQL migration determines how queries read, "
                    "update, and store enterprise data. This chapter introduces the architectural trade-offs between embedding and "
                    "referencing in MongoDB, defines the core research problem, and outlines the objectives, scope, and "
                    "contributions of our framework."
                ),
                _h2("1.1 Relational-to-Document Database Migration"),
                _p(
                    "Relational database management systems (RDBMS) organize application data into normalized tables governed by "
                    "primary and foreign key constraints. Normalization prevents update anomalies and allows declarative SQL engines "
                    "to assemble related records dynamically at query time. When organizations migrate relational workloads to "
                    "document-oriented stores such as MongoDB, however, join responsibility shifts from the runtime planner to the "
                    "physical schema design."
                ),
                _p(
                    "For each foreign-key relationship linking a parent and child table, a designer faces two contrasting choices. "
                    "Embedding child records inside the parent document co-locates related data so read queries complete without "
                    "cross-collection $lookup joins, yet increases document size toward MongoDB's 16,777,216-byte (16 MiB) BSON "
                    "ceiling and amplifies writes when embedded elements are updated or duplicated. Referencing keeps normalized "
                    "collections and isolates updates, but forces multi-collection joins during read-heavy paths."
                ),
                _h2("1.2 Problem Statement"),
                _p(
                    "Traditional relational-to-MongoDB migration methods derive embed-versus-reference choices primarily from "
                    "static Entity-Relationship (ER) cardinalities rather than actual database workloads. For example, the "
                    "TMSDRDND methodology [1] applies fixed structural rules—such as duplicating child records on connected "
                    "one-to-many edges—without inspecting query frequencies, read/write ratios, BSON object limits, or future "
                    "cardinality growth."
                ),
                _p(
                    "In practice, workloads vary substantially across read-heavy, balanced, write-heavy, and analytical regimes. "
                    "A static schema either over-embeds—causing heavy storage inflation and write amplification—or over-references, "
                    "incurring avoidable join latency. Furthermore, unconstrained embedding on cyclic or multi-parent schemas "
                    "produces structurally invalid layouts, unverified migrations risk subtle semantic differences between SQL "
                    "and MongoDB Query Language (MQL) outputs, and static designs degrade if application traffic drifts after "
                    "deployment."
                ),
                _h2("1.3 Motivation"),
                _bullets([
                    ("Workload Diversity:", "Identical relational schemas favor different physical layouts depending on whether queries perform parent-child lookups, point updates, or analytical scans."),
                    ("Read-Write and Storage Trade-offs:", "Embedding and duplication accelerate parent reads while increasing logical storage and write fan-out."),
                    ("Hard BSON Ceiling and Growth:", "MongoDB rejects documents exceeding 16,777,216 bytes; a layout that fits at migration time can exceed this bound as child arrays grow."),
                    ("Correctness Before Performance:", "Latency comparisons are meaningful only after proving that migrated collections and hand-written MQL queries match source SQL semantics."),
                    ("Adaptation Economics:", "Re-migrating live data carries real computational cost, so schema changes should trigger only when expected latency gains recover switching overhead."),
                ]),
                _h2("1.4 Objectives"),
                _numbered([
                    ("Environment and Dataset Validation:", "Provision an isolated local stack (MySQL 8.4, Apache Spark 3.5.8, MongoDB 8.0) and load four validated relational datasets."),
                    ("Spark Workload Mining:", "Capture MySQL query logs and mine canonical templates, frequencies, read/write mixes, and relationship access profiles."),
                    ("Constraint-Aware Cost Optimization:", "Calibrate a multi-objective cost model and enforce exact BSON serialization and 2.0x growth feasibility checks."),
                    ("Staged Migration and Differential Testing:", "Migrate relational snapshots sequentially into MongoDB and confirm SQL-versus-hand-written-MQL equivalence prior to benchmarking."),
                    ("Controlled Evaluation and Drift Adaptation:", "Compare strategies B1-B5 statistically and prototype a drift-triggered schema re-decision mechanism with break-even gating."),
                ]),
                _h2("1.5 Research Contributions"),
                _bullets([
                    ("N1 — Spark-Based SQL Log Mining:", "Automated parsing of MySQL general_log traces using Spark and SQLGlot to produce per-relationship workload profiles without fitting/evaluation leakage."),
                    ("N2 — Multi-Objective Schema Optimization:", "Empirically calibrated beam search minimizing combined read, write, duplication, and storage cost across whole schemas."),
                    ("N3 — Exact BSON Feasibility and Growth Screening:", "Row-by-row BSON encoding validation over 19 SQL types paired with synthetic 2.0x child growth projections."),
                    ("N4 — Differential SQL/MQL Verification:", "Result-equivalence gate comparing MySQL SQL against 68 hand-written MQL templates and edge probes across 6,175 executed cases."),
                    ("N5 — Adaptive Drift Re-Decision and Break-Even Analysis:", "Jensen-Shannon-based workload drift detection, empirical candidate probing, offline MongoDB transition, and conservative break-even gating."),
                ]),
                _h2("1.6 Scope"),
                _p(
                    "All experiments ran locally on a single Windows 11 workstation (15.71 GB RAM) using MySQL 8.4.13 LTS as the "
                    "relational source, MongoDB 8.0.40 as the document target, and PySpark 3.5.8 for log mining. Four datasets were "
                    "evaluated: Sakila (47,268 rows), Northwind (3,308 rows), TPC-H SF 0.01 (86,805 rows), and TPC-H SF 0.1 "
                    "(866,602 rows). We compare five strategies: B1 (our independent reconstruction of the base-paper methodology [1]), "
                    "B2 (structure-driven heuristic), B3 (all-embedded, marked infeasible on cycles or multi-parent ownership), "
                    "B4 (all-referenced), and B5 (proposed workload-driven hybrid). All MongoDB queries are hand-written MQL."
                ),
                _h2("1.7 Organization of the Report"),
                _p(
                    "Chapter 2 reviews the base paper [1] and 13 related studies [2]-[14], synthesizing the research gap. Chapter 3 "
                    "describes the datasets, schema topology, and Spark workload mining pipeline. Chapter 4 formalizes the cost, "
                    "BSON, growth, equivalence, drift, and break-even equations. Chapter 5 details the system architecture and "
                    "implementation. Chapter 6 presents our experimental results, statistical analyses, negative findings, and "
                    "adaptive evaluation, followed by conclusions and future scope in Chapter 7."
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
                _p(
                    "This chapter examines prior work on relational-to-NoSQL migration, document schema modeling, workload-driven "
                    "cost optimization, BSON constraints, and query equivalence testing. Each area highlights what earlier studies "
                    "achieved, what limitations remain, and how those gaps motivate our system."
                ),
                _h2("2.1 Relational-to-Document Database Migration"),
                _p(
                    "Early migration frameworks focused on structural automation. Rocha et al. [12] introduced NoSQLayer to parse "
                    "relational metadata and translate persistence layers into document collections, while Alotaibi and Pardede [8] "
                    "systematized cardinality-driven transformation rules across document, column, and graph stores. Complementing "
                    "forward migration, Sevilla Ruiz et al. [14] inferred versioned schemas from existing NoSQL stores, and Yassine "
                    "and Awad [13] analyzed practical SQL-to-NoSQL query timing behaviors. Although these studies established reliable "
                    "structural mappings, they largely treat schema conversion as a static, one-time structural exercise."
                ),
                _p(
                    "The primary base paper for our work, Erraji, Maizate, and Ouzzif [1], proposes the two-layer TMSDRDND "
                    "architecture comprising TSRSNLayer (six relationship rules R1-R6 alongside semantic Mongoose validators, "
                    "indexes, and views) and MDRSNLayer (conceptual ETL). We inspected the full 23-page published PDF and observed "
                    "that Section 7 (p. 23) explicitly leaves implementation of both layers as future work. Consequently, baseline B1 "
                    "in this report is an independent faithful reconstruction of the published TMSDRDND rules rather than original "
                    "author software, incorporating necessary lossless adaptations such as preserving attribute-bearing M:N junctions "
                    "and breaking cyclic self-references."
                ),
                _h2("2.2 MongoDB Schema Design"),
                _p(
                    "Document modeling research in MongoDB centers on balancing 1:1, 1:N, M:N, and recursive relationships. "
                    "Gómez et al. [10], [11] demonstrated experimentally that nesting versus referencing choices significantly "
                    "impact both query latency and storage footprint even within schema-flexible engines. However, structural rules "
                    "alone struggle with unbounded 1:N arrays, multi-parent ownership, and recursive hierarchies (such as employee "
                    "reporting chains), motivating systematic workload-aware selection."
                ),
                _h2("2.3 Workload-Aware Schema Design"),
                _p(
                    "Workload-driven physical design uses observed queries to steer schema layout. de Lima and dos Santos Mello [9] "
                    "proposed workload-guided logical design for document databases, while DBSR [6] and Bansal et al. [5] developed "
                    "automated workload-based document schema recommenders. Similarly, Chen et al. [4] and SDAM [7] incorporate "
                    "query frequencies into aggregate-oriented NoSQL design, and NoSE [2], [3] uses binary integer programming to "
                    "optimize Cassandra column families. A recurring limitation across these studies is that document-store advisors "
                    "often target conceptual design or wide-column stores without end-to-end MySQL-to-MongoDB execution."
                ),
                _h2("2.4 Cost-Based Schema Optimization"),
                _p(
                    "Cost-based frameworks [2], [4], [7] evaluate candidate layouts using analytical models combining read cost, "
                    "write amplification, duplication, and storage overhead. In contrast to purely analytical formulas, micro-benchmarked "
                    "calibration on the target database helps anchor cost terms to real engine behavior, though small-table join "
                    "effects and cache locality can still cause ranking discrepancies that require empirical validation."
                ),
                _h2("2.5 BSON and Document-Size Constraints"),
                _p(
                    "MongoDB enforces a hard 16,777,216-byte BSON object limit and a 100-level nesting cap. Estimating document size "
                    "from average relational row widths undercounts actual BSON overhead because it ignores type tags, field names, "
                    "array-index string keys ('0', '1', ...), Decimal128/BinData headers, and skewed fan-out tails. Our work extends "
                    "prior design frameworks by coupling exact BSON serialization with synthetic child-growth projections."
                ),
                _h2("2.6 Correctness and Differential Verification"),
                _p(
                    "Schema transformations can silently alter null semantics, decimal precision, timezone handling, or multi-document "
                    "writes. While prior migration studies occasionally inspect sample query outputs [13], systematic differential "
                    "testing between source SQL and hand-written MQL across read/write suites remains uncommon. Incorporating an "
                    "automated equivalence gate ensures benchmark timings reflect semantically faithful schemas."
                ),
                _h2("2.7 Research Gap"),
                _p(
                    "Table 1 summarizes our literature audit across the 14 references in the project bibliography. Only the base "
                    "paper [1] was inspected from its full PDF; uninspected internal details of the 13 external studies [2]-[14] are "
                    "marked Not Inspected rather than inferred."
                ),
                _tbl(1),
                _p(
                    "The reviewed studies suggest four specific gaps: (1) static rule translators such as TMSDRDND duplicate connected "
                    "1:N children regardless of workload R/W mix; (2) few optimizers enforce exact BSON serialization alongside "
                    "cardinality growth bounds; (3) automated differential SQL-versus-MQL verification rarely gates performance "
                    "benchmarks; and (4) static migrations lack break-even-disciplined adaptation when workloads shift."
                ),
                _h2("2.8 Proposed Research Direction"),
                _p(
                    "Our project extends this direction by integrating Spark SQL log mining, NNLS-calibrated multi-objective beam "
                    "search, exact BSON and 2.0x growth filtering, staged MySQL-to-MongoDB migration, hand-written MQL equivalence "
                    "testing, and a prototype Jensen-Shannon-based adaptive re-decision loop gated by conservative break-even "
                    "analysis."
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
                _p(
                    "Evaluating relational-to-document schema strategies fairly requires diverse relational topologies and "
                    "grounded query traces. This chapter summarizes the four relational datasets, their structural properties, "
                    "workload capture from MySQL 8.4, Apache Spark log mining, and data partitioning."
                ),
                _h2("3.1 Dataset Overview"),
                _p(
                    "We selected four MySQL 8.4.13 LTS databases spanning transactional and analytical workloads: Sakila (media "
                    "rental OLTP), Northwind (order and inventory ERP with M:N and self-referencing links), TPC-H SF 0.01, and "
                    "TPC-H SF 0.1. Together, these schemas contain 1,003,983 rows across 45 base tables and 51 declared foreign keys "
                    "(Table 2). Each loaded database passed source-to-MySQL content integrity checks using deterministic row ordering "
                    "and typed multiset hashing."
                ),
                _tbl(2),
                _h2("3.2 Relational Schema Catalog"),
                _p(
                    "The schema catalog extractor inspects MySQL metadata to record composite primary keys, foreign-key fan-out "
                    "distributions, cycles, self-references, and bridge junction tables (Table 3). Sakila contains a bidirectional "
                    "store-staff FK cycle, Northwind includes a reflexive self-join on employee reporting alongside three composite-PK "
                    "tables, and TPC-H exhibits multi-parent ownership on lineitem (referencing both orders and partsupp). These "
                    "structural features directly govern whether pure embedding can form valid trees."
                ),
                _tbl(3),
                _h2("3.3 Workload Collection"),
                _p(
                    "To generate realistic workload evidence without altering baseline snapshots, mixed read/write runs (read-heavy "
                    "90/10, balanced 50/50, write-heavy 20/80) ran on isolated experimental database copies, while read-only analytical "
                    "runs executed directly against the immutable source databases. We authored 68 SQL templates (24 Sakila, 22 "
                    "Northwind, and 22 TPC-H-derived shared across both scale factors; write templates TPCH_W01-W08 serve as "
                    "synthetic DML extensions). MySQL general_log captured 20 runs totaling 12,840 raw events and 12,760 workload "
                    "operations (Table 4)."
                ),
                _tbl(4),
                _fig(1),
                _h2("3.4 Spark Workload Mining"),
                _p(
                    "The captured general_log files were processed in Apache Spark 3.5.8 (local mode) using SQLGlot AST parsing. "
                    "Every raw log event was classified into workload, admin, connection, ignored, or unclassified categories, "
                    "parsing all 12,760 workload statements with zero unparsed dead letters (Figure 1). Figures 2 and 3 illustrate "
                    "the mined template frequency distributions and empirical read/write proportions across fitting workloads."
                ),
                _fig(2),
                _fig(3),
                _p(
                    "By joining parsed join predicates and DML targets against the relational catalog, Spark produced 255 "
                    "relationship-level workload profiles (identifying 22 unaccessed edges). Separate replay-expanded log streams "
                    "(Figure 4) confirmed sub-minute Spark mining throughput up to 100,000 statements while remaining isolated from "
                    "schema fitting and evaluation."
                ),
                _fig(4),
                _h2("3.5 Workload Partitioning"),
                _p(
                    "To prevent overfitting, the 20 captured traces were partitioned into 16 fitting runs (used for cost scoring and "
                    "schema selection) and 4 disjoint held-out read-heavy runs reserved exclusively for benchmarking. Separate "
                    "drift schedules and replay logs were isolated for Phase 9 adaptive testing, and MongoDB micro-benchmark "
                    "calibration used synthetic fixtures distinct from all evaluation workloads."
                ),
                _h2("3.6 Data Integrity and Provenance"),
                _p(
                    "Pre- and post-execution typed multiset checksums confirmed that canonical MySQL tables remained unmodified "
                    "throughout workload capture. All dataset and mining artifacts carry SHA-256 digests and provenance metadata "
                    "separating observed MySQL logs, seeded template definitions, EXPLAIN selectivity estimates (noting stale "
                    "histograms on five tpch_sf01 lineitem templates), and replay-expanded scalability runs."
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
                _p(
                    "This chapter formalizes the relational schema graph, document mapping action space, multi-objective cost "
                    "function, exact BSON and growth constraints, differential equivalence metric, Jensen-Shannon drift "
                    "detection, and conservative migration break-even equations used in our implementation."
                ),
                _h2("4.1 Relational Schema Graph"),
                _p(
                    "A relational database is modeled as a directed multigraph G = (T, E), where T is the set of base tables and "
                    "E = {e_1, ..., e_m} is the set of declared foreign-key edges. Each table t in T has row count N_t, column "
                    "count c_t, and average SQL payload width b_bar_t bytes, while each edge e = (t_c -> t_p) carries measured "
                    "mean child fan-out mu_e."
                ),
                _h2("4.2 Schema Mapping Representation"),
                _p(
                    "A candidate schema S assigns each edge e in E a discrete mapping action a_e from the unified action set "
                    "summarized in Table 5. Structural coherence requires that embedded edges form an acyclic ownership forest; "
                    "cyclic edges and reflexive foreign keys resolve to referencing."
                ),
                _tbl(5),
                _h2("4.3 Workload Profile"),
                _p(
                    "For a mined fitting workload W containing canonical templates u in U_W with execution count nu_u, touched "
                    "edge set E_u, and operation class op_u, normalized template frequency and per-relationship read/write "
                    "shares are computed as:"
                ),
                _eq(
                    r"f_u = \frac{\nu_u}{\sum_{v \in U_W} \nu_v}, \qquad R_{\text{share}}(e) = \sum_{u:\, e \in E_u,\, \text{op}_u = \text{SELECT}} f_u",
                    [
                        ("f_u", "normalized execution frequency of template u"),
                        ("nu_u", "observed execution count of template u in workload W"),
                        ("R_share(e)", "fraction of workload reads traversing relationship e"),
                    ],
                ),
                _eq(
                    r"W_{\text{share}}(e) = \sum_{u:\, e \in E_u,\, \text{op}_u \neq \text{SELECT}} f_u",
                    [
                        ("W_share(e)", "fraction of workload write operations modifying relationship e"),
                    ],
                ),
                _h2("4.4 Multi-Objective Cost Function"),
                _p(
                    "The production cost model evaluates each candidate schema S across four components: read cost R(S, W), "
                    "write amplification cost W(S, W), payload duplication D(S), and estimated logical storage S_est(S). Unlike "
                    "naive table-level aggregation, template-level accounting accumulates distinct physical traversals per query "
                    "template execution:"
                ),
                _eq(
                    r"R(S, W) = \sum_{u \in U_W,\, \text{op}_u = \text{SELECT}} \nu_u \cdot \tau_{\text{read}}\!\left(u, \text{root\_kb}(S), \{a_e\}_{e \in E_u}\right)",
                    [
                        ("tau_read", "calibrated per-template read latency estimate (ms)"),
                        ("root_kb(S)", "estimated document payload sizes per root collection (KiB)"),
                    ],
                ),
                _eq(
                    r"W(S, W) = \sum_{u \in U_W,\, \text{op}_u \neq \text{SELECT}} \nu_u \cdot \left( \tau_{\text{base}}(u, S) + \sum_{e \in E_u:\, a_e = \text{DUP\_EMB}} \left(\alpha_{\text{dup}} + \beta_{\text{copy}} \cdot \mu_e\right) \right)",
                    [
                        ("tau_base", "calibrated single-collection write latency (ms)"),
                        ("alpha_dup, beta_copy", "base and per-copy write amplification slopes for duplicated embeddings"),
                    ],
                ),
                _eq(
                    r"D(S) = \sum_{e:\, a_e = \text{DUP\_EMB}} N_{t_c(e)} \cdot \bar{b}_{t_c(e)}, \qquad S_{\text{est}}(S) = \sum_{t \in T} N_t \cdot \hat{b}_{\text{doc}}(t) + \sum_{e \in E} \Delta_{\text{idx/dup}}(e, a_e)",
                    [
                        ("D(S)", "extra duplicated child payload bytes beyond one canonical copy"),
                        ("S_est(S)", "estimated total logical BSON storage including reference and index overhead (bytes)"),
                    ],
                ),
                _p(
                    "To combine milliseconds and bytes on a comparable scale, each component is divided by its dataset-workload "
                    "reference maximum M_k,ref(W) and combined linearly:"
                ),
                _eq(
                    r"C(S \mid W) = \lambda_r \frac{R(S,W)}{R_{\text{ref}}(W)} + \lambda_w \frac{W(S,W)}{W_{\text{ref}}(W)} + \lambda_d \frac{D(S)}{D_{\text{ref}}(W)} + \lambda_s \frac{S_{\text{est}}(S)}{S_{\text{ref}}(W)}",
                    [
                        ("S, W", "candidate schema S and mined workload W"),
                        ("lambda_r, lambda_w, lambda_d, lambda_s", "normalized policy weights summing to 1.0 (0.25 each by default, Table 7)"),
                    ],
                ),
                _p(
                    "Cost parameters are fitted via Non-Negative Least Squares (NNLS) on synthetic calibration probes (Table 6). "
                    "Where an operation fit exhibits low explanatory power (embedded array child update, R^2 = 0.082), the model "
                    "substitutes an empirical conservative fallback constant (0.744 ms)."
                ),
                _tbl(6),
                _tbl(7),
                _h2("4.5 BSON Feasibility"),
                _p(
                    "BSON admissibility is enforced as a hard constraint rather than a soft penalty. Every serialized document d "
                    "produced using UTC-aware PyMongo encoding must satisfy MongoDB's 16 MiB size ceiling and 100-level depth cap:"
                ),
                _eq(
                    r"\left|\operatorname{bson\_encode}(d;\, \text{tz\_aware}=\text{True},\, \text{tzinfo}=\text{UTC})\right| \le 16{,}777{,}216\text{ bytes}, \qquad \operatorname{depth}(d) \le 100",
                    [
                        ("bson_encode(d)", "exact BSON byte representation of document d including _id, field tags, and array keys"),
                        ("depth(d)", "maximum recursive subdocument/array nesting depth"),
                    ],
                ),
                _p(
                    "Plans violating either bound are rejected immediately regardless of cost score. We also track an 80% "
                    "advisory safety threshold (13,421,772 bytes) as an engineering warning margin."
                ),
                _h2("4.6 Growth Model"),
                _p(
                    "To prevent near-limit schemas from failing as child collections expand, we project document size across "
                    "embedded edges E_emb(d) under child growth factor g (primary gate g = 2.0; stress diagnostic g = 5.0) and "
                    "payload growth factor p, explicitly accounting for BSON array-index key overhead:"
                ),
                _eq(
                    r"B_{\text{proj}}(d, g, p) = B_{\text{root}}(d) + \sum_{e \in E_{\text{emb}}(d)} \left[ p \cdot g \cdot \left( B_{\text{child},e}(d) + \Delta_{\text{arr\_key}}(k_e, g) \right) \right] \le 16{,}777{,}216",
                    [
                        ("B_root(d)", "byte size of parent fields excluding embedded child arrays"),
                        ("Delta_arr_key", "exact BSON key-string overhead ('0', '1', '10', ...) across k_e scaled elements"),
                    ],
                ),
                _h2("4.7 Global Schema Optimization"),
                _p(
                    "Schema selection solves the constrained combinatorial minimization:"
                ),
                _eq(
                    r"\min_{S \in \mathcal{S}_{\text{coherent}}} C(S \mid W) \quad \text{subject to} \quad \max_{d \in S} |\operatorname{bson}(d)| \le 16{,}777{,}216,\;\; \max_{d \in S} B_{\text{proj}}(d, 2.0, 1.0) \le 16{,}777{,}216",
                    [
                        ("S_coherent", "set of acyclic, structurally valid schema mappings"),
                    ],
                ),
                _p(
                    "A deterministic beam search (width B = 32) expands edge decisions sequentially, pruning infeasible cycles and "
                    "BSON overflows while scoring complete candidate schemas."
                ),
                _h2("4.8 Differential Correctness"),
                _p(
                    "For each evaluated query q comparing MySQL result bag R_SQL(q) and hand-written MQL result bag R_MQL(q, S), "
                    "result equivalence (RE) measures the percentage of executed queries whose typed canonical representations "
                    "(accounting for Decimal precision, 1e-6 float tolerance, UTC timestamps, nulls, and ORDER BY tie pools) match:"
                ),
                _eq(
                    r"\operatorname{Equiv}(q, S) = \mathbb{I}\!\left[ \Phi_{\text{canon}}\!\left(R_{\text{SQL}}(q)\right) = \Phi_{\text{canon}}\!\left(R_{\text{MQL}}(q, S)\right) \right], \qquad \text{RE}(S) = \frac{100}{|\mathcal{Q}_{\text{exec}}(S)|} \sum_{q \in \mathcal{Q}_{\text{exec}}(S)} \operatorname{Equiv}(q, S)",
                    [
                        ("Phi_canon", "deterministic multiset/ordered canonicalizer for SQL and MQL outputs"),
                        ("Q_exec(S)", "set of supported queries executed against target schema S"),
                    ],
                ),
                _h2("4.9 Workload Drift"),
                _p(
                    "Within the adaptive schema decision framework, incoming query windows w are compared against the active "
                    "baseline distribution using symmetric base-2 Jensen-Shannon divergence (JSD) over template and relationship "
                    "frequencies, combined with absolute read-ratio shift:"
                ),
                _eq(
                    r"\operatorname{JSD}(P \parallel Q) = \frac{1}{2} D_{\text{KL}}(P \parallel M) + \frac{1}{2} D_{\text{KL}}(Q \parallel M), \qquad M = \frac{1}{2}(P + Q)",
                    [
                        ("P, Q", "empirical probability distributions of baseline and current workload windows"),
                        ("D_KL", "Kullback-Leibler divergence (base-2 logarithm, bounding JSD in [0, 1])"),
                    ],
                ),
                _eq(
                    r"\text{Trigger}(w) = \mathbb{I}\!\left[ |w| \ge n_{\min} \;\wedge\; \left( \operatorname{JSD}_T(w) \ge \theta_T \;\vee\; |\Delta r_{\text{read}}(w)| \ge \theta_{rw} \;\vee\; \operatorname{JSD}_R(w) \ge \theta_R \right) \right]",
                    [
                        ("n_min", "minimum window sample count (30 operations)"),
                        ("theta_T, theta_rw, theta_R", "detection thresholds (0.14, 0.25, and 0.12) with persistence p=2 and cooldown c=2"),
                    ],
                ),
                _h2("4.10 Migration Break-Even"),
                _p(
                    "When drift is confirmed, paired empirical probes (R = 3 repetitions) measure per-window latency improvement "
                    "between the current schema and a candidate schema:"
                ),
                _eq(
                    r"G_{\text{nom}} = \operatorname{median}_{i=1..R} \left( L_{\text{cur},i} - L_{\text{cand},i} \right), \qquad G_{\text{cons}} = \min_{i=1..R} \left( L_{\text{cur},i} - L_{\text{cand},i} \right)",
                    [
                        ("L_cur,i, L_cand,i", "measured window wall-clock latencies (ms) for current and candidate deployments"),
                        ("G_nom, G_cons", "nominal (median) and conservative (worst-case) per-window savings"),
                    ],
                ),
                _p(
                    "Given transition migration cost M and switching/probing overhead O, the conservative break-even horizon "
                    "determines whether switching is economically justified within planning horizon H:"
                ),
                _eq(
                    r"\text{BE}_{\text{cons}} = \begin{cases} \left\lceil \dfrac{M + O}{G_{\text{cons}}} \right\rceil, & \text{if } G_{\text{cons}} > 0 \\[8pt] \infty, & \text{if } G_{\text{cons}} \le 0 \end{cases}, \qquad \text{Switch Approved} \iff \left(G_{\text{cons}} > 0\right) \wedge \left(\text{BE}_{\text{cons}} \le H\right)",
                    [
                        ("M, O", "offline transition duration and candidate optimization/probing overhead (ms)"),
                        ("BE_cons, H", "projected conservative break-even window count and planning horizon (H = 20)"),
                    ],
                ),
            ],
        },
        # =====================================================================
        # CHAPTER 5
        # =====================================================================
        {
            "num": 5,
            "title": "SYSTEM ARCHITECTURE AND IMPLEMENTATION",
            "blocks": [
                _p(
                    "This chapter presents the software architecture and modular implementation of our relational-to-MongoDB "
                    "schema design platform. The codebase comprises 118 Python modules organized into 13 domain packages alongside "
                    "hand-written MQL query definitions and automated validation drivers."
                ),
                _h2("5.1 Overall Architecture"),
                _p(
                    "To operate reliably within a 15.71 GB RAM Windows 11 workstation (Table 8), heavy services—MySQL 8.4, the "
                    "Apache Spark JVM, and MongoDB 8.0—run sequentially rather than concurrently during data extraction and bulk "
                    "loading. Figure 5 presents the end-to-end architecture connecting MySQL schema extraction and workload capture "
                    "through Spark mining, optimization, BSON feasibility checks, staged migration, differential equivalence, "
                    "benchmarking, and adaptive re-decision."
                ),
                _tbl(8),
                _fig(5),
                _h2("5.2 Dataset and Schema Catalog"),
                _p(
                    "The dataset and catalog components automate loading MySQL schemas, inspecting foreign-key relationships via "
                    "INFORMATION_SCHEMA, computing child fan-out histograms, and recording snapshot digests so source data remains "
                    "unchanged across all experimental phases."
                ),
                _h2("5.3 Workload Mining Module"),
                _p(
                    "As depicted in Figure 6, the workload-mining pipeline isolates mixed read/write execution onto experimental "
                    "copies, captures MySQL general_log traces, redacts credentials, parses SQL statements via SQLGlot in PySpark "
                    "workers, resolves join and write predicates against the broadcast schema catalog, and exports aggregated "
                    "relationship profiles for optimization and calibration."
                ),
                _fig(6),
                _h2("5.4 Baseline Strategy Engine"),
                _p(
                    "All five schema strategies emit a unified intermediate schema plan (Table 9). Baseline B1 reconstructs the "
                    "published TMSDRDND rules [1] with lossless adaptations for attribute-carrying junctions and cyclic links. "
                    "Baseline B2 applies deterministic structural heuristics, B3 attempts unconstrained all-embedding and refuses "
                    "cyclic or multi-parent schemas as infeasible without fallback, B4 keeps a normalized one-collection-per-table "
                    "layout, and B5 invokes the workload-aware optimizer."
                ),
                _tbl(9),
                _h2("5.5 Cost Optimization Module"),
                _p(
                    "The cost optimization module fits empirical MongoDB operation rates via NNLS on synthetic micro-benchmarks, "
                    "evaluates whole-schema read, write, duplication, and storage terms using template-level accounting, and runs "
                    "deterministic beam search to rank feasible schema layouts (Figure 7)."
                ),
                _h2("5.6 BSON and Growth Engine"),
                _p(
                    "Working in tandem with the optimizer (Figure 7), the BSON engine serializes target documents covering all 19 "
                    "observed SQL types (mapping DECIMAL to Decimal128, DATE/DATETIME to UTC timestamps, BLOB to BinData, and "
                    "spatial columns to WKB envelopes), checks exact byte counts against 16,777,216 bytes and nesting depth <= 100, "
                    "and projects multi-edge child growth at 2.0x and 5.0x."
                ),
                _fig(7),
                _h2("5.7 Migration Engine"),
                _p(
                    "To prevent memory contention between MySQL and MongoDB, migration executes in two sequential stages (Figure 8). "
                    "In Stage A (MySQL active, MongoDB stopped), read-only extraction streams primary-key-ordered batches into "
                    "checksummed BSON spool files on disk. In Stage B (MySQL stopped, MongoDB active), collections are created with "
                    "$jsonSchema validators and uniform secondary indexes, batches are bulk-loaded with checkpoint recovery, "
                    "duplicated embeddings are synchronized, and total persisted $bsonSize is checked against the spool digests."
                ),
                _fig(8),
                _h2("5.8 Differential Verification Engine"),
                _p(
                    "The verification suite executes 68 hand-written MQL templates and four semantic edge probes against each "
                    "migrated MongoDB target, comparing canonicalized outputs against MySQL SQL. Write sequences are further "
                    "checked by reconstructing relational table state after mutations to verify post-write parity before unlocking "
                    "benchmark execution."
                ),
                _h2("5.9 Benchmarking Engine"),
                _p(
                    "The benchmark runner disables general_log, runs warm-up iterations, and executes 10 paired interleaved "
                    "held-out blocks across feasible strategies. Raw per-operation timestamps enable sleep-outlier forensics, while "
                    "statistical evaluation applies paired two-sided Wilcoxon signed-rank tests, Holm-Bonferroni correction, "
                    "rank-biserial effect sizes, and 10,000-resample bootstrap confidence intervals."
                ),
                _h2("5.10 Adaptive Schema Engine"),
                _p(
                    "As shown in Figure 9, the adaptive engine monitors windowed SQL streams using Jensen-Shannon divergence and "
                    "read/write shift rules, enforces temporal anti-leakage checks so only past/current windows inform candidate "
                    "search, runs paired MongoDB probes, gates switching through conservative break-even calculation (deciding "
                    "between Switch and Keep Current), and performs offline Mongo-to-Mongo transitions with rollback support."
                ),
                _fig(9),
                _h2("5.11 Security and Data Integrity"),
                _p(
                    "Throughout the workflow, privilege separation restricts extraction to read-only MySQL accounts while routing "
                    "mutating workloads to experimental copies. SHA-256 hashes guard spool files and exported artifacts, and "
                    "idempotent migration checkpoints were tested across 24 fault-injection recovery drills."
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
                _p(
                    "This chapter presents our experimental findings across dataset integrity, Spark mining, baseline and hybrid "
                    "feasibility, migration throughput, differential SQL/MQL equivalence, held-out latency and storage benchmarks, "
                    "ablation studies, and the reduced-scope Northwind adaptive evaluation."
                ),
                _h2("6.1 Experimental Environment"),
                _p(
                    "All benchmarks ran locally on Windows 11 (8 cores / 12 threads, 15.71 GB total RAM, 2.37-3.17 GB available "
                    "during heavy JVM/database phases) using MySQL 8.4.13 LTS (256 MB InnoDB pool), Apache Spark 3.5.8, and "
                    "MongoDB 8.0.40 (1 GB WiredTiger cache). Prior to final delivery, the automated test suite passed all 149 "
                    "executed tests (113 unit, 29 MySQL/Spark integration, and 7 MongoDB integration tests)."
                ),
                _h2("6.2 Dataset and Workload Results"),
                _p(
                    "Source-to-MySQL checksum verification established complete row and content parity across all four databases "
                    "(1,003,983 rows, 45 tables, 51 FKs). Across the 20 captured general_log executions, Spark and SQLGlot parsed "
                    "all 12,760 workload operations without unparsed dead letters, generating 255 relationship workload profiles "
                    "with 100% template and relationship recall on supported SQL."
                ),
                _h2("6.3 Baseline Schema Comparison"),
                _p(
                    "Table 10 compares structural coherence and exact BSON sizes across baselines B1-B4. Three key structural "
                    "observations emerged. First, B3 (all-embedded) failed structural feasibility on all four schemas due to "
                    "foreign-key cycles (Sakila, Northwind) and multi-parent ownership (TPC-H lineitem), and was refused without "
                    "silent fallback. Second, under strict cycle and multi-parent safety rules without workload weights, B2 "
                    "converged to the exact same normalized collection layout as B4 across all four databases. Third, reconstructed "
                    "B1 applied Rule R4 duplicated embedding on connected 1:N edges, substantially inflating document sizes."
                ),
                _tbl(10),
                _fig(10),
                _h2("6.4 Exact BSON Feasibility"),
                _p(
                    "Figure 10 shows the NNLS micro-benchmark calibration curves, while Figure 11 and Table 13 confirm that "
                    "deterministic beam search matched exhaustive enumeration with 0.0 optimality gap across all nine oracle "
                    "fixtures. Turning to physical document sizes, exact BSON validation found no document-size violations or "
                    "encoding failures across any of the 16 workload-specific B5 plans (which map to seven distinct physical "
                    "layouts, Table 11). Reference and duplicate-consistency checks also passed across all evaluated representations, "
                    "with maximum B5 document sizes remaining well below 16 MiB (Figure 12)."
                ),
                _tbl(11),
                _tbl(12),
                _tbl(13),
                _fig(11),
                _fig(12),
                _fig(13),
                _p(
                    "Under 2.0x child cardinality growth projections (Table 12, Figure 13), all 16 B5 schemas remained feasible "
                    "(peaking at 3,255,296 B on Sakila, comfortably under the 13.42 MB advisory threshold and 16.78 MB hard cap). "
                    "In contrast, 5.0x stress projections flagged overflow risk on baseline sakila/B1.staff (up to 17.60 MB), and "
                    "the feasibility gate correctly rejected all four synthetic overflow stress fixtures (17.11-29.14 MB) and 12 "
                    "Phase 5 stress tests."
                ),
                _h2("6.5 Migration Results"),
                _p(
                    "Across 20 target MongoDB deployments, staged sequential migration transferred 3,337,160 cumulative source rows "
                    "into 2.506 GB of persisted BSON (Table 14, Figure 14). Persisted server $bsonSize matched spooled byte counts "
                    "exactly across every target, and all 24 fault-injection and checkpoint-recovery drills passed."
                ),
                _tbl(14),
                _fig(14),
                _h2("6.6 Differential Correctness"),
                _p(
                    "Differential equivalence testing covered 6,175 eligible executed cases across the 68 hand-written MQL templates "
                    "and semantic probes: 1,505 read-matrix evaluations, 350 write sequences, and 4,320 held-out replay operations "
                    "(Table 15, Figure 15). After resolving 571 initial alignment mismatches across eight root-cause categories, "
                    "all 6,175 executed cases achieved 100.0% result equivalence. We excluded 215 infeasible B3 cases and preserved "
                    "7 Northwind collation edge probes as unsupported. These results establish equivalence for the evaluated "
                    "workloads rather than universal SQL-to-MQL decidability."
                ),
                _tbl(15),
                _fig(15),
                _h2("6.7 Comparative Benchmarking"),
                _p(
                    "Held-out latency benchmarks ran across 10 paired interleaved blocks per dataset for B1, B2/B4 (sharing one "
                    "physical deployment), B5, and MySQL 8.4 (Table 16, Figure 16). Indexed MySQL generally remained faster than "
                    "sequential MongoDB pipelines on small and analytical queries on this single-host setup, underscoring that "
                    "document-store gains depend heavily on access locality."
                ),
                _tbl(16),
                _fig(16),
                _p(
                    "Storage comparisons (Table 18, Figure 18) show that B5 eliminated much of B1's Rule R4 duplication overhead, "
                    "reducing logical BSON volume by 39.1% (Northwind) to 58.8% (TPC-H SF 0.01) and cutting WiredTiger plus index "
                    "disk usage on TPC-H SF 0.1 by 50.41% (177.36 MiB vs. 357.64 MiB). Relative to normalized B2/B4, B5 used near-"
                    "identical space on TPC-H and modest embedding overhead (+26.1% BSON) on Sakila. Sequential migration duration "
                    "(Table 19, Figure 19, n = 3 repetitions) also dropped by 62.2% on TPC-H SF 0.1 compared with reconstructed B1 "
                    "(312.74 s vs. 827.06 s). One secondary analytical trial on TPC-H SF 0.1 (13,597.70 s raw wall) was excluded "
                    "as invalid after log forensics traced 13,044.91 s to host OS sleep pauses, with both n = 2 and n = 3 "
                    "summaries reported."
                ),
                _tbl(18),
                _tbl(19),
                _fig(18),
                _fig(19),
                _h2("6.8 Statistical Analysis"),
                _p(
                    "Two-sided Wilcoxon signed-rank tests with Holm-Bonferroni correction across the 10 independent paired blocks "
                    "and 10,000-resample bootstrap CIs (Table 17, Figure 17) reveal mixed, workload-dependent performance:"
                ),
                _bullets([
                    ("Statistically Significant Gain (TPC-H SF 0.01):", "B5 outperformed reconstructed B1 (1.0262x, 95% CI [1.0185, 1.0324], p_holm = 0.0078, r_rb = +0.964) and normalized B2 (1.0075x, p_holm = 0.0195)."),
                    ("Inconclusive Comparisons (Sakila and TPC-H SF 0.1):", "B5 posted favorable median speedups on Sakila (1.0215x vs. B1; 1.0885x vs. B2, p_holm = 0.1680) and TPC-H SF 0.1 vs. B1 (1.0996x, p_holm = 0.1289), and tracked B2 closely on TPC-H SF 0.1 (0.9958x, p_holm = 0.6953), without reaching statistical significance."),
                    ("Statistically Significant Degradation (Northwind):", "However, this improvement was not consistent across all datasets. On Northwind, both B1 (12,070.0 ms) and B2 (20,464.4 ms) were significantly faster than B5 (22,919.4 ms; B5 speedup 0.5286x vs. B1 and 0.9061x vs. B2, both p_holm = 0.0039, r_rb = -1.0)."),
                ]),
                _tbl(17),
                _fig(17),
                _h2("6.9 Ablation Studies"),
                _p(
                    "Analytical ablation runs (Table 20) confirm that removing read cost collapses all schemas to normalized B4, "
                    "while dropping write or duplication penalties spikes write proxies 3.67x on Northwind balanced workloads and "
                    "increases Sakila storage by 36.5%. Removing either exact BSON size checks or 2.0x growth screening admits "
                    "overflowing synthetic stress designs."
                ),
                _tbl(20),
                _h2("6.10 Workload Drift and Adaptive Results"),
                _p(
                    "Adaptive schema re-decision was evaluated under the approved reduced Phase 9 scope. On offline replay test "
                    "episodes, Jensen-Shannon-based drift detection achieved F1 = 0.7143 (precision 0.625, recall 0.8333, mean delay "
                    "1.0 window), while 24 policy ablations showed that persistence and cooldown suppressed false switching on "
                    "transient spikes. For live execution, a six-window Northwind episode (40 ops/window, 240 total operations) "
                    "confirmed workload drift at window W2 using only causal W <= 2 logs (Figure 20), synthesizing candidate "
                    "ADAPT_northwind_W02."
                ),
                _fig(20),
                _fig(21),
                _tbl(21),
                _tbl(22),
                _p(
                    "An offline Mongo-to-Mongo committed-write transition migrated 3,332 root documents in 2.857 s (1.2 ms cutover), "
                    "and an independent rollback drill succeeded with zero active query interruption. Over the six-window episode, "
                    "query execution latency fell by 18.14% (24,934.96 ms vs. 30,459.40 ms static), but total end-to-end episode "
                    "time rose to 66,162.34 ms because probing and transition overhead (41,226.97 ms) exceeded short-term savings "
                    "(Table 21). Using conservative probe savings (G_cons = 2,295.13 ms/window), the projected break-even horizon "
                    "is 18 windows (Table 22, Figure 21)—an extrapolation beyond the observed six-window run rather than an "
                    "experimentally crossed threshold."
                ),
                _h2("6.11 Discussion"),
                _p(
                    "What worked: Across the evaluated schemas, combining workload mining with exact BSON and growth constraints "
                    "prevented the structural failures seen in all-embedded B3 and eliminated the heavy storage bloat of blind Rule "
                    "R4 duplication in reconstructed B1. Where co-accessed parent-child reads dominated without excessive write "
                    "amplification—most clearly on TPC-H SF 0.01—selective embedding delivered measurable latency gains alongside "
                    "58.8% lower logical BSON volume. Differential MQL verification also proved essential, catching 571 subtle "
                    "alignment issues before any benchmark timing was reported."
                ),
                _p(
                    "What did not work: B5 did not uniformly outperform baselines. On Northwind, B5 was significantly slower than "
                    "both B1 and B2, and on Sakila and TPC-H SF 0.1 the latency differences were statistically inconclusive at "
                    "n = 10 blocks. Furthermore, in the live Northwind adaptive episode, although post-switch query latency dropped "
                    "by 18.14%, total end-to-end time nearly doubled because migration and empirical probing overhead dominated over "
                    "a short six-window horizon."
                ),
                _p(
                    "Why these behaviors occurred: On small, densely connected schemas such as Northwind (3,308 rows), the linear "
                    "NNLS cost model penalized duplication byte overhead while underestimating the fixed pipeline cost of multi-stage "
                    "MongoDB $lookup joins on small collections that fit comfortably in WiredTiger cache. Consequently, B5 retained "
                    "references where B1's duplicated arrays resolved reads in a single document fetch. On larger datasets, in-memory "
                    "cache behavior and host variance widened confidence intervals at n = 10 blocks. In the adaptive episode, running "
                    "three paired empirical probes and an offline transition introduced roughly 40.5 s of overhead, explaining why "
                    "short drift bursts cannot amortize switching immediately."
                ),
                _p(
                    "Practical implication: Practitioners migrating relational systems to MongoDB should prefer selective embedding "
                    "when parent-child co-access is high, child fan-out is bounded well below 16 MiB, and write amplification is "
                    "low. Normalized referencing remains safer for write-heavy or multi-parent graphs, while hybrid optimization "
                    "offers the strongest advantage when storage and migration time matter alongside read latency. Finally, adaptive "
                    "schema switching should be gated by conservative break-even thresholds so transient workload shifts keep the "
                    "current schema rather than incurring unprofitable migration churn."
                ),
            ],
        },
        # =====================================================================
        # CHAPTER 7
        # =====================================================================
        {
            "num": 7,
            "title": "CONCLUSION AND FUTURE SCOPE",
            "blocks": [
                _p(
                    "This final chapter synthesizes what our project accomplished, reflects on the empirical lessons learned—both "
                    "positive and negative—and outlines the boundaries and future directions of the work."
                ),
                _h2("7.1 Summary of Contributions"),
                _p(
                    "This project addressed the problem of migrating normalized MySQL 8 relational schemas to MongoDB 8 without "
                    "relying on workload-blind structural rules or risking silent BSON size and semantic failures. We built an "
                    "integrated pipeline combining Spark SQL log mining, NNLS-calibrated multi-objective beam optimization, exact "
                    "BSON serialization and 2.0x growth gating, staged sequential migration, differential SQL-versus-hand-written-MQL "
                    "verification, and a reduced-scope Jensen-Shannon-based adaptive re-decision prototype."
                ),
                _h2("7.2 Key Technical Findings"),
                _p(
                    "The experimental results demonstrate that workload-aware optimization paired with exact BSON checks reliably "
                    "produces compact, feasible document schemas, avoiding both B3's structural infeasibility and B1's 39.1% to 58.8% "
                    "duplication overhead while passing all 6,175 executed equivalence cases and 149 automated tests. At the same "
                    "time, controlled statistical testing revealed that hybrid B5 is not universally fastest: it significantly "
                    "improved latency on TPC-H SF 0.01, tied inconclusively on Sakila and TPC-H SF 0.1, and degraded significantly "
                    "on Northwind where small-table $lookup pipelines penalized referenced edges. In the live adaptive study, "
                    "switching reduced query latency by 18.14% over six windows, yet total end-to-end cost rose because switching "
                    "and probing overhead requires an estimated 18 windows to break even."
                ),
                _h2("7.3 Limitations"),
                _bullets([
                    ("Single-Host Resource Constraints:", "Running MySQL, Spark, and MongoDB sequentially on a 15.71 GB workstation constrained dataset scale (up to TPC-H SF 0.1) and limited held-out TPC-H SF 0.1 blocks to 180 operations."),
                    ("Reconstructed Base Paper:", "Because the published base paper [1] left execution to future work, B1 reflects our independent reconstruction rather than original author code."),
                    ("Cost-Model Calibration Fidelity:", "Linear NNLS micro-calibration underestimated multi-hop $lookup penalties on small cached tables like Northwind and had weak fit quality on embedded array updates."),
                    ("Bounded Verification and Adaptive Scope:", "MQL equivalence covers the 6,175 executed cases (leaving 7 collation edge probes unsupported), standalone MongoDB replaced replica sets, and live adaptive switching was evaluated on a single six-window Northwind episode rather than all four datasets."),
                    ("External Literature Audit:", "While the base paper [1] was audited from its full PDF, the 13 related studies [2]-[14] were verified via bibliographic metadata only."),
                ]),
                _h2("7.4 Future Scope"),
                _numbered([
                    ("Scale and Multi-Horizon Adaptive Trials:", "Evaluate TPC-H SF 1.0+ and run 25+ live adaptive windows to observe break-even crossing directly without projection."),
                    ("Non-Linear Join Calibration and Joint Indexing:", "Extend the cost model with collection cardinality ratios for small-table lookups and co-optimize secondary indexes alongside embed/reference decisions."),
                    ("Replica-Set Change-Stream Migration:", "Deploy MongoDB replica sets with change-data-capture (CDC) tailing to support online transitions with minimal cutover pause."),
                    ("Production Log Evaluation and Full-PDF Audit:", "Validate the framework on anonymized enterprise SQL logs and complete full-text comparisons across the remaining external references."),
                ]),
            ],
        },
    ]

    return RevisedSectionDoc(
        front_matter={"abstract": abstract_paras, "symbols": symbols_list},
        chapters=chapters,
        references=references,
        tables=tables,
        figures=figures,
    )
