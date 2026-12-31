"""Controlled MySQL 8.4 general query log capture (always disabled in finally)."""
from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from schema_mig.datasets.db import connect_admin, load_mysql_credentials
from schema_mig.datasets.integrity import sha256_file


def _utc_now() -> str:
    return datetime.now(UTC).isoformat()


def get_general_log_status() -> dict[str, str]:
    conn = connect_admin()
    try:
        with conn.cursor() as cur:
            cur.execute("SHOW VARIABLES WHERE Variable_name IN ('general_log', 'general_log_file', 'log_output')")
            return {str(k): str(v) for k, v in cur.fetchall()}
    finally:
        conn.close()


def disable_general_log() -> None:
    conn = connect_admin()
    try:
        with conn.cursor() as cur:
            cur.execute("SET GLOBAL general_log = 'OFF'")
    finally:
        conn.close()


@contextmanager
def capture_mysql_general_log(
    output_log_path: Path,
    *,
    run_id: str,
    redact_secrets: bool = True,
) -> Iterator[dict[str, Any]]:
    """Enable MySQL 8.4 FILE general_log for the enclosed workload and disable it safely."""
    output_log_path.parent.mkdir(parents=True, exist_ok=True)
    if output_log_path.exists():
        raise FileExistsError(f"Refusing to overwrite immutable raw log file: {output_log_path}")

    creds = load_mysql_credentials()
    mysql_log_path = output_log_path.resolve().as_posix()
    meta: dict[str, Any] = {
        "run_id": run_id,
        "raw_log_path": str(output_log_path),
        "started_at_utc": _utc_now(),
        "ended_at_utc": None,
        "log_enabled_during_run": True,
        "log_disabled_after_run": False,
        "file_size_bytes": 0,
        "line_count": 0,
        "sha256": None,
        "secret_leak_check": "PENDING",
    }

    admin_conn = connect_admin(creds)
    try:
        with admin_conn.cursor() as cur:
            cur.execute("SET GLOBAL general_log = 'OFF'")
            cur.execute("SET GLOBAL log_output = 'FILE'")
            cur.execute("SET GLOBAL general_log_file = %s", (mysql_log_path,))
            cur.execute("SET GLOBAL general_log = 'ON'")
        yield meta
    finally:
        # Always turn off general_log even if workload execution raises
        try:
            with admin_conn.cursor() as cur:
                cur.execute("SET GLOBAL general_log = 'OFF'")
            meta["log_disabled_after_run"] = True
        finally:
            admin_conn.close()

    meta["ended_at_utc"] = _utc_now()
    if output_log_path.exists():
        meta["file_size_bytes"] = output_log_path.stat().st_size
        with output_log_path.open("rb") as fh:
            meta["line_count"] = sum(1 for _ in fh)
        meta["sha256"] = sha256_file(output_log_path)

        if redact_secrets:
            secret_vals = [
                str(creds.get(k, ""))
                for k in ("root_password", "app_password", "catalog_ro_password", "workload_rw_password")
                if creds.get(k)
            ]
            leaked = False
            with output_log_path.open("r", encoding="utf-8", errors="replace") as fh:
                for line in fh:
                    if any(sv in line for sv in secret_vals):
                        leaked = True
                        break
            meta["secret_leak_check"] = "FAIL_LEAK_DETECTED" if leaked else "PASS_NO_SECRETS"
            if leaked:
                raise RuntimeError(f"Credential leak detected in captured log: {output_log_path}")
    else:
        meta["secret_leak_check"] = "NO_FILE_WRITTEN"
