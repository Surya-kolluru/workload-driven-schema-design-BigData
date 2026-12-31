"""Paired Wilcoxon tests, 10,000-resample paired-block bootstrap CIs & Holm-Bonferroni correction (Phase 8 — Section 20)."""
from __future__ import annotations

import numpy as np
from scipy.stats import wilcoxon

from schema_mig.benchmark.effect_sizes import (
    interpret_rank_biserial,
    paired_rank_biserial_correlation,
)
from schema_mig.benchmark.models import StatisticalComparisonRow
from schema_mig.benchmark.throughput import (
    compute_latency_reduction_pct,
    compute_speedup,
)


def holm_bonferroni_adjust(p_values: list[float | None]) -> list[float | None]:
    """Exact Holm-Bonferroni step-down adjustment within a family, preserving None entries."""
    valid_idx = [i for i, p in enumerate(p_values) if p is not None]
    m = len(valid_idx)
    out: list[float | None] = [None] * len(p_values)
    if m == 0:
        return out
    ordered = sorted(valid_idx, key=lambda i: float(p_values[i]))  # type: ignore[arg-type]
    running_max = 0.0
    for rank_0, idx in enumerate(ordered):
        adj = min(1.0, (m - rank_0) * float(p_values[idx]))  # type: ignore[arg-type]
        running_max = max(running_max, adj)
        out[idx] = round(running_max, 8)
    return out


def paired_block_bootstrap_ci(
    ref_vals: list[float],
    cand_vals: list[float],
    *,
    n_resamples: int = 10_000,
    ci_level: float = 0.95,
    seed: int = 20260802,
    percentile_method: str = "linear",
) -> tuple[float, float, float, float]:
    """Resample paired blocks together for median(ref-cand) and median(ref/cand) CIs."""
    n = len(ref_vals)
    if n == 0 or n != len(cand_vals):
        raise ValueError("Paired bootstrap requires equal non-empty ref and candidate lengths.")
    ref_a = np.asarray(ref_vals, dtype=np.float64)
    cand_a = np.asarray(cand_vals, dtype=np.float64)
    diff_a = ref_a - cand_a
    ratio_a = ref_a / cand_a

    rng = np.random.default_rng(seed)
    idx = rng.integers(0, n, size=(n_resamples, n))
    boot_diffs = np.median(diff_a[idx], axis=1)
    boot_ratios = np.median(ratio_a[idx], axis=1)

    alpha = (1.0 - ci_level) / 2.0
    dl, dh = np.percentile(boot_diffs, [alpha * 100.0, (1.0 - alpha) * 100.0], method=percentile_method)
    rl, rh = np.percentile(boot_ratios, [alpha * 100.0, (1.0 - alpha) * 100.0], method=percentile_method)
    return float(dl), float(dh), float(rl), float(rh)


def evaluate_paired_comparison(
    *,
    comparison_family: str,
    dataset: str,
    workload_id: str,
    reference_strategy: str,
    candidate_strategy: str,
    ref_block_ms: list[float],
    cand_block_ms: list[float],
    n_resamples: int = 10_000,
    ci_level: float = 0.95,
    seed: int = 20260802,
    alpha: float = 0.05,
    percentile_method: str = "linear",
    is_exploratory: bool = False,
    excluded_reused_note: str = "",
) -> StatisticalComparisonRow:
    """Compute exact paired Wilcoxon signed-rank test, paired-block bootstrap 95% CI, and r_rb."""
    if len(ref_block_ms) != len(cand_block_ms) or not ref_block_ms:
        raise ValueError("Paired comparison requires matched non-empty block vectors.")
    n = len(ref_block_ms)
    diffs = [r - c for r, c in zip(ref_block_ms, cand_block_ms, strict=True)]
    nonzero = [d for d in diffs if d != 0.0]

    ref_med = float(np.median(np.asarray(ref_block_ms, dtype=np.float64)))
    cand_med = float(np.median(np.asarray(cand_block_ms, dtype=np.float64)))
    med_diff = float(np.median(np.asarray(diffs, dtype=np.float64)))
    ratios = [compute_speedup(r, c) for r, c in zip(ref_block_ms, cand_block_ms, strict=True)]
    med_speedup = float(np.median(np.asarray(ratios, dtype=np.float64)))
    lat_red_pct = compute_latency_reduction_pct(ref_med, cand_med)

    dl, dh, rl, rh = paired_block_bootstrap_ci(
        ref_block_ms,
        cand_block_ms,
        n_resamples=n_resamples,
        ci_level=ci_level,
        seed=seed,
        percentile_method=percentile_method,
    )
    r_rb = paired_rank_biserial_correlation(diffs)
    mag = interpret_rank_biserial(r_rb)

    stat_val: float | None = None
    p_val: float | None = None
    test_note = ""
    if len(nonzero) == 0:
        test_note = "ALL_ZERO_DIFFERENCES: Wilcoxon undefined; no p-value fabricated."
    elif len(nonzero) < 5:
        try:
            w = wilcoxon(nonzero, alternative="two-sided", method="exact")
            stat_val = float(w.statistic)
            p_val = float(w.pvalue)
            test_note = f"LOW_NONZERO_N({len(nonzero)}): exact Wilcoxon computed; interpret cautiously."
        except ValueError as exc:
            test_note = f"INSUFFICIENT_NONZERO_DIFFS({len(nonzero)}): {exc}"
    else:
        w = wilcoxon(diffs, alternative="two-sided", zero_method="wilcox")
        stat_val = float(w.statistic)
        p_val = float(w.pvalue)

    if med_diff > 0:
        direction = f"{candidate_strategy}_FASTER"
    elif med_diff < 0:
        direction = f"{reference_strategy}_FASTER"
    else:
        direction = "TIE"

    sig = (p_val is not None and p_val < alpha)
    interp = (
        f"{direction} (median Δ={med_diff:.2f} ms, speedup={med_speedup:.4f}×, r_rb={r_rb if r_rb is None else round(r_rb, 3)}, "
        f"raw p={p_val if p_val is None else f'{p_val:.6f}'})"
    )
    return StatisticalComparisonRow(
        comparison_family=comparison_family,
        dataset=dataset,
        workload_id=workload_id,
        reference_strategy=reference_strategy,
        candidate_strategy=candidate_strategy,
        n_independent_blocks=n,
        n_nonzero_diffs=len(nonzero),
        reference_median_ms=round(ref_med, 4),
        candidate_median_ms=round(cand_med, 4),
        median_paired_diff_ms=round(med_diff, 4),
        median_paired_speedup=round(med_speedup, 4),
        latency_reduction_pct=round(lat_red_pct, 4),
        ci_95_diff_low_ms=round(dl, 4),
        ci_95_diff_high_ms=round(dh, 4),
        ci_95_speedup_low=round(rl, 4),
        ci_95_speedup_high=round(rh, 4),
        wilcoxon_statistic=None if stat_val is None else round(stat_val, 4),
        raw_p_value=None if p_val is None else round(p_val, 8),
        holm_adjusted_p_value=None,
        rank_biserial_r=None if r_rb is None else round(r_rb, 4),
        direction=direction,
        practical_magnitude=mag,
        statistically_significant=sig,
        interpretation=interp,
        test_note=test_note,
        bootstrap_resamples=n_resamples,
        is_exploratory=is_exploratory,
        excluded_reused_note=excluded_reused_note,
    )


def apply_holm_within_families(rows: list[StatisticalComparisonRow], *, alpha: float = 0.05) -> list[StatisticalComparisonRow]:
    by_fam: dict[str, list[int]] = {}
    for idx, r in enumerate(rows):
        by_fam.setdefault(r.comparison_family, []).append(idx)
    out = list(rows)
    for indices in by_fam.values():
        adj = holm_bonferroni_adjust([out[i].raw_p_value for i in indices])
        for i, ap in zip(indices, adj, strict=True):
            sig = (ap is not None and ap < alpha)
            out[i] = out[i].model_copy(update={"holm_adjusted_p_value": ap, "statistically_significant": sig})
    return out
