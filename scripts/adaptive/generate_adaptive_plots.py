"""Generate the 6 essential Phase 9 adaptive figures (PNG + SVG) under artifacts/adaptive/plots/."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

ART_ADAPT = ROOT / "artifacts" / "adaptive"
PLOTS_DIR = ART_ADAPT / "plots"

plt.rcParams.update({
    "font.size": 9.5,
    "axes.titlesize": 10.5,
    "axes.labelsize": 9.5,
    "figure.dpi": 150,
})


def _save(fig: plt.Figure, name: str) -> None:
    PLOTS_DIR.mkdir(parents=True, exist_ok=True)
    fig.tight_layout()
    fig.savefig(PLOTS_DIR / f"{name}.png", dpi=150)
    fig.savefig(PLOTS_DIR / f"{name}.svg")
    plt.close(fig)


def main() -> int:
    sp = json.loads((ART_ADAPT / "spark_window_profiles.json").read_text(encoding="utf-8"))
    dr = json.loads((ART_ADAPT / "drift_detection_results.json").read_text(encoding="utf-8"))
    pr = json.loads((ART_ADAPT / "empirical_probe_timings.json").read_text(encoding="utf-8"))
    tr = json.loads((ART_ADAPT / "schema_transition_timings.json").read_text(encoding="utf-8"))
    be = json.loads((ART_ADAPT / "breakeven_results.json").read_text(encoding="utf-8"))
    sva = json.loads((ART_ADAPT / "static_vs_adaptive_results.json").read_text(encoding="utf-8"))
    ab = pd.read_csv(ART_ADAPT / "decision_ablation_results.csv")

    # 1. Live Northwind workload drift and read/write-ratio changes
    wps = sp["window_profiles"]
    xs = [w["window_index"] for w in wps]
    r_ratios = [w["read_ratio"] * 100.0 for w in wps]
    w_ratios = [(1.0 - w["read_ratio"]) * 100.0 for w in wps]
    fig, ax = plt.subplots(figsize=(7.6, 4.0))
    ax.bar(xs, r_ratios, label="Read %", color="#2563eb")
    ax.bar(xs, w_ratios, bottom=r_ratios, label="Write %", color="#ea580c")
    ax.axvline(1.5, color="#111827", linestyle="--", label="True Drift Boundary (W1 -> W2)")
    ax.set_xticks(xs)
    ax.set_xticklabels([f"W{i}\n({w['true_regime']})" for i, w in enumerate(wps)])
    ax.set_ylabel("Operation Mix (%)")
    ax.set_title("1. Live Northwind Drift Episode: Read/Write Mix Across Spark Windows (n=40 ops/win)")
    ax.legend(loc="lower right")
    _save(fig, "01_workload_drift_rw_mix")

    # 2. Divergence and detection thresholds across live windows
    sigs = dr["live_northwind_signals"]
    jsd_t = [s["jsd_template"] for s in sigs]
    jsd_r = [s["jsd_relationship"] for s in sigs]
    rw_d = [s["abs_rw_delta"] for s in sigs]
    thr = dr["frozen_detector_config"]
    fig, ax = plt.subplots(figsize=(7.6, 4.0))
    ax.plot(xs, jsd_t, marker="o", label="Template JSD", color="#2563eb")
    ax.plot(xs, rw_d, marker="s", label="|Delta Read Ratio|", color="#059669")
    ax.plot(xs, jsd_r, marker="^", label="Relationship JSD", color="#7c3aed")
    ax.axhline(thr["jsd_template_threshold"], color="#2563eb", linestyle=":", label=f"JSD Thr ({thr['jsd_template_threshold']})")
    ax.axhline(thr["rw_ratio_delta_threshold"], color="#059669", linestyle=":", label=f"R/W Thr ({thr['rw_ratio_delta_threshold']})")
    for s in sigs:
        if s["drift_confirmed"]:
            ax.scatter([s["window_index"]], [s["jsd_template"]], s=140, facecolors="none", edgecolors="#dc2626", linewidths=2, label="Confirmed Drift (k=2)")
    ax.set_xticks(xs)
    ax.set_xticklabels([f"W{i}" for i in xs])
    ax.set_ylabel("Divergence / Delta Magnitude")
    ax.set_title("2. Causal Drift Signals & Frozen Dev-Calibrated Thresholds (Live Episode)")
    ax.legend(ncol=2, fontsize=8)
    ax.grid(linestyle="--", alpha=0.35)
    _save(fig, "02_divergence_and_thresholds")

    # 3. Detection accuracy across threshold & persistence sensitivity
    sens = pd.DataFrame(dr["threshold_sensitivity_check"])
    fig, ax = plt.subplots(figsize=(7.8, 4.0))
    for scale, clr in (("-20%", "#0891b2"), ("frozen", "#059669"), ("+20%", "#7c3aed")):
        sub = sens[sens["threshold_scale"] == scale]
        ax.plot(sub["persistence_windows"], sub["f1_score"], marker="o", label=f"Thresholds {scale}", color=clr)
    ax.set_xticks([1, 2, 3])
    ax.set_ylim(0.0, 1.08)
    ax.set_xlabel("Persistence Confirmation Windows (k)")
    ax.set_ylabel("Test F1-Score (6 Drift Regimes)")
    ax.set_title("3. Drift Detection F1 Across Sensitivity Grid (Unseen Test Scenarios)")
    ax.legend()
    ax.grid(linestyle="--", alpha=0.35)
    _save(fig, "03_detection_accuracy")

    # 4. Candidate empirical probe timings (n=3 paired bounded probes)
    pbs = pr["probes"]
    idx = np.arange(len(pbs))
    w = 0.35
    fig, ax = plt.subplots(figsize=(7.4, 4.0))
    ax.bar(idx - w / 2, [p["current_wall_ms"] for p in pbs], width=w, label=f"Current ({pbs[0]['current_logical_id']})", color="#2563eb")
    ax.bar(idx + w / 2, [p["candidate_wall_ms"] for p in pbs], width=w, label=f"Candidate ({pbs[0]['candidate_id']})", color="#059669")
    ax.set_xticks(idx)
    ax.set_xticklabels([p["block_id"] for p in pbs])
    ax.set_ylabel("Probe Window Latency (ms, 40 ops)")
    ax.set_title("4. Empirical Paired Probes: Current vs. Adaptive Candidate (n=3, descriptive only)")
    ax.legend()
    ax.grid(axis="y", linestyle="--", alpha=0.35)
    _save(fig, "04_candidate_probe_comparison")

    # 5. Migration cost breakdown & Net Benefit horizon curve
    cwt = tr["committed_writes_transition"]
    fig, axes = plt.subplots(1, 2, figsize=(11.0, 4.2))
    stages = ["Recon", "Transform", "Load+Val", "Index", "Verify", "Cutover"]
    svals = [cwt["reconstruction_s"], cwt["transformation_s"], cwt["target_load_s"], cwt["index_creation_s"], cwt["verification_s"], cwt["cutover_s"]]
    axes[0].bar(stages, svals, color="#0284c7")
    axes[0].set_ylabel("Seconds")
    axes[0].set_title(f"Committed-Writes Transition Stages (Total={cwt['total_transition_s']:.2f}s)")
    axes[0].grid(axis="y", linestyle="--", alpha=0.35)

    hs = [int(h) for h in be["net_benefit_nominal_by_horizon_ms"]]
    nb_nom = [be["net_benefit_nominal_by_horizon_ms"][str(h)] / 1000.0 for h in hs]
    nb_con = [be["net_benefit_conservative_by_horizon_ms"][str(h)] / 1000.0 for h in hs]
    axes[1].plot(hs, nb_nom, marker="o", label="Nominal Net Benefit (s)", color="#059669")
    axes[1].plot(hs, nb_con, marker="s", label="Conservative Net Benefit (s)", color="#dc2626")
    axes[1].axhline(0.0, color="#111827", linestyle="--", label="Break-Even Line (0)")
    axes[1].axvline(be["planning_horizon_windows"], color="#7c3aed", linestyle=":", label=f"Default Horizon H={be['planning_horizon_windows']}")
    axes[1].set_xlabel("Future Horizon (Windows)")
    axes[1].set_ylabel("Net Time Benefit (s)")
    axes[1].set_title(f"5. Break-Even Decision: {be['decision']}")
    axes[1].legend(fontsize=8)
    axes[1].grid(linestyle="--", alpha=0.35)
    _save(fig, "05_migration_and_breakeven")

    # 6. Static vs Adaptive live end-to-end + policy ablation
    fig, axes = plt.subplots(1, 2, figsize=(11.2, 4.2))
    w_ix = [s["window_index"] for s in sva["static_steps"]]
    axes[0].plot(w_ix, [s["measured_window_wall_ms"] for s in sva["static_steps"]], marker="o", label=f"Static (sw={0})", color="#2563eb")
    axes[0].plot(w_ix, [s["measured_window_wall_ms"] + s["step_overhead_ms"] for s in sva["adaptive_steps"]], marker="s", label=f"Adaptive incl. overhead (sw={sva['switches_executed']})", color="#059669")
    axes[0].set_xticks(w_ix)
    axes[0].set_xticklabels([f"W{i}" for i in w_ix])
    axes[0].set_ylabel("Window Latency + Step Overhead (ms)")
    axes[0].set_title("Live Northwind Episode: Static vs. Full Adaptive")
    axes[0].legend()
    axes[0].grid(linestyle="--", alpha=0.35)

    ab_sum = ab.groupby("policy", as_index=False)[["accepted_transitions", "potential_unnecessary_switches"]].sum()
    x_ab = np.arange(len(ab_sum))
    axes[1].bar(x_ab - 0.18, ab_sum["accepted_transitions"], width=0.35, label="Accepted Switches", color="#0284c7")
    axes[1].bar(x_ab + 0.18, ab_sum["potential_unnecessary_switches"], width=0.35, label="Unnecessary Switches", color="#dc2626")
    axes[1].set_xticks(x_ab)
    axes[1].set_xticklabels(ab_sum["policy"], rotation=15, ha="right")
    axes[1].set_ylabel("Count Across 6 Test Episodes")
    axes[1].set_title("6. Decision-Level Policy Ablation")
    axes[1].legend()
    axes[1].grid(axis="y", linestyle="--", alpha=0.35)
    _save(fig, "06_static_vs_adaptive_and_ablation")

    pngs = list(PLOTS_DIR.glob("*.png"))
    svgs = list(PLOTS_DIR.glob("*.svg"))
    print(f"ADAPTIVE_PLOTS_GENERATED: png={len(pngs)} svg={len(svgs)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
