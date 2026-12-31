# Related Work — Relational-to-Document Migration & Workload-Driven Schema Design

Project: **Workload-Driven Embed/Reference Schema Design**

We verified **14** primary publications across rule-based migration, workload-driven NoSQL schema design, cost-based optimization, and empirical document modeling. Full structured comparison: **literature_matrix.csv** (`artifacts/research/literature_matrix.csv`, generated on full local pipeline run) and **references.bib** (`artifacts/research/references.bib`, generated on full local pipeline run).

## Synthesis by Theme

1. **Rule-Based / Structure-Driven Migration:**
   - **Erraji, Maizate & Ouzzif (2023)** (`10.46481/jnsps.2023.1089`, base paper `B1`): Comprehensive structural+semantic conceptual framework (`TMSDRDND`), six relationship rules, Mongoose validators — lacks implementation, workload awareness, cost model, BSON 16 MiB checks, and drift adaptation.
   - **Alotaibi & Pardede (2019)** (`10.3390/data4040148`) and **Rocha et al. (2015)** (`10.1016/j.procs.2015.05.367`): Structure-driven RDB-to-NoSQL schema/data migration without workload-aware cost modeling.
   - **Yassine & Awad (2018)** (`10.1109/INNOVATIONS.2018.8606019`): Empirical comparison of embed vs. reference vs. one-level hybrid on MySQL→MongoDB; finds hybrids often outperform extremes on retrieval time, but evaluates manually on 5 queries without automated optimization.
2. **Workload-Driven & Cost-Based NoSQL Design:**
   - **Mior et al. (`NoSE`, 2016/2017)** (`10.1109/ICDE.2016.7498239`, `10.1109/TKDE.2017.2722412`): Pioneering binary-integer-programming cost optimizer for Cassandra column families; motivates cost-based schema selection, though targets wide-column stores rather than MongoDB BSON documents.
   - **de Lima & dos Santos Mello (2015)** (`10.1145/2837185.2837218`), **Reniers et al. (`DBSR`, 2020)** (`10.1007/978-3-030-62522-1_35`), **Namdeo & Suman (`SDAM`, 2021)** (`10.1007/s41870-020-00515-8`), **Chen, Davoudian & Liu (2022)** (`10.1016/j.datak.2022.102089`), and **Bansal, Sachdeva & Awasthi (2024)** (`10.1007/s11227-023-05613-5`): Demonstrate workload-sensitive document schema generation using query frequencies and read/write trade-offs.
   - **Gómez, Casallas & Roncancio (2016)** (`10.1109/RCIS.2016.7549340`) and **Gómez, Roncancio & Casallas (2021)** (`10.1016/j.datak.2021.101893`): Show empirically that document structure strongly impacts query latency, storage, and structural metrics.
3. **Schema Reverse-Engineering:**
   - **Sevilla Ruiz, Morales & García Molina (2015)** (`10.1007/978-3-319-25264-3_35`): Cited in the base paper for MongoDB metamodeling; focuses on inferring post-hoc versioned schemas from existing NoSQL data.

*Note:* Only Erraji, Maizate & Ouzzif (2023) was inspected in full local PDF (`references/base_paper/original_paper.pdf`). Bibliographic metadata (authors, venue, year, volume/pages, DOI) for the remaining 13 works was verified via authoritative publisher/index records; feature-matrix cells not confirmed from full PDF text are honestly marked `NOT_VERIFIED_FULL_PDF` in **literature_matrix.csv** (`artifacts/research/literature_matrix.csv`, generated on full local pipeline run).

## Research Gap (Carefully Scoped)

Individual elements — workload-driven design, cost models, and rule-based migration — **already exist** in the literature. We do **not** claim global unprecedentedness for any isolated element. The specific integration gap addressed by this project combines, in one reproducible MySQL 8 → MongoDB 8 research pipeline: (1) Apache Spark mining of captured SQL logs with explicit parse-audit accounting, (2) transparent multi-objective read/write-amp/duplication/storage scoring calibrated empirically against MongoDB 8, (3) exact `16,777,216`-byte BSON hard feasibility with growth projection, (4) fail-closed differential SQL vs. hand-written MQL result-equivalence gating, and (5) workload-drift re-decision with migration break-even analysis.
