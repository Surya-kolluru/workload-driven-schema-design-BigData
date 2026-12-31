"""Exact BSON document sizing & nesting-depth verification using PyMongo's BSON encoder."""
from __future__ import annotations

import math
import random
from typing import Any

from bson import BSON

from schema_mig.bson_feasibility.models import DocumentSizeStats
from schema_mig.bson_feasibility.type_mapping import SHARED_CODEC_OPTIONS

HARD_BSON_LIMIT_BYTES = 16_777_216  # 16 MiB = 16 * 1024 * 1024
MAX_NESTING_DEPTH = 100
DEFAULT_ADVISORY_BYTES = 13_421_772  # 80% assumption


def compute_nesting_depth(obj: Any, _depth: int = 0) -> int:
    """Compute exact BSON nesting depth of a document (root keys at depth 0)."""
    if isinstance(obj, dict):
        if not obj:
            return _depth
        return max(compute_nesting_depth(v, _depth + 1) for v in obj.values())
    if isinstance(obj, list):
        if not obj:
            return _depth
        return max(compute_nesting_depth(v, _depth + 1) for v in obj)
    return _depth


def encode_exact_bson_bytes(document: dict[str, Any]) -> tuple[int, int]:
    """Encode document using shared UTC CodecOptions and return (exact_bytes, nesting_depth)."""
    encoded = BSON.encode(document, codec_options=SHARED_CODEC_OPTIONS)
    depth = compute_nesting_depth(document)
    return len(encoded), depth


def check_bson_boundary(size_bytes: int, nesting_depth: int, *, hard_limit: int = HARD_BSON_LIMIT_BYTES, max_depth: int = MAX_NESTING_DEPTH) -> tuple[bool, str | None]:
    if size_bytes > hard_limit:
        return False, f"BSON_HARD_LIMIT_EXCEEDED: {size_bytes} > {hard_limit}"
    if nesting_depth > max_depth:
        return False, f"BSON_NESTING_DEPTH_EXCEEDED: {nesting_depth} > {max_depth}"
    return True, None


class StreamingSizeAccumulator:
    """Bounded-memory exact min/max/sum/count + deterministic reservoir percentile estimator."""

    def __init__(self, *, reservoir_size: int = 4096, advisory_bytes: int = DEFAULT_ADVISORY_BYTES, hard_limit: int = HARD_BSON_LIMIT_BYTES, seed: int = 20261229) -> None:
        self.reservoir_size = reservoir_size
        self.advisory_bytes = advisory_bytes
        self.hard_limit = hard_limit
        self._rng = random.Random(seed)
        self._sample: list[int] = []
        self.doc_count = 0
        self.encoded_ok = 0
        self.encode_failures = 0
        self.total_bson_bytes = 0
        self.min_bytes: int | None = None
        self.max_bytes = 0
        self.largest_doc_id: str | None = None
        self.exceeding_hard_limit = 0
        self.approaching_advisory_limit = 0
        self.max_nesting_depth = 0

    def add(self, size_bytes: int, nesting_depth: int, doc_id_str: str, *, ok: bool = True) -> None:
        self.doc_count += 1
        if not ok:
            self.encode_failures += 1
            return
        self.encoded_ok += 1
        self.total_bson_bytes += size_bytes
        if self.min_bytes is None or size_bytes < self.min_bytes:
            self.min_bytes = size_bytes
        if size_bytes >= self.max_bytes:
            self.max_bytes = size_bytes
            self.largest_doc_id = doc_id_str
        if size_bytes > self.hard_limit:
            self.exceeding_hard_limit += 1
        elif size_bytes >= self.advisory_bytes:
            self.approaching_advisory_limit += 1
        self.max_nesting_depth = max(self.max_nesting_depth, nesting_depth)
        # Reservoir sampling (exact when doc_count <= reservoir_size)
        if len(self._sample) < self.reservoir_size:
            self._sample.append(size_bytes)
        else:
            j = self._rng.randint(0, self.encoded_ok - 1)
            if j < self.reservoir_size:
                self._sample[j] = size_bytes

    def _pct(self, s: list[int], q: float) -> float:
        if not s:
            return 0.0
        idx = (len(s) - 1) * q
        lo = math.floor(idx)
        hi = math.ceil(idx)
        if lo == hi:
            return float(s[lo])
        return s[lo] + (s[hi] - s[lo]) * (idx - lo)

    def finalize(self) -> DocumentSizeStats:
        s = sorted(self._sample)
        return DocumentSizeStats(
            doc_count=self.doc_count,
            encoded_ok=self.encoded_ok,
            encode_failures=self.encode_failures,
            total_bson_bytes=self.total_bson_bytes,
            min_bytes=self.min_bytes if self.min_bytes is not None else 0,
            mean_bytes=round(self.total_bson_bytes / self.encoded_ok, 2) if self.encoded_ok else 0.0,
            median_bytes=round(self._pct(s, 0.50), 2),
            p95_bytes=round(self._pct(s, 0.95), 2),
            p99_bytes=round(self._pct(s, 0.99), 2),
            max_bytes=self.max_bytes,
            largest_doc_id=self.largest_doc_id,
            exceeding_hard_limit=self.exceeding_hard_limit,
            approaching_advisory_limit=self.approaching_advisory_limit,
            max_nesting_depth=self.max_nesting_depth,
        )
