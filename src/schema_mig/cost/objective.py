"""Multi-objective normalization, scoring, preliminary B5 candidate selection & sensitivity."""
from __future__ import annotations

from typing import Any

from schema_mig.cost.components import (
    estimate_duplication_bytes,
    estimate_logical_storage_bytes,
    estimate_read_proxy_ms,
    estimate_write_proxy_ms,
)
from schema_mig.cost.models import (
    CandidateCostBreakdown,
    CandidateOption,
    CostCoefficients,
    ObjectiveWeights,
    RelationshipCostInput,
)


def enumerate_candidates(inp: RelationshipCostInput) -> list[tuple[CandidateOption, bool, str | None]]:
    """Enumerate candidate placements with structural validity (exact BSON check deferred to Phase 5)."""
    if inp.in_cycle or inp.is_self_reference:
        return [
            ("REFERENCE", True, None),
            ("EMBED_MANY", False, "INFEASIBLE_CYCLE_RECURSIVE_EMBED"),
            ("DUPLICATED_EMBEDDING", False, "INFEASIBLE_CYCLE_RECURSIVE_EMBED"),
        ]
    if inp.is_junction_child:
        return [
            ("ASSOCIATION_COLLECTION", True, None),
            ("REFERENCE", True, None),
            ("EMBED_MANY", False, "INFEASIBLE_SHARED_JUNCTION_OWNERSHIP"),
        ]
    return [
        ("REFERENCE", True, None),
        ("EMBED_MANY", True, None),
        ("DUPLICATED_EMBEDDING", True, None),
    ]


def score_candidates_with_normalization(
    inputs: list[RelationshipCostInput],
    coeffs: CostCoefficients,
    weights: ObjectiveWeights,
    *,
    frozen_scales: dict[str, dict[str, float]] | None = None,
    normalization_context_id: str = "edge_local_fitting_v1",
) -> tuple[list[CandidateCostBreakdown], dict[str, dict[str, float]]]:
    """Compute raw component costs, apply frozen reference scales per (dataset, workload), and score."""
    import math

    all_raw: list[CandidateCostBreakdown] = []
    emb_upd_note = (
        "Embedded child update uses validated linear slope"
        if coeffs.write_emb_child_update_reliable
        else f"Embedded child update uses flat empirical median fallback ({coeffs.write_emb_child_update_fallback_ms} ms; linear fit R2=0.0818 unreliable)"
    )
    for inp in inputs:
        for opt, valid, inv_reason in enumerate_candidates(inp):
            r_raw = estimate_read_proxy_ms(inp, opt, coeffs)
            w_raw = estimate_write_proxy_ms(inp, opt, coeffs)
            d_raw = estimate_duplication_bytes(inp, opt)
            s_raw = estimate_logical_storage_bytes(inp, opt, coeffs)
            for lbl, val in [("read", r_raw), ("write", w_raw), ("duplication", d_raw), ("storage", s_raw)]:
                if not math.isfinite(val) or val < 0.0:
                    raise ValueError(f"Invalid raw {lbl} cost ({val}) for {inp.dataset}/{inp.workload_tag}/{inp.relationship_id}/{opt}")
            all_raw.append(
                CandidateCostBreakdown(
                    dataset=inp.dataset,
                    workload_tag=inp.workload_tag,
                    relationship_id=inp.relationship_id,
                    parent_table=inp.parent_table,
                    child_table=inp.child_table,
                    candidate_option=opt,
                    structurally_valid=valid,
                    invalid_reason=inv_reason,
                    raw_read_proxy_ms=r_raw,
                    raw_write_proxy_ms=w_raw,
                    raw_duplication_bytes=d_raw,
                    raw_storage_bytes=s_raw,
                    normalization_context_id=normalization_context_id,
                    weight_profile=weights.profile_name,
                    assumptions=[
                        "Exact 16,777,216 B BSON feasibility deferred to Phase 5",
                        "Logical storage excludes WiredTiger compression",
                        "Proxy timings calibrated on synthetic MongoDB 8.0 microbenchmarks",
                        emb_upd_note,
                    ],
                )
            )

    # Use provided frozen scales when given (so adding candidates never shifts existing scores)
    norm_scales: dict[str, dict[str, float]] = {}
    groups: dict[tuple[str, str], list[CandidateCostBreakdown]] = {}
    for row in all_raw:
        groups.setdefault((row.dataset, row.workload_tag), []).append(row)

    for (ds, wl), rows in sorted(groups.items()):
        ctx_key = f"{ds}/{wl}"
        if frozen_scales is not None and ctx_key in frozen_scales:
            sc_map = frozen_scales[ctx_key]
            r_max = float(sc_map["read_scale_ms"])
            w_max = float(sc_map["write_scale_ms"])
            d_max = float(sc_map["duplication_scale_bytes"])
            s_max = float(sc_map["storage_scale_bytes"])
        else:
            valid_rows = [r for r in rows if r.structurally_valid] or rows
            r_max = max(r.raw_read_proxy_ms for r in valid_rows)
            w_max = max(r.raw_write_proxy_ms for r in valid_rows)
            d_max = max(r.raw_duplication_bytes for r in valid_rows)
            s_max = max(r.raw_storage_bytes for r in valid_rows)
        norm_scales[ctx_key] = {
            "read_scale_ms": r_max,
            "write_scale_ms": w_max,
            "duplication_scale_bytes": d_max,
            "storage_scale_bytes": s_max,
        }
        for r in rows:
            zflags: list[str] = []
            if r_max > 0:
                nr = r.raw_read_proxy_ms / r_max
            else:
                nr = 0.0
                zflags.append("read_denom_zero")
            if w_max > 0:
                nw = r.raw_write_proxy_ms / w_max
            else:
                nw = 0.0
                zflags.append("write_denom_zero")
            if d_max > 0:
                nd = r.raw_duplication_bytes / d_max
            else:
                nd = 0.0
                zflags.append("duplication_denom_zero")
            if s_max > 0:
                ns = r.raw_storage_bytes / s_max
            else:
                ns = 0.0
                zflags.append("storage_denom_zero")

            r.norm_read = round(nr, 6)
            r.norm_write = round(nw, 6)
            r.norm_duplication = round(nd, 6)
            r.norm_storage = round(ns, 6)
            r.zero_denom_flags = zflags
            r.total_weighted_score = round(
                weights.lambda_read * nr
                + weights.lambda_write * nw
                + weights.lambda_duplication * nd
                + weights.lambda_storage * ns,
                6,
            )

    return all_raw, norm_scales


def select_preliminary_b5_preferences(
    scored: list[CandidateCostBreakdown],
    *,
    near_tie_margin: float = 0.03,
) -> list[dict[str, Any]]:
    """Select lowest-cost structurally valid candidate per (dataset, workload, relationship)."""
    by_key: dict[tuple[str, str, str], list[CandidateCostBreakdown]] = {}
    for c in scored:
        by_key.setdefault((c.dataset, c.workload_tag, c.relationship_id), []).append(c)

    out: list[dict[str, Any]] = []
    for (ds, wl, rid), cands in sorted(by_key.items()):
        valid = sorted(
            [c for c in cands if c.structurally_valid],
            key=lambda x: (x.total_weighted_score, x.candidate_option),
        )
        if not valid:
            out.append({
                "dataset": ds,
                "workload_tag": wl,
                "relationship_id": rid,
                "status": "STRUCTURALLY_INVALID",
                "preferred_option": None,
                "score": None,
                "runner_up_option": None,
                "margin": None,
                "near_tie": False,
                "exact_bson_check": "PENDING_PHASE_5",
            })
            continue

        best = valid[0]
        runner = valid[1] if len(valid) > 1 else None
        margin = round(runner.total_weighted_score - best.total_weighted_score, 6) if runner else None
        if best.candidate_option in ("EMBED_MANY", "EMBED_ONE"):
            st = "PRELIMINARY_EMBED_PREFERENCE"
        elif best.candidate_option == "DUPLICATED_EMBEDDING":
            st = "PRELIMINARY_DUPLICATED_EMBED_PREFERENCE"
        else:
            st = "PRELIMINARY_REFERENCE_PREFERENCE"

        out.append({
            "dataset": ds,
            "workload_tag": wl,
            "relationship_id": rid,
            "parent_table": best.parent_table,
            "child_table": best.child_table,
            "status": st,
            "preferred_option": best.candidate_option,
            "best_score": best.total_weighted_score,
            "runner_up_option": runner.candidate_option if runner else None,
            "runner_up_score": runner.total_weighted_score if runner else None,
            "margin": margin,
            "near_tie": (margin is not None and margin <= near_tie_margin),
            "exact_bson_check": "PENDING_PHASE_5",
            "note": "Edge-level preliminary preference ONLY; global nesting & 16,777,216 B BSON constraints belong to Phase 5.",
        })
    return out
