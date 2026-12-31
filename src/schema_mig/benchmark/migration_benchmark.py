"""3x fresh staged BSON-spool migration benchmark wrapper (Phase 8 — Section 18)."""
from __future__ import annotations

import shutil
import time
from pathlib import Path
from typing import Any

from pymongo import MongoClient

from schema_mig.benchmark.models import DeploymentEquivalenceEntry
from schema_mig.benchmark.resource_monitor import enforce_resource_guardrails
from schema_mig.datasets.db import PROJECT_ROOT
from schema_mig.migration.models import PhysicalTargetSpec
from schema_mig.migration.orchestrator import (
    stage_extract_to_spool,
    stage_load_index_and_verify,
)
from schema_mig.migration.plan_loader import build_migration_matrix
from schema_mig.migration.target_provisioner import (
    drop_owned_target_safely,
    ensure_scoped_mig_writer_user,
)

DIG_ROOT = PROJECT_ROOT / "runtime" / "tmp" / "source_digests"


def select_distinct_primary_migration_targets(
    dep_entries: list[DeploymentEquivalenceEntry],
) -> list[tuple[DeploymentEquivalenceEntry, PhysicalTargetSpec]]:
    """Select the 12 distinct primary held-out comparison deployment targets (B1, B2/B4-shared, B5_read_heavy)."""
    _, targets, _ = build_migration_matrix()
    by_db = {t.target_db_name: t for t in targets}
    seen_groups: set[str] = set()
    selected: list[tuple[DeploymentEquivalenceEntry, PhysicalTargetSpec]] = []

    for ds in ("northwind", "sakila", "tpch_sf001", "tpch_sf01"):
        for ent in dep_entries:
            if ent.dataset != ds or not ent.eligible:
                continue
            is_primary = ent.strategy_id in ("B1", "B2", "B4") or ent.logical_id.endswith("B5_read_heavy_fitting")
            # tpch_sf01/B5_read_heavy_fitting shares tpch_sf01_b5_anal_f9c8c0 across all 4 B5 mixes
            if not is_primary:
                continue
            grp = str(ent.deployment_equivalence_group)
            if grp in seen_groups:
                continue
            seen_groups.add(grp)
            selected.append((ent, by_db[str(ent.target_db_name)]))
    return selected


def run_migration_stage_a_rep(
    spec: PhysicalTargetSpec,
    *,
    rep_index: int,
    spool_root: Path,
    cp_root: Path,
) -> dict[str, Any]:
    """Fresh MySQL Stage A extraction into isolated spool directory (timed cleanly)."""
    enforce_resource_guardrails(min_free_disk_gb=10.0, min_free_ram_gb=1.0)
    short_tag = f"{spec.dataset}_{spec.physical_target_id.split('_')[-1]}_r{rep_index}"
    scratch_db = f"smig_bench_mig_{short_tag}"
    scratch_spec = PhysicalTargetSpec(**{**spec.model_dump(), "target_db_name": scratch_db})
    rep_spool = spool_root / scratch_db
    rep_cp = cp_root / scratch_db
    if rep_spool.exists():
        shutil.rmtree(rep_spool)
    if rep_cp.exists():
        shutil.rmtree(rep_cp)

    t0 = time.perf_counter()
    sa = stage_extract_to_spool(scratch_spec, spool_root=rep_spool, checkpoints_root=rep_cp, max_docs_per_batch=500)
    wall_a = time.perf_counter() - t0
    return {
        "scratch_db": scratch_db,
        "rep_index": rep_index,
        "dataset": spec.dataset,
        "physical_target_id": spec.physical_target_id,
        "canonical_target_db": spec.target_db_name,
        "stage_a_wall_s": round(wall_a, 4),
        "extract_info": sa,
        "rep_spool": str(rep_spool),
        "rep_cp": str(rep_cp),
    }


def run_migration_stage_b_rep(
    client: MongoClient[dict[str, Any]],
    spec: PhysicalTargetSpec,
    stage_a_res: dict[str, Any],
    *,
    cleanup_after: bool = True,
) -> dict[str, Any]:
    """Fresh MongoDB Stage B provisioning, load, uniform index creation & integrity verify."""
    enforce_resource_guardrails(min_free_disk_gb=10.0, min_free_ram_gb=1.0)
    scratch_db = str(stage_a_res["scratch_db"])
    scratch_spec = PhysicalTargetSpec(**{**spec.model_dump(), "target_db_name": scratch_db})
    rep_spool = Path(str(stage_a_res["rep_spool"]))
    rep_cp = Path(str(stage_a_res["rep_cp"]))
    dig_sq = DIG_ROOT / f"{spec.dataset}.sqlite"

    # Drop any leftover scratch DB strictly owned before fresh load
    if scratch_db in client.list_database_names():
        drop_owned_target_safely(client, scratch_db, expected_physical_fp=spec.physical_fingerprint)

    t0 = time.perf_counter()
    sb = stage_load_index_and_verify(
        client,
        scratch_spec,
        stage_a_res["extract_info"],
        spool_root=rep_spool,
        source_digest_sqlite=dig_sq,
        checkpoints_root=rep_cp,
        replace_existing=True,
    )
    wall_b = time.perf_counter() - t0
    timings = sb["run_summary"]["timings"]
    integrity_status = sb["integrity_report"]["status"]

    if cleanup_after and integrity_status == "PASS":
        drop_owned_target_safely(client, scratch_db, expected_physical_fp=spec.physical_fingerprint)
        if rep_spool.exists():
            shutil.rmtree(rep_spool)
        if rep_cp.exists():
            shutil.rmtree(rep_cp)

    return {
        "scratch_db": scratch_db,
        "dataset": spec.dataset,
        "physical_target_id": spec.physical_target_id,
        "canonical_target_db": spec.target_db_name,
        "rep_index": stage_a_res["rep_index"],
        "integrity_status": integrity_status,
        "source_rows": spec.expected_source_rows,
        "target_root_docs": spec.expected_root_docs,
        "exact_bson_bytes": int(stage_a_res["extract_info"]["exact_bson_bytes_spooled"]),
        "stage_a_wall_s": stage_a_res["stage_a_wall_s"],
        "stage_b_wall_s": round(wall_b, 4),
        "end_to_end_stage_sum_s": round(float(stage_a_res["stage_a_wall_s"]) + wall_b, 4),
        "timings": timings,
    }


def ensure_mig_writer_grants_for_bench_dbs(extra_db_names: list[str]) -> None:
    _, targets, _ = build_migration_matrix()
    preserved = ["smig_repro_nw_b1", "smig_test_spool_nw"]
    ensure_scoped_mig_writer_user([t.target_db_name for t in targets] + preserved + list(extra_db_names))
