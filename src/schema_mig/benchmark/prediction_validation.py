"""Frozen Phase 5 cost-model predictions vs. actual Phase 8 observations (Phase 8 — Section 22)."""
from __future__ import annotations

import math
from typing import Any

import numpy as np
from scipy.stats import kendalltau, spearmanr


def compute_rank_agreement(predicted: list[float], observed: list[float]) -> dict[str, Any]:
    """Evaluate Spearman rho, Kendall tau, and pairwise concordant ranking fraction (lower = better)."""
    n = len(predicted)
    if n < 2 or n != len(observed):
        return {"n": n, "spearman_rho": None, "spearman_p": None, "kendall_tau": None, "pairwise_agreement": None}
    sr = spearmanr(predicted, observed)
    kt = kendalltau(predicted, observed)
    conc = 0
    total = 0
    for i in range(n):
        for j in range(i + 1, n):
            dp = predicted[i] - predicted[j]
            do = observed[i] - observed[j]
            if dp == 0.0 and do == 0.0:
                conc += 1
                total += 1
            elif dp != 0.0 and do != 0.0:
                if (dp > 0) == (do > 0):
                    conc += 1
                total += 1
    return {
        "n": n,
        "spearman_rho": None if math.isnan(float(sr.statistic)) else round(float(sr.statistic), 4),
        "spearman_p": None if math.isnan(float(sr.pvalue)) else round(float(sr.pvalue), 6),
        "kendall_tau": None if math.isnan(float(kt.statistic)) else round(float(kt.statistic), 4),
        "pairwise_agreement": round(conc / total, 4) if total > 0 else None,
    }


def compute_error_metrics(predicted: list[float], observed: list[float]) -> dict[str, float | None]:
    """Compute MAE, RMSE, and mean relative error strictly when predicted & observed share identical units."""
    if not predicted or len(predicted) != len(observed):
        return {"mae": None, "rmse": None, "mean_rel_err": None}
    p = np.asarray(predicted, dtype=np.float64)
    o = np.asarray(observed, dtype=np.float64)
    err = p - o
    mae = float(np.mean(np.abs(err)))
    rmse = float(np.sqrt(np.mean(err**2)))
    nz = np.abs(o) > 0.0
    mre = float(np.mean(np.abs(err[nz]) / np.abs(o[nz]))) if np.any(nz) else None
    return {
        "mae": round(mae, 4),
        "rmse": round(rmse, 4),
        "mean_rel_err": None if mre is None else round(mre, 4),
    }
