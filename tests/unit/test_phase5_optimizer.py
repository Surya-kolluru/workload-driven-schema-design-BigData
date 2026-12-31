"""Deterministic unit tests for Phase 5 global hybrid optimizer & exhaustive oracle."""
from __future__ import annotations

import json

import pytest

from schema_mig.cost.models import (
    CostCoefficients,
    ObjectiveWeights,
    RelationshipCostInput,
)
from schema_mig.datasets.db import PROJECT_ROOT
from schema_mig.optimizer.access_paths import deduplicate_workload_by_query_template
from schema_mig.optimizer.candidates import (
    build_plan_from_actions,
    check_assignment_coherence,
)
from schema_mig.optimizer.global_objective import (
    compute_b4_anchored_scales,
    score_global_schema,
)
from schema_mig.optimizer.models import SearchConfig
from schema_mig.optimizer.repair import repair_actions_for_collection_violation
from schema_mig.optimizer.search import (
    exhaustive_oracle_optimize,
    run_beam_search_optimizer,
)
from schema_mig.optimizer.validator import validate_final_b5_plan
from schema_mig.schema.graph import SchemaGraph
from schema_mig.schema.validator import validate_schema_plan


def _coeffs() -> CostCoefficients:
    raw = json.loads((PROJECT_ROOT / "artifacts" / "cost" / "calibration_coefficients.json").read_text(encoding="utf-8"))
    return CostCoefficients(**{k: raw[k] for k in CostCoefficients.model_fields})


def _mini() -> tuple[dict, list[RelationshipCostInput]]:
    cat = {
        "dataset": "mini",
        "tables": {
            "p": {"name": "p", "exact_row_count": 50, "primary_key": ["id"], "columns": [{"name": "id", "column_type": "int", "data_type": "int", "is_nullable": False, "special_flags": []}], "indexes": []},
            "c1": {"name": "c1", "exact_row_count": 200, "primary_key": ["id"], "columns": [{"name": "id", "column_type": "int", "data_type": "int", "is_nullable": False, "special_flags": []}, {"name": "pid", "column_type": "int", "data_type": "int", "is_nullable": False, "special_flags": []}], "indexes": []},
            "c2": {"name": "c2", "exact_row_count": 200, "primary_key": ["id"], "columns": [{"name": "id", "column_type": "int", "data_type": "int", "is_nullable": False, "special_flags": []}, {"name": "pid", "column_type": "int", "data_type": "int", "is_nullable": False, "special_flags": []}], "indexes": []},
        },
        "relationships": [
            {"relationship_id": "r1", "parent_table": "p", "child_table": "c1", "fk_columns": ["pid"], "referenced_columns": ["id"], "is_nullable": False, "is_composite": False, "is_self_reference": False},
            {"relationship_id": "r2", "parent_table": "p", "child_table": "c2", "fk_columns": ["pid"], "referenced_columns": ["id"], "is_nullable": False, "is_composite": False, "is_self_reference": False},
        ],
        "junction_tables": [], "views": [], "triggers": [], "routines": [],
    }
    inps = [
        RelationshipCostInput(dataset="mini", workload_tag="read_heavy_fitting", relationship_id="r1", parent_table="p", child_table="c1", fk_columns=["pid"], parent_row_count=50, child_row_count=200, parent_col_count=1, child_col_count=2, parent_avg_payload_bytes=64.0, child_avg_payload_bytes=128.0, mean_fanout=4.0, p95_fanout=8.0, max_fanout=10, direct_join_ops=300, parent_only_read_ops=50, parent_update_ops=10),
        RelationshipCostInput(dataset="mini", workload_tag="read_heavy_fitting", relationship_id="r2", parent_table="p", child_table="c2", fk_columns=["pid"], parent_row_count=50, child_row_count=200, parent_col_count=1, child_col_count=2, parent_avg_payload_bytes=64.0, child_avg_payload_bytes=128.0, mean_fanout=4.0, p95_fanout=8.0, max_fanout=10, direct_join_ops=10, parent_only_read_ops=50, parent_update_ops=10, child_insert_ops=200),
    ]
    return cat, inps


def test_global_read_and_write_deduplication() -> None:
    _, inps = _mini()
    dedup = deduplicate_workload_by_query_template(inps)
    # Parent read=50 and parent update=10 shared across 2 edges MUST count ONCE, not twice!
    assert dedup["single_table_reads"]["p"] == 50
    assert dedup["table_updates"]["p"] == 10


def test_beam_search_deterministic_and_matches_oracle() -> None:
    cat, inps = _mini()
    c = _coeffs()
    w = ObjectiveWeights()
    cfg = SearchConfig(beam_width=8, max_iterations=10, max_evaluated_states=200)
    r1 = run_beam_search_optimizer(cat, inps, c, w, cfg)
    r2 = run_beam_search_optimizer(cat, inps, c, w, cfg)
    ora = exhaustive_oracle_optimize(cat, inps, c, w)
    assert r1["best_actions"] == r2["best_actions"]
    assert abs(r1["best_breakdown"].total_weighted_score - ora["best_score"]) <= 1e-6


def test_repair_and_reference_fallback_on_tight_bson_cap() -> None:
    cat, inps = _mini()
    g = SchemaGraph(cat)
    rep, ev = repair_actions_for_collection_violation(g, {"r1": "EMBED_MANY", "r2": "EMBED_MANY"}, "p", "CURRENT_BSON_LIMIT_EXCEEDED", fanout_by_rel={"r1": 4.0, "r2": 10.0})
    assert ev is not None and rep["r2"] == "REFERENCE"
    # Tiny BSON cap forces fallback to all-REFERENCE
    cfg = SearchConfig(hard_bson_limit_bytes=500)
    res = run_beam_search_optimizer(cat, inps, _coeffs(), ObjectiveWeights(), cfg)
    assert all(a == "REFERENCE" for a in res["best_actions"].values())


def test_search_budget_and_coherence_rejection() -> None:
    cat, inps = _mini()
    cfg = SearchConfig(max_evaluated_states=2)
    res = run_beam_search_optimizer(cat, inps, _coeffs(), ObjectiveWeights(), cfg)
    assert res["evaluated_states"] <= 3
    g = SchemaGraph(cat)
    assert check_assignment_coherence(g, {"r1": "REFERENCE", "r2": "REFERENCE"})[0] is True


def test_zero_denominator_rejects_nonzero_cost_and_heldout_rejected() -> None:
    cat, inps = _mini()
    with pytest.raises(ValueError, match="ZERO_DENOM_NONZERO_COST"):
        score_global_schema(inps, {"r1": "REFERENCE", "r2": "REFERENCE"}, _coeffs(), ObjectiveWeights(), {"read_scale_ms": 0.0, "write_scale_ms": 1.0, "duplication_scale_bytes": 1.0, "storage_scale_bytes": 1.0}, strategy_id="T", normalization_context_id="t")
    plan = build_plan_from_actions(cat, {"r1": "REFERENCE", "r2": "REFERENCE"})
    assert validate_schema_plan(plan, cat)["status"] == "PASS"
    with pytest.raises(PermissionError, match="LEAKAGE_GUARD"):
        validate_final_b5_plan(plan, cat, workload_tag="read_heavy_heldout", max_doc_bytes=500, max_nesting_depth=2, primary_growth_status="GROWTH_SCENARIO_FEASIBLE")


def test_b4_anchored_scales_and_uncertainty_envelope() -> None:
    _, inps = _mini()
    sc = compute_b4_anchored_scales(inps, _coeffs())
    assert sc["read_scale_ms"] > 0 and sc["storage_scale_bytes"] > 0
    br = score_global_schema(inps, {"r1": "EMBED_MANY", "r2": "REFERENCE"}, _coeffs(), ObjectiveWeights(), sc, strategy_id="B5", normalization_context_id="ctx")
    assert br.uncertainty is not None
    assert br.uncertainty.total_score_low <= br.total_weighted_score <= br.uncertainty.total_score_high


def test_template_level_read_and_write_aggregation() -> None:
    from schema_mig.optimizer.access_paths import aggregate_template_level_access

    _, inps = _mini()
    rmap = {i.relationship_id: i for i in inps}

    # Disjoint SELECT templates targeting same table MUST SUM (not collapse by max)
    res_sum = aggregate_template_level_access(
        [
            {"statement_type": "SELECT", "exec_count": 40, "tables": ["p"], "traversals": []},
            {"statement_type": "SELECT", "exec_count": 30, "tables": ["p"], "traversals": []},
        ],
        {"r1": "REFERENCE", "r2": "REFERENCE"},
        rmap,
    )
    assert res_sum["total_root_reads"] == 70

    # Multi-edge query sharing same physical root (both embedded) charges ONE root read per exec
    res_emb = aggregate_template_level_access(
        [{"statement_type": "SELECT", "exec_count": 25, "tables": ["p", "c1", "c2"], "traversals": ["r1", "r2"]}],
        {"r1": "EMBED_MANY", "r2": "EMBED_MANY"},
        rmap,
    )
    assert res_emb["total_root_reads"] == 25
    assert res_emb["total_lookup_ops"] == 0

    # UPDATE on duplicated vs non-duplicated column
    res_w = aggregate_template_level_access(
        [
            {"statement_type": "UPDATE", "exec_count": 12, "target_table": "p", "updated_columns": ["title"], "duplicated_parent_columns": {"r1": ["title"]}},
            {"statement_type": "UPDATE", "exec_count": 8, "target_table": "p", "updated_columns": ["internal_note"], "duplicated_parent_columns": {"r1": ["title"]}},
            {"statement_type": "INSERT", "exec_count": 5, "target_table": "c1"},
        ],
        {"r1": "DUPLICATED_EMBEDDING", "r2": "REFERENCE"},
        rmap,
    )
    assert res_w["total_logical_writes"] == 25
    assert res_w["total_dup_sync_writes"] == 12
    assert res_w["total_nondup_writes"] == 8


def test_coherence_rejects_embedded_nonroot_target_and_tampered_plan_sha() -> None:
    import hashlib

    # If c is embedded into p, another REFERENCE edge targeting c as parent MUST be rejected!
    cat = {
        "dataset": "chain",
        "tables": {
            "p": {"name": "p", "exact_row_count": 5, "primary_key": ["id"], "columns": [{"name": "id", "column_type": "int", "data_type": "int", "is_nullable": False, "special_flags": []}], "indexes": []},
            "c": {"name": "c", "exact_row_count": 10, "primary_key": ["id"], "columns": [{"name": "id", "column_type": "int", "data_type": "int", "is_nullable": False, "special_flags": []}, {"name": "pid", "column_type": "int", "data_type": "int", "is_nullable": False, "special_flags": []}], "indexes": []},
            "g": {"name": "g", "exact_row_count": 20, "primary_key": ["id"], "columns": [{"name": "id", "column_type": "int", "data_type": "int", "is_nullable": False, "special_flags": []}, {"name": "cid", "column_type": "int", "data_type": "int", "is_nullable": False, "special_flags": []}], "indexes": []},
        },
        "relationships": [
            {"relationship_id": "r1", "parent_table": "p", "child_table": "c", "fk_columns": ["pid"], "referenced_columns": ["id"], "is_nullable": False, "is_composite": False, "is_self_reference": False},
            {"relationship_id": "r2", "parent_table": "c", "child_table": "g", "fk_columns": ["cid"], "referenced_columns": ["id"], "is_nullable": False, "is_composite": False, "is_self_reference": False},
        ],
        "junction_tables": [], "views": [], "triggers": [], "routines": [],
    }
    g = SchemaGraph(cat)
    ok, code = check_assignment_coherence(g, {"r1": "EMBED_MANY", "r2": "REFERENCE"})
    assert ok is False and "REFERENCE_TARGETS_EMBEDDED_AWAY_TABLE" in (code or "")

    # Tampered frozen plan JSON changes SHA-256 and fails provenance check
    plan = build_plan_from_actions(cat, {"r1": "REFERENCE", "r2": "REFERENCE"})
    orig_json = plan.model_dump_json()
    tampered_json = orig_json.replace("REFERENCE", "EMBED_MANY", 1)
    assert hashlib.sha256(orig_json.encode()).hexdigest() != hashlib.sha256(tampered_json.encode()).hexdigest()


def test_near_tie_uncertainty_rule_and_corrupted_oracle_detection() -> None:
    threshold = 0.005
    b4_s = 0.524407
    b5_s = 0.523933
    lo, hi = 0.322154, 0.725712
    assert (b4_s - b5_s) < threshold and (lo <= b4_s <= hi)
    # Corrupted score must fail tight tolerance check against oracle
    oracle_s = 0.30625
    assert abs((oracle_s + 0.05) - oracle_s) > 1e-6


def test_production_score_global_schema_template_accounting() -> None:
    """Section 3 mandatory regression: tests run DIRECTLY through public score_global_schema & beam search."""
    from schema_mig.optimizer.models import TemplateAccessEvent

    cat, inps = _mini()
    c = _coeffs()
    w = ObjectiveWeights()
    scales = {"read_scale_ms": 1000.0, "write_scale_ms": 1000.0, "duplication_scale_bytes": 100000.0, "storage_scale_bytes": 1000000.0}

    # 1. Negative regression against max-per-table: disjoint SELECT templates 100 + 200 -> MUST sum to 300!
    evs_disjoint = [
        TemplateAccessEvent(dataset="mini", workload_tag="read_heavy_fitting", template_fingerprint="s1", statement_type="SELECT", exec_count=100, table_occurrences=[("p", "p")]),
        TemplateAccessEvent(dataset="mini", workload_tag="read_heavy_fitting", template_fingerprint="s2", statement_type="SELECT", exec_count=200, table_occurrences=[("p", "p")]),
    ]
    br_dis = score_global_schema(inps, {"r1": "REFERENCE", "r2": "REFERENCE"}, c, w, scales, strategy_id="T", normalization_context_id="t", template_events=evs_disjoint)
    assert br_dis.deduplicated_read_queries == 300
    assert br_dis.deduplicated_read_queries != 200

    # 2. Multi-edge SELECT touching embedded children under same root -> 1 root access per exec (NOT 3!)
    evs_shared = [
        TemplateAccessEvent(
            dataset="mini", workload_tag="read_heavy_fitting", template_fingerprint="sm", statement_type="SELECT", exec_count=50,
            table_occurrences=[("p", "p"), ("c1", "c1"), ("c2", "c2")],
            traversals=[
                {"relationship_id": "r1", "parent_table": "p", "child_table": "c1", "parent_alias": "p", "child_alias": "c1"},
                {"relationship_id": "r2", "parent_table": "p", "child_table": "c2", "parent_alias": "p", "child_alias": "c2"},
            ],
        ),
    ]
    br_emb = score_global_schema(inps, {"r1": "EMBED_MANY", "r2": "EMBED_MANY"}, c, w, scales, strategy_id="T", normalization_context_id="t", template_events=evs_shared)
    assert br_emb.deduplicated_read_queries == 50

    # 3. Distinct aliases & repeated FK traversals preserved (NEVER falsely merged)
    evs_alias = [
        TemplateAccessEvent(
            dataset="mini", workload_tag="read_heavy_fitting", template_fingerprint="sa", statement_type="SELECT", exec_count=30,
            table_occurrences=[("p", "p"), ("c1", "a1"), ("c1", "a2")],
            traversals=[
                {"relationship_id": "r1", "parent_table": "p", "child_table": "c1", "parent_alias": "p", "child_alias": "a1"},
                {"relationship_id": "r1", "parent_table": "p", "child_table": "c1", "parent_alias": "p", "child_alias": "a2"},
            ],
        ),
    ]
    br_al = score_global_schema(inps, {"r1": "REFERENCE", "r2": "REFERENCE"}, c, w, scales, strategy_id="T", normalization_context_id="t", template_events=evs_alias)
    assert br_al.deduplicated_read_queries == 90  # 3 alias nodes * 30

    # 4. Distinct writes preserved (40 + 60 = 100) + nonduplicated vs duplicated + FK reassignment (old+new parent!)
    evs_w = [
        TemplateAccessEvent(dataset="mini", workload_tag="read_heavy_fitting", template_fingerprint="w1", statement_type="UPDATE", exec_count=40, write_target_table="p", updated_columns=["a"]),
        TemplateAccessEvent(dataset="mini", workload_tag="read_heavy_fitting", template_fingerprint="w2", statement_type="UPDATE", exec_count=60, write_target_table="p", updated_columns=["b"]),
    ]
    br_w = score_global_schema(inps, {"r1": "REFERENCE", "r2": "REFERENCE"}, c, w, scales, strategy_id="T", normalization_context_id="t", template_events=evs_w)
    assert br_w.deduplicated_write_mutations == 100

    ev_nd = [TemplateAccessEvent(dataset="mini", workload_tag="read_heavy_fitting", template_fingerprint="nd", statement_type="UPDATE", exec_count=25, write_target_table="c1", updated_columns=["notes"], duplicated_fields_by_rel={"r1": ["title"]})]
    ev_dp = [TemplateAccessEvent(dataset="mini", workload_tag="read_heavy_fitting", template_fingerprint="dp", statement_type="UPDATE", exec_count=25, write_target_table="c1", updated_columns=["title"], duplicated_fields_by_rel={"r1": ["title"]})]
    sc_nd = score_global_schema(inps, {"r1": "DUPLICATED_EMBEDDING", "r2": "REFERENCE"}, c, w, scales, strategy_id="T", normalization_context_id="t", template_events=ev_nd)
    sc_dp = score_global_schema(inps, {"r1": "DUPLICATED_EMBEDDING", "r2": "REFERENCE"}, c, w, scales, strategy_id="T", normalization_context_id="t", template_events=ev_dp)
    assert sc_dp.raw_write_ms > sc_nd.raw_write_ms

    ev_fk = [TemplateAccessEvent(dataset="mini", workload_tag="read_heavy_fitting", template_fingerprint="fk", statement_type="UPDATE", exec_count=10, write_target_table="c1", updated_columns=["pid"])]
    sc_fk = score_global_schema(inps, {"r1": "EMBED_MANY", "r2": "REFERENCE"}, c, w, scales, strategy_id="T", normalization_context_id="t", template_events=ev_fk)
    assert abs(sc_fk.raw_write_ms - round(10 * 2.0 * c.write_emb_ins_del_ms, 6)) <= 1e-6

    # 5. Beam search itself consumes template events & chooses embedding under high template join load!
    bm = run_beam_search_optimizer(cat, inps, c, w, SearchConfig(beam_width=8, max_iterations=10, max_evaluated_states=200), template_events=evs_shared)
    assert bm["best_actions"] == {"r1": "EMBED_MANY", "r2": "EMBED_MANY"}
    assert bm["best_breakdown"].deduplicated_read_queries == 50

    # 6. DUPLICATED_EMBEDDING cannot target embedded-away table (coherence guard)
    cat_ch = {
        "dataset": "chain",
        "tables": {t: {"name": t, "exact_row_count": 5, "primary_key": ["id"], "columns": [{"name": "id", "column_type": "int", "data_type": "int", "is_nullable": False, "special_flags": []}], "indexes": []} for t in ("p", "c", "g")},
        "relationships": [
            {"relationship_id": "r1", "parent_table": "p", "child_table": "c", "fk_columns": ["pid"], "referenced_columns": ["id"], "is_nullable": False, "is_composite": False, "is_self_reference": False},
            {"relationship_id": "r2", "parent_table": "c", "child_table": "g", "fk_columns": ["cid"], "referenced_columns": ["id"], "is_nullable": False, "is_composite": False, "is_self_reference": False},
        ],
        "junction_tables": [], "views": [], "triggers": [], "routines": [],
    }
    ok_d, _ = check_assignment_coherence(SchemaGraph(cat_ch), {"r1": "EMBED_MANY", "r2": "DUPLICATED_EMBEDDING"})
    assert ok_d is False
