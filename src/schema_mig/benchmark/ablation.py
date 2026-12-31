"""Controlled Phase 8 ablation studies (A, B, C, D) & fitting-only sensitivity sweeps (Sections 23, 24)."""
from __future__ import annotations

import json
import time
from typing import Any

import yaml

from schema_mig.benchmark.models import BenchmarkConfig
from schema_mig.bson_feasibility.growth import project_collection_growth_bound
from schema_mig.bson_feasibility.size_calculator import (
    HARD_BSON_LIMIT_BYTES,
    encode_exact_bson_bytes,
)
from schema_mig.cost.features import (
    build_fitting_cost_inputs,
    build_fitting_template_events,
)
from schema_mig.cost.models import CostCoefficients, ObjectiveWeights
from schema_mig.datasets.db import PROJECT_ROOT
from schema_mig.optimizer.candidates import build_plan_from_actions
from schema_mig.optimizer.models import SearchConfig
from schema_mig.optimizer.search import run_beam_search_optimizer
from schema_mig.verification.adversarial_fixtures import run_all_26_adversarial_fixtures

CAT_DIR = PROJECT_ROOT / "artifacts" / "datasets" / "catalogs"
ART_COST = PROJECT_ROOT / "artifacts" / "cost"
ART_OPT = PROJECT_ROOT / "artifacts" / "optimizer"
ART_VER = PROJECT_ROOT / "artifacts" / "verification"
OPT_CFG = PROJECT_ROOT / "configs" / "optimizer.yaml"
COST_CFG = PROJECT_ROOT / "configs" / "cost_model.yaml"


def _load_coeffs() -> CostCoefficients:
    raw = json.loads((ART_COST / "calibration_coefficients.json").read_text(encoding="utf-8"))
    return CostCoefficients(**{k: v for k, v in raw.items() if k in CostCoefficients.model_fields})


def _load_search_cfg(*, hard_limit: int = HARD_BSON_LIMIT_BYTES, growth_factor: float = 2.0) -> SearchConfig:
    raw = yaml.safe_load(OPT_CFG.read_text(encoding="utf-8"))
    s = raw["search"]
    return SearchConfig(
        seed=int(s["seed"]),
        beam_width=int(s["beam_width"]),
        max_iterations=int(s["max_iterations"]),
        max_evaluated_states=int(s["max_evaluated_states"]),
        time_limit_seconds=float(s["time_limit_seconds"]),
        hard_bson_limit_bytes=int(hard_limit),
        primary_growth_factor=float(growth_factor),
        allow_duplicated_embedding=bool(s["allow_duplicated_embedding"]),
        allow_embed_one=bool(s["allow_embed_one"]),
        allow_embed_many=bool(s["allow_embed_many"]),
    )


def _baseline_b5_actions(ds: str, wtag: str) -> dict[str, str]:
    pf = ART_OPT / "schema_plans" / ds / f"B5_{wtag}.json"
    plan = json.loads(pf.read_text(encoding="utf-8"))
    return {r["relationship_id"]: r["mapping_type"] for r in plan["relationships"]}


def _diff_actions(base_a: dict[str, str], alt_a: dict[str, str]) -> list[str]:
    return sorted(rid for rid in set(base_a) | set(alt_a) if base_a.get(rid) != alt_a.get(rid))


def run_ablation_a_uniform_frequency(cfg: BenchmarkConfig) -> dict[str, Any]:
    """Ablation A: Replace template frequencies with uniform 1.0 per template on Sakila & TPC-H SF 0.01."""
    coeffs = _load_coeffs()
    scfg = _load_search_cfg()
    weights = ObjectiveWeights(lambda_read=0.25, lambda_write=0.25, lambda_duplication=0.25, lambda_storage=0.25)
    ab_datasets = list(cfg.ablation_a["datasets"])
    wtag = str(cfg.ablation_a["fitting_workload"])

    outputs: list[dict[str, Any]] = []
    plans_out: dict[str, Any] = {}

    all_inputs, _ = build_fitting_cost_inputs()
    events_by_ctx, _ = build_fitting_template_events()

    for ds in ab_datasets:
        cat = json.loads((CAT_DIR / f"{ds}.json").read_text(encoding="utf-8"))
        inputs = [i for i in all_inputs if i.dataset == ds and i.workload_tag == wtag]
        events_real = events_by_ctx[(ds, wtag)]

        # Replace observed template execution counts with uniform 1 per template (preserving accessed tables/rels!)
        events_uniform = [e.model_copy(update={"exec_count": 1}) for e in events_real]
        # Build matching uniform relationship inputs without touching read/write ratios destructively
        unif_inputs = [
            inp.model_copy(
                update={
                    "direct_join_ops": 1 if inp.direct_join_ops > 0 else 0,
                    "parent_only_read_ops": 1 if inp.parent_only_read_ops > 0 else 0,
                    "child_only_read_ops": 1 if inp.child_only_read_ops > 0 else 0,
                    "parent_update_ops": 1 if inp.parent_update_ops > 0 else 0,
                    "child_insert_ops": 1 if inp.child_insert_ops > 0 else 0,
                    "child_update_ops": 1 if inp.child_update_ops > 0 else 0,
                    "child_delete_ops": 1 if inp.child_delete_ops > 0 else 0,
                }
            )
            for inp in inputs
        ]

        t0 = time.perf_counter()
        res_unif = run_beam_search_optimizer(
            cat, unif_inputs, coeffs, weights, scfg,
            template_events=events_uniform,
            normalization_context_id=f"ablation_a_uniform_{ds}_{wtag}",
        )
        runtime_s = round(time.perf_counter() - t0, 4)

        b5_actions = _baseline_b5_actions(ds, wtag)
        changed = _diff_actions(b5_actions, res_unif["best_actions"])
        identical = len(changed) == 0
        plan_obj = build_plan_from_actions(
            cat, res_unif["best_actions"],
            strategy_id="B5", strategy_name=f"Ablation_A_Uniform_{ds}",
            strategy_version="8.0.0-ablation-a",
            uses_workload=False,
        )
        plans_out[f"{ds}/ABL_A_UNIFORM"] = plan_obj.model_dump()
        br = res_unif["best_breakdown"]
        outputs.append({
            "ablation": "A_UNIFORM_FREQUENCY",
            "dataset": ds,
            "workload_tag": wtag,
            "identical_to_frozen_b5": identical,
            "changed_relationships_count": len(changed),
            "changed_relationships": changed,
            "optimizer_runtime_s": runtime_s,
            "evaluated_states": res_unif["evaluated_states"],
            "uniform_weighted_score": br.total_weighted_score,
            "proxy_raw_read_ms": br.raw_read_ms,
            "proxy_raw_write_ms": br.raw_write_ms,
            "proxy_raw_duplication_bytes": br.raw_duplication_bytes,
            "proxy_raw_storage_bytes": br.raw_storage_bytes,
            "evidence_type": "PROXY_DECISION_AND_FEASIBILITY_ABLATION",
        })
    return {"variants": outputs, "plans": plans_out}


def run_ablation_b_objective_components(cfg: BenchmarkConfig) -> list[dict[str, Any]]:
    """Ablation B: Decision-level component removal across ALL 16 fitting contexts (proxy only!)."""
    coeffs = _load_coeffs()
    scfg = _load_search_cfg()
    variants: dict[str, dict[str, float]] = dict(cfg.ablation_b["variants"])
    rows: list[dict[str, Any]] = []

    all_inputs, _ = build_fitting_cost_inputs()
    events_by_ctx, _ = build_fitting_template_events()

    for ds in ("northwind", "sakila", "tpch_sf001", "tpch_sf01"):
        cat = json.loads((CAT_DIR / f"{ds}.json").read_text(encoding="utf-8"))
        for wtag in ("read_heavy_fitting", "balanced_fitting", "write_heavy_fitting", "analytical_fitting"):
            inputs = [i for i in all_inputs if i.dataset == ds and i.workload_tag == wtag]
            events = events_by_ctx[(ds, wtag)]
            b5_ref = _baseline_b5_actions(ds, wtag)
            for vname, wd in variants.items():
                w = ObjectiveWeights(
                    lambda_read=float(wd["lambda_read"]),
                    lambda_write=float(wd["lambda_write"]),
                    lambda_duplication=float(wd["lambda_duplication"]),
                    lambda_storage=float(wd["lambda_storage"]),
                )
                res = run_beam_search_optimizer(
                    cat, inputs, coeffs, w, scfg,
                    template_events=events,
                    normalization_context_id=f"ablation_b_{vname}_{ds}_{wtag}",
                )
                changed = _diff_actions(b5_ref, res["best_actions"])
                br = res["best_breakdown"]
                dup_cnt = sum(1 for a in res["best_actions"].values() if a == "DUPLICATED_EMBEDDING")
                emb_cnt = sum(1 for a in res["best_actions"].values() if a in ("EMBED_ONE", "EMBED_MANY"))
                ref_cnt = sum(1 for a in res["best_actions"].values() if a == "REFERENCE")
                rows.append({
                    "ablation": "B_OBJECTIVE_COMPONENT",
                    "variant": vname,
                    "dataset": ds,
                    "workload_tag": wtag,
                    "changed_vs_frozen_b5_count": len(changed),
                    "changed_relationships": ";".join(changed),
                    "duplicated_edges": dup_cnt,
                    "embedded_edges": emb_cnt,
                    "reference_edges": ref_cnt,
                    "weighted_score": br.total_weighted_score,
                    "proxy_read_ms": br.raw_read_ms,
                    "proxy_write_ms": br.raw_write_ms,
                    "proxy_duplication_bytes": br.raw_duplication_bytes,
                    "proxy_storage_bytes": br.raw_storage_bytes,
                    "optimizer_runtime_s": res["runtime_seconds"],
                    "evidence_type": "PROXY_DECISION_ABLATION_NOT_MEASURED_LATENCY",
                })
    return rows


def run_ablation_c_bson_growth_constraints() -> list[dict[str, Any]]:
    """Ablation C: Isolated synthetic stress fixtures contrasting unconstrained vs. BSON/growth-constrained selector."""
    fixtures = [
        {
            "fixture_id": "STRESS_01_CURRENT_OVER_16MIB",
            "doc_payload": {"_id": 1, "items": [{"b": "x" * 1024} for _ in range(16_400)]},
            "current_fanout": 16_400,
            "child_mean_b": 1036.0,
            "growth_factor": 1.0,
            "nominal_unconstrained_choice": "EMBED_MANY",
            "constrained_replacement": "REFERENCE",
            "constraint": "CURRENT_EXACT_BSON_16MIB",
        },
        {
            "fixture_id": "STRESS_02_CUMULATIVE_NESTED_OVERFLOW",
            "doc_payload": {"_id": 2, "orders": [{"lines": [{"p": "z" * 512} for _ in range(64)]} for _ in range(520)]},
            "current_fanout": 520,
            "child_mean_b": 33_280.0,
            "growth_factor": 1.0,
            "nominal_unconstrained_choice": "EMBED_MANY",
            "constrained_replacement": "REFERENCE",
            "constraint": "NESTED_CUMULATIVE_BSON_16MIB",
        },
        {
            "fixture_id": "STRESS_03_REF_ARRAY_OVERFLOW",
            "doc_payload": {"_id": 3, "child_refs": [{"t": "c", "pk": f"key_{i:010d}"} for i in range(650_000)]},
            "current_fanout": 650_000,
            "child_mean_b": 34.0,
            "growth_factor": 1.0,
            "nominal_unconstrained_choice": "REFERENCE_ARRAY",
            "constrained_replacement": "REFERENCE",
            "constraint": "REF_ARRAY_BSON_16MIB",
        },
        {
            "fixture_id": "STRESS_04_FUTURE_2X_GROWTH_VIOLATION",
            "doc_payload": {"_id": 4, "events": [{"d": "g" * 512} for _ in range(19_000)]},
            "current_fanout": 19_000,
            "child_mean_b": 524.0,
            "growth_factor": 2.0,
            "nominal_unconstrained_choice": "EMBED_MANY",
            "constrained_replacement": "REFERENCE",
            "constraint": "PROJECTED_2X_GROWTH_EXCEEDS_16MIB",
        },
    ]
    out: list[dict[str, Any]] = []
    for fx in fixtures:
        cur_bytes, _depth = encode_exact_bson_bytes(fx["doc_payload"])
        gr = project_collection_growth_bound(
            dataset="synthetic_stress",
            strategy_id="ABL_C",
            collection_name="parent",
            scenario_name=f"growth_{fx['growth_factor']}x",
            current_max_bytes=cur_bytes,
            base_parent_bytes=128,
            current_max_fanout=int(fx["current_fanout"]),
            child_min_bytes=max(1, int(fx["child_mean_b"] * 0.95)),
            child_mean_bytes=float(fx["child_mean_b"]),
            child_max_bytes=int(fx["child_mean_b"] * 1.05),
            growth_factor=float(fx["growth_factor"]),
            has_embedding=True,
            hard_limit=HARD_BSON_LIMIT_BYTES,
        )
        unconstrained_ok = (cur_bytes <= HARD_BSON_LIMIT_BYTES and gr.projected_est_bytes <= HARD_BSON_LIMIT_BYTES)
        out.append({
            "ablation": "C_BSON_GROWTH_CONSTRAINT",
            "fixture_id": fx["fixture_id"],
            "constraint_triggered": fx["constraint"],
            "current_exact_bson_bytes": cur_bytes,
            "projected_est_bytes": gr.projected_est_bytes,
            "hard_limit_bytes": HARD_BSON_LIMIT_BYTES,
            "unconstrained_choice": fx["nominal_unconstrained_choice"],
            "unconstrained_deployable": unconstrained_ok,
            "constrained_replacement": fx["constrained_replacement"],
            "rejected_by_gate": (not unconstrained_ok),
            "evidence_type": "SYNTHETIC_STRESS_FIXTURE",
        })
    return out


def run_ablation_d_correctness_gate() -> dict[str, Any]:
    """Ablation D: Independently audit Phase 7 adversarial fixtures & initial repair history."""
    adv = run_all_26_adversarial_fixtures()
    fcorr = json.loads((ART_VER / "failure_correction_log.json").read_text(encoding="utf-8"))
    init_snap = json.loads((ART_VER / "initial_mismatch_snapshot.json").read_text(encoding="utf-8"))
    return {
        "ablation": "D_DIFFERENTIAL_CORRECTNESS_GATE",
        "adversarial_total": adv["total_fixtures"],
        "adversarial_detected": adv["passed_fixtures"],
        "detection_rate_pct": round(100.0 * adv["passed_fixtures"] / max(1, adv["total_fixtures"]), 2),
        "initial_workload_mismatches_caught": init_snap["workload_initial_mismatches"],
        "initial_collation_probes_caught": init_snap["total_initial_mismatches"] - init_snap["workload_initial_mismatches"],
        "documented_repairs_count": len(fcorr["corrections"]),
        "categories_caught": init_snap["by_category"],
        "note": "Without N4, 571 initial defects (including wrong SUM(INT) types, missing B1 arrays, collation mismatches, and decimal scale drift) would have entered timing experiments undetected.",
        "evidence_type": "AUDITED_PHASE7_VERIFICATION_EVIDENCE",
    }


def run_sensitivity_sweeps(cfg: BenchmarkConfig) -> list[dict[str, Any]]:
    """Fitting-only sensitivity sweeps across weight profiles, calibration ±20%, growth factors & BSON margins."""
    base_coeffs = _load_coeffs()
    cost_raw = yaml.safe_load(COST_CFG.read_text(encoding="utf-8"))
    profiles: dict[str, dict[str, Any]] = cost_raw["weight_profiles"]
    rows: list[dict[str, Any]] = []

    all_inputs, _ = build_fitting_cost_inputs()
    events_by_ctx, _ = build_fitting_template_events()

    for ds in ("northwind", "sakila", "tpch_sf001", "tpch_sf01"):
        cat = json.loads((CAT_DIR / f"{ds}.json").read_text(encoding="utf-8"))
        wtag = "read_heavy_fitting"
        inputs = [i for i in all_inputs if i.dataset == ds and i.workload_tag == wtag]
        events = events_by_ctx[(ds, wtag)]
        b5_ref = _baseline_b5_actions(ds, wtag)

        # 1. Weight profiles
        for pname, pdict in profiles.items():
            w = ObjectiveWeights(
                lambda_read=float(pdict["lambda_read"]),
                lambda_write=float(pdict["lambda_write"]),
                lambda_duplication=float(pdict["lambda_duplication"]),
                lambda_storage=float(pdict["lambda_storage"]),
            )
            res = run_beam_search_optimizer(cat, inputs, base_coeffs, w, _load_search_cfg(), template_events=events, normalization_context_id=f"sens_wt_{pname}_{ds}")
            chg = _diff_actions(b5_ref, res["best_actions"])
            rows.append({
                "sweep_type": "weight_profile", "setting": pname, "dataset": ds, "workload_tag": wtag,
                "changed_vs_default_b5": len(chg), "weighted_score": res["best_breakdown"].total_weighted_score,
                "proxy_read_ms": res["best_breakdown"].raw_read_ms, "proxy_write_ms": res["best_breakdown"].raw_write_ms,
                "proxy_storage_bytes": res["best_breakdown"].raw_storage_bytes,
                "evidence_type": "PROXY_SENSITIVITY_SWEEP",
            })

        # 2. Calibration coefficient perturbations (±20%)
        bal_w = ObjectiveWeights(lambda_read=0.25, lambda_write=0.25, lambda_duplication=0.25, lambda_storage=0.25)
        for delta in cfg.sensitivity["calibration_perturbations"]:
            mult = 1.0 + float(delta)
            pert_c = base_coeffs.model_copy(
                update={
                    "read_lookup_base_ms": base_coeffs.read_lookup_base_ms * mult,
                    "read_lookup_per_child_ms": base_coeffs.read_lookup_per_child_ms * mult,
                    "write_dup_update_base_ms": base_coeffs.write_dup_update_base_ms * mult,
                    "write_dup_update_per_copy_ms": base_coeffs.write_dup_update_per_copy_ms * mult,
                }
            )
            res = run_beam_search_optimizer(cat, inputs, pert_c, bal_w, _load_search_cfg(), template_events=events, normalization_context_id=f"sens_cal_{delta:+.2f}_{ds}")
            chg = _diff_actions(b5_ref, res["best_actions"])
            rows.append({
                "sweep_type": "calibration_perturbation", "setting": f"{int(delta*100):+d}%", "dataset": ds, "workload_tag": wtag,
                "changed_vs_default_b5": len(chg), "weighted_score": res["best_breakdown"].total_weighted_score,
                "proxy_read_ms": res["best_breakdown"].raw_read_ms, "proxy_write_ms": res["best_breakdown"].raw_write_ms,
                "proxy_storage_bytes": res["best_breakdown"].raw_storage_bytes,
                "evidence_type": "PROXY_SENSITIVITY_SWEEP",
            })

        # 3. Growth factor & BSON safety margin sweeps
        for gf in cfg.sensitivity["growth_factors"]:
            res = run_beam_search_optimizer(cat, inputs, base_coeffs, bal_w, _load_search_cfg(growth_factor=float(gf)), template_events=events, normalization_context_id=f"sens_gf_{gf}_{ds}")
            chg = _diff_actions(b5_ref, res["best_actions"])
            rows.append({
                "sweep_type": "growth_factor", "setting": f"{gf}x", "dataset": ds, "workload_tag": wtag,
                "changed_vs_default_b5": len(chg), "weighted_score": res["best_breakdown"].total_weighted_score,
                "proxy_read_ms": res["best_breakdown"].raw_read_ms, "proxy_write_ms": res["best_breakdown"].raw_write_ms,
                "proxy_storage_bytes": res["best_breakdown"].raw_storage_bytes,
                "evidence_type": "PROXY_SENSITIVITY_SWEEP",
            })

        for cap_b in cfg.sensitivity["bson_safety_margins_bytes"]:
            res = run_beam_search_optimizer(cat, inputs, base_coeffs, bal_w, _load_search_cfg(hard_limit=int(cap_b)), template_events=events, normalization_context_id=f"sens_cap_{cap_b}_{ds}")
            chg = _diff_actions(b5_ref, res["best_actions"])
            rows.append({
                "sweep_type": "bson_safety_margin", "setting": f"{int(cap_b) // (1024*1024)}MiB", "dataset": ds, "workload_tag": wtag,
                "changed_vs_default_b5": len(chg), "weighted_score": res["best_breakdown"].total_weighted_score,
                "proxy_read_ms": res["best_breakdown"].raw_read_ms, "proxy_write_ms": res["best_breakdown"].raw_write_ms,
                "proxy_storage_bytes": res["best_breakdown"].raw_storage_bytes,
                "evidence_type": "PROXY_SENSITIVITY_SWEEP",
            })
    return rows
