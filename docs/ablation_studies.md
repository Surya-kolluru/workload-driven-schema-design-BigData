# Ablation Studies & Sensitivity Analysis (Phase 8)

All ablation and sensitivity runs operate on fitting-context inputs only (zero held-out leakage) and preserve frozen production `B5` schemas intact. Machine-readable evidence: [ablation_results.csv](../artifacts/selected_results/benchmark/ablation_results.csv), **ablation_frequency_audit.json** (`artifacts/benchmark/ablation_frequency_audit.json`, generated on full local pipeline run), **ablation_correctness_report.json** (`artifacts/benchmark/ablation_correctness_report.json`, generated on full local pipeline run), and **sensitivity_results.csv** (`artifacts/benchmark/sensitivity_results.csv`, generated on full local pipeline run).

> **Evidence Type Distinction:** Ablations A and B and sensitivity sweeps measure **analytical proxy decision changes** (not wall-clock latency), Ablation C tests **synthetic stress fixtures**, and Ablation D audits **verified Phase 7 differential correctness evidence**.

## 1. Ablation A — Workload-Frequency Awareness (Audited & Corrected)

An audit of the initial Ablation A run revealed a methodological defect: replacing observed template counts with `exec_count = 1` simultaneously collapsed total workload intensity and shifted the read/write ratio:

| Dataset (`read_heavy_fitting`) | Observed (`N`, `R%`) | Archived `exec_count=1` (`N`, `R%`) | Normalized Uniform Within Op Class (`N`, `R%`) | Changed Rels vs. Frozen `B5` |
|---|---|---|---|---|
| `sakila` | `1000`, `90.0%` | `24`, `66.7%` *(confounded)* | `1000`, `90.0%` *(exact)* | **`0` (identical)** |
| `tpch_sf001` | `1000`, `90.0%` | `21`, `61.9%` *(confounded)* | `1000`, `90.0%` *(exact)* | **`0` (identical)** |

Both archived and properly normalized uniform-within-class ablations yield schemas **genuinely identical** to frozen `B5`, so no separate live bounded evaluation is required (`IDENTICAL_TO_FROZEN_B5_REUSED_UNDER_EQUIVALENCE`).

## 2. Ablation B — Multi-Objective Component Removal (16 Fitting Contexts)

| Variant | Contexts | Total Changed Relationship Decisions vs. Frozen `B5` |
|---|---:|---:|
| `full` (`0.25/0.25/0.25/0.25`) | `16` | `0` |
| `no_write` | `16` | `10` |
| `no_storage` | `16` | `11` |
| `no_duplication` | `16` | `15` |
| `no_read` | `16` | `44` |
| `read_only` (`1.0/0/0/0`) | `16` | `65` |

Removing individual objective terms substantially alters relationship placement decisions—most strongly under `read_only` (`65` changes) and `no_read` (`44` changes), confirming that multi-objective balance actively constrains embedding choices relative to single-criterion optimization.

## 3. Ablation C — BSON 16 MiB & Growth-Projection Stress Gate (Synthetic)

All **`4 / 4`** synthetic stress fixtures (`STRESS_01_CURRENT_OVER_16MIB`, `STRESS_02_CUMULATIVE_NESTED_OVERFLOW`, `STRESS_03_REF_ARRAY_OVERFLOW`, `STRESS_04_FUTURE_2X_GROWTH_VIOLATION`) were cleanly rejected by the hard `16,777,216`-byte BSON / growth-projection gate and replaced with `REFERENCE`.

## 4. Ablation D — Differential Correctness Gate (`N4`, Phase 7 Audit)

- **`26 / 26` (`100.0%`)** adversarial defect fixtures detected.
- **`571`** initial workload mismatches + **`7`** collation probes caught prior to Phase 8 timing across **`8`** documented repairs (plus **`2`** additional semantic fixes caught during Phase 8 admission qualification and logged in **failed_trials.jsonl** (`artifacts/benchmark/failed_trials.jsonl`, generated on full local pipeline run)).

## 5. Sensitivity Sweeps (`read_heavy_fitting`, 4 Datasets)

- **Calibration perturbations (`-20%`, `0%`, `+20%`):** `0` changed decisions across all `4` datasets.
- **Growth factors (`1.5x`, `2.0x`, `3.0x`) & BSON safety margins (`12`, `14`, `16 MiB`):** `0` changed decisions across all `4` datasets (current canonical documents sit well below the hard cap).
- **Weight profiles:** `balanced` (`0` changes), `write_prioritized` (`3` changes), `duplication_sensitive` (`5` changes), `storage_prioritized` (`5` changes), `read_prioritized` (`6` changes).
