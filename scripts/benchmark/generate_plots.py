"""Generate all 20 reproducible Phase 8 publication-quality figures (PNG + SVG) from measured artifacts."""
from __future__ import annotations

import sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "src"))

from schema_mig.benchmark.reporting import STRATEGY_COLORS

ART_BENCH = ROOT / "artifacts" / "benchmark"
PLOTS_DIR = ART_BENCH / "plots"

plt.rcParams.update({
    "font.size": 9.5,
    "axes.titlesize": 10.5,
    "axes.labelsize": 9.5,
    "xtick.labelsize": 8.5,
    "ytick.labelsize": 8.5,
    "legend.fontsize": 8.5,
    "figure.dpi": 150,
})


def _save(fig: plt.Figure, name: str) -> None:
    PLOTS_DIR.mkdir(parents=True, exist_ok=True)
    fig.tight_layout()
    fig.savefig(PLOTS_DIR / f"{name}.png", dpi=150)
    fig.savefig(PLOTS_DIR / f"{name}.svg")
    plt.close(fig)


def main() -> int:
    trials = pd.read_csv(ART_BENCH / "raw_trial_timings.csv")
    lat = pd.read_csv(ART_BENCH / "latency_summary.csv")
    rw = pd.read_csv(ART_BENCH / "read_write_latency_summary.csv")
    tp = pd.read_csv(ART_BENCH / "throughput_summary.csv")
    sp = pd.read_csv(ART_BENCH / "speedup_comparison.csv")
    st = pd.read_csv(ART_BENCH / "storage_measurements.csv")
    stats = pd.read_csv(ART_BENCH / "statistical_comparisons.csv")
    pred_res = pd.read_csv(ART_BENCH / "prediction_residuals.csv")
    ab = pd.read_csv(ART_BENCH / "ablation_results.csv")
    scale = pd.read_csv(ART_BENCH / "scale_comparison.csv")
    mig_sum = pd.read_csv(ART_BENCH / "migration_benchmark_summary.csv")
    mig_stg = pd.read_csv(ART_BENCH / "migration_stage_breakdown.csv")

    datasets = ["northwind", "sakila", "tpch_sf001", "tpch_sf01"]
    strats_ho = ["B1", "B2", "B5", "MYSQL_REF"]

    # 1. Held-out workload latency by dataset and strategy (median wall ms, B4=B2 noted)
    fig, axes = plt.subplots(1, 4, figsize=(13.5, 4.0))
    for ax, ds in zip(axes, datasets, strict=True):
        sub = lat[(lat["dataset"] == ds) & (lat["experiment_group"].isin(["primary_heldout", "mysql_reference_primary"])) & (~lat["reused_equivalent_deployment"].astype(bool))]
        vals = [float(sub[sub["strategy_id"] == s]["p50_ms"].iloc[0]) if not sub[sub["strategy_id"] == s].empty else 0.0 for s in strats_ho]
        labs = ["B1", "B2(=B4)", "B5", "MySQL"]
        ax.bar(labs, vals, color=[STRATEGY_COLORS[s] for s in strats_ho])
        ax.set_title(ds)
        ax.set_ylabel("Median Wall Latency (ms)" if ds == "northwind" else "")
        ax.grid(axis="y", linestyle="--", alpha=0.35)
    fig.suptitle("Held-Out Read-Heavy Workload Latency (n=10 blocks; B4 reused from identical B2)")
    _save(fig, "01_heldout_workload_latency")

    # 2. Held-out workload speedup (B5 vs B1, B2[=B4])
    fig, ax = plt.subplots(figsize=(8.0, 4.2))
    sp_p = sp[(sp["experiment_group"] == "primary_heldout") & (sp["reference_strategy"].isin(["B1", "B2"]))]
    x = np.arange(len(datasets))
    w = 0.35
    for i, rs in enumerate(["B1", "B2"]):
        ys = [float(sp_p[(sp_p["dataset"] == d) & (sp_p["reference_strategy"] == rs)]["latency_speedup"].iloc[0]) for d in datasets]
        ax.bar(x + (i - 0.5) * w, ys, width=w, label=f"B5 vs {rs}" + (" (=B4)" if rs == "B2" else ""), color=STRATEGY_COLORS[rs])
    ax.axhline(1.0, color="#111827", linestyle="--", linewidth=1.0, label="Parity (1.0x)")
    ax.set_xticks(x)
    ax.set_xticklabels(datasets)
    ax.set_ylabel("Speedup Ratio (Baseline / B5)")
    ax.set_title("Held-Out Median Latency Speedup (>1.0x = B5 faster)")
    ax.legend()
    ax.grid(axis="y", linestyle="--", alpha=0.35)
    _save(fig, "02_heldout_speedup")

    # 3. Read vs Write operation latency comparison (primary held-out)
    fig, axes = plt.subplots(1, 2, figsize=(11.0, 4.2))
    for ax, bucket in zip(axes, ["READ", "WRITE"], strict=True):
        sub = rw[(rw["experiment_group"] == "primary_heldout") & (rw["rw_bucket"] == bucket)]
        x = np.arange(len(datasets))
        bw = 0.25
        for i, s in enumerate(["B1", "B2", "B5"]):
            ys = [float(sub[(sub["dataset"] == d) & (sub["strategy_id"] == s)]["p50_ms"].mean()) if not sub[(sub["dataset"] == d) & (sub["strategy_id"] == s)].empty else 0.0 for d in datasets]
            ax.bar(x + (i - 1) * bw, ys, width=bw, label=s + (" (=B4)" if s == "B2" else ""), color=STRATEGY_COLORS[s])
        ax.set_xticks(x)
        ax.set_xticklabels(datasets)
        ax.set_title(f"{bucket} Operation Median Latency (ms)")
        ax.set_ylabel("Median Op Latency (ms)")
        ax.legend()
        ax.grid(axis="y", linestyle="--", alpha=0.35)
    fig.suptitle("Primary Held-Out Read vs. Write Operation Latency (Logical Op incl. Maintenance)")
    _save(fig, "03_read_write_latency")

    # 4. Median and IQR distributions (box/error across 10 blocks per dataset)
    fig, axes = plt.subplots(1, 4, figsize=(13.5, 4.0))
    for ax, ds in zip(axes, datasets, strict=True):
        sub = trials[(trials["dataset"] == ds) & (trials["experiment_group"] == "primary_heldout") & (~trials["reused_equivalent_deployment"].astype(bool))]
        data = [sub[sub["strategy_id"] == s]["workload_wall_ms"].astype(float).tolist() for s in ("B1", "B2", "B5")]
        bp = ax.boxplot(data, labels=["B1", "B2(=B4)", "B5"], patch_artist=True)
        for patch, s in zip(bp["boxes"], ("B1", "B2", "B5"), strict=True):
            patch.set_facecolor(STRATEGY_COLORS[s])
            patch.set_alpha(0.75)
        ax.set_title(ds)
        ax.set_ylabel("Wall Time (ms)" if ds == "northwind" else "")
        ax.grid(axis="y", linestyle="--", alpha=0.35)
    fig.suptitle("Primary Held-Out Trial Distribution (n=10 paired blocks per dataset)")
    _save(fig, "04_median_iqr_distributions")

    # 5. p95 / p99 tail latency with explicit n=10 caveat
    fig, ax = plt.subplots(figsize=(9.5, 4.4))
    sub = lat[(lat["experiment_group"] == "primary_heldout") & (~lat["reused_equivalent_deployment"].astype(bool)) & (lat["strategy_id"].isin(["B1", "B2", "B5"]))]
    labels = [f"{r['dataset']}\n{r['strategy_id']}" for _, r in sub.iterrows()]
    x = np.arange(len(labels))
    ax.bar(x - 0.18, sub["p95_ms"].astype(float), width=0.35, label="p95 (n=10)", color="#0284c7")
    ax.bar(x + 0.18, sub["p99_ms"].astype(float), width=0.35, label="p99 (n=10, unstable tail caveat)", color="#ea580c")
    ax.set_xticks(x)
    ax.set_xticklabels(labels, rotation=30, ha="right")
    ax.set_ylabel("Workload Wall Latency (ms)")
    ax.set_title("Primary Held-Out p95/p99 Workload Tail Latency (n=10: exploratory tail caveat)")
    ax.legend()
    ax.grid(axis="y", linestyle="--", alpha=0.35)
    _save(fig, "05_tail_p95_p99_latency")

    # 6. Throughput comparison (ops/s)
    fig, axes = plt.subplots(1, 4, figsize=(13.5, 4.0))
    for ax, ds in zip(axes, datasets, strict=True):
        sub = tp[(tp["dataset"] == ds) & (tp["experiment_group"].isin(["primary_heldout", "mysql_reference_primary"])) & (~tp["reused_equivalent_deployment"].astype(bool))]
        vals = [float(sub[sub["strategy_id"] == s]["median_ops_per_sec"].iloc[0]) if not sub[sub["strategy_id"] == s].empty else 0.0 for s in strats_ho]
        ax.bar(["B1", "B2(=B4)", "B5", "MySQL"], vals, color=[STRATEGY_COLORS[s] for s in strats_ho])
        ax.set_title(ds)
        ax.set_ylabel("Median Throughput (ops/s)" if ds == "northwind" else "")
        ax.grid(axis="y", linestyle="--", alpha=0.35)
    fig.suptitle("Held-Out Workload Throughput (ops/s, higher is better)")
    _save(fig, "06_throughput_comparison")

    # 7. Latency across fitting workload mixes (secondary)
    fig, axes = plt.subplots(2, 2, figsize=(11.5, 7.5))
    mixes = ["read_heavy_fitting", "balanced_fitting", "write_heavy_fitting", "analytical_fitting"]
    for ax, ds in zip(axes.ravel(), datasets, strict=True):
        sub = lat[(lat["dataset"] == ds) & (lat["experiment_group"] == "secondary_fitting") & (~lat["reused_equivalent_deployment"].astype(bool))]
        x = np.arange(len(mixes))
        bw = 0.25
        for i, s in enumerate(["B1", "B2", "B5"]):
            ys = [float(sub[(sub["workload_id"] == f"{ds}_{m}") & (sub["strategy_id"] == s)]["p50_ms"].iloc[0]) if not sub[(sub["workload_id"] == f"{ds}_{m}") & (sub["strategy_id"] == s)].empty else 0.0 for m in mixes]
            ax.bar(x + (i - 1) * bw, ys, width=bw, label=s + (" (=B4)" if s == "B2" else ""), color=STRATEGY_COLORS[s])
        ax.set_xticks(x)
        ax.set_xticklabels(["Read-Heavy", "Balanced", "Write-Heavy", "Analytical"])
        ax.set_title(f"{ds} (secondary, n=5)")
        ax.set_ylabel("Median Wall Latency (ms)")
        ax.legend()
        ax.grid(axis="y", linestyle="--", alpha=0.35)
    fig.suptitle("Fitting-Workload Latency Across Mixes (Secondary Exploratory)")
    _save(fig, "07_workload_mix_latency")

    # 8-10. Logical BSON, Physical WiredTiger, and Index Storage
    st_p = st[(st["strategy_id"].isin(["B1", "B2"])) | (st["logical_id"].str.endswith("B5_read_heavy_fitting"))].copy()
    for fname, col, title, ylab in [
        ("08_logical_bson_storage", "exact_logical_bson_bytes", "Exact Logical BSON Size (MiB, uncompressed)", "MiB"),
        ("09_wiredtiger_physical_storage", "wiredtiger_storage_size_bytes", "Physical WiredTiger Collection Storage (MiB)", "MiB"),
        ("10_index_storage", "total_index_size_bytes", "Total MongoDB Index Storage (MiB)", "MiB"),
    ]:
        fig, axes = plt.subplots(1, 4, figsize=(13.5, 4.0))
        for ax, ds in zip(axes, datasets, strict=True):
            sub = st_p[st_p["dataset"] == ds]
            vals = [float(sub[sub["strategy_id"] == s][col].iloc[0]) / (1024**2) for s in ("B1", "B2", "B5")]
            ax.bar(["B1", "B2(=B4)", "B5"], vals, color=[STRATEGY_COLORS[s] for s in ("B1", "B2", "B5")])
            ax.set_title(ds)
            ax.set_ylabel(ylab if ds == "northwind" else "")
            ax.grid(axis="y", linestyle="--", alpha=0.35)
        fig.suptitle(title)
        _save(fig, fname)

    # 11. Migration-time comparison (mean +/- min/max across n=3 reps)
    fig, axes = plt.subplots(1, 4, figsize=(13.5, 4.0))
    for ax, ds in zip(axes, datasets, strict=True):
        sub = mig_sum[mig_sum["dataset"] == ds].sort_values("physical_target_id")
        labs = ["B1" if "b1" in p else ("B2(=B4)" if "b24" in p or "_b2_" in p else "B5") for p in sub["physical_target_id"]]
        means = sub["mean_total_s"].astype(float).values
        err_lo = means - sub["min_total_s"].astype(float).values
        err_hi = sub["max_total_s"].astype(float).values - means
        cols = [STRATEGY_COLORS["B1"] if "B1" in l else (STRATEGY_COLORS["B2"] if "B2" in l else STRATEGY_COLORS["B5"]) for l in labs]
        ax.bar(labs, means, yerr=[err_lo, err_hi], capsize=4, color=cols)
        ax.set_title(ds)
        ax.set_ylabel("End-to-End Time (s)" if ds == "northwind" else "")
        ax.grid(axis="y", linestyle="--", alpha=0.35)
    fig.suptitle("Repeated Fresh Staged Migration Time (mean & min–max, n=3 reps)")
    _save(fig, "11_migration_time_comparison")

    # 12. Migration stage-time breakdown
    fig, ax = plt.subplots(figsize=(10.5, 4.8))
    ms_avg = mig_stg.groupby(["dataset", "physical_target_id"], as_index=False).mean(numeric_only=True)
    labs = [f"{r['dataset']}\n{'B1' if 'b1' in r['physical_target_id'] else ('B24' if 'b24' in r['physical_target_id'] or '_b2_' in r['physical_target_id'] else 'B5')}" for _, r in ms_avg.iterrows()]
    stages = [
        ("source_extraction_and_transform_s", "Extract+Transform", "#2563eb"),
        ("bson_encoding_and_spool_write_s", "BSON+Spool Write", "#7c3aed"),
        ("spool_read_and_validation_s", "Spool Read", "#0891b2"),
        ("bulk_insertion_s", "Bulk Insert", "#059669"),
        ("index_creation_s", "Index Build", "#d97706"),
        ("post_migration_verification_s", "Integrity Verify", "#dc2626"),
    ]
    bottom = np.zeros(len(ms_avg))
    for col, lbl, clr in stages:
        vals = ms_avg[col].astype(float).values
        ax.bar(labs, vals, bottom=bottom, label=lbl, color=clr)
        bottom += vals
    ax.set_ylabel("Mean Stage Duration (s, n=3)")
    ax.set_title("Staged Migration Time Breakdown (Fresh Repetitions)")
    ax.tick_params(axis="x", rotation=30)
    ax.legend(ncol=3)
    ax.grid(axis="y", linestyle="--", alpha=0.35)
    _save(fig, "12_migration_stage_breakdown")

    # 13. Bootstrap 95% CIs for paired held-out speedup
    p_st = stats[stats["comparison_family"].str.startswith("primary_heldout_")]
    fig, ax = plt.subplots(figsize=(8.8, 4.5))
    y = np.arange(len(p_st))
    ylabs = [f"{r['dataset']} | B5 vs {r['reference_strategy']}" for _, r in p_st.iterrows()]
    meds = p_st["median_paired_speedup"].astype(float).values
    elo = meds - p_st["ci_95_speedup_low"].astype(float).values
    ehi = p_st["ci_95_speedup_high"].astype(float).values - meds
    ax.errorbar(meds, y, xerr=[elo, ehi], fmt="o", color="#059669", ecolor="#0f172a", capsize=5)
    ax.axvline(1.0, color="#dc2626", linestyle="--", label="Parity (1.0x)")
    ax.set_yticks(y)
    ax.set_yticklabels(ylabs)
    ax.set_xlabel("Paired Median Speedup & 95% Bootstrap CI (10,000 resamples)")
    ax.set_title("Primary Held-Out Paired Speedup Confidence Intervals")
    ax.legend()
    ax.grid(axis="x", linestyle="--", alpha=0.35)
    _save(fig, "13_paired_speedup_cis")

    # 14. Predicted proxy vs measured latency (rank behavior)
    fig, ax = plt.subplots(figsize=(7.5, 4.8))
    for s in ("B1", "B2", "B5"):
        sub = pred_res[pred_res["strategy_id"] == s]
        ax.scatter(sub["pred_proxy_rw_ms"], sub["obs_median_wall_ms"], label=s, color=STRATEGY_COLORS[s], s=55, alpha=0.85)
    ax.set_xlabel("Frozen Phase 5 Proxy R+W (ms, synthetic calibration)")
    ax.set_ylabel("Observed Phase 8 Median Wall Time (ms)")
    ax.set_title("Predicted Proxy Cost vs. Measured Workload Latency (Secondary)")
    ax.legend()
    ax.grid(linestyle="--", alpha=0.35)
    _save(fig, "14_predicted_vs_measured")

    # 15. Storage prediction residuals (matching byte units!)
    fig, ax = plt.subplots(figsize=(8.8, 4.2))
    labs = [f"{r['dataset']}\n{r['strategy_id']}" for _, r in pred_res[pred_res["workload_tag"] == "read_heavy_fitting"].iterrows()]
    vals = [float(r["storage_rel_err"]) * 100.0 for _, r in pred_res[pred_res["workload_tag"] == "read_heavy_fitting"].iterrows()]
    ax.bar(labs, vals, color="#0284c7")
    ax.axhline(0.0, color="#111827", linewidth=1.0)
    ax.set_ylabel("Storage Relative Error (%)")
    ax.set_title("Phase 5 Analytical Storage Estimate vs. Exact BSON Size (read_heavy_fitting)")
    ax.tick_params(axis="x", rotation=30)
    ax.grid(axis="y", linestyle="--", alpha=0.35)
    _save(fig, "15_storage_prediction_residuals")

    # 16. Ablation B decision changes count by variant
    ab_b = ab[ab["ablation_group"] == "B_OBJECTIVE_COMPONENT"]
    grp_b = ab_b.groupby("variant", as_index=False)["changed_vs_frozen_b5"].sum()
    fig, ax = plt.subplots(figsize=(8.0, 4.0))
    ax.bar(grp_b["variant"], grp_b["changed_vs_frozen_b5"], color="#7c3aed")
    ax.set_ylabel("Total Changed Relationship Decisions (across 16 contexts)")
    ax.set_title("Ablation B: Objective-Component Sensitivity (Proxy Decision Level)")
    ax.grid(axis="y", linestyle="--", alpha=0.35)
    _save(fig, "16_ablation_comparison")

    # 17. TPC-H scale comparison (per-op normalized ms & storage)
    fig, axes = plt.subplots(1, 2, figsize=(10.5, 4.2))
    for s in ("B1", "B2", "B5"):
        sub = scale[scale["strategy_id"] == s].sort_values("scale_factor")
        axes[0].plot(sub["scale_factor"].astype(str), sub["heldout_per_op_mean_ms"], marker="o", label=s, color=STRATEGY_COLORS[s])
        axes[1].plot(sub["scale_factor"].astype(str), sub["exact_logical_bson_bytes"] / (1024**2), marker="o", label=s, color=STRATEGY_COLORS[s])
    axes[0].set_title("Per-Operation Held-Out Time (SF 0.01 -> 0.1)")
    axes[0].set_ylabel("Mean ms / op")
    axes[0].set_xlabel("TPC-H Scale Factor")
    axes[0].legend()
    axes[0].grid(linestyle="--", alpha=0.35)
    axes[1].set_title("Exact Logical BSON Size (SF 0.01 -> 0.1)")
    axes[1].set_ylabel("MiB")
    axes[1].set_xlabel("TPC-H Scale Factor")
    axes[1].legend()
    axes[1].grid(linestyle="--", alpha=0.35)
    fig.suptitle("TPC-H-Derived Scale Comparison (2 scale factors; non-asymptotic)")
    _save(fig, "17_tpch_scale_comparison")

    # 18. BSON current & projected feasibility summary (Ablation C stress vs 16 MiB cap)
    ab_c = ab[ab["ablation_group"] == "C_BSON_GROWTH_CONSTRAINT"]
    fig, ax = plt.subplots(figsize=(8.6, 4.2))
    ax.bar(ab_c["variant"], ab_c["proxy_storage_bytes"].astype(float) / (1024**2), color="#dc2626")
    ax.axhline(16.0, color="#111827", linestyle="--", linewidth=1.2, label="MongoDB 16 MiB Hard Limit")
    ax.set_ylabel("Document BSON Size (MiB)")
    ax.set_title("Ablation C: Synthetic Stress Fixtures vs. 16 MiB Hard BSON Gate")
    ax.tick_params(axis="x", rotation=20)
    ax.legend()
    ax.grid(axis="y", linestyle="--", alpha=0.35)
    _save(fig, "18_bson_feasibility_stress")

    # 19. Latency-storage trade-off (primary held-out)
    fig, axes = plt.subplots(2, 2, figsize=(10.5, 7.2))
    for ax, ds in zip(axes.ravel(), datasets, strict=True):
        l_sub = lat[(lat["dataset"] == ds) & (lat["experiment_group"] == "primary_heldout") & (~lat["reused_equivalent_deployment"].astype(bool))]
        for s in ("B1", "B2", "B5"):
            lv = float(l_sub[l_sub["strategy_id"] == s]["p50_ms"].iloc[0])
            st_row = st_p[(st_p["dataset"] == ds) & (st_p["strategy_id"] == s)]
            sv = float(st_row["wiredtiger_storage_size_bytes"].iloc[0]) / (1024**2)
            ax.scatter([sv], [lv], s=110, color=STRATEGY_COLORS[s], label=s + (" (=B4)" if s == "B2" else ""))
            ax.annotate(s, (sv, lv), textcoords="offset points", xytext=(6, 4))
        ax.set_title(ds)
        ax.set_xlabel("WiredTiger Storage (MiB)")
        ax.set_ylabel("Median Wall Latency (ms)")
        ax.grid(linestyle="--", alpha=0.35)
    fig.suptitle("Held-Out Latency vs. Physical Storage Trade-Off (lower-left is better)")
    _save(fig, "19_latency_storage_tradeoff")

    # 20. Overall normalized strategy trade-off summary (separate metrics, no artificial composite score!)
    fig, axes = plt.subplots(1, 3, figsize=(12.5, 4.0))
    b_tpch = lat[(lat["dataset"] == "tpch_sf01") & (lat["experiment_group"] == "primary_heldout") & (~lat["reused_equivalent_deployment"].astype(bool))]
    s_tpch = st_p[st_p["dataset"] == "tpch_sf01"]
    m_tpch = mig_sum[mig_sum["dataset"] == "tpch_sf01"].sort_values("physical_target_id")
    axes[0].bar(["B1", "B2(=B4)", "B5"], [float(b_tpch[b_tpch["strategy_id"] == s]["p50_ms"].iloc[0]) for s in ("B1", "B2", "B5")], color=[STRATEGY_COLORS[s] for s in ("B1", "B2", "B5")])
    axes[0].set_title("tpch_sf01 Held-Out Latency (ms)")
    axes[1].bar(["B1", "B2(=B4)", "B5"], [float(s_tpch[s_tpch["strategy_id"] == s]["wiredtiger_storage_size_bytes"].iloc[0]) / (1024**2) for s in ("B1", "B2", "B5")], color=[STRATEGY_COLORS[s] for s in ("B1", "B2", "B5")])
    axes[1].set_title("tpch_sf01 WiredTiger (MiB)")
    m_vals = [
        float(m_tpch[m_tpch["physical_target_id"].str.contains("b1")]["mean_total_s"].iloc[0]),
        float(m_tpch[m_tpch["physical_target_id"].str.contains("b24")]["mean_total_s"].iloc[0]),
        float(m_tpch[m_tpch["physical_target_id"].str.contains("b5")]["mean_total_s"].iloc[0]),
    ]
    axes[2].bar(["B1", "B2(=B4)", "B5"], m_vals, color=[STRATEGY_COLORS[s] for s in ("B1", "B2", "B5")])
    axes[2].set_title("tpch_sf01 Mean Migration (s, n=3)")
    for ax in axes:
        ax.grid(axis="y", linestyle="--", alpha=0.35)
    fig.suptitle("Overall Trade-Off Summary — tpch_sf01 (separate metrics; B3=INFEASIBLE)")
    _save(fig, "20_overall_tradeoff_summary")

    pngs = list(PLOTS_DIR.glob("*.png"))
    svgs = list(PLOTS_DIR.glob("*.svg"))
    print(f"PLOTS_GENERATED: png={len(pngs)} svg={len(svgs)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
