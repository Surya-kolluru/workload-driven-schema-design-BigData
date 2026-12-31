"""Generate clean Canva-style conceptual diagrams and verified charts for Review 1 Submission."""
from __future__ import annotations

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from matplotlib import patches

from scripts.delivery.loader import ROOT, load_all_verified_facts

OUT_DIR = ROOT / "Review 1 Submission" / "figures"

# Restrained 3-color academic palette
NAVY = "#1E3A5F"
TEAL = "#0F766E"
AMBER = "#D97706"
SLATE = "#475569"
DARK = "#0F172A"
CARD_BG = "#F8FAFC"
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


def _save(fig: plt.Figure, stem: str) -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    fig.savefig(OUT_DIR / f"{stem}.png", dpi=300, bbox_inches="tight", pad_inches=0.08)
    fig.savefig(OUT_DIR / f"{stem}.svg", bbox_inches="tight", pad_inches=0.08)
    plt.close(fig)


def _box(
    ax: plt.Axes,
    cx: float,
    cy: float,
    w: float,
    h: float,
    title: str,
    sub: str = "",
    *,
    fill: str = CARD_BG,
    edge: str = NAVY,
    title_size: float = 9.0,
    sub_size: float = 7.6,
) -> None:
    p = patches.FancyBboxPatch(
        (cx - w / 2, cy - h / 2),
        w,
        h,
        boxstyle="round,pad=0.0,rounding_size=0.015",
        facecolor=fill,
        edgecolor=edge,
        linewidth=1.35,
        zorder=2,
    )
    ax.add_patch(p)
    if sub:
        ax.text(cx, cy + h * 0.16, title, ha="center", va="center", fontsize=title_size, fontweight="bold", color=DARK, zorder=3)
        ax.text(cx, cy - h * 0.20, sub, ha="center", va="center", fontsize=sub_size, color=SLATE, zorder=3)
    else:
        ax.text(cx, cy, title, ha="center", va="center", fontsize=title_size, fontweight="bold", color=DARK, zorder=3)


def _arrow(ax: plt.Axes, x1: float, y1: float, x2: float, y2: float, color: str = SLATE) -> None:
    ax.annotate(
        "",
        xy=(x2, y2),
        xytext=(x1, y1),
        arrowprops={"arrowstyle": "-|>,head_width=0.32,head_length=0.50", "color": color, "lw": 1.35},
        zorder=1,
    )


def render_conceptual_diagrams() -> None:
    # Diagram 1: Embedding vs Referencing (Customer -> Orders conceptual example)
    fig, ax = plt.subplots(figsize=(9.6, 4.4))
    ax.set_xlim(0, 1)
    ax.set_ylim(0, 1)
    ax.axis("off")
    ax.text(0.5, 0.94, "Conceptual Comparison: Referencing vs. Embedding (Customer & Orders)", ha="center", va="center", fontsize=11.5, fontweight="bold", color=DARK)

    # Left: Referencing
    ax.add_patch(patches.FancyBboxPatch((0.03, 0.08), 0.44, 0.78, boxstyle="round,pad=0.01,rounding_size=0.02", facecolor=SOFT_NAVY, edgecolor=NAVY, lw=1.1, zorder=0))
    ax.text(0.25, 0.81, "Option A: Referencing (Two Collections)", ha="center", va="center", fontsize=10.0, fontweight="bold", color=NAVY)
    _box(ax, 0.25, 0.61, 0.36, 0.24, "customers collection", '{ _id: 101, name: "Anita",\n  city: "Chennai" }', fill="white", edge=NAVY, title_size=8.8, sub_size=7.8)
    _box(ax, 0.25, 0.24, 0.36, 0.28, "orders collection", '{ _id: 5001, customer_id: 101, total: 1200 }\n{ _id: 5002, customer_id: 101, total: 850 }', fill="white", edge=NAVY, title_size=8.8, sub_size=7.5)
    _arrow(ax, 0.25, 0.382, 0.25, 0.488, NAVY)
    ax.text(0.35, 0.435, "FK: customer_id", ha="left", va="center", fontsize=7.6, color=NAVY, fontweight="bold")

    # Right: Embedding
    ax.add_patch(patches.FancyBboxPatch((0.53, 0.08), 0.44, 0.78, boxstyle="round,pad=0.01,rounding_size=0.02", facecolor=SOFT_TEAL, edgecolor=TEAL, lw=1.1, zorder=0))
    ax.text(0.75, 0.81, "Option B: Embedding (Single Collection)", ha="center", va="center", fontsize=10.0, fontweight="bold", color=TEAL)
    _box(
        ax,
        0.75,
        0.44,
        0.38,
        0.54,
        "customers collection (nested orders)",
        '{\n  _id: 101,\n  name: "Anita",\n  city: "Chennai",\n  orders: [\n    { order_id: 5001, total: 1200 },\n    { order_id: 5002, total: 850 }\n  ]\n}',
        fill="white",
        edge=TEAL,
        title_size=8.8,
        sub_size=7.6,
    )
    _save(fig, "diagram1_embed_vs_reference")

    # Diagram 2: Proposed Methodology Block Diagram (Two-row clean flowchart)
    fig, ax = plt.subplots(figsize=(10.4, 4.8))
    ax.set_xlim(0, 1)
    ax.set_ylim(0, 1)
    ax.axis("off")
    ax.text(0.5, 0.94, "Proposed Workload-Driven Schema Design Methodology", ha="center", va="center", fontsize=12.0, fontweight="bold", color=DARK)

    row1 = [
        ("MySQL Source\nDatabase", SOFT_NAVY, NAVY),
        ("Schema\nAnalysis", CARD_BG, NAVY),
        ("SQL Query Log\nCollection", CARD_BG, NAVY),
        ("Apache Spark\nAnalysis", SOFT_NAVY, NAVY),
        ("Relationship &\nAccess Profiles", SOFT_TEAL, TEAL),
        ("Schema Design\nAlternatives", CARD_BG, SLATE),
    ]
    row2 = [
        ("Workload Drift\n& Re-Decision", SOFT_AMBER, AMBER),
        ("Performance\nComparison", CARD_BG, SLATE),
        ("Correctness\nVerification", SOFT_TEAL, TEAL),
        ("MongoDB\nMigration", CARD_BG, TEAL),
        ("BSON Feasibility\nCheck (16 MiB)", SOFT_TEAL, TEAL),
        ("Cost-Based\nSelection", SOFT_AMBER, AMBER),
    ]
    xs = np.linspace(0.085, 0.915, 6)
    for i, (lbl, fl, ed) in enumerate(row1):
        _box(ax, xs[i], 0.69, 0.135, 0.24, lbl, fill=fl, edge=ed, title_size=8.2)
        if i < 5:
            _arrow(ax, xs[i] + 0.069, 0.69, xs[i + 1] - 0.069, 0.69, SLATE)

    # Downward connector from Row 1 end to Row 2 right end (snake reading order)
    _arrow(ax, xs[-1], 0.568, xs[-1], 0.402, AMBER)

    for i, (lbl, fl, ed) in enumerate(row2):
        _box(ax, xs[i], 0.28, 0.135, 0.24, lbl, fill=fl, edge=ed, title_size=8.2)
        if i > 0:
            _arrow(ax, xs[i] - 0.069, 0.28, xs[i - 1] + 0.069, 0.28, SLATE)

    _save(fig, "diagram2_methodology_flow")

    # Diagram 3: Adaptive Schema Decision Flow (Branches into KEEP CURRENT vs SWITCH SCHEMA)
    fig, ax = plt.subplots(figsize=(9.6, 4.2))
    ax.set_xlim(0, 1)
    ax.set_ylim(0, 1)
    ax.axis("off")
    ax.text(0.5, 0.93, "Adaptive Schema Re-Decision and Break-Even Gate", ha="center", va="center", fontsize=11.5, fontweight="bold", color=DARK)

    steps = [
        (0.10, "Observe\nWorkload", SOFT_NAVY, NAVY),
        (0.28, "Detect\nDrift (JSD)", SOFT_NAVY, NAVY),
        (0.46, "Generate\nCandidate", CARD_BG, SLATE),
        (0.64, "Evaluate\nCandidate", SOFT_TEAL, TEAL),
        (0.82, "Break-Even\nDecision", SOFT_AMBER, AMBER),
    ]
    for i, (xc, lbl, fl, ed) in enumerate(steps):
        _box(ax, xc, 0.66, 0.14, 0.22, lbl, fill=fl, edge=ed, title_size=8.4)
        if i < len(steps) - 1:
            _arrow(ax, xc + 0.072, 0.66, steps[i + 1][0] - 0.072, 0.66, SLATE)

    # Decision branches
    _arrow(ax, 0.78, 0.548, 0.62, 0.34, SLATE)
    _arrow(ax, 0.86, 0.548, 0.88, 0.34, AMBER)
    _box(ax, 0.58, 0.23, 0.24, 0.20, "KEEP CURRENT", "Savings <= Overhead\n(Avoid Churn)", fill=CARD_BG, edge=SLATE, title_size=8.8, sub_size=7.4)
    _box(ax, 0.87, 0.23, 0.22, 0.20, "SWITCH SCHEMA", "BE <= Horizon H\n(Offline Transition)", fill=SOFT_AMBER, edge=AMBER, title_size=8.8, sub_size=7.4)
    _save(fig, "diagram3_adaptive_decision")


def render_verified_charts(facts: dict) -> None:
    # Chart 1: Mined Workload Operations across Datasets & Mixes
    runs = facts["parsing_audit"]["runs"]
    ds_order = ["sakila", "northwind", "tpch_sf001", "tpch_sf01"]
    mixes = ["read_heavy_fitting", "balanced_fitting", "write_heavy_fitting", "analytical_fitting", "read_heavy_heldout"]
    mix_labels = ["Read-Heavy (Fit)", "Balanced (Fit)", "Write-Heavy (Fit)", "Analytical (Fit)", "Read-Heavy (Held-Out)"]
    mix_colors = [NAVY, TEAL, AMBER, SLATE, "#64748B"]

    fig, ax = plt.subplots(figsize=(8.8, 3.8))
    x = np.arange(len(ds_order))
    w = 0.15
    for idx, (m, ml, col) in enumerate(zip(mixes, mix_labels, mix_colors)):
        vals = []
        for d in ds_order:
            match = [int(r["spark_parsed_count"]) for r in runs if r["dataset"] == d and r["workload_tag"] == m]
            vals.append(match[0] if match else 0)
        ax.bar(x + (idx - 2) * w, vals, w, label=ml, color=col)
    ax.set_xticks(x)
    ax.set_xticklabels(["Sakila", "Northwind", "TPC-H SF 0.01", "TPC-H SF 0.1"], fontsize=9.2)
    ax.set_ylabel("Parsed SQL Operations", fontsize=9.2)
    ax.set_title("Mined SQL Workload Operations Across Datasets (12,760 Total, 0 Unparsed)", fontsize=10.5, fontweight="bold", pad=10)
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)
    ax.set_ylim(0, 1240)
    ax.legend(frameon=False, fontsize=7.8, ncol=3, loc="upper right")
    _save(fig, "chart1_workload_distribution")

    # Chart 2: Held-Out Median Latency Comparison (B1=NAVY, B2/B4=SLATE, B5=AMBER)
    bm = facts["bm_heldout"]
    def _p50(d: str, s: str) -> float:
        return next(float(r["p50_ms"]) / 1000.0 for r in bm if r["dataset"] == d and r["strategy_id"] == s)

    ds_bm = ["northwind", "sakila", "tpch_sf001", "tpch_sf01"]
    fig, ax = plt.subplots(figsize=(8.4, 3.9))
    x = np.arange(len(ds_bm))
    w = 0.25
    b1 = ax.bar(x - w, [_p50(d, "B1") for d in ds_bm], w, label="B1 (Reconstructed Base Paper)", color=NAVY)
    b2 = ax.bar(x, [_p50(d, "B2") for d in ds_bm], w, label="B2 / B4 (Normalized Ref)", color=SLATE)
    b5 = ax.bar(x + w, [_p50(d, "B5") for d in ds_bm], w, label="B5 (Proposed Hybrid)", color=AMBER)
    for bars in (b1, b2, b5):
        for rect in bars:
            v = rect.get_height()
            ax.text(rect.get_x() + rect.get_width() / 2, v + 4, f"{v:.1f}s", ha="center", va="bottom", fontsize=7.4)
    ax.set_xticks(x)
    ax.set_xticklabels(["Northwind\n(300 ops)", "Sakila\n(300 ops)", "TPC-H SF 0.01\n(300 ops)", "TPC-H SF 0.1\n(180 ops)"], fontsize=8.8)
    ax.set_ylabel("Median Held-Out Wall Time (s)", fontsize=9.2)
    ax.set_title("Held-Out Workload Median Latency Across Feasible Strategies (n = 10)", fontsize=10.5, fontweight="bold", pad=10)
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)
    ax.legend(frameon=False, fontsize=8.2, loc="upper left")
    _save(fig, "chart2_latency_comparison")

    # Chart 3: Exact Logical BSON & Physical WiredTiger+Index Storage Comparison
    sg = facts["bm_storage"]
    fig, axes = plt.subplots(1, 2, figsize=(9.4, 3.8))
    for i_p, (pair, ttl) in enumerate([
        (("ref_exact_bson_bytes", "cand_exact_bson_bytes"), "Exact Logical BSON Size (MiB)"),
        (("ref_db_total_bytes", "cand_db_total_bytes"), "Physical WiredTiger + Index (MiB)"),
    ]):
        ax = axes[i_p]
        v_b1 = [float(next(r for r in sg if r["dataset"] == d and r["reference_strategy"] == "B1")[pair[0]]) / (1024**2) for d in ds_bm]
        v_b2 = [float(next(r for r in sg if r["dataset"] == d and r["reference_strategy"] == "B2")[pair[0]]) / (1024**2) for d in ds_bm]
        v_b5 = [float(next(r for r in sg if r["dataset"] == d and r["reference_strategy"] == "B1")[pair[1]]) / (1024**2) for d in ds_bm]
        ax.bar(x - w, v_b1, w, label="B1", color=NAVY)
        ax.bar(x, v_b2, w, label="B2 / B4", color=SLATE)
        ax.bar(x + w, v_b5, w, label="B5", color=AMBER)
        ax.set_xticks(x)
        ax.set_xticklabels(["NW", "Sakila", "TPC-H 0.01", "TPC-H 0.1"], fontsize=8.4)
        ax.set_title(ttl, fontsize=9.6, fontweight="bold")
        ax.spines["top"].set_visible(False)
        ax.spines["right"].set_visible(False)
        if i_p == 0:
            ax.set_ylabel("Size (MiB)", fontsize=9.0)
            ax.legend(frameon=False, fontsize=8.2)
    fig.suptitle("Logical BSON and Physical MongoDB Storage Footprint Comparison", fontsize=10.6, fontweight="bold", y=1.02)
    _save(fig, "chart3_storage_comparison")


def main() -> None:
    facts = load_all_verified_facts()
    render_conceptual_diagrams()
    render_verified_charts(facts)
    print("REVIEW1_FIGURES_COMPLETE:", len(list(OUT_DIR.glob("*.png"))))


if __name__ == "__main__":
    main()
