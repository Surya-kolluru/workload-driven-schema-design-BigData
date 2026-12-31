"""Global template-level schema multi-objective evaluator (Phase 5 — N2 completion)."""
from __future__ import annotations

import math
from typing import Any

from schema_mig.cost.models import (
    CostCoefficients,
    ObjectiveWeights,
    RelationshipCostInput,
)
from schema_mig.optimizer.access_paths import (
    compute_template_access_summary,
    resolve_root_collection_for_table,
    synthesize_template_events_from_inputs,
)
from schema_mig.optimizer.models import (
    GlobalObjectiveBreakdown,
    SchemaAction,
    TemplateAccessEvent,
)
from schema_mig.optimizer.uncertainty import evaluate_uncertainty_envelope

OBJECTIVE_IMPL_VERSION = "2.0.0-template-accounting"


def estimate_global_raw_components(
    inputs: list[RelationshipCostInput],
    actions: dict[str, SchemaAction],
    coeffs: CostCoefficients,
    *,
    template_events: list[TemplateAccessEvent] | None = None,
    exact_storage_bytes_override: float | None = None,
) -> dict[str, Any]:
    """Compute template-level whole-schema R [ms], W [ms], D [extra bytes], and S [logical bytes]."""
    rel_map = {i.relationship_id: i for i in inputs}
    ev_list = template_events if template_events is not None else synthesize_template_events_from_inputs(inputs)

    # Track table metadata once per unique relational table
    tbl_rows: dict[str, int] = {}
    tbl_doc_b: dict[str, float] = {}
    for inp in inputs:
        pt = inp.parent_table.lower()
        ct = inp.child_table.lower()
        if pt not in tbl_rows:
            tbl_rows[pt] = inp.parent_row_count
            tbl_doc_b[pt] = (
                inp.parent_avg_payload_bytes
                + coeffs.assumed_bson_doc_overhead_bytes
                + coeffs.assumed_bson_field_overhead_bytes * inp.parent_col_count
            )
        if ct not in tbl_rows:
            tbl_rows[ct] = inp.child_row_count
            tbl_doc_b[ct] = (
                inp.child_avg_payload_bytes
                + coeffs.assumed_bson_doc_overhead_bytes
                + coeffs.assumed_bson_field_overhead_bytes * inp.child_col_count
            )

    # Estimate cumulative embedded document size per root collection (handles nested embeddings)
    root_doc_kb: dict[str, float] = {t: tbl_doc_b[t] / 1024.0 for t in tbl_rows}
    for inp in inputs:
        act = actions.get(inp.relationship_id, "REFERENCE")
        if act in ("EMBED_ONE", "EMBED_MANY", "DUPLICATED_EMBEDDING"):
            root = resolve_root_collection_for_table(inp.parent_table, actions, rel_map)
            add_kb = (inp.mean_fanout * tbl_doc_b[inp.child_table.lower()]) / 1024.0
            root_doc_kb[root] = root_doc_kb.get(root, 0.0) + add_kb

    # 1 & 2. Template-level READ & WRITE costs via single authoritative accounting path
    rw = compute_template_access_summary(ev_list, actions, inputs, coeffs, root_doc_kb)
    raw_read_ms = float(rw["raw_read_ms"])
    raw_write_ms = float(rw["raw_write_ms"])

    # 3. Global DUPLICATION bytes [extra business payload bytes beyond single canonical copy]
    dup_edges = [
        inp for inp in inputs if actions.get(inp.relationship_id, "REFERENCE") == "DUPLICATED_EMBEDDING"
    ]
    raw_dup_bytes = sum(float(inp.child_row_count) * inp.child_avg_payload_bytes for inp in dup_edges)

    # 4. Global LOGICAL STORAGE bytes (exact override when measured via BSON.encode!)
    if exact_storage_bytes_override is not None:
        raw_storage_bytes = float(exact_storage_bytes_override)
    else:
        base_storage = sum(tbl_rows[t] * tbl_doc_b[t] for t in tbl_rows)
        ref_idx_ov = 0.0
        for inp in inputs:
            act = actions.get(inp.relationship_id, "REFERENCE")
            if act in ("REFERENCE", "ASSOCIATION_COLLECTION"):
                ref_idx_ov += inp.child_row_count * (
                    coeffs.assumed_ref_id_bytes + coeffs.assumed_index_entry_overhead_bytes
                )
            elif act == "DUPLICATED_EMBEDDING":
                ref_idx_ov += inp.child_row_count * (
                    tbl_doc_b[inp.child_table.lower()]
                    + coeffs.assumed_ref_id_bytes
                    + coeffs.assumed_index_entry_overhead_bytes
                )
        raw_storage_bytes = base_storage + ref_idx_ov

    return {
        "raw_read_ms": round(raw_read_ms, 6),
        "raw_write_ms": round(raw_write_ms, 6),
        "raw_duplication_bytes": round(raw_dup_bytes, 2),
        "raw_storage_bytes": round(raw_storage_bytes, 2),
        "deduplicated_read_queries": int(rw["logical_root_accesses"]),
        "deduplicated_write_mutations": int(rw["logical_writes"]),
        "lookup_traversals": int(rw["lookup_traversals"]),
        "dup_sync_ops": int(rw["dup_sync_ops"]),
        "fk_reassignment_ops": int(rw["fk_reassignment_ops"]),
        "root_doc_kb_est": {k: round(v, 3) for k, v in sorted(root_doc_kb.items())},
        "used_real_template_events": (template_events is not None),
    }


def compute_b4_anchored_scales(
    inputs: list[RelationshipCostInput],
    coeffs: CostCoefficients,
    *,
    template_events: list[TemplateAccessEvent] | None = None,
) -> dict[str, float]:
    """Compute frozen schema-level normalization scales anchored to B4 + max valid duplicate ref."""
    b4_actions: dict[str, SchemaAction] = {
        i.relationship_id: ("ASSOCIATION_COLLECTION" if i.is_junction_child else "REFERENCE")
        for i in inputs
    }
    b4_raw = estimate_global_raw_components(
        inputs, b4_actions, coeffs, template_events=template_events
    )
    all_dup_actions: dict[str, SchemaAction] = {
        i.relationship_id: (
            "ASSOCIATION_COLLECTION"
            if i.is_junction_child
            else ("REFERENCE" if (i.in_cycle or i.is_self_reference) else "DUPLICATED_EMBEDDING")
        )
        for i in inputs
    }
    hi_raw = estimate_global_raw_components(
        inputs, all_dup_actions, coeffs, template_events=template_events
    )
    return {
        "read_scale_ms": max(b4_raw["raw_read_ms"], hi_raw["raw_read_ms"]),
        "write_scale_ms": max(b4_raw["raw_write_ms"], hi_raw["raw_write_ms"]),
        "duplication_scale_bytes": hi_raw["raw_duplication_bytes"],
        "storage_scale_bytes": max(b4_raw["raw_storage_bytes"], hi_raw["raw_storage_bytes"]),
    }


def score_global_schema(
    inputs: list[RelationshipCostInput],
    actions: dict[str, SchemaAction],
    coeffs: CostCoefficients,
    weights: ObjectiveWeights,
    frozen_scales: dict[str, float],
    *,
    strategy_id: str,
    normalization_context_id: str,
    template_events: list[TemplateAccessEvent] | None = None,
    exact_storage_bytes_override: float | None = None,
) -> GlobalObjectiveBreakdown:
    """Evaluate normalized global multi-objective score under frozen template-level scales."""
    raw = estimate_global_raw_components(
        inputs,
        actions,
        coeffs,
        template_events=template_events,
        exact_storage_bytes_override=exact_storage_bytes_override,
    )
    for k in ("raw_read_ms", "raw_write_ms", "raw_duplication_bytes", "raw_storage_bytes"):
        v = raw[k]
        if not math.isfinite(v) or v < 0.0:
            raise ValueError(f"Invalid global raw cost {k}={v}")

    zflags: list[str] = []

    def _n(val: float, denom: float, lbl: str) -> float:
        if denom > 0.0:
            return val / denom
        if val > 0.0:
            raise ValueError(f"ZERO_DENOM_NONZERO_COST: {lbl}={val} with scale=0.0")
        zflags.append(f"{lbl}_denom_zero")
        return 0.0

    nr = _n(raw["raw_read_ms"], float(frozen_scales["read_scale_ms"]), "read")
    nw = _n(raw["raw_write_ms"], float(frozen_scales["write_scale_ms"]), "write")
    nd = _n(raw["raw_duplication_bytes"], float(frozen_scales["duplication_scale_bytes"]), "duplication")
    ns = _n(raw["raw_storage_bytes"], float(frozen_scales["storage_scale_bytes"]), "storage")

    total = round(
        weights.lambda_read * nr
        + weights.lambda_write * nw
        + weights.lambda_duplication * nd
        + weights.lambda_storage * ns,
        6,
    )
    unc = evaluate_uncertainty_envelope(
        inputs,
        actions,
        coeffs,
        raw_read_ms=raw["raw_read_ms"],
        raw_write_ms=raw["raw_write_ms"],
        total_score=total,
        read_scale_ms=float(frozen_scales["read_scale_ms"]),
        write_scale_ms=float(frozen_scales["write_scale_ms"]),
        lambda_read=weights.lambda_read,
        lambda_write=weights.lambda_write,
    )
    ds = inputs[0].dataset if inputs else "unknown"
    wl = inputs[0].workload_tag if inputs else "unknown"
    return GlobalObjectiveBreakdown(
        dataset=ds,
        workload_tag=wl,
        strategy_id=strategy_id,
        normalization_context_id=normalization_context_id,
        raw_read_ms=raw["raw_read_ms"],
        raw_write_ms=raw["raw_write_ms"],
        raw_duplication_bytes=raw["raw_duplication_bytes"],
        raw_storage_bytes=raw["raw_storage_bytes"],
        norm_read=round(nr, 6),
        norm_write=round(nw, 6),
        norm_duplication=round(nd, 6),
        norm_storage=round(ns, 6),
        zero_denom_flags=zflags,
        total_weighted_score=total,
        deduplicated_read_queries=raw["deduplicated_read_queries"],
        deduplicated_write_mutations=raw["deduplicated_write_mutations"],
        exact_storage_used=(exact_storage_bytes_override is not None),
        uncertainty=unc,
    )
