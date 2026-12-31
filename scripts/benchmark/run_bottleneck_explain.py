"""Collect read-only MongoDB explain('executionStats') observations strictly outside timed trials."""
from __future__ import annotations

import json
import subprocess
import sys
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "src"))

from queries.mql import dispatch_read_query
from schema_mig.bson_feasibility.type_mapping import SHARED_CODEC_OPTIONS
from schema_mig.migration.orchestrator import _load_plan_for_target
from schema_mig.migration.plan_loader import build_migration_matrix
from schema_mig.migration.target_provisioner import connect_scoped_mig_writer
from schema_mig.verification.query_registry import build_correspondence_registry

ART_BENCH = ROOT / "artifacts" / "benchmark"

TARGET_QUERIES = [
    ("sakila", "SAK_R10"),
    ("sakila", "SAK_R13"),
    ("sakila", "SAK_R15"),
    ("sakila", "SAK_R16"),
    ("tpch_sf01", "TPCH_R08"),
    ("tpch_sf01", "TPCH_R09"),
    ("tpch_sf01", "TPCH_R10"),
    ("tpch_sf01", "TPCH_R11"),
    ("tpch_sf01", "TPCH_R12"),
    ("tpch_sf01", "TPCH_R13"),
]


def _ps(script_name: str) -> None:
    p = ROOT / "scripts" / "environment" / script_name
    r = subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(p)], check=False)
    if r.returncode != 0:
        raise RuntimeError(f"PowerShell script failed: {script_name} (exit {r.returncode})")


def _walk_stages(node: Any, stage_names: list[str], lookup_info: list[dict[str, Any]], indexes_used: list[str]) -> None:
    if isinstance(node, dict):
        if "stage" in node and isinstance(node["stage"], str):
            stage_names.append(node["stage"])
        if "indexName" in node and isinstance(node["indexName"], str):
            indexes_used.append(node["indexName"])
        if "$lookup" in node and isinstance(node["$lookup"], dict):
            lk = node["$lookup"]
            lookup_info.append({
                "from": lk.get("from"),
                "localField": lk.get("localField"),
                "foreignField": lk.get("foreignField"),
                "totalDocsExamined": lk.get("totalDocsExamined"),
                "totalKeysExamined": lk.get("totalKeysExamined"),
                "executionTimeMillisEstimate": lk.get("executionTimeMillisEstimate"),
            })
        for v in node.values():
            _walk_stages(v, stage_names, lookup_info, indexes_used)
    elif isinstance(node, list):
        for x in node:
            _walk_stages(x, stage_names, lookup_info, indexes_used)


def _extract_exec_summary(expl: dict[str, Any]) -> dict[str, Any]:
    stages: list[str] = []
    lookups: list[dict[str, Any]] = []
    idx_used: list[str] = []
    _walk_stages(expl, stages, lookups, idx_used)

    es = expl.get("executionStats") or {}
    if not es and isinstance(expl.get("stages"), list) and expl["stages"]:
        s0 = expl["stages"][0]
        es = ((s0.get("$cursor") or {}).get("executionStats")) or {}
    total_ms = es.get("executionTimeMillis")
    if total_ms is None and isinstance(expl.get("stages"), list):
        est_vals = [st.get("executionTimeMillisEstimate") for st in expl["stages"] if isinstance(st, dict) and isinstance(st.get("executionTimeMillisEstimate"), (int, float))]
        total_ms = max(est_vals) if est_vals else None

    return {
        "nReturned": es.get("nReturned"),
        "totalDocsExamined": es.get("totalDocsExamined"),
        "totalKeysExamined": es.get("totalKeysExamined"),
        "executionTimeMillis": total_ms,
        "has_collscan": ("COLLSCAN" in stages),
        "has_ixscan": ("IXSCAN" in stages),
        "stage_counts": dict(sorted(Counter(stages).items())),
        "indexes_used": sorted(set(idx_used)),
        "lookup_stage_count": len(lookups),
        "lookups": lookups,
    }


def _find_sample_params(ds: str, tid: str) -> dict[str, Any]:
    """Find deterministic real parameters from revised_trial_schedule.json schedule files."""
    rev = json.loads((ART_BENCH / "revised_trial_schedule.json").read_text(encoding="utf-8"))
    seen: list[Path] = []
    for t in rev["trials"]:
        if t["dataset"] == ds:
            p = ROOT / t["schedule_path"].replace("\\", "/")
            if p not in seen and p.exists():
                seen.append(p)
    for p in seen:
        for ln in p.read_text(encoding="utf-8").splitlines():
            if not ln.strip():
                continue
            o = json.loads(ln)
            if o.get("template_id") == tid and o.get("params_summary"):
                return o["params_summary"]
    # Fallback scan original trial_schedule.json (for full analytical schedules e.g. TPCH_R11)
    orig = json.loads((ART_BENCH / "trial_schedule.json").read_text(encoding="utf-8"))
    seen_orig: list[Path] = []
    for t in orig["trials"]:
        if t["dataset"] == ds:
            p = ROOT / t["schedule_path"].replace("\\", "/")
            if p not in seen_orig and p.exists():
                seen_orig.append(p)
    for p in seen_orig:
        for ln in p.read_text(encoding="utf-8").splitlines():
            if not ln.strip():
                continue
            o = json.loads(ln)
            if o.get("template_id") == tid and o.get("params_summary"):
                return o["params_summary"]
    raise RuntimeError(f"Could not find real schedule params for {ds}/{tid}")


def _classify_bottleneck(ds: str, tid: str, summary: dict[str, Any], pred_paths: list[str], col_indexes: list[dict[str, Any]]) -> dict[str, Any]:
    causes: list[str] = []
    idx_keys = [list(ix.get("key", {}).keys()) for ix in col_indexes]
    flat_idx_keys = {k for ks in idx_keys for k in ks}
    for pp in pred_paths:
        if pp.endswith(".__sql_date__"):
            base = pp.replace(".__sql_date__", "")
            if base in flat_idx_keys and pp not in flat_idx_keys:
                causes.append(f"INDEX_FIELD_PATH_MISMATCH({base} indexed, query predicates on {pp})")
        elif pp not in flat_idx_keys:
            causes.append(f"MISSING_INDEX({pp})")
    if summary["has_collscan"]:
        causes.append("COLLECTION_SCAN")
    if summary["lookup_stage_count"] >= 2:
        causes.append(f"MULTI_HOP_LOOKUP(hops={summary['lookup_stage_count']})")
    if summary["totalDocsExamined"] and summary["nReturned"] is not None:
        ratio = summary["totalDocsExamined"] / max(1, summary["nReturned"])
        if ratio >= 50:
            causes.append(f"HIGH_EXAMINED_TO_RETURNED_RATIO({ratio:.1f}x)")
    return {
        "dataset": ds,
        "template_id": tid,
        "causes": sorted(set(causes)),
        "predicate_paths": pred_paths,
        "available_root_index_keys": idx_keys,
    }


def _extract_match_paths(pipeline: list[dict[str, Any]]) -> list[str]:
    paths: set[str] = set()
    for st in pipeline:
        if "$match" in st and isinstance(st["$match"], dict):
            for k in st["$match"]:
                if not k.startswith("$"):
                    paths.add(k)
        break  # root-stage match paths only
    return sorted(paths)


def main() -> int:
    _, targets, _ = build_migration_matrix()
    idx_manifest = json.loads((ROOT / "artifacts" / "migration" / "index_manifest.json").read_text(encoding="utf-8"))
    registry_by_id = {r.template_id: r for r in build_correspondence_registry(include_supplemental=False)}

    # Select canonical B1, B2, B5_read_heavy_fitting targets per dataset
    chosen: dict[tuple[str, str], Any] = {}
    for t in targets:
        lids = set(t.covered_logical_ids)
        for ds in ("sakila", "tpch_sf01"):
            if f"{ds}/B1" in lids:
                chosen[(ds, "B1")] = t
            if f"{ds}/B2" in lids:
                chosen[(ds, "B2")] = t
            if f"{ds}/B5_read_heavy_fitting" in lids:
                chosen[(ds, "B5")] = t

    observations: list[dict[str, Any]] = []
    bottlenecks: list[dict[str, Any]] = []

    _ps("start-mongodb.ps1")
    try:
        cl = connect_scoped_mig_writer()
        try:
            for ds, tid in TARGET_QUERIES:
                qrec = registry_by_id[tid]
                raw_params = _find_sample_params(ds, tid)
                params = {k: (int(v) if qrec.parameter_types.get(k) == "int" else v) for k, v in raw_params.items()}
                for sid in ("B1", "B2", "B5"):
                    tgt = chosen[(ds, sid)]
                    plan = _load_plan_for_target(tgt)[0]
                    spec = dispatch_read_query(qrec.dataset_family, tid, params, plan)
                    db = cl[tgt.target_db_name]
                    col_indexes = (idx_manifest["targets"].get(tgt.target_db_name, {}).get("actual_indexes", {})).get(spec.collection, [])
                    pred_paths = _extract_match_paths(spec.pipeline or [])
                    cmd = {
                        "explain": {
                            "aggregate": spec.collection,
                            "pipeline": spec.pipeline,
                            "cursor": {},
                            "allowDiskUse": True,
                        },
                        "verbosity": "executionStats",
                    }
                    try:
                        expl = db.command(cmd, codec_options=SHARED_CODEC_OPTIONS, maxTimeMS=45000)
                        summ = _extract_exec_summary(expl)
                        err = None
                    except Exception as exc:  # noqa: BLE001
                        # Fallback to queryPlanner if executionStats hits maxTimeMS cap on huge sf01 lookup!
                        try:
                            cmd_qp = {**cmd, "verbosity": "queryPlanner"}
                            expl_qp = db.command(cmd_qp, codec_options=SHARED_CODEC_OPTIONS, maxTimeMS=15000)
                            summ = _extract_exec_summary(expl_qp)
                            err = f"EXECUTION_STATS_TIMEOUT_FALLBACK_QUERY_PLANNER: {type(exc).__name__}"
                        except Exception as exc2:  # noqa: BLE001
                            summ = {
                                "nReturned": None, "totalDocsExamined": None, "totalKeysExamined": None,
                                "executionTimeMillis": None, "has_collscan": None, "has_ixscan": None,
                                "stage_counts": {}, "indexes_used": [], "lookup_stage_count": 0, "lookups": [],
                            }
                            err = f"{type(exc).__name__}: {str(exc)[:180]} | qp_err={type(exc2).__name__}"

                    obs = {
                        "dataset": ds,
                        "strategy_id": sid,
                        "target_db_name": tgt.target_db_name,
                        "template_id": tid,
                        "root_collection": spec.collection,
                        "access_path_type": spec.access_path_type,
                        "access_path_detail": spec.access_path_detail,
                        "sample_params": raw_params,
                        "root_predicate_paths": pred_paths,
                        "root_index_keys_available": [ix.get("key") for ix in col_indexes],
                        "explain_summary": summ,
                        "explain_note": err,
                    }
                    observations.append(obs)
                    bn = _classify_bottleneck(ds, tid, summ, pred_paths, col_indexes)
                    bn["strategy_id"] = sid
                    bn["root_collection"] = spec.collection
                    bn["executionTimeMillis"] = summ["executionTimeMillis"]
                    bottlenecks.append(bn)
                    print(
                        f"EXPLAIN: {ds:9s} {sid} {tid} col={spec.collection:10s} "
                        f"collscan={summ['has_collscan']} ixscan={summ['has_ixscan']} "
                        f"docs={summ['totalDocsExamined']} keys={summ['totalKeysExamined']} "
                        f"ret={summ['nReturned']} ms={summ['executionTimeMillis']} lk={summ['lookup_stage_count']}"
                        + (f" [{err}]" if err else "")
                    )
        finally:
            cl.close()
    finally:
        _ps("stop-mongodb.ps1")

    now_utc = datetime.now(UTC).isoformat()
    out_obs = {
        "generated_at_utc": now_utc,
        "collected_outside_timed_trials": True,
        "index_policy": "UNIFORM_STRUCTURAL_AND_FK_POLICY_V1",
        "total_observations": len(observations),
        "observations": observations,
    }
    (ART_BENCH / "query_execution_plan_observations.json").write_text(json.dumps(out_obs, indent=2, default=str) + "\n", encoding="utf-8")

    out_bn = {
        "generated_at_utc": now_utc,
        "index_policy": "UNIFORM_STRUCTURAL_AND_FK_POLICY_V1",
        "key_findings": [
            "Sakila SAK_R13 performs root COLLSCAN on payment (no payment_date index) followed by 4 chained $lookup stages across identical pipelines in B1/B2/B5.",
            "TPC-H DATE fields wrapped as {__sql_date__: 'YYYY-MM-DD'} mismatch structural indexes {o_orderdate: 1} and {l_shipdate: 1}, forcing root COLLSCANs on TPCH_R08-R13.",
            "Broad analytical scans (TPCH_R08, TPCH_R12) have low selectivity, so adding single-field date indexes alone would not eliminate large group/aggregate work.",
            "Multi-hop $lookup pipelines (TPCH_R09/R10/R11/R13, SAK_R13/R16) dominate single-node MongoDB latency relative to MySQL 8.4 InnoDB joins.",
        ],
        "analysis": bottlenecks,
    }
    (ART_BENCH / "runtime_bottleneck_analysis.json").write_text(json.dumps(out_bn, indent=2, default=str) + "\n", encoding="utf-8")
    print(f"EXPLAIN_COMPLETE: observations={len(observations)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
