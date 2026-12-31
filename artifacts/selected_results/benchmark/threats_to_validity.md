# Threats to Validity — Phase 8 Controlled Comparative Benchmarking

## 1. Internal Validity
- **Shared Laptop OS Noise & Thermal Effects:** Experiments run sequentially on a shared Windows 11 Home laptop (`15.71 GB` RAM, `i5-12450HX`) without bare-metal CPU pinning or OS process isolation. Background OS tasks can introduce trial-level jitter; randomized complete blocks (`seed=20260801`) mitigate monotonic ordering drift.
- **Controlled Warm Cache vs. Cold Cache:** Windows process restarts do not guarantee flushing the OS page cache. Primary measurements use deterministic warm-cache priming (`2` untimed `SELECT`-only passes after lossless snapshot restoration) and do **not** claim cold-cache execution.
- **Snapshot Restoration & Timing Boundaries:** Mixed-workload trials restore exact pre-trial documents via `UndoJournal` outside the monotonic timing interval (`time.perf_counter_ns()`). Required semantic maintenance (FK parent existence checks, trigger timestamps, `ON DELETE SET NULL`, `DUPLICATED_EMBEDDING` & `R1` propagation) stays strictly **inside** the timed logical operation.
- **Query & Index Fairness:** All MongoDB queries are manually authored under `queries/mql/` with uniform structural/FK indexing (`UNIFORM_STRUCTURAL_AND_FK_POLICY_V1`), and zero held-out latency tuning occurred.

## 2. Construct Validity
- **Logical BSON Bytes vs. Physical Disk Usage:** Exact serialized BSON sizes (`bson.BSON.encode`) differ substantially from compressed WiredTiger storage sizes and index allocations; both are reported separately.
- **Physical Document Mutations vs. Internal Write Amplification:** Recorded `physical_document_mutations` count application-level MongoDB document write operations, **not** internal WiredTiger B-tree page splits, journal writes, or OS block I/O amplification (which are unavailable directly from standalone client counters).
- **Analytical Cost Proxy vs. Empirical Latency:** Phase 5 `2.0.0-template-accounting` uses synthetic calibration coefficients; dimensionless weighted scores and ms proxies are evaluated for rank correlation rather than treated as calibrated wall-clock predictors.
- **Standalone MongoDB vs. MySQL Transactional Guarantees:** MySQL `8.4.13` provides full InnoDB multi-statement ACID transactions, whereas standalone MongoDB `8.0.40` does not support multi-document transactions. Latency parity does not imply identical durability/isolation guarantees.

## 3. External Validity
- **Dataset Scope & Reduced Scale Factors:** Results cover 3 relational schemas (`northwind`, `sakila`, and TPC-H-derived `SF 0.01` / `SF 0.1`). These reduced TPC-H-derived datasets are **not** official TPC-H benchmark runs and do not support asymptotic scalability claims.
- **Synthetic Workload Provenance:** All evaluated query schedules were generated deterministically from Phase 3 canonical templates (`SYNTHETIC` provenance) rather than captured from production enterprise traffic.
- **Single-Node Deployment:** Results reflect single-client sequential execution on a standalone single-node deployment without sharding, replica sets, or concurrent multi-client contention.

## 4. Statistical Conclusion Validity
- **Paired Block Sample Size:** Primary comparisons use `n = 10` independent paired blocks per dataset under unchanged `PHASE8_PROTOCOL_V1_ORIGINAL`. Amended secondary runs (`BOUNDED_FITTING_EXPLORATORY`, `60`-op prefix, `n = 3` blocks) are reported descriptively only and excluded from confirmatory hypothesis tests. `p99` estimates from `n = 10` are explicitly flagged `p99_stable = false`.
- **Post-Interim Protocol Amendment:** `PHASE8_PROTOCOL_V1_1_RESOURCE_SCOPED` was created after observing interim runtime and partial primary measurements; it must not be represented as an unchanged preregistered full secondary study.
- **Reused Equivalent Deployments:** Across all 4 datasets, `B2` and `B4` share identical physical layouts, canonical index sets, and `$jsonSchema` validators. Reused `B4` entries are excluded from independent statistical tests and Holm family counts.
- **Migration Sample Size:** `n = 3` fresh migration repetitions per distinct primary target support descriptive variability reporting only, not strong inferential hypothesis testing.
- **Calibration Uncertainty:** Thirteen of sixteen Phase 5 `B5` uncertainty envelopes overlap `B4`'s predicted objective interval; those overlaps remain visible in interpretation.

## 5. Baseline Limitations
- **`B1` Reconstruction:** Implements verified rules reconstructed from Erraji, Maizate & Ouzzif (2023) (`10.46481/jnsps.2023.1089`), whose original paper leaves executable code as future work.
- **`B2` vs. `B4` Equivalence:** Under the uniform structural/FK indexing policy, `B2` and `B4` converge to identical deployments on these canonical datasets.
- **`B3` Infeasibility:** `B3` is infeasible under the strict single-owner acyclic all-embedded convention (`NOT_APPLICABLE`, never silently patched or assigned artificial latency).
