# Global Hybrid Schema Optimizer — Phase 5 (`2.0.0-template-accounting`)

Implemented under `src/schema_mig/optimizer/` (`candidates.py`, `access_paths.py`, `global_objective.py`, `uncertainty.py`, `repair.py`, `search.py`, `validator.py`).

## Formulation

Minimize the whole-schema deduplicated objective over coherent action assignments $S$ using verified fitting query-template events (`build_fitting_template_events()`):

$$C(S \mid W) = \lambda_r \cdot \frac{R_{\text{global}}(S, W)}{R_{\text{ref}}} + \lambda_w \cdot \frac{W_{\text{global}}(S, W)}{W_{\text{ref}}} + \lambda_d \cdot \frac{D_{\text{global}}(S)}{D_{\text{ref}}} + \lambda_s \cdot \frac{S_{\text{global}}(S)}{S_{\text{ref}}}$$

Default balanced policy weights: $\lambda_r = \lambda_w = \lambda_d = \lambda_s = 0.25$. Scales $R_{\text{ref}}, W_{\text{ref}}, D_{\text{ref}}, S_{\text{ref}}$ are frozen per `(dataset, workload_tag)` under normalization context **`schema_global_fitting_{dataset}_{workload_tag}_v2_template`**, anchored to `B4` plus the duplicated-embedding ceiling. Previous `v1` max-per-table results are archived separately in **phase5_v1_superseded_snapshot.json** (`artifacts/optimizer/phase5_v1_superseded_snapshot.json`, generated on full local pipeline run) and never mixed with `v2_template` scores.

## Production Template-Level Accounting (`compute_template_access_summary`)

- **Reads (`SELECT`):** Every distinct SQL template preserves its full execution frequency (disjoint templates on the same table sum cleanly — e.g. TPC-H Q1 + Q6 on `lineitem`). Within one query, `(table, alias)` occurrences bridged by `EMBED_ONE`, `EMBED_MANY`, or `DUPLICATED_EMBEDDING` collapse via union-find onto ONE shared physical root document read (`read_embedded(root_doc_kb)`), while distinct aliases (e.g. `address AS sa` vs. `address AS sta`, self-join `employees AS e` vs. `m`) remain separated and `REFERENCE`/`ASSOCIATION_COLLECTION` edges incur explicit lookup costs.
- **Writes (`INSERT`, `UPDATE`, `DELETE`):** Preserves separate write-template frequencies per table without `max` collapsing; models single-embedded updates via calibrated median fallback (`0.7444 ms`, `R²=0.0818`), duplicated-copy maintenance ONLY when updated columns overlap duplicated fields, and old-parent + new-parent mutations (`2 × write_emb_ins_del_ms`) on FK reassignment across embedded/duplicated edges.
- **Coherence & Hard Constraints (never overridable):** Complete lineage, single-owner conflict rejection, `DUPLICATED_EMBEDDING` forbidden against embedded-away parents (`candidates.py`), zero cycles/self-ref embeds, exact `16,777,216` B BSON limit, nesting depth `≤ 100`, primary `2.0×` growth policy, and SHA-256-verified fitting-only inputs.

## Uncertainty Handling & Near-Tie Resolution

Every plan reports `confidence` (`HIGH` / `MEDIUM` / `LOW_EXTRAPOLATED`), calibration extrapolation counts (`fanout > 200`, `doc_kb > 203.67`), and validation error envelopes (`artifacts/optimizer/calibration_uncertainty_report.json`).

Under `PREDECLARED_NEAR_TIE_POLICY_V1` (`threshold = 0.005`, **robust_preference_report.json** (`artifacts/optimizer/robust_preference_report.json`, generated on full local pipeline run)), any `B5` plan adding `DUPLICATED_EMBEDDING` under `LOW_EXTRAPOLATED` uncertainty with overlapping `B4` interval and nominal gain `< 0.005` selects `B4` as `selected_deployment_plan`:
- Under superseded `v1`, `3 / 16` Northwind contexts flagged near-ties (`0.000433–0.001506`).
- Under corrected `v2_template`, all `16 / 16` fitting contexts clear `0.005` (minimum gain `0.006030`, maximum `0.152366`), yielding `0` flagged near-ties and deploying the nominal `B5` schema for all `16` contexts (`13 / 16` still overlap the conservative `B4` uncertainty interval due to `±94.4%` `write_dup_update` bounds, reported honestly alongside `selected_deployment_plan`).

## Freezing & Exact Verification

- **Incremental exact verification:** Across `16` final `B5` plans (`10` distinct physical SHA-256 fingerprints), `4` representations (`6` plans) reused byte-identical verified `v1` scans (`339.946 s` total reuse savings) and `6` genuinely new representations (`10` plans) completed fresh 100% streaming BSON scans on MySQL `8.4.13` (`0` oversized/encoding/reference/duplicate/round-trip failures; **b5_physical_equivalence_manifest.json** (`artifacts/feasibility/b5_physical_equivalence_manifest.json`, generated on full local pipeline run)).
- **Independent verification:** `production_accounting_verification.json` (`16/16 PASS`), `global_read_accounting_audit.json` (`PASS`), `global_write_accounting_audit.json` (`PASS`), `independent_global_arithmetic.json` (`PASS`), `exhaustive_oracle_comparison.json` (`9/9 PASS`, `max_abs_gap = 0.0`).
- **Frozen manifest & held-out mapping:** All `16` final deployment plans are SHA-256-frozen in [frozen_schema_manifest.json](../artifacts/selected_results/optimizer/frozen_schema_manifest.json) (`FROZEN_VERIFIED`); held-out `read_heavy_heldout` workloads are pre-mapped to each dataset's final selected `read_heavy_fitting` plan in **heldout_evaluation_mapping.json** (`artifacts/optimizer/heldout_evaluation_mapping.json`, generated on full local pipeline run).
