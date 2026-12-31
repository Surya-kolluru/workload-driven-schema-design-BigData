"""Bounded host resource monitor enforcing disk/RAM guardrails during benchmarks (Phase 8 — Sections 9, 33)."""
from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

import psutil


def sample_resources(tag: str = "trial") -> dict[str, Any]:
    vm = psutil.virtual_memory()
    c_disk = psutil.disk_usage("C:\\")
    d_disk = psutil.disk_usage("D:\\")
    return {
        "timestamp_utc": datetime.now(UTC).isoformat(),
        "tag": tag,
        "cpu_pct": psutil.cpu_percent(interval=None),
        "ram_total_gb": round(vm.total / (1024**3), 3),
        "ram_free_gb": round(vm.available / (1024**3), 3),
        "ram_used_pct": vm.percent,
        "c_free_gb": round(c_disk.free / (1024**3), 3),
        "d_free_gb": round(d_disk.free / (1024**3), 3),
    }


def enforce_resource_guardrails(*, min_free_disk_gb: float = 10.0, min_free_ram_gb: float = 1.0) -> dict[str, Any]:
    s = sample_resources("guardrail_check")
    if s["c_free_gb"] < min_free_disk_gb:
        raise RuntimeError(f"RESOURCE_SAFETY_THRESHOLD_VIOLATION: C: free {s['c_free_gb']} GB < {min_free_disk_gb} GB")
    if s["d_free_gb"] < min_free_disk_gb:
        raise RuntimeError(f"RESOURCE_SAFETY_THRESHOLD_VIOLATION: D: free {s['d_free_gb']} GB < {min_free_disk_gb} GB")
    if s["ram_free_gb"] < min_free_ram_gb:
        raise RuntimeError(f"RESOURCE_SAFETY_THRESHOLD_VIOLATION: RAM free {s['ram_free_gb']} GB < {min_free_ram_gb} GB")
    return s
