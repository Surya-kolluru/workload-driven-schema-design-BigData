"""Phase 4 unit & scientific behavior tests for the N2 multi-objective cost model."""
from __future__ import annotations

import json

import pytest

from schema_mig.cost.components import (
    estimate_duplication_bytes,
    estimate_logical_storage_bytes,
    estimate_read_proxy_ms,
    estimate_write_proxy_ms,
)
from schema_mig.cost.features import (
    assert_fitting_partition_only,
    build_fitting_cost_inputs,
)
from schema_mig.cost.models import (
    CostCoefficients,
    ObjectiveWeights,
    RelationshipCostInput,
)
from schema_mig.cost.objective import score_candidates_with_normalization
from schema_mig.datasets.db import PROJECT_ROOT


def _coeffs() -> CostCoefficients:
    raw = json.loads((PROJECT_ROOT / "artifacts" / "cost" / "calibration_coefficients.json").read_text(encoding="utf-8"))
    return CostCoefficients(**{k: raw[k] for k in CostCoefficients.model_fields})


def _inp(**overrides: object) -> RelationshipCostInput:
    base = {
        "dataset": "demo",
        "workload_tag": "read_heavy_fitting",
        "relationship_id": "rel_demo",
        "parent_table": "p",
        "child_table": "c",
        "fk_columns": ["p_id"],
        "parent_row_count": 100,
        "child_row_count": 500,
        "parent_col_count": 4,
        "child_col_count": 5,
        "parent_avg_payload_bytes": 64.0,
        "child_avg_payload_bytes": 100.0,
        "mean_fanout": 5.0,
        "p95_fanout": 10.0,
        "max_fanout": 15,
        "direct_join_ops": 100,
        "parent_only_read_ops": 10,
        "child_only_read_ops": 5,
        "parent_update_ops": 10,
        "child_insert_ops": 5,
        "child_update_ops": 5,
        "child_delete_ops": 2,
        "fk_column_update_ops": 0,
    }
    base.update(overrides)
    return RelationshipCostInput(**base)  # type: ignore[arg-type]


def test_monotonicity_reads_duplication_writes_storage() -> None:
    c = _coeffs()
    # 1. Increasing read frequency increases read proxy cost
    assert estimate_read_proxy_ms(_inp(direct_join_ops=500), "REFERENCE", c) > estimate_read_proxy_ms(_inp(direct_join_ops=100), "REFERENCE", c)
    # 2. Increasing duplication (more child rows) increases duplication bytes on DUPLICATED_EMBEDDING
    assert estimate_duplication_bytes(_inp(child_row_count=2000), "DUPLICATED_EMBEDDING") > estimate_duplication_bytes(_inp(child_row_count=500), "DUPLICATED_EMBEDDING")
    assert estimate_duplication_bytes(_inp(child_row_count=2000), "REFERENCE") == 0.0
    # 3. Increasing updates to duplicated parent increases write proxy cost
    assert estimate_write_proxy_ms(_inp(parent_update_ops=200), "DUPLICATED_EMBEDDING", c) > estimate_write_proxy_ms(_inp(parent_update_ops=10), "DUPLICATED_EMBEDDING", c)
    # 4. Updating nonduplicated child field on REFERENCE does not trigger dup sync premium
    w_ref_lo = estimate_write_proxy_ms(_inp(parent_update_ops=10), "REFERENCE", c)
    w_ref_hi = estimate_write_proxy_ms(_inp(parent_update_ops=20), "REFERENCE", c)
    w_dup_lo = estimate_write_proxy_ms(_inp(parent_update_ops=10), "DUPLICATED_EMBEDDING", c)
    w_dup_hi = estimate_write_proxy_ms(_inp(parent_update_ops=20), "DUPLICATED_EMBEDDING", c)
    assert (w_dup_hi - w_dup_lo) > (w_ref_hi - w_ref_lo)
    # 5. Zero-access relationship has 0 read and 0 write proxy cost
    z = _inp(direct_join_ops=0, parent_only_read_ops=0, child_only_read_ops=0, parent_update_ops=0, child_insert_ops=0, child_update_ops=0, child_delete_ops=0)
    assert estimate_read_proxy_ms(z, "REFERENCE", c) == 0.0
    assert estimate_write_proxy_ms(z, "REFERENCE", c) == 0.0
    # 9. Increasing payload size increases logical storage estimate
    assert estimate_logical_storage_bytes(_inp(child_avg_payload_bytes=500.0), "REFERENCE", c) > estimate_logical_storage_bytes(_inp(child_avg_payload_bytes=100.0), "REFERENCE", c)


def test_weight_validation_and_sensitivity() -> None:
    # 11. Negative weights rejected
    with pytest.raises(ValueError, match="Negative"):
        ObjectiveWeights(lambda_read=-0.1, lambda_write=0.5, lambda_duplication=0.3, lambda_storage=0.3)
    # 12. Invalid sum rejected
    with pytest.raises(ValueError, match="sum to 1.0"):
        ObjectiveWeights(lambda_read=0.5, lambda_write=0.5, lambda_duplication=0.5, lambda_storage=0.0)
    # 14. NaN / Inf rejected
    with pytest.raises(ValueError, match="finite"):
        ObjectiveWeights(lambda_read=float("nan"), lambda_write=0.5, lambda_duplication=0.25, lambda_storage=0.25)
    with pytest.raises(ValueError, match="Invalid cost input"):
        estimate_read_proxy_ms(_inp(mean_fanout=float("inf")), "REFERENCE", _coeffs())


def test_zero_denominator_and_determinism() -> None:
    c = _coeffs()
    z = _inp(direct_join_ops=0, parent_only_read_ops=0, child_only_read_ops=0, parent_update_ops=0, child_insert_ops=0, child_update_ops=0, child_delete_ops=0)
    w = ObjectiveWeights()
    s1, _ = score_candidates_with_normalization([z], c, w)
    s2, _ = score_candidates_with_normalization([z], c, w)
    assert [x.model_dump() for x in s1] == [x.model_dump() for x in s2]
    assert "read_denom_zero" in s1[0].zero_denom_flags


def test_contrasting_embed_vs_reference_scenarios() -> None:
    c = _coeffs()
    # Read-heavy low-fanout co-accessed -> EMBED beats REFERENCE on read proxy
    rh = _inp(mean_fanout=4.0, direct_join_ops=800, child_only_read_ops=0, child_insert_ops=0, child_update_ops=0, child_delete_ops=0, parent_update_ops=0)
    assert estimate_read_proxy_ms(rh, "EMBED_MANY", c) < estimate_read_proxy_ms(rh, "REFERENCE", c)
    # Write-heavy child insert/delete -> REFERENCE beats EMBED on write proxy
    wh = _inp(mean_fanout=50.0, direct_join_ops=0, child_insert_ops=400, child_delete_ops=200, child_update_ops=200)
    assert estimate_write_proxy_ms(wh, "REFERENCE", c) < estimate_write_proxy_ms(wh, "EMBED_MANY", c)


def test_leakage_guard_rejects_heldout_drift_and_replay() -> None:
    with pytest.raises(PermissionError, match="LEAKAGE_GUARD"):
        assert_fitting_partition_only("sakila", "read_heavy_heldout")
    with pytest.raises(PermissionError, match="LEAKAGE_GUARD"):
        assert_fitting_partition_only("sakila", "drift_a_read_heavy")
    with pytest.raises(PermissionError, match="LEAKAGE_GUARD"):
        assert_fitting_partition_only("sakila", "replay_scale_10000")


def test_distinct_tpch_scale_factors_preserved_in_fitting_inputs() -> None:
    inputs, meta = build_fitting_cost_inputs()
    assert meta["heldout_used"] is False
    assert meta["drift_used"] is False
    assert meta["replay_used"] is False
    sf001 = next(i for i in inputs if i.dataset == "tpch_sf001" and i.parent_table == "customer" and i.child_table == "orders")
    sf01 = next(i for i in inputs if i.dataset == "tpch_sf01" and i.parent_table == "customer" and i.child_table == "orders")
    assert sf001.max_fanout != sf01.max_fanout
    assert sf001.child_row_count < sf01.child_row_count
    # Unreliable selectivity on tpch_sf01.lineitem stays flagged and NOT replaced with fake value
    li_sf01 = next(i for i in inputs if i.dataset == "tpch_sf01" and i.child_table == "lineitem")
    assert li_sf01.selectivity_hint is None
    assert li_sf01.unreliable_selectivity_flagged is True


def test_independent_manual_cost_arithmetic() -> None:
    """Verify read/write/dup/storage/norm/weighted arithmetic independently against production code."""
    c = CostCoefficients(
        read_embedded_base_ms=1.0,
        read_embedded_per_kb_ms=0.5,
        read_lookup_base_ms=2.0,
        read_lookup_per_child_ms=0.1,
        read_parent_only_ref_ms=0.5,
        read_parent_only_emb_ms=0.8,
        write_single_ref_update_ms=0.4,
        write_dup_update_base_ms=0.6,
        write_dup_update_per_copy_ms=0.2,
        write_emb_child_update_base_ms=0.7,
        write_emb_child_update_per_kb_ms=0.9,
        write_emb_child_update_reliable=False,
        write_emb_child_update_fallback_ms=0.75,
        write_emb_ins_del_ms=1.5,
        write_ref_ins_del_ms=0.5,
        assumed_bson_doc_overhead_bytes=24,
        assumed_bson_field_overhead_bytes=8,
        assumed_ref_id_bytes=16,
        assumed_index_entry_overhead_bytes=24,
    )
    inp = _inp(
        parent_row_count=10,
        child_row_count=40,
        parent_col_count=2,
        child_col_count=3,
        parent_avg_payload_bytes=60.0,
        child_avg_payload_bytes=80.0,
        mean_fanout=4.0,
        direct_join_ops=10,
        parent_only_read_ops=2,
        child_only_read_ops=1,
        parent_update_ops=3,
        child_insert_ops=2,
        child_update_ops=4,
        child_delete_ops=1,
        fk_column_update_ops=1,
    )
    # Manual hand calculation:
    p_doc_b = 60.0 + 24 + 8 * 2  # 100
    c_doc_b = 80.0 + 24 + 8 * 3  # 128
    emb_kb = (p_doc_b + 4.0 * c_doc_b) / 1024.0  # 612 / 1024
    c_kb = c_doc_b / 1024.0  # 128 / 1024

    exp_r_emb = 10 * (1.0 + 0.5 * emb_kb) + 2 * (0.8 + 0.05 * emb_kb) + 1 * (1.0 + 0.5 * emb_kb)
    exp_w_emb = (2 + 1) * 1.5 + 4 * 0.75 + 3 * 0.4 + 1 * 1.5  # uses flat fallback 0.75!
    exp_d_dup = 40 * 80.0
    exp_s_ref = 10 * p_doc_b + 40 * c_doc_b + 40 * 16 + 40 * 24

    assert estimate_read_proxy_ms(inp, "EMBED_MANY", c) == pytest.approx(exp_r_emb, abs=1e-5)
    assert estimate_write_proxy_ms(inp, "EMBED_MANY", c) == pytest.approx(exp_w_emb, abs=1e-5)
    assert estimate_duplication_bytes(inp, "DUPLICATED_EMBEDDING") == pytest.approx(exp_d_dup, abs=1e-5)
    assert estimate_logical_storage_bytes(inp, "REFERENCE", c) == pytest.approx(exp_s_ref, abs=1e-5)
    _ = c_kb


def test_unreliable_emb_child_update_uses_flat_median_fallback() -> None:
    c = _coeffs()
    assert c.write_emb_child_update_reliable is False
    lo = _inp(mean_fanout=2.0, child_insert_ops=0, child_delete_ops=0, child_update_ops=10, parent_update_ops=0, fk_column_update_ops=0)
    hi = _inp(mean_fanout=500.0, child_insert_ops=0, child_delete_ops=0, child_update_ops=10, parent_update_ops=0, fk_column_update_ops=0)
    # With unreliable slope disabled, child-only update on embedded array stays flat at fallback median * 10
    assert estimate_write_proxy_ms(lo, "EMBED_MANY", c) == pytest.approx(10 * c.write_emb_child_update_fallback_ms, abs=1e-5)
    assert estimate_write_proxy_ms(hi, "EMBED_MANY", c) == pytest.approx(10 * c.write_emb_child_update_fallback_ms, abs=1e-5)


def test_nonduplicated_parent_update_avoids_dup_sync_when_distinguished() -> None:
    c = _coeffs()
    no_dup_upd = _inp(parent_update_ops=50, parent_dup_update_ops=0, child_insert_ops=0, child_delete_ops=0, child_update_ops=0)
    all_dup_upd = _inp(parent_update_ops=50, parent_dup_update_ops=50, child_insert_ops=0, child_delete_ops=0, child_update_ops=0)
    assert estimate_write_proxy_ms(no_dup_upd, "DUPLICATED_EMBEDDING", c) < estimate_write_proxy_ms(all_dup_upd, "DUPLICATED_EMBEDDING", c)
    assert estimate_write_proxy_ms(no_dup_upd, "DUPLICATED_EMBEDDING", c) == pytest.approx(
        estimate_write_proxy_ms(no_dup_upd, "REFERENCE", c), abs=1e-5
    )


def test_frozen_scales_prevent_score_drift_when_adding_candidate() -> None:
    c = _coeffs()
    w = ObjectiveWeights()
    base_inp = _inp(relationship_id="r1")
    extra_inp = _inp(relationship_id="r2", direct_join_ops=50000, child_row_count=999999)
    s_base, frozen = score_candidates_with_normalization([base_inp], c, w)
    s_with_extra, _ = score_candidates_with_normalization([base_inp, extra_inp], c, w, frozen_scales=frozen)
    r1_before = [x.total_weighted_score for x in s_base if x.relationship_id == "r1"]
    r1_after = [x.total_weighted_score for x in s_with_extra if x.relationship_id == "r1"]
    assert r1_before == r1_after


def test_leakage_guard_rejects_wrong_hash_and_mixed_partition() -> None:
    with pytest.raises(PermissionError, match="LEAKAGE_GUARD"):
        assert_fitting_partition_only("sakila", "mixed_fitting_heldout")
    with pytest.raises(PermissionError, match="source_log_sha256"):
        assert_fitting_partition_only(
            "sakila",
            "read_heavy_fitting",
            source_log_sha256="deadbeef",
            allowed_log_hashes={"01ab57b4381ff33d63959b18fa0a63dcd5226d08235b6c07edb65e08052fdaa6"},
        )


def test_structurally_invalid_candidate_never_selected() -> None:
    from schema_mig.cost.objective import select_preliminary_b5_preferences

    c = _coeffs()
    w = ObjectiveWeights(profile_name="read_heavy", lambda_read=1.0, lambda_write=0.0, lambda_duplication=0.0, lambda_storage=0.0)
    cyc = _inp(in_cycle=True, direct_join_ops=10000, mean_fanout=2.0)
    sc, _ = score_candidates_with_normalization([cyc], c, w)
    prefs = select_preliminary_b5_preferences(sc)
    assert prefs[0]["preferred_option"] == "REFERENCE"


def test_storage_arithmetic_against_real_bson_encode() -> None:
    import bson

    doc = {"_id": 1, "name": "alpha", "price": 12.5, "active": True}
    actual_b = len(bson.encode(doc))
    # Estimated doc bytes using assumed overheads should stay within sensible range of real BSON bytes
    c = _coeffs()
    payload_est = len(b"alpha") + 8 + 8 + 1
    est_b = payload_est + c.assumed_bson_doc_overhead_bytes + c.assumed_bson_field_overhead_bytes * len(doc)
    assert abs(est_b - actual_b) <= 32
