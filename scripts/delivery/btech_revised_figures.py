"""Generate human-designed flat vector architecture diagrams and unified-palette charts."""
from __future__ import annotations

import math
from typing import Any

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from matplotlib import patches

from scripts.delivery.loader import ROOT, load_all_verified_facts

OUT_DIR = ROOT / "final_delivery" / "figures_revised"

# Restrained 4-color academic palette (+ neutral card fills/borders)
NAVY = "#1E3A5F"       # Primary / B1
TEAL = "#0F766E"       # Secondary / Verification / B4
SLATE = "#475569"      # Neutral text / B2
DARK = "#0F172A"       # Headings / Borders
AMBER = "#D97706"      # Accent / Proposed B5
CARD_BG = "#F8FAFC"
CARD_EDGE = "#CBD5E1"
SOFT_NAVY = "#EFF6FF"
SOFT_TEAL = "#F0FDFA"
SOFT_AMBER = "#FFFBEB"

plt.rcParams.update({
    "font.family": "serif",
    "font.serif": ["Times New Roman", "Cambria", "DejaVu Serif"],
    "axes.edgecolor": "#CBD5E1",
    "axes.linewidth": 0.8,
    "axes.grid": True,
    "axes.axisbelow": True,
    "grid.color": "#E2E8F0",
    "grid.linestyle": "--",
    "grid.linewidth": 0.6,
    "figure.facecolor": "white",
    "axes.facecolor": "white",
})


def _draw_card(
    ax: plt.Axes,
    cx: float,
    cy: float,
    w: float,
    h: float,
    title: str,
    subtitle: str = "",
    *,
    fill: str = CARD_BG,
    edge: str = NAVY,
    title_color: str = DARK,
    lw: float = 1.4,
    radius: float = 0.015,
    title_size: float = 10.0,
    sub_size: float = 8.4,
    icon: str | None = None,
) -> None:
    box = patches.FancyBboxPatch(
        (cx - w / 2, cy - h / 2),
        w,
        h,
        boxstyle=f"round,pad=0.0,rounding_size={radius}",
        facecolor=fill,
        edgecolor=edge,
        linewidth=lw,
        zorder=2,
    )
    ax.add_patch(box)

    if icon:
        _draw_icon(ax, cx - w / 2 + 0.024, cy, icon, color=edge)
        tx = cx + 0.012
    else:
        tx = cx

    if subtitle:
        ax.text(tx, cy + h * 0.14, title, ha="center", va="center", fontsize=title_size, fontweight="bold", color=title_color, zorder=3)
        ax.text(tx, cy - h * 0.20, subtitle, ha="center", va="center", fontsize=sub_size, color=SLATE, zorder=3)
    else:
        ax.text(tx, cy, title, ha="center", va="center", fontsize=title_size, fontweight="bold", color=title_color, zorder=3)


def _draw_icon(ax: plt.Axes, x: float, y: float, kind: str, color: str = NAVY) -> None:
    if kind == "db":
        # Minimalist database cylinder
        ell_top = patches.Ellipse((x, y + 0.014), 0.024, 0.008, facecolor="white", edgecolor=color, lw=1.1, zorder=4)
        rect = patches.Rectangle((x - 0.012, y - 0.014), 0.024, 0.028, facecolor="white", edgecolor=color, lw=1.1, zorder=3)
        ell_bot = patches.Arc((x, y - 0.014), 0.024, 0.008, theta1=180, theta2=360, edgecolor=color, lw=1.1, zorder=4)
        ax.add_patch(rect)
        ax.add_patch(ell_top)
        ax.add_patch(ell_bot)
    elif kind == "doc":
        r = patches.Rectangle((x - 0.010, y - 0.013), 0.020, 0.026, facecolor="white", edgecolor=color, lw=1.1, zorder=4)
        ax.add_patch(r)
        ax.plot([x - 0.006, x + 0.006], [y + 0.005, y + 0.005], color=color, lw=0.9, zorder=5)
        ax.plot([x - 0.006, x + 0.006], [y - 0.001, y - 0.001], color=color, lw=0.9, zorder=5)
        ax.plot([x - 0.006, x + 0.003], [y - 0.007, y - 0.007], color=color, lw=0.9, zorder=5)
    elif kind == "gear":
        c1 = patches.Circle((x, y), 0.011, facecolor="white", edgecolor=color, lw=1.2, zorder=4)
        c2 = patches.Circle((x, y), 0.004, facecolor=color, edgecolor=color, lw=0.8, zorder=5)
        ax.add_patch(c1)
        ax.add_patch(c2)
    elif kind == "search":
        c = patches.Circle((x - 0.002, y + 0.003), 0.009, facecolor="white", edgecolor=color, lw=1.2, zorder=4)
        ax.add_patch(c)
        ax.plot([x + 0.004, x + 0.011], [y - 0.003, y - 0.011], color=color, lw=1.4, zorder=4)
    elif kind == "chart":
        ax.plot([x - 0.011, x - 0.011, x + 0.012], [y + 0.012, y - 0.011, y - 0.011], color=color, lw=1.1, zorder=4)
        ax.bar([x - 0.006, x, x + 0.006], [0.009, 0.016, 0.012], width=0.004, bottom=y - 0.011, color=color, zorder=4)


def _arrow(ax: plt.Axes, x1: float, y1: float, x2: float, y2: float, color: str = SLATE, rad: float = 0.0) -> None:
    style = f"arc3,rad={rad}" if rad != 0.0 else "arc3,rad=0"
    ax.annotate(
        "",
        xy=(x2, y2),
        xytext=(x1, y1),
        arrowprops={"arrowstyle": "-|>,head_width=0.35,head_length=0.55", "color": color, "lw": 1.35, "connectionstyle": style},
        zorder=1,
    )


def _save_fig(fig: plt.Figure, name: str) -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    fig.savefig(OUT_DIR / f"{name}.png", dpi=300, bbox_inches="tight", pad_inches=0.08)
    plt.close(fig)


def render_architecture_diagrams() -> None:
    # Figure 6: Overall System Architecture (Section 16)
    fig, ax = plt.subplots(figsize=(8.2, 8.8))
    ax.set_xlim(0, 1)
    ax.set_ylim(0, 1)
    ax.axis("off")

    ax.text(0.5, 0.975, "Workload-Driven Embed/Reference Schema Design Architecture", ha="center", va="center", fontsize=12.5, fontweight="bold", color=DARK)

    _draw_card(ax, 0.5, 0.91, 0.44, 0.068, "MySQL 8.4 Source", "Relational Schema + Query Logs", fill=SOFT_NAVY, edge=NAVY, icon="db")
    _arrow(ax, 0.5, 0.876, 0.5, 0.844, NAVY)

    _draw_card(ax, 0.5, 0.81, 0.44, 0.068, "Schema & Data Catalog", "Tables, PK/FK Graph, Fan-Out Stats", fill=CARD_BG, edge=NAVY)
    _arrow(ax, 0.5, 0.776, 0.5, 0.744, NAVY)

    _draw_card(ax, 0.5, 0.71, 0.44, 0.068, "Apache Spark Workload Mining", "SQLGlot AST + Template Fingerprinting", fill=SOFT_NAVY, edge=NAVY, icon="chart")
    _arrow(ax, 0.5, 0.676, 0.5, 0.644, NAVY)

    _draw_card(ax, 0.5, 0.61, 0.44, 0.068, "Relationship & Workload Profiles", "Read/Write Mix, Joins, Selectivity", fill=CARD_BG, edge=NAVY)
    _arrow(ax, 0.5, 0.576, 0.5, 0.544, NAVY)

    _draw_card(ax, 0.5, 0.505, 0.64, 0.074, "Schema Optimization Engine", "B1 (TMSDRDND)  |  B2  |  B3  |  B4  |  B5 (Beam Search)", fill=SOFT_AMBER, edge=AMBER, icon="gear")
    _arrow(ax, 0.36, 0.468, 0.27, 0.436, AMBER)
    _arrow(ax, 0.64, 0.468, 0.73, 0.436, AMBER)

    _draw_card(ax, 0.27, 0.398, 0.36, 0.072, "BSON + Growth Feasibility", "16 MiB Ceiling & 2.0x Growth Gate", fill=SOFT_TEAL, edge=TEAL)
    _draw_card(ax, 0.73, 0.398, 0.36, 0.072, "Cost / Workload Evaluation", "NNLS-Calibrated R / W / D / S", fill=CARD_BG, edge=SLATE)
    _arrow(ax, 0.27, 0.362, 0.38, 0.328, TEAL)
    _arrow(ax, 0.73, 0.362, 0.62, 0.328, SLATE)

    _draw_card(ax, 0.5, 0.292, 0.46, 0.068, "Migration Engine (MySQL -> MongoDB)", "BSON Spool Staging & Bulk Load", fill=CARD_BG, edge=NAVY, icon="doc")
    _arrow(ax, 0.5, 0.258, 0.5, 0.228, NAVY)

    _draw_card(ax, 0.5, 0.194, 0.46, 0.066, "MongoDB 8.0 Deployment", "Collections, Indexes & $jsonSchema", fill=SOFT_TEAL, edge=TEAL, icon="db")
    _arrow(ax, 0.5, 0.161, 0.5, 0.131, TEAL)

    _draw_card(ax, 0.5, 0.097, 0.46, 0.066, "Differential SQL / MQL Verification", "Hand-Written MQL Equivalence Gate", fill=SOFT_TEAL, edge=TEAL, icon="search")
    _arrow(ax, 0.5, 0.064, 0.5, 0.044, TEAL)

    _draw_card(ax, 0.5, 0.022, 0.60, 0.044, "Benchmarking + Drift Detection + Adaptive Re-Decision", "", fill=SOFT_NAVY, edge=NAVY, title_size=9.4)
    _save_fig(fig, "fig06_overall_architecture")

    # Figure 7: Workload Mining Pipeline (Left-to-Right)
    fig, ax = plt.subplots(figsize=(10.5, 3.0))
    ax.set_xlim(0, 1)
    ax.set_ylim(0, 1)
    ax.axis("off")
    ax.text(0.5, 0.88, "Apache Spark SQL Log-Mining and Calibration Pipeline", ha="center", va="center", fontsize=12, fontweight="bold", color=DARK)

    stages_7 = [
        ("MySQL\ngeneral_log", SOFT_NAVY, NAVY),
        ("Log Filter &\nRedaction", CARD_BG, SLATE),
        ("SQLGlot AST\nParser", CARD_BG, NAVY),
        ("Template\nCanonicalizer", CARD_BG, NAVY),
        ("Spark 3.5.8\nAggregation", SOFT_NAVY, NAVY),
        ("Relationship\nProfiles", SOFT_TEAL, TEAL),
        ("NNLS Cost\nCalibration", SOFT_AMBER, AMBER),
    ]
    xs = np.linspace(0.08, 0.92, len(stages_7))
    for i, (lbl, fl, ed) in enumerate(stages_7):
        _draw_card(ax, xs[i], 0.46, 0.115, 0.42, lbl, "", fill=fl, edge=ed, title_size=8.6)
        if i < len(stages_7) - 1:
            _arrow(ax, xs[i] + 0.059, 0.46, xs[i + 1] - 0.059, 0.46, SLATE)
    _save_fig(fig, "fig07_workload_mining")

    # Figure 8: Optimization & BSON Feasibility Pipeline
    fig, ax = plt.subplots(figsize=(8.0, 5.8))
    ax.set_xlim(0, 1)
    ax.set_ylim(0, 1)
    ax.axis("off")
    ax.text(0.5, 0.95, "Multi-Objective Schema Optimization and Feasibility Workflow", ha="center", va="center", fontsize=12, fontweight="bold", color=DARK)

    _draw_card(ax, 0.20, 0.81, 0.25, 0.11, "Workload Profile", "Mined R/W & Freqs", fill=SOFT_NAVY, edge=NAVY)
    _draw_card(ax, 0.50, 0.81, 0.25, 0.11, "Schema Graph", "PK/FK & Cycles", fill=CARD_BG, edge=NAVY)
    _draw_card(ax, 0.80, 0.81, 0.25, 0.11, "Cost Model", "NNLS Rates & Weights", fill=CARD_BG, edge=SLATE)
    for x0 in (0.20, 0.50, 0.80):
        _arrow(ax, x0, 0.754, 0.50, 0.695, SLATE)

    opt_steps = [
        (0.64, "Candidate Actions", "EMBED / REF / DUP_EMB / ASSOC", CARD_BG, NAVY, None),
        (0.50, "Deterministic Beam Search", "Whole-Schema Cost Scoring (B = 32)", SOFT_AMBER, AMBER, "gear"),
        (0.36, "Exact BSON Check", "bson.encode <= 16,777,216 B & Depth <= 100", SOFT_TEAL, TEAL, "search"),
        (0.22, "Growth Check", "Child 2.0x Projection <= 16 MiB Ceiling", SOFT_TEAL, TEAL, None),
        (0.08, "Best Feasible Schema", "Frozen B5 Plan Ready for Migration", SOFT_NAVY, NAVY, "doc"),
    ]
    for idx, (yc, t, s, fl, ed, ic) in enumerate(opt_steps):
        _draw_card(ax, 0.50, yc, 0.54, 0.105, t, s, fill=fl, edge=ed, icon=ic)
        if idx < len(opt_steps) - 1:
            _arrow(ax, 0.50, yc - 0.053, 0.50, opt_steps[idx + 1][0] + 0.053, ed)
    _save_fig(fig, "fig08_optimization_pipeline")

    # Figure 9: Staged Sequential Migration Pipeline
    fig, ax = plt.subplots(figsize=(10.2, 4.2))
    ax.set_xlim(0, 1)
    ax.set_ylim(0, 1)
    ax.axis("off")
    ax.text(0.5, 0.92, "Sequential Staged MySQL-to-MongoDB Migration Pipeline", ha="center", va="center", fontsize=12, fontweight="bold", color=DARK)

    # Stage A & B group backgrounds
    ax.add_patch(patches.FancyBboxPatch((0.03, 0.12), 0.45, 0.70, boxstyle="round,pad=0.01,rounding_size=0.02", facecolor="#F8FAFC", edgecolor=NAVY, lw=1.0, ls="--", zorder=0))
    ax.text(0.255, 0.78, "Stage A: MySQL Active, MongoDB Stopped", ha="center", va="center", fontsize=9.0, fontweight="bold", color=NAVY)
    ax.add_patch(patches.FancyBboxPatch((0.52, 0.12), 0.45, 0.70, boxstyle="round,pad=0.01,rounding_size=0.02", facecolor="#F0FDFA", edgecolor=TEAL, lw=1.0, ls="--", zorder=0))
    ax.text(0.745, 0.78, "Stage B: MySQL Stopped, MongoDB Active", ha="center", va="center", fontsize=9.0, fontweight="bold", color=TEAL)

    row1 = [(0.11, "MySQL 8.4", "Source DB", SOFT_NAVY, NAVY, "db"), (0.255, "Read-Only\nExtraction", "PK-Ordered", CARD_BG, NAVY, None), (0.40, "Document\nBuilder", "19 SQL Types", CARD_BG, NAVY, "doc")]
    for i, (xc, t, s, fl, ed, ic) in enumerate(row1):
        _draw_card(ax, xc, 0.57, 0.132, 0.24, t, s, fill=fl, edge=ed, icon=ic, title_size=8.0, sub_size=7.2)
        if i < 2:
            _arrow(ax, xc + 0.068, 0.57, row1[i + 1][0] - 0.068, 0.57, NAVY)

    _arrow(ax, 0.40, 0.448, 0.40, 0.365, AMBER)
    _draw_card(ax, 0.40, 0.255, 0.155, 0.21, "BSON Spool", "SHA-256 Cache", fill=SOFT_AMBER, edge=AMBER, icon="doc", title_size=8.2, sub_size=7.1)
    _arrow(ax, 0.479, 0.255, 0.550, 0.255, AMBER)

    row2_b = [(0.625, "Bulk MongoDB\nLoad", "Checkpointed", CARD_BG, TEAL, "db"), (0.76, "Indexes &\nValidators", "$jsonSchema", CARD_BG, TEAL, None), (0.895, "Integrity &\n$bsonSize", "100% Parity", SOFT_TEAL, TEAL, "search")]
    for i, (xc, t, s, fl, ed, ic) in enumerate(row2_b):
        yc = 0.255 if i == 0 else 0.57
        _draw_card(ax, xc, yc, 0.132, 0.23, t, s, fill=fl, edge=ed, icon=ic, title_size=8.0, sub_size=7.2)
    _arrow(ax, 0.625, 0.372, 0.696, 0.55, TEAL)
    _arrow(ax, 0.827, 0.57, 0.831, 0.57, TEAL)
    _draw_card(ax, 0.895, 0.255, 0.135, 0.21, "Ready Target", "MongoDB 8.0", fill=SOFT_NAVY, edge=NAVY, icon="db", title_size=8.0, sub_size=7.2)
    _arrow(ax, 0.895, 0.453, 0.895, 0.362, TEAL)
    _save_fig(fig, "fig09_migration_pipeline")

    # Figure 10: Circular Adaptive Schema Re-Decision Loop (Highlights Switch / Keep Current)
    fig, ax = plt.subplots(figsize=(8.6, 6.2))
    ax.set_xlim(0, 1)
    ax.set_ylim(0, 1)
    ax.axis("off")
    ax.text(0.5, 0.95, "Workload-Drift Detection and Break-Even Adaptive Re-Decision Loop", ha="center", va="center", fontsize=12, fontweight="bold", color=DARK)

    loop_nodes = [
        (0.50, 0.82, "Observe Workload", "Windowed MySQL Stream", SOFT_NAVY, NAVY),
        (0.80, 0.72, "Detect Drift", "JSD + R/W Shift (p=2)", SOFT_NAVY, NAVY),
        (0.86, 0.48, "Re-Profile", "Update Spark Stats", CARD_BG, SLATE),
        (0.76, 0.24, "Generate Candidate", "Beam Search <= W_cur", CARD_BG, NAVY),
        (0.50, 0.14, "Empirical Probe", "3x Paired Mongo Runs", SOFT_TEAL, TEAL),
        (0.24, 0.24, "Break-Even Check", "ceil((M + O) / G_cons) <= H", SOFT_AMBER, AMBER),
        (0.14, 0.50, "Switch / Keep Current", "Commit Transition or Retain", SOFT_AMBER, AMBER),
        (0.22, 0.74, "Monitor Again", "Reset Baseline + Cooldown", CARD_BG, SLATE),
    ]
    for i, (xc, yc, t, s, fl, ed) in enumerate(loop_nodes):
        _draw_card(ax, xc, yc, 0.22, 0.115, t, s, fill=fl, edge=ed, title_size=8.8, sub_size=7.6)
        nx, ny = loop_nodes[(i + 1) % len(loop_nodes)][:2]
        dx, dy = nx - xc, ny - yc
        dist = math.hypot(dx, dy)
        sx, sy = xc + dx / dist * 0.115, yc + dy / dist * 0.068
        ex, ey = nx - dx / dist * 0.115, ny - dy / dist * 0.068
        _arrow(ax, sx, sy, ex, ey, SLATE, rad=-0.08)

    ax.text(0.50, 0.49, "Economic Gate:\nSwitch ONLY if\nG_cons > 0 and BE_cons <= H;\notherwise KEEP CURRENT", ha="center", va="center", fontsize=8.8, fontweight="bold", color=DARK, bbox={"boxstyle": "round,pad=0.5", "facecolor": "#FFFBEB", "edgecolor": AMBER, "lw": 1.2})
    _save_fig(fig, "fig10_adaptive_loop")


def render_redesigned_charts(facts: dict[str, Any]) -> None:
    # Unified colors: B1=NAVY, B2=SLATE, B4=TEAL, B5=AMBER
    # Fig 13: Exact Max BSON Size by Strategy (log/linear clean comparison)
    bf = facts["feasibility_base"]
    b5_csv = { (r["dataset"], r["workload_tag"]): int(r["max_bytes"]) for r in facts["b5_exact"] }
    ds_list = ["northwind", "sakila", "tpch_sf001", "tpch_sf01"]
    b1_max = [max(int(r["max_doc_bytes"]) for r in bf if r["dataset"] == d and r["strategy_id"] == "B1") for d in ds_list]
    b24_max = [max(int(r["max_doc_bytes"]) for r in bf if r["dataset"] == d and r["strategy_id"] == "B4") for d in ds_list]
    b5_max = [max(v for (d2, _), v in b5_csv.items() if d2 == d) for d in ds_list]

    fig, ax = plt.subplots(figsize=(8.6, 4.2))
    x = np.arange(len(ds_list))
    w = 0.25
    bars1 = ax.bar(x - w, [v / 1024 for v in b1_max], w, label="B1 (Reconstructed TMSDRDND)", color=NAVY)
    bars2 = ax.bar(x, [v / 1024 for v in b24_max], w, label="B2 / B4 (Normalized Ref)", color=SLATE)
    bars3 = ax.bar(x + w, [v / 1024 for v in b5_max], w, label="B5 (Proposed Hybrid Max)", color=AMBER)
    ax.axhline(16384, color="#B91C1C", ls="--", lw=1.2, label="MongoDB Hard Limit (16,384 KiB)")
    ax.set_yscale("log")
    ax.set_ylim(0.5, 45000)
    ax.set_xticks(x)
    ax.set_xticklabels(["Northwind", "Sakila", "TPC-H SF 0.01", "TPC-H SF 0.1"], fontsize=9.5)
    ax.set_ylabel("Max Document Size (KiB, log scale)", fontsize=9.5)
    ax.set_title("Exact Maximum Document BSON Size Across Strategies (B3 Structurally Infeasible)", fontsize=10.5, fontweight="bold", pad=10)
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)
    for b in (bars1, bars2, bars3):
        for rect in b:
            val = rect.get_height()
            ax.text(rect.get_x() + rect.get_width() / 2, val * 1.12, f"{val:,.0f}", ha="center", va="bottom", fontsize=7.2)
    ax.legend(frameon=False, fontsize=8.2, ncol=2, loc="upper left")
    _save_fig(fig, "fig13_bson_max_by_strategy")

    # Fig 17: Held-Out Median Wall Latency
    bm = facts["bm_heldout"]
    def _p50(d: str, s: str) -> float:
        for r in bm:
            if r["dataset"] == d and r["strategy_id"] == s:
                return float(r["p50_ms"]) / 1000.0
        return 0.0

    fig, ax = plt.subplots(figsize=(8.6, 4.3))
    y_b1 = [_p50(d, "B1") for d in ds_list]
    y_b2 = [_p50(d, "B2") for d in ds_list]
    y_b5 = [_p50(d, "B5") for d in ds_list]
    b1 = ax.bar(x - w, y_b1, w, label="B1 (Reconstructed TMSDRDND)", color=NAVY)
    b2 = ax.bar(x, y_b2, w, label="B2 / B4 (Normalized Ref)", color=SLATE)
    b3 = ax.bar(x + w, y_b5, w, label="B5 (Proposed Hybrid)", color=AMBER)
    ax.set_xticks(x)
    ax.set_xticklabels(["Northwind (300 ops)", "Sakila (300 ops)", "TPC-H SF0.01 (300 ops)", "TPC-H SF0.1 (180 ops)"], fontsize=9.0)
    ax.set_ylabel("Median Held-Out Wall Time (s)", fontsize=9.5)
    ax.set_title("Held-Out Workload Median Wall Latency Across Strategies (n = 10 Paired Blocks)", fontsize=10.5, fontweight="bold", pad=10)
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)
    for b in (b1, b2, b3):
        for rect in b:
            v = rect.get_height()
            ax.text(rect.get_x() + rect.get_width() / 2, v + 4, f"{v:.1f}s", ha="center", va="bottom", fontsize=7.6)
    ax.legend(frameon=False, fontsize=8.5, loc="upper left")
    _save_fig(fig, "fig17_heldout_latency")

    # Fig 18: Paired Bootstrap 95% Speedup CIs
    st = facts["bm_stats"]
    fig, ax = plt.subplots(figsize=(8.4, 4.0))
    labels = []
    pts, lows, highs, cols = [], [], [], []
    for r in st:
        labels.append(f"{r['dataset']} (B5 vs {r['reference_strategy']})")
        sp = float(r["median_paired_speedup"])
        lo = float(r["ci_95_speedup_low"])
        hi = float(r["ci_95_speedup_high"])
        pts.append(sp)
        lows.append(sp - lo)
        highs.append(hi - sp)
        cols.append(NAVY if r["reference_strategy"] == "B1" else SLATE)
    y_pos = np.arange(len(labels))[::-1]
    ax.axvline(1.0, color="#B91C1C", ls="--", lw=1.2, label="1.0x Parity Baseline")
    for yp, pt, lo, hi, c, r in zip(y_pos, pts, lows, highs, cols, st):
        ax.errorbar(pt, yp, xerr=[[lo], [hi]], fmt="o", color=c, ecolor=c, elinewidth=2.0, capsize=4, markersize=6)
        sig_txt = f"{pt:.4f}x (p={float(r['holm_adjusted_p_value']):.4f})"
        ax.text(pt + hi + 0.02, yp, sig_txt, va="center", fontsize=8.0, color=DARK)
    ax.set_yticks(y_pos)
    ax.set_yticklabels(labels, fontsize=8.8)
    ax.set_xlim(0.40, 1.55)
    ax.set_xlabel("Median Paired Speedup (> 1.0x favors B5; 95% Bootstrap CI)", fontsize=9.5)
    ax.set_title("Paired Bootstrap 95% Confidence Intervals and Holm-Adjusted Significance", fontsize=10.5, fontweight="bold", pad=10)
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)
    _save_fig(fig, "fig18_paired_speedup_cis")

    # Fig 19: Storage Comparison (Logical BSON vs Physical WT+Index)
    sg = facts["bm_storage"]
    fig, axes = plt.subplots(1, 2, figsize=(9.8, 4.0))
    for idx_p, (metric_pair, title_p) in enumerate([
        (("ref_exact_bson_bytes", "cand_exact_bson_bytes"), "Logical BSON Footprint (MiB)"),
        (("ref_db_total_bytes", "cand_db_total_bytes"), "WiredTiger + Index Footprint (MiB)"),
    ]):
        ax = axes[idx_p]
        b1_v = [float(next(r for r in sg if r["dataset"] == d and r["reference_strategy"] == "B1")[metric_pair[0]]) / (1024**2) for d in ds_list]
        b2_v = [float(next(r for r in sg if r["dataset"] == d and r["reference_strategy"] == "B2")[metric_pair[0]]) / (1024**2) for d in ds_list]
        b5_v = [float(next(r for r in sg if r["dataset"] == d and r["reference_strategy"] == "B1")[metric_pair[1]]) / (1024**2) for d in ds_list]
        ax.bar(x - w, b1_v, w, label="B1", color=NAVY)
        ax.bar(x, b2_v, w, label="B2 / B4", color=SLATE)
        ax.bar(x + w, b5_v, w, label="B5", color=AMBER)
        ax.set_xticks(x)
        ax.set_xticklabels(["NW", "Sakila", "TPC-H 0.01", "TPC-H 0.1"], fontsize=8.5)
        ax.set_title(title_p, fontsize=9.8, fontweight="bold")
        ax.spines["top"].set_visible(False)
        ax.spines["right"].set_visible(False)
        if idx_p == 0:
            ax.set_ylabel("Size (MiB)", fontsize=9.2)
            ax.legend(frameon=False, fontsize=8.2)
    fig.suptitle("Logical BSON and Physical MongoDB Storage Footprint Comparison", fontsize=10.8, fontweight="bold", y=1.02)
    _save_fig(fig, "fig19_storage_comparison")

    # Fig 20: Migration Duration (n=3)
    mig = facts["bm_migration"]
    def _mig_row(d: str, key: str) -> tuple[float, float]:
        for r in mig:
            if r["dataset"] == d and key in r["physical_target_id"]:
                return float(r["mean_total_s"]), float(r["std_total_s"])
        return 0.0, 0.0

    fig, ax = plt.subplots(figsize=(8.6, 4.0))
    for i, (k, lbl, col, off) in enumerate([
        ("_b1_", "B1 (Reconstructed TMSDRDND)", NAVY, -w),
        ("_b2", "B2 / B4 (Normalized Ref)", SLATE, 0.0),
        ("_b5_", "B5 (Proposed Hybrid)", AMBER, w),
    ]):
        means = [_mig_row(d, k)[0] for d in ds_list]
        sds = [_mig_row(d, k)[1] for d in ds_list]
        rects = ax.bar(x + off, means, w, yerr=sds, capsize=3, label=lbl, color=col)
        for rect, val in zip(rects, means):
            ax.text(rect.get_x() + rect.get_width() / 2, val + max(sds) * 0.12 + 12, f"{val:.1f}s", ha="center", va="bottom", fontsize=7.4)
    ax.set_xticks(x)
    ax.set_xticklabels(["Northwind", "Sakila", "TPC-H SF 0.01", "TPC-H SF 0.1"], fontsize=9.2)
    ax.set_ylabel("Mean Migration Duration (s, n = 3)", fontsize=9.5)
    ax.set_title("Sequential Staged Migration Duration Across Datasets (Stage A + Stage B)", fontsize=10.5, fontweight="bold", pad=10)
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)
    ax.legend(frameon=False, fontsize=8.4, loc="upper left")
    _save_fig(fig, "fig20_migration_duration")

    # Fig 22: Live Adaptive Episode & Break-Even Projection
    sva = facts["ad_sva"]
    be = facts["ad_be"]
    fig, axes = plt.subplots(1, 2, figsize=(9.8, 4.0))
    ax1 = axes[0]
    cats = ["Static\nQuery", "Adaptive\nQuery", "Adaptive\nEnd-to-End"]
    vals = [
        float(sva["static_query_execution_ms"]) / 1000.0,
        float(sva["adaptive_query_execution_ms"]) / 1000.0,
        float(sva["adaptive_end_to_end_ms"]) / 1000.0,
    ]
    bars = ax1.bar(cats, vals, width=0.52, color=[SLATE, TEAL, AMBER])
    for b, v in zip(bars, vals):
        ax1.text(b.get_x() + b.get_width() / 2, v + 1.2, f"{v:.2f}s", ha="center", va="bottom", fontsize=8.3, fontweight="bold")
    ax1.set_ylim(0, 76)
    ax1.set_ylabel("Elapsed Wall Time (s)", fontsize=9.2)
    ax1.set_title("Live 6-Window Northwind Cost", fontsize=9.8, fontweight="bold")
    ax1.spines["top"].set_visible(False)
    ax1.spines["right"].set_visible(False)

    ax2 = axes[1]
    hs = np.arange(0, 26)
    cost_mo = (float(be["migration_cost_m_ms"]) + float(be["switching_overhead_o_ms"])) / 1000.0
    g_cons = float(be["g_conservative_ms_per_window"]) / 1000.0
    g_nom = float(be["g_nominal_ms_per_window"]) / 1000.0
    ax2.plot(hs, hs * g_cons - cost_mo, color=NAVY, lw=2.0, label=f"Conservative (BE = {be['break_even_conservative_windows']} win)")
    ax2.plot(hs, hs * g_nom - cost_mo, color=TEAL, lw=1.8, ls="--", label=f"Nominal (BE = {be['break_even_nominal_windows']} win)")
    ax2.axhline(0.0, color="#B91C1C", lw=1.0, ls=":")
    ax2.axvline(18, color=AMBER, lw=1.2, ls="--")
    ax2.scatter([18], [18 * g_cons - cost_mo], color=AMBER, s=45, zorder=5)
    ax2.set_xlabel("Post-Switch Horizon (Windows)", fontsize=9.0)
    ax2.set_ylabel("Projected Net Cumulative Savings (s)", fontsize=9.0)
    ax2.set_title("Projected Break-Even Horizon (Northwind)", fontsize=9.8, fontweight="bold")
    ax2.spines["top"].set_visible(False)
    ax2.spines["right"].set_visible(False)
    ax2.legend(frameon=False, fontsize=8.0, loc="lower right")
    _save_fig(fig, "fig22_adaptive_breakeven")


def main() -> None:
    facts = load_all_verified_facts()
    from scripts.delivery.loader import read_csv
    facts["b5_exact"] = read_csv("feasibility/b5_exact_feasibility_summary.csv")
    render_architecture_diagrams()
    render_redesigned_charts(facts)
    print("REVISED_FIGURES_COMPLETE:", len(list(OUT_DIR.glob("*.png"))))


if __name__ == "__main__":
    main()
