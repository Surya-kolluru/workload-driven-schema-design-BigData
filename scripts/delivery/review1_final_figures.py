"""Generate clean publication vector diagrams and charts."""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from matplotlib import patches

from scripts.delivery.loader import load_all_verified_facts

OUT_DIR = ROOT / "Review 1 Submission" / "figures"

# Monochrome palette only
BLACK = "#000000"
DARK_GRAY = "#333333"
MID_GRAY = "#737373"
LIGHT_GRAY = "#E6E6E6"
TINT_GRAY = "#F5F5F5"
WHITE = "#FFFFFF"

plt.rcParams.update({
    "font.family": "serif",
    "font.serif": ["Times New Roman", "DejaVu Serif"],
    "text.color": BLACK,
    "axes.labelcolor": BLACK,
    "axes.edgecolor": BLACK,
    "xtick.color": BLACK,
    "ytick.color": BLACK,
    "axes.linewidth": 0.9,
    "axes.grid": True,
    "axes.axisbelow": True,
    "grid.color": "#CCCCCC",
    "grid.linestyle": ":",
    "grid.linewidth": 0.6,
    "figure.facecolor": WHITE,
    "axes.facecolor": WHITE,
})


def _save(fig: plt.Figure, stem: str) -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    fig.savefig(OUT_DIR / f"{stem}.png", dpi=300, bbox_inches="tight", pad_inches=0.08)
    fig.savefig(OUT_DIR / f"{stem}.svg", bbox_inches="tight", pad_inches=0.08)
    plt.close(fig)


def _rect(ax: plt.Axes, cx: float, cy: float, w: float, h: float, title: str, sub: str = "", fill: str = WHITE, edge: str = BLACK, lw: float = 1.2, ts: float = 8.8, ss: float = 7.4) -> None:
    p = patches.Rectangle((cx - w / 2, cy - h / 2), w, h, facecolor=fill, edgecolor=edge, linewidth=lw, zorder=2)
    ax.add_patch(p)
    if sub:
        ax.text(cx, cy + h * 0.16, title, ha="center", va="center", fontsize=ts, fontweight="bold", color=BLACK, zorder=3)
        ax.text(cx, cy - h * 0.21, sub, ha="center", va="center", fontsize=ss, color=DARK_GRAY, zorder=3)
    else:
        ax.text(cx, cy, title, ha="center", va="center", fontsize=ts, fontweight="bold", color=BLACK, zorder=3)


def _cylinder(ax: plt.Axes, cx: float, cy: float, w: float, h: float, title: str, sub: str = "", fill: str = LIGHT_GRAY, ts: float = 8.8, ss: float = 7.4) -> None:
    ry = h * 0.16
    body = patches.Rectangle((cx - w / 2, cy - h / 2 + ry / 2), w, h - ry, facecolor=fill, edgecolor=BLACK, lw=1.2, zorder=2)
    top = patches.Ellipse((cx, cy + h / 2 - ry / 2), w, ry, facecolor=WHITE, edgecolor=BLACK, lw=1.2, zorder=3)
    bot_fill = patches.Ellipse((cx, cy - h / 2 + ry / 2), w, ry, facecolor=fill, edgecolor=BLACK, lw=1.2, zorder=1)
    ax.add_patch(bot_fill)
    ax.add_patch(body)
    ax.add_patch(top)
    if sub:
        ax.text(cx, cy + h * 0.04, title, ha="center", va="center", fontsize=ts, fontweight="bold", color=BLACK, zorder=4)
        ax.text(cx, cy - h * 0.22, sub, ha="center", va="center", fontsize=ss, color=DARK_GRAY, zorder=4)
    else:
        ax.text(cx, cy - h * 0.05, title, ha="center", va="center", fontsize=ts, fontweight="bold", color=BLACK, zorder=4)


def _doc_box(ax: plt.Axes, cx: float, cy: float, w: float, h: float, title: str, sub: str = "", fill: str = TINT_GRAY, edge: str = BLACK, lw: float = 1.2, ts: float = 8.6, ss: float = 7.3) -> None:
    # Document polygon with folded top-right corner
    fold = min(w, h) * 0.22
    pts = [
        (cx - w / 2, cy - h / 2),
        (cx + w / 2, cy - h / 2),
        (cx + w / 2, cy + h / 2 - fold),
        (cx + w / 2 - fold, cy + h / 2),
        (cx - w / 2, cy + h / 2),
    ]
    poly = patches.Polygon(pts, closed=True, facecolor=fill, edgecolor=edge, lw=lw, zorder=2)
    ax.add_patch(poly)
    ax.plot([cx + w / 2 - fold, cx + w / 2 - fold, cx + w / 2], [cy + h / 2, cy + h / 2 - fold, cy + h / 2 - fold], color=edge, lw=1.0, zorder=3)
    if sub:
        ax.text(cx, cy + h * 0.14, title, ha="center", va="center", fontsize=ts, fontweight="bold", color=BLACK, zorder=4)
        ax.text(cx, cy - h * 0.20, sub, ha="center", va="center", fontsize=ss, color=DARK_GRAY, zorder=4)
    else:
        ax.text(cx, cy, title, ha="center", va="center", fontsize=ts, fontweight="bold", color=BLACK, zorder=4)


def _diamond(ax: plt.Axes, cx: float, cy: float, w: float, h: float, label: str, fill: str = WHITE, ts: float = 8.2) -> None:
    pts = [(cx, cy + h / 2), (cx + w / 2, cy), (cx, cy - h / 2), (cx - w / 2, cy)]
    poly = patches.Polygon(pts, closed=True, facecolor=fill, edgecolor=BLACK, lw=1.25, zorder=2)
    ax.add_patch(poly)
    ax.text(cx, cy, label, ha="center", va="center", fontsize=ts, fontweight="bold", color=BLACK, zorder=3)


def _arrow(ax: plt.Axes, x1: float, y1: float, x2: float, y2: float, ls: str = "-", rad: float = 0.0) -> None:
    ax.annotate(
        "",
        xy=(x2, y2),
        xytext=(x1, y1),
        arrowprops={"arrowstyle": "-|>,head_width=0.30,head_length=0.48", "color": BLACK, "lw": 1.2, "linestyle": ls, "connectionstyle": f"arc3,rad={rad}"},
        zorder=1,
    )


def render_diagrams() -> None:
    # Figure 1: Embedding vs Referencing (clean publication color palette)
    fig, ax = plt.subplots(figsize=(9.8, 4.9))
    ax.set_xlim(0, 1)
    ax.set_ylim(0, 1)
    ax.axis("off")
    ax.text(0.5, 0.95, "Conceptual Comparison: Referencing vs. Embedding (Customer and Orders)", ha="center", va="center", fontsize=10.8, fontweight="bold")

    teal_edge, teal_bg = "#0F766E", "#EEF8F6"
    blue_edge, blue_bg = "#1D4ED8", "#EFF6FF"

    ax.add_patch(patches.Rectangle((0.03, 0.04), 0.44, 0.85, facecolor=teal_bg, edgecolor=teal_edge, lw=1.3, zorder=0))
    ax.text(0.25, 0.84, "Option A: Referencing (Normalized Collections)", ha="center", va="center", fontsize=9.4, fontweight="bold", color=teal_edge)
    _rect(ax, 0.25, 0.68, 0.36, 0.19, "customers collection", '{ _id: 101, name: "Anita", city: "Chennai" }', fill=WHITE, edge=teal_edge, ts=8.6, ss=7.4)
    _rect(ax, 0.25, 0.38, 0.36, 0.22, "orders collection", '{ _id: 5001, cust_id: 101, total: 1200 }\n{ _id: 5002, cust_id: 101, total: 850 }', fill=WHITE, edge=teal_edge, ts=8.6, ss=7.2)
    _arrow(ax, 0.25, 0.492, 0.25, 0.583)
    ax.text(0.27, 0.538, "FK: cust_id", ha="left", va="center", fontsize=7.6, fontweight="bold", color=teal_edge)
    ax.text(0.25, 0.14, "Pros: Compact docs, isolated updates, zero duplication.\nCons: Reads require cross-collection $lookup joins.", ha="center", va="center", fontsize=7.8, bbox={"boxstyle": "square,pad=0.35", "facecolor": WHITE, "edgecolor": teal_edge, "lw": 0.9})

    ax.add_patch(patches.Rectangle((0.53, 0.04), 0.44, 0.85, facecolor=blue_bg, edgecolor=blue_edge, lw=1.3, zorder=0))
    ax.text(0.75, 0.84, "Option B: Embedding (Nested Subdocuments)", ha="center", va="center", fontsize=9.4, fontweight="bold", color=blue_edge)
    _doc_box(ax, 0.75, 0.53, 0.38, 0.46, "customers collection (embedded orders)", '{\n  _id: 101, name: "Anita", city: "Chennai",\n  orders: [\n    { order_id: 5001, total: 1200 },\n    { order_id: 5002, total: 850 }\n  ]\n}', fill=WHITE, edge=blue_edge, ts=8.6, ss=7.4)
    ax.text(0.75, 0.14, "Pros: Single-round-trip read without $lookup.\nCons: Document bloat, update amplification, 16 MiB risk.", ha="center", va="center", fontsize=7.8, bbox={"boxstyle": "square,pad=0.35", "facecolor": WHITE, "edgecolor": blue_edge, "lw": 0.9})
    _save(fig, "final_fig01_embed_vs_ref")

    # Figure 2: Complete Project Methodology (12 stages, two-row + feedback)
    fig, ax = plt.subplots(figsize=(10.6, 5.2))
    ax.set_xlim(0, 1)
    ax.set_ylim(0, 1)
    ax.axis("off")
    ax.text(0.5, 0.95, "Complete Workload-Driven Schema Design and Adaptive Migration Methodology", ha="center", va="center", fontsize=11.0, fontweight="bold")

    xs = np.linspace(0.085, 0.915, 6)
    row1 = [
        ("cyl", "Relational\nMySQL DB", LIGHT_GRAY),
        ("rect", "Schema &\nRel Analysis", WHITE),
        ("doc", "SQL Query\nLog Capture", TINT_GRAY),
        ("rect", "Apache Spark\nMining", LIGHT_GRAY),
        ("doc", "Relationship\nProfiles", TINT_GRAY),
        ("rect", "Baseline\nDesign (B1-B5)", WHITE),
    ]
    row2 = [
        ("rect", "Adaptive\nRe-Decision", LIGHT_GRAY),
        ("rect", "Controlled\nBenchmarking", WHITE),
        ("rect", "Differential\nVerification", TINT_GRAY),
        ("cyl", "MongoDB\nMigration", LIGHT_GRAY),
        ("diam", "BSON\nFeasibility", WHITE),
        ("rect", "Multi-Objective\nOptimization", LIGHT_GRAY),
    ]
    for i, (kind, lbl, fl) in enumerate(row1):
        if kind == "cyl":
            _cylinder(ax, xs[i], 0.70, 0.132, 0.22, lbl, fill=fl, ts=8.0)
        elif kind == "doc":
            _doc_box(ax, xs[i], 0.70, 0.132, 0.21, lbl, fill=fl, ts=8.0)
        else:
            _rect(ax, xs[i], 0.70, 0.132, 0.20, lbl, fill=fl, ts=8.0)
        if i < 5:
            _arrow(ax, xs[i] + 0.068, 0.70, xs[i + 1] - 0.068, 0.70)

    _arrow(ax, xs[-1], 0.598, xs[-1], 0.432)

    for i, (kind, lbl, fl) in enumerate(row2):
        if kind == "cyl":
            _cylinder(ax, xs[i], 0.32, 0.132, 0.22, lbl, fill=fl, ts=8.0)
        elif kind == "diam":
            _diamond(ax, xs[i], 0.32, 0.145, 0.24, lbl, fill=fl, ts=7.8)
        else:
            _rect(ax, xs[i], 0.32, 0.132, 0.20, lbl, fill=fl, ts=8.0)
        if i > 0:
            _arrow(ax, xs[i] - 0.068, 0.32, xs[i - 1] + 0.068, 0.32)

    # Dashed feedback loop from Adaptive Re-Decision back to Schema / Optimization
    ax.plot([xs[0], xs[0], xs[-1]], [0.218, 0.10, 0.10], color=BLACK, lw=1.0, ls="--", zorder=1)
    _arrow(ax, xs[-1], 0.10, xs[-1], 0.218, ls="--")
    ax.text(0.50, 0.125, "Drift Triggered Re-Optimization Feedback (If Break-Even Satisfied)", ha="center", va="center", fontsize=8.0, style="italic")
    _save(fig, "final_fig02_methodology")

    # Figure 3: Cost-Based Schema Optimization (Inputs -> Process -> Decision -> Output)
    fig, ax = plt.subplots(figsize=(9.6, 5.2))
    ax.set_xlim(0, 1)
    ax.set_ylim(0, 1)
    ax.axis("off")
    ax.text(0.5, 0.95, "Cost-Based Schema Optimization and BSON Feasibility Screening", ha="center", va="center", fontsize=11.0, fontweight="bold")

    _rect(ax, 0.18, 0.80, 0.24, 0.12, "Schema Graph", "Tables, PK/FK, Cycles", fill=TINT_GRAY, ts=8.4)
    _doc_box(ax, 0.50, 0.80, 0.24, 0.12, "Workload Profile", "Mined Freq & R/W Mix", fill=TINT_GRAY, ts=8.4)
    _rect(ax, 0.82, 0.80, 0.24, 0.12, "Cost Model", "NNLS Rates & Weights", fill=TINT_GRAY, ts=8.4)
    for x0 in (0.18, 0.50, 0.82):
        _arrow(ax, x0, 0.738, 0.50, 0.672)

    _rect(ax, 0.50, 0.61, 0.42, 0.11, "Candidate Generation & Beam Search", "Evaluate R, W, D, S Scores (Width B = 32)", fill=LIGHT_GRAY, ts=8.5)
    _arrow(ax, 0.50, 0.553, 0.50, 0.495)
    _diamond(ax, 0.50, 0.38, 0.32, 0.22, "BSON <= 16 MiB &\n2.0x Growth Feasible?", fill=WHITE, ts=8.1)

    # Rejection & Repair path
    _arrow(ax, 0.662, 0.38, 0.78, 0.38, ls="--")
    _rect(ax, 0.87, 0.38, 0.18, 0.14, "Reject & Repair", "Prune Embed / Switch\nto Reference", fill=TINT_GRAY, ts=7.8, ss=6.9)
    ax.plot([0.87, 0.87, 0.712], [0.452, 0.61, 0.61], color=BLACK, lw=1.0, ls="--")
    _arrow(ax, 0.73, 0.61, 0.712, 0.61, ls="--")
    ax.text(0.71, 0.41, "NO", ha="center", va="bottom", fontsize=8.0, fontweight="bold")

    # Accepted path
    _arrow(ax, 0.50, 0.268, 0.50, 0.175)
    ax.text(0.47, 0.22, "YES", ha="right", va="center", fontsize=8.0, fontweight="bold")
    _doc_box(ax, 0.50, 0.11, 0.40, 0.12, "Best Feasible Schema Plan", "Lowest Cost Passing Exact BSON & Growth Gates", fill=LIGHT_GRAY, ts=8.6)
    _save(fig, "final_fig03_cost_optimization")

    # Figure 4: Migration Workflow (Bounded-memory spool)
    fig, ax = plt.subplots(figsize=(10.6, 4.4))
    ax.set_xlim(0, 1)
    ax.set_ylim(0, 1)
    ax.axis("off")
    ax.text(0.5, 0.94, "Sequential Bounded-Memory Migration Workflow (Stage A Spooling to Stage B Load)", ha="center", va="center", fontsize=10.8, fontweight="bold")

    ax.add_patch(patches.Rectangle((0.02, 0.10), 0.46, 0.75, facecolor=TINT_GRAY, edgecolor=BLACK, lw=1.0, ls="--", zorder=0))
    ax.text(0.25, 0.81, "Stage A: MySQL Active, MongoDB Stopped", ha="center", va="center", fontsize=8.4, fontweight="bold")
    ax.add_patch(patches.Rectangle((0.52, 0.10), 0.46, 0.75, facecolor=WHITE, edgecolor=BLACK, lw=1.0, ls="--", zorder=0))
    ax.text(0.75, 0.81, "Stage B: MySQL Stopped, MongoDB Active", ha="center", va="center", fontsize=8.4, fontweight="bold")

    _cylinder(ax, 0.10, 0.62, 0.12, 0.22, "MySQL\nSource", fill=LIGHT_GRAY, ts=8.0)
    _arrow(ax, 0.162, 0.62, 0.198, 0.62)
    _rect(ax, 0.265, 0.62, 0.13, 0.20, "PK-Ordered\nExtraction", "Streaming Batch", fill=WHITE, ts=7.8, ss=6.8)
    _arrow(ax, 0.332, 0.62, 0.368, 0.62)
    _rect(ax, 0.425, 0.62, 0.11, 0.20, "BSON\nBuilder", "19 SQL Types", fill=WHITE, ts=7.8, ss=6.8)

    _arrow(ax, 0.425, 0.518, 0.425, 0.392)
    _doc_box(ax, 0.36, 0.26, 0.22, 0.22, "Validated BSON Spool", "SHA-256 Disk Batches\n(Caps Peak RAM Usage)", fill=LIGHT_GRAY, ts=8.0, ss=6.9)
    _arrow(ax, 0.472, 0.26, 0.558, 0.26)

    _cylinder(ax, 0.63, 0.26, 0.14, 0.22, "MongoDB\nBulk Load", "Checkpointed", fill=LIGHT_GRAY, ts=7.8, ss=6.8)
    _arrow(ax, 0.63, 0.372, 0.63, 0.518)
    _rect(ax, 0.65, 0.62, 0.15, 0.20, "Index &\nValidators", "$jsonSchema", fill=TINT_GRAY, ts=7.8, ss=6.8)
    _arrow(ax, 0.727, 0.62, 0.778, 0.62)
    _rect(ax, 0.87, 0.62, 0.17, 0.20, "Integrity &\n$bsonSize Audit", "Spool Parity Check", fill=LIGHT_GRAY, ts=7.8, ss=6.8)
    _save(fig, "final_fig04_migration_workflow")

    # Figure 5: SQL/MQL Correctness Verification
    fig, ax = plt.subplots(figsize=(9.6, 4.4))
    ax.set_xlim(0, 1)
    ax.set_ylim(0, 1)
    ax.axis("off")
    ax.text(0.5, 0.94, "Differential SQL-vs.-Hand-Written-MQL Correctness Verification (Evaluated Cases)", ha="center", va="center", fontsize=10.6, fontweight="bold")

    _doc_box(ax, 0.15, 0.68, 0.20, 0.20, "SQL Result", "MySQL 8.4 Query", fill=TINT_GRAY, ts=8.4)
    _doc_box(ax, 0.15, 0.32, 0.20, 0.20, "MongoDB MQL Result", "Hand-Written MQL", fill=TINT_GRAY, ts=8.4)
    _arrow(ax, 0.252, 0.66, 0.348, 0.54)
    _arrow(ax, 0.252, 0.34, 0.348, 0.46)

    _rect(ax, 0.44, 0.50, 0.18, 0.24, "Typed\nCanonicalization", "Decimal, Float (1e-6),\nUTC, Null/Missing", fill=LIGHT_GRAY, ts=8.1, ss=7.0)
    _arrow(ax, 0.532, 0.50, 0.578, 0.50)
    _rect(ax, 0.66, 0.50, 0.16, 0.24, "Multiset /\nOrdering Compare", "Exact Bag & Limit\nTie-Pool Match", fill=WHITE, ts=8.0, ss=7.0)
    _arrow(ax, 0.742, 0.50, 0.778, 0.50)
    _diamond(ax, 0.85, 0.50, 0.14, 0.26, "Exact\nMatch?", fill=WHITE, ts=8.0)

    _arrow(ax, 0.85, 0.632, 0.85, 0.728)
    _rect(ax, 0.85, 0.81, 0.18, 0.12, "Equivalent", "6,175 / 6,175 Passed", fill=LIGHT_GRAY, ts=8.2, ss=7.0)
    _arrow(ax, 0.85, 0.368, 0.85, 0.262)
    _rect(ax, 0.85, 0.18, 0.18, 0.12, "Mismatch / Unsup.", "Debug or Document Limit", fill=WHITE, ts=8.0, ss=6.8)
    _save(fig, "final_fig05_correctness_gate")

    # Figure 6: Adaptive Schema Decision (Diamond gates + return loop)
    fig, ax = plt.subplots(figsize=(10.2, 4.8))
    ax.set_xlim(0, 1)
    ax.set_ylim(0, 1)
    ax.axis("off")
    ax.text(0.5, 0.94, "Workload-Drift Detection and Break-Even Adaptive Schema Decision", ha="center", va="center", fontsize=11.0, fontweight="bold")

    _rect(ax, 0.10, 0.66, 0.14, 0.18, "Workload\nMonitoring", "Windowed Logs", fill=LIGHT_GRAY, ts=8.0, ss=7.0)
    _arrow(ax, 0.172, 0.66, 0.218, 0.66)
    _diamond(ax, 0.29, 0.66, 0.14, 0.22, "Drift\nDetected?", fill=WHITE, ts=8.0)
    _arrow(ax, 0.362, 0.66, 0.418, 0.66)
    _rect(ax, 0.49, 0.66, 0.14, 0.18, "Candidate\nGeneration", "Beam Search", fill=TINT_GRAY, ts=8.0, ss=7.0)
    _arrow(ax, 0.562, 0.66, 0.608, 0.66)
    _rect(ax, 0.68, 0.66, 0.14, 0.18, "Empirical\nProbing", "3x Paired Runs", fill=TINT_GRAY, ts=8.0, ss=7.0)
    _arrow(ax, 0.752, 0.66, 0.798, 0.66)
    _diamond(ax, 0.88, 0.66, 0.16, 0.24, "Break-Even\nGate\n(BE <= H)?", fill=WHITE, ts=7.7)

    # NO -> KEEP CURRENT
    _arrow(ax, 0.83, 0.56, 0.62, 0.38)
    ax.text(0.70, 0.48, "NO (Avoid Churn)", ha="center", va="center", fontsize=7.8, fontweight="bold", bbox={"facecolor": WHITE, "edgecolor": "none", "pad": 1.5}, zorder=4)
    _rect(ax, 0.56, 0.29, 0.20, 0.16, "KEEP CURRENT", "Retain Existing Schema", fill=WHITE, ts=8.4, ss=7.2)

    # YES -> SWITCH SCHEMA
    _arrow(ax, 0.88, 0.538, 0.88, 0.372)
    ax.text(0.90, 0.45, "YES", ha="left", va="center", fontsize=7.8, fontweight="bold")
    _rect(ax, 0.88, 0.29, 0.18, 0.16, "SWITCH SCHEMA", "Offline Transition", fill=LIGHT_GRAY, ts=8.2, ss=7.2)

    # Loop back to monitoring
    ax.plot([0.56, 0.56, 0.10], [0.208, 0.10, 0.10], color=BLACK, lw=1.0, ls="--")
    ax.plot([0.88, 0.88, 0.56], [0.208, 0.10, 0.10], color=BLACK, lw=1.0, ls="--")
    _arrow(ax, 0.10, 0.10, 0.10, 0.568, ls="--")
    ax.text(0.34, 0.125, "Return to Windowed Monitoring (With Cooldown Reset on Switch)", ha="center", va="center", fontsize=7.8, style="italic")
    _save(fig, "final_fig06_adaptive_decision")


def render_monochrome_charts(facts: dict) -> None:
    ds_list = ["northwind", "sakila", "tpch_sf001", "tpch_sf01"]
    x = np.arange(len(ds_list))
    w = 0.24

    # Monochrome baseline style: B1=solid dark gray, B2/B4=light gray + /// hatch, B5=white + ... hatch
    style_b1 = {"color": "#333333", "edgecolor": BLACK, "linewidth": 0.9, "hatch": ""}
    style_b2 = {"color": "#D9D9D9", "edgecolor": BLACK, "linewidth": 0.9, "hatch": "///"}
    style_b5 = {"color": "#FFFFFF", "edgecolor": BLACK, "linewidth": 0.9, "hatch": "..."}

    # Chart 1: SQL Workload Operations by Dataset
    runs = facts["parsing_audit"]["runs"]
    mixes = ["read_heavy_fitting", "balanced_fitting", "write_heavy_fitting", "analytical_fitting", "read_heavy_heldout"]
    mix_labels = ["Read-Heavy (Fit)", "Balanced (Fit)", "Write-Heavy (Fit)", "Analytical (Fit)", "Read-Heavy (Held-Out)"]
    mix_styles = [
        {"color": "#262626", "hatch": ""},
        {"color": "#737373", "hatch": ""},
        {"color": "#BFBFBF", "hatch": "///"},
        {"color": "#E6E6E6", "hatch": "..."},
        {"color": "#FFFFFF", "hatch": "xxx"},
    ]
    fig, ax = plt.subplots(figsize=(8.6, 3.8))
    mw = 0.15
    for idx, (m, ml, st) in enumerate(zip(mixes, mix_labels, mix_styles)):
        vals = [next((int(r["spark_parsed_count"]) for r in runs if r["dataset"] == d and r["workload_tag"] == m), 0) for d in ["sakila", "northwind", "tpch_sf001", "tpch_sf01"]]
        ax.bar(x + (idx - 2) * mw, vals, mw, label=ml, color=st["color"], edgecolor=BLACK, hatch=st["hatch"], lw=0.8)
    ax.set_xticks(x)
    ax.set_xticklabels(["Sakila", "Northwind", "TPC-H SF 0.01", "TPC-H SF 0.1"], fontsize=9.2)
    ax.set_ylabel("Parsed SQL Operations", fontsize=9.2)
    ax.set_ylim(0, 1260)
    ax.set_title("Mined SQL Workload Operations Across Datasets (12,760 Total Operations)", fontsize=10.2, fontweight="bold")
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)
    ax.legend(frameon=True, facecolor=WHITE, edgecolor=BLACK, fontsize=7.6, ncol=3, loc="upper right")
    _save(fig, "final_chart01_workload_ops")

    # Chart 2: Baseline Latency Comparison (p50 wall time in seconds)
    bm = facts["bm_heldout"]
    def _p50(d: str, s: str) -> float:
        return next(float(r["p50_ms"]) / 1000.0 for r in bm if r["dataset"] == d and r["strategy_id"] == s)

    fig, ax = plt.subplots(figsize=(8.6, 4.0))
    b1 = ax.bar(x - w, [_p50(d, "B1") for d in ds_list], w, label="B1 (Reconstructed Base Paper)", **style_b1)
    b2 = ax.bar(x, [_p50(d, "B2") for d in ds_list], w, label="B2 / B4 (Normalized Reference)", **style_b2)
    b5 = ax.bar(x + w, [_p50(d, "B5") for d in ds_list], w, label="B5 (Proposed Hybrid)", **style_b5)
    for bars in (b1, b2, b5):
        for rect in bars:
            v = rect.get_height()
            ax.text(rect.get_x() + rect.get_width() / 2, v + 4, f"{v:.1f}s", ha="center", va="bottom", fontsize=7.5)
    ax.set_xticks(x)
    ax.set_xticklabels(["Northwind\n(300 ops)", "Sakila\n(300 ops)", "TPC-H SF 0.01\n(300 ops)", "TPC-H SF 0.1\n(180 ops)"], fontsize=8.8)
    ax.set_ylabel("Median Held-Out Wall Latency (s)", fontsize=9.2)
    ax.set_ylim(0, 355)
    ax.set_title("Held-Out Workload Median Latency Comparison (n = 10 Paired Blocks)", fontsize=10.2, fontweight="bold")
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)
    ax.legend(frameon=True, facecolor=WHITE, edgecolor=BLACK, fontsize=8.0, loc="upper left")
    _save(fig, "final_chart02_baseline_latency")

    # Chart 3: Exact BSON Storage Comparison (MiB, log scale to keep Northwind visible)
    sg = facts["bm_storage"]
    fig, ax = plt.subplots(figsize=(8.6, 4.0))
    v1 = [float(next(r for r in sg if r["dataset"] == d and r["reference_strategy"] == "B1")["ref_exact_bson_bytes"]) / (1024**2) for d in ds_list]
    v2 = [float(next(r for r in sg if r["dataset"] == d and r["reference_strategy"] == "B2")["ref_exact_bson_bytes"]) / (1024**2) for d in ds_list]
    v5 = [float(next(r for r in sg if r["dataset"] == d and r["reference_strategy"] == "B1")["cand_exact_bson_bytes"]) / (1024**2) for d in ds_list]
    b1 = ax.bar(x - w, v1, w, label="B1 (Reconstructed Base Paper)", **style_b1)
    b2 = ax.bar(x, v2, w, label="B2 / B4 (Normalized Reference)", **style_b2)
    b5 = ax.bar(x + w, v5, w, label="B5 (Proposed Hybrid)", **style_b5)
    ax.set_yscale("log")
    ax.set_ylim(0.5, 3000)
    for bars in (b1, b2, b5):
        for rect in bars:
            v = rect.get_height()
            ax.text(rect.get_x() + rect.get_width() / 2, v * 1.15, f"{v:.1f}", ha="center", va="bottom", fontsize=7.3)
    ax.set_xticks(x)
    ax.set_xticklabels(["Northwind", "Sakila", "TPC-H SF 0.01", "TPC-H SF 0.1"], fontsize=9.0)
    ax.set_ylabel("Exact Logical BSON Size (MiB, log scale)", fontsize=9.2)
    ax.set_title("Exact Logical BSON Footprint Comparison Across Strategies", fontsize=10.2, fontweight="bold")
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)
    ax.legend(frameon=True, facecolor=WHITE, edgecolor=BLACK, fontsize=8.0, loc="upper left")
    _save(fig, "final_chart03_bson_storage")

    # Chart 4: Migration Duration Comparison (n=3 actual SD)
    mig = facts["bm_migration"]
    def _mig(d: str, k: str) -> tuple[float, float]:
        r = next(row for row in mig if row["dataset"] == d and k in row["physical_target_id"])
        return float(r["mean_total_s"]), float(r["std_total_s"])

    fig, ax = plt.subplots(figsize=(8.6, 4.0))
    for off, key, lbl, st in [
        (-w, "_b1_", "B1 (Reconstructed Base Paper)", style_b1),
        (0.0, "_b2", "B2 / B4 (Normalized Reference)", style_b2),
        (w, "_b5_", "B5 (Proposed Hybrid)", style_b5),
    ]:
        ms = [_mig(d, key)[0] for d in ds_list]
        sds = [_mig(d, key)[1] for d in ds_list]
        rects = ax.bar(x + off, ms, w, yerr=sds, capsize=3, error_kw={"ecolor": BLACK, "lw": 1.0}, label=lbl, **st)
        for rect, val, sd in zip(rects, ms, sds):
            ax.text(rect.get_x() + rect.get_width() / 2, val + sd + 16, f"{val:.1f}s", ha="center", va="bottom", fontsize=7.3)
    ax.set_xticks(x)
    ax.set_xticklabels(["Northwind", "Sakila", "TPC-H SF 0.01", "TPC-H SF 0.1"], fontsize=9.0)
    ax.set_ylabel("Mean Migration Time (s, n = 3 Repetitions)", fontsize=9.2)
    ax.set_ylim(0, 1020)
    ax.set_title("Sequential Staged Migration Duration (Mean +/- Sample SD, n = 3)", fontsize=10.2, fontweight="bold")
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)
    ax.legend(frameon=True, facecolor=WHITE, edgecolor=BLACK, fontsize=8.0, loc="upper left")
    _save(fig, "final_chart04_migration_duration")

    # Chart 5: Adaptive Query Time vs Total End-to-End Time & Projected Break-Even
    sva = facts["ad_sva"]
    be = facts["ad_be"]
    fig, axes = plt.subplots(1, 2, figsize=(9.6, 3.8))
    ax1 = axes[0]
    cats = ["Static\nQuery Only", "Adaptive\nQuery Only", "Adaptive\nEnd-to-End"]
    vals = [
        float(sva["static_query_execution_ms"]) / 1000.0,
        float(sva["adaptive_query_execution_ms"]) / 1000.0,
        float(sva["adaptive_end_to_end_ms"]) / 1000.0,
    ]
    bars = ax1.bar(cats, vals, width=0.50, color=["#D9D9D9", "#FFFFFF", "#333333"], edgecolor=BLACK, hatch=["", "///", ""], lw=0.9)
    for b, v in zip(bars, vals):
        ax1.text(b.get_x() + b.get_width() / 2, v + 1.4, f"{v:.2f}s", ha="center", va="bottom", fontsize=8.0, fontweight="bold")
    ax1.set_ylim(0, 78)
    ax1.set_ylabel("Elapsed Time (s)", fontsize=9.0)
    ax1.set_title("Observed 6-Window Northwind Cost", fontsize=9.6, fontweight="bold")
    ax1.spines["top"].set_visible(False)
    ax1.spines["right"].set_visible(False)

    ax2 = axes[1]
    hs = np.arange(0, 26)
    cost_mo = (float(be["migration_cost_m_ms"]) + float(be["switching_overhead_o_ms"])) / 1000.0
    g_cons = float(be["g_conservative_ms_per_window"]) / 1000.0
    g_nom = float(be["g_nominal_ms_per_window"]) / 1000.0
    ax2.plot(hs, hs * g_cons - cost_mo, color=BLACK, lw=1.8, ls="-", marker="o", markevery=5, markersize=4.5, label=f"Conservative (BE = {be['break_even_conservative_windows']} win)")
    ax2.plot(hs, hs * g_nom - cost_mo, color=DARK_GRAY, lw=1.6, ls="--", marker="s", markevery=5, markersize=4.5, label=f"Nominal (BE = {be['break_even_nominal_windows']} win)")
    ax2.axhline(0.0, color=BLACK, lw=0.9, ls=":")
    ax2.axvline(18, color=MID_GRAY, lw=1.1, ls="-.")
    ax2.set_xlabel("Post-Switch Horizon (Windows)", fontsize=8.8)
    ax2.set_ylabel("Projected Cumulative Net Savings (s)", fontsize=8.8)
    ax2.set_title("Projected Break-Even Curve (Northwind)", fontsize=9.6, fontweight="bold")
    ax2.spines["top"].set_visible(False)
    ax2.spines["right"].set_visible(False)
    ax2.legend(frameon=True, facecolor=WHITE, edgecolor=BLACK, fontsize=7.6, loc="lower right")
    _save(fig, "final_chart05_adaptive_cost")


def main() -> None:
    facts = load_all_verified_facts()
    render_diagrams()
    render_monochrome_charts(facts)
    print("FINAL_MONOCHROME_FIGURES:", len(list(OUT_DIR.glob("final_*.png"))))


if __name__ == "__main__":
    main()
