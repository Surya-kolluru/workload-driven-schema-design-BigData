"""Sequential MySQL 8.4 workload executor producing client-side execution ledgers.

Safety rules:
- Read-only workloads (`analytical`) run via `catalog_ro` on canonical databases.
- Mixed read/write workloads (`read_heavy`, `balanced`, `write_heavy`) run strictly via
  `workload_rw` on `*_exp` experimental copies.
- Rejects any SQL containing schema-qualified references to canonical databases.
- Client-side execution ledger is strictly for INDEPENDENT VALIDATION — never fed into
  the Spark miner as classification input.
"""
from __future__ import annotations

import hashlib
import time
from datetime import UTC, datetime
from typing import Any

import pymysql

from schema_mig.datasets.db import (
    ALLOWED_DATABASES,
    EXPERIMENTAL_DATABASES,
    connect_readonly,
)
from schema_mig.workloads.models import ExecutionRecord, ScheduledOperation
from schema_mig.workloads.snapshot import (
    assert_no_canonical_qualifier,
    connect_workload_rw,
)


def _utc_now() -> str:
    return datetime.now(UTC).isoformat()


def execute_schedule(
    ops: list[ScheduledOperation],
    *,
    target_db: str,
    allow_writes: bool,
    connect_timeout_sec: int = 15,
) -> tuple[list[ExecutionRecord], dict[str, Any]]:
    """Execute a saved schedule sequentially against MySQL 8.4."""
    if not ops:
        return [], {"total_ops": 0, "ok": 0, "errors": 0}

    if allow_writes:
        if target_db not in EXPERIMENTAL_DATABASES:
            raise ValueError(
                f"Write workload MUST target an experimental copy ({sorted(EXPERIMENTAL_DATABASES)}), got '{target_db}'"
            )
        conn = connect_workload_rw(target_db)
    else:
        if target_db not in ALLOWED_DATABASES and target_db not in EXPERIMENTAL_DATABASES:
            raise ValueError(f"Unauthorized database '{target_db}'")
        if target_db in ALLOWED_DATABASES:
            conn = connect_readonly(target_db)
        else:
            conn = connect_workload_rw(target_db)
    _ = connect_timeout_sec

    records: list[ExecutionRecord] = []
    ok_cnt = 0
    err_cnt = 0
    t_run0 = time.perf_counter()

    try:
        with conn.cursor() as cur:
            for op in ops:
                assert_no_canonical_qualifier(op.sql_text)
                if not allow_writes and op.operation_type != "SELECT":
                    raise ValueError(f"Refusing non-SELECT op {op.op_id} ({op.operation_type}) on read-only run")

                started = _utc_now()
                t0 = time.perf_counter()
                status = "OK"
                rows_val = 0
                err_msg: str | None = None
                try:
                    affected = cur.execute(op.sql_text)
                    if op.operation_type == "SELECT":
                        rows_val = len(cur.fetchall())
                    else:
                        rows_val = int(affected or 0)
                    ok_cnt += 1
                except pymysql.MySQLError as exc:
                    status = "ERROR"
                    err_msg = f"{type(exc).__name__}: {exc}"
                    err_cnt += 1
                elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 3)
                finished = _utc_now()

                records.append(
                    ExecutionRecord(
                        op_id=op.op_id,
                        run_id=op.run_id,
                        dataset=op.dataset,
                        target_db=target_db,
                        dataset_family=op.dataset_family,
                        workload_mix=op.workload_mix,
                        split=op.split,
                        seq_no=op.seq_no,
                        template_id=op.template_id,
                        operation_type=op.operation_type,
                        sql_sha256=hashlib.sha256(op.sql_text.encode("utf-8")).hexdigest(),
                        started_at_utc=started,
                        finished_at_utc=finished,
                        elapsed_ms=elapsed_ms,
                        status=status,  # type: ignore[arg-type]
                        rows_returned_or_affected=rows_val,
                        error_message=err_msg,
                        is_synthetic_write=op.is_synthetic_write,
                    )
                )
    finally:
        conn.close()

    summary = {
        "total_ops": len(ops),
        "ok": ok_cnt,
        "errors": err_cnt,
        "elapsed_sec": round(time.perf_counter() - t_run0, 3),
        "target_db": target_db,
        "allow_writes": allow_writes,
    }
    return records, summary
