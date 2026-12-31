# Multi-Objective Cost Model Specification (Phase 4 — N2)

## Objective Equation

For each relationship candidate $c$ under an authorized **fitting** workload $W$:

$$C(c \mid W) = \lambda_r \cdot \tilde{R}(c, W) + \lambda_w \cdot \widetilde{WA}(c, W) + \lambda_d \cdot \tilde{D}(c) + \lambda_s \cdot \tilde{S}(c)$$

where $\lambda_r, \lambda_w, \lambda_d, \lambda_s \ge 0$ and $\lambda_r + \lambda_w + \lambda_d + \lambda_s = 1$. Default policy weights: `(0.25, 0.25, 0.25, 0.25)` (explicit policy preference, not statistically optimal).

## Component Definitions & Units

1. **Read-cost proxy `R(c, W)` [calibrated proxy ms]:** Combines `direct_join_ops`, `parent_only_read_ops`, and `child_only_read_ops` using MongoDB 8.0.40 NNLS-calibrated coefficients (`read_embedded_base_ms + read_embedded_per_kb_ms * KB`, `read_lookup_base_ms + read_lookup_per_child_ms * fanout`). Accounts for both join elimination benefit and bloated-parent read penalty.
2. **Write-amplification proxy `WA(c, W)` [calibrated proxy ms]:** Separates `child_insert_ops`, `child_delete_ops`, `child_update_ops`, `parent_update_ops`, and `fk_column_update_ops`. `DUPLICATED_EMBEDDING` pays both normalized and embedded writes plus `dup_base + dup_per_copy * fanout` synchronization cost on duplicated parent updates (`parent_dup_update_ops` when explicitly separated; conservative `parent_update_ops` fallback otherwise). Because the `update_embedded_child_element` linear fit had low explanatory power (`R² = 0.0818`, `reliable = false`), the estimator uses the flat calibrated empirical median (`0.7444 ms`) instead of extrapolating an unreliable slope. Note: client-side update latency estimates document mutation cost, NOT WiredTiger internal bytes rewritten.
3. **Duplication redundancy `D(c)` [extra logical bytes]:** Measures redundant business-data copies (`child_row_count * child_avg_payload_bytes` for `DUPLICATED_EMBEDDING`, `0` otherwise) as an explicit consistency-maintenance risk penalty separate from total storage size.
4. **Preliminary logical storage `S(c)` [estimated logical BSON bytes]:** Adds documented BSON overhead assumptions (`24 B` doc, `8 B` field, `16 B` ref ID, `24 B` index entry). Excludes WiredTiger disk compression.

## Normalization, Extrapolation & Leakage Prevention

- Frozen per-`(dataset, workload_tag)` reference scales (`max` across structurally valid fitting candidates) map each component to `[0, 1]`. Passing `frozen_scales` prevents newly added candidates from shifting prior scores. Zero denominators explicitly emit `0.0` with a flag; negative/NaN/Inf values are rejected.
- Calibration fitting covers `fanout` in `[2, 200]` and `bson_doc_bytes` in `[360, 208,560]`; relationships outside that range (e.g., `sakila.staff -> payment`, max fan-out `8,054`) are explicitly flagged in `artifacts/cost/calibration_applicability.csv` rather than silently treated as validated.
- `assert_fitting_partition_only()` verifies actual SHA-256 schedule hashes and source log hashes against `workload_partition_manifest.json`, failing closed on `heldout`, `drift_*`, `smoke`, `replay_*`, or `mixed` inputs.
- Five unreliable `tpch_sf01.lineitem` `EXPLAIN` rows (`rows_examined_per_scan=1`) are excluded.
- Exact `16,777,216`-byte BSON feasibility and global template-level schema optimization (`2.0.0-template-accounting`, normalization `v2_template`) are completed in **Phase 5** (`src/schema_mig/bson_feasibility/`, `src/schema_mig/optimizer/`, see [global_optimizer.md](../docs/global_optimizer.md) and [bson_feasibility.md](../docs/bson_feasibility.md)). Raw modeled cost proxies are never reported as measured MongoDB latency. Phase 8 validates frozen `2.0.0-template-accounting` proxy rankings and byte estimates against measured MongoDB latencies and exact BSON sizes without refitting on held-out results (`artifacts/benchmark/cost_prediction_validation.csv`, `prediction_residuals.csv`).
