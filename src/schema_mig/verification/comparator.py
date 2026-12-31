"""Independent streaming-aware differential result comparator (Phase 7 — Sections 12, 14)."""
from __future__ import annotations

import hashlib
import json
import sqlite3
import tempfile
from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from schema_mig.verification.canonicalizer import (
    canonicalize_row,
    hash_canonical_multiset,
    hash_canonical_ordered,
    values_equal,
)
from schema_mig.verification.models import OrderingMode


@dataclass
class ComparisonReport:
    equivalent: bool
    failure_category: str | None
    expected_row_count: int
    actual_row_count: int
    expected_fingerprint: str
    actual_fingerprint: str
    matched_rows: int
    missing_rows: int
    unexpected_rows: int
    mismatched_field_values: int
    duplicate_multiplicity_diffs: int
    ordering_diffs: int
    float_tolerance_used: bool
    representative_diffs: list[dict[str, Any]] = field(default_factory=list)


def _rows_equal_with_policy(
    r1: tuple[tuple[str, Any], ...],
    r2: tuple[tuple[str, Any], ...],
    *,
    columns: list[str],
    allow_float_tol: bool,
    abs_tol: float,
    rel_tol: float,
) -> tuple[bool, bool, str | None, dict[str, Any] | None]:
    used_tol = False
    for idx, col in enumerate(columns):
        eq, tol_u, kind = values_equal(
            r1[idx],
            r2[idx],
            allow_float_tol=allow_float_tol,
            abs_tol=abs_tol,
            rel_tol=rel_tol,
        )
        if tol_u:
            used_tol = True
        if not eq:
            return False, used_tol, kind, {"column": col, "expected": r1[idx], "actual": r2[idx]}
    return True, used_tol, None, None


def _exact_multiset_bucket_key(
    row: tuple[tuple[str, Any], ...],
    *,
    float_cols: set[int],
) -> bytes:
    """Build hash key for grouping rows; exact for non-float columns, rounded bucket when float tol applies."""
    parts: list[Any] = []
    for idx, item in enumerate(row):
        if idx in float_cols and item[0] in ("FLOAT", "INT", "DEC"):
            # Coarse 1e-6 bucket ONLY to pair candidates before exact values_equal(rel_tol, abs_tol)
            parts.append(("FBUCKET", round(float(item[1]), 6)))
        else:
            parts.append(item)
    return json.dumps(parts, separators=(",", ":"), ensure_ascii=False).encode("utf-8")


def _compare_large_multiset_sqlite(
    expected_iter: Iterable[dict[str, Any]],
    actual_iter: Iterable[dict[str, Any]],
    *,
    columns: list[str],
    expected_types: dict[str, str],
    max_examples: int,
) -> ComparisonReport:
    """Disk-backed SQLite streaming multiset comparator keeping RAM bounded for large TPC-H results."""
    acc_exp = 0
    acc_act = 0
    mod = 1 << 256
    cnt_exp = 0
    cnt_act = 0
    with tempfile.TemporaryDirectory() as td:
        dbp = Path(td) / "multiset_diff.sqlite"
        conn = sqlite3.connect(str(dbp))
        try:
            conn.execute("CREATE TABLE counts (row_hash TEXT PRIMARY KEY, exp_cnt INTEGER NOT NULL, act_cnt INTEGER NOT NULL, sample TEXT NOT NULL)")
            for row in expected_iter:
                cr = canonicalize_row(row, columns=columns, expected_types=expected_types)
                payload = json.dumps(cr, separators=(",", ":"), ensure_ascii=False)
                rh = hashlib.sha256(payload.encode("utf-8")).hexdigest()
                acc_exp = (acc_exp + int(rh, 16)) % mod
                cnt_exp += 1
                conn.execute(
                    "INSERT INTO counts(row_hash, exp_cnt, act_cnt, sample) VALUES (?, 1, 0, ?) "
                    "ON CONFLICT(row_hash) DO UPDATE SET exp_cnt = exp_cnt + 1",
                    (rh, payload),
                )
            for row in actual_iter:
                cr = canonicalize_row(row, columns=columns, expected_types=expected_types)
                payload = json.dumps(cr, separators=(",", ":"), ensure_ascii=False)
                rh = hashlib.sha256(payload.encode("utf-8")).hexdigest()
                acc_act = (acc_act + int(rh, 16)) % mod
                cnt_act += 1
                conn.execute(
                    "INSERT INTO counts(row_hash, exp_cnt, act_cnt, sample) VALUES (?, 0, 1, ?) "
                    "ON CONFLICT(row_hash) DO UPDATE SET act_cnt = act_cnt + 1",
                    (rh, payload),
                )
            conn.commit()

            matched = 0
            missing = 0
            unexpected = 0
            dup_diffs = 0
            examples: list[dict[str, Any]] = []
            for _rh, ec, ac, sample in conn.execute("SELECT row_hash, exp_cnt, act_cnt, sample FROM counts"):
                matched += min(ec, ac)
                if ec != ac:
                    if ac == 0:
                        missing += ec
                    elif ec == 0:
                        unexpected += ac
                    else:
                        dup_diffs += abs(ec - ac)
                    if len(examples) < max_examples:
                        examples.append({"exp_cnt": ec, "act_cnt": ac, "row": json.loads(sample)})
        finally:
            conn.close()

    fp_exp = f"{acc_exp:064x}"
    fp_act = f"{acc_act:064x}"
    eq = (missing == 0 and unexpected == 0 and dup_diffs == 0 and cnt_exp == cnt_act)
    cat: str | None = None
    if not eq:
        if cnt_exp != cnt_act:
            cat = "ROW_COUNT_MISMATCH"
        elif dup_diffs > 0:
            cat = "DUPLICATE_MULTIPLICITY_MISMATCH"
        elif missing > 0:
            cat = "MISSING_ROW"
        else:
            cat = "UNEXPECTED_ROW"
    return ComparisonReport(
        equivalent=eq,
        failure_category=cat,
        expected_row_count=cnt_exp,
        actual_row_count=cnt_act,
        expected_fingerprint=fp_exp,
        actual_fingerprint=fp_act,
        matched_rows=matched,
        missing_rows=missing,
        unexpected_rows=unexpected,
        mismatched_field_values=0,
        duplicate_multiplicity_diffs=dup_diffs,
        ordering_diffs=0,
        float_tolerance_used=False,
        representative_diffs=examples,
    )


def compare_result_sets(
    expected_rows: list[dict[str, Any]],
    actual_rows: list[dict[str, Any]],
    *,
    columns: list[str],
    expected_types: dict[str, str] | None = None,
    ordering_mode: OrderingMode = "UNORDERED_MULTISET",
    order_by_keys: list[str] | None = None,
    allow_float_tol: bool = False,
    abs_tol: float = 1e-12,
    rel_tol: float = 1e-9,
    max_examples: int = 10,
    external_threshold: int = 25_000,
    limit_tie_pool_rows: list[dict[str, Any]] | None = None,
) -> ComparisonReport:
    """Compare SQL vs. MQL result sets deterministically under the template's ordering & type rules."""
    et = expected_types or {}
    if ordering_mode == "UNORDERED_MULTISET" and not allow_float_tol and (len(expected_rows) > external_threshold or len(actual_rows) > external_threshold):
        return _compare_large_multiset_sqlite(
            expected_rows,
            actual_rows,
            columns=columns,
            expected_types=et,
            max_examples=max_examples,
        )

    c_exp = [canonicalize_row(r, columns=columns, expected_types=et) for r in expected_rows]
    c_act = [canonicalize_row(r, columns=columns, expected_types=et) for r in actual_rows]
    n_exp = len(c_exp)
    n_act = len(c_act)

    if ordering_mode in ("ORDERED", "ORDERED_TIE_TOLERANT_LIMIT", "SCALAR_SINGLE_ROW"):
        fp_exp = hash_canonical_ordered(c_exp)
        fp_act = hash_canonical_ordered(c_act)
    else:
        fp_exp = hash_canonical_multiset(c_exp)
        fp_act = hash_canonical_multiset(c_act)

    if n_exp == 0 and n_act == 0:
        return ComparisonReport(
            equivalent=True,
            failure_category=None,
            expected_row_count=0,
            actual_row_count=0,
            expected_fingerprint=fp_exp,
            actual_fingerprint=fp_act,
            matched_rows=0,
            missing_rows=0,
            unexpected_rows=0,
            mismatched_field_values=0,
            duplicate_multiplicity_diffs=0,
            ordering_diffs=0,
            float_tolerance_used=False,
        )

    if ordering_mode == "SCALAR_SINGLE_ROW" and n_exp != n_act:
        # Specifically catch MongoDB empty array vs SQL 1-row scalar aggregate ([{SUM: NULL, COUNT: 0}])
        return ComparisonReport(
            equivalent=False,
            failure_category="AGGREGATE_MISMATCH",
            expected_row_count=n_exp,
            actual_row_count=n_act,
            expected_fingerprint=fp_exp,
            actual_fingerprint=fp_act,
            matched_rows=0,
            missing_rows=max(0, n_exp - n_act),
            unexpected_rows=max(0, n_act - n_exp),
            mismatched_field_values=0,
            duplicate_multiplicity_diffs=0,
            ordering_diffs=0,
            float_tolerance_used=False,
            representative_diffs=[{"expected": c_exp[:1], "actual": c_act[:1]}],
        )

    if ordering_mode == "ORDERED":
        return _compare_ordered(
            c_exp, c_act,
            columns=columns, fp_exp=fp_exp, fp_act=fp_act,
            allow_float_tol=allow_float_tol, abs_tol=abs_tol, rel_tol=rel_tol, max_examples=max_examples,
        )

    if ordering_mode == "ORDERED_TIE_TOLERANT_LIMIT":
        c_pool = [canonicalize_row(r, columns=columns, expected_types=et) for r in limit_tie_pool_rows] if limit_tie_pool_rows is not None else None
        return _compare_tie_tolerant_limit(
            expected_rows, actual_rows, c_exp, c_act,
            columns=columns, order_by_keys=order_by_keys or [], fp_exp=fp_exp, fp_act=fp_act,
            allow_float_tol=allow_float_tol, abs_tol=abs_tol, rel_tol=rel_tol, max_examples=max_examples,
            c_pool=c_pool,
        )

    if ordering_mode == "SCALAR_SINGLE_ROW":
        return _compare_ordered(
            c_exp, c_act,
            columns=columns, fp_exp=fp_exp, fp_act=fp_act,
            allow_float_tol=allow_float_tol, abs_tol=abs_tol, rel_tol=rel_tol, max_examples=max_examples,
        )

    return _compare_multiset(
        c_exp, c_act,
        columns=columns, expected_types=et, fp_exp=fp_exp, fp_act=fp_act,
        allow_float_tol=allow_float_tol, abs_tol=abs_tol, rel_tol=rel_tol, max_examples=max_examples,
    )


def _compare_ordered(
    c_exp: list[tuple[tuple[str, Any], ...]],
    c_act: list[tuple[tuple[str, Any], ...]],
    *,
    columns: list[str],
    fp_exp: str,
    fp_act: str,
    allow_float_tol: bool,
    abs_tol: float,
    rel_tol: float,
    max_examples: int,
) -> ComparisonReport:
    n_exp = len(c_exp)
    n_act = len(c_act)
    matched = 0
    mismatched_fields = 0
    tol_used = False
    first_cat: str | None = None
    diffs: list[dict[str, Any]] = []

    for i in range(min(n_exp, n_act)):
        ok, tu, kind, detail = _rows_equal_with_policy(
            c_exp[i], c_act[i], columns=columns,
            allow_float_tol=allow_float_tol, abs_tol=abs_tol, rel_tol=rel_tol,
        )
        if tu:
            tol_used = True
        if ok:
            matched += 1
        else:
            mismatched_fields += 1
            if first_cat is None:
                first_cat = kind
            if len(diffs) < max_examples:
                diffs.append({"row_index": i, "detail": detail, "expected_row": c_exp[i], "actual_row": c_act[i]})

    ordering_diffs = 0
    if n_exp == n_act and mismatched_fields > 0 and Counter(c_exp) == Counter(c_act):
        ordering_diffs = mismatched_fields
        first_cat = "ORDERING_MISMATCH"
    elif n_exp != n_act and first_cat is None:
        first_cat = "ROW_COUNT_MISMATCH"

    eq = (n_exp == n_act and mismatched_fields == 0)
    return ComparisonReport(
        equivalent=eq,
        failure_category=None if eq else (first_cat or "FIELD_VALUE_MISMATCH"),
        expected_row_count=n_exp,
        actual_row_count=n_act,
        expected_fingerprint=fp_exp,
        actual_fingerprint=fp_act,
        matched_rows=matched,
        missing_rows=max(0, n_exp - n_act),
        unexpected_rows=max(0, n_act - n_exp),
        mismatched_field_values=mismatched_fields,
        duplicate_multiplicity_diffs=0,
        ordering_diffs=ordering_diffs,
        float_tolerance_used=tol_used,
        representative_diffs=diffs,
    )


def _compare_tie_tolerant_limit(
    raw_exp: list[dict[str, Any]],
    raw_act: list[dict[str, Any]],
    c_exp: list[tuple[tuple[str, Any], ...]],
    c_act: list[tuple[tuple[str, Any], ...]],
    *,
    columns: list[str],
    order_by_keys: list[str],
    fp_exp: str,
    fp_act: str,
    allow_float_tol: bool,
    abs_tol: float,
    rel_tol: float,
    max_examples: int,
    c_pool: list[tuple[tuple[str, Any], ...]] | None = None,
) -> ComparisonReport:
    """Verify exact sort-key ordering while tolerating legitimate ties within equal sort-key groups."""
    n_exp = len(c_exp)
    n_act = len(c_act)
    if n_exp != n_act:
        return ComparisonReport(
            equivalent=False,
            failure_category="ROW_COUNT_MISMATCH",
            expected_row_count=n_exp,
            actual_row_count=n_act,
            expected_fingerprint=fp_exp,
            actual_fingerprint=fp_act,
            matched_rows=0,
            missing_rows=max(0, n_exp - n_act),
            unexpected_rows=max(0, n_act - n_exp),
            mismatched_field_values=0,
            duplicate_multiplicity_diffs=0,
            ordering_diffs=0,
            float_tolerance_used=False,
            representative_diffs=[{"expected_count": n_exp, "actual_count": n_act}],
        )

    key_idxs = [columns.index(k) for k in order_by_keys if k in columns]
    if not key_idxs:
        return _compare_ordered(
            c_exp, c_act,
            columns=columns, fp_exp=fp_exp, fp_act=fp_act,
            allow_float_tol=allow_float_tol, abs_tol=abs_tol, rel_tol=rel_tol, max_examples=max_examples,
        )

    # Group by canonical sort-key tuple sequence!
    # Check sort-key tuple matches at every index first (within float tolerance if applicable)
    _ = raw_exp, raw_act
    tol_used = False
    for i in range(n_exp):
        for ki in key_idxs:
            eq, tu, kind = values_equal(
                c_exp[i][ki], c_act[i][ki],
                allow_float_tol=allow_float_tol, abs_tol=abs_tol, rel_tol=rel_tol,
            )
            if tu:
                tol_used = True
            if not eq:
                return ComparisonReport(
                    equivalent=False,
                    failure_category="ORDERING_MISMATCH" if kind == "FIELD_VALUE_MISMATCH" else kind,
                    expected_row_count=n_exp,
                    actual_row_count=n_act,
                    expected_fingerprint=fp_exp,
                    actual_fingerprint=fp_act,
                    matched_rows=i,
                    missing_rows=0,
                    unexpected_rows=0,
                    mismatched_field_values=1,
                    duplicate_multiplicity_diffs=0,
                    ordering_diffs=1,
                    float_tolerance_used=tol_used,
                    representative_diffs=[{"row_index": i, "sort_col": columns[ki], "expected": c_exp[i][ki], "actual": c_act[i][ki]}],
                )

    # Within each contiguous equal sort-key run, verify multiset equivalence
    i = 0
    matched_total = 0
    while i < n_exp:
        j = i + 1
        while j < n_exp and all(
            values_equal(c_exp[i][ki], c_exp[j][ki], allow_float_tol=allow_float_tol, abs_tol=abs_tol, rel_tol=rel_tol)[0]
            for ki in key_idxs
        ):
            j += 1
        # If this is the trailing boundary group at LIMIT and a full SQL tie pool was captured, verify subset multiplicity!
        is_tail_group = (j == n_exp)
        if is_tail_group and c_pool is not None and not allow_float_tol:
            tail_pool_cnt = Counter(
                row for row in c_pool
                if all(row[ki] == c_exp[i][ki] for ki in key_idxs)
            )
            act_tail_cnt = Counter(c_act[i:j])
            if sum(act_tail_cnt.values()) == (j - i) and all(cnt <= tail_pool_cnt[k] for k, cnt in act_tail_cnt.items()):
                matched_total += (j - i)
                i = j
                continue

        sub_res = _compare_multiset(
            c_exp[i:j], c_act[i:j],
            columns=columns, expected_types={}, fp_exp=fp_exp, fp_act=fp_act,
            allow_float_tol=allow_float_tol, abs_tol=abs_tol, rel_tol=rel_tol, max_examples=max_examples,
        )
        if not sub_res.equivalent:
            return ComparisonReport(
                equivalent=False,
                failure_category=sub_res.failure_category,
                expected_row_count=n_exp,
                actual_row_count=n_act,
                expected_fingerprint=fp_exp,
                actual_fingerprint=fp_act,
                matched_rows=matched_total + sub_res.matched_rows,
                missing_rows=sub_res.missing_rows,
                unexpected_rows=sub_res.unexpected_rows,
                mismatched_field_values=sub_res.mismatched_field_values,
                duplicate_multiplicity_diffs=sub_res.duplicate_multiplicity_diffs,
                ordering_diffs=0,
                float_tolerance_used=tol_used or sub_res.float_tolerance_used,
                representative_diffs=sub_res.representative_diffs,
            )
        matched_total += (j - i)
        tol_used = tol_used or sub_res.float_tolerance_used
        i = j

    return ComparisonReport(
        equivalent=True,
        failure_category=None,
        expected_row_count=n_exp,
        actual_row_count=n_act,
        expected_fingerprint=fp_exp,
        actual_fingerprint=fp_act,
        matched_rows=matched_total,
        missing_rows=0,
        unexpected_rows=0,
        mismatched_field_values=0,
        duplicate_multiplicity_diffs=0,
        ordering_diffs=0,
        float_tolerance_used=tol_used,
    )


def _compare_multiset(
    c_exp: list[tuple[tuple[str, Any], ...]],
    c_act: list[tuple[tuple[str, Any], ...]],
    *,
    columns: list[str],
    expected_types: dict[str, str],
    fp_exp: str,
    fp_act: str,
    allow_float_tol: bool,
    abs_tol: float,
    rel_tol: float,
    max_examples: int,
) -> ComparisonReport:
    n_exp = len(c_exp)
    n_act = len(c_act)
    if not allow_float_tol:
        ce = Counter(c_exp)
        ca = Counter(c_act)
        if ce == ca:
            return ComparisonReport(
                equivalent=True,
                failure_category=None,
                expected_row_count=n_exp,
                actual_row_count=n_act,
                expected_fingerprint=fp_exp,
                actual_fingerprint=fp_act,
                matched_rows=n_exp,
                missing_rows=0,
                unexpected_rows=0,
                mismatched_field_values=0,
                duplicate_multiplicity_diffs=0,
                ordering_diffs=0,
                float_tolerance_used=False,
            )
        matched = sum((ce & ca).values())
        only_exp = ce - ca
        only_act = ca - ce
        missing = sum(only_exp.values())
        unexpected = sum(only_act.values())
        shared_keys = set(ce.keys()) & set(ca.keys())
        dup_diffs = sum(abs(ce[k] - ca[k]) for k in shared_keys if ce[k] != ca[k])

        cat = "ROW_COUNT_MISMATCH" if n_exp != n_act else ("DUPLICATE_MULTIPLICITY_MISMATCH" if dup_diffs > 0 else "FIELD_VALUE_MISMATCH")
        # Distinguish NULL_SEMANTICS_MISMATCH / TYPE_MISMATCH on single pair diffs
        ex_list = list(only_exp.elements())
        ac_list = list(only_act.elements())
        if len(ex_list) == len(ac_list) and len(ex_list) >= 1 and cat == "FIELD_VALUE_MISMATCH":
            _, _, sub_kind, _ = _rows_equal_with_policy(
                ex_list[0], ac_list[0], columns=columns, allow_float_tol=False, abs_tol=abs_tol, rel_tol=rel_tol
            )
            if sub_kind in ("NULL_SEMANTICS_MISMATCH", "TYPE_MISMATCH"):
                cat = sub_kind

        diffs: list[dict[str, Any]] = []
        for idx in range(min(max_examples, max(len(ex_list), len(ac_list)))):
            diffs.append({
                "expected": ex_list[idx] if idx < len(ex_list) else None,
                "actual": ac_list[idx] if idx < len(ac_list) else None,
            })
        return ComparisonReport(
            equivalent=False,
            failure_category=cat,
            expected_row_count=n_exp,
            actual_row_count=n_act,
            expected_fingerprint=fp_exp,
            actual_fingerprint=fp_act,
            matched_rows=matched,
            missing_rows=missing,
            unexpected_rows=unexpected,
            mismatched_field_values=len(ex_list) if n_exp == n_act and dup_diffs == 0 else 0,
            duplicate_multiplicity_diffs=dup_diffs,
            ordering_diffs=0,
            float_tolerance_used=False,
            representative_diffs=diffs,
        )

    # Greedy exact/tolerance bipartite pairing for multiset with IEEE float tolerances
    used = [False] * n_act
    matched = 0
    tol_used = False
    unmatched_exp: list[tuple[tuple[str, Any], ...]] = []
    _ = expected_types
    for er in c_exp:
        found_idx = -1
        for j, ar in enumerate(c_act):
            if used[j]:
                continue
            ok, tu, _, _ = _rows_equal_with_policy(
                er, ar, columns=columns, allow_float_tol=True, abs_tol=abs_tol, rel_tol=rel_tol
            )
            if ok:
                found_idx = j
                if tu:
                    tol_used = True
                break
        if found_idx >= 0:
            used[found_idx] = True
            matched += 1
        else:
            unmatched_exp.append(er)

    unmatched_act = [c_act[j] for j in range(n_act) if not used[j]]
    eq = (not unmatched_exp and not unmatched_act)
    cat_f: str | None = None
    diffs_f: list[dict[str, Any]] = []
    if not eq:
        cat_f = "ROW_COUNT_MISMATCH" if n_exp != n_act else "FIELD_VALUE_MISMATCH"
        for idx in range(min(max_examples, max(len(unmatched_exp), len(unmatched_act)))):
            diffs_f.append({
                "expected": unmatched_exp[idx] if idx < len(unmatched_exp) else None,
                "actual": unmatched_act[idx] if idx < len(unmatched_act) else None,
            })
    return ComparisonReport(
        equivalent=eq,
        failure_category=cat_f,
        expected_row_count=n_exp,
        actual_row_count=n_act,
        expected_fingerprint=fp_exp,
        actual_fingerprint=fp_act,
        matched_rows=matched,
        missing_rows=len(unmatched_exp),
        unexpected_rows=len(unmatched_act),
        mismatched_field_values=len(unmatched_exp) if n_exp == n_act else 0,
        duplicate_multiplicity_diffs=0,
        ordering_diffs=0,
        float_tolerance_used=tol_used,
        representative_diffs=diffs_f,
    )
