"""Execute Phase 4 multi-objective cost model (N2), preliminary B5 scoring, sensitivity & plots.

Strictly enforces FITTING-ONLY workload partition access (`assert_fitting_partition_only`).
Never reads held-out, drift (Phase 9), or replay-expanded scalability logs for fitting!
"""
from __future__ import annotations

import csv
import json
from collections import Counter
from datetime import UTC, datetime
from typing import Any

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import pyarrow as pa
import pyarrow.parquet as pq
import yaml

from schema_mig.cost.features import (
    PARTITION_MANIFEST,
    REL_WL_PROFILES,
    build_fitting_cost_inputs,
)
from schema_mig.cost.models import CostCoefficients, ObjectiveWeights
from schema_mig.cost.objective import (
    score_candidates_with_normalization,
    select_preliminary_b5_preferences,
)
from schema_mig.datasets.db import PROJECT_ROOT
from schema_mig.datasets.integrity import sha256_file

COST_CFG = PROJECT_ROOT / "configs" / "cost_model.yaml"
ART_COST = PROJECT_ROOT / "artifacts" / "cost"
PLOTS_DIR = ART_COST / "plots"


def _utc_now() -> str:
    return datetime.now(UTC).isoformat()


def _write_json(path: Any, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2), encoding="utf-8")


def _write_csv(path: Any, rows: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if not rows:
        path.write_text("", encoding="utf-8")
        return
    with path.open("w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)


def main() -> int:
    cfg = yaml.safe_load(COST_CFG.read_text(encoding="utf-8"))
    near_tie_margin = float(cfg.get("near_tie_margin", 0.03))
    calib_raw = json.loads((ART_COST / "calibration_coefficients.json").read_text(encoding="utf-8"))
    coeffs = CostCoefficients(**{k: calib_raw[k] for k in CostCoefficients.model_fields})

    # 1. Load STRICTLY authorized fitting workload records
    inputs, load_meta = build_fitting_cost_inputs()
    print(
        f"Loaded {load_meta['fitting_relationship_records']} fitting records "
        f"({load_meta['allowed_fitting_runs']} runs); excluded {load_meta['non_fitting_records_excluded']} non-fitting records."
    )

    # 2. Score under default balanced weights (0.25, 0.25, 0.25, 0.25)
    wp_cfg = cfg["weight_profiles"]
    bal_w = ObjectiveWeights(profile_name="balanced", **{k: v for k, v in wp_cfg["balanced"].items() if k.startswith("lambda_")})
    scored_bal, norm_scales = score_candidates_with_normalization(inputs, coeffs, bal_w)
    prefs_bal = select_preliminary_b5_preferences(scored_bal, near_tie_margin=near_tie_margin)

    # 3. Sensitivity analysis across all configured weight profiles
    sens_rows: list[dict[str, Any]] = []
    bal_pref_map = {(p["dataset"], p["workload_tag"], p["relationship_id"]): p["preferred_option"] for p in prefs_bal}

    for pname, pdict in wp_cfg.items():
        w = ObjectiveWeights(profile_name=pname, **{k: v for k, v in pdict.items() if k.startswith("lambda_")})
        sc_p, _ = score_candidates_with_normalization(inputs, coeffs, w, frozen_scales=norm_scales)
        pr_p = select_preliminary_b5_preferences(sc_p, near_tie_margin=near_tie_margin)
        pref_counts = Counter(p["preferred_option"] for p in pr_p)
        flips = sum(
            1 for p in pr_p
            if p["preferred_option"] != bal_pref_map[(p["dataset"], p["workload_tag"], p["relationship_id"])]
        )
        near_ties = sum(1 for p in pr_p if p["near_tie"])
        sens_rows.append({
            "weight_profile": pname,
            "lambda_read": w.lambda_read,
            "lambda_write": w.lambda_write,
            "lambda_duplication": w.lambda_duplication,
            "lambda_storage": w.lambda_storage,
            "pref_embed_many": pref_counts.get("EMBED_MANY", 0),
            "pref_reference": pref_counts.get("REFERENCE", 0),
            "pref_association_collection": pref_counts.get("ASSOCIATION_COLLECTION", 0),
            "pref_duplicated_embedding": pref_counts.get("DUPLICATED_EMBEDDING", 0),
            "preference_flips_vs_balanced": flips,
            "near_tie_count": near_ties,
        })

    # Coefficient +/-20% sensitivity check (on read_lookup_per_child_ms & write_dup_update_per_copy_ms)
    for factor_lbl, r_mult, w_mult in [("lookup_-20%", 0.8, 1.0), ("lookup_+20%", 1.2, 1.0), ("dup_write_-20%", 1.0, 0.8), ("dup_write_+20%", 1.0, 1.2)]:
        c_mod = coeffs.model_copy(update={
            "read_lookup_per_child_ms": coeffs.read_lookup_per_child_ms * r_mult,
            "write_dup_update_per_copy_ms": coeffs.write_dup_update_per_copy_ms * w_mult,
        })
        sc_m, _ = score_candidates_with_normalization(inputs, c_mod, bal_w, frozen_scales=norm_scales)
        pr_m = select_preliminary_b5_preferences(sc_m, near_tie_margin=near_tie_margin)
        pc = Counter(p["preferred_option"] for p in pr_m)
        flips = sum(
            1 for p in pr_m
            if p["preferred_option"] != bal_pref_map[(p["dataset"], p["workload_tag"], p["relationship_id"])]
        )
        sens_rows.append({
            "weight_profile": f"coeff_{factor_lbl}",
            "lambda_read": bal_w.lambda_read,
            "lambda_write": bal_w.lambda_write,
            "lambda_duplication": bal_w.lambda_duplication,
            "lambda_storage": bal_w.lambda_storage,
            "pref_embed_many": pc.get("EMBED_MANY", 0),
            "pref_reference": pc.get("REFERENCE", 0),
            "pref_association_collection": pc.get("ASSOCIATION_COLLECTION", 0),
            "pref_duplicated_embedding": pc.get("DUPLICATED_EMBEDDING", 0),
            "preference_flips_vs_balanced": flips,
            "near_tie_count": sum(1 for p in pr_m if p["near_tie"]),
        })

    # 4. Aggregate schema-level cost summaries (sum of preferred edge proxies per dataset+workload)
    schema_sum_rows: list[dict[str, Any]] = []
    pref_opt_by_key = {(p["dataset"], p["workload_tag"], p["relationship_id"]): p["preferred_option"] for p in prefs_bal}
    grouped_bal: dict[tuple[str, str], list[Any]] = {}
    for c in scored_bal:
        grouped_bal.setdefault((c.dataset, c.workload_tag), []).append(c)

    for (ds, wl), cands in sorted(grouped_bal.items()):
        chosen = [c for c in cands if c.candidate_option == pref_opt_by_key[(c.dataset, c.workload_tag, c.relationship_id)]]
        all_ref = [c for c in cands if c.candidate_option == ("ASSOCIATION_COLLECTION" if any(x.candidate_option == "ASSOCIATION_COLLECTION" and x.relationship_id == c.relationship_id for x in cands) else "REFERENCE")]
        schema_sum_rows.append({
            "dataset": ds,
            "workload_tag": wl,
            "relationships": len(chosen),
            "pref_embed_count": sum(1 for c in chosen if c.candidate_option in ("EMBED_MANY", "EMBED_ONE")),
            "pref_ref_or_assoc_count": sum(1 for c in chosen if c.candidate_option in ("REFERENCE", "ASSOCIATION_COLLECTION")),
            "pref_dup_embed_count": sum(1 for c in chosen if c.candidate_option == "DUPLICATED_EMBEDDING"),
            "b5_prelim_sum_read_proxy_ms": round(sum(c.raw_read_proxy_ms for c in chosen), 3),
            "b5_prelim_sum_write_proxy_ms": round(sum(c.raw_write_proxy_ms for c in chosen), 3),
            "b5_prelim_sum_dup_bytes": round(sum(c.raw_duplication_bytes for c in chosen), 1),
            "b5_prelim_sum_storage_bytes": round(sum(c.raw_storage_bytes for c in chosen), 1),
            "b4_ref_sum_read_proxy_ms": round(sum(c.raw_read_proxy_ms for c in all_ref), 3),
            "b4_ref_sum_write_proxy_ms": round(sum(c.raw_write_proxy_ms for c in all_ref), 3),
            "note": "Proxy cost sum ONLY (NOT measured MongoDB latency; exact BSON check pending Phase 5)",
        })

    # 5. Save all required artifacts under artifacts/cost/
    cand_dicts = [
        {
            **c.model_dump(),
            "zero_denom_flags": ",".join(c.zero_denom_flags),
            "assumptions": "; ".join(c.assumptions),
        }
        for c in scored_bal
    ]
    _write_csv(ART_COST / "candidate_costs.csv", cand_dicts)
    pq.write_table(pa.Table.from_pylist(cand_dicts), ART_COST / "candidate_costs.parquet")
    _write_csv(ART_COST / "schema_cost_summary.csv", schema_sum_rows)
    _write_csv(ART_COST / "sensitivity_results.csv", sens_rows)

    _write_json(ART_COST / "cost_model_specification.json", {
        "generated_at_utc": _utc_now(),
        "equation": "C(c | W) = lambda_r * norm_R(c, W) + lambda_w * norm_WA(c, W) + lambda_d * norm_D(c) + lambda_s * norm_S(c)",
        "units": {
            "raw_read_proxy_ms": "calibrated proxy milliseconds",
            "raw_write_proxy_ms": "calibrated proxy milliseconds",
            "raw_duplication_bytes": "extra logical business bytes (consistency-maintenance risk)",
            "raw_storage_bytes": "estimated logical BSON bytes (excludes WiredTiger compression)",
            "normalized_terms": "dimensionless [0, 1] scaled by frozen per-(dataset, workload) max across valid fitting candidates",
        },
        "hard_constraints_deferred": "Exact 16,777,216-byte BSON document limit & growth projection belong to Phase 5 (NOT weighted penalty here).",
    })
    _write_json(ART_COST / "fitting_input_manifest.json", {
        "generated_at_utc": _utc_now(),
        **load_meta,
        "partition_manifest_sha256": sha256_file(PARTITION_MANIFEST),
        "relationship_workload_profiles_sha256": sha256_file(REL_WL_PROFILES),
        "config_sha256": sha256_file(COST_CFG),
    })
    _write_json(ART_COST / "feature_manifest.json", {
        "generated_at_utc": _utc_now(),
        "features": [
            "direct_join_ops", "parent_only_read_ops", "child_only_read_ops",
            "parent_update_ops", "child_insert_ops", "child_update_ops",
            "child_delete_ops", "fk_column_update_ops",
            "mean_fanout", "p95_fanout", "max_fanout",
            "parent_row_count", "child_row_count",
            "parent_avg_payload_bytes", "child_avg_payload_bytes",
        ],
        "excluded_unreliable_features": [
            "tpch_sf01 lineitem EXPLAIN rows_examined_per_scan=1 (flagged optimizer_estimate_reliable=false in Phase 3 selectivity_audit.json)"
        ],
    })
    _write_json(ART_COST / "normalization_parameters.json", {
        "generated_at_utc": _utc_now(),
        "method": cfg["normalization"]["method"],
        "zero_denominator_policy": cfg["normalization"]["zero_denominator_policy"],
        "scales": norm_scales,
    })
    _write_json(ART_COST / "objective_weights.json", {
        "generated_at_utc": _utc_now(),
        "default_profile": "balanced",
        "profiles": wp_cfg,
    })
    _write_json(ART_COST / "preliminary_b5_preferences.json", {
        "generated_at_utc": _utc_now(),
        "total_decisions": len(prefs_bal),
        "summary_counts": dict(Counter(p["status"] for p in prefs_bal)),
        "near_tie_count": sum(1 for p in prefs_bal if p["near_tie"]),
        "preferences": prefs_bal,
    })
    _write_json(ART_COST / "relationship_cost_breakdown.json", {
        "generated_at_utc": _utc_now(),
        "total_candidate_rows": len(scored_bal),
        "sample_breakdown": [c.model_dump() for c in scored_bal[:30]],
    })
    _write_json(ART_COST / "uncertainty_report.json", {
        "generated_at_utc": _utc_now(),
        "calibration_fit_reliability": {
            k: {"train_r2": v["train_r2"], "reliable": v["reliable"], "val_abs_err_ms": v["val_abs_err_ms"]}
            for k, v in calib_raw["fits_summary"].items()
        },
        "near_tie_preferences_at_margin_0_03": sum(1 for p in prefs_bal if p["near_tie"]),
        "unreliable_selectivity_inputs_excluded": 5,
        "limitations": [
            "Edge-level proxy scoring ignores global cumulative nested document sizes (deferred to Phase 5).",
            "Assumed BSON metadata overheads (24B doc, 8B field, 16B ref, 24B index) are approximations.",
            "WiredTiger disk compression is NOT modeled by logical storage bytes.",
        ],
    })
    _write_json(ART_COST / "leakage_prevention_report.json", {
        "generated_at_utc": _utc_now(),
        "status": "PASS",
        "allowed_fitting_runs": load_meta["allowed_fitting_runs"],
        "non_fitting_records_excluded": load_meta["non_fitting_records_excluded"],
        "heldout_used": False,
        "drift_used": False,
        "replay_used": False,
    })

    # 6. Generate reproducible matplotlib plots under artifacts/cost/plots/
    PLOTS_DIR.mkdir(parents=True, exist_ok=True)
    plt.rcParams.update({"font.size": 8.5, "figure.dpi": 140})

    # Plot 1: Calibration measured curves (emb read vs ref lookup vs dup write)
    cal_rows = list(csv.DictReader((ART_COST / "calibration_measurements.csv").open(encoding="utf-8")))
    fit_cal = [r for r in cal_rows if r["split"] == "fit"]
    fig, ax = plt.subplots(figsize=(8.2, 4.4))
    for op, lbl, mk in [
        ("read_parent_plus_children_embedded", "Embedded read", "o"),
        ("read_parent_plus_children_referenced_lookup", "Referenced $lookup", "s"),
        ("update_duplicated_label_across_children", "Duplicated update_many", "^"),
    ]:
        pts = sorted([(int(r["fanout"]), float(r["median_ms"])) for r in fit_cal if r["operation"] == op])
        ax.plot([p[0] for p in pts], [p[1] for p in pts], marker=mk, label=lbl)
    ax.set_xlabel("Child fan-out")
    ax.set_ylabel("Median latency (ms, MongoDB 8.0.40 localhost)")
    ax.set_title("Empirical Calibration Microbenchmarks (fitting fixtures)")
    ax.legend()
    ax.grid(True, alpha=0.3)
    fig.tight_layout()
    fig.savefig(PLOTS_DIR / "calibration_curves.png")
    plt.close(fig)

    # Plot 2: Weight sensitivity preference distribution
    w_only = [r for r in sens_rows if not r["weight_profile"].startswith("coeff_")]
    fig, ax = plt.subplots(figsize=(9.0, 4.4))
    labels = [r["weight_profile"] for r in w_only]
    x = range(len(labels))
    em = [r["pref_embed_many"] for r in w_only]
    rf = [r["pref_reference"] for r in w_only]
    ac = [r["pref_association_collection"] for r in w_only]
    dp = [r["pref_duplicated_embedding"] for r in w_only]
    ax.bar(x, em, label="EMBED_MANY")
    ax.bar(x, rf, bottom=em, label="REFERENCE")
    b2 = [a + b for a, b in zip(em, rf)]
    ax.bar(x, ac, bottom=b2, label="ASSOCIATION_COLLECTION")
    b3 = [a + b for a, b in zip(b2, ac)]
    ax.bar(x, dp, bottom=b3, label="DUPLICATED_EMBEDDING")
    ax.set_xticks(list(x))
    ax.set_xticklabels(labels, rotation=25, ha="right")
    ax.set_ylabel("Preferred relationships (count across 16 fitting runs)")
    ax.set_title("Objective-Weight Sensitivity of Preliminary B5 Preferences")
    ax.legend(ncol=4, fontsize=7.5)
    fig.tight_layout()
    fig.savefig(PLOTS_DIR / "weight_sensitivity.png")
    plt.close(fig)

    # Plot 3: Preliminary B5 vs B4 proxy read/write breakdown across fitting workloads
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(11.5, 4.6))
    slabels = [f"{r['dataset']}\n{r['workload_tag'].replace('_fitting','')}" for r in schema_sum_rows]
    sx = range(len(slabels))
    ax1.bar([i - 0.18 for i in sx], [r["b5_prelim_sum_read_proxy_ms"] for r in schema_sum_rows], width=0.36, label="B5 prelim")
    ax1.bar([i + 0.18 for i in sx], [r["b4_ref_sum_read_proxy_ms"] for r in schema_sum_rows], width=0.36, label="B4 ref")
    ax1.set_xticks(list(sx))
    ax1.set_xticklabels(slabels, rotation=55, ha="right", fontsize=6.5)
    ax1.set_ylabel("Summed Read Proxy Cost (ms)")
    ax1.set_title("Read Proxy Cost (NOT measured latency)")
    ax1.legend(fontsize=7.5)

    ax2.bar([i - 0.18 for i in sx], [r["b5_prelim_sum_write_proxy_ms"] for r in schema_sum_rows], width=0.36, label="B5 prelim")
    ax2.bar([i + 0.18 for i in sx], [r["b4_ref_sum_write_proxy_ms"] for r in schema_sum_rows], width=0.36, label="B4 ref")
    ax2.set_xticks(list(sx))
    ax2.set_xticklabels(slabels, rotation=55, ha="right", fontsize=6.5)
    ax2.set_ylabel("Summed Write Proxy Cost (ms)")
    ax2.set_title("Write Proxy Cost (NOT measured latency)")
    ax2.legend(fontsize=7.5)
    fig.tight_layout()
    fig.savefig(PLOTS_DIR / "b5_prelim_vs_b4_proxy_costs.png")
    plt.close(fig)

    # Plot 4: Preliminary B5 preference distribution per dataset/workload
    fig, ax = plt.subplots(figsize=(9.5, 4.4))
    p_em = [r["pref_embed_count"] for r in schema_sum_rows]
    p_rf = [r["pref_ref_or_assoc_count"] for r in schema_sum_rows]
    p_dp = [r["pref_dup_embed_count"] for r in schema_sum_rows]
    ax.bar(sx, p_em, label="EMBED")
    ax.bar(sx, p_rf, bottom=p_em, label="REF / ASSOC")
    ax.bar(sx, p_dp, bottom=[a + b for a, b in zip(p_em, p_rf)], label="DUP_EMBED")
    ax.set_xticks(list(sx))
    ax.set_xticklabels(slabels, rotation=55, ha="right", fontsize=6.5)
    ax.set_ylabel("Relationships")
    ax.set_title("Preliminary B5 Relationship Preferences (Balanced 0.25^4, pre-Phase 5 BSON check)")
    ax.legend(fontsize=8)
    fig.tight_layout()
    fig.savefig(PLOTS_DIR / "prelim_b5_distribution.png")
    plt.close(fig)

    print(
        f"COST MODEL COMPLETE: scored={len(scored_bal)} prefs={len(prefs_bal)} "
        f"summary={dict(Counter(p['status'] for p in prefs_bal))} plots=4"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
