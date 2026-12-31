"""Controlled warm-cache preparation report helpers (Phase 8 — Sections 5, 11)."""
from __future__ import annotations

from typing import Any


def describe_cache_policy(*, is_pure_read: bool, warmup_passes: int) -> dict[str, Any]:
    if is_pure_read:
        return {
            "policy": "controlled_warm_cache",
            "cold_cache_claimed": False,
            "is_pure_read": True,
            "warmup_passes": warmup_passes,
            "procedure": "Execute two untimed complete read passes on the restored immutable snapshot before timing.",
        }
    return {
        "policy": "controlled_warm_cache",
        "cold_cache_claimed": False,
        "is_pure_read": False,
        "warmup_passes": warmup_passes,
        "procedure": (
            "Restore exact verified starting snapshot, execute two untimed SELECT-only cache primer passes "
            "from the identical schedule (never mutating the measured starting state!), then measure full mixed workload."
        ),
    }
