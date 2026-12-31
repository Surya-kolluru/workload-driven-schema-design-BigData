"""Deterministic MySQL 8.4 general_log FILE parser and event classifier.

Mutually exclusive and collectively exhaustive classification categories:
- `workload`: DML/query statements (`SELECT`, `INSERT`, `UPDATE`, `DELETE`, `WITH`, `REPLACE`)
- `transaction_control`: `START TRANSACTION`, `BEGIN`, `COMMIT`, `ROLLBACK`, `SAVEPOINT`, `RELEASE SAVEPOINT`, `XA`
- `admin`: `SET`, `SHOW`, `USE`, `EXPLAIN`, `DESCRIBE`, `FLUSH`, DDL, `Prepare`/`Execute`, `INFORMATION_SCHEMA` probes
- `connection`: `Connect`, `Quit`, `Init DB`, `Change user`, `Ping`, `Statistics`, `Close stmt`, `Reset stmt`
- `ignored`: comments, empty queries, `SELECT 1`, `SELECT @@...`, `SELECT DATABASE()`
- `unclassified`: unexpected command types, unsupported prefixes, or malformed non-header lines (never silently dropped)
"""
from __future__ import annotations

import re
from collections.abc import Iterator
from pathlib import Path

from schema_mig.miner.models import LogCategory, RawLogEvent

_HEADER_RE = re.compile(
    r"^(\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\.\d+Z)\s+(\d+)\s+([A-Za-z][A-Za-z ]*?)\t(.*)$"
)
_BARE_HEADER_RE = re.compile(
    r"^(\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\.\d+Z)\s+(\d+)\s+([A-Za-z][A-Za-z ]*?)\s*$"
)

_TX_LEAD_RE = re.compile(
    r"^\s*(START\s+TRANSACTION|BEGIN|COMMIT|ROLLBACK|SAVEPOINT|RELEASE\s+SAVEPOINT|XA)\b",
    re.IGNORECASE,
)
_WORKLOAD_LEAD_RE = re.compile(r"^\s*(SELECT|INSERT|UPDATE|DELETE|WITH|REPLACE)\b", re.IGNORECASE)
_ADMIN_LEAD_RE = re.compile(
    r"^\s*(SET|SHOW|USE|DESCRIBE|DESC|EXPLAIN|FLUSH|GRANT|REVOKE|CREATE|DROP|ALTER|TRUNCATE|RENAME|ANALYZE|OPTIMIZE|LOCK|UNLOCK)\b",
    re.IGNORECASE,
)
_INFO_SCHEMA_RE = re.compile(r"\b(INFORMATION_SCHEMA|PERFORMANCE_SCHEMA|MYSQL\.)\b", re.IGNORECASE)
_TRIVIAL_PROBE_RE = re.compile(
    r"^\s*SELECT\s+(1|@@\w+|DATABASE\s*\(\s*\)|VERSION\s*\(\s*\)|USER\s*\(\s*\)|CURRENT_USER\s*\(\s*\)|CONNECTION_ID\s*\(\s*\))(\s+AS\s+\w+)?\s*;?\s*$",
    re.IGNORECASE,
)
_CONN_COMMANDS = frozenset({"Connect", "Quit", "Init DB", "Change user", "Ping", "Statistics", "Close stmt", "Reset stmt"})
_BANNER_SKIP_PATTERNS = (
    re.compile(r"mysqld(?:\.exe)?,\s+Version:", re.IGNORECASE),
    re.compile(r"^Tcp port:\s+\d+", re.IGNORECASE),
    re.compile(r"^Time\s+Id\s+Command\s+Argument", re.IGNORECASE),
)


def classify_event(command: str, argument: str) -> tuple[LogCategory, str]:
    cmd = command.strip()
    arg = argument.strip()

    if cmd in _CONN_COMMANDS:
        return "connection", f"mysql_command:{cmd}"
    if cmd in ("Prepare", "Execute", "Field List", "Refresh", "Shutdown"):
        return "admin", f"mysql_command:{cmd}"
    if cmd != "Query":
        return "unclassified", f"unknown_command:{cmd}"

    cleaned = re.sub(r"^\s*(/\*.*?\*/\s*)+", "", arg, flags=re.DOTALL).strip()
    if not cleaned:
        return "ignored", "empty_query"
    if _TRIVIAL_PROBE_RE.match(cleaned):
        return "ignored", "session_probe"
    if _TX_LEAD_RE.match(cleaned):
        return "transaction_control", "transaction_boundary"
    if _ADMIN_LEAD_RE.match(cleaned):
        return "admin", "ddl_or_session_admin"
    if _INFO_SCHEMA_RE.search(cleaned):
        return "admin", "metadata_catalog_probe"
    if _WORKLOAD_LEAD_RE.match(cleaned):
        if re.match(r"^\s*SELECT\s+@@", cleaned, re.IGNORECASE):
            return "ignored", "session_var_probe"
        return "workload", "dml_or_select"
    return "unclassified", "unrecognized_query_prefix"


def iter_mysql_general_log_events(
    log_path: Path,
    *,
    source_label: str | None = None,
    id_prefix: str = "ev",
) -> Iterator[RawLogEvent]:
    """Stream-parse a MySQL 8.4 general_log file into classified `RawLogEvent` records."""
    label = source_label or log_path.name
    seq = 0
    cur_ts = ""
    cur_tid = 0
    cur_cmd = ""
    cur_arg_lines: list[str] = []
    cur_line_start = 0

    def _flush() -> RawLogEvent | None:
        nonlocal seq, cur_cmd
        if not cur_cmd:
            return None
        full_arg = "\n".join(cur_arg_lines).rstrip()
        cat, reason = classify_event(cur_cmd, full_arg)
        seq += 1
        ev = RawLogEvent(
            event_id=f"{id_prefix}_{seq:07d}",
            source_file=label,
            line_start=cur_line_start,
            timestamp_utc=cur_ts,
            thread_id=cur_tid,
            command=cur_cmd,
            argument=full_arg,
            category=cat,
            category_reason=reason,
        )
        cur_cmd = ""
        return ev

    with log_path.open("r", encoding="utf-8", errors="replace") as fh:
        for line_no, raw_line in enumerate(fh, start=1):
            line = raw_line.rstrip("\r\n")
            if not cur_cmd and (not line.strip() or any(p.search(line) for p in _BANNER_SKIP_PATTERNS)):
                continue

            m = _HEADER_RE.match(line)
            if m:
                prev = _flush()
                if prev is not None:
                    yield prev
                cur_ts, tid_s, cur_cmd, first_arg = m.groups()
                cur_tid = int(tid_s)
                cur_line_start = line_no
                cur_arg_lines = [first_arg]
                continue

            mb = _BARE_HEADER_RE.match(line)
            if mb:
                prev = _flush()
                if prev is not None:
                    yield prev
                cur_ts, tid_s, cur_cmd = mb.groups()
                cur_tid = int(tid_s)
                cur_line_start = line_no
                cur_arg_lines = [""]
                continue

            if any(p.search(line) for p in _BANNER_SKIP_PATTERNS):
                prev = _flush()
                if prev is not None:
                    yield prev
                continue

            if cur_cmd:
                cur_arg_lines.append(line)
            elif line.strip():
                seq += 1
                yield RawLogEvent(
                    event_id=f"{id_prefix}_{seq:07d}",
                    source_file=label,
                    line_start=line_no,
                    timestamp_utc="",
                    thread_id=0,
                    command="UNKNOWN",
                    argument=line,
                    category="unclassified",
                    category_reason="orphan_non_header_line",
                )

    last = _flush()
    if last is not None:
        yield last
