"""Build Review 1 Case Study Word document, PDF preview, and content audit."""
from __future__ import annotations

import subprocess
import tempfile
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

from scripts.delivery.loader import ROOT, load_all_verified_facts

SUBMISSION_DIR = ROOT / "Review 1 Submission"
FIG_DIR = SUBMISSION_DIR / "figures"
SRC_DIR = SUBMISSION_DIR / "sources"


def _build_review1_markdown(facts: dict) -> str:
    bm = {
        (r["dataset"], r["strategy_id"]): r
        for r in facts["bm_heldout"]
    }
    sva = facts["ad_sva"]
    be = facts["ad_be"]

    lines: list[str] = [
        "```{=openxml}",
        '<w:p><w:pPr><w:jc w:val="center"/><w:spacing w:before="120" w:after="40"/></w:pPr><w:r><w:rPr><w:b/><w:sz w:val="32"/><w:color w:val="1E3A5F"/></w:rPr><w:t>AMRITA VISHWA VIDYAPEETHAM</w:t></w:r></w:p>',
        '<w:p><w:pPr><w:jc w:val="center"/><w:spacing w:after="30"/></w:pPr><w:r><w:rPr><w:b/><w:sz w:val="24"/></w:rPr><w:t>AMRITA SCHOOL OF COMPUTING</w:t></w:r></w:p>',
        '<w:p><w:pPr><w:jc w:val="center"/><w:spacing w:after="220"/></w:pPr><w:r><w:rPr><w:b/><w:sz w:val="22"/></w:rPr><w:t>CHENNAI CAMPUS</w:t></w:r></w:p>',
        '<w:p><w:pPr><w:jc w:val="center"/><w:spacing w:before="120" w:after="60"/></w:pPr><w:r><w:rPr><w:b/><w:sz w:val="26"/></w:rPr><w:t>22AIE312 – BIG DATA</w:t></w:r></w:p>',
        '<w:p><w:pPr><w:jc w:val="center"/><w:spacing w:after="280"/></w:pPr><w:r><w:rPr><w:b/><w:sz w:val="24"/><w:color w:val="0F766E"/></w:rPr><w:t>CASE STUDY — REVIEW 1 SUBMISSION</w:t></w:r></w:p>',
        '<w:p><w:pPr><w:jc w:val="center"/><w:spacing w:before="80" w:after="60"/></w:pPr><w:r><w:rPr><w:i/><w:sz w:val="22"/></w:rPr><w:t>Project Title:</w:t></w:r></w:p>',
        '<w:p><w:pPr><w:jc w:val="center"/><w:spacing w:after="280"/></w:pPr><w:r><w:rPr><w:b/><w:sz w:val="32"/></w:rPr><w:t>WORKLOAD-DRIVEN EMBED/REFERENCE SCHEMA DESIGN</w:t></w:r></w:p>',
        '<w:p><w:pPr><w:jc w:val="center"/><w:spacing w:after="60"/></w:pPr><w:r><w:rPr><w:i/><w:sz w:val="22"/></w:rPr><w:t>Submitted by:</w:t></w:r></w:p>',
        '<w:p><w:pPr><w:jc w:val="center"/><w:spacing w:after="30"/></w:pPr><w:r><w:rPr><w:b/><w:sz w:val="24"/></w:rPr><w:t>K HIROSHINI (CH.SC.U4AIE24026)</w:t></w:r></w:p>',
        '<w:p><w:pPr><w:jc w:val="center"/><w:spacing w:after="280"/></w:pPr><w:r><w:rPr><w:b/><w:sz w:val="24"/></w:rPr><w:t>K K SURYESH (CH.SC.U4AIE24036)</w:t></w:r></w:p>',
        '<w:p><w:pPr><w:jc w:val="center"/><w:spacing w:after="60"/></w:pPr><w:r><w:rPr><w:i/><w:sz w:val="22"/></w:rPr><w:t>Submitted to:</w:t></w:r></w:p>',
        '<w:p><w:pPr><w:jc w:val="center"/><w:spacing w:after="30"/></w:pPr><w:r><w:rPr><w:b/><w:sz w:val="24"/></w:rPr><w:t>Dr. G. Bharathi Mohan</w:t></w:r></w:p>',
        '<w:p><w:pPr><w:jc w:val="center"/><w:spacing w:after="20"/></w:pPr><w:r><w:rPr><w:sz w:val="22"/></w:rPr><w:t>Assistant Professor (Selection Grade)</w:t></w:r></w:p>',
        '<w:p><w:pPr><w:jc w:val="center"/><w:spacing w:after="20"/></w:pPr><w:r><w:rPr><w:sz w:val="22"/></w:rPr><w:t>Department of Computer Science and Engineering</w:t></w:r></w:p>',
        '<w:p><w:pPr><w:jc w:val="center"/><w:spacing w:after="20"/></w:pPr><w:r><w:rPr><w:sz w:val="22"/></w:rPr><w:t>Amrita School of Computing</w:t></w:r></w:p>',
        '<w:p><w:pPr><w:jc w:val="center"/><w:spacing w:after="240"/></w:pPr><w:r><w:rPr><w:sz w:val="22"/></w:rPr><w:t>Amrita Vishwa Vidyapeetham, Chennai Campus</w:t></w:r></w:p>',
        '<w:p><w:pPr><w:jc w:val="center"/><w:spacing w:after="60"/></w:pPr><w:r><w:rPr><w:b/><w:sz w:val="22"/></w:rPr><w:t>December 2026</w:t></w:r></w:p>',
        '<w:p><w:r><w:br w:type="page"/></w:r></w:p>',
        "```",
        "",
        "## Table of Contents {.unnumbered .unlisted}",
        "",
        "```{=openxml}",
        '<w:p><w:r><w:fldChar w:fldCharType="begin" w:dirty="true"/></w:r><w:r><w:instrText xml:space="preserve"> TOC \\o "1-2" \\h \\z \\u </w:instrText></w:r><w:r><w:fldChar w:fldCharType="separate"/></w:r><w:r><w:t>Right-click and select Update Field in Word to refresh page numbers.</w:t></w:r><w:r><w:fldChar w:fldCharType="end"/></w:r></w:p>',
        '<w:p><w:r><w:br w:type="page"/></w:r></w:p>',
        "```",
        "",
        "## Abstract / Case Study Overview {.unnumbered}",
        "",
        (
            "Relational databases store information across many normalized tables, whereas document databases such as MongoDB "
            "allow related records to be stored together inside nested documents. During migration from MySQL to MongoDB, we "
            "must decide for each relationship whether child records should be embedded into a parent document or kept in "
            "separate collections linked by references. These design choices directly affect query speed, storage consumption, "
            "read and write performance, data duplication, future document growth, and migration correctness."
        ),
        "",
        (
            "In this case study, we analyze actual SQL query logs using Apache Spark to understand how applications read and "
            "modify data. Based on the mined workload patterns, our system evaluates candidate MongoDB schema designs using a "
            "cost model and filters out layouts that violate MongoDB's 16 MiB (16,777,216-byte) BSON document limit or "
            "projected growth bounds. After migrating data from MySQL 8 to MongoDB 8, we verify query-result equivalence "
            "between SQL and hand-written MongoDB queries across four datasets (Sakila, Northwind, TPC-H SF 0.01, and TPC-H "
            "SF 0.1). We also prototype an adaptive step that evaluates whether schema decisions should change when query "
            "workloads shift over time."
        ),
        "",
        "# 1. Problem Identification",
        "",
        "- **Problem ID:** Not assigned — self-defined case study",
        "- **Problem Title:** Workload-Driven Embed/Reference Schema Design",
        "- **Domain:** Big Data, Database Migration, NoSQL Schema Design and Workload Optimization",
        "",
        "### Problem Background",
        "",
        (
            "Consider a common e-commerce database that stores customers and orders in two separate relational tables. When "
            "moving this data into MongoDB, a developer has two basic options: (1) keep `customers` and `orders` in separate "
            "collections connected by a `customer_id` reference, or (2) embed each customer's orders directly as an array "
            "inside the customer document (Figure 1). Embedding lets a query read a customer and all their orders in one "
            "lookup, but it increases document size and makes order updates or shared data modifications more expensive. "
            "Referencing keeps documents compact and avoids duplicate copies, but requires cross-collection `$lookup` joins "
            "during reads."
        ),
        "",
        "![Figure 1: Conceptual comparison of referencing versus embedding for customers and orders.](figures/diagram1_embed_vs_reference.png)",
        "",
        (
            "This project studies how to select an appropriate MongoDB representation from observed SQL workload patterns "
            "rather than relying only on static table relationships."
        ),
        "",
        "# 2. Introduction and Problem Statement",
        "",
        (
            "Relational Database Management Systems (RDBMS) like MySQL organize data into normalized tables linked by primary "
            "and foreign keys. Organizations increasingly adopt document-oriented databases like MongoDB to represent "
            "hierarchical objects naturally and reduce runtime joins. However, converting a relational schema to MongoDB is "
            "non-trivial because read-heavy and write-heavy workloads behave very differently. A read-heavy application often "
            "benefits from embedding related subdocuments together, whereas a write-heavy application suffers from update "
            "amplification and duplicated copies if the same data is embedded everywhere. Consequently, a single fixed schema "
            "does not suit every workload."
        ),
        "",
        (
            "**Problem Statement:** Traditional relational-to-MongoDB migration methods rely heavily on structural table "
            "relationships without accounting for how applications actually query and update the data. The challenge is to "
            "choose a MongoDB schema that balances query latency, write overhead, duplication, and storage while preserving "
            "data correctness and respecting MongoDB's 16,777,216-byte BSON document limit."
        ),
        "",
        (
            "This problem falls squarely within **Big Data** because it involves processing multiple multi-table datasets "
            "(up to 866,602 rows in our largest scale), mining raw SQL query logs using distributed data-processing concepts "
            "in **Apache Spark**, analyzing relational schema graphs, performing scalable staged BSON data transformation, "
            "and conducting controlled database performance evaluation."
        ),
        "",
        "# 3. Objectives",
        "",
        "1. **Analyze Relational Schemas:** Inspect MySQL tables, primary keys, foreign keys, and cardinality fan-out to identify valid MongoDB embed/reference options.",
        "2. **Mine SQL Workloads with Apache Spark:** Parse MySQL query logs in Spark to extract query templates, read/write mixes, and relationship access profiles.",
        "3. **Optimize Schema Selection:** Compare embedding and referencing using a multi-objective cost model calibrated to MongoDB operation timings.",
        "4. **Ensure Feasibility and Correctness:** Enforce exact 16 MiB BSON size checks, 2.0x document-growth limits, and differential SQL-versus-MQL result equivalence after migration.",
        "5. **Evaluate Performance and Adaptation:** Benchmark five schema strategies (`B1–B5`) fairly and explore whether drift-triggered schema changes pay off over time.",
        "",
        "# 4. Proposed Methodology",
        "",
        (
            "Our system processes relational schemas and SQL query logs through an end-to-end pipeline (Figure 2). First, "
            "we inspect the MySQL schema and capture SQL logs. Apache Spark then mines those logs into relationship access "
            "profiles, which guide a cost-based optimizer and BSON feasibility gate before migrating data into MongoDB and "
            "verifying query correctness."
        ),
        "",
        "![Figure 2: Proposed workload-driven relational-to-MongoDB schema design methodology.](figures/diagram2_methodology_flow.png)",
        "",
        "### 4.1 Step 1 — Relational Schema Analysis",
        "We query MySQL metadata (`INFORMATION_SCHEMA`) to catalog base tables, primary keys, composite keys, foreign keys, self-references, cycles, and child fan-out statistics.",
        "",
        "### 4.2 Step 2 — Workload Collection",
        "Controlled read-heavy, balanced, write-heavy, and analytical SQL workloads are executed against MySQL while temporarily capturing raw statements in the MySQL `general_log`.",
        "",
        "### 4.3 Step 3 — Apache Spark Processing",
        "Apache Spark ingests the captured logs, cleans administrative/connection lines, parses SQL statements with SQLGlot into canonical templates, and aggregates per-relationship read/write frequencies.",
        "",
        "### 4.4 Step 4 — Embedding or Referencing",
        "Each foreign-key relationship can be mapped to referencing (`REFERENCE`), single or array embedding (`EMBED_ONE`, `EMBED_MANY`), duplicated embedding (`DUPLICATED_EMBEDDING`), or an association collection (`ASSOCIATION_COLLECTION`) for attribute-carrying many-to-many bridges.",
        "",
        "### 4.5 Step 5 — Cost-Based Optimization",
        "The optimizer scores candidate layouts across four factors:",
        "",
        "$$\\text{Total Cost} = \\text{Read Cost} + \\text{Write Cost} + \\text{Duplication Cost} + \\text{Storage Cost}$$",
        "",
        "In the actual implementation, each term is normalized against reference bounds and combined using a weighted sum (default equal weights of 0.25 each) rather than an unweighted raw sum, then searched using deterministic beam search.",
        "",
        "### 4.6 Step 6 — BSON Feasibility",
        "Every candidate schema is serialized using PyMongo's BSON encoder to confirm that no document exceeds MongoDB's hard 16,777,216-byte (16 MiB) limit or 100-level nesting depth, even under projected 2.0x child growth.",
        "",
        "### 4.7 Step 7 — Migration",
        "MySQL rows are extracted in primary-key order into BSON spool files on disk and bulk-loaded into MongoDB collections with matching indexes and `$jsonSchema` validation rules.",
        "",
        "### 4.8 Step 8 — Correctness Verification",
        "To ensure fair comparisons, we run 68 hand-written MongoDB Query Language (MQL) templates plus edge probes and compare their canonicalized results against the equivalent MySQL SQL queries.",
        "",
        "### 4.9 Step 9 — Performance Evaluation",
        "We compare five strategies: **B1** (our independent reconstruction of the base-paper TMSDRDND rules [1]), **B2** (structure-driven heuristic), **B3** (all-embedded), **B4** (all-referenced), and **B5** (our proposed workload-driven hybrid).",
        "",
        "### 4.10 Step 10 — Adaptive Re-Decision",
        "When incoming query distributions shift (measured using Jensen-Shannon divergence), the adaptive module probes an updated candidate schema and applies a break-even check to decide whether to **KEEP CURRENT** or **SWITCH SCHEMA** (Figure 3).",
        "",
        "![Figure 3: Adaptive schema re-decision and break-even gate.](figures/diagram3_adaptive_decision.png)",
        "",
        "# 5. Dataset Description and Preprocessing",
        "",
        (
            "We evaluated our framework on four MySQL 8.4 databases spanning OLTP and analytical workloads (Table 1). "
            "Together they total 1,003,983 rows across 45 base tables and 51 declared foreign keys."
        ),
        "",
        "**Table 1: Summary of Relational Datasets and Verified Sources**",
        "",
        "| Dataset | Domain / Purpose | Tables | Rows | FKs | Source Reference | Key Characteristics |",
        "| --- | --- | ---: | ---: | ---: | --- | --- |",
        "| **Sakila** | Video rental store (OLTP) | 16 | 47,268 | 22 | [MySQL Sakila v1.5](https://downloads.mysql.com/docs/sakila-db.zip) | 1:N chains, M:N film-actor/category, store-staff cycle |",
        "| **Northwind** | Small business orders (ERP) | 13 | 3,308 | 13 | [Microsoft SQL Samples](https://raw.githubusercontent.com/microsoft/sql-server-samples/7f0630c531f83af7b78e371e55401c71b2c0de9c/samples/databases/northwind-pubs/instnwnd.sql) | Composite PKs, self-referencing `Employees.ReportsTo`, nullable FKs |",
        "| **TPC-H SF 0.01** | Decision support (Dev) | 8 | 86,805 | 8 | [TPC-H Spec](https://www.tpc.org/tpch/) (DuckDB `2.0.1` `dbgen`) | Non-official scaled research data; multi-parent `lineitem` |",
        "| **TPC-H SF 0.1** | Decision support (Primary) | 8 | 866,602 | 8 | [TPC-H Spec](https://www.tpc.org/tpch/) (DuckDB `2.0.1` `dbgen`) | 10x larger analytical tables; strong fan-out skew |",
        "",
        "### 5.1 Dataset Sources",
        "- **Sakila:** Official Oracle/MySQL Sakila Sample Database v1.5 (`sakila-db.zip`, BSD-3-Clause): <https://downloads.mysql.com/docs/sakila-db.zip>.",
        "- **Northwind:** Official Microsoft `instnwnd.sql` (`sql-server-samples`, MIT License): <https://raw.githubusercontent.com/microsoft/sql-server-samples/7f0630c531f83af7b78e371e55401c71b2c0de9c/samples/databases/northwind-pubs/instnwnd.sql> (deterministically converted from T-SQL to MySQL 8.4).",
        "- **TPC-H Derived (SF 0.01 & SF 0.1):** Generated locally offline using DuckDB `2.0.1` (`tpch` extension `dbgen(sf=0.01)` and `dbgen(sf=0.1)`) based on the TPC-H specification (<https://www.tpc.org/tpch/>). These are locally generated, non-official scaled datasets rather than official downloadable TPC CSVs or official TPC benchmark metrics.",
        "",
        "### 5.2 Dataset Description",
        "Sakila models a DVD rental business with customer, rental, payment, film, and actor tables. Northwind captures customer orders, products, suppliers, and employee hierarchies. TPC-H SF 0.01 and SF 0.1 provide eight-table star/snowflake schemas for testing join depth, storage bloat, and migration time at larger row counts.",
        "",
        "### 5.3 Data Preprocessing",
        "Rather than synthetic missing-value cleaning or raw-row train/test splitting, preprocessing focused on database integrity and schema preparation:",
        "",
        "- **Import and Primary/Foreign Key Validation:** Loaded all four schemas into MySQL 8.4.13 and verified primary-key uniqueness and zero orphaned foreign keys.",
        "- **SQL Data-Type Mapping:** Converted 19 SQL column types to BSON-compatible types (e.g., `DECIMAL` to `Decimal128`, `DATE`/`DATETIME` to UTC timestamps, `BLOB` to `BinData`, and spatial geometry to WKB envelopes).",
        "- **Relationship Extraction & Exact BSON Validation:** Extracted fan-out distributions and checked exact serialized BSON byte counts before loading.",
        "- **Workload Partitioning & Integrity:** Separated the 20 captured query-log runs into 16 fitting workloads (for optimization) and 4 disjoint held-out workloads (for benchmarking), verifying pre/post source-table checksums.",
        "",
        "# 6. Experimental Setup",
        "",
        "All experiments were executed locally on a single Windows 11 laptop rather than a distributed cluster (Table 2). Because RAM was limited (15.71 GB total), heavy services (MySQL, Spark JVM, and MongoDB) were run sequentially during extraction and loading.",
        "",
        "**Table 2: Local Hardware and Software Environment**",
        "",
        "| Component | Version / Specification | Role in Project |",
        "| --- | --- | --- |",
        "| Operating System & CPU | Windows 11 (Build 22631), 8C/12T AMD64 | Local execution host |",
        "| System Memory | 15.71 GB RAM (2.37–3.17 GB free during runs) | Constrains sequential service runs |",
        "| Python & Libraries | CPython 3.12.11 (`PyMongo`, `SQLGlot`, `PyMySQL`, `pytest`) | Orchestration, AST parsing, verification |",
        "| Apache Spark & Java | PySpark 3.5.8 (`local[2]`), Temurin JDK 17.0.21.1 | SQL query-log mining and profiling |",
        "| Source Database | MySQL 8.4.13 LTS (InnoDB 256 MB) | Relational source & `general_log` capture |",
        "| Target Database | MongoDB 8.0.40 (`mongosh` 2.14.4, WiredTiger 1 GB) | Target document store (16 MiB BSON cap) |",
        "",
        "In each evaluation cycle, fitting workloads guide schema selection (`B5`), differential checks verify SQL-vs.-MQL equivalence, and held-out runs measure wall-clock latency (`n = 10` paired blocks), logical/physical storage sizes, and migration durations (`n = 3` repetitions).",
        "",
        "# 7. Results and Discussion",
        "",
        "### 7.1 Workload Analysis",
        "Across 20 MySQL `general_log` captures (12,840 raw events), Apache Spark and SQLGlot parsed all **12,760 workload operations** across 68 templates with zero unparsed dead letters (Figure 4). Mining produced 255 relationship access profiles, revealing 22 unused foreign keys and clear differences between read-heavy, balanced, write-heavy, and analytical query mixes.",
        "",
        "![Figure 4: Mined SQL workload operations across datasets and workload mixes.](figures/chart1_workload_distribution.png)",
        "",
        "### 7.2 Schema Design Comparison",
        "Across all four datasets, **B3 (All-Embedded)** was structurally infeasible because of foreign-key cycles (Sakila, Northwind) and multi-parent ownership (`lineitem` in TPC-H), so it was excluded under our strict non-fallback convention. Under cycle/multi-parent safety rules without workload weights, **B2** converged to the exact same normalized collection layout as **B4**. Meanwhile, all 16 workload-specific **B5** designs satisfied both the 16,777,216-byte BSON limit and 2.0x child growth projections.",
        "",
        "### 7.3 Migration and Correctness",
        "Staged migration transferred 3,337,160 cumulative source rows across 20 target MongoDB deployments (2.506 GB total persisted BSON), matching server `$bsonSize` sums 100% and passing 24 fault-injection drills. Differential testing verified **6,175 out of 6,175 executed cases (100.0%)** using hand-written MQL (1,505 reads, 350 writes, and 4,320 held-out replay operations). Note that 215 infeasible B3 cases were excluded and 7 Northwind collation edge probes remain unsupported—meaning equivalence holds for the executed test suite rather than every possible SQL construct.",
        "",
        "### 7.4 Performance Comparison",
        "Figure 5 and Table 3 summarize held-out median wall-clock latency across `n = 10` paired blocks. Results varied by dataset: on **TPC-H SF 0.01**, B5 was modestly but significantly faster than reconstructed B1 (`1.0262x`, `p_holm = 0.0078`) and B2 (`1.0075x`, `p_holm = 0.0195`). On **Sakila** (`p_holm = 0.1680`) and **TPC-H SF 0.1** (`p_holm = 0.1289` vs. B1), differences were statistically inconclusive. However, on **Northwind**, B5 was significantly *slower* than both B1 (`0.5286x`, `p_holm = 0.0039`) and B2 (`0.9061x`, `p_holm = 0.0039`) because B5 kept references on small cached tables where B1's duplicated embeddings avoided `$lookup` joins.",
        "",
        "**Table 3: Held-Out Median Latency (`p50`) and Statistical Summary (`n = 10` Paired Blocks)**",
        "",
        "| Dataset | B1 p50 (ms) | B2(=B4) p50 (ms) | B5 p50 (ms) | B5 vs B1 Speedup | Holm p (vs B1) | Outcome |",
        "| --- | ---: | ---: | ---: | ---: | ---: | --- |",
        f"| Northwind (300 ops) | {float(bm[('northwind','B1')]['p50_ms']):,.1f} | {float(bm[('northwind','B2')]['p50_ms']):,.1f} | {float(bm[('northwind','B5')]['p50_ms']):,.1f} | 0.5286x | 0.0039 | B1 faster (B5 degraded) |",
        f"| Sakila (300 ops) | {float(bm[('sakila','B1')]['p50_ms']):,.1f} | {float(bm[('sakila','B2')]['p50_ms']):,.1f} | {float(bm[('sakila','B5')]['p50_ms']):,.1f} | 1.0215x | 0.1680 | Inconclusive |",
        f"| TPC-H SF 0.01 (300 ops) | {float(bm[('tpch_sf001','B1')]['p50_ms']):,.1f} | {float(bm[('tpch_sf001','B2')]['p50_ms']):,.1f} | {float(bm[('tpch_sf001','B5')]['p50_ms']):,.1f} | 1.0262x | 0.0078 | Significant B5 gain |",
        f"| TPC-H SF 0.1 (180 ops) | {float(bm[('tpch_sf01','B1')]['p50_ms']):,.1f} | {float(bm[('tpch_sf01','B2')]['p50_ms']):,.1f} | {float(bm[('tpch_sf01','B5')]['p50_ms']):,.1f} | 1.0996x | 0.1289 | Inconclusive |",
        "",
        "![Figure 5: Held-out median workload latency across feasible strategies.](figures/chart2_latency_comparison.png)",
        "",
        "### 7.5 Storage Comparison",
        "As shown in Figure 6, B5 reduced exact logical BSON size by **39.1% to 58.8%** compared with reconstructed B1 (which duplicates connected 1:N children under Rule R4), and cut physical WiredTiger + index footprint on TPC-H SF 0.1 by **50.41%** (177.36 MiB vs. 357.64 MiB). Migration time on TPC-H SF 0.1 also improved from 827.06 s (B1) to 312.74 s (B5).",
        "",
        "![Figure 6: Logical BSON and physical WiredTiger plus index storage comparison.](figures/chart3_storage_comparison.png)",
        "",
        "### 7.6 Adaptive Extension",
        f"Under the reduced Phase 9 scope, a live six-window Northwind episode (240 operations) confirmed drift at window W2. Switching reduced query execution time by **18.14%** ({float(sva['adaptive_query_execution_ms']):,.2f} ms vs. {float(sva['static_query_execution_ms']):,.2f} ms static), but total end-to-end episode duration increased to **{float(sva['adaptive_end_to_end_ms']):,.2f} ms** because candidate probing and transition overhead added 41,226.97 ms. Based on conservative probe savings (2,295.13 ms/window), the **projected** break-even horizon is **{be['break_even_conservative_windows']} windows**—meaning the short six-window run did not break even yet.",
        "",
        "### 7.7 Discussion",
        (
            "Overall, workload-driven optimization eliminated the structural failures of all-embedded B3 and the heavy storage "
            "and migration bloat of B1 while maintaining full equivalence on all executed MQL checks. At the same time, the "
            "Northwind latency degradation taught us an important lesson: linear cost calibration based on byte sizes "
            "underestimated fixed `$lookup` pipeline overhead on small, cache-resident collections."
        ),
        "",
        (
            "These findings show that workload patterns strongly shape which schema is best, and that adaptive switching is "
            "economically sensible only when drift persists long enough to recover probing and transition costs. Refining "
            "small-table join cost terms and secondary index co-design are clear priorities for the next phase."
        ),
        "",
        "# 8. Limitations and Scope for Improvement",
        "",
        "| Limitation | Reason | Possible Improvement |",
        "| --- | --- | --- |",
        "| Single-laptop execution | 15.71 GB RAM required sequential MySQL, Spark, and MongoDB runs | Evaluate on a multi-node or higher-RAM workstation |",
        "| Controlled synthetic workloads | Real enterprise MySQL traffic logs were unavailable | Test on anonymized production SQL traces |",
        "| Limited dataset diversity | Evaluated four schemas up to TPC-H SF 0.1 | Scale to TPC-H SF 1.0+ and diverse schemas |",
        "| Standalone MongoDB | No replica set; multi-doc transactions ran on standalone `mongod` | Deploy replica sets for change-stream cutover |",
        "| Bounded MQL coverage | 68 hand-written templates; 7 collation probes unsupported | Expand MQL template and collation support |",
        "| Cost-model prediction gaps | Linear NNLS underestimated small-table `$lookup` overhead | Add cardinality-aware non-linear join cost terms |",
        "| Fixed index policy | Uniform indexes fixed across baselines for fairness | Jointly optimize indexes with schema layout |",
        "| Strict B3 exclusion | Cycles and multi-parent links marked infeasible without fallback | Evaluate partial cycle-breaking variants separately |",
        "| Reduced adaptive scope | Live Northwind run covered 6 windows; 18-win break-even projected | Run 25+ live windows across multiple datasets |",
        "",
        "# 9. Conclusion",
        "",
        (
            "This case study addressed the challenge of choosing between embedding and referencing when migrating relational "
            "MySQL 8 databases to MongoDB 8. Rather than relying solely on static table rules, we built an end-to-end "
            "framework that uses Apache Spark to mine SQL query logs, models read, write, duplication, and storage trade-offs, "
            "enforces exact 16 MiB BSON and 2.0x growth feasibility, and verifies query correctness using hand-written MQL."
        ),
        "",
        (
            "Our experiments across Sakila, Northwind, and TPC-H showed that workload-aware hybrid design (`B5`) substantially "
            "reduces storage duplication compared with base-paper reconstruction (`B1`) and avoids the structural infeasibility "
            "of all-embedded schemas (`B3`), while achieving 100% equivalence on all executed verification cases. However, "
            "`B5` was not faster everywhere—it degraded on Northwind due to small-table join overhead—and short adaptive "
            "episodes incur net switching cost unless drift persists beyond the projected break-even horizon. These honest "
            "results highlight the value of workload-aware design, differential verification, and empirical validation as we "
            "prepare refinements for the next review."
        ),
        "",
        "# 10. GitHub Repository and Committed Version",
        "",
        "- **GitHub Repository:** Not yet published.",
        "- **Committed Version:** Not available — project currently maintained in a local workspace (`D:\\PROJECTS\\BigData`, no `.git` repository or remote configured).",
        "",
        "*(Action item before final submission: Initialize a local Git repository and publish to GitHub only upon explicit project authorization so a committed version SHA and URL can be linked here.)*",
        "",
        "# 11. AI Tools and Development Assistance",
        "",
        (
            "During the development of this case study, we used AI-assisted tools, including **Google Antigravity** and "
            "**ChatGPT**, to support technical exploration, code development, debugging, analysis of experimental outputs, "
            "documentation organization, and review of implementation approaches. These tools helped us compare alternative "
            "solutions and identify issues that required further verification. The final methodology, experimental results, and "
            "conclusions presented in this report are based on the project's recorded implementation and validation artifacts. "
            "We reviewed the generated outputs against the available project evidence before incorporating them into the report."
        ),
        "",
        "# 12. References",
        "",
        "1. A. Erraji, A. Maizate, and M. Ouzzif, \"An Integral Approach for Complete Migration from a Relational Database to MongoDB,\" *Journal of the Nigerian Society of Physical Sciences*, vol. 5, no. 2, p. 1089, 2023. doi: 10.46481/jnsps.2023.1089.",
        "2. M. J. Mior, K. Salem, A. Aboulnaga, and R. Liu, \"NoSE: Schema Design for NoSQL Applications,\" *IEEE Trans. Knowledge and Data Engineering*, vol. 29, no. 10, pp. 2275–2289, 2017. doi: 10.1109/TKDE.2017.2722412.",
        "3. L. Chen, A. Davoudian, and M. Liu, \"A workload-driven method for designing aggregate-oriented NoSQL databases,\" *Data & Knowledge Engineering*, vol. 142, p. 102089, 2022. doi: 10.1016/j.datak.2022.102089.",
        "4. V. Reniers, D. Van Landuyt, A. Rafique, and W. Joosen, \"A Workload-Driven Document Database Schema Recommender (DBSR),\" *Conceptual Modeling (ER 2020)*, LNCS 12400, pp. 471–484, 2020.",
        "5. B. Namdeo and U. Suman, \"Schema design advisor model for RDBMS to NoSQL database migration,\" *Int. Journal of Information Technology*, vol. 13, pp. 277–286, 2021.",
        "6. Apache Software Foundation, \"Apache Spark 3.5.8 Documentation (PySpark).\" Available: <https://spark.apache.org/docs/3.5.8/>.",
        "7. MongoDB, Inc., \"MongoDB 8.0 Manual: Data Modeling & BSON Limits.\" Available: <https://www.mongodb.com/docs/manual/>.",
        "8. Oracle Corporation, \"MySQL 8.4 Reference Manual & Sakila Sample Database.\" Available: <https://downloads.mysql.com/docs/sakila-db.zip>.",
        "9. Microsoft Corporation, \"SQL Server Samples: Northwind Database (`instnwnd.sql`).\" Available: <https://github.com/microsoft/sql-server-samples>.",
        "10. Transaction Processing Performance Council, \"TPC-H Benchmark Specification.\" Available: <https://www.tpc.org/tpch/>.",
        "",
        "# 13. Areas for Faculty Feedback and Further Improvement",
        "",
        (
            "The current implementation and experiments establish a complete working foundation for workload-driven schema "
            "design and migration verification. We welcome faculty feedback from **Dr. G. Bharathi Mohan** on the following "
            "areas to guide our refinements before the next review:"
        ),
        "",
        "- **Dataset Diversity:** Whether additional schemas beyond Sakila, Northwind, and TPC-H should be added.",
        "- **Workload Patterns:** Whether more complex write-heavy or analytical query mixes should be tested.",
        "- **Cost-Model Refinement:** How to better capture small-table `$lookup` overhead identified on Northwind.",
        "- **Joint Index Optimization:** Whether secondary indexes should be co-optimized alongside embed/reference choices.",
        "- **Larger-Scale Validation:** Whether higher TPC-H scale factors (`SF >= 1.0`) should be prioritized if hardware permits.",
        "- **Broader Adaptive Evaluation:** Whether multi-dataset, longer-horizon adaptive drift experiments should be conducted.",
        "",
    ]
    return "\n".join(lines)


def _create_review1_reference_docx(ref_path: Path) -> Path:
    tmp_base = ref_path.with_suffix(".base.docx")
    subprocess.run(
        ["pandoc", "--print-default-data-file", "reference.docx"],
        stdout=tmp_base.open("wb"),
        check=True,
        timeout=30,
    )
    W_NS = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
    ET.register_namespace("w", W_NS)

    with tempfile.TemporaryDirectory() as td:
        tdir = Path(td)
        with zipfile.ZipFile(tmp_base, "r") as zin:
            zin.extractall(tdir)

        sp = tdir / "word" / "styles.xml"
        s_txt = sp.read_text(encoding="utf-8")
        import re as _re
        s_txt = _re.sub(r'w:(?:ascii|hAnsi|cs|eastAsia)Theme="[^"]*"', "", s_txt)
        s_txt = (
            s_txt.replace("Calibri Light", "Times New Roman")
            .replace("Calibri", "Times New Roman")
            .replace("Cambria", "Times New Roman")
            .replace("365F91", "1E3A5F")
            .replace("4F81BD", "1E3A5F")
            .replace("2E74B5", "1E3A5F")
            .replace("1F4E79", "1E3A5F")
        )
        sp.write_text(s_txt, encoding="utf-8")

        dp = tdir / "word" / "document.xml"
        tree = ET.parse(dp)
        root = tree.getroot()
        body = root.find(f"{{{W_NS}}}body")
        if body is not None:
            sect = body.find(f"{{{W_NS}}}sectPr")
            if sect is not None:
                pg_sz = sect.find(f"{{{W_NS}}}pgSz")
                if pg_sz is not None:
                    pg_sz.set(f"{{{W_NS}}}w", "11906")
                    pg_sz.set(f"{{{W_NS}}}h", "16838")
                pg_mar = sect.find(f"{{{W_NS}}}pgMar")
                if pg_mar is not None:
                    pg_mar.set(f"{{{W_NS}}}top", "1152")
                    pg_mar.set(f"{{{W_NS}}}bottom", "1152")
                    pg_mar.set(f"{{{W_NS}}}left", "1152")
                    pg_mar.set(f"{{{W_NS}}}right", "1152")
        tree.write(dp, encoding="utf-8", xml_declaration=True)

        with zipfile.ZipFile(ref_path, "w", zipfile.ZIP_DEFLATED) as zout:
            for f in sorted(tdir.rglob("*")):
                if f.is_file():
                    zout.write(f, f.relative_to(tdir))
    tmp_base.unlink(missing_ok=True)
    return ref_path


def _attach_clean_footer(docx_path: Path) -> None:
    """Attach a clean page-numbered footer (suppressed on cover page) after Pandoc export."""
    W_NS = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
    R_NS = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
    ET.register_namespace("w", W_NS)
    ET.register_namespace("r", R_NS)

    ftr_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<w:ftr xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
        '<w:p><w:pPr><w:tabs><w:tab w:val="right" w:pos="9600"/></w:tabs></w:pPr>'
        '<w:r><w:rPr><w:sz w:val="18"/><w:color w:val="64748B"/></w:rPr><w:t>22AIE312 – Big Data | Review 1 Case Study</w:t></w:r>'
        '<w:r><w:tab/></w:r>'
        '<w:r><w:rPr><w:sz w:val="18"/><w:color w:val="64748B"/></w:rPr><w:t>Page </w:t></w:r>'
        '<w:r><w:fldChar w:fldCharType="begin"/></w:r><w:r><w:instrText xml:space="preserve"> PAGE </w:instrText></w:r>'
        '<w:r><w:fldChar w:fldCharType="separate"/></w:r><w:r><w:t>1</w:t></w:r><w:r><w:fldChar w:fldCharType="end"/></w:r>'
        '</w:p></w:ftr>'
    )
    with tempfile.TemporaryDirectory() as td:
        tdir = Path(td)
        with zipfile.ZipFile(docx_path, "r") as zin:
            zin.extractall(tdir)

        (tdir / "word" / "footer1.xml").write_text(ftr_xml, encoding="utf-8")

        ct_p = tdir / "[Content_Types].xml"
        ct_txt = ct_p.read_text(encoding="utf-8")
        if "/word/footer1.xml" not in ct_txt:
            ct_txt = ct_txt.replace(
                "</Types>",
                '<Override PartName="/word/footer1.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.footer+xml"/></Types>',
            )
            ct_p.write_text(ct_txt, encoding="utf-8")

        rels_p = tdir / "word" / "_rels" / "document.xml.rels"
        rels_txt = rels_p.read_text(encoding="utf-8")
        if "footer1.xml" not in rels_txt:
            rels_txt = rels_txt.replace(
                "</Relationships>",
                '<Relationship Id="rIdFooter1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/footer" Target="footer1.xml"/></Relationships>',
            )
            rels_p.write_text(rels_txt, encoding="utf-8")

        dp = tdir / "word" / "document.xml"
        tree = ET.parse(dp)
        body = tree.getroot().find(f"{{{W_NS}}}body")
        if body is not None:
            sect = body.find(f"{{{W_NS}}}sectPr")
            if sect is not None:
                if sect.find(f"{{{W_NS}}}titlePg") is None:
                    ET.SubElement(sect, f"{{{W_NS}}}titlePg")
                ET.SubElement(sect, f"{{{W_NS}}}footerReference", {f"{{{W_NS}}}type": "default", f"{{{R_NS}}}id": "rIdFooter1"})
        tree.write(dp, encoding="utf-8", xml_declaration=True)

        with zipfile.ZipFile(docx_path, "w", zipfile.ZIP_DEFLATED) as zout:
            for f in sorted(tdir.rglob("*")):
                if f.is_file():
                    zout.write(f, f.relative_to(tdir))


def _export_pdf_via_word(docx_path: Path, pdf_path: Path) -> bool:
    """Update TOC/PAGE fields and convert DOCX to exact-layout PDF via Microsoft Word COM."""
    pdf_path.unlink(missing_ok=True)
    ps_script = (
        f'$word = New-Object -ComObject Word.Application; '
        f'$word.Visible = $false; '
        f'$word.DisplayAlerts = 0; '
        f'try {{ '
        f'  $doc = $word.Documents.Open("{docx_path}"); '
        f'  foreach ($toc in $doc.TablesOfContents) {{ $toc.Update() }}; '
        f'  $doc.Save(); '
        f'  $doc.SaveAs2([ref] "{pdf_path}", [ref] 17); '
        f'  $doc.Close($false); '
        f'}} finally {{ $word.Quit() }}'
    )
    res = subprocess.run(["powershell", "-NoProfile", "-Command", ps_script], capture_output=True, text=True, timeout=120, check=False)
    return res.returncode == 0 and pdf_path.exists()


def _write_audit_md(docx_path: Path, pdf_path: Path | None) -> Path:
    audit_path = SUBMISSION_DIR / "review1_content_audit.md"
    lines = [
        "# Review 1 Submission — Content & Verification Audit",
        "",
        "- **Primary Deliverable:** `Review 1 Submission/Big_Data_Case_Study_Review_1.docx`",
        f"- **PDF Preview:** {'`Review 1 Submission/Big_Data_Case_Study_Review_1.pdf`' if pdf_path and pdf_path.exists() else 'Not generated'}",
        "- **Problem ID Status:** `Not assigned — self-defined case study` (no invented numeric identifier).",
        "- **Faculty & Student Details:** `K HIROSHINI (CH.SC.U4AIE24026)`, `K K SURYESH (CH.SC.U4AIE24036)`, Course `22AIE312 – Big Data`, Faculty `Dr. G. Bharathi Mohan` (`Assistant Professor (Selection Grade)`, Department of CSE, Amrita School of Computing, Amrita Vishwa Vidyapeetham, Chennai Campus).",
        "- **Template Adaptation:** A4 portrait academic layout with cover page, TOC, numbered sections, figures, and tables; Bonafide Certificate, Declaration, and Examiner signature pages deliberately omitted for Review 1.",
        "- **Required Faculty Sections Included (8/8 + supporting sections):**",
        "  1. Problem Identification (Section 1)",
        "  2. Methodology with Block Diagram & Description (Section 4, Figure 2)",
        "  3. Dataset Links, Description & Preprocessing (Section 5, Table 1)",
        "  4. Experimental Setup (Section 6, Table 2)",
        "  5. Results and Discussion (Section 7, Table 3, Figures 4–6)",
        "  6. Limitations and Scope for Improvement (Section 8)",
        "  7. Conclusion (Section 9)",
        "  8. GitHub Repository & Committed Version (Section 10)",
        "  - Supporting sections: Abstract, Introduction & Problem Statement (Section 2), Objectives (Section 3), AI Tools & Development Assistance (Section 11), References (Section 12), Areas for Faculty Feedback (Section 13).",
        "- **Dataset Links Verified (`configs/datasets.yaml`):**",
        "  - Sakila: `https://downloads.mysql.com/docs/sakila-db.zip`",
        "  - Northwind: `https://raw.githubusercontent.com/microsoft/sql-server-samples/7f0630c531f83af7b78e371e55401c71b2c0de9c/samples/databases/northwind-pubs/instnwnd.sql`",
        "  - TPC-H SF 0.01 & SF 0.1: `https://www.tpc.org/tpch/` specification generated offline via `duckdb==2.0.1` `tpch` `dbgen` (explicitly marked non-official scaled research datasets).",
        "- **GitHub Status:** No `.git` repository or remote exists in `D:\\PROJECTS\\BigData`; transparently reported as `Not yet published` / `Not available — project currently maintained in a local workspace`.",
        "- **AI Disclosure Included:** Yes (Section 11, naming Google Antigravity and ChatGPT).",
        "- **Figures Created (`Review 1 Submission/figures/`):** `diagram1_embed_vs_reference.{png,svg}`, `diagram2_methodology_flow.{png,svg}`, `diagram3_adaptive_decision.{png,svg}`, `chart1_workload_distribution.{png,svg}`, `chart2_latency_comparison.{png,svg}`, `chart3_storage_comparison.{png,svg}`.",
        "- **Missing Submission Info Requiring Manual Action Before Final Submission:** GitHub repository URL and committed version SHA (requires user authorization to initialize Git and push).",
        "",
    ]
    audit_path.write_text("\n".join(lines), encoding="utf-8")
    return audit_path


def main() -> None:
    SUBMISSION_DIR.mkdir(parents=True, exist_ok=True)
    SRC_DIR.mkdir(parents=True, exist_ok=True)
    facts = load_all_verified_facts()

    md_path = SRC_DIR / "Big_Data_Case_Study_Review_1.md"
    md_path.write_text(_build_review1_markdown(facts), encoding="utf-8")

    ref_docx = _create_review1_reference_docx(SRC_DIR / "reference_review1.docx")
    docx_path = SUBMISSION_DIR / "Big_Data_Case_Study_Review_1.docx"
    cmd = [
        "pandoc",
        str(md_path),
        "-o",
        str(docx_path),
        "--from=markdown+tex_math_dollars+pipe_tables+raw_attribute",
        f"--reference-doc={ref_docx}",
        f"--resource-path={SUBMISSION_DIR};{FIG_DIR}",
    ]
    res = subprocess.run(cmd, capture_output=True, text=True, timeout=120, check=False)
    if res.returncode != 0:
        raise RuntimeError(f"Pandoc failed: {res.stderr or res.stdout}")
    _attach_clean_footer(docx_path)

    pdf_path = SUBMISSION_DIR / "Big_Data_Case_Study_Review_1.pdf"
    pdf_ok = _export_pdf_via_word(docx_path, pdf_path)
    audit_path = _write_audit_md(docx_path, pdf_path if pdf_ok else None)
    print(f"REVIEW1_COMPLETE: docx={docx_path.exists()} pdf={pdf_ok} audit={audit_path.exists()}")


if __name__ == "__main__":
    main()
