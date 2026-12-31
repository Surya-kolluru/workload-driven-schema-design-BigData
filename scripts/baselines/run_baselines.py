"""Generate and validate B1-B4 workload-blind baseline schema plans for all 4 catalogs."""
from __future__ import annotations

import csv
import json
from collections import Counter
from datetime import UTC, datetime
from typing import Any

import yaml

from schema_mig.baselines.registry import get_all_baselines
from schema_mig.datasets.db import PROJECT_ROOT
from schema_mig.schema.validator import validate_schema_plan

CAT_DIR = PROJECT_ROOT / "artifacts" / "datasets" / "catalogs"
P2_REL_PROFILES = PROJECT_ROOT / "artifacts" / "datasets" / "relationship_profiles.json"
SNAP_VER = PROJECT_ROOT / "artifacts" / "workloads" / "snapshot_verification.json"
BASELINES_CFG = PROJECT_ROOT / "configs" / "baselines.yaml"
OUT_DIR = PROJECT_ROOT / "artifacts" / "baselines"


def _utc_now() -> str:
    return datetime.now(UTC).isoformat()


def _write_json(path: Any, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2), encoding="utf-8")


def main() -> int:
    cfg = yaml.safe_load(BASELINES_CFG.read_text(encoding="utf-8"))
    snap = json.loads(SNAP_VER.read_text(encoding="utf-8"))
    p2_data = json.loads(P2_REL_PROFILES.read_text(encoding="utf-8"))
    p2_by_ds: dict[str, dict[str, dict[str, Any]]] = {}
    for r in p2_data["relationships"]:
        p2_by_ds.setdefault(r["dataset"], {})[r["relationship_id"]] = r

    strategies = get_all_baselines()
    summary_rows: list[dict[str, Any]] = []
    validation_results: list[dict[str, Any]] = []
    rule_log: list[dict[str, Any]] = []
    infeasibility_rows: list[dict[str, Any]] = []

    all_valid = True
    for ds_key in ("sakila", "northwind", "tpch_sf001", "tpch_sf01"):
        cat = json.loads((CAT_DIR / f"{ds_key}.json").read_text(encoding="utf-8"))
        snap_sha = snap["datasets"][ds_key]["pre_canonical_sha256"]
        for sid, strat in sorted(strategies.items()):
            # Only B2 may use structural Phase 2 fan-out/payload stats (NEVER workload freqs)
            rel_stats = p2_by_ds.get(ds_key, {}) if sid == "B2" else None
            plan = strat.generate_plan(cat, rel_profiles=rel_stats, snapshot_fingerprint=snap_sha)
            val = validate_schema_plan(plan, cat)
            plan.plan_validation_status = val["plan_validation_status"]
            if val["status"] != "PASS":
                all_valid = False
            validation_results.append(val)

            out_plan = OUT_DIR / "schema_plans" / ds_key / f"{sid}.json"
            _write_json(out_plan, plan.model_dump())

            m_counts = Counter(r.mapping_type for r in plan.relationships)
            summary_rows.append({
                "dataset": ds_key,
                "strategy_id": sid,
                "uses_workload": plan.uses_workload,
                "deployable": plan.deployable,
                "feasibility_status": plan.feasibility_status,
                "collections": len(plan.collections),
                "total_relationships": len(plan.relationships),
                "embed_one": m_counts.get("EMBED_ONE", 0),
                "embed_many": m_counts.get("EMBED_MANY", 0),
                "duplicated_embedding": m_counts.get("DUPLICATED_EMBEDDING", 0),
                "reference": m_counts.get("REFERENCE", 0),
                "bidirectional_ref_array": m_counts.get("BIDIRECTIONAL_REFERENCE_ARRAY", 0),
                "association_collection": m_counts.get("ASSOCIATION_COLLECTION", 0),
                "infeasible": m_counts.get("INFEASIBLE", 0),
                "validation_status": val["status"],
            })

            for r in plan.relationships:
                rule_log.append({
                    "dataset": ds_key,
                    "strategy_id": sid,
                    "relationship_id": r.relationship_id,
                    "parent_table": r.parent_table,
                    "child_table": r.child_table,
                    "mapping_type": r.mapping_type,
                    "rule_id": r.rule_id,
                    "rule_classification": r.rule_classification,
                    "feasibility_status": r.feasibility_status,
                    "rationale": r.rationale,
                })

            for diag in plan.infeasibility_diagnostics:
                infeasibility_rows.append({
                    "dataset": ds_key,
                    "strategy_id": sid,
                    **diag.model_dump(),
                })

            print(
                f"  [{ds_key}/{sid}] cols={len(plan.collections)} deployable={plan.deployable} "
                f"status={plan.feasibility_status} val={val['status']} map={dict(m_counts)}"
            )

    _write_json(OUT_DIR / "strategy_registry.json", {
        "generated_at_utc": _utc_now(),
        "config": cfg,
        "strategies": {
            sid: {
                "strategy_name": s.strategy_name,
                "strategy_version": s.strategy_version,
                "uses_workload": False,
            }
            for sid, s in sorted(strategies.items())
        },
    })
    csv_path = OUT_DIR / "baseline_summary.csv"
    csv_path.parent.mkdir(parents=True, exist_ok=True)
    with csv_path.open("w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=list(summary_rows[0].keys()))
        w.writeheader()
        w.writerows(summary_rows)
    _write_json(OUT_DIR / "baseline_validation.json", {
        "generated_at_utc": _utc_now(),
        "status": "PASS" if all_valid else "FAIL",
        "total_plans_validated": len(validation_results),
        "results": validation_results,
    })
    _write_json(OUT_DIR / "rule_application_log.json", {
        "generated_at_utc": _utc_now(),
        "total_decisions": len(rule_log),
        "decisions": rule_log,
    })
    _write_json(OUT_DIR / "structural_infeasibility.json", {
        "generated_at_utc": _utc_now(),
        "total_diagnostics": len(infeasibility_rows),
        "diagnostics": infeasibility_rows,
    })
    print(f"BASELINES COMPLETE: plans={len(validation_results)} status={'PASS' if all_valid else 'FAIL'}")
    return 0 if all_valid else 1


if __name__ == "__main__":
    raise SystemExit(main())
