"""Exact unclipped result-equivalence (RE) and coverage metrics (Phase 7 — Section 22)."""
from __future__ import annotations

from collections import defaultdict
from typing import Any

from schema_mig.verification.models import DifferentialCaseResult


def compute_equivalence_metrics(
    results: list[DifferentialCaseResult],
    *,
    required_count: int | None = None,
    excluded_infeasible_plans: list[str] | None = None,
    exclude_supplemental: bool = True,
) -> dict[str, Any]:
    """Compute E_q, RE = N_equivalent / N_eligible_attempted * 100, and Coverage without silent drops."""
    filtered = [r for r in results if not (exclude_supplemental and r.run_scope == "supplemental")]
    infeasible_excluded = [r for r in filtered if r.status == "INFEASIBLE_EXCLUDED"]
    required_eligible = [r for r in filtered if r.status != "INFEASIBLE_EXCLUDED"]
    eligible_attempted = [r for r in required_eligible if r.status != "NOT_EXECUTED"]
    equivalent = [r for r in eligible_attempted if r.status == "EQUIVALENT"]
    mismatches = [r for r in eligible_attempted if r.status == "MISMATCH"]
    sql_errs = [r for r in eligible_attempted if r.status == "SQL_ERROR"]
    mql_errs = [r for r in eligible_attempted if r.status == "MQL_ERROR"]
    unsupported = [r for r in eligible_attempted if r.status == "UNSUPPORTED"]
    not_executed = [r for r in required_eligible if r.status == "NOT_EXECUTED"]

    n_req = required_count if required_count is not None else len(required_eligible)
    n_att = len(eligible_attempted)
    n_eq = len(equivalent)
    re_pct = round((n_eq / n_att) * 100.0, 4) if n_att > 0 else 0.0
    cov_pct = round((n_att / n_req) * 100.0, 4) if n_req > 0 else 0.0

    # Supported deterministic subset metric reported separately alongside unclipped full RE!
    supported_attempted = [r for r in eligible_attempted if r.status != "UNSUPPORTED"]
    supported_eq = [r for r in supported_attempted if r.status == "EQUIVALENT"]
    re_supported_pct = round((len(supported_eq) / len(supported_attempted)) * 100.0, 4) if supported_attempted else 0.0

    # Diagnostic row-level totals (strictly distinguished from query-level RE!)
    sum_matched_rows = sum(r.matched_rows for r in eligible_attempted)
    sum_exp_rows = sum(r.expected_row_count for r in eligible_attempted)

    return {
        "planned_eligible_cases": n_req,
        "executed_attempted_cases": n_att,
        "equivalent_cases": n_eq,
        "mismatch_cases": len(mismatches),
        "sql_execution_errors": len(sql_errs),
        "mql_execution_errors": len(mql_errs),
        "unsupported_cases": len(unsupported),
        "unexecuted_cases": len(not_executed),
        "infeasible_excluded_cases": len(infeasible_excluded),
        "excluded_structurally_infeasible_plans": excluded_infeasible_plans or sorted({r.logical_id for r in infeasible_excluded}),
        "result_equivalence_pct": re_pct,
        "supported_result_equivalence_pct": re_supported_pct,
        "coverage_pct": cov_pct,
        "diagnostic_row_level_matched_rows": sum_matched_rows,
        "diagnostic_row_level_expected_rows": sum_exp_rows,
    }


def aggregate_metrics_by(
    results: list[DifferentialCaseResult],
    key_fields: tuple[str, ...],
    *,
    exclude_supplemental: bool = True,
) -> list[dict[str, Any]]:
    groups: dict[tuple[Any, ...], list[DifferentialCaseResult]] = defaultdict(list)
    for r in results:
        if exclude_supplemental and r.run_scope == "supplemental":
            continue
        k = tuple(getattr(r, f) for f in key_fields)
        groups[k].append(r)

    rows: list[dict[str, Any]] = []
    for k, grp in sorted(groups.items()):
        m = compute_equivalence_metrics(grp, required_count=None, exclude_supplemental=False)
        row = {f: k[i] for i, f in enumerate(key_fields)}
        row.update({
            "planned_eligible_cases": m["planned_eligible_cases"],
            "executed_cases": m["executed_attempted_cases"],
            "infeasible_excluded_cases": m["infeasible_excluded_cases"],
            "equivalent_cases": m["equivalent_cases"],
            "non_equivalent_cases": m["mismatch_cases"] + m["sql_execution_errors"] + m["mql_execution_errors"],
            "unsupported_cases": m["unsupported_cases"],
            "coverage_pct": m["coverage_pct"],
            "result_equivalence_pct": m["result_equivalence_pct"],
            "supported_result_equivalence_pct": m["supported_result_equivalence_pct"],
        })
        rows.append(row)
    return rows
