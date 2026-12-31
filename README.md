# Workload-Driven Embed/Reference Schema Design

**Course:** 22AIE312 - Big Data  
**Institution:** Amrita School of Computing, Amrita Vishwa Vidyapeetham, Chennai Campus  
**Contributors:** K Hiroshini (`CH.SC.U4AIE24026`) and K K Suryesh (`CH.SC.U4AIE24036`)  
**Faculty Guidance:** Dr. G. Bharathi Mohan (Assistant Professor, Selection Grade)  
**Repository:** https://github.com/Surya-kolluru/workload-driven-schema-design-BigData

---

## Project Overview

Migrating a normalized relational database (MySQL 8) into a document database (MongoDB 8) requires deciding, for every foreign-key relationship, whether related records should be **embedded** inside a parent document or **referenced** across separate collections. Static rule-based translators decide this structure solely from Entity-Relationship (ER) cardinality without examining how applications read or modify data.

This research prototype mines real executed MySQL 8 SQL query logs with Apache Spark, calibrates empirical MongoDB 8 cost weights, filters candidate layouts against exact BSON 16 MiB (`16,777,216`-byte) and 2.0x child growth limits, migrates verified datasets sequentially, validates query correctness differentially against **hand-written MQL**, benchmarks five baseline/proposed strategies (`B1`–`B5`), and evaluates break-even-gated adaptive re-decision under workload drift.

---

## Problem Statement

Static relational-to-document migration tools optimize schema structure without workload evidence, creating three operational risks:
1. Embedding high-fan-out or shared child tables causes **storage bloat** and **write amplification** across duplicated copies.
2. Unconstrained nesting on cyclic foreign keys or skewed fan-out distributions produces invalid trees or breaches MongoDB's hard **16,777,216-byte** BSON object limit.
3. Frozen schemas cannot evaluate whether post-migration traffic shifts economically justify the operational cost of schema transition.

Our goal is to select feasible hybrid embed/reference schemas justified by mined query traffic, verify SQL-versus-MQL answer equivalence before reporting latency, and measure honest performance, storage, migration, and break-even trade-offs.

---

## Key Contributions

1. **Spark-Based SQL Workload Mining (`src/schema_mig/miner/`):** Captures MySQL 8 `general_log` streams across `12,840` raw events, parses `12,760` workload queries via PySpark `3.5.8` + SQLGlot AST canonicalization (`0` dead letters), and builds `68` canonical templates and `255` relationship profiles.
2. **Multi-Objective Schema Cost Optimization (`src/schema_mig/cost/`, `optimizer/`):** Balances normalized read cost, write amplification, payload duplication, and storage using Non-Negative Least Squares (NNLS) synthetic MongoDB micro-benchmark calibration and deterministic beam search (`width = 32`, `0.0` optimality gap on `9/9` exhaustive oracle fixtures).
3. **Exact BSON 16 MiB & Growth Feasibility Gate (`src/schema_mig/bson_feasibility/`):** Serializes lossless BSON documents covering all `19` observed SQL column types via PyMongo's BSON encoder, enforcing `<= 16,777,216` bytes, depth `<= 100`, and projected `2.0x` child fan-out bounds (`16/16` B5 plans verified row-by-row).
4. **Differential SQL-vs-MQL Verification (`src/schema_mig/verification/`, `queries/mql/`):** Executes canonical MySQL 8 SQL against **hand-written MongoDB 8 MQL** pipelines through a typed canonicalizer (`Decimal128`, `1e-6` float tolerance, UTC timestamps, `NULL`/missing field rules, `LIMIT` tie pools), passing `6,175 / 6,175` executed cases (`215` infeasible `B3` cases excluded; `7` Northwind collation probes intentionally documented as unsupported).
5. **Adaptive Drift Detection & Break-Even Analysis (`src/schema_mig/adaptive/`):** Detects causal JSD/read-write shifts across streaming windows and triggers offline schema cutover only when paired empirical probe savings amortize probing and migration overhead within a 20-window planning horizon.

---

## System Architecture

![End-to-End Workload-Driven Schema Design System Architecture](figures/arch_01_system_overview.png)

For detailed contracts, security isolation (`catalog_ro` and `mig_writer`), and Stage A/B memory-bounded execution, see [`docs/architecture.md`](docs/architecture.md) and [`reports/Technical_Architecture_Report.md`](reports/Technical_Architecture_Report.md).

---

## Technology Stack

| Layer | Software / Library | Role |
|---|---|---|
| Source RDBMS | **MySQL 8.4.13 LTS** | Canonical OLTP/OLAP storage and `general_log` capture |
| Target Document DB | **MongoDB 8.0.40** & `mongosh 2.14.4` | Target collections, `$jsonSchema` validation, WiredTiger storage |
| Distributed Log Mining | **Apache Spark 3.5.8 (PySpark)** + Eclipse Temurin JDK 17 | Distributed SQL log filtering, parsing, template/relationship profiling |
| SQL Parsing & DB Drivers | `sqlglot`, `pymysql[rsa]`, `cryptography`, `pymongo` (built-in `bson`) | AST normalization, MySQL extraction, exact BSON serialization & MQL execution |
| Modeling & Statistics | `numpy`, `scipy`, `pandas`, `pyarrow`, `pydantic`, `matplotlib` | NNLS calibration, Wilcoxon signed-rank + Holm-Bonferroni tests, plotting |
| Language & QA | **Python 3.12.11**, `pytest`, `ruff` | Modular pipeline execution, unit/integration verification, linting |

---

## Dataset Information & Reproduction

To keep the repository compact and respect upstream redistribution licenses, **raw database dumps and CSVs (`~177 MB`) are excluded**. All four canonical research databases (`45` base tables, `51` declared FKs, `1,003,983` total rows) are deterministically reproducible from official upstream sources:

| Database | Domain | Tables | Rows | Declared FKs | Upstream Source & License |
|---|---|---:|---:|---:|---|
| `sakila` | DVD Rental OLTP | 16 (+7 views) | 47,268 | 22 | [MySQL Sakila Sample DB v1.5](https://downloads.mysql.com/docs/sakila-db.zip) (`BSD-3-Clause`) |
| `northwind` | Orders & ERP | 13 | 3,308 | 13 | [Microsoft SQL Server `instnwnd.sql`](https://raw.githubusercontent.com/microsoft/sql-server-samples/7f0630c531f83af7b78e371e55401c71b2c0de9c/samples/databases/northwind-pubs/instnwnd.sql) (`MIT License`) |
| `tpch_sf001` | Decision Support (`SF=0.01`) | 8 | 86,805 | 8 | [TPC-H Spec](https://www.tpc.org/tpch/) generated offline via `duckdb==2.0.1` `tpch` extension (`MIT`; non-official research dev scale) |
| `tpch_sf01` | Decision Support (`SF=0.1`) | 8 | 866,602 | 8 | Generated offline via `duckdb==2.0.1` `tpch` extension (non-official controlled research benchmark scale) |

**Reproduction steps:** Follow [`docs/datasets.md`](docs/datasets.md), [`docs/data_dictionary.md`](docs/data_dictionary.md), and [`configs/datasets.yaml`](configs/datasets.yaml), and run `scripts/datasets/generate_tpch.py` / loader scripts under `scripts/datasets/` against a local MySQL 8.4 instance.

---

## Repository Structure

```text
BigData_GitHub/
|-- README.md                       # Project documentation and verified summary
|-- CONTRIBUTING.md                 # Feature-branch PR workflow & pre-PR QA rules
|-- CITATION.cff                    # Software citation metadata
|-- .gitignore / .gitattributes     # Secret/runtime exclusions & cross-platform LF/CRLF rules
|-- .env.example                    # Environment variable template (no live secrets)
|-- pyproject.toml                  # Python package configuration (`schema-mig`)
|-- requirements.in / .lock         # Pinned Python 3.12 dependencies
|-- configs/                        # Experimental YAML configs + sanitized `example.yaml`
|-- src/schema_mig/                 # Core implementation (13 packages, 118 Python modules)
|-- queries/
|   |-- sql/                        # 68 canonical SQL workload templates across 3 dataset families
|   `-- mql/                        # 10 hand-written MongoDB MQL registry & query implementations
|-- scripts/                        # End-to-end execution, calibration, QA & plotting scripts
|-- tests/
|   |-- unit/                       # Fast offline unit tests (20 files)
|   |-- integration/                # Live MySQL/MongoDB/Spark integration tests (14 files)
|   `-- environment/                # Provisioning & smoke test suite (9 files)
|-- docs/                           # Architecture, dataset, cost model & protocol docs (30 files)
|-- artifacts/selected_results/     # Verified small JSON/CSV/MD summaries + SHA-256 provenance
|-- figures/                        # Selected architecture blueprints and verified result PNG charts
`-- reports/                        # Markdown technical & experimental reports + `references.bib`
```

---

## Installation & Configuration

This repository was developed and verified locally using Python `3.12.11` and portable Windows runtimes (keeping heavy binaries and database directories outside version control under `runtime/`).

```powershell
# 1. Create isolated Python 3.12 virtual environment and install pinned dependencies
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install --upgrade pip
.\.venv\Scripts\python.exe -m pip install -r requirements.lock
.\.venv\Scripts\python.exe -m pip install -e . --no-deps

# 2. Configure environment variables & local credential files (never commit real secrets!)
copy .env.example .env
# Populate runtime/secrets/mysql_credentials.json and runtime/secrets/mongo_credentials.json
# using configs/example.yaml as structural reference before running database scripts.
```

*(Running Spark mining and database migration/benchmark pipelines requires local MySQL 8.4 LTS, MongoDB 8.0, `mongosh`, and Java 17 configured sequentially to fit within 16 GB workstation RAM; see [`reports/Reproducibility_Guide.md`](reports/Reproducibility_Guide.md).)*

---

## Running & Testing

### Verified Offline Checks (No Running Databases Required)

```powershell
# Lint Python codebase, scripts, queries, and tests
.\.venv\Scripts\ruff.exe check src scripts queries tests

# Run all 113 offline unit tests (schema graph, SQL AST parser, BSON encoding, optimizer, stats, adaptive)
.\.venv\Scripts\pytest.exe tests/unit -q
```

### Live Pipeline Execution (Requires Local MySQL 8.4 / MongoDB 8.0 / Spark 3.5.8)

```powershell
# Run database-dependent integration tests sequentially when DB services are provisioned
.\.venv\Scripts\pytest.exe tests/integration -q
```

See [`docs/benchmark_reproducibility.md`](docs/benchmark_reproducibility.md) and [`scripts/`](scripts/) for stage-by-stage CLI entrypoints (`datasets/`, `workloads/`, `miner/`, `baselines/`, `cost/`, `feasibility/`, `optimizer/`, `migration/`, `verification/`, `benchmark/`, `adaptive/`).

---

## Experimental Results Summary

All findings below are traced to verified summary CSV/JSON files under [`artifacts/selected_results/`](artifacts/selected_results/PROVENANCE.md):

| Area | Verified Quantitative Result (Context & Caveats) |
|---|---|
| **Workload Mining (N1)** | `12,760` parsed SQL ops (`0` dead letters) mapped to `68` canonical templates and `255` relationship profiles across `20` captured MySQL `general_log` runs. |
| **Baselines & BSON Limits (N2–N3)** | `B3` (All-Embedded) failed structurally (`INFEASIBLE` FK cycles / multi-parent `lineitem` ownership) on all 4 datasets and was excluded without fallback. `B2` converged to `B4` on all 4 datasets. All `16` `B5` plans passed exact `<= 16,777,216` B and `2.0x` child growth bounds (`0.0` gap vs. `9/9` oracle fixtures). |
| **Migration & Correctness (N4)** | Sequentially migrated `3,337,287` cumulative source rows into `3,337,238` root MongoDB documents (`49` Northwind `employeeterritories` rows fold into `B1` reference arrays) across `20` targets (`2.506 GB` persisted BSON), `24/24` fault drills, and **`6,175 / 6,175` (`100.0%`)** differential SQL-versus-MQL cases (`215` `B3` excluded; `7` Northwind collation probes unsupported). |
| **Held-Out Latency (`n = 10` blocks)** | Mixed outcomes: `B5` achieved a modest significant win on **TPC-H SF 0.01** (`1.0262x` vs. `B1`, `p_holm = 0.0078`; `1.0075x` vs. `B2=B4`, `p_holm = 0.0195`), inconclusive differences on **Sakila** (`p_holm = 0.1680`) and **TPC-H SF 0.1** (`1.0996x` vs. `B1`, `p_holm = 0.1289`), and a statistically significant **slowdown on Northwind** (`0.5286x` vs. `B1`, `p_holm = 0.0039`; `0.9061x` vs. `B2`, `p_holm = 0.0039`) because linear NNLS calibration penalized small-table duplication while underestimating fixed `$lookup` join overhead. |
| **Storage & Migration Time** | Consistent `B5` reductions vs. reconstructed `B1`: **39.1%–58.8%** logical BSON saved, **50.41%** physical WiredTiger data+index saved on `tpch_sf01` (`177.36 MB` vs. `357.64 MB`), and **62.2%** faster sequential migration (`312.74 s` vs. `827.06 s`, `n = 3` reps). |
| **Adaptive Break-Even (N5)** | Replay drift detection achieved `F1 = 0.7143`. In a 6-window Northwind live episode (`240` queries), offline cutover migrated `3,332` documents in `2.857 s` and cut post-switch query latency by `18.14%` (`24,934.96 ms` vs. `30,459.40 ms`), yet total end-to-end cost rose to `66,162.34 ms` due to `41,226.97 ms` optimization/probe overhead. Break-even is **projected at `18` windows** (`g_conservative = 2,295.13 ms/window`), not observed inside six windows. |

---

## Limitations

- Single-workstation execution (`15.71 GB` RAM) required sequential service execution and bounded `TPC-H SF 0.1` (`180` ops/trial) and reduced exploratory fitting protocols.
- Evaluated workloads originate from canonical template schedules rather than production enterprise SQL traces.
- Linear NNLS calibration misranked compact cached schemas (`northwind`) where fixed `$lookup` overhead dominates byte duplication costs.
- Secondary indexes remained uniform across baselines to isolate schema layout effects, and adaptive cutover ran offline (`1.2 ms` pause) on a standalone `mongod` instance without replica-set change streams.
- See [`reports/Limitations_and_Future_Work.md`](reports/Limitations_and_Future_Work.md) for the complete `L1`–`L12` technical list.

---

## Contributors & Task Division

Proposed repository maintenance division (documented in [`CONTRIBUTING.md`](CONTRIBUTING.md)):
- **K Hiroshini (`CH.SC.U4AIE24026`):** SQL workload capture, Apache Spark mining, relationship profiling, cost-model calibration, BSON feasibility, and global optimizer tests/docs.
- **K K Suryesh (`CH.SC.U4AIE24036`):** Sequential migration engine, hand-written MQL equivalence suite, controlled benchmarking, adaptive break-even tests/docs.

*(No software `LICENSE` file is currently included; an open-source licensing decision remains pending team agreement.)*

---

## AI-Assisted Development Disclosure

ChatGPT and Google Antigravity were used during this project to assist with code implementation, debugging, data-processing analysis, and documentation authoring. All architectural claims, schema mappings, test counts, statistical verdicts, and artifact metrics were cross-checked directly against executed MySQL 8, Apache Spark, MongoDB 8, and pytest outputs.

---

## References

1. A. Erraji, A. Maizate, and M. Ouzzif, *"An Integral Approach for Complete Migration from a Relational Database to MongoDB"*, *Journal of the Nigerian Society of Physical Sciences*, vol. 5, no. 2, p. 1089, 2023. DOI: [`10.46481/jnsps.2023.1089`](https://doi.org/10.46481/jnsps.2023.1089) *(Reconstructed independently as baseline `B1` from the published methodology; original authors' source code was not published.)*
2. Additional verified literature entries and documentation URLs live in [`reports/references.bib`](reports/references.bib).
