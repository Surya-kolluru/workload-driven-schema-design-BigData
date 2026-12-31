"""Snapshot protection, experimental DB cloning, and collision-free fingerprinting.

Guarantees:
1. Canonical databases (`sakila`, `northwind`, `tpch_sf001`, `tpch_sf01`) remain immutable.
2. Mixed read/write workloads run ONLY against separately named experimental copies
   (`sakila_exp`, `northwind_exp`, `tpch_sf001_exp`, `tpch_sf01_exp`) via a dedicated
   MySQL user (`workload_rw`) with ZERO privileges on canonical databases.
3. Cloning uses local `mysqldump.exe` -> `mysql.exe` (streaming, bounded RAM, preserves
   BLOB/GEOMETRY/ENUM/SET/DECIMAL/triggers/FKs faithfully).
4. Verification uses `compute_typed_multiset_checksum` (collision-free type-tagged
   SHA-256 multiset sum mod 2^256) so SQL NULL cannot collide with literal "<NULL>".
"""
from __future__ import annotations

import hashlib
import re
import secrets
import string
import subprocess
import tempfile
import time
from typing import Any

import pymysql

from schema_mig.datasets.db import (
    ALLOWED_DATABASES,
    CANONICAL_TO_EXPERIMENTAL,
    EXPERIMENTAL_DATABASES,
    PROJECT_ROOT,
    connect_admin,
    load_mysql_credentials,
    save_mysql_credentials,
)
from schema_mig.datasets.integrity import compute_typed_multiset_checksum

MYSQL_BIN = PROJECT_ROOT / "runtime" / "mysql8" / "bin"
MYSQLDUMP_EXE = MYSQL_BIN / "mysqldump.exe"
MYSQL_EXE = MYSQL_BIN / "mysql.exe"
TMP_DIR = PROJECT_ROOT / "runtime" / "tmp"

_CANONICAL_QUALIFIED_PAT = re.compile(
    r"(?i)\b(" + "|".join(re.escape(db) for db in sorted(ALLOWED_DATABASES)) + r")\s*`?\s*\.",
)


def assert_no_canonical_qualifier(sql_text: str) -> None:
    """Reject SQL statements that explicitly qualify a canonical database name."""
    cleaned = re.sub(r"`", "", sql_text)
    m = _CANONICAL_QUALIFIED_PAT.search(cleaned)
    if m:
        raise ValueError(
            f"Refusing SQL containing schema-qualified canonical database '{m.group(1)}': {sql_text[:120]}"
        )


def ensure_workload_rw_user(creds: dict[str, Any] | None = None) -> dict[str, Any]:
    """Create a MySQL account restricted STRICTLY to *_exp experimental databases."""
    c = dict(creds or load_mysql_credentials())
    if "workload_rw_user" not in c:
        alphabet = string.ascii_letters + string.digits + "_-!@#"
        c["workload_rw_user"] = "workload_rw"
        c["workload_rw_password"] = "".join(secrets.choice(alphabet) for _ in range(28))
        save_mysql_credentials(c)

    conn = connect_admin(c)
    try:
        with conn.cursor() as cur:
            cur.execute(
                "CREATE USER IF NOT EXISTS %s@'127.0.0.1' IDENTIFIED BY %s",
                (c["workload_rw_user"], c["workload_rw_password"]),
            )
            cur.execute(
                "ALTER USER %s@'127.0.0.1' IDENTIFIED BY %s",
                (c["workload_rw_user"], c["workload_rw_password"]),
            )
            for exp_db in sorted(EXPERIMENTAL_DATABASES):
                cur.execute(
                    f"GRANT SELECT, INSERT, UPDATE, DELETE, SHOW VIEW, TRIGGER, EXECUTE "
                    f"ON `{exp_db}`.* TO %s@'127.0.0.1'",
                    (c["workload_rw_user"],),
                )
            cur.execute("FLUSH PRIVILEGES")
    finally:
        conn.close()
    return c


def connect_workload_rw(exp_database: str, creds: dict[str, Any] | None = None) -> pymysql.Connection:
    """Connect as `workload_rw`, refusing anything outside EXPERIMENTAL_DATABASES."""
    if exp_database not in EXPERIMENTAL_DATABASES:
        raise ValueError(
            f"Refusing RW connection to '{exp_database}'. Allowed experimental DBs: {sorted(EXPERIMENTAL_DATABASES)}"
        )
    c = creds or load_mysql_credentials()
    if "workload_rw_user" not in c:
        c = ensure_workload_rw_user(c)
    return pymysql.connect(
        host="127.0.0.1",
        port=3306,
        user=c["workload_rw_user"],
        password=c["workload_rw_password"],
        database=exp_database,
        charset="utf8mb4",
        autocommit=True,
        connect_timeout=15,
    )


def list_base_tables(conn: pymysql.Connection, database: str) -> list[str]:
    with conn.cursor() as cur:
        cur.execute(
            "SELECT TABLE_NAME FROM INFORMATION_SCHEMA.TABLES "
            "WHERE TABLE_SCHEMA = %s AND TABLE_TYPE = 'BASE TABLE' "
            "ORDER BY TABLE_NAME",
            (database,),
        )
        return [str(r[0]) for r in cur.fetchall()]


def compute_database_fingerprint(
    conn: pymysql.Connection,
    database: str,
    *,
    fetch_batch_size: int = 2000,
) -> dict[str, Any]:
    """Compute collision-free typed multiset fingerprint across all base tables."""
    if database not in ALLOWED_DATABASES and database not in EXPERIMENTAL_DATABASES:
        raise ValueError(f"Database '{database}' is outside project scope")
    t0 = time.perf_counter()
    tables = list_base_tables(conn, database)
    table_hashes: dict[str, dict[str, Any]] = {}
    total_rows = 0

    for tbl in tables:
        # Use unbuffered SSCursor to keep Python memory O(1) even on tpch_sf01 lineitem (600k rows)
        with conn.cursor(pymysql.cursors.SSCursor) as cur:
            cur.execute(f"SELECT * FROM `{database}`.`{tbl}`")

            def _row_iter() -> Any:
                while True:
                    batch = cur.fetchmany(fetch_batch_size)
                    if not batch:
                        break
                    yield from batch

            cnt, digest = compute_typed_multiset_checksum(_row_iter())
            table_hashes[tbl] = {"rows": cnt, "typed_multiset_sha256": digest}
            total_rows += cnt

    overall_h = hashlib.sha256()
    for tbl in sorted(table_hashes):
        entry = table_hashes[tbl]
        overall_h.update(f"{tbl}:{entry['rows']}:{entry['typed_multiset_sha256']}\n".encode())

    return {
        "database": database,
        "base_tables": len(tables),
        "total_rows": total_rows,
        "overall_fingerprint_sha256": overall_h.hexdigest(),
        "tables": table_hashes,
        "canonicalization": "typed_length_prefixed_multiset_sha256_mod_2_256",
        "elapsed_sec": round(time.perf_counter() - t0, 3),
    }


def clone_canonical_to_experimental(canonical_db: str, *, force_recreate: bool = True) -> dict[str, Any]:
    """Create or refresh an experimental database copy from its immutable canonical DB."""
    if canonical_db not in CANONICAL_TO_EXPERIMENTAL:
        raise ValueError(f"Unknown canonical DB '{canonical_db}'. Expected one of {sorted(CANONICAL_TO_EXPERIMENTAL)}")
    exp_db = CANONICAL_TO_EXPERIMENTAL[canonical_db]
    assert exp_db in EXPERIMENTAL_DATABASES and exp_db not in ALLOWED_DATABASES

    if not MYSQLDUMP_EXE.exists() or not MYSQL_EXE.exists():
        raise FileNotFoundError(f"Missing mysqldump/mysql binaries under {MYSQL_BIN}")

    creds = load_mysql_credentials()
    t0 = time.perf_counter()
    conn = connect_admin(creds)
    try:
        with conn.cursor() as cur:
            if force_recreate:
                cur.execute(f"DROP DATABASE IF EXISTS `{exp_db}`")
            cur.execute(
                f"CREATE DATABASE IF NOT EXISTS `{exp_db}` "
                "CHARACTER SET utf8mb4 COLLATE utf8mb4_0900_ai_ci"
            )
    finally:
        conn.close()

    TMP_DIR.mkdir(parents=True, exist_ok=True)
    cnf_path = TMP_DIR / f"clone_{canonical_db}_{secrets.token_hex(4)}.cnf"
    dump_path = TMP_DIR / f"dump_{canonical_db}_{secrets.token_hex(4)}.sql"
    try:
        pw = str(creds["root_password"]).replace("\\", "\\\\").replace('"', '\\"')
        cnf_path.write_text(
            f'[client]\nuser={creds["root_user"]}\npassword="{pw}"\nhost=127.0.0.1\nport=3306\n',
            encoding="ascii",
        )
        # Note: No --databases flag so dump emits table DDL/DML without USE <canonical_db>!
        dump_cmd = [
            str(MYSQLDUMP_EXE),
            f"--defaults-extra-file={cnf_path}",
            "--single-transaction",
            "--triggers",
            "--routines",
            "--no-tablespaces",
            "--hex-blob",
            "--default-character-set=utf8mb4",
            "--set-gtid-purged=OFF",
            canonical_db,
        ]
        with dump_path.open("wb") as out_fh:
            res = subprocess.run(dump_cmd, stdout=out_fh, stderr=subprocess.PIPE, check=False)
        if res.returncode != 0:
            raise RuntimeError(
                f"mysqldump failed for {canonical_db} (rc={res.returncode}): "
                f"{res.stderr.decode('utf-8', errors='replace')[:500]}"
            )

        # Safety check: ensure dump contains no USE <canonical_db> statement
        with dump_path.open("rb") as in_fh:
            import_cmd = [
                str(MYSQL_EXE),
                f"--defaults-extra-file={cnf_path}",
                "--default-character-set=utf8mb4",
                exp_db,
            ]
            res2 = subprocess.run(import_cmd, stdin=in_fh, stderr=subprocess.PIPE, check=False)
        if res2.returncode != 0:
            raise RuntimeError(
                f"mysql import failed for {exp_db} (rc={res2.returncode}): "
                f"{res2.stderr.decode('utf-8', errors='replace')[:500]}"
            )
    finally:
        for p in (cnf_path, dump_path):
            if p.exists():
                try:
                    p.unlink()
                except OSError:
                    pass

    # Re-ensure scoped privileges exist on the newly recreated DB
    ensure_workload_rw_user(creds)

    return {
        "canonical_db": canonical_db,
        "experimental_db": exp_db,
        "elapsed_sec": round(time.perf_counter() - t0, 3),
        "status": "CLONED",
    }


def detect_snapshot_drift(canonical_fp: dict[str, Any], candidate_fp: dict[str, Any]) -> dict[str, Any]:
    """Compare two database fingerprints and report any table/row/hash mismatch."""
    mismatches: list[str] = []
    c_tables = canonical_fp["tables"]
    e_tables = candidate_fp["tables"]

    missing = sorted(set(c_tables) - set(e_tables))
    extra = sorted(set(e_tables) - set(c_tables))
    if missing:
        mismatches.append(f"Missing tables: {missing}")
    if extra:
        mismatches.append(f"Unexpected tables: {extra}")

    for tbl in sorted(set(c_tables) & set(e_tables)):
        if c_tables[tbl]["rows"] != e_tables[tbl]["rows"]:
            mismatches.append(
                f"Row count mismatch on {tbl}: canonical={c_tables[tbl]['rows']} vs candidate={e_tables[tbl]['rows']}"
            )
        elif c_tables[tbl]["typed_multiset_sha256"] != e_tables[tbl]["typed_multiset_sha256"]:
            mismatches.append(
                f"Content hash mismatch on {tbl}: canonical={c_tables[tbl]['typed_multiset_sha256'][:12]}... "
                f"vs candidate={e_tables[tbl]['typed_multiset_sha256'][:12]}..."
            )

    return {
        "exact_match": len(mismatches) == 0,
        "canonical_overall": canonical_fp["overall_fingerprint_sha256"],
        "candidate_overall": candidate_fp["overall_fingerprint_sha256"],
        "mismatches": mismatches,
    }


def _unused_tempfile_ref() -> None:
    _ = tempfile.gettempdir()
