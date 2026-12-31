"""Independent reconciliation & accuracy validator for Spark mining outputs.

Never feeds ledger labels into the miner; compares mined outputs AFTER mining
against raw log totals and the independent client-side execution ledger.
"""
from __future__ import annotations

from typing import Any


def reconcile_parse_audit(
    *,
    category_counts: dict[str, int],
    spark_input_workload_count: int,
    spark_parsed_count: int,
    spark_dead_letter_count: int,
    dead_letter_fail_threshold: float = 0.02,
) -> dict[str, Any]:
    """Enforce zero silent drops across raw -> classified -> parsed/dead_letter."""
    workload_c = int(category_counts.get("workload", 0))
    tx_c = int(category_counts.get("transaction_control", 0))
    admin_c = int(category_counts.get("admin", 0))
    conn_c = int(category_counts.get("connection", 0))
    ignored_c = int(category_counts.get("ignored", 0))
    unclass_c = int(category_counts.get("unclassified", 0))
    total_raw = workload_c + tx_c + admin_c + conn_c + ignored_c + unclass_c

    input_matches_workload = spark_input_workload_count == workload_c
    workload_reconciles = spark_input_workload_count == (spark_parsed_count + spark_dead_letter_count)
    dl_rate = (spark_dead_letter_count / spark_input_workload_count) if spark_input_workload_count > 0 else 0.0
    threshold_ok = dl_rate <= dead_letter_fail_threshold

    passed = input_matches_workload and workload_reconciles and threshold_ok
    return {
        "status": "PASS" if passed else "FAIL",
        "total_raw_events": total_raw,
        "category_counts": {
            "workload": workload_c,
            "transaction_control": tx_c,
            "admin": admin_c,
            "connection": conn_c,
            "ignored": ignored_c,
            "unclassified": unclass_c,
        },
        "spark_input_workload_count": spark_input_workload_count,
        "spark_parsed_count": spark_parsed_count,
        "spark_dead_letter_count": spark_dead_letter_count,
        "dead_letter_rate": round(dl_rate, 6),
        "dead_letter_fail_threshold": dead_letter_fail_threshold,
        "checks": {
            "total_raw_sum_exact": total_raw == (workload_c + tx_c + admin_c + conn_c + ignored_c + unclass_c),
            "spark_input_equals_workload": input_matches_workload,
            "workload_equals_parsed_plus_dead_letter": workload_reconciles,
            "dead_letter_within_threshold": threshold_ok,
        },
    }


def reconcile_against_ledger(
    *,
    ledger_total_ops: int,
    ledger_op_counts_by_type: dict[str, int],
    mined_parsed_count: int,
    mined_op_counts_by_type: dict[str, int],
) -> dict[str, Any]:
    """Compare Spark-mined statement counts against the independent client execution ledger."""
    # Note: MySQL general_log records executed SQL queries (may include 0 extra queries if isolated cleanly)
    exact_total = ledger_total_ops == mined_parsed_count
    type_diffs: dict[str, dict[str, int]] = {}
    all_types = sorted(set(ledger_op_counts_by_type) | set(mined_op_counts_by_type))
    for t in all_types:
        lv = int(ledger_op_counts_by_type.get(t, 0))
        mv = int(mined_op_counts_by_type.get(t, 0))
        if lv != mv:
            type_diffs[t] = {"ledger": lv, "mined": mv, "diff": mv - lv}

    return {
        "status": "PASS" if (exact_total and not type_diffs) else "MISMATCH",
        "ledger_total_ops": ledger_total_ops,
        "mined_parsed_count": mined_parsed_count,
        "exact_total_match": exact_total,
        "ledger_by_type": ledger_op_counts_by_type,
        "mined_by_type": mined_op_counts_by_type,
        "type_diffs": type_diffs,
    }
