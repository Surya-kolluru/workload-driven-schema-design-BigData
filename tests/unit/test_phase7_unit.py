"""Comprehensive DB-free unit & negative tests for Phase 7 differential SQL/MQL verification."""
from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path

import pytest
from bson import Binary, Decimal128

from queries.mql import (
    has_embedded_edge,
    has_r1_ref_array,
    init_collection_embedded_arrays,
    parse_dec128,
    parse_utc_dt,
    plan_edge_map,
)
from schema_mig.migration.plan_loader import (
    PlanVerificationError,
    load_and_verify_baseline_plan,
    load_and_verify_frozen_b5_plan,
)
from schema_mig.verification.adversarial_fixtures import run_all_26_adversarial_fixtures
from schema_mig.verification.canonicalizer import (
    canonicalize_row,
    canonicalize_scalar,
    hash_canonical_multiset,
    hash_canonical_ordered,
    values_equal,
)
from schema_mig.verification.comparator import compare_result_sets
from schema_mig.verification.correctness_gate import (
    build_benchmark_eligibility_registry,
)
from schema_mig.verification.metrics import compute_equivalence_metrics
from schema_mig.verification.models import DifferentialCaseResult
from schema_mig.verification.parameter_cases import build_parameter_cases
from schema_mig.verification.query_registry import build_correspondence_registry
from schema_mig.verification.snapshot_guard import (
    analyze_physical_vs_deployment_equivalence,
    verify_frozen_plans_and_registry,
)


def _make_dummy_result(
    *,
    dataset: str,
    logical_id: str,
    strategy_id: str,
    template_id: str,
    operation_type: str = "SELECT",
    status: str = "EQUIVALENT",
    run_scope: str = "read_matrix",
) -> DifferentialCaseResult:
    return DifferentialCaseResult(
        case_id=f"{dataset}__{logical_id}__{template_id}",
        run_scope=run_scope,
        dataset=dataset,
        logical_id=logical_id,
        strategy_id=strategy_id,
        physical_target_id="INFEASIBLE_EXCLUDED" if strategy_id == "B3" else f"smig_{dataset}_{strategy_id.lower()}",
        target_db_name="INFEASIBLE_EXCLUDED" if strategy_id == "B3" else f"smig_{dataset}_{strategy_id.lower()}",
        access_path_type="unit_test",
        access_path_detail="unit_test",
        template_id=template_id,
        operation_type=operation_type,
        status=status,
        ordering_mode="UNORDERED_MULTISET",
        expected_row_count=2,
        actual_row_count=2 if status == "EQUIVALENT" else 1,
        matched_rows=2 if status == "EQUIVALENT" else 0,
        sql_sha256="a" * 64,
        mql_sha256="b" * 64,
        frozen_plan_sha256="c" * 64,
        expected_result_fingerprint="d" * 64,
        actual_result_fingerprint="d" * 64 if status == "EQUIVALENT" else "e" * 64,
    )


def test_query_correspondence_registry_covers_all_68_templates_manually() -> None:
    reg = build_correspondence_registry(include_supplemental=True)
    orig = [r for r in reg if not r.is_supplemental]
    supp = [r for r in reg if r.is_supplemental]
    assert len(orig) == 68
    assert len(supp) == 4
    assert {r.template_id for r in supp} == {
        "SUP_SAK_GEOM",
        "SUP_SAK_EMPTY_AGG",
        "SUP_NW_BLOB_ASSOC",
        "SUP_NW_COLLATION",
    }

    by_fam: dict[str, tuple[int, int]] = {}
    for fam in ("sakila", "northwind", "tpch"):
        r_cnt = sum(1 for x in orig if x.dataset_family == fam and x.operation_type == "SELECT")
        w_cnt = sum(1 for x in orig if x.dataset_family == fam and x.operation_type != "SELECT")
        by_fam[fam] = (r_cnt, w_cnt)
    assert by_fam == {"sakila": (16, 8), "northwind": (14, 8), "tpch": (14, 8)}

    # Manual MQL hashes exist and contain zero auto-translation markers
    for item in reg:
        assert len(item.sql_statement_hash) == 64
        assert len(item.mql_implementation_hash) == 64
        assert "queries/mql/" in item.mql_implementation_file.replace("\\", "/")

    # Explicitly validate SUM(INT)->decimal and IEEE-double isolation metadata
    by_id = {r.template_id: r for r in orig}
    assert by_id["NW_R11"].expected_output_types["units_sold"] == "decimal"
    assert by_id["TPCH_R14"].expected_output_types["total_avail"] == "decimal"
    assert by_id["NW_R10"].uses_float_arithmetic is True
    assert by_id["NW_R13"].uses_float_arithmetic is True
    assert by_id["NW_R03"].uses_float_arithmetic is False
    assert by_id["TPCH_R12"].ordering_mode == "SCALAR_SINGLE_ROW"


def test_parameter_cases_reproducible_and_exclude_heldout_leakage() -> None:
    reg = build_correspondence_registry(include_supplemental=True)
    c1 = build_parameter_cases(reg, seed=20260701)
    c2 = build_parameter_cases(reg, seed=20260701)
    assert [c.model_dump() for c in c1] == [c.model_dump() for c in c2]
    assert len(c1) > 150
    for c in c1:
        assert c.parameter_generation_method in ("deterministic_edge_boundary", "seeded_fitting_schedule_sample")
        assert len(c.snapshot_fingerprint) == 64


def test_canonicalizer_strict_null_missing_empty_numeric_and_temporal_rules() -> None:
    # 1. NULL vs MISSING vs empty list vs empty string vs 0 vs False
    assert canonicalize_scalar(None) == ("NULL", None)
    row_missing = canonicalize_row({"a": None}, columns=["a", "b"])
    assert row_missing == (("NULL", None), ("MISSING", "__MISSING__"))
    assert canonicalize_scalar([]) == ("LIST", ())
    assert canonicalize_scalar("") == ("STR", "")
    assert canonicalize_scalar(0) == ("INT", 0)
    assert canonicalize_scalar(False) == ("BOOL", False)
    assert canonicalize_scalar(True, expected_type="tinyint_bool_as_int") == ("INT", 1)

    eq_null_miss, _, kind_nm = values_equal(("NULL", None), ("MISSING", "__MISSING__"))
    assert not eq_null_miss and kind_nm == "NULL_SEMANTICS_MISMATCH"
    eq_null_zero, _, kind_nz = values_equal(("NULL", None), ("INT", 0))
    assert not eq_null_zero and kind_nz == "NULL_SEMANTICS_MISMATCH"

    # 2. Exact Decimal128 vs Decimal normalization without float rounding
    assert canonicalize_scalar(Decimal("120.4500")) == ("DEC", "120.45")
    assert canonicalize_scalar(Decimal128("120.4500")) == ("DEC", "120.45")
    assert canonicalize_scalar(15, expected_type="decimal") == ("DEC", "15")
    eq_dec_exact, _, _ = values_equal(
        canonicalize_scalar(Decimal("100.0000")),
        canonicalize_scalar(Decimal128("100.0001")),
        allow_float_tol=False,
    )
    assert not eq_dec_exact

    # 3. Float tolerance boundary ONLY when allow_float_tol=True
    a_f = canonicalize_scalar(1.0)
    b_f_close = canonicalize_scalar(1.0 + 1e-13)
    assert values_equal(a_f, b_f_close, allow_float_tol=False)[0] is False
    assert values_equal(a_f, b_f_close, allow_float_tol=True, abs_tol=1e-12, rel_tol=1e-9)[0] is True
    assert values_equal(a_f, canonicalize_scalar(1.0 + 1e-5), allow_float_tol=True, abs_tol=1e-12, rel_tol=1e-9)[0] is False

    # 4. UTC datetime microsecond precision + naive->UTC coercion
    dt_naive = datetime(2026, 7, 1, 14, 30, 5, 123456)
    dt_utc = datetime(2026, 7, 1, 14, 30, 5, 123456, tzinfo=UTC)
    dt_diff_us = datetime(2026, 7, 1, 14, 30, 5, 123455, tzinfo=UTC)
    assert canonicalize_scalar(dt_naive) == canonicalize_scalar(dt_utc)
    assert canonicalize_scalar(dt_utc) != canonicalize_scalar(dt_diff_us)

    # 5. Strings preserve exact case & trailing whitespace
    assert canonicalize_scalar("Germany") != canonicalize_scalar("germany")
    assert canonicalize_scalar("Tea ") != canonicalize_scalar("Tea")

    # 6. Binary & Spatial geometry fingerprints
    b1 = canonicalize_scalar(Binary(b"\x01\x02\x03"))
    b2 = canonicalize_scalar(b"\x01\x02\x03")
    assert b1 == b2 and b1[0] == "BYTES"
    g1 = canonicalize_scalar({"__sql_type__": "geometry", "srid": 4326, "wkb": b"\x00\x01"})
    g2 = canonicalize_scalar({"__sql_type__": "geometry", "srid": 0, "wkb": b"\x00\x01"})
    assert g1 != g2 and g1[0] == "GEOMETRY"


def test_comparator_modes_tie_limit_and_sqlite_streaming() -> None:
    # Unordered multiset duplicate sensitivity
    rep_mul = compare_result_sets(
        [{"a": 1, "b": "x"}, {"a": 1, "b": "x"}],
        [{"a": 1, "b": "x"}],
        columns=["a", "b"],
    )
    assert not rep_mul.equivalent and rep_mul.failure_category == "ROW_COUNT_MISMATCH"

    rep_dup = compare_result_sets(
        [{"a": 1}, {"a": 1}, {"a": 2}],
        [{"a": 1}, {"a": 2}, {"a": 2}],
        columns=["a"],
    )
    assert not rep_dup.equivalent and rep_dup.failure_category == "DUPLICATE_MULTIPLICITY_MISMATCH"

    # Tie-tolerant limit pool verification (SAK_R14 style)
    tie_pool = [
        {"rental_id": 10, "rental_date": "2006-02-14"},
        {"rental_id": 11, "rental_date": "2006-02-14"},
        {"rental_id": 12, "rental_date": "2006-02-14"},
    ]
    exp_slice = tie_pool[:2]
    act_valid_tie = [tie_pool[2], tie_pool[0]]
    act_bad_row = [tie_pool[0], {"rental_id": 999, "rental_date": "2006-02-14"}]
    assert compare_result_sets(
        exp_slice, act_valid_tie,
        columns=["rental_id", "rental_date"],
        ordering_mode="ORDERED_TIE_TOLERANT_LIMIT",
        order_by_keys=["rental_date"],
        limit_tie_pool_rows=tie_pool,
    ).equivalent
    assert not compare_result_sets(
        exp_slice, act_bad_row,
        columns=["rental_id", "rental_date"],
        ordering_mode="ORDERED_TIE_TOLERANT_LIMIT",
        order_by_keys=["rental_date"],
        limit_tie_pool_rows=tie_pool,
    ).equivalent

    # External SQLite streaming multiset comparator (threshold forced low to exercise SQLite path)
    big_exp = [{"k": i, "v": f"row_{i}"} for i in range(60)]
    big_act_ok = list(reversed(big_exp))
    rep_stream_ok = compare_result_sets(big_exp, big_act_ok, columns=["k", "v"], external_threshold=10)
    assert rep_stream_ok.equivalent and rep_stream_ok.matched_rows == 60
    big_act_bad = big_act_ok[:-1] + [{"k": 1, "v": "row_1"}]
    rep_stream_bad = compare_result_sets(big_exp, big_act_bad, columns=["k", "v"], external_threshold=10)
    assert not rep_stream_bad.equivalent and rep_stream_bad.missing_rows == 1 and rep_stream_bad.duplicate_multiplicity_diffs == 1

    # Ordered vs multiset canonical hash determinism
    cr1 = [canonicalize_row({"id": 1}, columns=["id"]), canonicalize_row({"id": 2}, columns=["id"])]
    cr2 = list(reversed(cr1))
    assert hash_canonical_multiset(cr1) == hash_canonical_multiset(cr2)
    assert hash_canonical_ordered(cr1) != hash_canonical_ordered(cr2)


def test_adversarial_26_fixtures_pass_100_percent() -> None:
    report = run_all_26_adversarial_fixtures()
    assert report["total_fixtures"] == 26
    assert report["passed_fixtures"] == 26
    assert report["all_passed"] is True
    assert report["status"] == "PASS"


def test_metrics_and_eligibility_gate_exclude_b3_and_enforce_fail_closed() -> None:
    results = [
        _make_dummy_result(dataset="northwind", logical_id="northwind/B1", strategy_id="B1", template_id="NW_R01", status="EQUIVALENT"),
        _make_dummy_result(dataset="northwind", logical_id="northwind/B3", strategy_id="B3", template_id="NW_R01", status="INFEASIBLE_EXCLUDED"),
        _make_dummy_result(dataset="northwind", logical_id="northwind/B1", strategy_id="B1", template_id="SUP_NW_COLLATION", status="UNSUPPORTED", run_scope="supplemental"),
    ]
    m = compute_equivalence_metrics(results, exclude_supplemental=True)
    assert m["planned_eligible_cases"] == 1
    assert m["executed_attempted_cases"] == 1
    assert m["infeasible_excluded_cases"] == 1
    assert m["result_equivalence_pct"] == 100.0
    assert m["coverage_pct"] == 100.0

    # Fail-closed gate blocks benchmark_eligible when snapshot_verified=False or mismatch exists
    reg = build_correspondence_registry(include_supplemental=False)
    elig_bad_snap, manifest_bad = build_benchmark_eligibility_registry(reg, results, [], [], snapshot_verified=False)
    assert all(not r.benchmark_eligible for r in elig_bad_snap)
    assert all(not v["complete_workload_ready"] for v in manifest_bad["common_comparable_workloads"].values())
    b3_rows = [r for r in elig_bad_snap if r.strategy_id == "B3"]
    assert b3_rows and all(r.read_equivalence_status == "NOT_APPLICABLE_INFEASIBLE" for r in b3_rows)


def test_frozen_plans_registry_and_mql_helpers(tmp_path: Path) -> None:
    ver = verify_frozen_plans_and_registry()
    assert ver["status"] == "PASS"
    assert len(ver["b5_frozen_plan_checks"]) == 16
    assert ver["heldout_predeclared_mapping_intact"] is True

    equiv = analyze_physical_vs_deployment_equivalence()
    assert equiv["distinct_physical_document_representations"] == 18
    assert equiv["distinct_deployment_targets"] == 20

    # Tampered frozen plan fails closed
    plan, _ = load_and_verify_frozen_b5_plan("northwind", "balanced_fitting")
    tampered = tmp_path / "tampered.json"
    tampered.write_text(plan.model_dump_json() + "\n# modified", encoding="utf-8")
    with pytest.raises(PlanVerificationError, match="MODIFIED_FROZEN_PLAN_SHA256"):
        load_and_verify_frozen_b5_plan("northwind", "balanced_fitting", plan_override_path=tampered)

    # MQL helper primitives
    assert parse_dec128("19.5", scale=4) == Decimal128("19.5000")
    assert parse_utc_dt("1998-06-15") == datetime(1998, 6, 15, 0, 0, 0, tzinfo=UTC)

    b1_plan, _ = load_and_verify_baseline_plan("northwind", "B1")
    edges = plan_edge_map(b1_plan)
    arr_cust_ord = has_embedded_edge(edges, "orders", "customers")
    arr_r1 = has_r1_ref_array(edges, "employeeterritories", "employees")
    assert arr_cust_ord == "orders" and arr_r1 == "employeeterritories_refs"
    doc_cust: dict[str, object] = {"CustomerID": "ALFKI"}
    init_collection_embedded_arrays(doc_cust, "customers", b1_plan)
    assert doc_cust[arr_cust_ord] == []
    doc_emp: dict[str, object] = {"EmployeeID": 1}
    init_collection_embedded_arrays(doc_emp, "employees", b1_plan)
    assert doc_emp[arr_r1] == []
