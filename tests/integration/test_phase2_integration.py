"""Phase 2 MySQL 8.4 integration & negative validation tests.

Run with MySQL 8.4 running (e.g., via start-mysql.ps1). Never corrupts canonical datasets;
negative tests operate solely inside an isolated temporary database `smoke_env_db`.
"""
from __future__ import annotations

import pytest

from schema_mig.catalog.extractor import extract_catalog
from schema_mig.catalog.profiler import profile_relationships, profile_table_row_sizes
from schema_mig.datasets.db import (
    PROJECT_ROOT,
    connect_admin,
    connect_readonly,
    load_datasets_config,
)
from schema_mig.datasets.loader import inspect_database_state, load_northwind
from schema_mig.datasets.validator import (
    load_expected_counts_for_dataset,
    validate_database_integrity,
)


@pytest.fixture(scope="module")
def datasets_cfg() -> dict:
    return load_datasets_config()


def _mysql_available() -> bool:
    import os

    import pymysql

    require = os.environ.get("REQUIRE_MYSQL_INTEGRATION", "").strip() == "1"
    try:
        c = connect_admin()
        c.close()
        return True
    except (pymysql.MySQLError, OSError, RuntimeError, ValueError) as exc:
        if require:
            raise RuntimeError(
                f"REQUIRE_MYSQL_INTEGRATION=1 is set, refusing to silently skip MySQL integration tests: {exc}"
            ) from exc
        return False


pytestmark = pytest.mark.skipif(not _mysql_available(), reason="Project MySQL 8.4 is not running")


@pytest.mark.parametrize("dataset_key", ["sakila", "northwind", "tpch_sf001", "tpch_sf01"])
def test_canonical_dataset_integrity_and_catalog(datasets_cfg: dict, dataset_key: str) -> None:
    cfg = datasets_cfg[dataset_key]
    conn = connect_readonly(cfg["database"])
    try:
        cat1 = extract_catalog(conn, cfg["database"], dataset_key, cfg["version"])
        cat2 = extract_catalog(conn, cfg["database"], dataset_key, cfg["version"])
        # Deterministic schema fingerprint across repeated runs
        assert cat1["schema_fingerprint_sha256"] == cat2["schema_fingerprint_sha256"]

        exp = load_expected_counts_for_dataset(cfg, PROJECT_ROOT)
        report = validate_database_integrity(conn, cfg["database"], cat1, exp, compute_checksums=False)
        assert report["status"] == "PASS", report["failures"]
        assert all(fk["orphans"] == 0 for fk in report["foreign_keys"])
    finally:
        conn.close()


def test_northwind_self_reference_and_composite_pk(datasets_cfg: dict) -> None:
    conn = connect_readonly("northwind")
    try:
        cat = extract_catalog(conn, "northwind", "northwind", datasets_cfg["northwind"]["version"])
        assert cat["summary"]["self_reference_count"] >= 1
        assert any(
            r["child_table"].lower() == "employees" and r["parent_table"].lower() == "employees"
            for r in cat["relationships"]
        )
        assert any(t.lower() == "order details" for t in cat["summary"]["composite_pk_tables"])
        assert any(len(c) == 2 and c[0].lower() == "employees" and c[1].lower() == "employees" for c in cat["cycles"])
    finally:
        conn.close()


def test_tpch_composite_fk_lineitem_to_partsupp(datasets_cfg: dict) -> None:
    conn = connect_readonly("tpch_sf001")
    try:
        cat = extract_catalog(conn, "tpch_sf001", "tpch_sf001", datasets_cfg["tpch_sf001"]["version"])
        comp_fks = [r for r in cat["relationships"] if r["is_composite"]]
        assert any(
            r["child_table"] == "lineitem"
            and r["parent_table"] == "partsupp"
            and r["fk_columns"] == ["l_partkey", "l_suppkey"]
            and r["referenced_columns"] == ["ps_partkey", "ps_suppkey"]
            for r in comp_fks
        )
        sz = profile_table_row_sizes(conn, "tpch_sf001", cat)
        profs = profile_relationships(conn, "tpch_sf001", cat, sz)
        orders_li = next(p for p in profs if p["child_table"] == "lineitem" and p["parent_table"] == "orders")
        assert orders_li["orphan_count"] == 0
        assert orders_li["zero_child_parents"] == 0
        assert 1 <= orders_li["min_fanout"] <= orders_li["mean_fanout"] <= orders_li["max_fanout"]
    finally:
        conn.close()


def test_loader_idempotent_skip_already_loaded(datasets_cfg: dict) -> None:
    res = load_northwind(datasets_cfg["northwind"], force_skip_if_loaded=True)
    assert res["action"] == "SKIPPED_ALREADY_LOADED"


def test_refuse_inspect_non_project_database() -> None:
    conn = connect_admin()
    try:
        with pytest.raises(ValueError, match="non-project database"):
            inspect_database_state(conn, "mysql")
    finally:
        conn.close()


def test_negative_validator_detects_wrong_row_count(datasets_cfg: dict) -> None:
    conn = connect_readonly("northwind")
    try:
        cat = extract_catalog(conn, "northwind", "northwind", datasets_cfg["northwind"]["version"])
        bad_exp = load_expected_counts_for_dataset(datasets_cfg["northwind"], PROJECT_ROOT)
        bad_exp["Orders"] = bad_exp["Orders"] + 1  # intentionally wrong
        rep = validate_database_integrity(conn, "northwind", cat, bad_exp, compute_checksums=False)
        assert rep["status"] == "FAIL"
        assert any("Row count mismatch" in f and "orders" in f.lower() for f in rep["failures"])
    finally:
        conn.close()


def test_negative_validator_detects_broken_composite_fk_in_isolated_fixture() -> None:
    conn = connect_admin(database="smoke_env_db")
    try:
        with conn.cursor() as cur:
            cur.execute("SET FOREIGN_KEY_CHECKS = 0")
            cur.execute("DROP TABLE IF EXISTS neg_child")
            cur.execute("DROP TABLE IF EXISTS neg_parent")
            cur.execute("CREATE TABLE neg_parent (k1 INT NOT NULL, k2 INT NOT NULL, PRIMARY KEY (k1, k2)) ENGINE=InnoDB")
            cur.execute(
                "CREATE TABLE neg_child (id INT PRIMARY KEY, fk1 INT NOT NULL, fk2 INT NOT NULL, "
                "CONSTRAINT fk_neg_comp FOREIGN KEY (fk1, fk2) REFERENCES neg_parent (k1, k2)) ENGINE=InnoDB"
            )
            cur.execute("INSERT INTO neg_parent VALUES (1, 1)")
            cur.execute("INSERT INTO neg_child VALUES (10, 1, 1), (11, 1, 999)")  # intentional broken composite FK
            cur.execute("SET FOREIGN_KEY_CHECKS = 1")

        cat = extract_catalog(conn, "smoke_env_db", "neg_fixture", "test")
        # Filter catalog to neg_* tables only
        cat["tables"] = {k: v for k, v in cat["tables"].items() if k.startswith("neg_")}
        cat["relationships"] = [r for r in cat["relationships"] if r["child_table"] == "neg_child"]
        rep = validate_database_integrity(conn, "smoke_env_db", cat, {"neg_parent": 1, "neg_child": 2}, compute_checksums=False)
        assert rep["status"] == "FAIL"
        assert any("FK orphan violation" in f and "fk_neg_comp" in f for f in rep["failures"])
    finally:
        with conn.cursor() as cur:
            cur.execute("SET FOREIGN_KEY_CHECKS = 0")
            cur.execute("DROP TABLE IF EXISTS neg_child")
            cur.execute("DROP TABLE IF EXISTS neg_parent")
            cur.execute("SET FOREIGN_KEY_CHECKS = 1")
        conn.close()


def test_negative_validator_detects_duplicate_pk_in_isolated_fixture() -> None:
    conn = connect_admin(database="smoke_env_db")
    try:
        with conn.cursor() as cur:
            cur.execute("DROP TABLE IF EXISTS neg_dup")
            cur.execute("CREATE TABLE neg_dup (id INT NOT NULL, val VARCHAR(20)) ENGINE=InnoDB")
            cur.execute("INSERT INTO neg_dup VALUES (1, 'a'), (1, 'b')")
        cat = extract_catalog(conn, "smoke_env_db", "neg_dup_fixture", "test")
        cat["tables"] = {"neg_dup": cat["tables"]["neg_dup"]}
        # Force expected PK column metadata to test duplicate detector directly
        cat["tables"]["neg_dup"]["primary_key"] = ["id"]
        cat["relationships"] = []
        rep = validate_database_integrity(conn, "smoke_env_db", cat, {"neg_dup": 2}, compute_checksums=False)
        assert rep["status"] == "FAIL"
        assert any("Duplicate PK detected" in f and "neg_dup" in f for f in rep["failures"])
    finally:
        with conn.cursor() as cur:
            cur.execute("DROP TABLE IF EXISTS neg_dup")
        conn.close()


def test_negative_partial_dataset_not_reported_complete() -> None:
    conn = connect_admin()
    try:
        state = inspect_database_state(
            conn, "tpch_sf001", expected_tables={"region", "nation", "missing_required_table"}
        )
        assert state["state"] == "PARTIAL"
        assert state["missing_tables"] == ["missing_required_table"]
    finally:
        conn.close()


def test_stable_relationship_ids_across_repeated_extraction(datasets_cfg: dict) -> None:
    conn = connect_readonly("sakila")
    try:
        c1 = extract_catalog(conn, "sakila", "sakila", datasets_cfg["sakila"]["version"])
        c2 = extract_catalog(conn, "sakila", "sakila", datasets_cfg["sakila"]["version"])
        ids1 = [r["relationship_id"] for r in c1["relationships"]]
        ids2 = [r["relationship_id"] for r in c2["relationships"]]
        assert ids1 == ids2 and len(ids1) == 22
    finally:
        conn.close()
