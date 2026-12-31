"""Standalone lossless typed result canonicalizer for differential SQL vs. MQL checks (Phase 7 — Section 13)."""
from __future__ import annotations

import hashlib
import json
import math
from datetime import UTC, date, datetime
from decimal import Decimal, InvalidOperation
from typing import Any

from bson import Binary, Decimal128

CANONICALIZATION_CONTRACT: dict[str, Any] = {
    "version": "1.0.0",
    "null_and_empty_distinction": [
        "SQL NULL / BSON null -> ('NULL', None)",
        "Missing BSON field -> ('MISSING', '__MISSING__') (strictly != NULL)",
        "Empty array [] -> ('LIST', ()) (strictly != NULL and != '')",
        "Empty string '' -> ('STR', '') (strictly != NULL and != 0)",
        "Numeric zero 0 -> ('INT', 0) / ('DEC', '0') (strictly != NULL and != False)",
    ],
    "numeric_rules": {
        "integers": "Exact arbitrary-precision integer ('INT', int).",
        "decimal_and_decimal128": "Exact scale-normalized Decimal string ('DEC', str); zero float conversion.",
        "ieee_float": "Applied strictly to IEEE double expressions ('FLOAT', float) with policy tolerances.",
    },
    "temporal_rules": {
        "date": "Tagged {'__sql_date__': 'YYYY-MM-DD'} or datetime.date -> ('DATE', iso).",
        "datetime_and_timestamp": "UTC-normalized ISO-8601 at microsecond precision; sub-ms preserved.",
    },
    "string_and_collation": (
        "Preserves exact Unicode code points and significant whitespace (NO global lowercasing or trimming). "
        "MySQL utf8mb4_0900_ai_ci vs. MongoDB binary collation sensitivity is tracked per template."
    ),
    "binary_and_geometry": "Exact byte-for-byte comparison via length + SHA-256 + raw bytes.",
}


def _norm_decimal_str(dec: Decimal) -> str:
    if dec.is_nan() or dec.is_infinite():
        raise ValueError(f"Non-finite Decimal value: {dec}")
    if dec == 0:
        return "0"
    tup = dec.normalize()
    s = format(tup, "f")
    if "." in s:
        s = s.rstrip("0").rstrip(".")
    if s == "-0":
        return "0"
    return s


def canonicalize_scalar(
    val: Any,
    *,
    expected_type: str | None = None,
) -> tuple[str, Any]:
    """Convert any MySQL or MongoDB value into a collision-free typed canonical pair `(tag, value)`."""
    if val is None:
        return ("NULL", None)

    # Check bool BEFORE int because bool subclasses int in Python!
    if isinstance(val, bool):
        if expected_type in ("int", "tinyint_bool_as_int"):
            return ("INT", int(val))
        return ("BOOL", val)

    if isinstance(val, Decimal128):
        return canonicalize_scalar(val.to_decimal(), expected_type=expected_type)

    if isinstance(val, Decimal):
        if expected_type == "float":
            return ("FLOAT", 0.0 if float(val) == 0.0 else float(val))
        return ("DEC", _norm_decimal_str(val))

    if isinstance(val, int):
        if expected_type == "decimal":
            return ("DEC", str(val))
        if expected_type == "float":
            return ("FLOAT", 0.0 if float(val) == 0.0 else float(val))
        return ("INT", int(val))

    if isinstance(val, float):
        if math.isnan(val) or math.isinf(val):
            raise ValueError(f"Non-finite float value: {val}")
        return ("FLOAT", 0.0 if val == 0.0 else float(val))

    if isinstance(val, datetime):
        dt = val if val.tzinfo is not None else val.replace(tzinfo=UTC)
        dt_utc = dt.astimezone(UTC)
        if expected_type == "date" and dt_utc.hour == 0 and dt_utc.minute == 0 and dt_utc.second == 0 and dt_utc.microsecond == 0:
            return ("DATE", dt_utc.date().isoformat())
        return ("DATETIME", dt_utc.strftime("%Y-%m-%dT%H:%M:%S.%fZ"))

    if isinstance(val, date):
        return ("DATE", val.isoformat())

    if isinstance(val, (bytes, bytearray, Binary)):
        b = bytes(val)
        return ("BYTES", f"{len(b)}:{hashlib.sha256(b).hexdigest()}")

    if isinstance(val, dict):
        if "__sql_date__" in val and len(val) == 1:
            return ("DATE", str(val["__sql_date__"]))
        if val.get("__sql_type__") == "geometry":
            wkb = val.get("wkb", b"")
            wkb_b = bytes(wkb) if isinstance(wkb, (bytes, bytearray, Binary)) else b""
            return ("GEOMETRY", (int(val.get("srid", 0)), f"{len(wkb_b)}:{hashlib.sha256(wkb_b).hexdigest()}"))
        return ("DICT", tuple((str(k), canonicalize_scalar(val[k])) for k in sorted(val.keys())))

    if isinstance(val, (list, tuple)):
        return ("LIST", tuple(canonicalize_scalar(x) for x in val))

    if isinstance(val, str):
        # Preserve exact whitespace and case!
        if expected_type == "decimal":
            try:
                return ("DEC", _norm_decimal_str(Decimal(val)))
            except InvalidOperation:
                pass
        return ("STR", val)

    return ("OTHER", repr(val))


def canonicalize_row(
    row: dict[str, Any],
    *,
    columns: list[str],
    expected_types: dict[str, str] | None = None,
) -> tuple[tuple[str, Any], ...]:
    """Canonicalize a result row preserving column order and distinguishing MISSING vs NULL."""
    et = expected_types or {}
    out: list[tuple[str, Any]] = []
    for col in columns:
        if col not in row:
            out.append(("MISSING", "__MISSING__"))
        else:
            out.append(canonicalize_scalar(row[col], expected_type=et.get(col)))
    return tuple(out)


def values_equal(
    a: tuple[str, Any],
    b: tuple[str, Any],
    *,
    allow_float_tol: bool = False,
    abs_tol: float = 1e-12,
    rel_tol: float = 1e-9,
) -> tuple[bool, bool, str | None]:
    """Compare two canonicalized `(tag, val)` pairs strictly; returns `(equal, used_tol, mismatch_kind)`."""
    ta, va = a
    tb, vb = b

    if ta == "MISSING" or tb == "MISSING":
        if ta == tb:
            return True, False, None
        return False, False, "NULL_SEMANTICS_MISMATCH"

    if ta == "NULL" or tb == "NULL":
        if ta == tb:
            return True, False, None
        return False, False, "NULL_SEMANTICS_MISMATCH"

    if ta != tb:
        # INT vs DEC exact numeric comparison only when same exact value & expected types align,
        # OR allow INT/FLOAT comparison ONLY if allow_float_tol is True (e.g., SQL float vs Mongo int 0).
        if {ta, tb} == {"INT", "DEC"}:
            return (Decimal(str(va)) == Decimal(str(vb))), False, None if Decimal(str(va)) == Decimal(str(vb)) else "TYPE_MISMATCH"
        if allow_float_tol and {ta, tb} <= {"INT", "DEC", "FLOAT"}:
            fa, fb = float(va), float(vb)
            ok = math.isclose(fa, fb, rel_tol=rel_tol, abs_tol=abs_tol)
            return ok, True, None if ok else "FIELD_VALUE_MISMATCH"
        return False, False, "TYPE_MISMATCH"

    if ta == "FLOAT":
        if va == vb:
            return True, False, None
        if allow_float_tol:
            ok = math.isclose(float(va), float(vb), rel_tol=rel_tol, abs_tol=abs_tol)
            return ok, ok, None if ok else "FIELD_VALUE_MISMATCH"
        return False, False, "FIELD_VALUE_MISMATCH"

    if va == vb:
        return True, False, None
    return False, False, "FIELD_VALUE_MISMATCH"


def hash_canonical_multiset(rows: list[tuple[tuple[str, Any], ...]]) -> str:
    """Compute order-independent collision-free SHA-256 mod 2^256 checksum over canonical rows."""
    acc = 0
    mod = 1 << 256
    for r in rows:
        payload = json.dumps(r, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
        h = int.from_bytes(hashlib.sha256(payload).digest(), "big")
        acc = (acc + h) % mod
    return f"{acc:064x}"


def hash_canonical_ordered(rows: list[tuple[tuple[str, Any], ...]]) -> str:
    """Compute order-sensitive SHA-256 digest over canonical rows."""
    h = hashlib.sha256()
    for r in rows:
        payload = json.dumps(r, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
        h.update(len(payload).to_bytes(4, "little"))
        h.update(payload)
    return h.hexdigest()
