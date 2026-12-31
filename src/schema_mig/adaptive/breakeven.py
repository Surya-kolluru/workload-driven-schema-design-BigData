"""Migration break-even analysis & conservative switch gating (Section 13)."""
from __future__ import annotations

import math
import statistics
from collections.abc import Sequence

from schema_mig.adaptive.models import BreakEvenResult, EmpiricalProbeResult

INFINITE_LABEL = "INFINITE_OR_NOT_APPLICABLE"


def compute_break_even_windows(
    *,
    g_ms_per_window: float,
    migration_cost_m_ms: float,
    switching_overhead_o_ms: float,
) -> int | str:
    """Return ceil((M + O) / G) when G > 0, else INFINITE_OR_NOT_APPLICABLE."""
    if g_ms_per_window <= 0.0:
        return INFINITE_LABEL
    total_cost = max(0.0, float(migration_cost_m_ms) + float(switching_overhead_o_ms))
    return math.ceil(total_cost / float(g_ms_per_window))


def evaluate_break_even_decision(
    *,
    dataset: str,
    current_logical_id: str,
    candidate_id: str,
    probes: Sequence[EmpiricalProbeResult],
    migration_cost_m_ms: float,
    switching_overhead_o_ms: float,
    planning_horizon_windows: int = 20,
    projection_horizons: Sequence[int] = (5, 10, 20, 50, 100),
) -> BreakEvenResult:
    """Compute nominal & conservative break-even without discarding negative probe differences."""
    if not probes:
        raise ValueError("Break-even requires at least one empirical paired probe.")

    cur_vals = [float(p.current_wall_ms) for p in probes]
    cand_vals = [float(p.candidate_wall_ms) for p in probes]
    paired_diffs = [float(p.current_wall_ms) - float(p.candidate_wall_ms) for p in probes]

    l_cur_med = float(statistics.median(cur_vals))
    l_cand_med = float(statistics.median(cand_vals))
    g_nom = float(statistics.median(paired_diffs))
    # Conservative rule: retain worst paired probe difference (never clip negatives to zero!)
    g_cons = float(min(paired_diffs))

    be_nom = compute_break_even_windows(
        g_ms_per_window=g_nom,
        migration_cost_m_ms=migration_cost_m_ms,
        switching_overhead_o_ms=switching_overhead_o_ms,
    )
    be_cons = compute_break_even_windows(
        g_ms_per_window=g_cons,
        migration_cost_m_ms=migration_cost_m_ms,
        switching_overhead_o_ms=switching_overhead_o_ms,
    )

    total_switch_cost = float(migration_cost_m_ms) + float(switching_overhead_o_ms)
    net_nom = {str(h): round(int(h) * g_nom - total_switch_cost, 4) for h in projection_horizons}
    net_cons = {str(h): round(int(h) * g_cons - total_switch_cost, 4) for h in projection_horizons}

    if g_cons <= 0.0:
        decision = "KEEP_CURRENT_BREAK_EVEN_REJECTED"
        rationale = (
            f"Conservative paired probe saving G_cons={g_cons:.2f} ms/window <= 0 "
            f"(nominal G_nom={g_nom:.2f} ms/window); switch rejected."
        )
    elif isinstance(be_cons, str) or int(be_cons) > int(planning_horizon_windows):
        decision = "KEEP_CURRENT_BREAK_EVEN_REJECTED"
        rationale = (
            f"Conservative break-even={be_cons} windows exceeds planning horizon H={planning_horizon_windows} "
            f"(M+O={total_switch_cost:.2f} ms, G_cons={g_cons:.2f} ms/window); switch rejected."
        )
    else:
        decision = "SWITCH_APPROVED"
        rationale = (
            f"Conservative G_cons={g_cons:.2f} ms/window recovers M+O={total_switch_cost:.2f} ms "
            f"in {be_cons} <= {planning_horizon_windows} windows (Net_H20={net_cons.get(str(planning_horizon_windows))})."
        )

    return BreakEvenResult(
        dataset=dataset,
        current_logical_id=current_logical_id,
        candidate_id=candidate_id,
        planning_horizon_windows=int(planning_horizon_windows),
        l_current_median_ms=round(l_cur_med, 4),
        l_candidate_median_ms=round(l_cand_med, 4),
        g_nominal_ms_per_window=round(g_nom, 4),
        g_conservative_ms_per_window=round(g_cons, 4),
        migration_cost_m_ms=round(float(migration_cost_m_ms), 4),
        switching_overhead_o_ms=round(float(switching_overhead_o_ms), 4),
        break_even_nominal_windows=be_nom,
        break_even_conservative_windows=be_cons,
        net_benefit_nominal_by_horizon_ms=net_nom,
        net_benefit_conservative_by_horizon_ms=net_cons,
        decision=decision,
        rationale=rationale,
    )
