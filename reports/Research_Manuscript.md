# Workload-Driven, Constraint-Aware Embed/Reference Schema Design for Relational-to-Document Database Migration

## 1. Title, Authorship & Metadata Note

- **Title:** Workload-Driven, Constraint-Aware Embed/Reference Schema Design for Relational-to-Document Database Migration
- **System Scope:** MySQL 8.4 LTS (`mysql_8`) $\rightarrow$ MongoDB 8.0 (`mongodb_8`), PySpark 3.5.8 (`local[2]`), Local Reproducible Execution
- **Base Paper Reference:** Abdelhak Erraji, Abderrahim Maizate, and Mohamed Ouzzif (2023), *"An Integral Approach for Complete Migration from a Relational Database to MongoDB"*, *Journal of the Nigerian Society of Physical Sciences*, 5(2):1089, DOI: `10.46481/jnsps.2023.1089` (locally verified full 23-page CC BY 4.0 PDF; author spelling confirmed as *Erraji*).
- **Repository Governance Note:** Self-contained single-workstation research execution without external cloud services, remote repositories, or fabricated metrics. Negative, inconclusive, and resource-bounded results are reported transparently.

## 2. Abstract

Migrating normalized relational databases into document-oriented stores such as MongoDB requires choosing, for every foreign-key relationship, between data embedding, cross-collection referencing, association collections, or selective duplicated embedding. Structure-only migration frameworks such as TMSDRDND (Erraji et al., 2023) transform entity-relationship schemas without inspecting query frequencies, write amplification, duplication storage overhead, physical BSON document size limits, or post-migration workload evolution. This paper presents an end-to-end, constraint-aware framework encompassing five technical contributions: (N1) Apache Spark (`3.5.8`) SQL log mining using SQLGlot canonicalization over genuine MySQL 8.4 general query logs (20 fitting/held-out runs totaling 12,760 operations with zero dead letters); (N2) a multi-objective embed/reference cost model combining calibrated non-negative least-squares (NNLS) read/write proxies, duplicated business bytes, and estimated logical storage under deterministic beam search with template-level accounting; (N3) exact per-document BSON validation enforced against MongoDB's hard 16,777,216-byte limit alongside 2x child growth projection; (N4) differential SQL-versus-hand-written-MQL equivalence gating spanning 68 templates plus 4 edge-case probes (achieving 100.0% result equivalence across all 6,175 eligible read, write, and held-out evaluations); and (N5) a causal, minimum-viable adaptive drift detector and empirical break-even re-decision engine with offline MongoDB-to-MongoDB committed-write transitions. Controlled comparative benchmarking across Sakila, Northwind, and TPC-H (SF 0.01 and SF 0.1; 120 primary held-out MongoDB trials, 143 valid bounded secondary trials, 120 MySQL reference runs, and 36 fresh staged migrations) demonstrates mixed, nuanced empirical evidence rather than universal dominance: proposed `B5` outperforms `B1` by up to 58.82% in exact BSON bytes and 51.96% in total physical MongoDB size on TPC-H, achieves statistically significant held-out latency speedups on `tpch_sf001` (`1.0262x` vs `B1`, `p_holm=0.0078`; `1.0075x` vs `B2`, `p_holm=0.0195`), produces statistically significant latency *degradation* on small-scale `northwind` (`0.5286x` vs `B1`, `p_holm=0.0039`) due to `$lookup` and index-path overheads under unmodeled join fan-out, and remains statistically inconclusive on `sakila` (`p_holm=0.1680`) and `tpch_sf01` (`p_holm=0.1289` vs `B1`). In adaptive live Northwind evaluation (240 MySQL-captured ops), workload drift from write-heavy to analytical reads is confirmed at `W2` with zero temporal leakage (`test F1=0.7143`), reducing query execution wall time by 18.14% (`30.46 s -> 24.93 s`) while requiring 18 conservative windows to amortize 40.46 s of probing and offline transition overhead (`2.857 s` migration, `1.2 ms` cutover lock).

## 3. Keywords

Relational-to-Document Migration; MongoDB BSON 16 MiB Constraint; Apache Spark Workload Mining; Multi-Objective Schema Optimization; Differential SQL/MQL Testing; Concept Drift; Break-Even Re-Decision.

## 4. Introduction & Motivation

Enterprise modernization frequently entails migrating operational or analytical schemas from normalized relational database management systems (MySQL 8) into flexible document databases (MongoDB 8). Unlike relational engines where 3NF/BCNF normalization prevents update anomalies and leaves join planning to a cost-based optimizer, document schemas physically co-locate or split related records at migration time. Embedding a frequently co-accessed one-to-many child collection inside its parent eliminates `$lookup` round-trips, yet inflates parent document sizes, duplicates nested attributes if shared across multiple parents, risks breaching MongoDB's immutable `16,777,216`-byte (`16 MiB`) BSON document limit, and induces write amplification whenever embedded fields are mutated. Conversely, all-referenced normalization (`1 table -> 1 collection`) minimizes redundancy and simplifies updates at the expense of multi-collection `$lookup` joins during analytical and OLTP read paths.

Prior rule-based literature—most notably Erraji, Maizate & Ouzzif (2023) (`TMSDRDND`)—derives MongoDB collections deterministically from relational cardinality topologies alone. Crucially, inspection of the primary PDF reveals that `TMSDRDND` provides zero executable implementation (`p. 23` defers implementation to future work), duplicates 1:N relationships with connected parents unconditionally into both parent arrays and standalone child collections (`Rule 4`, `Fig. 27`), omits payload attributes on many-to-many junctions (`Rule 1`, `Fig. 24`), and ignores query workloads, update frequencies, BSON ceilings, semantic correctness equivalence, and workload drift. We address these structural and empirical gaps with a reproducible, strictly constraint-aware engineering and evaluation testbed spanning Sakila, Northwind, and TPC-H (`SF 0.01`, `SF 0.1`).

## 5. Problem Definition & Formal Constraints

Given a source MySQL 8 schema graph $G = (T, E)$ of base tables $T$ with primary keys $PK(t)$, column types, row counts $N_t$, and directed foreign-key relationships $E = \{e_1, \dots, e_m\}$ where $e_i = (c_i \rightarrow p_i)$, together with a captured SQL workload log $W = \{q_1, \dots, q_n\}$, the schema design problem selects an assignment vector $\mathbf{a} = (a_1, \dots, a_m)$ over mapping actions $a_i \in \{\text{REFERENCE}, \text{EMBED\_ONE}, \text{EMBED\_MANY}, \text{DUPLICATED\_EMBEDDING}, \text{ASSOCIATION\_COLLECTION}, \text{BIDIRECTIONAL\_REFERENCE\_ARRAY}\}$ and collection roots $R \subseteq T$ so as to minimize a multi-objective normalized proxy cost $C(\mathbf{a} \mid W)$ subject to:

1. **Lossless Source Representation:** Every relational tuple in every $t \in T$ must be deterministically reconstructible from the migrated MongoDB state (`reconstruct(M(D, a)) = D`).
2. **Exact Document-Level BSON Feasibility:** For every instantiated MongoDB document $d$ encoded under strict UTC `CodecOptions`, exact BSON byte length must satisfy $|\text{bson}(d)| \le 16,777,216$ bytes and nesting depth $\le 100$.
3. **Growth-Horizon Feasibility:** Under a projected child cardinality scaling policy ($g = 2.0\times$ primary `child_2x`), projected maximum document byte size must satisfy $B_{\text{proj}}(d, g) \le 16,777,216$ bytes.
4. **Acyclic Embedding Ownership:** Pure ownership embeddings (`EMBED_ONE` / `EMBED_MANY`) must form an acyclic forest without multi-parent ownership conflicts.
5. **Differential Query Equivalence:** Any schema deployed to benchmarking must achieve 100% SQL-vs-hand-written-MQL equivalence across all supported read/write templates (explicitly bounded to verified canonical templates while preserving documented unsupported semantics).

## 6. Research Questions & Falsifiable Hypotheses

- **RQ1 (Log Mining Fidelity):** Can Apache Spark (`local[2]`) with SQLGlot AST canonicalization extract complete query templates and relationship-level R/W access profiles from genuine MySQL 8 general logs with <2% dead-letter loss and zero leakage between fitting and held-out splits?
- **RQ2 (Multi-Objective & BSON Trade-offs):** To what extent does workload-driven hybrid selection (`B5`) improve held-out query latency, storage, and migration time compared to our independent reconstruction of the base paper (`B1`), structure-driven normalization (`B2`), and all-referenced (`B4`), and under what database scales or workload regimes does it fail to improve or even degrade performance?
- **RQ3 (BSON Hard-Gate Necessity):** How frequently do all-embedded (`B3`) and unbounded parent growth violate structural acyclicity or the 16,777,216-byte BSON limit across real relational topologies and synthetic stress fixtures?
- **RQ4 (Differential Equivalence):** Does hand-written MQL paired with strict `$jsonSchema`, `Decimal128` scale pinning, UTC timestamps, and collation matching preserve 100% relational semantics across the verified executed benchmark workloads, write mutations, and post-write table digests?
- **RQ5 (Causal Drift & Break-Even Re-Decision):** Can causal window divergence detection ($JSD$, $|\Delta R/W|$) trigger feasible candidate redesigns whose empirical paired-probe savings project break-even amortization within a planning horizon $H$?

**Hypotheses (Falsifiable):** Null hypotheses $H_{0,d,r}$ assert zero median paired latency difference between `B5` and reference $r \in \{B1, B2\}$ on held-out workload blocks for dataset $d$ ($\alpha = 0.05$ after Holm-Bonferroni correction across paired reference families). Rejecting $H_0$ in *either* direction (win or degradation) constitutes a valid empirical finding.

## 7. Related Work & Verified Positioning

Table 1 summarizes our audited positioning across 14 publications (`references.bib`). Only Erraji, Maizate & Ouzzif (2023) received complete local 23-page full-PDF inspection; the remaining 13 related works carry `BIBLIOGRAPHIC_METADATA_VERIFIED` status with unverified full-text cells explicitly marked `NOT_VERIFIED_FULL_PDF` rather than inferred.

| Publication | Year | Audit Status | Workload Aware | Cost Model | 16 MiB Guard | Adaptation |
| --- | --- | --- | --- | --- | --- | --- |
| Erraji, Maizate & Ouzzif (2023) | 2023 | FULL_PDF_INSPECTED | No | No | No | No |
| Mior, Salem, Aboulnaga & Liu (NoSE, 2017) | 2017 | BIBLIOGRAPHIC_METADATA_VERIFIED | Yes | Yes | NOT_VERIFIED_FULL_PDF | NOT_VERIFIED_FULL_PDF |
| Mior, Salem, Aboulnaga & Liu (NoSE, 2016) | 2016 | BIBLIOGRAPHIC_METADATA_VERIFIED | Yes | Yes | NOT_VERIFIED_FULL_PDF | NOT_VERIFIED_FULL_PDF |
| Chen, Davoudian & Liu (2022) | 2022 | BIBLIOGRAPHIC_METADATA_VERIFIED | Yes | Yes | NOT_VERIFIED_FULL_PDF | NOT_VERIFIED_FULL_PDF |
| Bansal, Sachdeva & Awasthi (2024) | 2024 | BIBLIOGRAPHIC_METADATA_VERIFIED | Yes | NOT_VERIFIED_FULL_PDF | NOT_VERIFIED_FULL_PDF | NOT_VERIFIED_FULL_PDF |
| Reniers, Van Landuyt, Rafique & Joosen (DBSR, 2020) | 2020 | BIBLIOGRAPHIC_METADATA_VERIFIED | Yes | NOT_VERIFIED_FULL_PDF | NOT_VERIFIED_FULL_PDF | NOT_VERIFIED_FULL_PDF |
| Namdeo & Suman (SDAM, 2021) | 2021 | BIBLIOGRAPHIC_METADATA_VERIFIED | Yes | Yes | NOT_VERIFIED_FULL_PDF | NOT_VERIFIED_FULL_PDF |
| Alotaibi & Pardede (2019) | 2019 | BIBLIOGRAPHIC_METADATA_VERIFIED | No | No | NOT_VERIFIED_FULL_PDF | NOT_VERIFIED_FULL_PDF |
| de Lima & dos Santos Mello (2015) | 2015 | BIBLIOGRAPHIC_METADATA_VERIFIED | Yes | NOT_VERIFIED_FULL_PDF | NOT_VERIFIED_FULL_PDF | NOT_VERIFIED_FULL_PDF |
| Gomez, Casallas & Roncancio (2016) | 2016 | BIBLIOGRAPHIC_METADATA_VERIFIED | NOT_VERIFIED_FULL_PDF | NOT_VERIFIED_FULL_PDF | NOT_VERIFIED_FULL_PDF | NOT_VERIFIED_FULL_PDF |
| Gomez, Roncancio & Casallas (2021) | 2021 | BIBLIOGRAPHIC_METADATA_VERIFIED | NOT_VERIFIED_FULL_PDF | Structural metrics | NOT_VERIFIED_FULL_PDF | NOT_VERIFIED_FULL_PDF |
| Rocha, Vale, Cirilo, Barbosa & Mourao (2015) | 2015 | BIBLIOGRAPHIC_METADATA_VERIFIED | No | No | NOT_VERIFIED_FULL_PDF | NOT_VERIFIED_FULL_PDF |
| Yassine & Awad (2018) | 2018 | BIBLIOGRAPHIC_METADATA_VERIFIED | NOT_VERIFIED_FULL_PDF | No | NOT_VERIFIED_FULL_PDF | NOT_VERIFIED_FULL_PDF |
| Sevilla Ruiz, Morales & Garcia Molina (2015) | 2015 | BIBLIOGRAPHIC_METADATA_VERIFIED | No | No | NOT_VERIFIED_FULL_PDF | NOT_VERIFIED_FULL_PDF |

*Table 1: Verified literature positioning (`artifacts/research/literature_matrix.csv`, `references.bib`).*

## 8. Base Paper (`TMSDRDND`) Audit & Comparison

Erraji, Maizate & Ouzzif (2023, DOI `10.46481/jnsps.2023.1089`) define a two-layer migration model (`TMSDRDND`): `TSRSNLayer` (normalizing relational schemas and handling null semantics) followed by `MDRSNLayer` (applying six relationship rules `R1`–`R6`, pp. 15–18). Because the authors provide no software artifact (`p. 23` defers implementation to future work), **`B1` in this study is an independent faithful reconstruction with explicit integrity adaptations—not the original authors' executable binaries** (`artifacts/research/base_paper_reconstruction_limitations.md`). Key audit findings include: (1) *R1 lossy junction elimination* (Fig. 24 omits non-key junction attributes such as `order details.UnitPrice/Quantity/Discount`, necessitating our `ASSOCIATION_COLLECTION` adaptation); (2) *R4 mandatory duplicated embedding* (Fig. 27 pairs parent array embedding with standalone child collections, inflating Northwind/Sakila/TPC-H storage by 40%–143% relative to `B2`/`B4`); (3) *Underspecified reflexive R5* (delegating self-references without recursion cycle termination, adapted via `REFERENCE`); and (4) *Zero workload awareness, cost calibration, 16 MiB BSON checking, differential query gating, or drift re-decision*.

## 9. System Overview & Architectural Design

The realized software stack (`src/schema_mig/`) is organized into ten strictly modular Python packages running inside an isolated `.venv` (CPython `3.12.11`) backed by portable Eclipse Temurin JDK `17.0.21.1+2`, PySpark `3.5.8`, MySQL `8.4.13` LTS, and MongoDB `8.0.40` (`mongosh 2.14.4`) on Windows `D:` storage. Heavy engines execute strictly sequentially via isolated service controllers (`start-mysql.ps1` / `start-mongodb.ps1`) with MySQL `general_log=OFF` enforced outside log-capture blocks and read-only (`catalog_ro`) vs. scoped write (`mig_writer`) database accounts.

## 10. Phase-by-Phase Methodology (`Phases 1–9`)

Work progressed through nine verified milestones: (P1) Isolated runtime provisioning on `D:`; (P2) Deterministic dataset acquisition (`1,003,983` total rows across 45 tables, 51 declared FKs; Table 2) and independent source-to-destination content verification; (P3) Disjoint fitting/held-out SQL schedule synthesis, MySQL `general_log` capture, and PySpark SQL mining; (P4) Full PDF verification of `B1`, heuristic `B2`, infeasible `B3`, normalized `B4`, NNLS calibration on synthetic fixtures, and preliminary feature scoring; (P5) Lossless BSON document construction, exact 16 MiB + 2x growth gating, template-level `2.0.0` beam search, and exhaustive-oracle verification; (P6) Staged BSON-spool migration engine migrating 20 physical targets (`3,337,287` cumulative rows); (P7) Differential SQL-vs-hand-written-MQL verification gate; (P8) Resource-scoped (`V1.1`) comparative benchmarking, explain-plan audit, and ablations; and (P9) Causal drift detection, offline MongoDB transitions, break-even economics, and live adaptive replay.

| Dataset | Tables | Declared FKs | Total Rows | Cycles | Junctions | Status |
| --- | --- | --- | --- | --- | --- | --- |
| sakila | 16 | 22 | 47268 | 1 | 2 | PASS |
| northwind | 13 | 13 | 3308 | 1 | 3 | PASS |
| tpch_sf001 | 8 | 8 | 86805 | 0 | 1 | PASS |
| tpch_sf01 | 8 | 8 | 866602 | 0 | 1 | PASS |

*Table 2: Verified canonical MySQL 8.4 source datasets (`artifacts/datasets/dataset_summary.csv`).*

## 11. Contribution N1: Apache Spark SQL Workload Mining

Across 20 executed workloads (4 fitting + 1 held-out mix per dataset across 4 DBs, totaling 12,760 operations), genuine MySQL 8.4 `general_log` events were classified into workload, admin, connection, and ignored/unclassified buckets with 100.0% raw-to-parsed conservation and `0` dead-letter failures (`parsing_audit.json`). PySpark (`local[2]`, 1536 MB driver memory on `D:` scratch) normalizes literals to parameterized SQLGlot AST fingerprints, tracks statement R/W mixes, extracts join co-access edges and predicate selectivity cues, and outputs partitioned `query_templates.parquet` and `relationship_workload_profiles.parquet` (255 profiles, including 22 zero-access relationships). Strict provenance separation preserves `WORKLOAD_PARTITION_MANIFEST` integrity so held-out logs never leak into calibration or optimization.

## 12. Contribution N2: Multi-Objective Cost Model & Optimization

Candidate global schema plans $c$ under fitting workload $W$ minimize the dimensionless convex combination (`configs/cost_model.yaml`, equal default weights $\lambda_r = \lambda_w = \lambda_d = \lambda_s = 0.25$):

$$C(c \mid W) = \lambda_r \frac{R_{\text{proxy}}(c,W)}{R_{\max}(D,W)} + \lambda_w \frac{WA_{\text{proxy}}(c,W)}{WA_{\max}(D,W)} + \lambda_d \frac{D_{\text{dup}}(c)}{D_{\max}(D,W)} + \lambda_s \frac{S_{\text{est}}(c)}{S_{\max}(D,W)}$$

Using scipy `nnls` strictly on leak-free synthetic MongoDB 8.0.40 fixtures (`artifacts/cost/calibration_coefficients.json`), calibrated coefficients were: `read_embedded_base = 0.6102 ms` ($R^2=0.889$), `read_lookup_base = 0.8089 ms` + `0.0082 ms/child` ($R^2=0.9461$), and `write_dup_update_base = 0.5942 ms` + `0.0129 ms/copy` ($R^2=0.8779$). Notably, `write_emb_child_update` failed calibration ($R^2=0.0818$, marked `reliable=false`), triggering an explicit conservative fallback constant (`0.7444 ms`). Version `2.0.0-template-accounting` corrected `v1` max-per-table approximations by summing distinct physical root/subdoc access counts per template event. Deterministic beam search (`beam_width=16`, coherence checks preventing dangling duplicated embeddings into embedded-away parents) achieved `0.0` optimality gap across all 9 independent exhaustive-oracle verification fixtures (`exhaustive_oracle_comparison.json`).

## 13. Contribution N3: Exact BSON 16 MiB Limit & Growth Projection

Rather than approximating document lengths via average column widths, every generated schema passes a shared lossless `document_builder` (`19` mapped SQL types -> `Decimal128`, UTC `datetime`, WKB/SRID geometry, `Binary`, explicit `__ref_<fk>` descriptors) evaluated via `pymongo.bson.encode` against MongoDB's immutable hard ceiling of `16,777,216` bytes (`max_nesting_depth <= 100`). Under Phase 5's `v2` exact scan across all 10 distinct `B5` physical layouts (`16` logical contexts), max exact BSON sizes stayed well below 16 MiB (`22,544` B on Northwind, `1,428,984` B on Sakila, `24,341` B on TPC-H SF 0.01, and `214,930` B on TPC-H SF 0.1), with all `16/16` plans passing `child_2x` growth projection (worst `2x` upper bound `3,255,296` B on Sakila). Unbounded synthetic stress fixtures confirmed strict hard-limit rejection on documents exceeding `16,777,216` bytes (`STRESS_01` = `17,110,516` B -> rejected).

## 14. Baselines `B1–B5` & Structural Infeasibility

| Dataset | Strategy | Feasibility Status | Colls | Embed-1 | Embed-N | Dup-Embed | Ref | Assoc | Infeas |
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

*Table 3: Structural and BSON baseline topologies (`artifacts/baselines/baseline_summary.csv`; abbreviations: `EXACT PENDING` = `EXACT_BSON_CHECK_PENDING`, `FEASIBLE` = `FEASIBLE_STRUCTURALLY`, `INFEAS (CYCLE)` = `INFEASIBLE_CYCLE`, `INFEAS (OWN)` = `INFEASIBLE_OWNERSHIP`).*

All-embedded `B3` was refused explicitly as structurally `INFEASIBLE` without silent fallback across all 4 datasets: cyclic FKs (`sakila`: `store<->staff`, `northwind`: `employees.ReportsTo` self-reference) and multi-parent ownership (`tpch`: `lineitem` owned by both `orders` and `partsupp`). Interestingly, heuristic `B2` converged identically to normalized `B4` (`all-referenced`) on every dataset because strict workload-independent cycle/multi-parent conservatism prevented unsafe greedy embedding, yielding identical physical fingerprints.

## 15. Staged MySQL-to-MongoDB Migration Engine

To eliminate concurrent memory contention on a 15.71 GB RAM laptop, Phase 6 executed a `STAGED_BSON_SPOOL_SEQUENTIAL` pipeline: MySQL 8.4 extracts streamed via read-only `catalog_ro` (`SELECT, SHOW VIEW`) into SHA-256 checksummed binary BSON spools on `D:`, after which MySQL stops and MongoDB 8.0 (`mig_writer` scoped user) executes ordered `insert_many` batches, strict `$jsonSchema` validator provisioning, and uniform index construction (`_id`, single-col PK/FK, and `__ref_*`). Across 20 deployed `smig_*` targets covering 28 eligible logical configurations (4 excluded `B3`), `3,337,287` cumulative rows became `3,337,238` root documents (`49` purely embedded Northwind rows under `B1`) with `0` byte discrepancy against MongoDB's `$bsonSize` aggregation (`2,506,497,154` exact BSON bytes), `6,117,829` verified non-null references (`0` broken), `1,691,178` verified duplicated occurrences (`0` mismatches), and `24/24` failure-injection rollback tests passing.

## 16. Contribution N4: Differential SQL vs. Hand-Written MQL Gate

Before running any latency benchmark, all 68 canonical query/mutation templates (`sakila` 16R/8W, `northwind` 14R/8W, `tpch` 14R/8W) plus 4 targeted edge-case probes were implemented **manually** in Python/PyMongo (`queries/mql/`, zero LLM or automatic SQL-to-MQL translation). Canonicalization handled unordered multiset vs. ordered `ORDER BY` bags, boundary timestamp tie pools (`SAK_R14` 183-row tie at `2006-02-14T15:16:03Z`), exact `Decimal128` scales (`FIX-05`), MySQL modified-vs-matched `UPDATE` semantics (`FIX-04`), strict `B1` array initialization (`FIX-03`), and case/accent-insensitive collation parity (`FIX-06`). After resolving all 571 initially failing open workload cases across 8 traced fixes (`FIX-01..FIX-08`), every eligible executed tuple achieved **100.0% Result Equivalence across the `6,175` evaluated workload cases** (Tables 4 & 5: `1,505/1,505` reads, `350/350` write sequences + post-mutation digests, `4,320/4,320` held-out replay operations) alongside `26/26` adversarial error fixtures. This finding bounds executed supported queries rather than claiming universal SQL/MQL equivalence: `215` structurally infeasible `B3` slots were excluded cleanly and `7` deliberate collation boundary probes (`SUP_NW_COLLATION`) remain documented `UNSUPPORTED` semantics (`semantic_limitation_report.json`).

| Dataset | Eligible Cases | Executed | B3 Infeasible Excl. | Equivalent | RE% |
| --- | --- | --- | --- | --- | --- |
| northwind | 1620 | 1620 | 46 | 1620 | 100.0% |
| sakila | 1711 | 1711 | 60 | 1711 | 100.0% |
| tpch_sf001 | 1662 | 1662 | 53 | 1662 | 100.0% |
| tpch_sf01 | 1182 | 1182 | 56 | 1182 | 100.0% |

*Table 4: Differential equivalence gate summary by dataset (`artifacts/verification/dataset_equivalence_summary.csv`).*

| Strategy | Eligible Cases | Executed | B3 Infeasible Excl. | Equivalent | RE% |
| --- | --- | --- | --- | --- | --- |
| B1 | 1345 | 1345 | 0 | 1345 | 100.0% |
| B2 | 1345 | 1345 | 0 | 1345 | 100.0% |
| B3 | 0 | 0 | 215 | 0 | 0.0% |
| B4 | 1345 | 1345 | 0 | 1345 | 100.0% |
| B5 | 2140 | 2140 | 0 | 2140 | 100.0% |

*Table 5: Differential equivalence gate summary by baseline strategy (`artifacts/verification/strategy_equivalence_summary.csv`).*

## 17. Contribution N5: Causal Drift Detection & Break-Even Re-Decision

Phase 9 closed the adaptive loop under strict temporal causality (rejecting future-window access with `TemporalLeakageError`, verified `PASS`). Window $w$ is compared against active baseline $w_0$ using Jensen-Shannon divergence over template proportions ($JSD_{\text{tmpl}} > 0.14$), read/write ratio shift ($|\Delta R/W| > 0.25$), and relationship JSD ($JSD_{\text{rel}} > 0.12$), requiring persistence $k=2$ consecutive windows and cooldown $c=2$. Frozen on 3 Sakila `DEV` episodes and tested on 6 unseen multi-dataset `TEST` episodes (abrupt, gradual, transient, recurring, stable, relationship shift), the detector achieved `precision=0.625, recall=0.8333, F1=0.7143`. Triggered on live Northwind drift (`W0–W1` write-heavy -> `W2–W5` analytical), candidate selection (`ADAPT_northwind_W02`) consumed strictly causal observations `<= W2` (`score 0.4052 -> 0.3811`, `max_projected=12,411 B <= 16 MiB`). Subsequent paired `W3` probes yielded `G_nom=2,555.85 ms/win` and conservative `G_cons=2,295.13 ms/win`; break-even analysis reported `M=2,857.0 ms` from the measured committed-writes transition (`TR_NW_COMMITTED_WRITES`, `3,332` root docs, `cutover=1.2 ms`)—whereas pre-switch staging (`TR_PROBE_BUILD=2.8129 s`) or Phase 6 historical `northwind` (`4.3123 s`) yield identical `SWITCH_APPROVED` outcomes (`18` or `19 <= H=20` projected windows). Crucially, **`BE_cons = 18` windows is a model projection**, not an observed 18-window run.

## 18. Formal Algorithmic Suite (Algorithms 1–10)

### Algorithm 1: SQL Log Canonicalization & Workload Profiling (Spark)
- **Input: MySQL general_log + schema catalog G. Output: templates Parquet & relationship profiles JSON.**
- **Procedure:** Parse workload lines via SQLGlot -> normalize literals -> emit SHA-256 fingerprint -> reduce counts & R/W mix in PySpark partitions -> map join ASTs to catalog FK IDs -> verify N_raw = N_parsed + N_dead + N_nonwl.
- **Complexity:** Time: $O(|L| \cdot \bar{s} / P)$; Space: $O(|U| + |E|)$ where $|U|$ is unique templates and $P$ Spark cores.

### Algorithm 2: NNLS Multi-Objective Cost Calibration
- **Input: Synthetic MongoDB 8 benchmark logs & sizes. Output: Calibrated rate vector theta >= 0 & reliability flags.**
- **Procedure:** Execute controlled embedded/lookup/duplicate/update micro-probes -> fit scipy.optimize.nnls per cost family -> evaluate held-out validation $R^2$ -> assign conservative fallback if $R^2 < 0.5$.
- **Complexity:** Time: $O(k \cdot n_{\text{probe}})$; Space: $O(n_{\text{probe}})$.

### Algorithm 3: Template-Level Multi-Objective Beam Search (`2.0.0`)
- **Input: Catalog G, fitting template events, weights lambda, beam width B=16. Output: Frozen optimal plan c*.**
- **Procedure:** Initialize beam with baseline assignments -> expand single-relationship actions -> enforce structural coherence (forbid DUPLICATED_EMBEDDING into embedded-away parents) -> aggregate read/write cost summed across distinct per-template root/subdoc occurrences -> retain top-B feasible states.
- **Complexity:** Time: $O(|E|^2 \cdot B \cdot |U|)$; Space: $O(B \cdot |E|)$.

### Algorithm 4: Exact BSON Size & 2x Growth Feasibility Gate
- **Input: Relational rows / sample + schema plan c + growth factor g=2.0. Output: Exact pass/fail & projected ceiling.**
- **Procedure:** Build canonical typed BSON docs -> call exact bson.encode -> verify bytes <= 16,777,216 and depth <= 100 -> scale embedded child array cardinalities by g -> reject immediately if any document or projection exceeds ceiling.
- **Complexity:** Time: $O(\sum_t N_t \cdot \bar{b}_t)$; Space: $O(\max_d \text{bytes}(d))$ (streaming).

### Algorithm 5: Staged BSON-Spool MySQL-to-MongoDB Migration
- **Input: Read-only MySQL connection + frozen plan c. Output: Validated MongoDB target DB + digest receipt.**
- **Procedure:** Stage A (MySQL active, Mongo stopped): extract parent/child batches in deterministic PK order -> serialize BSON spools + SHA-256 on D:. Stage B (MySQL stopped, Mongo active): provision `$jsonSchema` & indexes -> bulk `insert_many` -> assert `sum($bsonSize) == spool_bytes` & 0 broken `__ref_*` links.
- **Complexity:** Time: $O(N_{\text{total}} \log N_{\text{root}})$; Space: $O(\text{batch\_size} \cdot \bar{b})$ RAM + $O(\sum \text{BSON})$ spool disk.

### Algorithm 6: Differential SQL-vs-MQL Result Canonicalization
- **Input: Typed MySQL cursor result R_sql & MQL result R_mql + spec. Output: PASS/FAIL boolean & exact first diff.**
- **Procedure:** Normalize Decimal128 precision, float tolerances (1e-6), UTC ISO timestamps, and NULL-vs-missing flags -> if unordered compare sorted multiset hashes; if ordered with LIMIT boundary ties verify Mongo tail belongs to SQL boundary tie pool.
- **Complexity:** Time: $O(k \log k)$ for $k$ output rows; Space: $O(k)$.

### Algorithm 7: Causal Window Drift Detection
- **Input: Window stream W_0, W_1, ..., thresholds (tau_tmpl, tau_rw, tau_rel, k=2, c=2). Output: Confirmed drift window w*.**
- **Procedure:** Reject if queried window timestamp precedes predecessor (leakage check) -> compute JSD_tmpl, |Delta R/W|, JSD_rel vs baseline w_0 -> increment streak if any threshold exceeded and n_ops >= min_obs -> confirm drift iff streak == k and cooldown == 0 -> reset cooldown.
- **Complexity:** Time: $O(|U| + |E|)$ per window; Space: $O(|U| + |E|)$.

### Algorithm 8: Constrained Adaptive Candidate & Break-Even Gate
- **Input: Confirmed drift window profile, active DB/plan, planning horizon H=20. Output: SWITCH_APPROVED or KEEP_CURRENT.**
- **Procedure:** Run Algorithm 3 for W_drift -> reject if physically identical or fails Algorithm 4 or fails query coverage -> run R=3 paired bounded probes on cloned scratch DB -> compute G_cons = min(L_cur_i - L_cand_i) -> measure offline transition M -> approve iff G_cons > 0 and ceil((M+O)/G_cons) <= H.
- **Complexity:** Time: $O(R \cdot |W_{\text{probe}}| + T_{\text{trans}})$; Space: $O(\text{DB size})$ scratch.

### Algorithm 9: Offline Committed-Write Mongo-to-Mongo Transition
- **Input: Live/scratch source MongoDB DB old_db + target plan c_new. Output: Cutover status & rollback guarantee.**
- **Procedure:** Reconstruct logical table rows strictly from persisted old_db documents (never re-reading canonical MySQL) -> compute pre-digest -> rebuild BSON docs -> check <= 16 MiB -> bulk load staging DB -> assert post-digest == pre-digest & 0 dangling refs -> cutover ownership record OR abort cleanly preserving old_db.
- **Complexity:** Time: $O(N_{\text{docs}} \bar{b})$; Space: $O(N_{\text{docs}} \bar{b})$ in D: WiredTiger.

### Algorithm 10: Paired Confirmatory Benchmarking & Holm Inference
- **Input: B interleaved blocks x strategies. Output: Paired speedups, 10k bootstrap CIs, Wilcoxon & Holm p-values.**
- **Procedure:** Run pre-bench equivalence gate -> execute block-randomized trials with deterministic cache warmup & general_log=OFF -> exclude reused identical deployments (B2==B4) & externally interrupted invalid trials -> run exact two-sided Wilcoxon signed-rank + 10k paired bootstrap + Holm-Bonferroni correction.
- **Complexity:** Time: $O(B \cdot T_{\text{block}} + N_{\text{boot}} B)$; Space: $O(B \cdot |W|)$.

## 19. Experimental Setup & Reproducibility Controls

All experiments ran locally on Windows 11 (`i5-12450HX`, 15.71 GB RAM, NVMe `C:`/`D:` storage with >=10 GB free disk guard). Because exhaustive full-workload runs across all 4 secondary mixes and 4 datasets on MongoDB proved prohibitively slow for one laptop (exceeding multi-hour thermal/memory budgets), we transparently executed an explicit, SHA-256 archived **Resource-Scoped Protocol Amendment (`PHASE8_PROTOCOL_V1_1_RESOURCE_SCOPED`, `amendment_sha256=317572d6...`)**: (1) **Primary confirmatory held-out benchmark preserved untouched at full V1 scale:** 10 paired blocks x 4 datasets x 3 distinct deployments = 120 distinct MongoDB trials (+ 40 reused `B4` excluded from duplicate significance testing) paired with 120 MySQL 8.4 reference runs (69,200 ops); (2) **Secondary fitting workload-mix campaign scoped cleanly:** 48 bounded 60-op differential qualifications + 144 distinct 3-rep trials with deterministic 12-op `SELECT` warmup primers (`B4` reused cleanly). Furthermore, during automated secondary execution on `tpch_sf01`, Windows power management suspended the laptop mid-trial on `SEC_BND_tpch_sf01_analytical_fitting_B02__B1` (`13,597.7 s` total wall time containing `10,806.45 s` + `2,238.46 s` = `13,044.91 s` verified idle gaps; `external_interruption_report.json`). We preserved the raw Parquet/CSV record verbatim with `valid_trial=False` and evaluated sensitivity both excluding (`n=2`, median `308,944.58 ms`) and including (`n=3`, median `400,433.32 ms`) the outlier.

## 20. Result Equivalence Gate Results

All `120/120` primary and `48/48` bounded secondary benchmark configurations passed 100.0% pre-benchmark SQL-vs-MQL equivalence with zero failed runtime operations across the 110,240 consolidated benchmark operation rows (`0` broken invariants; `7/752` tuples strictly excluded for deliberate `SUP_NW_COLLATION` mismatch demonstration and `94/752` for infeasible `B3`).

## 21. Primary Held-Out Latency & Throughput Results

| Dataset | Comparison | Ref Med (ms) | B5 Med (ms) | Paired Speedup | 95% Boot CI | p_holm | r_rb | Winner | Sig |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| northwind | B5 vs B1 | 12070.0 | 22919.4 | 0.5286x | [0.5123, 0.5605] | 0.0039 | -1.000 | B1_FASTER | True |
| northwind | B5 vs B2 | 20464.4 | 22919.4 | 0.9061x | [0.8545, 0.9363] | 0.0039 | -1.000 | B2_FASTER | True |
| sakila | B5 vs B1 | 172869.1 | 168875.6 | 1.0215x | [1.0175, 1.0352] | 0.1680 | 0.636 | B5_FASTER | False |
| sakila | B5 vs B2 | 183824.9 | 168875.6 | 1.0885x | [1.0789, 1.0936] | 0.1680 | 0.636 | B5_FASTER | False |
| tpch_sf001 | B5 vs B1 | 53394.2 | 52002.5 | 1.0262x | [1.0185, 1.0324] | 0.0078 | 0.964 | B5_FASTER | True |
| tpch_sf001 | B5 vs B2 | 52633.6 | 52002.5 | 1.0075x | [1.0004, 1.0139] | 0.0195 | 0.818 | B5_FASTER | True |
| tpch_sf01 | B5 vs B1 | 316466.4 | 256582.7 | 1.0996x | [1.0753, 1.2929] | 0.1289 | 0.673 | B5_FASTER | False |
| tpch_sf01 | B5 vs B2 | 248900.4 | 256582.7 | 0.9958x | [0.8161, 1.0845] | 0.6953 | -0.164 | B2_FASTER | False |

*Table 6: Confirmatory held-out Wilcoxon signed-rank & 10,000-resample paired bootstrap results (`n=10` blocks, `artifacts/benchmark/statistical_comparisons.csv`). Note: We report exact median paired speedup `median(ref_i / B5_i)`, which differs modestly from ratio of strategy medians `median(ref) / median(B5)` (e.g., `1.0996x` paired vs `1.2334x` median-ratio on `tpch_sf01 B5 vs B1`).*

![Primary Held-Out Paired Speedup Forest Plot with 95% Bootstrap CIs](../figures/benchmark_13_paired_speedup_cis.png)

Crucially, results refute simplistic claims that hybrid schema selection always wins:
- **Significant Positive Win (`tpch_sf001`):** `B5` outperforms `B1` (`1.0262x`, `p_holm=0.0078`) and `B2` (`1.0075x`, `p_holm=0.0195`), reducing tail bloat from `B1` redundant lineitem nesting.
- **Statistically Inconclusive (`sakila`, `tpch_sf01`):** Although `B5` achieves favorable directional medians on `sakila` (`1.0215x` vs `B1`, `1.0885x` vs `B2`) and `tpch_sf01 vs B1` (`1.0996x`, median reduction `18.92%`), 10-block variance yields `p_holm = 0.1680` (`sakila`) and `0.1289` (`tpch_sf01 vs B1`); `B5 vs B2` on `tpch_sf01` is near parity (`0.9958x`, `p_holm=0.6953`).
- **Statistically Significant Degradation (`northwind`):** `B5` is significantly slower than both `B1` (`0.5286x`, `-89.89%` latency increase, `p_holm=0.0039`) and `B2` (`0.9061x`, `p_holm=0.0039`).

## 22. Secondary Bounded Fitting Exploration & Outlier Audit

Across `143` valid bounded secondary runs (`60`-op prefix, `3` reps), `B5` outperformed bloated `B1` on write-heavy workloads across Sakila (`1,096 ms` vs `3,925 ms`) and TPC-H (`134 ms` vs `200 ms`) while matching `B2` within noisy single-trial variance. On `(tpch_sf01, analytical_fitting, B1)`, `n=2` valid trials (`217.46 s`, `400.43 s`; median `308.94 s`) outpaced `B2` (`349.40 s`) while trailing `B5` (`188.85 s`); inclusive sensitivity with the sleep-interrupted trial raises `B1` median to `400.43 s` (`max=13,597.70 s`).

## 23. Physical Storage, Index Footprint & BSON Comparison

| Dataset | Comparison | Ref BSON (B) | B5 BSON (B) | BSON Red% | Ref WT (B) | B5 WT (B) | Ref Idx (B) | B5 Idx (B) |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| northwind | B5_read_heavy_fitting vs B1 | 2155843 | 1313585 | 39.07% | 860160 | 647168 | 1306624 | 1380352 |
| northwind | B5_read_heavy_fitting vs B2 | 1286848 | 1313585 | -2.08% | 638976 | 647168 | 1339392 | 1380352 |
| sakila | B5_read_heavy_fitting vs B1 | 31708434 | 16444685 | 48.14% | 7032832 | 3465216 | 5918720 | 4927488 |
| sakila | B5_read_heavy_fitting vs B2 | 13042813 | 16444685 | -26.08% | 2830336 | 3465216 | 4644864 | 4927488 |
| tpch_sf001 | B5_read_heavy_fitting vs B1 | 114353808 | 47087148 | 58.82% | 27332608 | 10809344 | 7913472 | 6111232 |
| tpch_sf001 | B5_read_heavy_fitting vs B2 | 47054147 | 47087148 | -0.07% | 10805248 | 10809344 | 6070272 | 6111232 |
| tpch_sf01 | B5_read_heavy_fitting vs B1 | 1141368019 | 474766799 | 58.40% | 282394624 | 119767040 | 75190272 | 57540608 |
| tpch_sf01 | B5_read_heavy_fitting vs B2 | 469668271 | 474766799 | -1.09% | 117141504 | 119767040 | 57290752 | 57540608 |

*Table 7: Exact logical BSON vs WiredTiger on-disk data and index sizes (`artifacts/benchmark/storage_comparison.csv`).*

Relative to base-paper `B1`, `B5` slashes exact logical BSON by **39.07% (Northwind)**, **48.14% (Sakila)**, **58.82% (TPC-H SF 0.01)**, and **58.40% (TPC-H SF 0.1)** (`357.64 MB -> 177.36 MB` total MongoDB DB size on `tpch_sf01`, a **50.41% physical reduction**). Compared with normalized `B2/B4`, `B5` trades modest selective duplication overheads (`+0.07%` to `+26.08%` logical BSON depending on dataset).

## 24. Migration Performance & Stage Breakdown

| Dataset | Physical Target ID | Reps | Rows | BSON Bytes | Stage A (s) | Stage B (s) | Mean Total (s) | Std (s) |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| northwind | northwind_b1_2de52b | 3 | 3308 | 2155843 | 2.19 | 2.12 | 4.31 | 0.41 |
| northwind | northwind_b2_5a35d7 | 3 | 3308 | 1286848 | 2.28 | 2.04 | 4.31 | 0.54 |
| northwind | northwind_b5_read_c244cf | 3 | 3308 | 1313585 | 2.30 | 2.02 | 4.31 | 0.60 |
| sakila | sakila_b1_101fd0 | 3 | 47268 | 31708434 | 11.09 | 16.00 | 27.09 | 2.59 |
| sakila | sakila_b2_ca85fb | 3 | 47268 | 13042813 | 6.27 | 8.92 | 15.19 | 1.26 |
| sakila | sakila_b5_read_5ad983 | 3 | 47268 | 16444685 | 6.62 | 10.61 | 17.23 | 1.74 |
| tpch_sf001 | tpch_sf001_b1_f13ad8 | 3 | 86805 | 114353808 | 25.40 | 38.98 | 64.38 | 7.69 |
| tpch_sf001 | tpch_sf001_b24_52cb68 | 3 | 86805 | 47054147 | 10.68 | 19.93 | 30.61 | 3.65 |
| tpch_sf001 | tpch_sf001_b5_read_ffaf10 | 3 | 86805 | 47087148 | 10.45 | 20.21 | 30.66 | 3.08 |
| tpch_sf01 | tpch_sf01_b1_0cb3a1 | 3 | 866602 | 1141368019 | 420.87 | 406.19 | 827.06 | 84.25 |
| tpch_sf01 | tpch_sf01_b24_46176e | 3 | 866602 | 469668271 | 91.70 | 201.59 | 293.29 | 29.74 |
| tpch_sf01 | tpch_sf01_b5_anal_f9c8c0 | 3 | 866602 | 474766799 | 93.21 | 219.52 | 312.74 | 27.79 |

*Table 8: Fresh end-to-end staged migration benchmarks (`artifacts/benchmark/migration_benchmark_summary.csv`; `n=3` descriptive variability only).*

On `tpch_sf01` (`866,602` rows), `B5` completes full staged extraction, bulk load, indexing, and verification in `312.74 s` (vs `827.06 s` for redundant `B1`, a 62.2% wall-time drop, and closely tracking `B2/B4` at `293.29 s`). Note that `n=3` repetitions establish descriptive variability rather than confirmatory hypothesis claims.

## 25. Explain-Plan Bottleneck & Query-Path Analysis

Inspecting `30/30` live `explain('executionStats')` plans (`runtime_bottleneck_analysis.json`) reveals the exact mechanical causes behind primary latency outcomes: (1) **Northwind/TPC-H `$lookup` Cost vs B1 Parent Pre-Joining:** On Northwind read-heavy held-out, `B1` materialized nested order details inside `orders` (`total_bson=2.16 MB`), bypassing cross-collection joins on small hot collections, whereas `B5` favored `DUPLICATED_EMBEDDING` + references that left multi-hop `$lookup` paths slightly slower than `B2`'s compact cache footprint; (2) **Sakila `SAK_R10`/`SAK_R15` Embedding Win:** `B5`/`B1` started on `staff` (`1–2` root docs, `2` lookup records -> `196–672 ms`) vs `B2` scanning `7,990–16,044` `payment` docs (`249–960 ms`), yet `SAK_R13` dominated total batch time identically (`~3.6 s/call` via low-selectivity `IXSCAN` + 4 chained `$lookup`s); and (3) **`{__sql_date__}` Document-Wrapper Index Mismatch on TPC-H SF 0.1:** Wrapping SQL `DATE` columns as `{__sql_date__: 'YYYY-MM-DD'}` preserved lossless BSON semantics (`FIX` in Phase 5) yet bypassed scalar `{o_orderdate: 1}`/`{l_shipdate: 1}` indexes, forcing full root `COLLSCAN`s over 150,000 `orders` and 600,572 `lineitem` docs on `TPCH_R08/R09/R10/R12/R13` (`TPCH_R11` took `9.67 s` on `B1` vs `5.69 s` on `B5` and `4.68 s` on `B2`).

## 26. Cost-Model Validation & Residual Analysis

Comparing frozen `2.0.0` predicted proxy rankings against observed 60-op bounded secondary wall times (`cost_prediction_validation.csv`) highlights strong storage prediction reliability alongside imperfect micro-latency ranking transfer: exact logical storage prediction achieved consistent 26%–44% relative error vs WiredTiger+index disk sizes (due to Zstd compression and secondary B-tree index size exclusions explicitly documented in Phase 4), whereas latency rank correlations varied widely across datasets/mixes (e.g., $\rho = +1.0$ on Northwind & Sakila analytical, yet $\rho = -0.5$ to $-1.0$ on balanced/TPC-H read-heavy where MongoDB `$lookup` stage buffering and unindexed `{__sql_date__}` root scans dominated linear micro-calibration terms).

## 27. Ablation, Sensitivity & Stress-Test Studies

Structured ablations confirmed each design constraint's necessity: (A) **Uniform Frequency Ablation:** On Sakila and TPC-H SF 0.01 `read_heavy_fitting`, equalizing per-template weights (`N=1000`, `R=0.90`) produced `0` schema changes (`identical_to_frozen_b5=True`) because the read-heavy distribution was relatively flat across templates, demonstrating that structural co-access topology dominates when query frequencies are near-uniform; (B) **Component Removal (`96` proxy configs):** Dropping `write` or `duplication` terms on Northwind/Sakila shifted 1–5 relationships toward aggressive duplication (boosting storage up to `17.67 MB` on Sakila `read_only` vs `11.91 MB` full `B5`), whereas dropping `read` collapsed `B5` back into `B2/B4`; (C) **Stress BSON Boundary:** `4/4` oversized or unbounded growth stress fixtures (`17.11 MB` current, `>16 MiB` parent fan-out) were cleanly blocked (`constraint_rejected=True`); (D) **Adaptive Policy Ablation (`24` test replays):** `DRIFT_ONLY_SWITCH` incurred unnecessary churn (`24` drift triggers, `1` unnecessary transient switch on `tpch_sf01_transient`), whereas `FULL_ADAPTIVE` (`k=2`, `c=2`, break-even gate) eliminated spurious switches (`0` false transitions).

## 28. Adaptive Drift Re-Decision Live Case Study (`LIVE_northwind_episode`)

Executing `240` live mixed/analytical operations (`6 x 40` ops) against `northwind_exp` with genuine MySQL 8.4 logging (`247` log lines, `0` Spark dead letters): Window `W2` confirmed drift (`JSD_tmpl=0.8896`, `|Delta R/W|=0.80`), generating candidate `ADAPT_northwind_W02` (promoting `products->categories` and `products->suppliers` from `REFERENCE` to `DUPLICATED_EMBEDDING`, demoting `territories->region`). Paired 3-rep empirical probes (`0` failed ops) measured current median `6413.27 ms` vs candidate median `3860.00 ms` (`G_cons=2295.13 ms/win`). Offline MongoDB committed-write transition rebuilt all `3332` root documents in `2.857 s` (`cutover=0.0012 s`, `logical_state_equivalent=True`). Note that while candidate synthesis used strictly causal `<= W2` data, the prototype script (`run_phase9.py`) evaluated `be_res` with measured `M=2857.00 ms` from `TR_NW_COMMITTED_WRITES` prior to replaying the episode; pre-switch `TR_PROBE_BUILD` (`2.8129 s`) or Phase 6 `northwind` baseline (`4.3123 s`) project conservative break-even horizons of `18` and `19` windows (`<= 20`). **Because the executed live episode spanned only `6` windows (`W0–W5`), cumulative switching costs (`66162.34 ms` including probing and transition) exceeded Static (`30459.40 ms`) despite cutting query execution latency by 18.14% (`30459.40 -> 24934.96 ms`); the `18`-window break-even point (`Net_H20_cons=+5438.80 ms`) therefore remains an analytical projection rather than an observed multi-window run.**

![Adaptive Migration & Break-Even Horizon](../figures/adaptive_05_migration_and_breakeven.png)

## 29. Consolidated Discussion & Key Engineering Lessons

Three core research lessons emerge from our multi-engine empirical evidence: (1) **Blind Structural Duplication (`B1`) Pays a Severe Write, Storage & Migration Tax:** Across every dataset `>3k` rows, `B1` inflated storage (`+39%` to `+59%` BSON) and tripled `tpch_sf01` migration latency (`827 s` vs `313 s`) solely due to `Rule 4`'s unconditional double storage; (2) **Unindexed Representation & Micro-Cost Calibration Gaps Explain Negative Results:** Because MongoDB `$lookup` cost scales nonlinearly with hash/spill thresholds and because `{__sql_date__}` nested objects hide date keys from single-field indexes, micro-benchmark NNLS models can over-estimate embedding gains on small warm-cache working sets (Northwind) or under-predict large-scan bottlenecks (TPC-H SF 0.1); and (3) **Break-Even Probing Must Count Inspection Overhead:** When empirical candidate verification consumes 37 s of probing plus 2.9 s of transition time, economic gating prevents thrashing over short bursts while safely unlocking gains once horizon exceeds ~18–20 windows.

## 30. Threats to Validity

- **Internal Validity:** Single-laptop host jitter (`15.71 GB` RAM, thermal throttling, OS power states—evidenced by the captured 13,045 s Windows sleep outlier in secondary `B1`), buffered filesystem effects on `n=3` migration benchmarks, and `{__sql_date__}` index bypass affect absolute execution times, mitigated by paired interleaved randomized blocks (`B01–B10`), `valid_trial=False` isolation, and MySQL `general_log=OFF`.
- **External Validity:** Evaluation spans three canonical relational topologies up to TPC-H `SF 0.1` (`866,602` rows) on single-node standalone MongoDB 8.0 and MySQL 8.4; sharded cluster routing, replica-set write concerns, and `SF >= 1.0` scale behavior require future infrastructure.
- **Construct Validity:** Workloads originate from deterministic seeded templates captured through genuine MySQL logs rather than multi-tenant production enterprise traffic; cost weights are equal (`0.25`) rather than SLA-derived; and Phase 9 adaptive probing is verified on `northwind` only (`minimum viable scope`) with decision-level multi-dataset ablations separated explicitly from empirical timings.
- **Conclusion Validity:** Confirmatory claims are restricted exclusively to `n=10` primary Wilcoxon tests with Holm correction and 10k paired bootstrap intervals; `n=3` migration/probe runs are framed strictly as descriptive ranges; all inconclusive (`p_holm >= 0.05`) and negative (`northwind` degradation) outcomes are reported openly.

## 31. Limitations, Future Work Roadmap & Conclusion

Twelve concrete engineering and algorithmic extensions define our future roadmap: (1) flatten `{__sql_date__}.__sql_date__` compound/dotted indexes or native UTC `BSON Date` storage for pure `DATE` fields; (2) workload-aware secondary composite index co-optimization coupled with schema selection; (3) cost-model recalibration incorporating `$lookup` selectivity and join cardinality curves rather than linear per-child constants; (4) live change-stream / oplog dual-write zero-downtime migration (extending Phase 9 offline transition); (5) continuous streaming Spark Structured Streaming log ingestion; (6) multi-dataset live adaptive episodes across Sakila & TPC-H SF 0.1+; (7) exact integer-programming (`MILP`) solver comparison against beam search on 100+ table enterprise schemas; (8) multi-parent co-partitioned sharding keys for distributed MongoDB clusters; (9) Bayesian adaptive probe budgeting (multi-armed bandit early stopping to cut the 37 s probing overhead `O`); (10) automated SQL-to-MQL differential fuzzing for complex correlated subqueries; (11) full-PDF retrieval and empirical code benchmark across all 13 external related algorithms (`literature_matrix.csv`); and (12) TPC-H `SF 1.0` / `SF 10.0` cluster evaluation.

**Conclusion:** Workload-driven, constraint-aware relational-to-document migration requires far more than structural ER transformation rules: exact BSON enforcement, Spark workload profiling, staged data integrity, hand-written differential correctness gating, and break-even-gated drift re-decision form an indispensable engineering foundation, while honest comparative benchmarking reveals exactly where naive linear cost proxies and representation-driven index bypasses must next be solved.

### References (Verified BibTeX Keys)
- Base Paper: `erraji2023integral` (`DOI: 10.46481/jnsps.2023.1089`).
- Full 14-entry verified bibliography: see `final_delivery/references/references.bib`.

