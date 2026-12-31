"""Deployment equivalence analysis & Phase 7 correctness admission gate (Phase 8 — Sections 7, 8)."""
from __future__ import annotations

import hashlib
import json
from typing import Any

from schema_mig.benchmark.models import DeploymentEquivalenceEntry
from schema_mig.datasets.db import PROJECT_ROOT
from schema_mig.datasets.integrity import sha256_file
from schema_mig.migration.plan_loader import build_migration_matrix

ART_MIG = PROJECT_ROOT / "artifacts" / "migration"
ART_VER = PROJECT_ROOT / "artifacts" / "verification"
ART_OPT = PROJECT_ROOT / "artifacts" / "optimizer"
ART_WL = PROJECT_ROOT / "artifacts" / "workloads"


def _canonical_index_set_hash(actual_indexes: dict[str, list[dict[str, Any]]]) -> str:
    """Order-independent canonical SHA-256 of index sets `{name, key, unique, sparse}` per collection."""
    norm: dict[str, list[dict[str, Any]]] = {}
    for col in sorted(actual_indexes.keys()):
        items = sorted(
            [
                {
                    "name": ix["name"],
                    "key": sorted((str(k), int(v)) for k, v in ix["key"].items()),
                    "unique": bool(ix.get("unique", False)),
                    "sparse": bool(ix.get("sparse", False)),
                }
                for ix in actual_indexes[col]
            ],
            key=lambda d: d["name"],
        )
        norm[col] = items
    return hashlib.sha256(json.dumps(norm, sort_keys=True, separators=(",", ":")).encode("utf-8")).hexdigest()


def _canonical_validator_hash(validators_by_col: dict[str, Any]) -> str:
    return hashlib.sha256(json.dumps(validators_by_col, sort_keys=True, separators=(",", ":")).encode("utf-8")).hexdigest()


def analyze_deployment_equivalence() -> tuple[list[DeploymentEquivalenceEntry], dict[str, Any]]:
    """Classify genuine runtime deployment equivalence (document layout + index SET + validators!).

    Two strategies are placed in the same `deployment_equivalence_group` ONLY when their
    dataset snapshot, physical document representation, canonical index SET (order-independent),
    and strict `$jsonSchema` validators match bit-for-bit.
    """
    logical_entries, _targets, _stats = build_migration_matrix()
    im = json.loads((ART_MIG / "index_manifest.json").read_text(encoding="utf-8"))["targets"]
    vm = json.loads((ART_MIG / "schema_validator_manifest.json").read_text(encoding="utf-8"))["targets"]

    seen_group_rep: dict[str, DeploymentEquivalenceEntry] = {}
    entries: list[DeploymentEquivalenceEntry] = []

    for le in logical_entries:
        if not le.eligible:
            entries.append(
                DeploymentEquivalenceEntry(
                    dataset=le.dataset,
                    logical_id=le.logical_id,
                    strategy_id=le.strategy_id,
                    eligible=False,
                    exclusion_reason=f"STRUCTURALLY_INFEASIBLE_B3: {le.structural_status}",
                )
            )
            continue

        dbn = str(le.target_db_name)
        idx_sha = _canonical_index_set_hash(im[dbn]["actual_indexes"])
        val_sha = _canonical_validator_hash(vm[dbn])
        eq_key = f"{le.dataset}:{le.physical_fingerprint}:{idx_sha[:12]}:{val_sha[:12]}"

        reused = eq_key in seen_group_rep
        rep_lid = seen_group_rep[eq_key].logical_id if reused else le.logical_id
        rec = DeploymentEquivalenceEntry(
            dataset=le.dataset,
            logical_id=le.logical_id,
            strategy_id=le.strategy_id,
            physical_target_id=le.physical_target_id,
            target_db_name=dbn,
            physical_fingerprint=le.physical_fingerprint,
            deployment_equivalence_group=eq_key,
            canonical_representative_logical_id=rep_lid,
            reused_equivalent_deployment=reused,
            index_set_sha256=idx_sha,
            validator_set_sha256=val_sha,
            eligible=True,
        )
        if not reused:
            seen_group_rep[eq_key] = rec
        entries.append(rec)

    distinct_groups = sorted({e.deployment_equivalence_group for e in entries if e.eligible and e.deployment_equivalence_group})
    summary = {
        "total_logical_entries": len(entries),
        "eligible_logical_entries": sum(1 for e in entries if e.eligible),
        "infeasible_b3_entries": sum(1 for e in entries if not e.eligible),
        "distinct_runtime_equivalent_deployments": len(distinct_groups),
        "reused_groups": [
            {
                "deployment_group": g,
                "representative": seen_group_rep[g].logical_id,
                "members": [e.logical_id for e in entries if e.deployment_equivalence_group == g],
            }
            for g in distinct_groups
            if sum(1 for e in entries if e.deployment_equivalence_group == g) > 1
        ],
        "statistical_independence_rule": (
            "Logical plans sharing a `deployment_group` reuse measured observations ONLY within the identical "
            "workload schedule; reused observations are NEVER counted as independent samples in hypothesis tests."
        ),
        "entries": [e.model_dump() for e in entries],
    }
    return entries, summary


def verify_phase8_admission() -> dict[str, Any]:
    """Fail-closed Phase 8 admission gate auditing Phase 5-7 hashes, eligibility, and schedules."""
    checks: dict[str, bool] = {}

    # 1. Verify frozen plans & heldout mapping
    from schema_mig.verification.snapshot_guard import verify_frozen_plans_and_registry
    frozen = verify_frozen_plans_and_registry()
    checks["frozen_plans_intact"] = frozen["status"] == "PASS"

    # 2. Verify manual MQL hashes unchanged
    mql_mf = json.loads((ART_VER / "mql_implementation_manifest.json").read_text(encoding="utf-8"))
    checks["manual_mql_only"] = mql_mf["auto_sql_to_mql_translation"] is False
    checks["mql_hashes_match"] = all(
        (PROJECT_ROOT / rel).exists() and sha256_file(PROJECT_ROOT / rel) == h
        for rel, h in mql_mf["files"].items()
    )

    # 3. Verify original workload schedule hashes (20 executed schedules, drift excluded)
    wl_mf = json.loads((ART_WL / "workload_partition_manifest.json").read_text(encoding="utf-8"))
    wl_ok = True
    wl_verified_count = 0
    for part in wl_mf["partitions"]:
        if part.get("executed"):
            p = PROJECT_ROOT / part["schedule_path"].replace("\\", "/")
            if not p.exists() or sha256_file(p) != part["schedule_sha256"]:
                wl_ok = False
            wl_verified_count += 1
    checks["original_20_schedule_hashes_match"] = wl_ok and wl_verified_count == 20

    # 4. Verify Phase 7 common workload eligibility manifest & B3 exclusion
    common_mf = json.loads((ART_VER / "benchmark_common_workload_manifest.json").read_text(encoding="utf-8"))
    checks["phase7_common_workloads_ready"] = all(
        v["complete_workload_ready"] is True for v in common_mf["common_comparable_workloads"].values()
    )
    elig_reg = json.loads((ART_VER / "benchmark_eligibility_registry.json").read_text(encoding="utf-8"))
    b3_rows = [r for r in elig_reg["records"] if r["strategy_id"] == "B3"]
    checks["b3_strictly_excluded"] = len(b3_rows) > 0 and all(
        (not r["benchmark_eligible"]) and r["read_equivalence_status"] == "NOT_APPLICABLE_INFEASIBLE"
        for r in b3_rows
    )

    # 5. Verify canonical snapshot & target integrity reports from Phase 7
    snap_v = json.loads((ART_VER / "canonical_snapshot_verification.json").read_text(encoding="utf-8"))
    tgt_v = json.loads((ART_VER / "target_integrity_verification.json").read_text(encoding="utf-8"))
    checks["canonical_mysql_snapshots_pass"] = snap_v["status"] == "PASS"
    checks["phase7_mongo_targets_pass"] = tgt_v["status"] == "PASS" and tgt_v["targets_verified"] == 20

    # 6. Verify predeclared held-out mapping untouched
    ho_map = json.loads((ART_OPT / "heldout_evaluation_mapping.json").read_text(encoding="utf-8"))
    checks["heldout_predeclared_mapping"] = ho_map["status"] == "PREDECLARED_BEFORE_PHASE7"

    return {
        "status": "PASS" if all(checks.values()) else "FAIL",
        "checks": checks,
        "schedules_verified": wl_verified_count,
        "b3_excluded_entries": len(b3_rows),
        "heldout_mappings": ho_map["mappings"],
    }
