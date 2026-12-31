"""Humanized, publication-grade 25-page content definition for Review 1 FINAL submission."""
from __future__ import annotations

from typing import Any


def _assert_clean(text: str) -> str:
    if "\u2014" in text:
        raise ValueError(f"Em dash detected in Review 1 text: {text[:80]!r}")
    return text


def build_final_review1_content(facts: dict[str, Any]) -> dict[str, Any]:
    """Assemble all sections, tables, figures, links, and reconciled metrics (zero em dashes)."""
    bm = {(r["dataset"], r["strategy_id"]): r for r in facts["bm_heldout"]}
    mig_bm = facts["bm_migration"]
    sg = facts["bm_storage"]
    sva = facts["ad_sva"]
    be = facts["ad_be"]
    tr = facts["ad_trans"]["committed_writes_transition"]

    def _mig(ds: str, key: str) -> tuple[float, float, float, float]:
        r = next(row for row in mig_bm if row["dataset"] == ds and key in row["physical_target_id"])
        return float(r["mean_stage_a_s"]), float(r["mean_stage_b_s"]), float(r["mean_total_s"]), float(r["std_total_s"])

    def _sg(ds: str, ref: str) -> dict[str, str]:
        return next(row for row in sg if row["dataset"] == ds and row["reference_strategy"] == ref)

    cover = {
        "institution": "AMRITA VISHWA VIDYAPEETHAM",
        "school": "AMRITA SCHOOL OF COMPUTING",
        "campus": "CHENNAI CAMPUS",
        "course": "22AIE312: BIG DATA",
        "submission": "CASE STUDY: REVIEW 1 SUBMISSION",
        "title": "WORKLOAD-DRIVEN EMBED/REFERENCE SCHEMA DESIGN",
        "students": [
            "K HIROSHINI (Register No.: CH.SC.U4AIE24026)",
            "K K SURYESH (Register No.: CH.SC.U4AIE24036)",
        ],
        "faculty_name": "Dr. G. Bharathi Mohan",
        "faculty_role": "Assistant Professor (Selection Grade)",
        "department": "Department of Computer Science and Engineering",
        "college_line1": "Amrita School of Computing",
        "college_line2": "Amrita Vishwa Vidyapeetham, Chennai Campus",
        "month": "December 2026",
    }

    abstract_paras = [
        (
            "Relational database management systems store application data across normalized tables joined by primary and "
            "foreign keys, whereas document databases such as MongoDB group related records inside nested BSON documents. "
            "When migrating a relational database to MongoDB, engineers must decide for every relationship whether child "
            "records should be embedded inside parent documents or kept in separate collections linked through identifiers. "
            "Embedding allows read queries to fetch parent and child records together in one round trip, yet increases "
            "document size toward MongoDB's hard 16 MiB limit, introduces redundant copies, and raises update cost. "
            "Referencing preserves compact normalized records, yet adds cross-collection lookup overhead during reads."
        ),
        (
            "Existing rule-based migration approaches rely mainly on static table relationships and do not measure how "
            "applications actually query or modify data. In this project, we analyze real SQL query logs executed on MySQL 8 "
            "using Apache Spark and SQLGlot to extract query templates, read/write proportions, and relationship access "
            "profiles. Using empirical latency rates from MongoDB 8, our optimizer compares alternative layouts under a "
            "weighted cost model covering read cost, write amplification, duplication, and storage, while rejecting any "
            "candidate that violates MongoDB's 16,777,216-byte BSON ceiling or projected 2.0x data growth."
        ),
        (
            "We evaluated five schema strategies across Sakila, Northwind, and scaled TPC-H datasets (1,003,983 total rows) "
            "and validated query equivalence across 6,175 executed SQL-versus-MQL cases. Our hybrid workload-driven schema "
            "eliminated the heavy duplication overhead of the base-paper rules, outperformed baselines on TPC-H SF 0.01, "
            "matched baselines closely on Sakila and TPC-H SF 0.1, and degraded on Northwind due to small-table join overhead. "
            "A six-window adaptive Northwind case study also showed that switching schemas cuts query latency by 18.14 percent "
            "but incurs transition cost requiring a projected 18-window horizon to break even."
        ),
    ]

    sections = [
        # SECTION 1
        {
            "level": 1,
            "page_break_before": True,
            "title": "1. Problem Identification",
            "blocks": [
                ("bullets", [
                    ("Problem ID:", "Not assigned (self-defined case study)"),
                    ("Problem Title:", "Workload-Driven Embed/Reference Schema Design"),
                    ("Domain:", "Big Data, Database Migration, NoSQL Schema Design, and Workload Optimization"),
                ]),
                ("h2", "1.1 Problem Background"),
                ("p", (
                    "Organizations operating relational databases often adopt MongoDB when applications need flexible record "
                    "structures, hierarchical data locality, or simpler horizontal scaling. However, migrating tables from MySQL "
                    "into MongoDB is rarely a direct one-to-one export. Every foreign-key relationship forces a trade-off between "
                    "embedding child items inside parent documents and referencing them across separate collections."
                )),
                ("p", (
                    "Consider a familiar online retail database with a customers table and an orders table linked by a customer "
                    "identifier. As shown in Figure 1, keeping customers and orders in separate MongoDB collections mirrors the "
                    "original normalized design, keeps updates localized, and avoids duplicate records, but forces a runtime $lookup "
                    "join whenever a screen displays a customer alongside order history. Nesting each customer's orders inside "
                    "the customer document eliminates that join during reads, yet increases document size and complicates updates "
                    "when individual orders change or when one child table connects to multiple parents."
                )),
                ("figure", {
                    "file": "final_fig01_embed_vs_ref.png",
                    "width_in": 6.0,
                    "caption": "Figure 1: Conceptual comparison of referencing versus embedding for customer and order records.",
                }),
                ("h2", "1.2 Existing Practice, Challenges, and Proposed Solution"),
                ("p", (
                    "Existing practice often follows static conversion heuristics derived solely from Entity-Relationship (ER) "
                    "cardinality. For example, structural translators typically embed small one-to-many groups or duplicate "
                    "connected child entities without checking whether the application runs read-heavy dashboards, frequent "
                    "updates, or selective point lookups. Three practical difficulties follow from this omission. First, "
                    "embedding high-fan-out or shared tables bloats document footprints and creates update anomalies across "
                    "duplicated copies. Second, unconstrained nesting on cyclic relationships produces invalid infinite trees or "
                    "exceeds MongoDB's 16,777,216-byte BSON object limit. Third, static designs remain frozen even when user "
                    "access patterns evolve after deployment."
                )),
                ("p", (
                    "Our solution bases each embed/reference decision on measured workload behavior mined from MySQL query logs "
                    "using Apache Spark. The framework scores candidate MongoDB schemas across read, write, duplication, and "
                    "storage costs, filters out BSON and growth violations, verifies SQL-to-MQL query equivalence before "
                    "measuring latency, and tests an adaptive break-even gate for post-migration workload drift. This approach "
                    "directly helps database engineers avoid costly redesigns and choose schema layouts justified by evidence."
                )),
            ],
        },
        # SECTION 2
        {
            "level": 1,
            "page_break_before": False,
            "title": "2. Introduction and Problem Statement",
            "blocks": [
                ("h2", "2.1 Relational versus Document Data Models"),
                ("p", (
                    "Relational Database Management Systems (RDBMS) such as MySQL 8 enforce Third Normal Form (3NF) through "
                    "separate tables linked by primary and foreign keys. Storing each entity once prevents update anomalies, "
                    "while a cost-based SQL optimizer selects join algorithms dynamically at query runtime. Document-oriented "
                    "NoSQL stores such as MongoDB 8 follow a different philosophy: related attributes are grouped into "
                    "self-contained BSON (Binary JSON) documents so common application queries read one complete object per access."
                )),
                ("p", (
                    "Because MongoDB does not automatically decide at runtime whether two tables are stored together or apart, "
                    "physical schema layout effectively pre-computes data locality. Choosing embedding co-locates parent and "
                    "child records, eliminating server-side $lookup joins. Choosing referencing preserves small documents and "
                    "clean ownership boundaries, while leaving join assembly to query pipelines."
                )),
                ("h2", "2.2 Why Workload Patterns Govern Schema Quality"),
                ("p", (
                    "Read-heavy and write-heavy workloads place opposite demands on a MongoDB schema. When an application mostly "
                    "reads parent records along with their child details, embedding accelerates retrieval and cuts multi-collection "
                    "coordination. In contrast, when an application frequently inserts, deletes, or updates child attributes across "
                    "multiple duplicated parents, embedding amplifies write work and forces array resizing or multi-copy "
                    "synchronization. Even moderate child duplication can double logical storage size and slow down initial data "
                    "migration."
                )),
                ("p", (
                    "Document growth adds another practical risk. An embedded schema that passes MongoDB's 16,777,216-byte "
                    "(16 MiB) limit at initial load may fail months later if child counts per parent double. Furthermore, cyclic "
                    "foreign keys (such as an employee manager hierarchy or store-to-staff cycle) and multi-parent child tables "
                    "(such as an order line item referencing both an order and a supplier part) make naive all-embedded schemas "
                    "structurally impossible."
                )),
                ("h2", "2.3 Problem Statement and Relevance to Big Data"),
                ("p", (
                    "Problem Statement: Traditional relational-to-MongoDB migration methods convert schemas primarily using static "
                    "structural rules without accounting for observed workload access frequencies, write amplification, storage "
                    "bloat, or hard BSON limits. The problem is to mine SQL workload traces, select a feasible hybrid "
                    "embed/reference MongoDB schema optimizing combined read, write, duplication, and storage cost, verify "
                    "semantic equivalence between SQL and MongoDB queries, and determine economically when workload drift justifies "
                    "schema re-decision."
                )),
                ("p", (
                    "This task belongs directly to Big Data engineering for four reasons. First, we process multiple multi-table "
                    "relational datasets totaling over one million source rows across varied analytical and transactional schemas. "
                    "Second, raw SQL query logs are ingested and parsed using distributed data-processing abstractions in Apache "
                    "Spark, transforming raw text logs into structured workload profiles at scales up to 100,000 replayed events. "
                    "Third, our migration stage streams and serializes over 2.5 GB of cumulative BSON payload across twenty target "
                    "databases using bounded-memory spool files. Fourth, controlled benchmarking compares multiple baselines "
                    "across latency, throughput, and physical WiredTiger storage."
                )),
            ],
        },
        # SECTION 3
        {
            "level": 1,
            "page_break_before": True,
            "title": "3. Objectives",
            "blocks": [
                ("p", (
                    "To turn the problem statement into an implemented and testable system, we structured our work around five "
                    "concrete objectives spanning relational inspection, workload mining, optimization, verification, and "
                    "adaptation (Table 1)."
                )),
                ("table", {
                    "caption": "Table 1: Summary of Project Objectives, Rationale, Implementation Approach, and Evaluation Criteria",
                    "widths": [1.25, 1.65, 1.75, 1.60],
                    "aligns": ["L", "L", "L", "L"],
                    "headers": ["Objective", "Why It Matters", "Implemented Approach", "Evaluation Metric"],
                    "rows": [
                        ["1. Schema & Relationship Analysis", "Identifies cycles, multi-parent ownership, and skew before choosing layouts.", "Extract MySQL metadata, PK/FK keys, composite links, and fan-out histograms.", "Catalog completeness across all 45 tables and 51 FKs."],
                        ["2. Spark SQL Workload Mining", "Replaces guesses about query traffic with measured read/write counts.", "Capture MySQL general_log; parse via SQLGlot in PySpark workers.", "Zero unparsed dead letters across 12,760 workload ops."],
                        ["3. Cost & BSON Schema Optimization", "Balances read speed against write cost, storage, and 16 MiB limits.", "Calibrate NNLS latency weights; run beam search with exact BSON checks.", "0.0 gap vs. exhaustive oracle; 16/16 B5 plans <= 16 MiB."],
                        ["4. Migration & Correctness Gate", "Ensures fast layouts never change query answers or lose data integrity.", "Sequential BSON-spool migration; hand-written MQL equivalence suite.", "100% server $bsonSize parity; 6,175/6,175 MQL checks pass."],
                        ["5. Benchmarks & Drift Adaptation", "Measures real wins/losses and checks if switching churn pays off.", "Paired held-out trials (B1-B5) plus live 6-window Northwind drift test.", "Holm-Wilcoxon latency p-values and break-even window horizon."],
                    ],
                }),
                ("p", (
                    "Each objective builds directly on the previous stage: schema catalogs feed Spark log mining, workload "
                    "profiles drive multi-objective optimization, feasibility gates guard staged migration, and verified MongoDB "
                    "deployments enable fair benchmarking and adaptive re-decision."
                )),
            ],
        },
        # SECTION 4
        {
            "level": 1,
            "page_break_before": True,
            "title": "4. Proposed Methodology",
            "blocks": [
                ("p", (
                    "Our framework organizes relational-to-document migration into a ten-step engineering pipeline (Figure 2). "
                    "First, structural metadata and SQL workload logs are extracted from MySQL 8 and summarized by Apache Spark. "
                    "Next, baseline and workload-driven designs are scored, filtered against MongoDB's 16 MiB BSON boundary, "
                    "and migrated sequentially into MongoDB 8. Finally, differential MQL equivalence unlocks controlled latency "
                    "benchmarking and break-even adaptive switching."
                )),
                ("figure", {
                    "file": "arch_01_system_overview.png",
                    "width_in": 6.15,
                    "caption": "Figure 2: End-to-end workload-driven schema design, migration, verification, and adaptive system architecture.",
                }),
                ("h2", "4.1 Relational Schema Analysis"),
                ("p", (
                    "The catalog extractor inspects MySQL INFORMATION_SCHEMA tables to record every base table, single or "
                    "composite primary key, and declared foreign key. Beyond schema structure, the profiler executes bounded SQL "
                    "queries to measure child fan-out distributions (mean, median, 95th percentile, 99th percentile, and maximum "
                    "children per parent) and average SQL payload width. It also flags structural graph hazards: bidirectional "
                    "foreign-key cycles (store and staff in Sakila), reflexive self-joins (employee reporting lines in Northwind), "
                    "bridge junction tables (film_actor, order details), and multi-parent child tables (lineitem in TPC-H)."
                )),
                ("h2", "4.2 SQL Workload Collection"),
                ("p", (
                    "Realistic performance design requires grounded query traffic. We authored 68 canonical SQL query templates "
                    "covering point lookups, multi-table joins, aggregations, inserts, updates, and deletes across the datasets. "
                    "Using fixed random seeds, the workload runner executes read-heavy (90/10 read/write), balanced (50/50), "
                    "write-heavy (20/80), and analytical (100/0) schedules. Mutating workloads execute strictly against isolated "
                    "experimental database copies, while read-only analytical workloads run against unmodified canonical databases. "
                    "During capture runs, MySQL's general_log writes raw executed statements to disk, then turns off immediately "
                    "after capture so logging overhead never contaminates timed benchmarks."
                )),
                ("h2", "4.3 Apache Spark Workload Mining"),
                ("p", (
                    "Apache Spark 3.5.8 (local mode with two worker threads) ingests raw multi-line MySQL logs and filters out "
                    "administrative, connection, and transaction control noise while accounting for every raw log line. Inside "
                    "partitioned Spark workers, SQLGlot parses each SQL statement under MySQL dialect into an Abstract Syntax Tree "
                    "(AST), replaces literal constants with placeholders, and computes a template fingerprint. Matching join "
                    "conditions and write targets against a broadcast copy of the relational catalog yields relationship access "
                    "profiles: read frequency, write frequency, co-access counts, and updated column shares for every foreign key "
                    "(Figure 3)."
                )),
                ("figure", {
                    "file": "arch_02_spark_cost_pipeline.png",
                    "width_in": 6.15,
                    "caption": "Figure 3: Apache Spark SQL log mining and leak-free NNLS calibration pipeline.",
                }),
                ("h2", "4.4 Embedding and Referencing Actions"),
                ("p", (
                    "Every foreign-key relationship maps to a discrete structural action in a common intermediate representation: "
                    "REFERENCE (separate collections linked by stored ID fields), EMBED_ONE (single parent object nested inside "
                    "child), EMBED_MANY (array of child subdocuments nested inside parent), DUPLICATED_EMBEDDING (child array "
                    "embedded in parent while also keeping a standalone child collection), or ASSOCIATION_COLLECTION (preserving "
                    "many-to-many bridge attributes such as order line price and quantity). Cyclic and reflexive edges remain "
                    "referenced to guarantee valid acyclic document trees."
                )),
                ("h2", "4.5 Cost-Based Schema Optimization"),
                ("p", (
                    "As illustrated in Figure 4, the optimizer combines the schema graph, mined workload profile, and empirically "
                    "calibrated MongoDB cost coefficients. For each candidate schema, the model estimates four quantities: total "
                    "read query time (R), write amplification cost across updates and duplicated copies (W), extra duplicated "
                    "payload bytes (D), and estimated logical storage size (S). In conceptual terms, Total Cost balances Read Cost, "
                    "Write Cost, Duplication Cost, and Storage Cost. In the actual code, each component is normalized by the "
                    "maximum value observed across candidate designs and combined using policy weights (0.25 each by default)."
                )),
                ("p", (
                    "Latency parameters were fitted via Non-Negative Least Squares (NNLS) regression over separate synthetic "
                    "MongoDB micro-benchmarks so no evaluation query leaked into cost tuning. Where a regression fit showed weak "
                    "correlation (for example, embedded array element updates with R-squared equal to 0.082), the optimizer fell "
                    "back to an empirical constant (0.744 ms). A deterministic beam search (width 32) expands relationship "
                    "choices step by step, summing template-level physical accesses cleanly without over-counting shared tables."
                )),
                ("figure", {
                    "file": "arch_03_optimizer_bson_gate.png",
                    "width_in": 6.15,
                    "caption": "Figure 4: Template-level multi-objective beam search and exact BSON 16 MiB and 2.0x growth gate.",
                }),
                ("h2", "4.6 BSON Feasibility and Growth Screening"),
                ("p", (
                    "MongoDB enforces a hard 16,777,216-byte (16 MiB) limit per BSON document and a nesting depth cap of 100 "
                    "levels. Simply multiplying average relational row widths misses BSON type tags, field name strings, numeric "
                    "array-index keys ('0', '1', '10'), and skewed parent fan-out tails. Therefore, our feasibility filter builds "
                    "lossless BSON documents covering all 19 observed SQL column types using PyMongo's exact BSON encoder. Any "
                    "candidate exceeding 16 MiB, depth 100, or a projected 2.0x child growth upper bound is rejected and repaired "
                    "(by switching heavy embeds back to referencing) rather than penalized mildly."
                )),
                ("h2", "4.7 Sequential Migration Engine"),
                ("p", (
                    "Because running MySQL, Spark, and MongoDB at once can exhaust 16 GB laptop memory, migration runs in two "
                    "bounded-memory stages (Figure 5). In Stage A, with MongoDB stopped, MySQL rows stream in primary-key order, "
                    "assemble into target documents, and write out as SHA-256 checksummed BSON spool batches on drive D:. In "
                    "Stage B, with MySQL stopped, MongoDB starts, creates collections with $jsonSchema validation and uniform "
                    "indexes, bulk-loads the spooled BSON batches using recovery checkpoints, and verifies exact server $bsonSize."
                )),
                ("h2", "4.8 Differential SQL-versus-MQL Verification"),
                ("p", (
                    "Before measuring speed, every deployable schema must pass differential query verification using exclusively "
                    "hand-written MongoDB Query Language (MQL) pipelines (Figure 5). Both MySQL and MongoDB results pass through "
                    "a typed canonicalizer that normalizes Decimal128 numbers, floating-point values within 1e-6 tolerance, UTC "
                    "timestamps, explicit SQL NULL versus missing document fields, and deterministic tie pools for LIMIT queries. "
                    "Mutating write workloads are also verified by reconstructing post-write tables from MongoDB back to relational "
                    "state. This proves exact correctness across evaluated test cases, not universal SQL decidability."
                )),
                ("figure", {
                    "file": "arch_04_migration_equivalence_gate.png",
                    "width_in": 4.90,
                    "caption": "Figure 5: Sequential staged spool migration engine and differential SQL-versus-MQL equivalence gate.",
                }),
                ("h2", "4.9 Comparative Baselines (B1 to B5)"),
                ("p", (
                    "To evaluate whether workload awareness genuinely helps, we compare five distinct schema strategies across all "
                    "four datasets. Strategy B1 is our independent reconstruction of the published TMSDRDND methodology by Erraji "
                    "et al. [1] (which left software implementation to future work, requiring faithful coding plus cycle/junction "
                    "adaptations). Strategy B2 applies a documented, workload-independent structural heuristic. Strategy B3 attempts "
                    "all-embedded migration and is reported as structurally infeasible whenever FK cycles or dual ownership exist, "
                    "without silent fallback to referencing. Strategy B4 maps every table to a normalized referenced collection. "
                    "Strategy B5 is our proposed workload-driven hybrid optimizer."
                )),
                ("h2", "4.10 Adaptive Schema Re-Decision Extension"),
                ("p", (
                    "Because workloads evolve, the adaptive module watches incoming SQL query windows sequentially (Figure 6). "
                    "When symmetric base-2 Jensen-Shannon divergence (over template or relationship mixes) or read/write ratio "
                    "shifts exceed frozen thresholds across two consecutive windows outside cooldown, the system uses strictly "
                    "past/current logs to search for an improved feasible schema. Paired empirical MongoDB probes measure real "
                    "latency savings per window, and a conservative break-even calculation approves switching only if migration and "
                    "probing costs can be recovered within the 20-window planning horizon; otherwise the system keeps the current "
                    "schema to prevent unprofitable migration churn."
                )),
                ("figure", {
                    "file": "arch_05_adaptive_loop.png",
                    "width_in": 4.90,
                    "caption": "Figure 6: Causal workload drift detection and projected break-even re-decision state machine.",
                }),
            ],
        },
        # SECTION 5
        {
            "level": 1,
            "page_break_before": True,
            "title": "5. Dataset Description and Preprocessing",
            "blocks": [
                ("p", (
                    "A credible evaluation of relational-to-document migration cannot rely on one trivial toy schema. We selected "
                    "four MySQL 8.4 databases spanning OLTP transactions, mixed enterprise relationships, and analytical star/snowflake "
                    "joins: Sakila, Northwind, TPC-H SF 0.01, and TPC-H SF 0.1 (Table 2). Together they encompass 1,003,983 source "
                    "rows across 45 base tables and 51 declared foreign keys."
                )),
                ("table", {
                    "caption": "Table 2: Verified Relational Datasets, Structural Counts, and Authoritative Sources",
                    "widths": [1.05, 1.05, 0.55, 0.78, 0.47, 1.20, 1.15],
                    "aligns": ["L", "L", "R", "R", "R", "L", "L"],
                    "headers": ["Dataset", "Domain", "Tbls", "Rows", "FKs", "Source Link", "Key Traits"],
                    "rows": [
                        ["Sakila", "DVD Rental OLTP", "16", "47,268", "22", ("MySQL Sakila v1.5", "https://downloads.mysql.com/docs/sakila-db.zip"), "M:N film links, store-staff cycle"],
                        ["Northwind", "Orders & ERP", "13", "3,308", "13", ("Microsoft SQL Samples", "https://raw.githubusercontent.com/microsoft/sql-server-samples/7f0630c531f83af7b78e371e55401c71b2c0de9c/samples/databases/northwind-pubs/instnwnd.sql"), "Composite PKs, employee self-FK"],
                        ["TPC-H SF 0.01", "Decision Support", "8", "86,805", "8", ("TPC-H Spec (DuckDB dbgen)", "https://www.tpc.org/tpch/"), "Non-official dev scale; lineitem skew"],
                        ["TPC-H SF 0.1", "Decision Support", "8", "866,602", "8", ("TPC-H Spec (DuckDB dbgen)", "https://www.tpc.org/tpch/"), "10x rows; multi-parent joins"],
                    ],
                }),
                ("h2", "5.1 Detailed Dataset Profiles and Sources"),
                ("p", (
                    "Sakila (v1.5, BSD-3-Clause license) is Oracle/MySQL's standard video rental OLTP benchmark containing 16 base "
                    "tables and 7 views. Central entities include film, actor, category, customer, rental, payment, staff, and "
                    "store. It tests two important migration hazards: many-to-many associative tables (film_actor, film_category) "
                    "and a two-table foreign-key cycle connecting store and staff, alongside a spatial GEOMETRY column on address."
                )),
                ("p", (
                    "Northwind (sourced from Microsoft's official instnwnd.sql under MIT license) models small-business order "
                    "processing across 13 tables: customers, orders, order details, products, categories, suppliers, employees, "
                    "shippers, region, and territories. Because Microsoft distributes Northwind in T-SQL format, we created a "
                    "deterministic SQL conversion script preserving all primary keys, three composite primary keys, nullable foreign "
                    "keys, DECIMAL(19,4) currency fields, binary employee photos, and the reflexive Employees.ReportsTo self-reference."
                )),
                ("p", (
                    "TPC-H Derived SF 0.01 and SF 0.1 follow the TPC-H decision-support schema (region, nation, supplier, part, "
                    "partsupp, customer, orders, and lineitem). Rather than downloading external static CSV files, we generated both "
                    "scales locally offline using DuckDB 2.0.1's tpch extension (dbgen at scale factors 0.01 and 0.1) inside an "
                    "isolated generation environment, then loaded the CSV tables into MySQL 8.4 with explicit primary, composite, "
                    "and foreign-key constraints and DECIMAL(15,2) types. As non-official scaled-down research datasets, their "
                    "numbers represent controlled system research rather than official TPC benchmark publications."
                )),
                ("h2", "5.2 Database Preprocessing and Type Integrity"),
                ("p", (
                    "Unlike machine-learning pipelines that impute missing values or normalize feature matrices, relational migration "
                    "preprocessing must preserve every source byte and constraint cleanly. After importing each dataset into "
                    "MySQL 8.4.13, our catalog validator verified zero duplicate primary keys and zero orphaned foreign keys across "
                    "all 51 declared constraints. Source-to-MySQL content parity was checked using deterministic primary-key ordering "
                    "and collision-free typed multiset hashing distinguishing SQL NULL values from literal strings."
                )),
                ("p", (
                    "For MongoDB compatibility, we established an explicit lossless type mapping covering all 19 observed SQL column "
                    "types: standard integers and strings map natively, DECIMAL values map to BSON Decimal128 to prevent binary "
                    "rounding drift, DATE and DATETIME values map to UTC-aware BSON datetimes with explicit date markers where "
                    "needed, BLOB fields map to raw BinData, and spatial geometry columns preserve Well-Known Binary (WKB) bytes "
                    "plus SRID metadata. Every candidate schema then underwent row-by-row exact BSON byte verification before loading."
                )),
                ("h2", "5.3 Workload Partitioning versus Raw Preprocessing"),
                ("p", (
                    "Separate from relational data preprocessing, captured SQL query logs were partitioned cleanly to prevent "
                    "evaluation leakage. Out of 20 captured general_log executions, 16 fitting runs (four mixes across four "
                    "databases) informed Spark relationship profiling and B5 schema selection, while 4 disjoint read-heavy held-out "
                    "runs were withheld strictly for final latency benchmarking. Additional drift schedules and replay traces were "
                    "kept isolated for Phase 9 adaptive experiments."
                )),
            ],
        },
        # SECTION 6
        {
            "level": 1,
            "page_break_before": True,
            "title": "6. Experimental Setup",
            "blocks": [
                ("p", (
                    "All development, mining, migration, verification, and benchmarking ran locally on a single Windows 11 laptop "
                    "to reflect realistic resource-constrained workstation engineering rather than cloud cluster execution. Heavy "
                    "services (MySQL 8.4, Apache Spark JVM, and MongoDB 8.0) were orchestrated sequentially so total RAM usage stayed "
                    "safely inside the 15.71 GB host limit (Table 3)."
                )),
                ("table", {
                    "caption": "Table 3: Verified Single-Workstation Hardware and Software Experimental Configuration",
                    "widths": [1.55, 2.25, 2.45],
                    "aligns": ["L", "L", "L"],
                    "headers": ["Component", "Verified Version / Spec", "Role & Configuration Rationale"],
                    "rows": [
                        ["Host Hardware & OS", "Windows 11 (10.0.22631), 8C/12T AMD64, 15.71 GB RAM", "Single-host execution; 2.37-3.17 GB free RAM during heavy phases."],
                        ["Python & Libraries", "CPython 3.12.11 (PyMySQL, PyMongo, SQLGlot, pytest)", "Isolated environment on drive D: coordinating ETL and checks."],
                        ["Apache Spark & Java", "PySpark 3.5.8 (local[2], 1536 MB), Temurin JDK 17.0.21.1", "Parallel SQL log parsing and template profile aggregation."],
                        ["Source RDBMS", "MySQL 8.4.13 LTS (InnoDB 256 MB buffer)", "Authoritative relational source and general_log trace capture."],
                        ["Target Document DB", "MongoDB 8.0.40 (mongosh 2.14.4, WiredTiger 1 GB cache)", "Document target enforcing 16,777,216-byte BSON object limit."],
                    ],
                }),
                ("h2", "6.1 Experimental Protocol and Fairness Controls"),
                ("p", (
                    "Several strict controls ensured fair comparisons across strategies B1 through B5. First, all baselines loaded "
                    "from the exact same verified MySQL snapshot and received equivalent uniform index templates across primary, "
                    "unique, and foreign-key lookup paths. Second, MongoDB performance benchmarks never started until every "
                    "deployable target achieved 100.0 percent differential equivalence on executed read and write checks. Third, "
                    "MySQL general_log stayed completely off during timed latency runs."
                )),
                ("p", (
                    "In Phase 8 benchmarking, primary held-out evaluation ran 10 interleaved complete blocks per dataset (300 ops "
                    "per trial on Northwind, Sakila, and TPC-H SF 0.01; 180 ops per trial on larger TPC-H SF 0.1 to fit single-laptop "
                    "runtime budgets) plus separate MySQL 8.4 reference runs. Secondary fitting workload benchmarks ran under a "
                    "bounded exploratory protocol (60-op prefixes, 3 blocks), while fresh migration timings ran across 3 repeated "
                    "runs per target. Paired two-sided Wilcoxon signed-rank tests with Holm-Bonferroni correction evaluated statistical "
                    "significance alongside 10,000-resample paired bootstrap confidence intervals."
                )),
            ],
        },
        # SECTION 7
        {
            "level": 1,
            "page_break_before": True,
            "title": "7. Results and Discussion",
            "blocks": [
                ("h2", "7.1 Workload Mining Results"),
                ("p", (
                    "Across 20 captured MySQL general_log executions totaling 12,840 raw events, Apache Spark 3.5.8 and SQLGlot "
                    "parsed all 12,760 SQL workload operations with zero unparsed failures (Figure 7). The miner mapped those queries "
                    "to 68 canonical templates and 255 relationship workload profiles, identifying 22 relationships with zero query "
                    "traffic across fitting workloads. Scalability tests on replay-expanded streams confirmed sub-minute Spark parsing "
                    "up to 100,000 log lines locally."
                )),
                ("figure", {
                    "file": "miner_read_write_mixes.png",
                    "width_in": 6.1,
                    "caption": "Figure 7: Observed MySQL general_log read/write SQL operation mixes across fitting workload schedules.",
                }),
                ("h2", "7.2 Baseline Schema Comparison and Feasibility"),
                ("p", (
                    "Baseline classification uncovered major structural differences (Table 4). Strategy B3 (all-embedded) failed "
                    "structural coherence on every dataset due to foreign-key cycles in Sakila and Northwind and multi-parent "
                    "lineitem ownership in TPC-H, so it was excluded without silent fallback. Under strict cycle and multi-parent "
                    "safety heuristics without workload weights, B2 converged to the identical physical reference layout as normalized "
                    "B4 across all four schemas. Reconstructed B1 applied Rule R4 duplicated embedding to connected one-to-many edges, "
                    "creating large parent arrays. Meanwhile, deterministic beam search matched exhaustive enumeration with 0.0 "
                    "optimality gap on all 9 oracle fixtures, and all 16 workload-specific B5 plans (spanning 7 unique physical "
                    "layouts) passed exact BSON encoding checks and 2.0x growth projections cleanly below 16,777,216 bytes (peaking at "
                    "1,428,984 bytes on Sakila)."
                )),
                ("table", {
                    "caption": "Table 4: Schema Feasibility, Maximum Document BSON Size, and Layout Summary Across Strategies",
                    "widths": [1.05, 0.90, 1.50, 1.15, 1.65],
                    "aligns": ["L", "L", "L", "R", "L"],
                    "headers": ["Dataset", "Strategy", "Structural Status", "Max Doc (B)", "Key Structural Outcome"],
                    "rows": [
                        ["Northwind", "B1 / B2(=B4) / B5", "Feasible (B3 Refused Cycle)", "114,629 (B1)", "B5 peaks at 22,544 B; 0 violations"],
                        ["Sakila", "B1 / B2(=B4) / B5", "Feasible (B3 Refused Cycle)", "2,794,007 (B1)", "B5 peaks at 1,428,984 B; 2x ok"],
                        ["TPC-H SF 0.01", "B1 / B2(=B4) / B5", "Feasible (B3 Refused Own.)", "24,295 (B1)", "B5 peaks at 24,341 B; 2x ok"],
                        ["TPC-H SF 0.1", "B1 / B2(=B4) / B5", "Feasible (B3 Refused Own.)", "214,930 (B1)", "B5 peaks at 214,976 B; 2x ok"],
                    ],
                }),
                ("h2", "7.3 Migration Reconciliation and Differential Correctness"),
                ("p", (
                    "Sequential staged migration deployed 20 MongoDB target databases representing 18 distinct physical layouts. "
                    "Reconciling the migration ledger directly against authoritative output artifacts confirms 3,337,287 cumulative "
                    "source rows migrated into 3,337,238 root MongoDB documents and 2,506,497,154 bytes (2.506 GB) of persisted "
                    "BSON (the 49-document difference stems from northwind/B1 folding 49 employeeterritories rows into reference arrays). "
                    "Server $bsonSize matched spooled bytes 100%, and all 24 fault-injection recovery drills passed. Differential "
                    "verification passed 6,175 out of 6,175 executed SQL-versus-MQL cases across 100% of eligible baselines "
                    "(1,505 reads, 350 writes, 4,320 held-out replays; 215 B3 cases excluded due to structural infeasibility and "
                    "7 Northwind collation probes intentionally preserved as unsupported; Figure 8)."
                )),
                ("figure", {
                    "file": "verification_query_coverage_by_strategy.png",
                    "width_in": 5.5,
                    "caption": "Figure 8: Differential SQL-versus-MQL query coverage across B1, B2, B4, and B5 (B3 excluded as structurally infeasible).",
                }),
                ("h2", "7.4 Held-Out Latency Comparison"),
                ("p", (
                    "Confirmatory held-out latency trials (n = 10 paired blocks, Figure 9, Table 5) revealed genuinely mixed, "
                    "workload-dependent behavior rather than universal superiority for B5. On TPC-H SF 0.01, B5 achieved a modest "
                    "but statistically significant speedup over both reconstructed B1 (1.0262x, p_holm = 0.0078) and B2/B4 (1.0075x, "
                    "p_holm = 0.0195). On Sakila (p_holm = 0.1680) and TPC-H SF 0.1 (1.0996x vs. B1, p_holm = 0.1289), point medians "
                    "favored B5 over B1 without statistical significance. On Northwind, however, B5 suffered a statistically "
                    "significant slowdown versus B1 (0.5286x, p_holm = 0.0039) and B2 (0.9061x, p_holm = 0.0039) because linear NNLS "
                    "cost calibration penalized byte duplication on small 3,308-row tables while underestimating fixed $lookup join "
                    "pipeline costs."
                )),
                ("table", {
                    "caption": "Table 5: Held-Out Workload Median Wall Latency (p50) and Holm-Wilcoxon Tests (n = 10)",
                    "widths": [1.05, 0.85, 0.90, 0.85, 0.85, 0.70, 1.05],
                    "aligns": ["L", "R", "R", "R", "R", "R", "L"],
                    "headers": ["Dataset", "B1 p50 (ms)", "B2=B4 (ms)", "B5 p50 (ms)", "B5/B1 Spd.", "Holm p", "Verdict"],
                    "rows": [
                        ["Northwind", f"{float(bm[('northwind','B1')]['p50_ms']):,.1f}", f"{float(bm[('northwind','B2')]['p50_ms']):,.1f}", f"{float(bm[('northwind','B5')]['p50_ms']):,.1f}", "0.5286x", "0.0039", "B1 faster (Loss)"],
                        ["Sakila", f"{float(bm[('sakila','B1')]['p50_ms']):,.1f}", f"{float(bm[('sakila','B2')]['p50_ms']):,.1f}", f"{float(bm[('sakila','B5')]['p50_ms']):,.1f}", "1.0215x", "0.1680", "Inconclusive"],
                        ["TPC-H SF 0.01", f"{float(bm[('tpch_sf001','B1')]['p50_ms']):,.1f}", f"{float(bm[('tpch_sf001','B2')]['p50_ms']):,.1f}", f"{float(bm[('tpch_sf001','B5')]['p50_ms']):,.1f}", "1.0262x", "0.0078", "Significant Win"],
                        ["TPC-H SF 0.1", f"{float(bm[('tpch_sf01','B1')]['p50_ms']):,.1f}", f"{float(bm[('tpch_sf01','B2')]['p50_ms']):,.1f}", f"{float(bm[('tpch_sf01','B5')]['p50_ms']):,.1f}", "1.0996x", "0.1289", "Inconclusive"],
                    ],
                }),
                ("figure", {
                    "file": "benchmark_01_heldout_workload_latency.png",
                    "width_in": 6.1,
                    "caption": "Figure 9: Held-out read-heavy workload median latency comparison across B1, B2 (= B4), B5, and MySQL 8.4 (n = 10 blocks).",
                }),
                ("h2", "7.5 Storage Footprint and Migration Time"),
                ("p", (
                    "In contrast to mixed latency wins, B5 consistently eliminated Rule R4 storage inflation (Figures 10 and 11, "
                    "Table 6). Across all four datasets, B5 reduced exact logical BSON payload size by 39.1% (Northwind) to "
                    "58.8% (TPC-H SF 0.01) relative to B1, and halved total WiredTiger data plus index footprint on TPC-H SF "
                    "0.1 (177.36 MB vs. 357.64 MB, a 50.41% reduction). Fresh migration timing across three repetitions (Figure "
                    "12) dropped by 62.2% on TPC-H SF 0.1 (312.74 s for B5 vs. 827.06 s for B1). One secondary analytical outlier "
                    "(13,597.70 s) was flagged invalid after log timestamps isolated 13,044.91 s of host OS sleep pauses."
                )),
                ("table", {
                    "caption": "Table 6: Logical BSON Storage and Sequential Migration Duration Comparison (B5 vs. B1)",
                    "widths": [1.05, 0.90, 0.90, 0.85, 1.25, 1.30],
                    "aligns": ["L", "R", "R", "R", "R", "R"],
                    "headers": ["Dataset", "B1 BSON (MiB)", "B5 BSON (MiB)", "BSON Saved", "B1 Migr. (s)", "B5 Migr. (s)"],
                    "rows": [
                        ["Northwind", f"{int(_sg('northwind','B1')['ref_exact_bson_bytes'])/(1024**2):.2f}", f"{int(_sg('northwind','B1')['cand_exact_bson_bytes'])/(1024**2):.2f}", "39.1%", f"{_mig('northwind','_b1_')[2]:.2f}", f"{_mig('northwind','_b5_')[2]:.2f}"],
                        ["Sakila", f"{int(_sg('sakila','B1')['ref_exact_bson_bytes'])/(1024**2):.2f}", f"{int(_sg('sakila','B1')['cand_exact_bson_bytes'])/(1024**2):.2f}", "48.1%", f"{_mig('sakila','_b1_')[2]:.2f}", f"{_mig('sakila','_b5_')[2]:.2f}"],
                        ["TPC-H SF 0.01", f"{int(_sg('tpch_sf001','B1')['ref_exact_bson_bytes'])/(1024**2):.2f}", f"{int(_sg('tpch_sf001','B1')['cand_exact_bson_bytes'])/(1024**2):.2f}", "58.8%", f"{_mig('tpch_sf001','_b1_')[2]:.2f}", f"{_mig('tpch_sf001','_b5_')[2]:.2f}"],
                        ["TPC-H SF 0.1", f"{int(_sg('tpch_sf01','B1')['ref_exact_bson_bytes'])/(1024**2):.2f}", f"{int(_sg('tpch_sf01','B1')['cand_exact_bson_bytes'])/(1024**2):.2f}", "58.4%", f"{_mig('tpch_sf01','_b1_')[2]:.2f}", f"{_mig('tpch_sf01','_b5_')[2]:.2f}"],
                    ],
                }),
                ("figure", {
                    "file": "benchmark_08_logical_bson_storage.png",
                    "width_in": 6.1,
                    "caption": "Figure 10: Exact uncompressed logical BSON size comparison across B1, B2 (= B4), and B5.",
                }),
                ("figure", {
                    "file": "benchmark_09_wiredtiger_physical_storage.png",
                    "width_in": 6.1,
                    "caption": "Figure 11: Physical WiredTiger collection storage footprint (MiB) across B1, B2 (= B4), and B5.",
                }),
                ("figure", {
                    "file": "benchmark_11_migration_time_comparison.png",
                    "width_in": 6.1,
                    "caption": "Figure 12: Repeated fresh sequential migration time (mean with min-max bounds, n = 3 repetitions).",
                }),
                ("h2", "7.6 Adaptive Drift Extension"),
                ("p", (
                    f"Under the reduced Phase 9 scope, offline replay tests yielded drift detection F1 = {facts['ad_drift']['test_evaluation_result']['f1_score']}. "
                    f"In a live six-window Northwind episode (240 total queries), drift confirmed causally at window 2, triggering "
                    f"an offline transition across {tr['root_docs_migrated']:,} committed documents in {tr['total_transition_s']:.3f} s. "
                    f"As shown in Figures 13 and 14, post-switch query execution fell by 18.14% ({float(sva['adaptive_query_execution_ms']):,.2f} ms vs. "
                    f"{float(sva['static_query_execution_ms']):,.2f} ms static), while total end-to-end episode time climbed to "
                    f"{float(sva['adaptive_end_to_end_ms']):,.2f} ms due to 41,226.97 ms of optimization and probe overhead. Using "
                    f"the conservative gain of {be['g_conservative_ms_per_window']:,.2f} ms per window, break-even is projected at "
                    f"{be['break_even_conservative_windows']} windows rather than observed inside the six-window run. Across six "
                    f"decision-policy test episodes, break-even gating eliminated the unnecessary switch triggered by drift-only rules."
                )),
                ("figure", {
                    "file": "adaptive_05_migration_and_breakeven.png",
                    "width_in": 6.1,
                    "caption": "Figure 13: Northwind committed-writes offline transition stages (2.86 s) and projected break-even horizon curve.",
                }),
                ("figure", {
                    "file": "adaptive_06_static_vs_adaptive_and_ablation.png",
                    "width_in": 6.1,
                    "caption": "Figure 14: Window-by-window Northwind execution vs. step overhead (left) and decision-policy ablation (right).",
                }),
                ("h2", "7.7 Interpretation and Lessons Learned"),
                ("p", (
                    "Taken together, our findings show that workload-driven schema optimization clearly protects against structural "
                    "infeasibility and storage bloat while maintaining verified query equivalence. At the same time, the Northwind "
                    "latency slowdown exposed a real weakness in simple linear cost calibration: on small tables fitting in memory, "
                    "fixed MongoDB pipeline and $lookup overhead outweighs byte duplication penalties. Likewise, the Northwind "
                    "adaptive test proved empirically why break-even gating is necessary: without an 18-window sustained traffic "
                    "shift, switching costs outweigh short-term query speedups."
                )),
            ],
        },
        # SECTION 8
        {
            "level": 1,
            "page_break_before": True,
            "title": "8. Limitations and Scope for Improvement",
            "blocks": [
                ("p", (
                    "Recording system boundaries honestly helps frame valid interpretations and guides future engineering "
                    "improvements. Table 7 documents the primary limitations identified across hardware, workloads, "
                    "modeling, and MongoDB deployment architecture."
                )),
                ("table", {
                    "caption": "Table 7: Documented Project Limitations and Planned Engineering Improvements",
                    "widths": [1.55, 2.35, 2.35],
                    "aligns": ["L", "L", "L"],
                    "headers": ["Limitation", "Underlying Technical Reason", "Possible Improvement"],
                    "rows": [
                        ["Single-laptop execution", "15.71 GB RAM forced sequential DB and Spark runs; TPC-H SF 0.1 trials bounded to 180 ops.", "Run larger scale factors (SF 1.0+) on higher-RAM hardware."],
                        ["Controlled synthetic workloads", "Production enterprise MySQL query logs were unavailable in the academic environment.", "Evaluate anonymized production SQL logs if accessible."],
                        ["Linear NNLS cost calibration", "Underestimated fixed multi-hop $lookup costs on small cached tables like Northwind.", "Add collection cardinality ratios and non-linear join terms."],
                        ["Uniform index assumption", "Secondary indexes were fixed across strategies to isolate structural embedding effects.", "Jointly optimize compound indexes alongside embed choices."],
                        ["Standalone mongod instance", "No replica set or oplog; adaptive transitions paused briefly offline (1.2 ms cutover).", "Deploy replica set with change-data-capture (CDC) tailing."],
                        ["Bounded MQL equivalence scope", "Verified 6,175 executed cases over 68 templates; 7 collation probes remain unsupported.", "Extend MQL library and collation handling rules."],
                        ["Strict B3 exclusion & B1 reconstruction", "B3 rejected cycles without fallback; B1 reconstructed published rules [1] without original code.", "Compare partial cycle-breaking variants in ablation tests."],
                        ["Reduced adaptive evaluation scope", "Live adaptive trial ran 6 windows on Northwind; 18-window break-even is projected.", "Run 25+ live windows across multiple datasets."],
                    ],
                }),
            ],
        },
        # SECTION 9
        {
            "level": 1,
            "page_break_before": True,
            "title": "9. Conclusion",
            "blocks": [
                ("p", (
                    "This case study addressed the practical challenge of converting normalized MySQL 8 databases into MongoDB 8 "
                    "document schemas without relying blindly on static table cardinalities. By combining relational catalog "
                    "inspection, Apache Spark SQL query-log mining, empirically calibrated multi-objective beam optimization, exact "
                    "16 MiB BSON and 2.0x growth screening, sequential BSON-spool migration, and differential hand-written MQL "
                    "verification, we built a reproducible end-to-end engineering framework."
                )),
                ("p", (
                    "Experimental evaluations across Sakila, Northwind, and scaled TPC-H datasets demonstrated that workload-driven "
                    "hybrid designs reliably eliminate structural cycle errors and avoid the heavy 39% to 59% storage duplication "
                    "observed in rule-based reconstruction, while passing all 6,175 executed equivalence checks and 149 automated "
                    "regression tests. At the same time, controlled benchmarking showed that hybrid schemas do not win uniformly on "
                    "latency: small cached schemas like Northwind favored embedded duplication over referenced lookups, and adaptive "
                    "re-decision requires sustained multi-window traffic shifts to amortize probing and migration costs. Refining "
                    "small-table join cost modeling and expanding live adaptive trials represent our primary directions for "
                    "subsequent engineering development."
                )),
            ],
        },
        # SECTION 10 & 11
        {
            "level": 1,
            "page_break_before": True,
            "title": "10. GitHub Repository and Committed Version",
            "blocks": [
                ("bullets", [
                    ("GitHub Repository:", "Not yet published."),
                    ("Committed Version:", "Not available. The project is currently maintained inside a local workspace directory (D:\\PROJECTS\\BigData) with no .git repository initialized and no remote origin configured."),
                ]),
                ("p", (
                    "Pending Version Control Milestone: Direct inspection confirmed that local workspace governance kept all code "
                    "and artifacts offline without initializing Git or creating remote repositories. Initializing a local Git "
                    "repository and publishing a tagged release to GitHub remains a pending step before final project archiving."
                )),
            ],
        },
        {
            "level": 1,
            "page_break_before": False,
            "title": "11. AI Tools and Development Assistance",
            "blocks": [
                ("p", (
                    "During the development of this case study, we used AI-assisted tools, including Google Antigravity and ChatGPT, "
                    "to support technical exploration, Python and MQL code development, debugging, interpretation of experimental "
                    "outputs, documentation organization, and evaluation of alternative implementation approaches. These tools helped "
                    "us compare design options and catch edge cases during testing and verification."
                )),
                ("p", (
                    "All scientific claims, schema plans, benchmark latencies, storage sizes, equivalence metrics, and adaptive "
                    "break-even projections reported in this document come directly from recorded implementation artifacts and "
                    "actual MySQL, Apache Spark, and MongoDB runs in our workspace. We inspected and cross-checked the generated "
                    "documentation against underlying CSV, JSON, and Parquet logs before finalizing this submission."
                )),
            ],
        },
        # SECTION 12 & 13
        {
            "level": 1,
            "page_break_before": True,
            "title": "12. References",
            "blocks": [
                ("numbered", [
                    ("", ("A. Erraji, A. Maizate, and M. Ouzzif, \"An Integral Approach for Complete Migration from a Relational Database to MongoDB,\" Journal of the Nigerian Society of Physical Sciences, vol. 5, no. 2, p. 1089, 2023. DOI: 10.46481/jnsps.2023.1089", "https://doi.org/10.46481/jnsps.2023.1089")),
                    ("", ("M. J. Mior, K. Salem, A. Aboulnaga, and R. Liu, \"NoSE: Schema Design for NoSQL Applications,\" IEEE Trans. Knowledge and Data Engineering, vol. 29, no. 10, pp. 2275-2289, 2017. DOI: 10.1109/TKDE.2017.2722412", "https://doi.org/10.1109/TKDE.2017.2722412")),
                    ("", ("L. Chen, A. Davoudian, and M. Liu, \"A workload-driven method for designing aggregate-oriented NoSQL databases,\" Data & Knowledge Engineering, vol. 142, p. 102089, 2022. DOI: 10.1016/j.datak.2022.102089", "https://doi.org/10.1016/j.datak.2022.102089")),
                    ("", ("V. Reniers, D. Van Landuyt, A. Rafique, and W. Joosen, \"A Workload-Driven Document Database Schema Recommender (DBSR),\" Conceptual Modeling (ER 2020), LNCS 12400, pp. 471-484, 2020.", "https://doi.org/10.1007/978-3-030-62522-1_35")),
                    ("", ("B. Namdeo and U. Suman, \"Schema design advisor model for RDBMS to NoSQL database migration,\" Int. Journal of Information Technology, vol. 13, pp. 277-286, 2021.", "https://doi.org/10.1007/s41870-020-00515-8")),
                    ("", ("Apache Software Foundation, \"Apache Spark 3.5.8 Documentation (PySpark).\"", "https://spark.apache.org/docs/3.5.8/")),
                    ("", ("MongoDB, Inc., \"MongoDB 8.0 Manual: Data Modeling and BSON Document Limits.\"", "https://www.mongodb.com/docs/manual/")),
                    ("", ("Oracle Corporation, \"MySQL 8.4 Reference Manual and Sakila Sample Database v1.5.\"", "https://downloads.mysql.com/docs/sakila-db.zip")),
                    ("", ("Microsoft Corporation, \"SQL Server Samples: Northwind Database (instnwnd.sql).\"", "https://raw.githubusercontent.com/microsoft/sql-server-samples/7f0630c531f83af7b78e371e55401c71b2c0de9c/samples/databases/northwind-pubs/instnwnd.sql")),
                    ("", ("Transaction Processing Performance Council, \"TPC-H Decision Support Specification.\"", "https://www.tpc.org/tpch/")),
                ]),
            ],
        },
        {
            "level": 1,
            "page_break_before": True,
            "title": "13. Future Work and Planned Enhancements",
            "blocks": [
                ("p", (
                    "While the present implementation delivers an end-to-end verified baseline across Sakila, Northwind, and "
                    "TPC-H, our empirical findings point directly to five concrete technical extensions for subsequent development:"
                )),
                ("bullets", [
                    ("Non-Linear Cost-Model Calibration:", "Incorporate non-linear join and small-table working-set terms into NNLS calibration so fixed MongoDB aggregation pipeline and $lookup overhead is modeled accurately on compact datasets such as Northwind."),
                    ("Expanded Dataset Diversity and Scale:", "Extend experimental validation beyond Sakila, Northwind, and TPC-H SF 0.1 toward TPC-H SF 1.0 and additional multi-parent operational schemas under higher-memory execution environments."),
                    ("Production-Derived SQL Workloads:", "Augment Spark-mined synthetic schedules with anonymized real-world skewed or bursty query traces while preserving explicit provenance separation between observed logs and controlled benchmarks."),
                    ("Joint Secondary Index Co-Optimization:", "Co-optimize compound secondary MongoDB indexes jointly with embed/reference edge decisions rather than holding uniform post-migration index contracts fixed across all baselines."),
                    ("Extended Adaptive Horizon Validation:", "Execute longer 25+ window adaptive episodes and replica-set change-data-capture (CDC) tailing across multiple datasets to validate sustained end-to-end net savings past the projected 18-window break-even point."),
                ]),
                ("p", (
                    "Addressing these five engineering items alongside publishing the version-controlled Git repository will "
                    "complete the progression from a controlled single-workstation prototype to a broader production-ready "
                    "relational-to-document migration framework."
                )),
            ],
        },
    ]

    # Check zero em dashes everywhere in generated structure
    for s in abstract_paras:
        _assert_clean(s)
    for sec in sections:
        _assert_clean(sec["title"])
        for kind, payload in sec["blocks"]:
            if isinstance(payload, str):
                _assert_clean(payload)
            elif isinstance(payload, list):
                for item in payload:
                    _assert_clean(str(item))
            elif isinstance(payload, dict):
                _assert_clean(str(payload))

    return {"cover": cover, "abstract": abstract_paras, "sections": sections}
