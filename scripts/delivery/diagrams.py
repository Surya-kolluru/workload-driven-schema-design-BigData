"""Render 5 publication-grade architectural diagrams using matplotlib for DOCX/PDF parity."""
from __future__ import annotations

from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import FancyBboxPatch


def _box(
    ax: plt.Axes,
    x: float,
    y: float,
    w: float,
    h: float,
    text: str,
    *,
    fc: str = "#EAF2F8",
    ec: str = "#1B4F72",
    lw: float = 1.4,
    fontsize: float = 7.8,
    bold: bool = False,
) -> tuple[float, float, float, float]:
    patch = FancyBboxPatch(
        (x, y),
        w,
        h,
        boxstyle="round,pad=0.015,rounding_size=0.02",
        facecolor=fc,
        edgecolor=ec,
        linewidth=lw,
    )
    ax.add_patch(patch)
    ax.text(
        x + w / 2.0,
        y + h / 2.0,
        text,
        ha="center",
        va="center",
        fontsize=fontsize,
        fontweight="bold" if bold else "normal",
        color="#111111",
        family="DejaVu Sans",
    )
    return (x, y, w, h)


def _arrow(
    ax: plt.Axes,
    x1: float,
    y1: float,
    x2: float,
    y2: float,
    label: str = "",
    *,
    color: str = "#2C3E50",
    rad: float = 0.0,
    lx_off: float = 0.0,
    ly_off: float = 0.032,
    fontsize: float = 6.9,
) -> None:
    ax.annotate(
        "",
        xy=(x2, y2),
        xytext=(x1, y1),
        arrowprops={
            "arrowstyle": "-|>,head_width=0.32,head_length=0.5",
            "color": color,
            "lw": 1.35,
            "connectionstyle": f"arc3,rad={rad}",
        },
    )
    if label:
        mx = (x1 + x2) / 2.0 + lx_off
        my = (y1 + y2) / 2.0 + ly_off
        ax.text(
            mx,
            my,
            label,
            ha="center",
            va="center",
            fontsize=fontsize,
            color="#1F2D3D",
            family="DejaVu Sans",
            bbox={"boxstyle": "round,pad=0.14", "fc": "white", "ec": "none", "alpha": 0.92},
        )


def _save_fig(fig: plt.Figure, out_dir: Path, stem: str) -> None:
    for ext in ("png", "svg"):
        fig.savefig(out_dir / f"{stem}.{ext}", dpi=220, bbox_inches="tight", facecolor="white")
    plt.close(fig)


def render_architecture_diagrams(out_dir: Path) -> list[Path]:
    """Create 5 clean non-overlapping architecture diagrams (PNG + SVG) in out_dir."""
    out_dir.mkdir(parents=True, exist_ok=True)
    created: list[Path] = []

    # 1. Overall End-to-End System Architecture
    fig, ax = plt.subplots(figsize=(12.4, 5.4))
    ax.set_xlim(0, 1.0)
    ax.set_ylim(0, 1.0)
    ax.axis("off")
    ax.set_title("End-to-End Workload-Driven Schema Design System Architecture", fontsize=11.5, fontweight="bold", pad=10)

    _box(ax, 0.02, 0.62, 0.18, 0.25, "MySQL 8.4 LTS\nSource Relational DBs\n(Sakila, Northwind,\nTPC-H SF0.01 / SF0.1)", fc="#E8F8F5", ec="#117864", bold=True)
    _box(ax, 0.27, 0.62, 0.18, 0.25, "PySpark 3.5.8 Miner\n+ SQLGlot AST (N1)\n20 Capture Logs\n255 Rel Profiles", fc="#FEF9E7", ec="#9A7D0A")
    _box(ax, 0.52, 0.62, 0.19, 0.25, "Multi-Objective Beam\nOptimizer 2.0.0 (N2)\nNNLS Calibration +\nTemplate Accounting", fc="#EAF2F8", ec="#1B4F72")
    _box(ax, 0.78, 0.62, 0.19, 0.25, "BSON 16 MiB Gate (N3)\nExact bson.encode +\n2x Child Growth Check\nB1-B5 Frozen Plans", fc="#F5EEF8", ec="#6C3483")

    _box(ax, 0.02, 0.13, 0.19, 0.25, "Hand-Written MQL (N4)\n68 Templates + 4 Probes\n100% RE (6,175 Exec)\nB3 Refused Infeasible", fc="#FDEDEC", ec="#922B21")
    _box(ax, 0.27, 0.13, 0.19, 0.25, "Staged Spool Migrator\nStage A (D: Spool) ->\nStage B (MongoDB 8.0)\n$jsonSchema + Indexes", fc="#EBF5FB", ec="#21618C")
    _box(ax, 0.53, 0.13, 0.18, 0.25, "MongoDB 8.0.40\n20 Deployed Targets\n3.337M Docs, 2.51 GB\nBenchmarks V1.1", fc="#EAFAF1", ec="#1E8449", bold=True)
    _box(ax, 0.78, 0.13, 0.19, 0.25, "Adaptive Loop (N5)\nCausal JSD/RW Drift\n3x Empirical Probes\nBreak-Even Re-Decision", fc="#FEF5E7", ec="#B9770E")

    _arrow(ax, 0.205, 0.745, 0.265, 0.745, "logs", ly_off=0.04)
    _arrow(ax, 0.455, 0.745, 0.515, 0.745, "profiles", ly_off=0.04)
    _arrow(ax, 0.715, 0.745, 0.775, 0.745, "plans", ly_off=0.04)
    _arrow(ax, 0.85, 0.615, 0.365, 0.39, "frozen plans", rad=-0.08, lx_off=-0.14, ly_off=0.055)
    _arrow(ax, 0.465, 0.255, 0.525, 0.255, "load", ly_off=0.04)
    _arrow(ax, 0.215, 0.255, 0.265, 0.255, "gate", ly_off=0.04)
    _arrow(ax, 0.11, 0.615, 0.11, 0.39, "SQL ref", lx_off=0.05, ly_off=0.0)
    _arrow(ax, 0.53, 0.18, 0.215, 0.18, "MQL diff parity", ly_off=-0.045)
    _arrow(ax, 0.715, 0.255, 0.775, 0.255, "metrics", ly_off=0.04)
    _arrow(ax, 0.88, 0.39, 0.40, 0.615, "window drift stream", rad=0.14, lx_off=0.14, ly_off=-0.04)

    _save_fig(fig, out_dir, "arch_01_system_overview")
    created.append(out_dir / "arch_01_system_overview.png")

    # 2. Spark Log Mining & Calibration Pipeline
    fig, ax = plt.subplots(figsize=(12.2, 4.6))
    ax.set_xlim(0, 1.0)
    ax.set_ylim(0, 1.0)
    ax.axis("off")
    ax.set_title("Apache Spark SQL Log Mining & Leak-Free NNLS Calibration Pipeline", fontsize=11.5, fontweight="bold", pad=10)

    _box(ax, 0.02, 0.56, 0.18, 0.27, "MySQL general_log\n20 Runs / 12,760 Ops\ngeneral_log=OFF\nafter capture", fc="#E8F8F5", ec="#117864")
    _box(ax, 0.27, 0.56, 0.18, 0.27, "Log Filter & SQLGlot\nSecret Redaction\nAST Canonicalizer\n0 Dead Letters", fc="#FEF9E7", ec="#9A7D0A")
    _box(ax, 0.52, 0.56, 0.19, 0.27, "PySpark local[2]\nTemplate SHA-256\nJoin & R/W Aggregation\n255 Rel Profiles", fc="#EAF2F8", ec="#1B4F72")
    _box(ax, 0.78, 0.56, 0.19, 0.27, "Partition Leakage Guard\nDisjoint Fitting Split vs\nHeld-Out Schedules", fc="#FDEDEC", ec="#922B21")

    _box(ax, 0.15, 0.11, 0.27, 0.25, "Synthetic Mongo Calibration\nscipy.optimize.nnls (split=fit)\nUnreliable R^2 -> Fallback Const", fc="#F5EEF8", ec="#6C3483")
    _box(ax, 0.56, 0.11, 0.32, 0.25, "Fitting Inputs Manifest (v2.0.0)\nPer-Template Access Events\nReady for Global Beam Search", fc="#EAFAF1", ec="#1E8449", bold=True)

    _arrow(ax, 0.205, 0.695, 0.265, 0.695, "raw SQL", ly_off=0.04)
    _arrow(ax, 0.455, 0.695, 0.515, 0.695, "norm AST", ly_off=0.04)
    _arrow(ax, 0.715, 0.695, 0.775, 0.695, "parquet", ly_off=0.04)
    _arrow(ax, 0.875, 0.555, 0.72, 0.37, "fitting split only", lx_off=0.06, ly_off=0.01)
    _arrow(ax, 0.425, 0.235, 0.555, 0.235, "theta >= 0", ly_off=0.04)

    _save_fig(fig, out_dir, "arch_02_spark_cost_pipeline")
    created.append(out_dir / "arch_02_spark_cost_pipeline.png")

    # 3. Multi-Objective Beam Search & BSON Constraint Engine
    fig, ax = plt.subplots(figsize=(12.2, 4.8))
    ax.set_xlim(0, 1.0)
    ax.set_ylim(0, 1.0)
    ax.axis("off")
    ax.set_title("Template-Level Multi-Objective Beam Search & Exact BSON 16 MiB Filter", fontsize=11.5, fontweight="bold", pad=10)

    _box(ax, 0.02, 0.57, 0.19, 0.27, "Baseline Plans\nB1 (TMSDRDND Rec.)\nB2 (Struct Heuristic)\nB3 (Refused Cycles)\nB4 (Normalized Refs)", fc="#EBF5FB", ec="#21618C")
    _box(ax, 0.28, 0.57, 0.19, 0.27, "Beam Search (B=16)\nCoherence Validator\n(No Dangling Dup-Emb)\n9/9 Oracle Gap = 0.0", fc="#EAF2F8", ec="#1B4F72", bold=True)
    _box(ax, 0.54, 0.57, 0.19, 0.27, "Lossless Doc Builder\n19 SQL Types -> BSON\nDecimal128, UTC Date,\n__ref_* & Geometry", fc="#FEF9E7", ec="#9A7D0A")
    _box(ax, 0.79, 0.57, 0.19, 0.27, "Hard BSON Gate\nexact bson.encode\n<= 16,777,216 Bytes\nNest Depth <= 100", fc="#FDEDEC", ec="#922B21", bold=True)

    _box(ax, 0.24, 0.12, 0.26, 0.25, "Multi-Objective Cost C(c|W)\n0.25*R + 0.25*WA\n+ 0.25*Dup + 0.25*Stor\nSummed per Template", fc="#F5EEF8", ec="#6C3483")
    _box(ax, 0.60, 0.12, 0.36, 0.25, "Child 2x Growth & Schema Freeze\n16/16 B5 Plans Exact + Growth Verified\nFrozen Manifest + SHA-256 Fingerprints", fc="#EAFAF1", ec="#1E8449", bold=True)

    _arrow(ax, 0.215, 0.705, 0.275, 0.705, "seeds", ly_off=0.04)
    _arrow(ax, 0.375, 0.375, 0.375, 0.565, "score C(c|W)", lx_off=0.065, ly_off=0.0)
    _arrow(ax, 0.475, 0.705, 0.535, 0.705, "cand", ly_off=0.04)
    _arrow(ax, 0.735, 0.705, 0.785, 0.705, "docs", ly_off=0.04)
    _arrow(ax, 0.885, 0.565, 0.78, 0.375, "PASS (<= 16 MiB)", lx_off=0.07, ly_off=0.01)

    _save_fig(fig, out_dir, "arch_03_optimizer_bson_gate")
    created.append(out_dir / "arch_03_optimizer_bson_gate.png")

    # 4. Staged MySQL-to-MongoDB Migration & Differential Gate
    fig, ax = plt.subplots(figsize=(12.2, 4.8))
    ax.set_xlim(0, 1.0)
    ax.set_ylim(0, 1.0)
    ax.axis("off")
    ax.set_title("Sequential Staged Migration Engine & Differential Equivalence Gate (N4)", fontsize=11.5, fontweight="bold", pad=10)

    _box(ax, 0.02, 0.56, 0.19, 0.28, "Stage A: MySQL 8.4 ON\nMongoDB Stopped\ncatalog_ro Read-Only\nPre/Post Snap SHA256", fc="#E8F8F5", ec="#117864", bold=True)
    _box(ax, 0.28, 0.56, 0.19, 0.28, "D: BSON Batch Spool\n.bsonbatch + .meta.json\n2.506 GB Exact BSON\nStop MySQL After Spool", fc="#FEF9E7", ec="#9A7D0A")
    _box(ax, 0.54, 0.56, 0.19, 0.28, "Stage B: MongoDB ON\nmig_writer Scoped DBs\n$jsonSchema + Indexes\n$bsonSize == Spool", fc="#EBF5FB", ec="#21618C", bold=True)
    _box(ax, 0.79, 0.56, 0.19, 0.28, "Integrity & Recovery\n6.12M Refs (0 Broken)\n1.69M Dups (0 Drift)\n24/24 Fault Drills PASS", fc="#F5EEF8", ec="#6C3483")

    _box(ax, 0.12, 0.11, 0.31, 0.25, "Differential SQL/MQL Comparator\nDecimal128, UTC, NULL vs Missing,\nLIMIT Tie Pools | 26/26 Adversarial", fc="#FDEDEC", ec="#922B21")
    _box(ax, 0.54, 0.11, 0.38, 0.25, "Executed Correctness Benchmark Gate (N4)\n1,505 Reads + 350 Writes + 4,320 Held-Out\n6,175 Executed -> 100.0% Result Equivalence", fc="#EAFAF1", ec="#1E8449", bold=True)

    _arrow(ax, 0.215, 0.70, 0.275, 0.70, "stream", ly_off=0.04)
    _arrow(ax, 0.475, 0.70, 0.535, 0.70, "load", ly_off=0.04)
    _arrow(ax, 0.735, 0.70, 0.785, 0.70, "verify", ly_off=0.04)
    _arrow(ax, 0.635, 0.555, 0.435, 0.33, "MQL exec", lx_off=-0.04, ly_off=0.02)
    _arrow(ax, 0.115, 0.555, 0.22, 0.365, "SQL oracle", lx_off=-0.045, ly_off=0.0)
    _arrow(ax, 0.435, 0.235, 0.535, 0.235, "gate", ly_off=0.04)

    _save_fig(fig, out_dir, "arch_04_migration_equivalence_gate")
    created.append(out_dir / "arch_04_migration_equivalence_gate.png")

    # 5. Phase 9 Adaptive Drift & Break-Even Re-Decision Loop
    fig, ax = plt.subplots(figsize=(12.2, 4.9))
    ax.set_xlim(0, 1.0)
    ax.set_ylim(0, 1.0)
    ax.axis("off")
    ax.set_title("Causal Workload Drift Detection & Break-Even Re-Decision State Machine (N5)", fontsize=11.5, fontweight="bold", pad=10)

    _box(ax, 0.02, 0.59, 0.18, 0.25, "1. Live SQL Window (w)\nMySQL Capture (40 ops)\nPySpark Window Miner\nCausal Guard <= w", fc="#E8F8F5", ec="#117864")
    _box(ax, 0.27, 0.59, 0.20, 0.25, "2. Causal Drift Detector\nJSD_tmpl>0.14 |dRW|>0.25\nJSD_rel>0.12 | Persist k=2\nCooldown c=2 | F1=0.714", fc="#FEF9E7", ec="#9A7D0A")
    _box(ax, 0.54, 0.59, 0.19, 0.25, "3. Candidate Eval (2.0.0)\nDistinct Physical Layout?\n<=16 MiB & 2x Growth?\nFull MQL Support?", fc="#EAF2F8", ec="#1B4F72")
    _box(ax, 0.79, 0.59, 0.19, 0.25, "4. Paired Probes (W3)\n3x40 Ops Scratch DBs\nG_cons = min(cur-cand)\n= 2,295.13 ms/win", fc="#F5EEF8", ec="#6C3483")

    _box(ax, 0.57, 0.12, 0.37, 0.25, "5. Projected Break-Even & Offline Transition\nProjected BE_cons = ceil((M+O)/G_cons) = 18 <= H=20\nReconstruct Committed Writes -> Cutover / Safe Rollback", fc="#EAFAF1", ec="#1E8449", bold=True)
    _box(ax, 0.07, 0.12, 0.33, 0.25, "REJECT / KEEP_CURRENT\nIf Infeasible, Physically Equivalent,\nG_cons <= 0, or Projected BE > H", fc="#FDEDEC", ec="#922B21")

    _arrow(ax, 0.205, 0.715, 0.265, 0.715, "profile", ly_off=0.04)
    _arrow(ax, 0.475, 0.715, 0.535, 0.715, "W2", ly_off=0.04)
    _arrow(ax, 0.735, 0.715, 0.785, 0.715, "pass", ly_off=0.04)
    _arrow(ax, 0.885, 0.585, 0.76, 0.375, "G_cons, M+O", lx_off=0.065)
    _arrow(ax, 0.61, 0.585, 0.28, 0.375, "fail guard", rad=-0.06, lx_off=-0.04)
    _arrow(ax, 0.565, 0.245, 0.405, 0.245, "BE > H", ly_off=0.04)

    _save_fig(fig, out_dir, "arch_05_adaptive_loop")
    created.append(out_dir / "arch_05_adaptive_loop.png")
    return created
