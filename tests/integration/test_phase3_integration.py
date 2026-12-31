"""Phase 3 integration tests verifying MySQL snapshot protection & Spark miner outputs."""
from __future__ import annotations

import json
from pathlib import Path

import pyarrow.parquet as pq
import pymysql
import pytest

from schema_mig.datasets.db import PROJECT_ROOT, connect_admin, connect_readonly
from schema_mig.workloads.snapshot import connect_workload_rw, ensure_workload_rw_user

ART_WL = PROJECT_ROOT / "artifacts" / "workloads"
ART_MINER = PROJECT_ROOT / "artifacts" / "miner"


def _mysql_available() -> bool:
    try:
        c = connect_admin()
        c.close()
        return True
    except (pymysql.MySQLError, OSError, RuntimeError, ValueError):
        return False


@pytest.mark.skipif(not _mysql_available(), reason="Project MySQL 8.4 is not running")
def test_workload_rw_cannot_mutate_canonical_database() -> None:
    ensure_workload_rw_user()
    # Application-level guard rejects connecting workload_rw directly to canonical DB
    with pytest.raises(ValueError, match="experimental copy|Refusing RW connection"):
        connect_workload_rw("sakila")

    # MySQL-level privilege guard rejects cross-schema UPDATE to canonical DB!
    conn = connect_workload_rw("sakila_exp")
    try:
        with conn.cursor() as cur, pytest.raises(pymysql.OperationalError):
            cur.execute("UPDATE sakila.film SET rental_rate = 9.99 WHERE film_id = 1")
    finally:
        conn.close()


@pytest.mark.skipif(not _mysql_available(), reason="Project MySQL 8.4 is not running")
def test_catalog_ro_cannot_write_to_canonical_database() -> None:
    conn = connect_readonly("sakila")
    try:
        with conn.cursor() as cur, pytest.raises(pymysql.OperationalError):
            cur.execute("UPDATE film SET rental_rate = 9.99 WHERE film_id = 1")
    finally:
        conn.close()


def test_phase3_workload_artifacts_contract() -> None:
    snap_path = ART_WL / "snapshot_verification.json"
    exec_path = ART_WL / "execution_summary.json"
    cap_path = ART_WL / "log_capture_manifest.json"
    led_path = ART_WL / "execution_ledger.parquet"
    if not snap_path.exists():
        pytest.skip("Phase 3 workloads have not been executed yet")

    snap = json.loads(snap_path.read_text(encoding="utf-8"))
    assert snap["status"] == "PASS"
    assert snap["general_log_state_after_run"]["general_log"].upper() == "OFF"
    for ds in ("sakila", "northwind", "tpch_sf001", "tpch_sf01"):
        assert snap["datasets"][ds]["canonical_unchanged"] is True

    ex = json.loads(exec_path.read_text(encoding="utf-8"))
    assert ex["total_errors"] == 0
    assert ex["total_ops"] == ex["total_ok"]

    cap = json.loads(cap_path.read_text(encoding="utf-8"))
    for run in cap["runs"]:
        assert run["secret_leak_check"] == "PASS_NO_SECRETS"
        assert run["log_disabled_after_run"] is True
        assert Path(run["raw_log_path"]).exists()

    led_tbl = pq.read_table(led_path)
    assert led_tbl.num_rows == ex["total_ops"]


def test_phase3_miner_artifacts_and_audit_contract() -> None:
    audit_path = ART_MINER / "parsing_audit.json"
    val_path = ART_MINER / "mining_validation.json"
    reg_path = ART_MINER / "spark_regression_report.json"
    rel_pq = ART_MINER / "relationship_workload_profiles.parquet"
    if not audit_path.exists():
        pytest.skip("Phase 3 Spark miner has not been executed yet")

    reg = json.loads(reg_path.read_text(encoding="utf-8"))
    assert reg["status"] == "PASS"
    assert reg["checks"]["worker_exception_propagation"] == "PASS"
    assert reg["checks"]["parquet_roundtrip"] == "PASS"

    audit = json.loads(audit_path.read_text(encoding="utf-8"))
    assert audit["status"] == "PASS"
    for r in audit["runs"]:
        assert all(r["checks"].values()), f"Audit check failed for {r['run_id']}: {r['checks']}"

    val = json.loads(val_path.read_text(encoding="utf-8"))
    assert val["status"] == "PASS"
    for r in val["runs"]:
        assert r["exact_total_match"] is True
        assert r["type_diffs"] == {}

    rel_tbl = pq.read_table(rel_pq)
    assert rel_tbl.num_rows > 0


@pytest.mark.skipif(not _mysql_available(), reason="Project MySQL 8.4 is not running")
def test_general_log_disabled_after_controlled_failure() -> None:
    from schema_mig.workloads.capture import (
        capture_mysql_general_log,
        get_general_log_status,
    )

    tmp_log = PROJECT_ROOT / "runtime" / "tmp" / "qa_failure_cleanup_check.log"
    if tmp_log.exists():
        tmp_log.unlink()
    try:
        with pytest.raises(RuntimeError, match="CONTROLLED_CAPTURE_FAILURE"), capture_mysql_general_log(tmp_log, run_id="qa_fail_cleanup"):
            raise RuntimeError("CONTROLLED_CAPTURE_FAILURE")
        st = get_general_log_status()
        assert st["general_log"].upper() == "OFF"
    finally:
        if tmp_log.exists():
            tmp_log.unlink()


def test_partition_manifest_no_leakage() -> None:
    pm_path = ART_WL / "workload_partition_manifest.json"
    if not pm_path.exists():
        pytest.skip("workload_partition_manifest.json not generated yet")
    pm = json.loads(pm_path.read_text(encoding="utf-8"))
    assert pm["status"] == "PASS"
    assert all(pm["leakage_check"].values())
    assert "Phase 9" in pm["drift_phase_roadmap_note"]
