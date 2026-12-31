"""Strict frozen schema-plan loader, integrity verifier & logical-to-physical matrix builder."""
from __future__ import annotations

import csv
import json
from pathlib import Path
from typing import Any

from schema_mig.bson_feasibility.size_calculator import HARD_BSON_LIMIT_BYTES
from schema_mig.datasets.db import PROJECT_ROOT
from schema_mig.datasets.integrity import sha256_file
from schema_mig.migration.index_manager import build_uniform_index_specs
from schema_mig.migration.models import LogicalMatrixEntry, PhysicalTargetSpec
from schema_mig.optimizer.candidates import compute_physical_representation_fingerprint
from schema_mig.schema.models import SchemaMappingPlan
from schema_mig.schema.validator import validate_schema_plan

CAT_DIR = PROJECT_ROOT / "artifacts" / "datasets" / "catalogs"
BASE_PLANS = PROJECT_ROOT / "artifacts" / "baselines" / "schema_plans"
SNAP_VER = PROJECT_ROOT / "artifacts" / "workloads" / "snapshot_verification.json"
FROZEN_MANIFEST = PROJECT_ROOT / "artifacts" / "optimizer" / "frozen_schema_manifest.json"
BASE_FEAS_CSV = PROJECT_ROOT / "artifacts" / "feasibility" / "baseline_feasibility_summary.csv"
TYPE_MAP_PY = PROJECT_ROOT / "src" / "schema_mig" / "bson_feasibility" / "type_mapping.py"
DOC_BUILD_PY = PROJECT_ROOT / "src" / "schema_mig" / "bson_feasibility" / "document_builder.py"
EXPECTED_OBJECTIVE_VERSION = "2.0.0-template-accounting"
CODEC_DESC = "CodecOptions(tz_aware=True,tzinfo=UTC)"

_DS_SHORT = {
    "northwind": "nw",
    "sakila": "sak",
    "tpch_sf001": "t001",
    "tpch_sf01": "t01",
}


class PlanVerificationError(ValueError):
    """Raised when a frozen baseline or B5 schema plan fails verification."""


def make_target_db_name(dataset: str, strategy_tag: str, physical_fp: str, snapshot_fp: str) -> str:
    """Build deterministic MongoDB-compliant <=40-char project-owned target DB name."""
    ds_s = _DS_SHORT.get(dataset, dataset[:6])
    name = f"smig_{ds_s}_{strategy_tag}_{physical_fp[:6]}_{snapshot_fp[:6]}".lower()
    if len(name) >= 64 or any(ch in name for ch in (" ", ".", "$", "/", "\\")):
        raise ValueError(f"Invalid MongoDB target database name: '{name}'")
    return name


def load_and_verify_baseline_plan(
    dataset: str,
    strategy_id: str,
    *,
    plan_path: Path | None = None,
) -> tuple[SchemaMappingPlan, dict[str, Any]]:
    """Strictly verify a B1-B4 plan against catalog, lineage, and Phase 5 feasibility evidence."""
    if strategy_id not in ("B1", "B2", "B3", "B4"):
        raise PlanVerificationError(f"UNKNOWN_STRATEGY_ID: '{strategy_id}'")
    p = plan_path or (BASE_PLANS / dataset / f"{strategy_id}.json")
    if not p.exists():
        raise PlanVerificationError(f"MISSING_PLAN_FILE: {p}")

    cat = json.loads((CAT_DIR / f"{dataset}.json").read_text(encoding="utf-8"))
    snap = json.loads(SNAP_VER.read_text(encoding="utf-8"))["datasets"][dataset]
    plan = SchemaMappingPlan.model_validate_json(p.read_text(encoding="utf-8"))

    if plan.dataset != dataset or plan.strategy_id != strategy_id:
        raise PlanVerificationError(f"PLAN_IDENTITY_MISMATCH: expected {dataset}/{strategy_id}, got {plan.dataset}/{plan.strategy_id}")
    if strategy_id == "B3" or not plan.deployable or plan.structural_feasibility_status != "FEASIBLE_STRUCTURALLY":
        raise PlanVerificationError(f"INFEASIBLE_PLAN_REJECTED: {dataset}/{strategy_id} -> {plan.structural_feasibility_status}")

    val = validate_schema_plan(plan, cat)
    if val["status"] != "PASS":
        raise PlanVerificationError(f"PLAN_VALIDATION_FAILED: {dataset}/{strategy_id} -> {val['errors']}")

    feas_rows = {
        (r["dataset"], r["strategy_id"]): r
        for r in csv.DictReader(BASE_FEAS_CSV.open(encoding="utf-8"))
    }
    fr = feas_rows.get((dataset, strategy_id))
    if not fr or fr["bson_status"] != "CURRENT_EXACT_FEASIBLE" or int(fr["exceeding_hard_limit"]) > 0:
        raise PlanVerificationError(f"BSON_FEASIBILITY_REQUIRED: {dataset}/{strategy_id} -> {fr}")
    if int(fr["max_doc_bytes"]) > HARD_BSON_LIMIT_BYTES:
        raise PlanVerificationError(f"OVERSIZED_DOCUMENT_PLAN: {fr['max_doc_bytes']} > {HARD_BSON_LIMIT_BYTES}")

    tm_sha = sha256_file(TYPE_MAP_PY)
    db_sha = sha256_file(DOC_BUILD_PY)
    pfp = compute_physical_representation_fingerprint(
        plan,
        snapshot_fingerprint=snap["pre_canonical_sha256"],
        type_mapping_sha256=tm_sha,
        document_builder_sha256=db_sha,
        codec_options_str=CODEC_DESC,
    )
    meta = {
        "plan_sha256": sha256_file(p),
        "snapshot_fingerprint": snap["pre_canonical_sha256"],
        "physical_fingerprint": pfp,
        "expected_root_docs": int(fr["total_docs"]),
        "expected_bson_bytes": int(fr["total_bson_bytes"]),
        "expected_max_doc_bytes": int(fr["max_doc_bytes"]),
        "expected_source_rows": int(snap["canonical_total_rows"]),
    }
    return plan, meta


def load_and_verify_frozen_b5_plan(
    dataset: str,
    workload_tag: str,
    *,
    manifest_path: Path | None = None,
    plan_override_path: Path | None = None,
) -> tuple[SchemaMappingPlan, dict[str, Any]]:
    """Strictly verify a frozen B5 plan against frozen_schema_manifest.json SHA-256 & growth checks."""
    mf_p = manifest_path or FROZEN_MANIFEST
    mf = json.loads(mf_p.read_text(encoding="utf-8"))
    if mf.get("status") != "FROZEN_VERIFIED" or not mf.get("all_exact_verified"):
        raise PlanVerificationError(f"UNVERIFIED_FROZEN_MANIFEST: status={mf.get('status')}")

    entry = next(
        (e for e in mf["plans"] if e["dataset"] == dataset and e["fitting_workload"] == workload_tag),
        None,
    )
    if entry is None:
        raise PlanVerificationError(f"UNKNOWN_B5_CONTEXT: {dataset}/{workload_tag}")
    if entry.get("objective_implementation_version") != EXPECTED_OBJECTIVE_VERSION:
        raise PlanVerificationError(
            f"OBJECTIVE_VERSION_MISMATCH: expected {EXPECTED_OBJECTIVE_VERSION}, got {entry.get('objective_implementation_version')}"
        )
    if not entry.get("deployment_eligible"):
        raise PlanVerificationError(f"INELIGIBLE_B5_PLAN: {dataset}/{workload_tag}")

    p = plan_override_path or (PROJECT_ROOT / entry["plan_file"])
    if not p.exists():
        raise PlanVerificationError(f"MISSING_FROZEN_PLAN: {p}")
    actual_sha = sha256_file(p)
    if actual_sha != entry["plan_sha256"]:
        raise PlanVerificationError(
            f"MODIFIED_FROZEN_PLAN_SHA256: expected {entry['plan_sha256']}, got {actual_sha}"
        )

    snap = json.loads(SNAP_VER.read_text(encoding="utf-8"))["datasets"][dataset]
    if entry["snapshot_fingerprint"] != snap["pre_canonical_sha256"]:
        raise PlanVerificationError(
            f"SNAPSHOT_FINGERPRINT_MISMATCH: manifest={entry['snapshot_fingerprint']}, current={snap['pre_canonical_sha256']}"
        )

    tm_sha = sha256_file(TYPE_MAP_PY)
    db_sha = sha256_file(DOC_BUILD_PY)
    if entry["type_mapping_sha256"] != tm_sha or entry["document_builder_sha256"] != db_sha:
        raise PlanVerificationError("DEPENDENCY_SHA256_MISMATCH: type_mapping.py or document_builder.py changed since freeze")
    if entry["codec_options"] != CODEC_DESC:
        raise PlanVerificationError(f"CODEC_MISMATCH: {entry['codec_options']} != {CODEC_DESC}")

    plan = SchemaMappingPlan.model_validate_json(p.read_text(encoding="utf-8"))
    cat = json.loads((CAT_DIR / f"{dataset}.json").read_text(encoding="utf-8"))
    val = validate_schema_plan(plan, cat)
    if val["status"] != "PASS":
        raise PlanVerificationError(f"PLAN_VALIDATION_FAILED: {val['errors']}")

    pfp = compute_physical_representation_fingerprint(
        plan,
        snapshot_fingerprint=snap["pre_canonical_sha256"],
        type_mapping_sha256=tm_sha,
        document_builder_sha256=db_sha,
        codec_options_str=CODEC_DESC,
    )
    if pfp != entry["physical_fingerprint"]:
        raise PlanVerificationError(f"PHYSICAL_FP_MISMATCH: expected {entry['physical_fingerprint']}, got {pfp}")

    eb = entry["exact_bson_verification"]
    gf = entry["growth_feasibility"]
    if eb["status"] != "CURRENT_EXACT_FEASIBLE" or eb["oversized_docs"] > 0 or eb["max_doc_bytes"] > HARD_BSON_LIMIT_BYTES:
        raise PlanVerificationError(f"EXACT_BSON_CHECK_FAILED: {eb}")
    if gf["primary_2x_status"] != "GROWTH_SCENARIO_FEASIBLE":
        raise PlanVerificationError(f"PRIMARY_GROWTH_INFEASIBLE: {gf}")

    meta = {
        "plan_sha256": actual_sha,
        "snapshot_fingerprint": snap["pre_canonical_sha256"],
        "physical_fingerprint": pfp,
        "expected_root_docs": int(eb["actual_root_docs"]),
        "expected_bson_bytes": int(eb["total_bson_bytes"]),
        "expected_max_doc_bytes": int(eb["max_doc_bytes"]),
        "expected_source_rows": int(snap["canonical_total_rows"]),
    }
    return plan, meta


def _deployment_fingerprint(
    plan: SchemaMappingPlan,
    catalog: dict[str, Any],
    physical_fp: str,
) -> str:
    import hashlib

    idx_by_col, _ = build_uniform_index_specs(plan, catalog)
    idx_sig = sorted(
        (col_n, [(ix["name"], tuple(ix["keys"]), ix["unique"], ix["sparse"]) for ix in specs])
        for col_n, specs in idx_by_col.items()
    )
    payload = {
        "physical_fingerprint": physical_fp,
        "codec": CODEC_DESC,
        "collation": "default_simple_binary",
        "validator_policy": "strict_error",
        "uniform_indexes": idx_sig,
        "semantic_requirements": sorted(plan.deferred_semantic_requirements),
    }
    return hashlib.sha256(json.dumps(payload, sort_keys=True).encode("utf-8")).hexdigest()


def build_migration_matrix() -> tuple[list[LogicalMatrixEntry], list[PhysicalTargetSpec], dict[str, Any]]:
    """Build complete 32-entry logical matrix and distinct eligible physical targets."""
    import hashlib

    mf = json.loads(FROZEN_MANIFEST.read_text(encoding="utf-8"))
    logical_entries: list[LogicalMatrixEntry] = []
    eligible_records: list[tuple[LogicalMatrixEntry, SchemaMappingPlan, dict[str, Any]]] = []

    for ds in ("northwind", "sakila", "tpch_sf001", "tpch_sf01"):
        cat = json.loads((CAT_DIR / f"{ds}.json").read_text(encoding="utf-8"))
        for sid in ("B1", "B2", "B3", "B4"):
            p = BASE_PLANS / ds / f"{sid}.json"
            raw_plan = SchemaMappingPlan.model_validate_json(p.read_text(encoding="utf-8"))
            lid = f"{ds}/{sid}"
            if sid == "B3" or not raw_plan.deployable:
                logical_entries.append(LogicalMatrixEntry(
                    dataset=ds,
                    strategy_id="B3",
                    context_tag="workload_independent",
                    logical_id=lid,
                    plan_file=str(p.relative_to(PROJECT_ROOT)).replace("\\", "/"),
                    plan_sha256=sha256_file(p),
                    eligible=False,
                    structural_status=raw_plan.structural_feasibility_status,
                ))
                continue
            plan, meta = load_and_verify_baseline_plan(ds, sid)
            dfp = _deployment_fingerprint(plan, cat, meta["physical_fingerprint"])
            le = LogicalMatrixEntry(
                dataset=ds,
                strategy_id=sid,
                context_tag="workload_independent",
                logical_id=lid,
                plan_file=str(p.relative_to(PROJECT_ROOT)).replace("\\", "/"),
                plan_sha256=meta["plan_sha256"],
                eligible=True,
                structural_status=plan.structural_feasibility_status,
                physical_fingerprint=meta["physical_fingerprint"],
                deployment_fingerprint=dfp,
            )
            eligible_records.append((le, plan, meta))

    for e in mf["plans"]:
        ds = e["dataset"]
        wl = e["fitting_workload"]
        cat = json.loads((CAT_DIR / f"{ds}.json").read_text(encoding="utf-8"))
        plan, meta = load_and_verify_frozen_b5_plan(ds, wl)
        dfp = _deployment_fingerprint(plan, cat, meta["physical_fingerprint"])
        le = LogicalMatrixEntry(
            dataset=ds,
            strategy_id="B5",
            context_tag=wl,
            logical_id=e["selected_deployment_plan"],
            plan_file=e["plan_file"],
            plan_sha256=meta["plan_sha256"],
            eligible=True,
            structural_status=plan.structural_feasibility_status,
            physical_fingerprint=meta["physical_fingerprint"],
            deployment_fingerprint=dfp,
        )
        eligible_records.append((le, plan, meta))

    # Group eligible entries strictly by FULL deployment equivalence (physical_fp + validators + uniform indexes + semantics)
    groups: dict[str, list[tuple[LogicalMatrixEntry, SchemaMappingPlan, dict[str, Any]]]] = {}
    for item in eligible_records:
        groups.setdefault(str(item[0].deployment_fingerprint), []).append(item)

    raw_phys_fps = {item[0].physical_fingerprint for item in eligible_records}
    # Also compute raw upstream (physical_fp, raw plan indexes) distinct count for transparent reporting
    raw_idx_groups: set[str] = set()
    for le, plan, _ in eligible_records:
        raw_idx = sorted(
            (c.collection_name.lower(), [(ix.name, tuple(ix.keys), ix.unique) for ix in c.indexes])
            for c in plan.collections
        )
        raw_idx_groups.add(hashlib.sha256(f"{le.physical_fingerprint}:{raw_idx}".encode()).hexdigest())

    targets: list[PhysicalTargetSpec] = []
    used_names: set[str] = set()
    for _, grp in sorted(groups.items(), key=lambda kv: kv[1][0][0].logical_id):
        rep_le, rep_plan, rep_meta = grp[0]
        if len(grp) > 1 and {g[0].strategy_id for g in grp} == {"B2", "B4"}:
            stag = "b24"
        elif rep_le.strategy_id == "B5":
            stag = "b5_" + rep_le.context_tag.replace("_fitting", "")[:4]
        else:
            stag = rep_le.strategy_id.lower()
        tname = make_target_db_name(rep_le.dataset, stag, str(rep_le.physical_fingerprint), rep_meta["snapshot_fingerprint"])
        if tname in used_names:
            tname = make_target_db_name(rep_le.dataset, f"{stag}_{len(used_names)}", str(rep_le.physical_fingerprint), rep_meta["snapshot_fingerprint"])
        used_names.add(tname)

        pid = f"{rep_le.dataset}_{stag}_{str(rep_le.physical_fingerprint)[:6]}"
        rep_lid = rep_le.logical_id
        for idx, (le, _, _) in enumerate(grp):
            le.target_db_name = tname
            le.physical_target_id = pid
            le.reused_from_logical_id = None if idx == 0 else rep_lid
            logical_entries.append(le)

        targets.append(PhysicalTargetSpec(
            physical_target_id=pid,
            dataset=rep_le.dataset,
            representative_logical_id=rep_lid,
            covered_logical_ids=[g[0].logical_id for g in grp],
            target_db_name=tname,
            snapshot_fingerprint=rep_meta["snapshot_fingerprint"],
            physical_fingerprint=str(rep_le.physical_fingerprint),
            deployment_fingerprint=str(rep_le.deployment_fingerprint),
            plan_file=rep_le.plan_file,
            plan_sha256=rep_le.plan_sha256,
            objective_version=EXPECTED_OBJECTIVE_VERSION if rep_le.strategy_id == "B5" else None,
            collections_count=len(rep_plan.collections),
            expected_source_rows=rep_meta["expected_source_rows"],
            expected_root_docs=rep_meta["expected_root_docs"],
            expected_bson_bytes=rep_meta["expected_bson_bytes"],
            expected_max_doc_bytes=rep_meta["expected_max_doc_bytes"],
        ))

    logical_entries.sort(key=lambda e: (e.dataset, e.strategy_id, e.context_tag))
    stats = {
        "total_logical_entries": len(logical_entries),
        "eligible_logical_entries": len(eligible_records),
        "infeasible_b3_entries": sum(1 for e in logical_entries if not e.eligible),
        "distinct_physical_document_representations": len(raw_phys_fps),
        "raw_upstream_plan_index_groups": len(raw_idx_groups),
        "distinct_deployment_targets_under_uniform_policy": len(targets),
    }
    return logical_entries, targets, stats
