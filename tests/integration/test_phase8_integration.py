"""Phase 8 fail-closed live sequential integration tests (Section 31).

Run sequentially:
  REQUIRE_MYSQL_INTEGRATION=1 pytest tests/integration/test_phase8_integration.py -k "not mongo" -v
  REQUIRE_MONGO_INTEGRATION=1 pytest tests/integration/test_phase8_integration.py -k "mongo" -v
"""
from __future__ import annotations

import os
from pathlib import Path

import pymysql
import pytest
from pymongo import MongoClient
from pymongo.errors import PyMongoError

from schema_mig.benchmark.eligibility import analyze_deployment_equivalence
from schema_mig.benchmark.models import ScheduledTrial, load_benchmark_config
from schema_mig.benchmark.storage import collect_storage_observations
from schema_mig.benchmark.workload_runner import (
    build_undo_journal_via_dryrun,
    execute_single_mongo_trial,
    execute_single_mysql_trial,
    load_schedule_ops,
)
from schema_mig.datasets.db import PROJECT_ROOT, connect_readonly
from schema_mig.migration.orchestrator import _load_plan_for_target
from schema_mig.migration.plan_loader import build_migration_matrix
from schema_mig.migration.target_provisioner import (
    connect_scoped_mig_writer,
    load_mongo_credentials,
)
from schema_mig.verification.mongo_executor import (
    cleanup_scratch_mongo_db,
    clone_target_to_scratch,
    grant_scratch_dbs_to_mig_writer,
)
from schema_mig.verification.query_registry import build_correspondence_registry
from schema_mig.verification.snapshot_guard import (
    capture_mysql_canonical_snapshots,
    verify_mongodb_deployed_targets,
)
from schema_mig.verification.sql_executor import load_sql_cache_entry


def _mysql_up() -> bool:
    req = os.environ.get("REQUIRE_MYSQL_INTEGRATION", "").strip() == "1"
    try:
        c = connect_readonly("northwind")
        c.close()
        return True
    except (pymysql.MySQLError, OSError, RuntimeError, ValueError) as exc:
        if req:
            raise RuntimeError(f"REQUIRE_MYSQL_INTEGRATION=1 refusing silent skip: {exc}") from exc
        return False


def _mongo_up() -> bool:
    req = os.environ.get("REQUIRE_MONGO_INTEGRATION", "").strip() == "1"
    try:
        creds = load_mongo_credentials()
        cl = MongoClient(
            host="127.0.0.1",
            port=27017,
            username=creds["app_user"],
            password=creds["app_password"],
            authSource=creds["app_db"],
            serverSelectionTimeoutMS=3000,
        )
        cl.server_info()
        cl.close()
        return True
    except (PyMongoError, OSError, RuntimeError, ValueError) as exc:
        if req:
            raise RuntimeError(f"REQUIRE_MONGO_INTEGRATION=1 refusing silent skip: {exc}") from exc
        return False


@pytest.mark.skipif(not _mysql_up(), reason="MySQL 8.4 is not running")
def test_mysql_phase8_timed_trial_and_canonical_protection() -> None:
    reg = {r.template_id: r for r in build_correspondence_registry(include_supplemental=False)}
    ops = load_schedule_ops("data/workloads/schedules/northwind/northwind_analytical_fitting.jsonl")[:20]
    t = ScheduledTrial(
        trial_id="IT_MYSQL_NW_01", experiment_group="mysql_reference_secondary", block_id="B01",
        block_index=1, order_within_block=1, seed=1, dataset="northwind", workload_id="northwind_analytical_fitting",
        workload_mix="analytical", schedule_path="data/workloads/schedules/northwind/northwind_analytical_fitting.jsonl",
        schedule_sha256="a" * 64, strategy_id="MYSQL_REF", logical_id="northwind/MYSQL_REF",
        deployment_group="northwind:mysql8.4", target_db_name="northwind_exp", physical_target_id="nw_mysql",
        plan_sha256="MYSQL_REF", snapshot_fingerprint="d" * 64, is_pure_read=True, warmup_passes=1,
    )
    summ, recs = execute_single_mysql_trial(t, ops, reg)
    assert summ.valid_trial is True and summ.successful_ops == 20 and summ.workload_wall_ns > 0
    assert len(recs) == 20 and all(r.duration_ns > 0 and r.returned_row_count >= 0 for r in recs)
    assert capture_mysql_canonical_snapshots()["status"] == "PASS"


@pytest.mark.skipif(not _mongo_up(), reason="MongoDB 8.0 is not running")
def test_mongo_phase8_timed_trial_undo_restore_and_storage() -> None:
    cfg = load_benchmark_config()
    reg = {r.template_id: r for r in build_correspondence_registry(include_supplemental=False)}
    dep_entries, _ = analyze_deployment_equivalence()
    _, targets, _ = build_migration_matrix()
    nw_b1 = next(t for t in targets if t.representative_logical_id == "northwind/B1")
    scratch_db = "smig_exp_p8_it_nw_b1"
    grant_scratch_dbs_to_mig_writer([scratch_db])

    cl = connect_scoped_mig_writer()
    try:
        # 1. Verify storage stats collector returns exact non-zero bytes for all 28 logical entries
        obs = collect_storage_observations(cl, dep_entries)
        assert len(obs) == 28 and all(o.wiredtiger_storage_size_bytes > 0 and o.exact_logical_bson_bytes > 0 for o in obs)

        # 2. Clone northwind/B1, capture UndoJournal on mixed held-out subset, run timed trial + exact restore!
        clone_target_to_scratch(cl, source_db_name=nw_b1.target_db_name, scratch_db_name=scratch_db, physical_fingerprint=nw_b1.physical_fingerprint)
        plan, _ = _load_plan_for_target(nw_b1)
        ops = load_schedule_ops("data/workloads/schedules/northwind/northwind_read_heavy_heldout.jsonl")[:50]
        adm_f = PROJECT_ROOT / cfg.resource_guardrails["raw_cache_dir"] / "admission" / "northwind_read_heavy_heldout.json.gz"
        auto_map = {o["op_id"]: o.get("lastrowid") for o in load_sql_cache_entry(adm_f)["ops"]} if adm_f.exists() else {}

        uj, dry = build_undo_journal_via_dryrun(cl[scratch_db], ops, auto_map, plan, reg)
        assert dry["counts_match_initial"] is True

        trial = ScheduledTrial(
            trial_id="IT_MONGO_NW_01", experiment_group="primary_heldout", block_id="B01",
            block_index=1, order_within_block=1, seed=1, dataset="northwind", workload_id="northwind_read_heavy_heldout",
            workload_mix="read_heavy", schedule_path="data/workloads/schedules/northwind/northwind_read_heavy_heldout.jsonl",
            schedule_sha256="a" * 64, strategy_id="B1", logical_id="northwind/B1",
            deployment_group="g", target_db_name=scratch_db, physical_target_id=nw_b1.physical_target_id,
            plan_sha256="b" * 64, snapshot_fingerprint="d" * 64, is_pure_read=False, warmup_passes=1,
        )
        summ, recs = execute_single_mongo_trial(cl, scratch_db, trial, ops, auto_map, plan, reg, uj)
        assert summ.valid_trial is True and summ.successful_ops == 50 and summ.workload_wall_ns > 0
        assert len(recs) == 50 and summ.physical_document_mutations >= summ.logical_rows_modified

        # 3. Deployed canonical 20 targets remain 100% intact
        assert verify_mongodb_deployed_targets(cl)["status"] == "PASS"
    finally:
        cleanup_scratch_mongo_db(cl, scratch_db_name=scratch_db, physical_fingerprint=nw_b1.physical_fingerprint)
        cl.close()
        _ = Path
