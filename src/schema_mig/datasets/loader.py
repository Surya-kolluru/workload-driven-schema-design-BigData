"""Reusable, idempotent MySQL 8.4 dataset loader with bounded-batch streaming."""
from __future__ import annotations

import csv
import json
import subprocess
import time
from pathlib import Path
from typing import Any

import pymysql

from schema_mig.datasets.db import (
    ALLOWED_DATABASES,
    PROJECT_ROOT,
    connect_admin,
    list_databases,
    load_mysql_credentials,
)
from schema_mig.datasets.integrity import scan_sql_safety, sha256_file

TPCH_MYSQL_DDL = """
CREATE TABLE `region` (
  `r_regionkey` INT NOT NULL,
  `r_name` CHAR(25) NOT NULL,
  `r_comment` VARCHAR(152) NULL,
  PRIMARY KEY (`r_regionkey`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

CREATE TABLE `nation` (
  `n_nationkey` INT NOT NULL,
  `n_name` CHAR(25) NOT NULL,
  `n_regionkey` INT NOT NULL,
  `n_comment` VARCHAR(152) NULL,
  PRIMARY KEY (`n_nationkey`),
  KEY `idx_n_regionkey` (`n_regionkey`),
  CONSTRAINT `fk_nation_region` FOREIGN KEY (`n_regionkey`) REFERENCES `region` (`r_regionkey`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

CREATE TABLE `supplier` (
  `s_suppkey` INT NOT NULL,
  `s_name` CHAR(25) NOT NULL,
  `s_address` VARCHAR(40) NOT NULL,
  `s_nationkey` INT NOT NULL,
  `s_phone` CHAR(15) NOT NULL,
  `s_acctbal` DECIMAL(15, 2) NOT NULL,
  `s_comment` VARCHAR(101) NOT NULL,
  PRIMARY KEY (`s_suppkey`),
  KEY `idx_s_nationkey` (`s_nationkey`),
  CONSTRAINT `fk_supplier_nation` FOREIGN KEY (`s_nationkey`) REFERENCES `nation` (`n_nationkey`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

CREATE TABLE `customer` (
  `c_custkey` INT NOT NULL,
  `c_name` VARCHAR(25) NOT NULL,
  `c_address` VARCHAR(40) NOT NULL,
  `c_nationkey` INT NOT NULL,
  `c_phone` CHAR(15) NOT NULL,
  `c_acctbal` DECIMAL(15, 2) NOT NULL,
  `c_mktsegment` CHAR(10) NOT NULL,
  `c_comment` VARCHAR(117) NOT NULL,
  PRIMARY KEY (`c_custkey`),
  KEY `idx_c_nationkey` (`c_nationkey`),
  CONSTRAINT `fk_customer_nation` FOREIGN KEY (`c_nationkey`) REFERENCES `nation` (`n_nationkey`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

CREATE TABLE `part` (
  `p_partkey` INT NOT NULL,
  `p_name` VARCHAR(55) NOT NULL,
  `p_mfgr` CHAR(25) NOT NULL,
  `p_brand` CHAR(10) NOT NULL,
  `p_type` VARCHAR(25) NOT NULL,
  `p_size` INT NOT NULL,
  `p_container` CHAR(10) NOT NULL,
  `p_retailprice` DECIMAL(15, 2) NOT NULL,
  `p_comment` VARCHAR(23) NOT NULL,
  PRIMARY KEY (`p_partkey`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

CREATE TABLE `partsupp` (
  `ps_partkey` INT NOT NULL,
  `ps_suppkey` INT NOT NULL,
  `ps_availqty` INT NOT NULL,
  `ps_supplycost` DECIMAL(15, 2) NOT NULL,
  `ps_comment` VARCHAR(199) NOT NULL,
  PRIMARY KEY (`ps_partkey`, `ps_suppkey`),
  KEY `idx_ps_suppkey` (`ps_suppkey`),
  CONSTRAINT `fk_partsupp_part` FOREIGN KEY (`ps_partkey`) REFERENCES `part` (`p_partkey`),
  CONSTRAINT `fk_partsupp_supplier` FOREIGN KEY (`ps_suppkey`) REFERENCES `supplier` (`s_suppkey`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

CREATE TABLE `orders` (
  `o_orderkey` INT NOT NULL,
  `o_custkey` INT NOT NULL,
  `o_orderstatus` CHAR(1) NOT NULL,
  `o_totalprice` DECIMAL(15, 2) NOT NULL,
  `o_orderdate` DATE NOT NULL,
  `o_orderpriority` CHAR(15) NOT NULL,
  `o_clerk` CHAR(15) NOT NULL,
  `o_shippriority` INT NOT NULL,
  `o_comment` VARCHAR(79) NOT NULL,
  PRIMARY KEY (`o_orderkey`),
  KEY `idx_o_custkey` (`o_custkey`),
  KEY `idx_o_orderdate` (`o_orderdate`),
  CONSTRAINT `fk_orders_customer` FOREIGN KEY (`o_custkey`) REFERENCES `customer` (`c_custkey`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

CREATE TABLE `lineitem` (
  `l_orderkey` INT NOT NULL,
  `l_partkey` INT NOT NULL,
  `l_suppkey` INT NOT NULL,
  `l_linenumber` INT NOT NULL,
  `l_quantity` DECIMAL(15, 2) NOT NULL,
  `l_extendedprice` DECIMAL(15, 2) NOT NULL,
  `l_discount` DECIMAL(15, 2) NOT NULL,
  `l_tax` DECIMAL(15, 2) NOT NULL,
  `l_returnflag` CHAR(1) NOT NULL,
  `l_linestatus` CHAR(1) NOT NULL,
  `l_shipdate` DATE NOT NULL,
  `l_commitdate` DATE NOT NULL,
  `l_receiptdate` DATE NOT NULL,
  `l_shipinstruct` CHAR(25) NOT NULL,
  `l_shipmode` CHAR(10) NOT NULL,
  `l_comment` VARCHAR(44) NOT NULL,
  PRIMARY KEY (`l_orderkey`, `l_linenumber`),
  KEY `idx_l_partsupp` (`l_partkey`, `l_suppkey`),
  KEY `idx_l_shipdate` (`l_shipdate`),
  CONSTRAINT `fk_lineitem_orders` FOREIGN KEY (`l_orderkey`) REFERENCES `orders` (`o_orderkey`),
  CONSTRAINT `fk_lineitem_partsupp` FOREIGN KEY (`l_partkey`, `l_suppkey`) REFERENCES `partsupp` (`ps_partkey`, `ps_suppkey`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;
"""

TPCH_ORDER = ["region", "nation", "supplier", "customer", "part", "partsupp", "orders", "lineitem"]


def inspect_database_state(
    conn: pymysql.Connection,
    db_name: str,
    expected_tables: set[str] | None = None,
) -> dict[str, Any]:
    if db_name not in ALLOWED_DATABASES:
        raise ValueError(f"Refusing to inspect/modify non-project database: {db_name}")
    existing = list_databases(conn)
    if db_name not in existing:
        return {"exists": False, "state": "ABSENT", "base_tables": 0, "views": 0, "missing_tables": sorted(expected_tables or ())}
    with conn.cursor() as cur:
        cur.execute(
            "SELECT TABLE_NAME, TABLE_TYPE FROM INFORMATION_SCHEMA.TABLES WHERE TABLE_SCHEMA = %s",
            (db_name,),
        )
        rows = cur.fetchall()
    actual_base = {str(r[0]).lower() for r in rows if r[1] == "BASE TABLE"}
    views = sum(1 for r in rows if r[1] == "VIEW")
    if not actual_base:
        return {"exists": True, "state": "EMPTY", "base_tables": 0, "views": views, "missing_tables": sorted(expected_tables or ())}
    if expected_tables is not None:
        exp_low = {t.lower() for t in expected_tables}
        missing = sorted(exp_low - actual_base)
        if missing:
            return {
                "exists": True,
                "state": "PARTIAL",
                "base_tables": len(actual_base),
                "views": views,
                "missing_tables": missing,
            }
        return {
            "exists": True,
            "state": "COMPLETE_SCHEMA",
            "base_tables": len(actual_base),
            "views": views,
            "missing_tables": [],
        }
    return {"exists": True, "state": "POPULATED", "base_tables": len(actual_base), "views": views, "missing_tables": []}


def _run_mysql_cli_script(sql_path: Path, database: str | None = None) -> None:
    """Execute a verified local SQL file via project mysql.exe with temp option file (no password logged)."""
    creds = load_mysql_credentials()
    mysql_exe = PROJECT_ROOT / "runtime" / "mysql8" / "bin" / "mysql.exe"
    tmp_opt = PROJECT_ROOT / "runtime" / "tmp" / "mysql_loader.cnf"
    try:
        cnf = (
            f"[client]\nuser={creds['root_user']}\n"
            f"password=\"{creds['root_password']}\"\nhost=127.0.0.1\nport=3306\ndefault-character-set=utf8mb4\n"
        )
        tmp_opt.write_text(cnf, encoding="ascii")
        cmd = [str(mysql_exe), f"--defaults-extra-file={tmp_opt}"]
        if database:
            cmd.append(database)
        with sql_path.open("rb") as fh:
            proc = subprocess.run(cmd, check=False, stdin=fh, capture_output=True, text=True, timeout=300)
        if proc.returncode != 0:
            raise RuntimeError(f"mysql.exe import failed for {sql_path.name} (rc={proc.returncode}): {proc.stderr[:600]}")
    finally:
        if tmp_opt.exists():
            tmp_opt.unlink()


def load_sakila(cfg: dict[str, Any], force_skip_if_loaded: bool = True) -> dict[str, Any]:
    db_name = cfg["database"]
    schema_path = PROJECT_ROOT / cfg["schema_sql"]
    data_path = PROJECT_ROOT / cfg["data_sql"]

    # Safety scan raw SQL before executing
    for p in (schema_path, data_path):
        findings = scan_sql_safety(p.read_text(encoding="utf-8", errors="replace"))
        if findings:
            raise ValueError(f"Unsafe SQL detected in {p.name}: {findings[:10]}")

    t0 = time.perf_counter()
    conn = connect_admin()
    try:
        state = inspect_database_state(conn, db_name)
        if state["state"] == "POPULATED" and force_skip_if_loaded:
            return {"dataset": db_name, "action": "SKIPPED_ALREADY_LOADED", "state": state, "elapsed_sec": 0.0}
        with conn.cursor() as cur:
            cur.execute(f"CREATE DATABASE IF NOT EXISTS `{db_name}` CHARACTER SET utf8mb4 COLLATE utf8mb4_0900_ai_ci")
    finally:
        conn.close()

    t_s = time.perf_counter()
    _run_mysql_cli_script(schema_path)
    schema_sec = round(time.perf_counter() - t_s, 3)

    t_d = time.perf_counter()
    _run_mysql_cli_script(data_path)
    data_sec = round(time.perf_counter() - t_d, 3)
    return {
        "dataset": db_name,
        "action": "LOADED",
        "schema_sec": schema_sec,
        "data_sec": data_sec,
        "total_sec": round(time.perf_counter() - t0, 3),
        "schema_sha256": sha256_file(schema_path),
        "data_sha256": sha256_file(data_path),
    }


def load_northwind(cfg: dict[str, Any], force_skip_if_loaded: bool = True) -> dict[str, Any]:
    db_name = cfg["database"]
    derived_sql = PROJECT_ROOT / cfg["derived_sql"]
    findings = scan_sql_safety(derived_sql.read_text(encoding="utf-8"))
    if findings:
        raise ValueError(f"Unsafe SQL detected in {derived_sql.name}: {findings[:10]}")

    t0 = time.perf_counter()
    conn = connect_admin()
    try:
        state = inspect_database_state(conn, db_name)
        if state["state"] == "POPULATED" and force_skip_if_loaded:
            return {"dataset": db_name, "action": "SKIPPED_ALREADY_LOADED", "state": state, "elapsed_sec": 0.0}
        with conn.cursor() as cur:
            cur.execute(f"CREATE DATABASE IF NOT EXISTS `{db_name}` CHARACTER SET utf8mb4 COLLATE utf8mb4_0900_ai_ci")
    finally:
        conn.close()

    _run_mysql_cli_script(derived_sql, database=db_name)
    return {
        "dataset": db_name,
        "action": "LOADED",
        "total_sec": round(time.perf_counter() - t0, 3),
        "derived_sql_sha256": sha256_file(derived_sql),
    }


def load_tpch(cfg: dict[str, Any], batch_size: int = 5000, force_skip_if_loaded: bool = True) -> dict[str, Any]:
    db_name = cfg["database"]
    expected = json.loads((PROJECT_ROOT / cfg["expected_counts_json"]).read_text(encoding="utf-8"))

    # Verify raw CSV hashes before importing
    for tbl in TPCH_ORDER:
        tmeta = expected["tables"][tbl]
        csv_path = PROJECT_ROOT / tmeta["csv_file"]
        if not csv_path.exists():
            raise FileNotFoundError(f"Missing raw TPC-H CSV source: {csv_path}")
        actual_hash = sha256_file(csv_path)
        if actual_hash != tmeta["sha256"]:
            raise ValueError(f"SHA-256 mismatch for {csv_path.name}: {actual_hash} != {tmeta['sha256']}")

    t0 = time.perf_counter()
    conn = connect_admin()
    try:
        state = inspect_database_state(conn, db_name, expected_tables=set(TPCH_ORDER))
        if state["state"] == "PARTIAL":
            raise RuntimeError(f"Partial database state detected for {db_name}: missing tables {state['missing_tables']}")
        if state["state"] in ("COMPLETE_SCHEMA", "POPULATED") and force_skip_if_loaded:
            return {"dataset": db_name, "action": "SKIPPED_ALREADY_LOADED", "state": state, "elapsed_sec": 0.0}
        with conn.cursor() as cur:
            cur.execute(f"CREATE DATABASE IF NOT EXISTS `{db_name}` CHARACTER SET utf8mb4 COLLATE utf8mb4_0900_ai_ci")
            cur.execute(f"USE `{db_name}`")
            cur.execute("SET FOREIGN_KEY_CHECKS = 0")
            for tbl in reversed(TPCH_ORDER):
                cur.execute(f"DROP TABLE IF EXISTS `{tbl}`")
            for stmt in TPCH_MYSQL_DDL.strip().split(";"):
                s = stmt.strip()
                if s:
                    cur.execute(s)
        schema_sec = round(time.perf_counter() - t0, 3)

        t_d = time.perf_counter()
        conn.autocommit(False)
        rows_loaded: dict[str, int] = {}
        try:
            with conn.cursor() as cur:
                for tbl in TPCH_ORDER:
                    tmeta = expected["tables"][tbl]
                    csv_path = PROJECT_ROOT / tmeta["csv_file"]
                    cols = tmeta["columns"]
                    placeholders = ", ".join(["%s"] * len(cols))
                    col_sql = ", ".join(f"`{c}`" for c in cols)
                    ins_sql = f"INSERT INTO `{tbl}` ({col_sql}) VALUES ({placeholders})"
                    count = 0
                    batch: list[tuple[str | None, ...]] = []
                    with csv_path.open("r", encoding="utf-8", newline="") as fh:
                        reader = csv.reader(fh)
                        header = next(reader)
                        if header != cols:
                            raise ValueError(f"CSV header mismatch for {tbl}: {header} != {cols}")
                        for row in reader:
                            batch.append(tuple(v if v != "" else None for v in row))
                            if len(batch) >= batch_size:
                                cur.executemany(ins_sql, batch)
                                count += len(batch)
                                batch.clear()
                        if batch:
                            cur.executemany(ins_sql, batch)
                            count += len(batch)
                            batch.clear()
                    conn.commit()
                    rows_loaded[tbl] = count
                    if count != tmeta["expected_row_count"]:
                        raise ValueError(
                            f"Loaded count mismatch for {db_name}.{tbl}: {count} != {tmeta['expected_row_count']}"
                        )
        finally:
            conn.autocommit(True)
            with conn.cursor() as cur:
                cur.execute("SET FOREIGN_KEY_CHECKS = 1")
        data_sec = round(time.perf_counter() - t_d, 3)
    finally:
        conn.close()

    return {
        "dataset": db_name,
        "action": "LOADED",
        "schema_sec": schema_sec,
        "data_sec": data_sec,
        "total_sec": round(time.perf_counter() - t0, 3),
        "rows_loaded": rows_loaded,
    }
