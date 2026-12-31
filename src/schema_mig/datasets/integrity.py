"""Cryptographic integrity, ZIP safety, SQL script safety, and canonical checksums."""
from __future__ import annotations

import hashlib
import pathlib
import re
import zipfile
from collections.abc import Iterable
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from typing import Any

FORBIDDEN_SQL_PATTERNS = [
    (re.compile(r"\bCREATE\s+USER\b", re.IGNORECASE), "CREATE USER"),
    (re.compile(r"\bALTER\s+USER\b", re.IGNORECASE), "ALTER USER"),
    (re.compile(r"\bGRANT\s+", re.IGNORECASE), "GRANT"),
    (re.compile(r"\bINTO\s+OUTFILE\b", re.IGNORECASE), "INTO OUTFILE"),
    (re.compile(r"\bINTO\s+DUMPFILE\b", re.IGNORECASE), "INTO DUMPFILE"),
    (re.compile(r"\bLOAD\s+DATA\b", re.IGNORECASE), "LOAD DATA"),
    (re.compile(r"\bLOAD_FILE\s*\(", re.IGNORECASE), "LOAD_FILE()"),
]


def sha256_file(path: pathlib.Path, chunk_size: int = 1024 * 1024) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        while True:
            chunk = fh.read(chunk_size)
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest()


def verify_sha256(path: pathlib.Path, expected_hex: str) -> None:
    actual = sha256_file(path)
    if actual.lower() != expected_hex.lower():
        raise ValueError(f"SHA-256 mismatch for {path.name}: expected={expected_hex}, actual={actual}")


def validate_zip_members(zip_path: pathlib.Path) -> list[str]:
    bad: list[tuple[str, str]] = []
    with zipfile.ZipFile(zip_path, "r") as zf:
        names = zf.namelist()
        for n in names:
            norm = n.replace("\\", "/")
            if norm.startswith("/") or ":" in norm.split("/")[0]:
                bad.append(("ABS_OR_DRIVE", n))
            if ".." in pathlib.PurePosixPath(norm).parts:
                bad.append(("TRAVERSAL", n))
    if bad:
        raise ValueError(f"Unsafe ZIP entries detected in {zip_path.name}: {bad[:10]}")
    return names


def scan_sql_safety(sql_text: str) -> list[str]:
    """Return list of dangerous SQL constructs found (excluding pure SQL comment lines)."""
    findings: list[str] = []
    in_block = False
    for line_no, raw_line in enumerate(sql_text.splitlines(), 1):
        line = raw_line.strip()
        if in_block:
            if "*/" in line:
                in_block = False
            continue
        if line.startswith("/*") and not line.startswith("/*!"):
            if "*/" not in line:
                in_block = True
            continue
        if line.startswith(("--", "#")) or not line:
            continue
        for pat, label in FORBIDDEN_SQL_PATTERNS:
            if pat.search(line):
                findings.append(f"line {line_no}: {label}")
    return findings


def canonicalize_value(val: Any) -> str:
    """Canonical deterministic string form for streaming row/table fingerprinting."""
    if val is None:
        return "<NULL>"
    if isinstance(val, bool):
        return "1" if val else "0"
    if isinstance(val, int):
        return str(val)
    if isinstance(val, Decimal):
        s = format(val, "f")
        if "." in s:
            s = s.rstrip("0").rstrip(".")
        return s if s not in ("", "-0") else "0"
    if isinstance(val, float):
        return f"{val:.10g}"
    if isinstance(val, datetime):
        return val.isoformat(sep=" ", timespec="microseconds")
    if isinstance(val, date):
        return val.isoformat()
    if isinstance(val, (time, timedelta)):
        return str(val)
    if isinstance(val, (bytes, bytearray, memoryview)):
        return "0x" + bytes(val).hex()
    return str(val).replace("\r\n", "\n").replace("\r", "\n")


def compute_streaming_table_checksum(rows: Iterable[tuple[Any, ...]]) -> tuple[int, str]:
    """Order-dependent SHA-256 over canonicalized rows (caller orders by PK).

    Note: Uses legacy ``canonicalize_value`` for Phase 2 backward compatibility.
    For collision-free typed canonicalization (where SQL NULL cannot collide with
    the literal string ``"<NULL>"``), use ``compute_typed_multiset_checksum``.
    """
    h = hashlib.sha256()
    count = 0
    for row in rows:
        count += 1
        line = "\x1f".join(canonicalize_value(v) for v in row) + "\x1e"
        h.update(line.encode("utf-8", errors="surrogatepass"))
    return count, h.hexdigest()


def canonicalize_value_typed(val: Any) -> str:
    """Collision-free, type-tagged canonical string representation.

    Type tags prevent cross-type collisions (e.g., SQL NULL vs. string "<NULL>",
    bool vs. int vs. string digits, raw bytes vs. hex strings):
    - ``N:``   SQL NULL
    - ``B:1`` / ``B:0``  boolean
    - ``I:<n>`` integer
    - ``D:<n>`` Decimal (normalized trailing fractional zeros; ``-0`` -> ``0``)
    - ``F:<v>`` float (``NaN``, ``+Inf``, ``-Inf``, or ``%.10g`` normalized)
    - ``DT:<iso>`` datetime (microsecond precision)
    - ``DA:<iso>`` date
    - ``TM:<str>`` time / timedelta
    - ``X:<hex>`` bytes / bytearray / memoryview
    - ``S:<len>:<text>`` UTF-8 string (CRLF/CR normalized to LF; length-prefixed)

    Guarantees logical canonical equivalence under the documented numeric,
    floating-point, and line-ending normalizations — NOT raw byte-for-byte
    storage identity.
    """
    import math

    if val is None:
        return "N:"
    if isinstance(val, bool):
        return "B:1" if val else "B:0"
    if isinstance(val, int):
        return f"I:{val}"
    if isinstance(val, Decimal):
        s = format(val, "f")
        if "." in s:
            s = s.rstrip("0").rstrip(".")
        if s in ("", "-0"):
            s = "0"
        return f"D:{s}"
    if isinstance(val, float):
        if math.isnan(val):
            return "F:NaN"
        if math.isinf(val):
            return "F:+Inf" if val > 0 else "F:-Inf"
        if val == 0.0:
            return "F:0"
        return f"F:{val:.10g}"
    if isinstance(val, datetime):
        return "DT:" + val.isoformat(sep=" ", timespec="microseconds")
    if isinstance(val, date):
        return "DA:" + val.isoformat()
    if isinstance(val, (time, timedelta)):
        return "TM:" + str(val)
    if isinstance(val, (bytes, bytearray, memoryview)):
        return "X:" + bytes(val).hex()
    text = str(val).replace("\r\n", "\n").replace("\r", "\n")
    return f"S:{len(text)}:{text}"


_MOD_256 = 1 << 256


def compute_typed_multiset_checksum(rows: Iterable[tuple[Any, ...]]) -> tuple[int, str]:
    """O(1)-RAM order-independent multiset fingerprint using typed canonicalization.

    Each row is encoded with ``canonicalize_value_typed`` (length-prefixed fields
    with unambiguous type tags) and hashed with SHA-256. Row hashes are summed
    modulo 2^256 for a deterministic, commutative table fingerprint.
    """
    total = 0
    count = 0
    for row in rows:
        count += 1
        encoded = "|".join(canonicalize_value_typed(v) for v in row)
        row_digest = hashlib.sha256(encoded.encode("utf-8", errors="surrogatepass")).digest()
        total = (total + int.from_bytes(row_digest, "big")) % _MOD_256
    return count, f"{total:064x}"
