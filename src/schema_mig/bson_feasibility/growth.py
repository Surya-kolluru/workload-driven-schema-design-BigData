"""Deterministic document growth projection & headroom modeling (Phase 5 — N3).

Explicitly distinguishes:
- Current measured exact BSON sizes (`OBSERVED_CURRENT`)
- Exact concrete synthetic BSON documents (`EXACT_CONCRETE_BSON`)
- Provable lower/upper analytical size bounds (`ANALYTICAL_LOWER_UPPER_BOUND`)
- Workload-repetition projections (NOT real calendar time rates)
"""
from __future__ import annotations

import math

from bson import BSON

from schema_mig.bson_feasibility.models import BsonFeasibilityCode, GrowthScenarioResult
from schema_mig.bson_feasibility.size_calculator import (
    DEFAULT_ADVISORY_BYTES,
    HARD_BSON_LIMIT_BYTES,
)
from schema_mig.bson_feasibility.type_mapping import SHARED_CODEC_OPTIONS


def _array_index_key_overhead_bytes(count: int) -> int:
    """Exact extra BSON bytes for stringified array keys '0', '1', ..., str(count-1) + NUL + type tag."""
    if count <= 0:
        return 0
    total = 0
    # Group by digit length (1..9 -> 1B, 10..99 -> 2B, ...)
    lo = 0
    digits = 1
    while lo < count:
        hi = min(count, 10 ** digits)
        n = hi - lo
        total += n * (digits + 2)  # 1 type byte + digits + 1 NUL byte
        lo = hi
        digits += 1
    return total


def project_collection_growth_bound(
    *,
    dataset: str,
    strategy_id: str,
    collection_name: str,
    scenario_name: str,
    current_max_bytes: int,
    base_parent_bytes: int,
    current_max_fanout: int,
    child_min_bytes: int,
    child_mean_bytes: float,
    child_max_bytes: int,
    growth_factor: float = 1.0,
    payload_factor: float = 1.0,
    has_embedding: bool = True,
    net_inserts_per_rep: int | None = None,
    hard_limit: int = HARD_BSON_LIMIT_BYTES,
    advisory_bytes: int = DEFAULT_ADVISORY_BYTES,
) -> GrowthScenarioResult:
    """Compute exact current / provable lower-upper projected BSON bytes for a growth scenario."""
    if growth_factor < 1.0 or payload_factor < 1.0:
        raise ValueError(f"Growth/payload factors must be >= 1.0, got {growth_factor}, {payload_factor}")

    if not has_embedding:
        # Fixed non-embedded document scales only by payload_factor
        low = math.ceil(current_max_bytes)
        est = math.ceil(current_max_bytes * payload_factor)
        hi = est
        method = "ANALYTICAL_LOWER_UPPER_BOUND"
    else:
        proj_fanout = math.ceil(current_max_fanout * growth_factor)
        add_children = max(0, proj_fanout - current_max_fanout)
        old_idx = _array_index_key_overhead_bytes(current_max_fanout)
        new_idx = _array_index_key_overhead_bytes(proj_fanout)
        delta_idx = new_idx - old_idx

        # Provable lower/upper bounds on added child payload bytes + payload growth on existing children
        exist_growth_low = 0
        exist_growth_est = math.ceil(max(0, current_max_bytes - base_parent_bytes) * (payload_factor - 1.0))
        exist_growth_hi = math.ceil(current_max_fanout * child_max_bytes * (payload_factor - 1.0))

        # Subtract existing array key overhead per child only on min estimate (conservative lower bound)
        c_min_eff = max(1, math.floor(child_min_bytes * payload_factor))
        c_est_eff = max(1.0, child_mean_bytes * payload_factor)
        c_max_eff = max(1, math.ceil(child_max_bytes * payload_factor))

        low = int(current_max_bytes + exist_growth_low + add_children * c_min_eff + delta_idx)
        est = math.ceil(current_max_bytes + exist_growth_est + add_children * c_est_eff + delta_idx)
        hi = math.ceil(current_max_bytes + exist_growth_hi + add_children * c_max_eff + delta_idx)
        method = "ANALYTICAL_LOWER_UPPER_BOUND" if (growth_factor > 1.0 or payload_factor > 1.0) else "EXACT_CONCRETE_BSON"

    if growth_factor == 1.0 and payload_factor == 1.0:
        low = est = hi = current_max_bytes
        prov = "OBSERVED_CURRENT"
        status: BsonFeasibilityCode = "CURRENT_EXACT_INFEASIBLE" if current_max_bytes > hard_limit else "CURRENT_EXACT_FEASIBLE"
    else:
        prov = "SYNTHETIC_SCENARIO"
        if low > hard_limit:
            status = "GROWTH_SCENARIO_INFEASIBLE"
        elif hi > hard_limit:
            status = "GROWTH_RISK" if est <= hard_limit else "GROWTH_SCENARIO_INFEASIBLE"
        elif hi >= advisory_bytes:
            status = "GROWTH_RISK"
        else:
            status = "GROWTH_SCENARIO_FEASIBLE"

    headroom = hard_limit - current_max_bytes
    max_add: int | None = None
    reps_adv: int | None = None
    reps_hard: int | None = None
    if has_embedding and child_mean_bytes > 0:
        # Approx bytes per additional child (payload + ~4B array key overhead)
        per_child_est = max(1.0, child_mean_bytes * payload_factor + 4.0)
        max_add = max(0, int(headroom // per_child_est)) if headroom > 0 else 0
        if net_inserts_per_rep is not None and net_inserts_per_rep > 0:
            adv_room = max(0, advisory_bytes - current_max_bytes)
            reps_adv = math.ceil((adv_room / per_child_est) / net_inserts_per_rep)
            reps_hard = math.ceil((max(0, headroom) / per_child_est) / net_inserts_per_rep)

    return GrowthScenarioResult(
        dataset=dataset,
        strategy_id=strategy_id,
        collection_name=collection_name,
        scenario_name=scenario_name,
        growth_factor=growth_factor,
        payload_factor=payload_factor,
        method=method,  # type: ignore[arg-type]
        provenance_tag=prov,  # type: ignore[arg-type]
        current_max_bytes=current_max_bytes,
        projected_lower_bytes=low,
        projected_upper_bytes=hi,
        projected_est_bytes=est,
        headroom_vs_hard_limit_bytes=headroom,
        max_additional_children_est=max_add,
        reps_to_advisory_threshold=reps_adv,
        reps_to_hard_limit=reps_hard,
        status=status,
        notes=(
            "Workload repetition count uses controlled fitting DML net inserts (NOT calendar time)."
            if reps_hard is not None
            else "No defensible growth rate available; time-to-limit reported unavailable."
        ),
    )


def project_multi_edge_collection_growth(
    *,
    dataset: str,
    strategy_id: str,
    collection_name: str,
    scenario_name: str,
    current_max_bytes: int,
    base_parent_bytes: int,
    embedded_edges: list[dict[str, float | int | str]],
    growth_factor: float = 1.0,
    payload_factor: float = 1.0,
    net_inserts_per_rep: int | None = None,
    hard_limit: int = HARD_BSON_LIMIT_BYTES,
    advisory_bytes: int = DEFAULT_ADVISORY_BYTES,
) -> GrowthScenarioResult:
    """Correct multi-edge per-document growth projection using ONLY actually embedded edges.

    Avoids the incoming[0] non-embedded mismatch bug (e.g., Northwind B1 employees where
    employees.ReportsTo is REFERENCE with 22 KB Photo BLOB, while ONLY orders[] is embedded).
    """
    if growth_factor < 1.0 or payload_factor < 1.0:
        raise ValueError(f"Growth/payload factors must be >= 1.0, got {growth_factor}, {payload_factor}")

    if not embedded_edges:
        low = current_max_bytes
        est = math.ceil(current_max_bytes * payload_factor)
        hi = est
        total_mean_c = 0.0
    else:
        add_low = 0
        add_est = 0.0
        add_hi = 0
        tot_fo = 0
        weighted_c = 0.0
        for e in embedded_edges:
            fo = int(e["max_fanout"])
            c_min = int(e["child_min_bytes"])
            c_mean = float(e["child_mean_bytes"])
            c_max = int(e["child_max_bytes"])
            proj_fo = math.ceil(fo * growth_factor)
            d_fo = max(0, proj_fo - fo)
            d_idx = _array_index_key_overhead_bytes(proj_fo) - _array_index_key_overhead_bytes(fo)
            # Existing payload growth on THIS embedded edge only
            add_est += fo * c_mean * (payload_factor - 1.0) + d_fo * c_mean * payload_factor + d_idx
            add_low += d_fo * max(1, math.floor(c_min * payload_factor)) + d_idx
            add_hi += math.ceil(fo * c_max * (payload_factor - 1.0)) + d_fo * max(1, math.ceil(c_max * payload_factor)) + d_idx
            tot_fo += fo
            weighted_c += fo * c_mean
        low = int(current_max_bytes + add_low)
        est = math.ceil(current_max_bytes + add_est)
        hi = int(current_max_bytes + add_hi)
        total_mean_c = (weighted_c / tot_fo) if tot_fo > 0 else 0.0
        _ = base_parent_bytes

    if growth_factor == 1.0 and payload_factor == 1.0:
        low = est = hi = current_max_bytes
        prov = "OBSERVED_CURRENT"
        method = "EXACT_CONCRETE_BSON"
        status: BsonFeasibilityCode = "CURRENT_EXACT_INFEASIBLE" if current_max_bytes > hard_limit else "CURRENT_EXACT_FEASIBLE"
    else:
        prov = "SYNTHETIC_SCENARIO"
        method = "ANALYTICAL_LOWER_UPPER_BOUND"
        if low > hard_limit:
            status = "GROWTH_SCENARIO_INFEASIBLE"
        elif hi > hard_limit:
            status = "GROWTH_RISK" if est <= hard_limit else "GROWTH_SCENARIO_INFEASIBLE"
        elif hi >= advisory_bytes:
            status = "GROWTH_RISK"
        else:
            status = "GROWTH_SCENARIO_FEASIBLE"

    headroom = hard_limit - current_max_bytes
    max_add: int | None = None
    reps_adv: int | None = None
    reps_hard: int | None = None
    if embedded_edges and total_mean_c > 0:
        per_child_est = max(1.0, total_mean_c * payload_factor + 4.0)
        max_add = max(0, int(headroom // per_child_est)) if headroom > 0 else 0
        # Only compute reps-to-limit when net committed inserts > 0 (never for zero/negative net growth!)
        if net_inserts_per_rep is not None and net_inserts_per_rep > 0:
            adv_room = max(0, advisory_bytes - current_max_bytes)
            reps_adv = math.ceil((adv_room / per_child_est) / net_inserts_per_rep)
            reps_hard = math.ceil((max(0, headroom) / per_child_est) / net_inserts_per_rep)

    return GrowthScenarioResult(
        dataset=dataset,
        strategy_id=strategy_id,
        collection_name=collection_name,
        scenario_name=scenario_name,
        growth_factor=growth_factor,
        payload_factor=payload_factor,
        method=method,  # type: ignore[arg-type]
        provenance_tag=prov,  # type: ignore[arg-type]
        current_max_bytes=current_max_bytes,
        projected_lower_bytes=low,
        projected_upper_bytes=hi,
        projected_est_bytes=est,
        headroom_vs_hard_limit_bytes=headroom,
        max_additional_children_est=max_add,
        reps_to_advisory_threshold=reps_adv,
        reps_to_hard_limit=reps_hard,
        status=status,
        notes=(
            f"Multi-edge embedded projection ({len(embedded_edges)} embedded edge(s)); "
            + ("reps use fitting net inserts (NOT calendar time)." if reps_hard is not None else "time-to-limit UNAVAILABLE (no positive net growth rate).")
        ),
    )


def build_exact_projected_fixture_bytes(
    base_doc: dict,
    array_field: str,
    sample_child: dict,
    target_count: int,
) -> int:
    """Construct concrete synthetic document with `target_count` copies and return exact BSON bytes."""
    doc = dict(base_doc)
    doc[array_field] = [dict(sample_child, _seq=i) for i in range(target_count)]
    encoded = BSON.encode(doc, codec_options=SHARED_CODEC_OPTIONS)
    return len(encoded)
