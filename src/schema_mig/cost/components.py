"""Four transparent, dimensionally explicit cost-component estimators (N2).

1. Read proxy [ms]: calibrated via MongoDB 8.0 microbenchmarks.
2. Write-amplification proxy [ms]: separates INSERT/UPDATE/DELETE/FK-change & dup fan-out.
3. Duplication redundancy [extra logical bytes]: independent consistency-risk penalty.
4. Preliminary logical storage [estimated BSON logical bytes, NOT WiredTiger disk bytes].
"""
from __future__ import annotations

import math

from schema_mig.cost.models import (
    CandidateOption,
    CostCoefficients,
    RelationshipCostInput,
)


def _assert_finite_nonneg(x: float, label: str) -> float:
    if not math.isfinite(x) or x < 0.0:
        raise ValueError(f"Invalid cost input '{label}': {x}")
    return x


def estimate_read_proxy_ms(inp: RelationshipCostInput, option: CandidateOption, c: CostCoefficients) -> float:
    _assert_finite_nonneg(inp.mean_fanout, "mean_fanout")
    _assert_finite_nonneg(inp.child_avg_payload_bytes, "child_avg_payload_bytes")
    _assert_finite_nonneg(inp.parent_avg_payload_bytes, "parent_avg_payload_bytes")

    child_doc_b = inp.child_avg_payload_bytes + c.assumed_bson_doc_overhead_bytes + c.assumed_bson_field_overhead_bytes * inp.child_col_count
    parent_doc_b = inp.parent_avg_payload_bytes + c.assumed_bson_doc_overhead_bytes + c.assumed_bson_field_overhead_bytes * inp.parent_col_count
    emb_parent_kb = (parent_doc_b + inp.mean_fanout * child_doc_b) / 1024.0
    child_kb = child_doc_b / 1024.0

    if option in ("EMBED_MANY", "EMBED_ONE"):
        join_c = c.read_embedded_base_ms + c.read_embedded_per_kb_ms * emb_parent_kb
        p_only_c = c.read_parent_only_emb_ms + 0.1 * c.read_embedded_per_kb_ms * emb_parent_kb
        # Child-only reads must fetch/scan larger parent document containing embedded array
        c_only_c = c.read_embedded_base_ms + c.read_embedded_per_kb_ms * emb_parent_kb
    elif option == "DUPLICATED_EMBEDDING":
        # Fast embedded read on parent->child AND independent small child doc read
        join_c = c.read_embedded_base_ms + c.read_embedded_per_kb_ms * emb_parent_kb
        p_only_c = c.read_parent_only_emb_ms
        c_only_c = c.read_embedded_base_ms + c.read_embedded_per_kb_ms * child_kb
    else:  # REFERENCE / ASSOCIATION_COLLECTION
        join_c = c.read_lookup_base_ms + c.read_lookup_per_child_ms * inp.mean_fanout
        p_only_c = c.read_parent_only_ref_ms
        c_only_c = c.read_embedded_base_ms + c.read_embedded_per_kb_ms * child_kb

    return round(
        inp.direct_join_ops * join_c
        + inp.parent_only_read_ops * p_only_c
        + inp.child_only_read_ops * c_only_c,
        6,
    )


def estimate_write_proxy_ms(inp: RelationshipCostInput, option: CandidateOption, c: CostCoefficients) -> float:
    _assert_finite_nonneg(inp.mean_fanout, "mean_fanout")
    _assert_finite_nonneg(inp.child_avg_payload_bytes, "child_avg_payload_bytes")
    _assert_finite_nonneg(inp.parent_avg_payload_bytes, "parent_avg_payload_bytes")

    child_doc_b = inp.child_avg_payload_bytes + c.assumed_bson_doc_overhead_bytes + c.assumed_bson_field_overhead_bytes * inp.child_col_count
    parent_doc_b = inp.parent_avg_payload_bytes + c.assumed_bson_doc_overhead_bytes + c.assumed_bson_field_overhead_bytes * inp.parent_col_count
    emb_parent_kb = (parent_doc_b + inp.mean_fanout * child_doc_b) / 1024.0

    # Unreliable embedded child-update slope (train R^2=0.0818) uses flat calibrated median fallback
    # unless explicitly overridden as reliable.
    if c.write_emb_child_update_reliable:
        emb_child_upd_cost = c.write_emb_child_update_base_ms + c.write_emb_child_update_per_kb_ms * emb_parent_kb
    else:
        emb_child_upd_cost = c.write_emb_child_update_fallback_ms

    # Only duplicated-field updates trigger fan-out synchronization when explicitly distinguished;
    # otherwise fall back conservatively to parent_update_ops.
    dup_upd_ops = inp.parent_dup_update_ops if inp.parent_dup_update_ops is not None else inp.parent_update_ops

    child_id_ops = inp.child_insert_ops + inp.child_delete_ops
    if option in ("EMBED_MANY", "EMBED_ONE"):
        return round(
            child_id_ops * c.write_emb_ins_del_ms
            + inp.child_update_ops * emb_child_upd_cost
            + inp.parent_update_ops * c.write_single_ref_update_ms
            + inp.fk_column_update_ops * c.write_emb_ins_del_ms,
            6,
        )
    if option == "DUPLICATED_EMBEDDING":
        # Pays BOTH normalized child write AND embedded parent array update, plus dup sync on duplicated parent attrs!
        dup_parent_sync = dup_upd_ops * (c.write_dup_update_base_ms + c.write_dup_update_per_copy_ms * inp.mean_fanout)
        return round(
            child_id_ops * (c.write_ref_ins_del_ms + c.write_emb_ins_del_ms)
            + inp.child_update_ops * (c.write_single_ref_update_ms + emb_child_upd_cost)
            + inp.parent_update_ops * c.write_single_ref_update_ms
            + dup_parent_sync
            + inp.fk_column_update_ops * (c.write_ref_ins_del_ms + c.write_emb_ins_del_ms),
            6,
        )
    # REFERENCE / ASSOCIATION_COLLECTION
    return round(
        child_id_ops * c.write_ref_ins_del_ms
        + inp.child_update_ops * c.write_single_ref_update_ms
        + inp.parent_update_ops * c.write_single_ref_update_ms
        + inp.fk_column_update_ops * c.write_single_ref_update_ms,
        6,
    )


def estimate_duplication_bytes(inp: RelationshipCostInput, option: CandidateOption) -> float:
    """Extra logical business-data bytes stored redundantly (consistency-maintenance risk)."""
    if option == "DUPLICATED_EMBEDDING":
        return round(float(inp.child_row_count) * inp.child_avg_payload_bytes, 2)
    return 0.0


def estimate_logical_storage_bytes(inp: RelationshipCostInput, option: CandidateOption, c: CostCoefficients) -> float:
    """Preliminary estimated logical BSON bytes for the relationship pair (NOT WiredTiger disk bytes)."""
    p_doc_b = inp.parent_avg_payload_bytes + c.assumed_bson_doc_overhead_bytes + c.assumed_bson_field_overhead_bytes * inp.parent_col_count
    c_doc_b = inp.child_avg_payload_bytes + c.assumed_bson_doc_overhead_bytes + c.assumed_bson_field_overhead_bytes * inp.child_col_count
    p_total = inp.parent_row_count * p_doc_b
    c_total = inp.child_row_count * c_doc_b
    idx_ov = inp.child_row_count * c.assumed_index_entry_overhead_bytes
    ref_ov = inp.child_row_count * c.assumed_ref_id_bytes

    if option in ("EMBED_MANY", "EMBED_ONE"):
        return round(p_total + c_total, 2)
    if option == "DUPLICATED_EMBEDDING":
        return round(p_total + (2.0 * c_total) + ref_ov + idx_ov, 2)
    # REFERENCE / ASSOCIATION_COLLECTION
    return round(p_total + c_total + ref_ov + idx_ov, 2)
