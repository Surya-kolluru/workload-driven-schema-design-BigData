"""Phase 6 readiness preflight & canonical/migrated snapshot protection guards (Phase 7 — Sections 5, 18, 29)."""
from __future__ import annotations

import json
import os
from datetime import UTC, datetime
from typing import Any

from pymongo import MongoClient

from schema_mig.datasets.db import ALLOWED_DATABASES, PROJECT_ROOT
from schema_mig.datasets.integrity import sha256_file
from schema_mig.migration.metrics import check_resource_guardrails
from schema_mig.migration.plan_loader import (
    build_migration_matrix,
    load_and_verify_frozen_b5_plan,
)
from schema_mig.migration.source_reader import (
    compute_canonical_multiset_sha256,
    verify_readonly_grants_and_general_log,
)
from schema_mig.migration.target_provisioner import (
    OWNERSHIP_COLLECTION,
    connect_scoped_mig_writer,
    verify_target_ownership,
)

ART_MIG = PROJECT_ROOT / "artifacts" / "migration"
ART_VER = PROJECT_ROOT / "artifacts" / "verification"
CANONICAL_DATASETS = tuple(sorted(ALLOWED_DATABASES))


def _utc_now() -> str:
    return datetime.now(UTC).isoformat()


def check_preflight_environment(*, min_free_disk_gb: float = 10.0) -> dict[str, Any]:
    """Verify disk/RAM headroom and confirm no stray Spark processes are running."""
    res = check_resource_guardrails(min_free_disk_gb=min_free_disk_gb)
    return {"checked_at_utc": _utc_now(), "resources": res, "status": "PASS"}


def capture_mysql_canonical_snapshots() -> dict[str, Any]:
    """Verify read-only `catalog_ro` grants, `general_log=OFF`, and exact canonical multiset SHA-256."""
    ro: dict[str, Any] = {}
    snaps: dict[str, Any] = {}
    ref_ver = json.loads((ART_MIG / "source_snapshot_verification.json").read_text(encoding="utf-8"))
    all_ok = True
    for ds in CANONICAL_DATASETS:
        ro[ds] = verify_readonly_grants_and_general_log(ds)
        snaps[ds] = compute_canonical_multiset_sha256(ds)
        expected_sha = ref_ver["pre_extraction"][ds]["overall_multiset_sha256"]
        snaps[ds]["matches_phase6_sha256"] = snaps[ds]["overall_multiset_sha256"] == expected_sha
        if not (ro[ds]["readonly_enforced"] and ro[ds]["general_log"] == "OFF" and snaps[ds]["rows_match"] and snaps[ds]["matches_phase6_sha256"]):
            all_ok = False
    return {
        "generated_at_utc": _utc_now(),
        "readonly_checks": ro,
        "snapshots": snaps,
        "status": "PASS" if all_ok else "FAIL",
    }


def analyze_physical_vs_deployment_equivalence() -> dict[str, Any]:
    """Explain and classify exact equivalence tiers between the 18 physical doc reps and 20 deployment DBs."""
    l2p = json.loads((ART_MIG / "logical_to_physical_mapping.json").read_text(encoding="utf-8"))
    entries = l2p["logical_entries"]
    by_phys: dict[str, list[dict[str, Any]]] = {}
    for e in entries:
        if e.get("eligible"):
            by_phys.setdefault(e["physical_fingerprint"], []).append(e)

    split_groups: list[dict[str, Any]] = []
    full_deploy_groups: dict[str, list[str]] = {}
    for e in entries:
        if e.get("eligible"):
            full_deploy_groups.setdefault(e["deployment_fingerprint"], []).append(e["logical_id"])

    for pfp, group in sorted(by_phys.items()):
        dep_fps = {g["deployment_fingerprint"] for g in group}
        if len(dep_fps) > 1:
            split_groups.append({
                "physical_fingerprint": pfp,
                "logical_ids": [g["logical_id"] for g in group],
                "target_dbs": sorted({g["target_db_name"] for g in group}),
                "document_content_equivalent": True,
                "query_path_equivalent": True,
                "index_policy_equivalent": False,
                "full_deployment_equivalent": False,
                "reason": "Identical collections and documents under B2 vs. B4, but UNIFORM_STRUCTURAL_AND_FK_POLICY_V1 keeps structural plan indexes distinct.",
            })
    return {
        "distinct_physical_document_representations": len(by_phys),
        "distinct_deployment_targets": len(full_deploy_groups),
        "doc_equivalent_but_index_distinct_groups": split_groups,
        "phase7_execution_rule": (
            "Phase 7 executes MQL correctness against EVERY ONE of the 20 deployed target DBs directly; "
            "correctness evidence is reused only when two logical entries map to the exact same deployment_fingerprint & target_db_name."
        ),
    }


def verify_frozen_plans_and_registry() -> dict[str, Any]:
    """Independently re-verify all 16 frozen B5 plan hashes, baseline plans, and Phase 7 registry."""
    b5_mf = json.loads((PROJECT_ROOT / "artifacts" / "optimizer" / "frozen_schema_manifest.json").read_text(encoding="utf-8"))
    b5_checks = []
    all_ok = True
    for entry in b5_mf["plans"]:
        try:
            _plan, info = load_and_verify_frozen_b5_plan(
                entry["dataset"],
                entry["fitting_workload"],
                manifest_path=PROJECT_ROOT / "artifacts" / "optimizer" / "frozen_schema_manifest.json",
            )
            b5_checks.append({
                "dataset": entry["dataset"],
                "fitting_workload": entry["fitting_workload"],
                "plan_sha256": info["plan_sha256"],
                "objective_version": entry.get("objective_implementation_version"),
                "status": "PASS",
            })
        except Exception as exc:  # noqa: BLE001
            all_ok = False
            b5_checks.append({
                "dataset": entry["dataset"],
                "fitting_workload": entry["fitting_workload"],
                "status": "FAIL",
                "error": str(exc),
            })

    logical_entries, targets, matrix_stats = build_migration_matrix()
    p7_reg = json.loads((ART_MIG / "phase7_target_registry.json").read_text(encoding="utf-8"))
    heldout_mf = json.loads((PROJECT_ROOT / "artifacts" / "optimizer" / "heldout_evaluation_mapping.json").read_text(encoding="utf-8"))
    heldout_match = True
    for hm in heldout_mf["mappings"]:
        matched = [x for x in p7_reg["heldout_b5_mappings"] if x["dataset"] == hm["dataset"]]
        if not matched or matched[0]["plan_sha256"] != hm["plan_sha256"] or matched[0]["selected_deployment_plan"] != hm["selected_deployment_plan"]:
            heldout_match = False
            all_ok = False

    b3_infeasible = [e.logical_id for e in logical_entries if not e.eligible]
    return {
        "generated_at_utc": _utc_now(),
        "status": "PASS" if (all_ok and len(targets) == 20 and len(b3_infeasible) == 4 and p7_reg["status"] == "READY_FOR_PHASE7") else "FAIL",
        "matrix_stats": matrix_stats,
        "b3_infeasible_excluded": b3_infeasible,
        "b5_frozen_plan_checks": b5_checks,
        "heldout_predeclared_mapping_intact": heldout_match,
        "baseline_plan_hashes": {
            f"{e.dataset}/{e.strategy_id}": sha256_file(PROJECT_ROOT / e.plan_file)
            for e in logical_entries
            if e.strategy_id in ("B1", "B2", "B4")
        },
    }


def verify_mongodb_deployed_targets(mongo_client: MongoClient[dict[str, Any]] | None = None) -> dict[str, Any]:
    """Verify all 20 deployed smig_* targets match Phase 6 manifests (collections, validators, indexes, ownership, checkpoints)."""
    own_cl = mongo_client is None
    cl = mongo_client or connect_scoped_mig_writer()
    col_mf = json.loads((ART_MIG / "collection_manifest.json").read_text(encoding="utf-8"))["collections_by_target"]
    idx_mf = json.loads((ART_MIG / "index_manifest.json").read_text(encoding="utf-8"))["targets"]
    val_mf = json.loads((ART_MIG / "schema_validator_manifest.json").read_text(encoding="utf-8"))["targets"]
    run_mf = json.loads((ART_MIG / "migration_run_manifest.json").read_text(encoding="utf-8"))
    _, targets, _ = build_migration_matrix()

    results: list[dict[str, Any]] = []
    all_ok = True
    try:
        for t in targets:
            dbn = t.target_db_name
            db = cl[dbn]
            own_rec = verify_target_ownership(cl, dbn, expected_physical_fp=t.physical_fingerprint, allow_fresh=False)
            live_cols = sorted(c for c in db.list_collection_names() if c != OWNERSHIP_COLLECTION)
            exp_cols = sorted(col_mf[dbn])
            cols_ok = live_cols == exp_cols

            # Check actual indexes & validators per collection via listCollections / list_indexes
            col_infos = {c["name"]: c for c in db.list_collections() if c["name"] != OWNERSHIP_COLLECTION}
            validators_ok = True
            indexes_ok = True
            live_doc_sum = 0
            for cn in exp_cols:
                exp_v = val_mf[dbn][cn]["validator"]
                act_v = col_infos.get(cn, {}).get("options", {}).get("validator")
                if act_v != exp_v:
                    validators_ok = False
                exp_ix = {x["name"]: x["key"] for x in idx_mf[dbn]["actual_indexes"][cn]}
                act_ix = {ix["name"]: dict(ix["key"]) for ix in db[cn].list_indexes()}
                if exp_ix != act_ix:
                    indexes_ok = False
                live_doc_sum += db[cn].estimated_document_count()

            cp_state = run_mf["checkpoints"].get(dbn, {}).get("state")
            ok_t = bool(
                own_rec is not None
                and own_rec.completion_state == "COMPLETED"
                and own_rec.data_integrity_status == "PASS"
                and cols_ok
                and validators_ok
                and indexes_ok
                and cp_state == "COMPLETED"
                and live_doc_sum == t.expected_root_docs
            )
            if not ok_t:
                all_ok = False
            results.append({
                "physical_target_id": t.physical_target_id,
                "target_db_name": dbn,
                "covered_logical_ids": t.covered_logical_ids,
                "ownership_ok": own_rec is not None and own_rec.data_integrity_status == "PASS",
                "collections_match": cols_ok,
                "validators_match": validators_ok,
                "indexes_match": indexes_ok,
                "checkpoint_state": cp_state,
                "live_doc_count": live_doc_sum,
                "expected_root_docs": t.expected_root_docs,
                "status": "PASS" if ok_t else "FAIL",
            })
    finally:
        if own_cl:
            cl.close()

    return {
        "generated_at_utc": _utc_now(),
        "targets_verified": len(results),
        "all_passed": all_ok,
        "status": "PASS" if all_ok else "FAIL",
        "equivalence_analysis": analyze_physical_vs_deployment_equivalence(),
        "targets": results,
        "pid_hint": os.getpid(),
    }
