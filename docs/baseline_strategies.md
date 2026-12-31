# Baseline Schema Strategies (B1–B4)

All four baselines are **strictly workload-blind** (`uses_workload=False`).

- **B1 — Integral Base-Paper Migration (`src/schema_mig/baselines/integral.py`):** Faithful traceable reconstruction of Erraji, Maizate & Ouzzif (2023), `DOI: 10.46481/jnsps.2023.1089` (full 23-page PDF verified). Applies rules `BP_REL_R1`–`R6`, PK unique-index preservation alongside `_id` (`Fig. 19`), and explicit adaptation notes for junction payloads, cyclic `1:1`/`1:N`, reflexive `R5`, and Fig. 27 `DUPLICATED_EMBEDDING` (`R4`).
- **B2 — Structure-Driven FK-Topology Heuristic (`src/schema_mig/baselines/structure_driven.py`):** Controlled workload-blind heuristic using frozen thresholds (`configs/baselines.yaml`: `embed_max_fanout=10`, `embed_max_child_avg_payload_bytes=512.0`). Embeds only acyclic, non-shared, **leaf** (`incoming_count == 0`) entities below thresholds; preserves junctions as `ASSOCIATION_COLLECTION`; references cycles, self-references, non-leaf parents, and high-fan-out children.
- **B3 — Strict All-Embedded (`src/schema_mig/baselines/all_embedded.py`):** Attempts embedding for all relationships with **zero silent reference substitution**. Marks cycles as `INFEASIBLE_CYCLE`, multi-parent shared entities as `INFEASIBLE_OWNERSHIP`, and marks infeasible plans `deployable=False`.
- **B4 — All-Referenced Normalized (`src/schema_mig/baselines/all_referenced.py`):** One collection per base table, one document per source row, composite PK preservation, `REFERENCE` for all declared FKs, `ASSOCIATION_COLLECTION` for junctions, explicit NULL field policy, and FK-supporting index definitions.

*Phase 5 exact `16,777,216`-byte BSON audit completed across 100% of canonical rows (`B1`, `B2`, `B4`: `CURRENT_EXACT_FEASIBLE`, `0` oversized; `B3`: `STRUCTURALLY_INFEASIBLE`, `deployable=False`). See **feasibility_report.md** (`artifacts/feasibility/feasibility_report.md`, generated on full local pipeline run).*

*Phase 6 deployment note: All eligible `B1`, `B2`, `B4` baselines and 16 frozen `B5` plans were migrated under `UNIFORM_STRUCTURAL_AND_FK_POLICY_V1` across 20 distinct MongoDB target DBs (with `tpch_sf001/B2+B4` and `tpch_sf01/B2+B4` deduplicated where deployment specs are identical; see [target_database_registry.md](../docs/target_database_registry.md)), while `B3` remains excluded.*
