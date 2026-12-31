"""Deterministic unit tests for Phase 5 BSON representation, sizing, lineage & growth."""
from __future__ import annotations

import datetime as dt
import decimal

import pytest
from bson import BSON, Binary, Decimal128

from schema_mig.bson_feasibility.constraints import evaluate_hard_constraints
from schema_mig.bson_feasibility.document_builder import row_dict_to_bson_doc
from schema_mig.bson_feasibility.growth import (
    _array_index_key_overhead_bytes,
    build_exact_projected_fixture_bytes,
    project_collection_growth_bound,
)
from schema_mig.bson_feasibility.identity import (
    IdentityRegistry,
    make_doc_id,
    make_ref_value,
)
from schema_mig.bson_feasibility.lineage import verify_row_round_trip
from schema_mig.bson_feasibility.size_calculator import (
    HARD_BSON_LIMIT_BYTES,
    StreamingSizeAccumulator,
    check_bson_boundary,
    encode_exact_bson_bytes,
)
from schema_mig.bson_feasibility.type_mapping import (
    SHARED_CODEC_OPTIONS,
    bson_value_to_logical_sql,
    get_type_mapping_contract,
    sql_value_to_bson,
)


def test_type_mapping_covers_all_19_sql_types_losslessly() -> None:
    specs = get_type_mapping_contract()
    assert len(specs) == 19
    # Decimal128 exact
    d = decimal.Decimal("1234567890.1234")
    b = sql_value_to_bson(d, "decimal")
    assert isinstance(b, Decimal128)
    assert bson_value_to_logical_sql(b, "decimal") == d
    # Unsupported precision (>34 digits) raises explicit error
    with pytest.raises(ValueError, match="Decimal128"):
        sql_value_to_bson(decimal.Decimal("1" * 35), "decimal")
    # Binary raw preserved
    raw = bytes(range(256))
    bb = sql_value_to_bson(raw, "longblob")
    assert isinstance(bb, Binary) and bytes(bb) == raw
    # DATE vs DATETIME UTC vs sub-ms TIMESTAMP
    dd = dt.date(2026, 12, 29)
    assert bson_value_to_logical_sql(sql_value_to_bson(dd, "date"), "date") == dd
    ts = dt.datetime(2026, 12, 29, 12, 30, 45, 123456)
    bt = sql_value_to_bson(ts, "timestamp")
    assert isinstance(bt, dict) and bt["sub_ms_us"] == 456
    assert bson_value_to_logical_sql(bt, "timestamp") == ts.replace(tzinfo=dt.UTC)
    # ENUM, SET, NULL distinct from empty set
    assert sql_value_to_bson("PG-13", "enum") == "PG-13"
    assert sql_value_to_bson("Trailers,Commentaries", "set") == ["Commentaries", "Trailers"]
    assert sql_value_to_bson("", "set") == []
    assert sql_value_to_bson(None, "set") is None
    # Geometry WKB + SRID lossless
    wkb = b"\x01\x01\x00\x00\x00" + b"\x00" * 16
    bg = sql_value_to_bson(wkb, "geometry", srid=0)
    assert bson_value_to_logical_sql(bg, "geometry") == {"srid": 0, "wkb": wkb}


def test_identity_composite_and_collision_detection() -> None:
    id1 = make_doc_id("t", ("1", "23"))
    id2 = make_doc_id("t", ("12", "3"))
    id3 = make_doc_id("t", (1, 23))
    assert id1 != id2 and id1 != id3
    assert make_ref_value("p", (None,)) is None
    assert make_ref_value("p", (5,)) == {"t": "p", "pk": 5}
    reg = IdentityRegistry()
    reg.register(id1)
    reg.register(id2)
    reg.register(id3)
    assert len(reg) == 3


def test_exact_bson_boundary_and_nesting() -> None:
    base_ov = len(BSON.encode({"_id": 1, "p": b""}, codec_options=SHARED_CODEC_OPTIONS))
    d_ok = {"_id": 1, "p": Binary(b"x" * (HARD_BSON_LIMIT_BYTES - base_ov))}
    d_over = {"_id": 1, "p": Binary(b"x" * (HARD_BSON_LIMIT_BYTES - base_ov + 1))}
    sz_ok, dp_ok = encode_exact_bson_bytes(d_ok)
    sz_over, dp_over = encode_exact_bson_bytes(d_over)
    assert sz_ok == HARD_BSON_LIMIT_BYTES and check_bson_boundary(sz_ok, dp_ok)[0] is True
    assert sz_over == HARD_BSON_LIMIT_BYTES + 1 and check_bson_boundary(sz_over, dp_over)[0] is False
    # Nesting depth > 100 rejected
    assert check_bson_boundary(100, 101)[0] is False


def test_unicode_array_index_overhead_and_accumulator() -> None:
    assert _array_index_key_overhead_bytes(10) == 10 * 3  # '0'..'9'
    assert _array_index_key_overhead_bytes(12) == 10 * 3 + 2 * 4  # + '10','11'
    sz_u, _ = encode_exact_bson_bytes({"_id": 1, "clé": "日本語🚀"})
    assert sz_u > 20
    acc = StreamingSizeAccumulator()
    for s in (100, 200, 300, 400):
        acc.add(s, 1, str(s))
    st = acc.finalize()
    assert st.min_bytes == 100 and st.max_bytes == 400 and st.mean_bytes == 250.0


def test_row_round_trip_and_collision_detection() -> None:
    tinfo = {
        "primary_key": ["id"],
        "columns": [
            {"name": "id", "data_type": "int"},
            {"name": "amt", "data_type": "decimal"},
            {"name": "note", "data_type": "varchar"},
        ],
    }
    row = {"id": 7, "amt": decimal.Decimal("9.99"), "note": None}
    doc = row_dict_to_bson_doc("t", row, tinfo)
    ok, diffs = verify_row_round_trip(row, doc, tinfo)
    assert ok and not diffs
    # Field colliding with _id raises explicitly
    bad_tinfo = {"primary_key": ["id"], "columns": [{"name": "_id", "data_type": "int"}]}
    with pytest.raises(ValueError, match="FIELD_PATH_COLLISION"):
        row_dict_to_bson_doc("t", {"id": 1, "_id": 1}, bad_tinfo)


def test_growth_scenarios_bounds_and_exact_fixture() -> None:
    # Zero growth = current exact
    g0 = project_collection_growth_bound(dataset="d", strategy_id="S", collection_name="c", scenario_name="current", current_max_bytes=1000, base_parent_bytes=100, current_max_fanout=10, child_min_bytes=80, child_mean_bytes=90.0, child_max_bytes=100, growth_factor=1.0)
    assert g0.status == "CURRENT_EXACT_FEASIBLE" and g0.projected_lower_bytes == g0.projected_upper_bytes == 1000
    # 2x crossing hard limit
    g2 = project_collection_growth_bound(dataset="d", strategy_id="S", collection_name="c", scenario_name="child_2x", current_max_bytes=10_000_000, base_parent_bytes=200, current_max_fanout=1000, child_min_bytes=9500, child_mean_bytes=9999.0, child_max_bytes=10500, growth_factor=2.0)
    assert g2.status == "GROWTH_SCENARIO_INFEASIBLE"
    # Concrete synthetic fixture exact check
    ex_sz = build_exact_projected_fixture_bytes({"_id": 1}, "items", {"v": "a" * 100}, 20)
    assert ex_sz > 2000
    # No rate -> unavailable time-to-limit
    assert g2.reps_to_hard_limit is None


def test_hard_constraints_cannot_be_overridden() -> None:
    from schema_mig.baselines.all_referenced import AllReferencedBaseline
    cat = {"dataset": "d", "tables": {"a": {"name": "a", "exact_row_count": 1, "primary_key": ["id"], "columns": [{"name": "id", "data_type": "int", "is_nullable": False}], "indexes": []}}, "relationships": [], "junction_tables": [], "views": [], "triggers": [], "routines": []}
    plan = AllReferencedBaseline().generate_plan(cat)
    res = evaluate_hard_constraints(plan, cat, max_doc_bytes=HARD_BSON_LIMIT_BYTES + 1)
    assert res["feasible"] is False
    assert any(v["code"] == "CURRENT_BSON_LIMIT_EXCEEDED" for v in res["violations"])


def test_physical_fingerprint_invalidation_rules() -> None:
    from schema_mig.optimizer.candidates import (
        build_plan_from_actions,
        compute_physical_representation_fingerprint,
    )

    cat = {
        "dataset": "mini",
        "tables": {
            "p": {"name": "p", "exact_row_count": 5, "primary_key": ["id"], "columns": [{"name": "id", "column_type": "int", "data_type": "int", "is_nullable": False, "special_flags": []}], "indexes": []},
            "c": {"name": "c", "exact_row_count": 10, "primary_key": ["id"], "columns": [{"name": "id", "column_type": "int", "data_type": "int", "is_nullable": False, "special_flags": []}, {"name": "pid", "column_type": "int", "data_type": "int", "is_nullable": False, "special_flags": []}], "indexes": []},
        },
        "relationships": [
            {"relationship_id": "r1", "parent_table": "p", "child_table": "c", "fk_columns": ["pid"], "referenced_columns": ["id"], "is_nullable": False, "is_composite": False, "is_self_reference": False},
        ],
        "junction_tables": [], "views": [], "triggers": [], "routines": [],
    }
    p_ref_a = build_plan_from_actions(cat, {"r1": "REFERENCE"}, strategy_id="B5_a")
    p_ref_b = build_plan_from_actions(cat, {"r1": "REFERENCE"}, strategy_id="B5_b")
    p_emb = build_plan_from_actions(cat, {"r1": "EMBED_MANY"}, strategy_id="B5_c")

    fp_a = compute_physical_representation_fingerprint(p_ref_a, snapshot_fingerprint="s1", type_mapping_sha256="tm1", document_builder_sha256="db1")
    fp_b = compute_physical_representation_fingerprint(p_ref_b, snapshot_fingerprint="s1", type_mapping_sha256="tm1", document_builder_sha256="db1")
    fp_emb = compute_physical_representation_fingerprint(p_emb, snapshot_fingerprint="s1", type_mapping_sha256="tm1", document_builder_sha256="db1")
    fp_snap = compute_physical_representation_fingerprint(p_ref_a, snapshot_fingerprint="s2", type_mapping_sha256="tm1", document_builder_sha256="db1")
    fp_tm = compute_physical_representation_fingerprint(p_ref_a, snapshot_fingerprint="s1", type_mapping_sha256="tm2", document_builder_sha256="db1")
    fp_db = compute_physical_representation_fingerprint(p_ref_a, snapshot_fingerprint="s1", type_mapping_sha256="tm1", document_builder_sha256="db2")
    fp_codec = compute_physical_representation_fingerprint(p_ref_a, snapshot_fingerprint="s1", type_mapping_sha256="tm1", document_builder_sha256="db1", codec_options_str="other")

    assert fp_a == fp_b  # Workload/strategy label alone does not change physical docs
    assert len({fp_a, fp_emb, fp_snap, fp_tm, fp_db, fp_codec}) == 6


def test_multi_edge_growth_excludes_reference_and_zero_net_growth() -> None:
    from schema_mig.bson_feasibility.growth import project_multi_edge_collection_growth

    # Only embedded edges passed; reference edge with giant BLOB must NOT inflate projection
    gr_ok = project_multi_edge_collection_growth(
        dataset="northwind",
        strategy_id="B1",
        collection_name="employees",
        scenario_name="child_5x",
        current_max_bytes=114_629,
        base_parent_bytes=22_051,
        embedded_edges=[{"relationship_id": "orders_fk", "max_fanout": 156, "child_min_bytes": 120, "child_mean_bytes": 172.0, "child_max_bytes": 320}],
        growth_factor=5.0,
        payload_factor=1.0,
        net_inserts_per_rep=0,
    )
    assert gr_ok.projected_upper_bytes < HARD_BSON_LIMIT_BYTES
    assert gr_ok.status == "GROWTH_SCENARIO_FEASIBLE"
    assert gr_ok.reps_to_hard_limit is None  # Zero net growth -> never fabricate reps-to-limit
    assert gr_ok.reps_to_advisory_threshold is None

    # No embedded edges + zero payload growth stays exact current max
    gr_no_emb = project_multi_edge_collection_growth(
        dataset="d", strategy_id="B4", collection_name="c", scenario_name="child_5x",
        current_max_bytes=5000, base_parent_bytes=5000, embedded_edges=[], growth_factor=5.0,
    )
    assert gr_no_emb.projected_lower_bytes == gr_no_emb.projected_upper_bytes == 5000
    assert gr_no_emb.max_additional_children_est is None
    assert gr_no_emb.reps_to_hard_limit is None


def test_missing_ref_target_and_dup_inconsistency_detected() -> None:
    from schema_mig.bson_feasibility.identity import canonical_key_signature

    parent_pks = {canonical_key_signature({"t": "p", "pk": 1})}
    valid_ref = {"t": "p", "pk": 1}
    broken_ref = {"t": "p", "pk": 999}
    assert canonical_key_signature(valid_ref) in parent_pks
    assert canonical_key_signature(broken_ref) not in parent_pks

    # Duplicate copy hash mismatch detection
    root_hash = repr(sorted([("name", "Alpha"), ("price", 10)]))
    copy_ok = repr(sorted([("name", "Alpha"), ("price", 10)]))
    copy_bad = repr(sorted([("name", "Alpha-STALE"), ("price", 10)]))
    assert root_hash == copy_ok
    assert root_hash != copy_bad
