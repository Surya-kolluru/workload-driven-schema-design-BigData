"""Deterministic parameter-case generator for all SQL/MQL correspondence templates (Phase 7 — Section 11)."""
from __future__ import annotations

import json
import random
from typing import Any

from schema_mig.datasets.db import PROJECT_ROOT
from schema_mig.verification.models import ParameterCase, QueryCorrespondenceRecord

SCHEDULES_ROOT = PROJECT_ROOT / "data" / "workloads" / "schedules"
SNAP_VER = PROJECT_ROOT / "artifacts" / "workloads" / "snapshot_verification.json"


def _load_snapshot_fp(dataset: str) -> str:
    data = json.loads(SNAP_VER.read_text(encoding="utf-8"))
    return str(data["datasets"][dataset]["pre_canonical_sha256"])


def _sample_real_params_from_fitting(dataset: str, template_id: str, max_samples: int, rng: random.Random) -> list[dict[str, Any]]:
    """Collect real representative parameters deterministically from Phase 3 fitting schedules ONLY (never held-out!)."""
    candidates: list[dict[str, Any]] = []
    seen: set[str] = set()
    for p in sorted((SCHEDULES_ROOT / dataset).glob(f"{dataset}_*_fitting.jsonl")):
        for line in p.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            obj = json.loads(line)
            if obj.get("template_id") != template_id:
                continue
            ps = dict(obj.get("params_summary") or {})
            sig = json.dumps(ps, sort_keys=True)
            if sig not in seen:
                seen.add(sig)
                candidates.append(ps)
    if len(candidates) <= max_samples:
        return candidates
    return rng.sample(candidates, max_samples)


def _coerce_typed_params(raw_p: dict[str, Any], ptypes: dict[str, str]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for k, pt in ptypes.items():
        if k not in raw_p:
            continue
        v = raw_p[k]
        if pt == "int" and not isinstance(v, int):
            out[k] = int(str(v))
        else:
            out[k] = v
    return out


def _edge_cases_for_template(rec: QueryCorrespondenceRecord, dataset: str) -> list[tuple[str, dict[str, Any]]]:
    """Deterministic negative/boundary/empty/composite/NULL cases independent of fitting schedules."""
    tid = rec.template_id
    cases: list[tuple[str, dict[str, Any]]] = []

    if tid == "SAK_R01":
        cases.extend([("point_first", {"customer_id": 1}), ("nonexistent_pk", {"customer_id": 999999})])
    elif tid == "SAK_R02":
        cases.extend([("high_fanout_customer", {"customer_id": 148}), ("nonexistent_pk", {"customer_id": 999999})])
    elif tid == "SAK_R03":
        cases.extend([("multi_row_payments", {"customer_id": 526}), ("nonexistent_pk", {"customer_id": 999999})])
    elif tid == "SAK_R04":
        cases.extend([("point_first", {"film_id": 1}), ("nonexistent_pk", {"film_id": 999999})])
    elif tid == "SAK_R05":
        cases.extend([("nullable_fk_enum_pg", {"rating": "PG"}), ("nonexistent_enum_empty", {"rating": "NONE"})])
    elif tid == "SAK_R06":
        cases.extend([("zero_child_film_257", {"film_id": 257}), ("high_cast_film_508", {"film_id": 508})])
    elif tid == "SAK_R07":
        cases.extend([("cat_action", {"category_id": 1}), ("nonexistent_pk", {"category_id": 999})])
    elif tid == "SAK_R08":
        cases.extend([("multi_store_film_1", {"film_id": 1}), ("zero_inventory_film_14", {"film_id": 14})])
    elif tid == "SAK_R09":
        cases.extend([("store_1_multi_fk", {"store_id": 1}), ("nonexistent_pk", {"store_id": 999})])
    elif tid == "SAK_R10":
        cases.extend([("date_boundary_2005", {"staff_id": 1, "start_date": "2005-08-01"}), ("future_empty", {"staff_id": 1, "start_date": "2030-01-01"})])
    elif tid == "SAK_R11":
        cases.extend([("rental_with_payment", {"rental_id": 1}), ("nonexistent_pk", {"rental_id": 999999})])
    elif tid == "SAK_R12":
        cases.extend([("point_first", {"customer_id": 1}), ("nonexistent_pk", {"customer_id": 999999})])
    elif tid == "SAK_R13":
        cases.extend([("broad_2005", {"start_date": "2005-01-01"}), ("future_empty", {"start_date": "2030-01-01"})])
    elif tid == "SAK_R14":
        cases.append(("default_no_param", {}))
    elif tid == "SAK_R15":
        cases.extend([("window_2005", {"start_date": "2005-05-01", "end_date": "2005-09-01"}), ("empty_window", {"start_date": "2030-01-01", "end_date": "2030-02-01"})])
    elif tid == "SAK_R16":
        cases.extend([("min_films_25", {"min_films": 25}), ("empty_having", {"min_films": 999})])

    elif tid == "NW_R01":
        cases.extend([("point_alfki", {"customer_id": "ALFKI"}), ("nonexistent_pk", {"customer_id": "NOPE9"})])
    elif tid == "NW_R02":
        cases.extend([("high_fanout_savea", {"customer_id": "SAVEA"}), ("empty_cust_fissa", {"customer_id": "FISSA"})])
    elif tid == "NW_R03":
        cases.extend([("multi_line_order", {"order_id": 10248}), ("nonexistent_pk", {"order_id": 999999})])
    elif tid == "NW_R04":
        cases.extend([("cat_1_beverages", {"category_id": 1}), ("nonexistent_pk", {"category_id": 999})])
    elif tid == "NW_R05":
        cases.extend([("emp_1_orders", {"employee_id": 1}), ("nonexistent_pk", {"employee_id": 999})])
    elif tid == "NW_R06":
        cases.append(("self_join_null_ceo", {}))
    elif tid == "NW_R07":
        cases.extend([("emp_2_territories", {"employee_id": 2}), ("nonexistent_pk", {"employee_id": 999})])
    elif tid == "NW_R08":
        cases.extend([("shipper_2", {"shipper_id": 2}), ("nonexistent_pk", {"shipper_id": 999})])
    elif tid == "NW_R09":
        cases.extend([("hist_price_diff_11", {"product_id": 11}), ("nonexistent_pk", {"product_id": 999})])
    elif tid == "NW_R10":
        cases.extend([("broad_1996", {"start_date": "1996-01-01"}), ("future_empty", {"start_date": "2030-01-01"})])
    elif tid == "NW_R11":
        cases.append(("top_suppliers", {}))
    elif tid == "NW_R12":
        cases.append(("null_shipped_date", {}))
    elif tid == "NW_R13":
        cases.extend([("unicode_and_country_usa", {"country": "USA"}), ("empty_country", {"country": "Atlantis"})])
    elif tid == "NW_R14":
        cases.extend([("composite_pk_hit", {"order_id": 10248, "product_id": 11}), ("composite_partial_miss", {"order_id": 10248, "product_id": 999})])

    elif tid == "TPCH_R01":
        cases.extend([("point_cust_1", {"c_custkey": 1}), ("nonexistent_pk", {"c_custkey": 99999999})])
    elif tid == "TPCH_R02":
        cases.extend([("cust_1_orders", {"c_custkey": 1}), ("zero_child_cust_3", {"c_custkey": 3}), ("nonexistent_pk", {"c_custkey": 99999999})])
    elif tid == "TPCH_R03":
        cases.extend([("order_1_lines", {"o_orderkey": 1}), ("nonexistent_pk", {"o_orderkey": 99999999})])
    elif tid == "TPCH_R04":
        cases.extend([("part_1_suppliers", {"p_partkey": 1}), ("nonexistent_pk", {"p_partkey": 99999999})])
    elif tid == "TPCH_R05":
        cases.extend([("region_asia", {"r_name": "ASIA"}), ("nonexistent_region", {"r_name": "MARS"})])
    elif tid == "TPCH_R06":
        cases.extend([("region_europe", {"r_name": "EUROPE"}), ("nonexistent_region", {"r_name": "MARS"})])
    elif tid == "TPCH_R07":
        cases.extend([("composite_ps_hit", {"ps_partkey": 1, "ps_suppkey": 2}), ("composite_partial_miss", {"ps_partkey": 1, "ps_suppkey": 99999999})])
    elif tid == "TPCH_R08":
        cases.extend([("boundary_1998_09_02", {"ship_date": "1998-09-02"}), ("early_empty", {"ship_date": "1900-01-01"})])
    elif tid == "TPCH_R09":
        cases.extend([("building_1995_03_15", {"mktsegment": "BUILDING", "order_date": "1995-03-15"}), ("nonexistent_seg", {"mktsegment": "NONE", "order_date": "1995-03-15"})])
    elif tid == "TPCH_R10":
        cases.extend([("qtr_1993_07", {"start_date": "1993-07-01", "end_date": "1993-10-01"}), ("empty_window", {"start_date": "2030-01-01", "end_date": "2030-04-01"})])
    elif tid == "TPCH_R11":
        cases.extend([("asia_1994", {"r_name": "ASIA", "start_date": "1994-01-01", "end_date": "1995-01-01"}), ("empty_region", {"r_name": "MARS", "start_date": "1994-01-01", "end_date": "1995-01-01"})])
    elif tid == "TPCH_R12":
        cases.extend([("q6_1994", {"start_date": "1994-01-01", "end_date": "1995-01-01", "disc_low": "0.05", "disc_high": "0.07", "max_qty": "24.00"}), ("empty_scalar_null_check", {"start_date": "2030-01-01", "end_date": "2031-01-01", "disc_low": "0.05", "disc_high": "0.07", "max_qty": "24.00"})])
    elif tid == "TPCH_R13":
        cases.extend([("returns_1993_10", {"start_date": "1993-10-01", "end_date": "1994-01-01"}), ("empty_window", {"start_date": "2030-01-01", "end_date": "2030-04-01"})])
    elif tid == "TPCH_R14":
        cases.extend([("brand_13", {"p_brand": "Brand#13"}), ("nonexistent_brand", {"p_brand": "Brand#99"})])

    # Supplemental probes
    elif tid == "SUP_SAK_GEOM":
        cases.append(("address_1_geom", {"address_id": 1}))
    elif tid == "SUP_SAK_EMPTY_AGG":
        cases.extend([("cust_1_agg", {"customer_id": 1}), ("empty_agg_null_vs_zero", {"customer_id": 999999})])
    elif tid == "SUP_NW_BLOB_ASSOC":
        cases.extend([("emp_1_blob_assoc", {"employee_id": 1}), ("emp_2_blob_assoc", {"employee_id": 2})])
    elif tid == "SUP_NW_COLLATION":
        cases.extend([("exact_case_germany", {"country": "Germany"}), ("lowercase_collation_probe", {"country": "germany"})])

    return cases


def build_parameter_cases(
    registry: list[QueryCorrespondenceRecord],
    *,
    seed: int = 20260701,
    max_fitting_samples_per_template: int = 2,
) -> list[ParameterCase]:
    """Generate reproducible seeded parameter cases per applicable dataset and read template."""
    rng = random.Random(seed)
    cases: list[ParameterCase] = []

    for rec in registry:
        if rec.operation_type != "SELECT":
            continue
        for ds in rec.applicable_datasets:
            snap_fp = _load_snapshot_fp(ds)
            seen_sigs: set[str] = set()
            # 1. Fixed adversarial/edge cases
            for cat, params in _edge_cases_for_template(rec, ds):
                sig = json.dumps(params, sort_keys=True)
                if sig in seen_sigs:
                    continue
                seen_sigs.add(sig)
                cases.append(
                    ParameterCase(
                        case_id=f"{ds}__{rec.template_id}__{cat}",
                        template_id=rec.template_id,
                        dataset_family=rec.dataset_family,
                        dataset=ds,
                        parameters=params,
                        case_category=cat,
                        parameter_generation_method="deterministic_edge_boundary",
                        seed=seed,
                        snapshot_fingerprint=snap_fp,
                        ordering_mode=rec.ordering_mode,
                        expected_output_columns=rec.expected_output_columns,
                        is_supplemental=rec.is_supplemental,
                    )
                )

            # 2. Sampled real parameters from fitting schedules ONLY (if template accepts parameters)
            if rec.parameters and not rec.is_supplemental:
                sampled = _sample_real_params_from_fitting(ds, rec.template_id, max_fitting_samples_per_template, rng)
                for idx, raw_p in enumerate(sampled, 1):
                    typed_p = _coerce_typed_params(raw_p, rec.parameter_types)
                    sig = json.dumps(typed_p, sort_keys=True)
                    if sig in seen_sigs or len(typed_p) != len(rec.parameters):
                        continue
                    seen_sigs.add(sig)
                    cases.append(
                        ParameterCase(
                            case_id=f"{ds}__{rec.template_id}__fitting_sample_{idx}",
                            template_id=rec.template_id,
                            dataset_family=rec.dataset_family,
                            dataset=ds,
                            parameters=typed_p,
                            case_category="sampled_fitting_source_value",
                            parameter_generation_method="seeded_fitting_schedule_sample",
                            seed=seed,
                            snapshot_fingerprint=snap_fp,
                            ordering_mode=rec.ordering_mode,
                            expected_output_columns=rec.expected_output_columns,
                            is_supplemental=False,
                        )
                    )
    return cases


def manifest_summary(cases: list[ParameterCase]) -> dict[str, Any]:
    return {
        "total_cases": len(cases),
        "workload_read_cases": sum(1 for c in cases if not c.is_supplemental),
        "supplemental_probe_cases": sum(1 for c in cases if c.is_supplemental),
        "cases": [c.model_dump() for c in cases],
    }
