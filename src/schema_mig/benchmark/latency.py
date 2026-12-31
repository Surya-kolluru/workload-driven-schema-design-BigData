"""Exact latency distribution statistics using frozen linear percentile method (Phase 8 — Section 5)."""
from __future__ import annotations

import math
from typing import Any

import numpy as np


def compute_latency_stats(
    values_ms: list[float],
    *,
    percentile_method: str = "linear",
    min_stable_p99_n: int = 100,
) -> dict[str, Any]:
    """Compute min, mean, p50, p95, p99, max, std (ddof=1 if n>=2), IQR, and sample-size caveats."""
    n = len(values_ms)
    if n == 0:
        return {
            "n": 0,
            "min_ms": None,
            "mean_ms": None,
            "p50_ms": None,
            "p95_ms": None,
            "p99_ms": None,
            "max_ms": None,
            "std_ms": None,
            "iqr_ms": None,
            "p99_stable": False,
            "percentile_method": percentile_method,
        }
    arr = np.asarray(values_ms, dtype=np.float64)
    p25, p50, p75, p95, p99 = np.percentile(arr, [25, 50, 75, 95, 99], method=percentile_method)
    std_v = float(np.std(arr, ddof=1)) if n >= 2 else 0.0
    return {
        "n": int(n),
        "min_ms": round(float(np.min(arr)), 4),
        "mean_ms": round(float(np.mean(arr)), 4),
        "p50_ms": round(float(p50), 4),
        "p95_ms": round(float(p95), 4),
        "p99_ms": round(float(p99), 4),
        "max_ms": round(float(np.max(arr)), 4),
        "std_ms": round(std_v if math.isfinite(std_v) else 0.0, 4),
        "iqr_ms": round(float(p75 - p25), 4),
        "p99_stable": bool(n >= min_stable_p99_n),
        "percentile_method": percentile_method,
    }
