"""Exact nonparametric effect sizes: paired rank-biserial correlation & Cliff's delta (Phase 8 — Section 20)."""
from __future__ import annotations

from scipy.stats import rankdata


def paired_rank_biserial_correlation(diffs: list[float]) -> float | None:
    """Paired rank-biserial correlation r_rb = (W+ - W-) / (W+ + W-) on nonzero paired diffs (baseline - candidate).

    Positive r_rb means `baseline > candidate` (candidate faster / lower latency).
    Returns None when zero nonzero differences exist.
    """
    nz = [d for d in diffs if d != 0.0]
    if not nz:
        return None
    abs_vals = [abs(d) for d in nz]
    ranks = rankdata(abs_vals, method="average")
    w_pos = sum(float(r) for d, r in zip(nz, ranks, strict=True) if d > 0.0)
    w_neg = sum(float(r) for d, r in zip(nz, ranks, strict=True) if d < 0.0)
    total = w_pos + w_neg
    if total == 0.0:
        return None
    return (w_pos - w_neg) / total


def cliffs_delta(group_a: list[float], group_b: list[float]) -> float | None:
    """Independent-sample Cliff's delta = (#(a>b) - #(a<b)) / (n_a * n_b)."""
    na, nb = len(group_a), len(group_b)
    if na == 0 or nb == 0:
        return None
    gt = 0
    lt = 0
    for a in group_a:
        for b in group_b:
            if a > b:
                gt += 1
            elif a < b:
                lt += 1
    return (gt - lt) / (na * nb)


def interpret_rank_biserial(r_rb: float | None) -> str:
    if r_rb is None:
        return "UNDEFINED_ZERO_DIFF"
    a = abs(r_rb)
    if a < 0.147:
        return "NEGLIGIBLE"
    if a < 0.33:
        return "SMALL"
    if a < 0.474:
        return "MEDIUM"
    return "LARGE"
