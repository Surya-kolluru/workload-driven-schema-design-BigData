"""Structured mismatch recording, failure taxonomy, and correction audit log (Phase 7 — Section 23)."""
from __future__ import annotations

import json
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from schema_mig.verification.models import (
    FAILURE_CATEGORIES,
    DifferentialCaseResult,
    MismatchRecord,
)


def _utc_now() -> str:
    return datetime.now(UTC).isoformat()


def build_mismatch_records(results: list[DifferentialCaseResult]) -> list[MismatchRecord]:
    """Extract structured mismatch records from differential execution results (zero silent drops)."""
    out: list[MismatchRecord] = []
    seq = 1
    for r in results:
        if r.status == "EQUIVALENT" or r.status == "INFEASIBLE_EXCLUDED":
            continue
        cat = r.failure_category or (
            "SQL_EXECUTION_ERROR"
            if r.status == "SQL_ERROR"
            else ("MQL_EXECUTION_ERROR" if r.status == "MQL_ERROR" else ("UNSUPPORTED_SEMANTIC_BEHAVIOR" if r.status == "UNSUPPORTED" else "FIELD_VALUE_MISMATCH"))
        )
        if cat not in FAILURE_CATEGORIES:
            cat = "FIELD_VALUE_MISMATCH"
        final_status: Any = "DOCUMENTED_LIMITATION" if r.status == "UNSUPPORTED" else "OPEN"
        out.append(
            MismatchRecord(
                failure_id=f"FAIL-{seq:05d}",
                detected_at_utc=_utc_now(),
                failure_category=cat,
                dataset=r.dataset,
                strategy_id=r.strategy_id,
                logical_id=r.logical_id,
                template_id=r.template_id,
                case_id=r.case_id,
                sql_sha256=r.sql_sha256,
                mql_sha256=r.mql_sha256,
                parameters={},
                expected_sample=r.representative_diffs[:2] if r.representative_diffs else None,
                actual_sample=r.error_detail,
                root_cause=r.error_detail or f"Detected {cat} during differential verification",
                final_status=final_status,
            )
        )
        seq += 1
    return out


def write_mismatch_jsonl(path: Path, records: list[MismatchRecord]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = [json.dumps(r.model_dump(), ensure_ascii=False) for r in records]
    path.write_text("\n".join(lines) + ("\n" if lines else ""), encoding="utf-8")


def summarize_failure_categories(records: list[MismatchRecord]) -> dict[str, int]:
    counts = Counter(r.failure_category for r in records)
    return {cat: int(counts.get(cat, 0)) for cat in FAILURE_CATEGORIES}
