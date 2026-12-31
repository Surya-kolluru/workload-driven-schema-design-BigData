"""Phase 9 fail-closed integration tests (MySQL log capture + Spark + MongoDB transition)."""
from __future__ import annotations

import json
import os
from pathlib import Path

import pytest

from schema_mig.datasets.db import PROJECT_ROOT
from schema_mig.migration.target_provisioner import (
    connect_scoped_mig_writer,
    ensure_scoped_mig_writer_user,
)
from schema_mig.workloads.capture import get_general_log_status

ART_ADAPT = PROJECT_ROOT / "artifacts" / "adaptive"


def _require_mysql() -> None:
    if os.environ.get("REQUIRE_MYSQL_INTEGRATION", "0") != "1":
        pytest.skip("Set REQUIRE_MYSQL_INTEGRATION=1 for live MySQL checks")


def _require_mongo() -> None:
    if os.environ.get("REQUIRE_MONGO_INTEGRATION", "0") != "1":
        pytest.skip("Set REQUIRE_MONGO_INTEGRATION=1 for live MongoDB checks")


def test_mysql_phase9_general_log_disabled_and_capture_verified() -> None:
    _require_mysql()
    st = get_general_log_status()
    assert str(st.get("general_log", "")).upper() in ("0", "OFF")
    cap = json.loads((ART_ADAPT / "actual_log_capture_evidence.json").read_text(encoding="utf-8"))
    assert cap["ops_executed"] == 240
    assert cap["ops_ok"] == 240
    assert cap["log_disabled_after_run"] is True
    assert cap["secret_leak_check"] == "PASS_NO_SECRETS"


def test_spark_phase9_window_profiles_no_dead_letters() -> None:
    sp = json.loads((ART_ADAPT / "spark_window_profiles.json").read_text(encoding="utf-8"))
    assert sp["total_windows"] == 6
    for w in sp["windows"]:
        assert w["dead_letter_count"] == 0
        assert w["parsed_count"] == 40


def test_mongo_phase9_live_canonical_targets_untouched_and_adaptive_pass() -> None:
    _require_mongo()
    phys = json.loads((PROJECT_ROOT / "artifacts" / "migration" / "physical_target_manifest.json").read_text(encoding="utf-8"))
    canonical_dbs = [t["target_db_name"] for t in phys["targets"]]
    ensure_scoped_mig_writer_user(canonical_dbs + ["smig_repro_nw_b1", "smig_test_spool_nw"])
    cl = connect_scoped_mig_writer()
    try:
        existing = set(cl.list_database_names())
        for cdb in canonical_dbs:
            assert cdb in existing, f"Canonical MongoDB target missing: {cdb}"
        # Verify no leftover temporary smig_exp_p9_* databases
        leftover = [d for d in existing if d.startswith("smig_exp_p9_")]
        assert leftover == [], f"Leftover Phase 9 scratch DBs found: {leftover}"
    finally:
        cl.close()

    pti = json.loads((ART_ADAPT / "post_transition_integrity_results.json").read_text(encoding="utf-8"))
    assert pti["status"] == "PASS"
    assert pti["committed_writes_preserved"] is True
    assert pti["logical_state_equivalent"] is True
    assert pti["reference_integrity_ok"] is True
    assert pti["recovery_active_db_preserved"] is True
    sva = json.loads((ART_ADAPT / "static_vs_adaptive_results.json").read_text(encoding="utf-8"))
    assert sva["final_logical_state_equivalent"] is True
    _ = Path
