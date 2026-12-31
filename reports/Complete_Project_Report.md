# Complete Academic Project Report — Workload-Driven Embed/Reference Schema Design

**Project Title:** Workload-Driven Embed/Reference Schema Design for Relational-to-Document Database Migration  
**Source & Target Stack:** MySQL `8.4.13` LTS (Relational Source) $\rightarrow$ Apache Spark `3.5.8` + SQLGlot (Workload Mining) $\rightarrow$ MongoDB `8.0.40` (Document Target)  
**Repository Mode:** Strictly local single-workstation execution (`<REPO_ROOT>/`, no remote services or Git remotes)  
**Status:** Phases `0–9` verified (`PHASE 8 VERIFIED PASS V1.1` + `PHASE 9 VERIFIED MINIMUM SCOPE` + `149 / 149` passing tests); consolidated `Phase 10` documentation delivery.

---

## 1. Introduction & Background
Relational database management systems (RDBMS) enforce Third Normal Form (3NF) and Boyce-Codd Normal Form (BCNF) through normalized tables linked by primary and foreign key constraints. While normalization avoids update anomalies and supports ad-hoc SQL joins cleanly, migrating transactional or analytical workloads into document-oriented NoSQL engines such as MongoDB transfers join responsibility from runtime query planners to schema design time.

Every foreign-key edge between a child entity $c$ and parent entity $p$ introduces an architectural tension: **embedding** child records inside the parent eliminates cross-collection `$lookup` joins during read-heavy paths, yet increases parent document byte size toward MongoDB's strict `16,777,216`-byte (`16 MiB`) BSON ceiling, induces update write amplification on mutated subdocuments, and introduces multi-copy synchronization complexity when child or parent data is duplicated. Conversely, **referencing** keeps normalized collections and minimizes duplication bloat, but forces runtime multi-collection `$lookup` traversals.

Conceptual structure-driven migration methodologies—exemplified by Erraji, Maizate & Ouzzif (2023) (`TMSDRDND`, DOI: `10.46481/jnsps.2023.1089`)—rely purely on static Entity-Relationship cardinality rules without inspecting query frequencies, read/write ratios, BSON ceilings, semantic correctness equivalence, or post-migration workload drift. This project establishes a complete, empirically audited software framework bridging workload mining, constraint-aware multi-objective optimization, safe staged data migration, differential query verification, and causal drift re-decision.

## 2. Problem Statement & Formal Constraints
Given a MySQL 8 relational schema $G = (T, E)$ with base tables $T$, primary keys $PK(t)$, row cardinalities $N_t$, and directed foreign keys $E = \{e_1, \dots, e_m\}$, together with a captured SQL workload log $W$, select an assignment vector $\mathbf{a} = (a_1, \dots, a_m)$ over actions $a_i \in \{\text{REFERENCE}, \text{EMBED\_ONE}, \text{EMBED\_MANY}, \text{DUPLICATED\_EMBEDDING}, \text{ASSOCIATION\_COLLECTION}, \text{BIDIRECTIONAL\_REFERENCE\_ARRAY}\}$ minimizing normalized workload cost $C(\mathbf{a} \mid W)$ subject to five hard constraints:
1. **Lossless Source Representation:** Deterministic bijection preserving every primary key, nullable field, decimal precision, geometry object, and SQL `DATE`/`DATETIME` semantic in MongoDB 8.
2. **Exact Document BSON Ceiling:** Every materialized document $d$ serialized with strict UTC `CodecOptions` must satisfy $|\text{bson}(d)| \le 16,777,216$ bytes and nesting depth $\le 100$.
3. **Growth Projection Safety:** Under `child_2x` fan-out scaling ($g = 2.0$), projected document upper bounds must remain $\le 16,777,216$ bytes.
4. **Acyclic Ownership:** Pure embed links must form an acyclic forest without circular cycles (`employees.ReportsTo`, `store <-> staff`) or dual-parent ownership conflicts (`lineitem`).
5. **Verified Query Equivalence:** All benchmarked schema configurations must achieve `100.0%` differential SQL-vs-hand-written-MQL equivalence across eligible executed test workloads before reporting performance.

## 3. Project Objectives, Research Questions & Hypotheses
### 3.1 Core Objectives
1. Provision an isolated, reproducible local runtime stack (`Python 3.12.11`, `Temurin JDK 17`, `PySpark 3.5.8`, `MySQL 8.4.13`, `MongoDB 8.0.40`) residing on `D:` without altering global system services.
2. Acquire, convert (`Northwind` SQL Server $\rightarrow$ MySQL), load, and checksum-verify four canonical datasets (`sakila`, `northwind`, `tpch_sf001`, `tpch_sf01`).
3. Deliver and verify the five core technical contributions (`N1–N5`).
4. Execute a fair, leakage-free, differentially gated comparative benchmark across baselines `B1–B5`, including honest reporting of wins, degradations, inconclusive results, and operational bottlenecks.

### 3.2 Research Questions (`RQ1–RQ5`) & Falsifiable Hypotheses
- **RQ1:** Can PySpark `3.5.8` + SQLGlot accurately mine canonical SQL templates and per-relationship R/W statistics from genuine MySQL `general_log` streams with zero leakage?
- **RQ2:** How does workload-driven hybrid `B5` compare against our independent `B1` base-paper reconstruction, heuristic `B2`, all-embedded `B3`, and normalized `B4` on held-out latency, storage, and migration duration?
- **RQ3:** When do structural cycles and exact `16,777,216`-byte bounds invalidate unconstrained embedding (`B3`) or unbounded growth scenarios?
- **RQ4:** Can manual MQL paired with strict `$jsonSchema` validation and deterministic canonicalization establish exact relational equivalence across executed reads, mutations, and post-write table states?
- **RQ5:** Can causal drift detection paired with offline MongoDB transitions and break-even projection prevent unnecessary switching churn while identifying profitable long-horizon adaptations?
- **Statistical Hypotheses:** For held-out confirmatory blocks ($n = 10$), null $H_{0,d,r}$ posits zero median paired latency difference between `B5` and reference $r \in \{B1, B2\}$ under two-sided Wilcoxon signed-rank tests with Holm-Bonferroni correction ($\alpha = 0.05$).

## 4. Literature Review & Positioning
Our literature audit (`artifacts/research/literature_matrix.csv`, `final_delivery/references/references.bib`) tracks **14 verified bibliographic entries** (`1` full-PDF audited base paper plus `13` bibliographically verified related studies spanning NoSE [Mior et al., 2016/2017], DBSR [Reniers et al., 2020], SDAM [Namdeo & Suman, 2021], Chen et al. [2022], Bansal et al. [2024], Alotaibi & Pardede [2019], de Lima & dos Santos Mello [2015], Gomez et al. [2016/2021], NoSQLayer [Rocha et al., 2015], Yassine & Awad [2018], and MDE versioning [Sevilla Ruiz et al., 2015]). Uninspected full-text attributes of the 13 external papers are tagged `NOT_VERIFIED_FULL_PDF` rather than extrapolated.

| Paper | Year | DOI | Verification | Workload Aware | Cost Model | 16 MiB Guard | Adaptation |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Erraji, Maizate & Ouzzif (2023) | 2023 | 10.46481/jnsps.2023.1089 | FULL_PDF_INSPECTED | No | No | No | No |
| Mior, Salem, Aboulnaga & Liu (NoSE, 2017) | 2017 | 10.1109/TKDE.2017.2722412 | BIBLIOGRAPHIC_METADATA_VERIFIED | Yes | Yes | NOT_VERIFIED_FULL_PDF | NOT_VERIFIED_FULL_PDF |
| Mior, Salem, Aboulnaga & Liu (NoSE, 2016) | 2016 | 10.1109/ICDE.2016.7498239 | BIBLIOGRAPHIC_METADATA_VERIFIED | Yes | Yes | NOT_VERIFIED_FULL_PDF | NOT_VERIFIED_FULL_PDF |
| Chen, Davoudian & Liu (2022) | 2022 | 10.1016/j.datak.2022.102089 | BIBLIOGRAPHIC_METADATA_VERIFIED | Yes | Yes | NOT_VERIFIED_FULL_PDF | NOT_VERIFIED_FULL_PDF |
| Bansal, Sachdeva & Awasthi (2024) | 2024 | 10.1007/s11227-023-05613-5 | BIBLIOGRAPHIC_METADATA_VERIFIED | Yes | NOT_VERIFIED_FULL_PDF | NOT_VERIFIED_FULL_PDF | NOT_VERIFIED_FULL_PDF |
| Reniers, Van Landuyt, Rafique & Joosen (DBSR, 2020) | 2020 | 10.1007/978-3-030-62522-1_35 | BIBLIOGRAPHIC_METADATA_VERIFIED | Yes | NOT_VERIFIED_FULL_PDF | NOT_VERIFIED_FULL_PDF | NOT_VERIFIED_FULL_PDF |
| Namdeo & Suman (SDAM, 2021) | 2021 | 10.1007/s41870-020-00515-8 | BIBLIOGRAPHIC_METADATA_VERIFIED | Yes | Yes | NOT_VERIFIED_FULL_PDF | NOT_VERIFIED_FULL_PDF |
| Alotaibi & Pardede (2019) | 2019 | 10.3390/data4040148 | BIBLIOGRAPHIC_METADATA_VERIFIED | No | No | NOT_VERIFIED_FULL_PDF | NOT_VERIFIED_FULL_PDF |
| de Lima & dos Santos Mello (2015) | 2015 | 10.1145/2837185.2837218 | BIBLIOGRAPHIC_METADATA_VERIFIED | Yes | NOT_VERIFIED_FULL_PDF | NOT_VERIFIED_FULL_PDF | NOT_VERIFIED_FULL_PDF |
| Gomez, Casallas & Roncancio (2016) | 2016 | 10.1109/RCIS.2016.7549340 | BIBLIOGRAPHIC_METADATA_VERIFIED | NOT_VERIFIED_FULL_PDF | NOT_VERIFIED_FULL_PDF | NOT_VERIFIED_FULL_PDF | NOT_VERIFIED_FULL_PDF |
| Gomez, Roncancio & Casallas (2021) | 2021 | 10.1016/j.datak.2021.101893 | BIBLIOGRAPHIC_METADATA_VERIFIED | NOT_VERIFIED_FULL_PDF | Structural metrics | NOT_VERIFIED_FULL_PDF | NOT_VERIFIED_FULL_PDF |
| Rocha, Vale, Cirilo, Barbosa & Mourao (2015) | 2015 | 10.1016/j.procs.2015.05.367 | BIBLIOGRAPHIC_METADATA_VERIFIED | No | No | NOT_VERIFIED_FULL_PDF | NOT_VERIFIED_FULL_PDF |
| Yassine & Awad (2018) | 2018 | 10.1109/INNOVATIONS.2018.8606019 | BIBLIOGRAPHIC_METADATA_VERIFIED | NOT_VERIFIED_FULL_PDF | No | NOT_VERIFIED_FULL_PDF | NOT_VERIFIED_FULL_PDF |
| Sevilla Ruiz, Morales & Garcia Molina (2015) | 2015 | 10.1007/978-3-319-25264-3_35 | BIBLIOGRAPHIC_METADATA_VERIFIED | No | No | NOT_VERIFIED_FULL_PDF | NOT_VERIFIED_FULL_PDF |

*Table 1: Verified literature positioning matrix (`artifacts/research/literature_matrix.csv`).*

## 5. Base-Paper (`TMSDRDND`) Audit & Independent `B1` Reconstruction
Inspection of the complete 23-page primary PDF (`references/base_paper/original_paper.pdf`, SHA-256 `d5a4aa2206dbe0d879c774db720f4c58fb1fd17c38e9c201f470c5c9337a7ad3`) established that **Erraji, Maizate & Ouzzif (2023)** define `TMSDRDND` (`TSRSNLayer` + `MDRSNLayer`, rules `R1`–`R6`) purely conceptually: **Section 7 (p. 23) explicitly defers software implementation to future work**. Consequently, **baseline `B1` in this project is our documented independent faithful reconstruction of the published `TMSDRDND` rules—not executable code released by the original authors**. Four critical adaptations and gaps were documented (`base_paper_reconstruction_limitations.md`):

- **Rule 1 (`M:N`, Fig. 24):** Paper drops junction tables into bidirectional reference ID arrays, losing junction payload attributes (`order details.UnitPrice/Quantity/Discount`). Our reconstruction preserves attribute-carrying junctions via `ASSOCIATION_COLLECTION` (`IMPLEMENTATION_ADAPTATION`).
- **Rule 2 (`1:1`, Fig. 25) & Rule 5 (`Reflexive`, p. 17):** Cyclic `1:1` (`sakila` `store <-> staff`) and self-referencing FKs (`northwind` `employees.ReportsTo`) cannot embed infinitely and are adapted to `REFERENCE`.
- **Rule 4 (`1:N` Connected Parent, Fig. 27):** Faithfully reconstructed via `DUPLICATED_EMBEDDING` (embedding child documents into the parent *while* keeping the standalone child collection with parent references), producing `39%–59%` larger BSON footprints than `B2`/`B4`.
- **Client/Server Assumptions:** Paper depicts Mongoose inside MongoDB and deletes NULL fields (Table 2, p. 10); our implementation maps validators to native MongoDB `$jsonSchema` and explicitly verifies `NULL`-vs-missing semantics.

## 6. Research Contributions (`N1–N5`)

1. **N1 (Apache Spark Workload Mining):** Genuine MySQL `general_log` ingestion -> secret redaction -> SQLGlot AST fingerprinting -> PySpark `3.5.8` partitioned template frequency, R/W mix, join co-access, and selectivity profiling (`0` dead letters across `20` batch logs + `6` live adaptive windows).
2. **N2 (Calibrated Multi-Objective Optimization):** Leak-free NNLS calibration over synthetic fixtures (`artifacts/cost/calibration_coefficients.json`) + `2.0.0-template-accounting` beam search achieving `0.0` optimality gap across `9/9` exhaustive oracle comparisons.
3. **N3 (Exact BSON 16 MiB & Growth Filter):** Streaming exact `bson.encode` validation over `19` SQL column types (`<= 16,777,216 B`, nesting depth `<= 100`) combined with `child_2x` growth projection and hard rejection of `> 16 MiB` stress fixtures.
4. **N4 (Differential SQL vs. Hand-Written MQL Gate):** `68` manually written read/write MQL templates + `4` semantic edge probes (`queries/mql/`), canonical multiset/tie-pool/precision comparison reaching `100.0%` result equivalence across all `6,175` executed cases.
5. **N5 (Minimum-Viable Adaptive Drift & Break-Even Re-Decision):** Causal window detector (`test F1 = 0.7143`), distinct candidate optimizer (`ADAPT_northwind_W02`), 3-rep empirical probes (`G_cons = 2,295.13 ms/win`), committed-write offline MongoDB transition (`M = 2.857 s`, `1.2 ms` cutover, rollback verified `0.0 s` active interruption), and projected break-even (`BE_cons = 18 <= H=20`).

## 7. System Architecture & Module Organization
The codebase (`src/schema_mig/`, `118` Python files organized into `13` domain packages plus `queries/mql/`) enforces strict separation between relational catalog extraction, Spark workload analytics, schema planning, feasibility gating, staged sequential ETL migration, differential equivalence verification, controlled benchmarking, and adaptive re-decision.

![End-to-End Workload-Driven Schema Design Architecture](../figures/arch_01_system_overview.png)

![Apache Spark Workload Mining and Calibration Pipeline](../figures/arch_02_spark_cost_pipeline.png)

![Multi-Objective Beam Search and Exact BSON 16 MiB Filter](../figures/arch_03_optimizer_bson_gate.png)

![Sequential Staged Migration and Differential Equivalence Gate](../figures/arch_04_migration_equivalence_gate.png)

![Causal Workload Drift Detection and Break-Even Re-Decision Loop](../figures/arch_05_adaptive_loop.png)

## 8. Mathematical Formulations
### 8.1 Normalized Multi-Objective Global Cost (`2.0.0-template-accounting`)
Under equal default weights ($\lambda_r = \lambda_w = \lambda_d = \lambda_s = 0.25$), each candidate plan $c$ under fitting workload $W$ minimizes:

$$C(c \mid W) = \lambda_r \frac{R_{\text{proxy}}(c,W)}{R_{\max}(D,W)} + \lambda_w \frac{WA_{\text{proxy}}(c,W)}{WA_{\max}(D,W)} + \lambda_d \frac{D_{\text{dup}}(c)}{D_{\max}(D,W)} + \lambda_s \frac{S_{\text{est}}(c)}{S_{\max}(D,W)}$$

where `2.0.0-template-accounting` sums distinct physical root and subdocument accesses over every fitting template occurrence rather than taking table-level maxima. Calibrated NNLS MongoDB 8 rates (`artifacts/cost/calibration_coefficients.json`) set `read_embedded_base = 0.6102 ms`, `read_embedded_per_kb = 0.004781 ms/KB` ($R^2=0.889$), `read_lookup = 0.8089 + 0.008161*child_count` ($R^2=0.9461$), `write_dup_update = 0.5942 + 0.012857*copies` ($R^2=0.8779$), and unreliable `write_emb_child_update` ($R^2=0.0818$) mapped to fallback `0.7444 ms`.

### 8.2 Exact BSON Feasibility & Document Growth Bounds
$$B_{\text{exact}}(d) = \left|\text{bson.encode}(d; \text{tz\_aware=True}, \text{tzinfo=UTC})\right| \le 16,777,216\text{ bytes}, \quad \text{depth}(d) \le 100$$
$$B_{\text{proj}}(d, g=2.0) = B_{\text{root}}(d) + \sum_{a \in \text{EmbedArrays}(d)} \left(\lceil g \cdot |a| \rceil - |a|\right) \cdot \bar{s}_a \le 16,777,216\text{ bytes}$$

### 8.3 Causal Drift Divergence & Break-Even Horizon Projection
Given window $w$ ($|w| \ge 30$ ops) and active baseline distribution $P_0$, causal detector computes smoothed Jensen-Shannon divergence ($JSD(P_w \parallel P_0) = \frac{1}{2} D_{KL}(P_w \parallel M) + \frac{1}{2} D_{KL}(P_0 \parallel M)$ with $M = \frac{1}{2}(P_w + P_0)$) over canonical template frequencies ($\tau_{\text{tmpl}} = 0.14$) and relationship co-access frequencies ($\tau_{\text{rel}} = 0.12$), plus absolute read-ratio shift $|R_w - R_0| > 0.25$, confirming drift upon $k=2$ consecutive triggers outside cooldown $c=2$. Break-even projection computes:
$$G_{\text{nom}} = \text{median}_i(L_{\text{cur},i} - L_{\text{cand},i}), \quad G_{\text{cons}} = \min_i(L_{\text{cur},i} - L_{\text{cand},i}), \quad BE = \begin{cases} \lceil (M + O) / G \rceil & \text{if } G > 0 \\ \infty & \text{if } G \le 0 \end{cases}$$
approving switches strictly when $G_{\text{cons}} > 0$ and $BE_{\text{cons}} \le H$ (`H = 20` default).

## 9. Algorithmic Specifications (`Algorithms 1–10`)
| Algorithm | Operational Summary | Complexity |
| --- | --- | --- |
| Algorithm 1: SQL Log Parsing & Relationship Profiling (PySpark) | Parse MySQL `general_log` via SQLGlot -> redact secrets -> SHA-256 fingerprint normalized AST -> PySpark partition aggregation -> zero-dead-letter reconciliation (`N_raw = N_parsed + N_dead + N_nonwl`). | $O(/L/\bar{s}/P)$ time, $O(/U/+/E/)$ space |
| Algorithm 2: Leak-Free NNLS Micro-Calibration | Execute synthetic MongoDB probes (`split='fit'`) -> `scipy.optimize.nnls` -> flag unreliable fits ($R^2 < 0.5$) with explicit conservative constants. | $O(k\,n_{\text{probe}})$ time, $O(n_{\text{probe}})$ space |
| Algorithm 3: Template-Level Beam Search (`2.0.0`) | Expand coherent single-relationship actions (`beam_width=16`), forbidding `DUPLICATED_EMBEDDING` into embedded-away parents and summing accesses per fitting template. | $O(/E/^2 B /U/)$ time, $O(B/E/)$ space |
| Algorithm 4: Exact BSON Size & `2x` Growth Filter | Serialize lossless 19-type BSON documents, verify exact `bson.encode <= 16,777,216 B`, depth `<= 100`, and `child_2x` growth upper bounds. | $O(\sum N_t \bar{b}_t)$ time, $O(\max_d /d/)$ streaming |
| Algorithm 5: Sequential Staged BSON-Spool Migration | Stage A (MySQL active, Mongo off): `catalog_ro` PK-ordered batches -> `.bsonbatch` + SHA-256 on `D:`. Stage B (MySQL off, Mongo active): `$jsonSchema` + uniform indexes -> ordered `insert_many` -> assert `sum($bsonSize) == spool_bytes`. | $O(N_{\text{tot}} \log N_{\text{root}})$ time, $O(\text{batch})$ RAM |
| Algorithm 6: Differential SQL vs. MQL Canonicalizer | Normalize `Decimal128`, float (`1e-6`), UTC timestamps, `NULL`-vs-missing flags; match unordered multiset bags or verify `ORDER BY ... LIMIT` boundary tie pools (`SAK_R14`). | $O(k \log k)$ time, $O(k)$ space |
| Algorithm 7: Causal Window Drift Detector | Enforce `window_idx <= authorized_max` (blocking leakage), check `JSD_tmpl`, `/dR/W/`, `JSD_rel`, track `k=2` persistence and `c=2` cooldown. | $O(/U/+/E/)$ per window |
| Algorithm 8: Constrained Candidate & Break-Even Gate | Invoke Algorithm 3 on window `W_drift`, validate distinct physical layout + BSON/growth + MQL coverage, execute `R=3` paired probes, apply Algorithm 9 & conservative horizon test. | $O(R/W_{\text{probe}}/ + T_{\text{trans}})$ |
| Algorithm 9: Offline Committed-Write Mongo-to-Mongo Transition | Reconstruct committed relational tables solely from live/scratch MongoDB docs (never canonical MySQL), check `16 MiB` limit, stage target + validate pre-cutover digests, cutover or rollback safely. | $O(N_{\text{docs}} \bar{b})$ time & scratch space |
| Algorithm 10: Paired Confirmatory Benchmarking & Holm Inference | Pre-check `N4` gate, execute interleaved blocks (`general_log=OFF`), filter identical `B4==B2` & invalid sleep outliers, run exact two-sided Wilcoxon + 10k paired bootstrap + Holm-Bonferroni. | $O(B\,T_{\text{block}} + N_{\text{boot}}B)$ |

## 10. Phase-Wise Engineering Execution (`Phases 0–9`)
- **Phases 0–2 (Governance, Provisioning & Canonical Data):** Validated specification docs and 6 Agent Skills; provisioned Python `3.12.11`, JDK `17`, Spark `3.5.8`, MySQL `8.4.13`, and MongoDB `8.0.40` on `D:`; converted Northwind faithfully and verified all 4 MySQL snapshots via $O(1)$-RAM commutative `mod 2^256` multiset SHA-256 (`content_verification.json` `PASS`).
- **Phases 3–5 (Mining, Baselines, Calibration & Schema Freeze):** Captured 20 MySQL logs (`12,760` ops), parsed via PySpark (`0` dead letters), inspected base-paper PDF (`B1`), created `B2–B4` baselines, fitted leak-free NNLS rates, fixed `2.0.0-template-accounting` beam search (`9/9` exhaustive oracle gap `0.0`), and froze 16 `B5` plans.
- **Phases 6–7 (Staged Migration & `N4` Differential Gate):** Migrated `20` deployed `smig_*` targets (`3,337,287` rows $\rightarrow$ `2,506,497,154` exact BSON bytes matching `$bsonSize` with `0` byte gap, `6,117,829` refs, `24/24` fault drills); fixed 571 initial open mismatches (`FIX-01..FIX-08`) to hit `100.0%` RE across `6,175` executed cases.
- **Phases 8–9 (Benchmarking `V1.1` & Adaptive `N5`):** Executed `120` primary + `143` valid bounded secondary (+1 sleep outlier flagged) + `120` MySQL + `36` migrations + `30` explain plans; built and executed Phase 9 live Northwind drift loop (`240` ops, `test F1=0.7143`, `3,332` transitioned docs, `BE_cons=18`).

## 11. Datasets & Integrity Verification
| Dataset | Tables | Views | FKs | Comp PKs | Self-Ref | Cycles | Junctions | Rows | Status |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| sakila | 16 | 7 | 22 | 2 | 0 | 1 | 2 | 47268 | PASS |
| northwind | 13 | 0 | 13 | 3 | 1 | 1 | 3 | 3308 | PASS |
| tpch_sf001 | 8 | 0 | 8 | 2 | 0 | 0 | 1 | 86805 | PASS |
| tpch_sf01 | 8 | 0 | 8 | 2 | 0 | 0 | 1 | 866602 | PASS |

*Table 2: Verified canonical MySQL 8.4 source schemas (`artifacts/datasets/dataset_summary.csv`).*

### Structural & BSON Baseline Profiles (`B1–B4` + Frozen `B5`)
| Dataset | Strategy | Feasibility | Colls | E-1 | E-N | Dup-E | Ref | Assoc | Infeas |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| sakila | B1 | EXACT PENDING | 16 | 0 | 1 | 15 | 2 | 4 | 0 |
| sakila | B2 | EXACT PENDING | 16 | 0 | 0 | 0 | 18 | 4 | 0 |
| sakila | B3 | INFEAS (CYCLE) | 16 | 0 | 2 | 0 | 0 | 0 | 20 |
| sakila | B4 | FEASIBLE | 16 | 0 | 0 | 0 | 18 | 4 | 0 |
| northwind | B1 | EXACT PENDING | 11 | 0 | 4 | 2 | 1 | 2 | 0 |
| northwind | B2 | EXACT PENDING | 13 | 0 | 0 | 0 | 7 | 6 | 0 |
| northwind | B3 | INFEAS (CYCLE) | 13 | 0 | 1 | 0 | 0 | 0 | 12 |
| northwind | B4 | FEASIBLE | 13 | 0 | 0 | 0 | 7 | 6 | 0 |
| tpch_sf001 | B1 | EXACT PENDING | 8 | 0 | 1 | 5 | 0 | 2 | 0 |
| tpch_sf001 | B2 | EXACT PENDING | 8 | 0 | 0 | 0 | 6 | 2 | 0 |
| tpch_sf001 | B3 | INFEAS (OWN) | 8 | 0 | 4 | 0 | 0 | 0 | 4 |
| tpch_sf001 | B4 | FEASIBLE | 8 | 0 | 0 | 0 | 6 | 2 | 0 |
| tpch_sf01 | B1 | EXACT PENDING | 8 | 0 | 1 | 5 | 0 | 2 | 0 |
| tpch_sf01 | B2 | EXACT PENDING | 8 | 0 | 0 | 0 | 6 | 2 | 0 |
| tpch_sf01 | B3 | INFEAS (OWN) | 8 | 0 | 4 | 0 | 0 | 0 | 4 |
| tpch_sf01 | B4 | FEASIBLE | 8 | 0 | 0 | 0 | 6 | 2 | 0 |

*Table 3: Structural and infeasibility summary for static baselines `B1–B4` (`artifacts/baselines/baseline_summary.csv`).*

| Dataset | Fitting Context | Colls | Raw Read (ms) | Raw Write (ms) | Global Score | Exact BSON (B) |
| --- | --- | --- | --- | --- | --- | --- |
| northwind | analytical_fitting | 13 | 1032.1 | 0.0 | 0.3788 | 1327352 |
| northwind | balanced_fitting | 13 | 1350.6 | 275.5 | 0.4659 | 1293486 |
| northwind | read_heavy_fitting | 13 | 2486.9 | 64.9 | 0.4590 | 1313585 |
| northwind | write_heavy_fitting | 13 | 541.8 | 440.3 | 0.4616 | 1293486 |
| sakila | analytical_fitting | 16 | 1812.4 | 0.0 | 0.2084 | 15816233 |
| sakila | balanced_fitting | 16 | 6359.5 | 277.3 | 0.3837 | 13627139 |
| sakila | read_heavy_fitting | 16 | 7882.6 | 95.7 | 0.3735 | 16444685 |
| sakila | write_heavy_fitting | 16 | 1401.0 | 821.1 | 0.3702 | 16444685 |
| tpch_sf001 | analytical_fitting | 8 | 461.0 | 0.0 | 0.2894 | 52285755 |
| tpch_sf001 | balanced_fitting | 8 | 953.8 | 311.5 | 0.3750 | 47567128 |
| tpch_sf001 | read_heavy_fitting | 8 | 1989.9 | 51.8 | 0.3966 | 47087148 |
| tpch_sf001 | write_heavy_fitting | 8 | 350.8 | 503.6 | 0.3719 | 47567128 |
| tpch_sf01 | analytical_fitting | 8 | 242.0 | 0.0 | 0.2642 | 474766799 |
| tpch_sf01 | balanced_fitting | 8 | 553.4 | 185.1 | 0.3348 | 474766799 |
| tpch_sf01 | read_heavy_fitting | 8 | 1192.4 | 33.0 | 0.3680 | 474766799 |
| tpch_sf01 | write_heavy_fitting | 8 | 201.7 | 306.8 | 0.3269 | 474766799 |

*Table 4: Frozen `B5` (`2.0.0-template-accounting`) plans across all `16` fitting contexts (`artifacts/optimizer/final_schema_comparison.csv`).*

![Global Beam Search Convergence Across Iterations](../figures/optimizer_search_convergence.png)

## 12. Experimental Methodology, Provenance & Resource Controls

- **Strict Workload Partitioning (`workload_partition_manifest.json`):** Fitting schedules (`read_heavy`, `balanced`, `write_heavy`, `analytical` per DB; `20` total captured runs) remain strictly disjoint from held-out `read_heavy_heldout` evaluation blocks.
- **Resource-Scoped Protocol Amendment (`PHASE8_PROTOCOL_V1_1_RESOURCE_SCOPED`, `amendment_sha256=317572d6...`):** Primary held-out confirmatory benchmarking (`10` paired blocks $\times$ `4` datasets $\times$ `3` distinct deployments = `120` distinct MongoDB trials + `40` identical `B4==B2` reuses excluded from duplicate inference) ran unchanged at full scale alongside `120` MySQL reference trials (`69,200` ops) and `36` fresh migrations. Due to multi-hour single-laptop runtime/thermal limits observed mid-campaign, the secondary fitting comparison was explicitly amended (`post_interim_observation_disclosure`) to `144` bounded 60-op exploratory trials (`3` reps, `<=12`-op `SELECT` primers).
- **Sleep Outlier Isolation (`external_interruption_report.json`):** `SEC_BND_tpch_sf01_analytical_fitting_B02__B1` recorded `13597.7 s` due to `13044.91 s` across two Windows host sleep gaps; retained verbatim with `valid_trial=False` (`n=2` valid median `308,944.58 ms` vs `n=3` inclusive sensitivity `400,433.32 ms`).
- **Measurement Hygiene:** Sequential execution on `D:`, MongoDB cache priming, `general_log=OFF` verified during all timed measurements.

## 13. Experimental Results: Migration, Equivalence, Performance & Adaptive
### 13.1 Staged Migration Integrity (`Phase 6`)
| Dataset | Physical Target ID | Source Rows | Root Docs | Embedded | Duplicated | Exact BSON (B) | Max Doc (B) | Integrity |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| northwind | northwind_b1_2de52b | 3308 | 3259 | 1037 | 1660 | 2155843 | 114629 | PASS |
| northwind | northwind_b2_5a35d7 | 3308 | 3308 | 0 | 0 | 1286848 | 22544 | PASS |
| northwind | northwind_b4_5a35d7 | 3308 | 3308 | 0 | 0 | 1286848 | 22544 | PASS |
| northwind | northwind_b5_anal_0185e0 | 3308 | 3308 | 0 | 154 | 1327352 | 22544 | PASS |
| northwind | northwind_b5_bala_33176d | 3308 | 3308 | 0 | 53 | 1293486 | 22544 | PASS |
| northwind | northwind_b5_read_c244cf | 3308 | 3308 | 0 | 130 | 1313585 | 22544 | PASS |
| sakila | sakila_b1_101fd0 | 47268 | 47268 | 600 | 108231 | 31708434 | 2794007 | PASS |
| sakila | sakila_b2_ca85fb | 47268 | 47268 | 0 | 0 | 13042813 | 36738 | PASS |
| sakila | sakila_b4_ca85fb | 47268 | 47268 | 0 | 0 | 13042813 | 36738 | PASS |
| sakila | sakila_b5_anal_587285 | 47268 | 47268 | 0 | 16044 | 15816233 | 1428984 | PASS |
| sakila | sakila_b5_bala_630a7a | 47268 | 47268 | 0 | 5183 | 13627139 | 257943 | PASS |
| sakila | sakila_b5_read_5ad983 | 47268 | 47268 | 0 | 21229 | 16444685 | 1428984 | PASS |
| tpch_sf001 | tpch_sf001_b1_f13ad8 | 86805 | 86805 | 25 | 136950 | 114353808 | 24295 | PASS |
| tpch_sf001 | tpch_sf001_b24_52cb68 | 86805 | 86805 | 0 | 0 | 47054147 | 650 | PASS |
| tpch_sf001 | tpch_sf001_b5_anal_30b0d6 | 86805 | 86805 | 0 | 16625 | 52285755 | 24341 | PASS |
| tpch_sf001 | tpch_sf001_b5_bala_1e5f0e | 86805 | 86805 | 0 | 1625 | 47567128 | 24341 | PASS |
| tpch_sf001 | tpch_sf001_b5_read_ffaf10 | 86805 | 86805 | 0 | 125 | 47087148 | 2485 | PASS |
| tpch_sf01 | tpch_sf01_b1_0cb3a1 | 866602 | 866602 | 25 | 1367144 | 1141368019 | 214930 | PASS |
| tpch_sf01 | tpch_sf01_b24_46176e | 866602 | 866602 | 0 | 0 | 469668271 | 650 | PASS |
| tpch_sf01 | tpch_sf01_b5_anal_f9c8c0 | 866602 | 866602 | 0 | 16025 | 474766799 | 214976 | PASS |

*Table 5: All `20` deployed MongoDB targets (`28` logical entries, `3,337,287` cumulative rows, `2,506,497,154` exact BSON bytes matching server `$bsonSize` 100%, `0` broken references, `artifacts/migration/migration_summary.csv`).*

### 13.2 Differential Equivalence Gate (`Contribution N4`)
All **`6,175` executed supported test cases** across 68 canonical templates + 4 probes (`1,505` reads, `350` write sequences, `4,320` held-out ops) achieved **`100.0%` Result Equivalence**; `215` structurally infeasible `B3` read cases were excluded cleanly, and `7` deliberate collation edge-case probes (`SUP_NW_COLLATION`) remain documented `UNSUPPORTED` semantics (preserving honesty rather than claiming universal SQL/MQL equivalence).

| Dataset | Eligible | Executed | B3 Excluded | Equivalent | RE% |
| --- | --- | --- | --- | --- | --- |
| northwind | 1620 | 1620 | 46 | 1620 | 100.0% |
| sakila | 1711 | 1711 | 60 | 1711 | 100.0% |
| tpch_sf001 | 1662 | 1662 | 53 | 1662 | 100.0% |
| tpch_sf01 | 1182 | 1182 | 56 | 1182 | 100.0% |

| Strategy | Eligible | Executed | B3 Excluded | Equivalent | RE% |
| --- | --- | --- | --- | --- | --- |
| B1 | 1345 | 1345 | 0 | 1345 | 100.0% |
| B2 | 1345 | 1345 | 0 | 1345 | 100.0% |
| B3 | 0 | 0 | 215 | 0 | 0.0% |
| B4 | 1345 | 1345 | 0 | 1345 | 100.0% |
| B5 | 2140 | 2140 | 0 | 2140 | 100.0% |

![Held-Out Equivalence Verification Coverage](../figures/verification_heldout_equivalence.png)

### 13.3 Physical Storage, Index Footprint & Fresh Migration Timings
| Dataset | Comparison | Ref BSON | B5 BSON | BSON Red% | Ref WT | B5 WT | Ref Idx | B5 Idx | Total DB Red% |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| northwind | B5_read_heavy_fitting vs B1 | 2155843 | 1313585 | 39.07% | 860160 | 647168 | 1306624 | 1380352 | 7.00% |
| northwind | B5_read_heavy_fitting vs B2 | 1286848 | 1313585 | -2.08% | 638976 | 647168 | 1339392 | 1380352 | -2.43% |
| sakila | B5_read_heavy_fitting vs B1 | 31708434 | 16444685 | 48.14% | 7032832 | 3465216 | 5918720 | 4927488 | 35.17% |
| sakila | B5_read_heavy_fitting vs B2 | 13042813 | 16444685 | -26.08% | 2830336 | 3465216 | 4644864 | 4927488 | -12.21% |
| tpch_sf001 | B5_read_heavy_fitting vs B1 | 114353808 | 47087148 | 58.82% | 27332608 | 10809344 | 7913472 | 6111232 | 51.95% |
| tpch_sf001 | B5_read_heavy_fitting vs B2 | 47054147 | 47087148 | -0.07% | 10805248 | 10809344 | 6070272 | 6111232 | -0.27% |
| tpch_sf01 | B5_read_heavy_fitting vs B1 | 1141368019 | 474766799 | 58.40% | 282394624 | 119767040 | 75190272 | 57540608 | 50.41% |
| tpch_sf01 | B5_read_heavy_fitting vs B2 | 469668271 | 474766799 | -1.09% | 117141504 | 119767040 | 57290752 | 57540608 | -1.65% |

*Table 6: Logical BSON, WiredTiger data, and index sizes (`artifacts/benchmark/storage_comparison.csv`).*

| Dataset | Physical Target ID | n | Stage A (s) | Stage B (s) | Mean Total (s) | Median (s) | Std (s) |
| --- | --- | --- | --- | --- | --- | --- | --- |
| northwind | northwind_b1_2de52b | 3 | 2.19 | 2.12 | 4.31 | 4.34 | 0.41 |
| northwind | northwind_b2_5a35d7 | 3 | 2.28 | 2.04 | 4.31 | 4.62 | 0.54 |
| northwind | northwind_b5_read_c244cf | 3 | 2.30 | 2.02 | 4.31 | 4.36 | 0.60 |
| sakila | sakila_b1_101fd0 | 3 | 11.09 | 16.00 | 27.09 | 26.28 | 2.59 |
| sakila | sakila_b2_ca85fb | 3 | 6.27 | 8.92 | 15.19 | 15.16 | 1.26 |
| sakila | sakila_b5_read_5ad983 | 3 | 6.62 | 10.61 | 17.23 | 16.92 | 1.74 |
| tpch_sf001 | tpch_sf001_b1_f13ad8 | 3 | 25.40 | 38.98 | 64.38 | 63.02 | 7.69 |
| tpch_sf001 | tpch_sf001_b24_52cb68 | 3 | 10.68 | 19.93 | 30.61 | 31.15 | 3.65 |
| tpch_sf001 | tpch_sf001_b5_read_ffaf10 | 3 | 10.45 | 20.21 | 30.66 | 30.90 | 3.08 |
| tpch_sf01 | tpch_sf01_b1_0cb3a1 | 3 | 420.87 | 406.19 | 827.06 | 834.62 | 84.25 |
| tpch_sf01 | tpch_sf01_b24_46176e | 3 | 91.70 | 201.59 | 293.29 | 276.46 | 29.74 |
| tpch_sf01 | tpch_sf01_b5_anal_f9c8c0 | 3 | 93.21 | 219.52 | 312.74 | 324.74 | 27.79 |

*Table 7: Fresh staged migration repetitions (`n=3` descriptive variability only; no inferential claims, `artifacts/benchmark/migration_benchmark_summary.csv`).*

![WiredTiger Physical Storage Across Datasets and Strategies](../figures/benchmark_09_wiredtiger_physical_storage.png)

### 13.4 Explain-Plan Bottlenecks, Cost-Model Residuals & Ablations
- **Explain Plans (`30/30` queries):** `SAK_R10`/`R15` confirm genuine `B5`/`B1` embedding savings on `staff` (`1–2` root docs, `196–672 ms`) vs `B2` scanning `payment` (`7.9k–16k` docs, `249–960 ms`), whereas `SAK_R13` (`~3.6 s/call`) bottlenecks equally via low-selectivity `IXSCAN` + 4 `$lookup`s. On `tpch_sf01`, wrapping SQL `DATE`s as `{__sql_date__: 'YYYY-MM-DD'}` bypassed `{o_orderdate: 1}`/`{l_shipdate: 1}` scalar indexes, triggering root `COLLSCAN`s over `150k`/`600.6k` documents (`runtime_bottleneck_analysis.json`).
- **Cost Validation (`cost_prediction_validation.csv`):** Logical byte storage aligned predictably with compression offset (`26%–44%` vs WiredTiger+index), whereas linear micro-latency proxies exhibited positive (`+1.0`) to inverted (`-1.0`) rank correlations against bounded MongoDB wall times wherever multi-stage `$lookup` and `COLLSCAN` bottlenecks dominated.
- **Ablations (`A–D`):** Equalizing template weights (`Ablation A`) yielded `0` changes on Sakila & TPC-H SF 0.01 (`read_heavy_fitting`); dropping `write`/`duplication` (`Ablation B`) bloated storage up to `17.67 MB` on Sakila; stress tests (`Ablation C`) rejected `4/4` `>16 MiB` layouts (`STRESS_01 = 17,110,516 B`); comparator adversarial suite (`Ablation D`) detected `26/26` seeded anomalies.

### 13.5 Phase 9 Adaptive Drift & Break-Even Case Study (`northwind`)
| Probe Block | Current Wall (ms) | Candidate Wall (ms) | Paired Saving (ms) | Cur Fails | Cand Fails |
| --- | --- | --- | --- | --- | --- |
| ADAPT_PROBE_B01 | 6538.37 | 3982.51 | 2555.85 | 0 | 0 |
| ADAPT_PROBE_B02 | 6413.27 | 3735.85 | 2677.42 | 0 | 0 |
| ADAPT_PROBE_B03 | 6155.13 | 3860.00 | 2295.13 | 0 | 0 |

*Table 8: Phase 9 `3x` paired bounded analytical probes (`W3`, `40` ops + `8` warmup, `0` failures; `artifacts/adaptive/empirical_probe_timings.json`).*

Candidate optimization (`ADAPT_northwind_W02`) ran strictly causally up to confirmed drift window `W2` (`JSD_tmpl=0.8896`, `test F1=0.7143` across unseen suites; `0` Spark dead letters). Offline committed-write transition rebuilt all `3332` mutated root documents in `2.857 s` (`cutover=0.0012 s`), and the controlled failure-injection drill aborted cleanly (`service_interruption_s=0.0`, `ROLLED_BACK_SAFELY`).

**Causality & Pre-Switch Cost Distinction (`Requirement 9`):** While candidate selection used solely `<= W2` observations, `run_phase9.py` evaluated `be_res` with measured `M = 2857.00 ms` from `TR_NW_COMMITTED_WRITES` prior to replaying the episode (`O = 37606.79 ms`). Substituting pre-switch `TR_PROBE_BUILD` (`2.8129 s`) or Phase 6 historical `northwind` (`4.3123 s`) yields conservative break-evens of `18` and `19` windows (`<= 20`), preserving the `SWITCH_APPROVED` policy conclusion.

**Projected vs. Observed Horizon (`Requirement 10`):** **`BE_cons = 18` windows (`BE_nom = 16`) is a mathematical projection assuming steady savings `G_cons = 2295.13 ms/win`, NOT an observed 18-window empirical execution.** Across the actually executed 6-window live episode (`W0–W5`, `240` ops), Adaptive cut cumulative query execution time by **18.14%** (`30459.40 -> 24934.96 ms`) yet incurred **higher total end-to-end cost (`66162.34 ms` vs. Static `30459.40 ms`)** once probing and transition overhead (`41.23 s`) were counted.

![Phase 9 Empirical Transition Cost and Break-Even Horizon Projection](../figures/adaptive_05_migration_and_breakeven.png)

![Static vs. Adaptive Live Replay and Decision-Level Policy Ablation](../figures/adaptive_06_static_vs_adaptive_and_ablation.png)

## 14. Statistical Analysis (`n = 10` Confirmatory Primary Held-Out)
| Dataset | Comparison | Ref Med (ms) | B5 Med (ms) | Paired Speedup | 95% Boot CI | p_holm | r_rb | Direction | Sig |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| northwind | B5 vs B1 | 12070.0 | 22919.4 | 0.5286x | [0.5123, 0.5605] | 0.0039 | -1.000 | B1_FASTER | True |
| northwind | B5 vs B2 | 20464.4 | 22919.4 | 0.9061x | [0.8545, 0.9363] | 0.0039 | -1.000 | B2_FASTER | True |
| sakila | B5 vs B1 | 172869.1 | 168875.6 | 1.0215x | [1.0175, 1.0352] | 0.1680 | 0.636 | B5_FASTER | False |
| sakila | B5 vs B2 | 183824.9 | 168875.6 | 1.0885x | [1.0789, 1.0936] | 0.1680 | 0.636 | B5_FASTER | False |
| tpch_sf001 | B5 vs B1 | 53394.2 | 52002.5 | 1.0262x | [1.0185, 1.0324] | 0.0078 | 0.964 | B5_FASTER | True |
| tpch_sf001 | B5 vs B2 | 52633.6 | 52002.5 | 1.0075x | [1.0004, 1.0139] | 0.0195 | 0.818 | B5_FASTER | True |
| tpch_sf01 | B5 vs B1 | 316466.4 | 256582.7 | 1.0996x | [1.0753, 1.2929] | 0.1289 | 0.673 | B5_FASTER | False |
| tpch_sf01 | B5 vs B2 | 248900.4 | 256582.7 | 0.9958x | [0.8161, 1.0845] | 0.6953 | -0.164 | B2_FASTER | False |

*Table 9: Two-sided Wilcoxon signed-rank tests with Holm-Bonferroni correction and 10,000 paired bootstrap CIs (`artifacts/benchmark/statistical_comparisons.csv`). Note: Paired block speedup `median(ref_i / B5_i)` equals `1.0996x` on `tpch_sf01 B5 vs B1`, differing from standalone strategy median ratio `1.2334x` (`316,466.40 / 256,582.70`).*

![Primary Held-Out Latency Distribution Across Baselines](../figures/benchmark_01_heldout_workload_latency.png)

![Confirmatory Paired Speedup Ratios and 95% Bootstrap CIs](../figures/benchmark_13_paired_speedup_cis.png)

**Interpretation Without Selective Reporting:** `B5` achieves statistically significant speedups on `tpch_sf001` (`p_holm=0.0078` vs `B1`, `0.0195` vs `B2`), remains statistically inconclusive on `sakila` (`p_holm=0.1680`) and `tpch_sf01` (`p_holm=0.1289` vs `B1`, near-parity `0.9958x` vs `B2`), and suffers a **statistically significant regression on small-scale `northwind`** (`0.5286x` vs `B1`, `p_holm=0.0039`; `0.9061x` vs `B2`, `p_holm=0.0039`).

## 15. Limitations & Threats to Validity
1. **`B1` Reconstruction Scope:** Represents our documented reconstruction of Erraji et al. (2023) (`p. 23` had no code).
2. **External Literature Scope:** Full PDF audited for `10.46481/jnsps.2023.1089` only; 13 external papers are `BIBLIOGRAPHIC_METADATA_VERIFIED`.
3. **`B2 == B4` Identity & `B3` Infeasibility:** Conservative cycle/multi-parent checks made `B2` structurally identical to `B4`; `B3` failed structural ownership across all 4 DBs.
4. **Micro-Cost Calibration & Date-Wrapper Indexing:** Failed NNLS linearity on `write_emb_child_update` (`R^2=0.0818`), cost rank inversions vs `$lookup`, and `{__sql_date__}` `COLLSCAN` bypasses.
5. **Host Constraints (`V1.1` + Sleep Outlier + `n=3` Migrations):** Secondary suite amended under resource pressure; sleep-corrupted trial isolated (`valid_trial=False`); migrations capped at descriptive `n=3`.
6. **Phase 9 Adaptive Boundaries:** Live execution on `northwind` (`MINIMUM_SCOPE`), pre-vs-post transition `M` accounting noted transparently, and `18`-window break-even strictly framed as a projection (`BE=18 > W=6`).

## 16. Conclusion
This project delivered and rigorously audited a complete relational-to-document migration testbed uniting Spark SQL workload mining (`N1`), calibrated multi-objective beam optimization (`N2`), exact 16 MiB BSON + growth enforcement (`N3`), manual MQL differential correctness verification (`N4`), and causal drift break-even adaptation (`N5`). While `B5` eliminates `39%–59%` of base-paper `B1` duplication bloat, accelerates large-scale migration by `62%`, achieves `100.0%` equivalence across `6,175` executed cases, and delivers statistically significant wins on `tpch_sf001`, empirical negative and inconclusive results on `northwind`, `sakila`, and `tpch_sf01` prove that hybrid embedding decisions require selectivity-aware non-linear `$lookup` modeling and compound date-key indexing to translate analytical savings into reliable query wins.

## 17. Future Work Roadmap (`12` Structured Extensions) & Verified References
1. Dotted/UTC `BSON Date` index optimization for `DATE` filters; 2. Joint embed/ref + secondary compound index selection; 3. Non-linear `$lookup` & selectivity cost modeling; 4. Change-stream online dual-write transitions; 5. PySpark Structured Streaming log ingestion; 6. Live adaptive transitions on `sakila` & `tpch_sf01+`; 7. MILP exact solver vs. beam search scaling; 8. Early-stopping SPRT adaptive probes; 9. Distributed shard-key co-design; 10. AST-driven SQL/MQL differential fuzzing; 11. Live code benchmarking of external SOTA papers; 12. Dedicated cluster `TPC-H SF 1.0/10.0` runs.

### Verified Bibliography (`final_delivery/references/references.bib`, `14` Entries)
- Base Paper (`FULL_PDF_INSPECTED`): `erraji2023integral` (`DOI: 10.46481/jnsps.2023.1089`).
- Related Works (`BIBLIOGRAPHIC_METADATA_VERIFIED`): `mior2017nose`, `mior2016nose`, `chen2022workload`, `bansal2024schema`, `reniers2020dbsr`, `namdeo2021sdam`, `alotaibi2019transformation`, `delima2015workload`, `gomez2016schema`, `gomez2021analysis`, `rocha2015framework`, `yassine2018migrating`, `sevilla2015inferring`.

