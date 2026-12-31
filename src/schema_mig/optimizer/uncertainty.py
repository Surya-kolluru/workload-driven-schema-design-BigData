"""Calibration uncertainty & extrapolation-aware envelope estimation (Phase 5 — Section 24)."""
from __future__ import annotations

from schema_mig.cost.models import CostCoefficients, RelationshipCostInput
from schema_mig.optimizer.models import (
    ConfidenceLevel,
    SchemaAction,
    UncertaintyEnvelope,
)


def evaluate_uncertainty_envelope(
    inputs: list[RelationshipCostInput],
    actions: dict[str, SchemaAction],
    coeffs: CostCoefficients,
    *,
    raw_read_ms: float,
    raw_write_ms: float,
    total_score: float,
    read_scale_ms: float,
    write_scale_ms: float,
    lambda_read: float = 0.25,
    lambda_write: float = 0.25,
    calibrated_fanout_range: tuple[float, float] = (2.0, 200.0),
    calibrated_doc_kb_range: tuple[float, float] = (0.3516, 203.6719),
    dup_update_rel_err: float = 0.9443,
    read_lookup_rel_err: float = 0.3543,
    read_emb_rel_err: float = 0.1016,
) -> UncertaintyEnvelope:
    """Compute honest uncertainty bounds carrying forward all Phase 4 calibration caveats."""
    fo_lo, fo_hi = calibrated_fanout_range
    kb_lo, kb_hi = calibrated_doc_kb_range
    extrap_cnt = 0
    uses_dup = False
    uses_emb_upd = False
    unrel_sel = False

    for inp in inputs:
        act = actions.get(inp.relationship_id, "REFERENCE")
        p_b = inp.parent_avg_payload_bytes + coeffs.assumed_bson_doc_overhead_bytes + coeffs.assumed_bson_field_overhead_bytes * inp.parent_col_count
        c_b = inp.child_avg_payload_bytes + coeffs.assumed_bson_doc_overhead_bytes + coeffs.assumed_bson_field_overhead_bytes * inp.child_col_count
        emb_kb = (p_b + inp.mean_fanout * c_b) / 1024.0
        if (
            inp.mean_fanout < fo_lo
            or inp.mean_fanout > fo_hi
            or inp.max_fanout > fo_hi
            or emb_kb < kb_lo
            or emb_kb > kb_hi
        ):
            extrap_cnt += 1
        if act == "DUPLICATED_EMBEDDING":
            uses_dup = True
        if act in ("EMBED_ONE", "EMBED_MANY", "DUPLICATED_EMBEDDING") and inp.child_update_ops > 0:
            uses_emb_upd = True
        if inp.unreliable_selectivity_flagged:
            unrel_sel = True

    r_err_frac = read_lookup_rel_err if any(actions.get(i.relationship_id, "REFERENCE") == "REFERENCE" for i in inputs) else read_emb_rel_err
    w_err_frac = dup_update_rel_err if uses_dup else 0.35

    r_lo = round(max(0.0, raw_read_ms * (1.0 - r_err_frac)), 4)
    r_hi = round(raw_read_ms * (1.0 + r_err_frac), 4)
    w_lo = round(max(0.0, raw_write_ms * (1.0 - w_err_frac)), 4)
    w_hi = round(raw_write_ms * (1.0 + w_err_frac), 4)

    delta_r_norm = ((r_hi - raw_read_ms) / read_scale_ms) if read_scale_ms > 0 else 0.0
    delta_w_norm = ((w_hi - raw_write_ms) / write_scale_ms) if write_scale_ms > 0 else 0.0
    s_delta = lambda_read * delta_r_norm + lambda_write * delta_w_norm

    notes: list[str] = []
    if extrap_cnt > 0:
        notes.append(f"{extrap_cnt} relationship(s) outside calibrated range fanout={calibrated_fanout_range}, doc_kb={calibrated_doc_kb_range}.")
    if uses_dup:
        notes.append(f"DUPLICATED_EMBEDDING write_dup_update carries +/-{dup_update_rel_err*100:.1f}% max validation error envelope.")
    if uses_emb_upd and not coeffs.write_emb_child_update_reliable:
        notes.append(f"Embedded child update uses flat calibrated median fallback ({coeffs.write_emb_child_update_fallback_ms} ms; R2=0.0818).")
    if unrel_sel:
        notes.append("TPC-H SF=0.1 lineitem stale EXPLAIN selectivity excluded.")

    if extrap_cnt > 0 or uses_dup:
        conf: ConfidenceLevel = "LOW_EXTRAPOLATED"
    elif uses_emb_upd or unrel_sel:
        conf = "MEDIUM"
    else:
        conf = "HIGH"

    return UncertaintyEnvelope(
        read_low_ms=r_lo,
        read_high_ms=r_hi,
        write_low_ms=w_lo,
        write_high_ms=w_hi,
        total_score_low=round(max(0.0, total_score - s_delta), 6),
        total_score_high=round(total_score + s_delta, 6),
        extrapolated_relationship_count=extrap_cnt,
        unreliable_coeff_triggered=(uses_emb_upd and not coeffs.write_emb_child_update_reliable),
        unreliable_selectivity_flagged=unrel_sel,
        confidence=conf,
        notes=notes,
    )
