"""Throughput, speedup, reduction percentages & geometric mean helpers (Phase 8 — Sections 14, 19)."""
from __future__ import annotations

import math


def compute_throughput_ops_per_sec(total_ops: int, wall_ms: float) -> float:
    if total_ops <= 0 or wall_ms <= 0.0:
        return 0.0
    return round(total_ops / (wall_ms / 1000.0), 4)


def compute_speedup(baseline_latency_ms: float, candidate_latency_ms: float) -> float:
    """Latency speedup = baseline / candidate (>1 means candidate faster; <1 means slower)."""
    if baseline_latency_ms <= 0.0 or candidate_latency_ms <= 0.0:
        raise ValueError("Latencies must be strictly positive for speedup calculation.")
    return baseline_latency_ms / candidate_latency_ms


def compute_latency_reduction_pct(baseline_latency_ms: float, candidate_latency_ms: float) -> float:
    """Positive % means candidate reduced latency; negative % means candidate degraded latency."""
    if baseline_latency_ms <= 0.0:
        raise ValueError("baseline_latency_ms must be > 0.")
    return ((baseline_latency_ms - candidate_latency_ms) / baseline_latency_ms) * 100.0


def compute_throughput_improvement_pct(baseline_ops_s: float, candidate_ops_s: float) -> float:
    if baseline_ops_s <= 0.0:
        raise ValueError("baseline_ops_s must be > 0.")
    return ((candidate_ops_s - baseline_ops_s) / baseline_ops_s) * 100.0


def compute_storage_reduction_pct(baseline_bytes: float, candidate_bytes: float) -> float:
    if baseline_bytes <= 0.0:
        raise ValueError("baseline_bytes must be > 0.")
    return ((baseline_bytes - candidate_bytes) / baseline_bytes) * 100.0


def geometric_mean_positive(ratios: list[float]) -> float | None:
    if not ratios or any(r <= 0.0 for r in ratios):
        return None
    return math.exp(sum(math.log(r) for r in ratios) / len(ratios))
