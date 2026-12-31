"""Trial accounting, duplicate/missing trial detection, and reconciliation checks (Phase 8 — Sections 30, 35)."""
from __future__ import annotations

from typing import Any

from schema_mig.benchmark.models import ScheduledTrial, TrialTimingSummary


def validate_trial_accounting(
    scheduled: list[ScheduledTrial],
    recorded: list[TrialTimingSummary],
) -> dict[str, Any]:
    """Verify exact 1-to-1 match of distinct valid trials, zero duplicates, and non-zero timings."""
    exp_distinct = {t.trial_id for t in scheduled if not t.reused_equivalent_deployment}
    rec_ids = [r.trial_id for r in recorded]
    dup_ids = sorted({tid for tid in rec_ids if rec_ids.count(tid) > 1})
    rec_distinct = {r.trial_id for r in recorded if not r.reused_equivalent_deployment}
    missing = sorted(exp_distinct - rec_distinct)
    unexpected = sorted(rec_distinct - exp_distinct)
    invalid_trials = [r.trial_id for r in recorded if not r.valid_trial]
    zero_dur = [r.trial_id for r in recorded if r.valid_trial and r.workload_wall_ns <= 0]
    ok = (not dup_ids and not missing and not unexpected and not invalid_trials and not zero_dur)
    return {
        "status": "PASS" if ok else "FAIL",
        "expected_distinct_trials": len(exp_distinct),
        "recorded_distinct_trials": len(rec_distinct),
        "duplicate_trial_ids": dup_ids,
        "missing_trial_ids": missing[:20],
        "unexpected_trial_ids": unexpected[:20],
        "invalid_trials_count": len(invalid_trials),
        "zero_duration_valid_trials": zero_dur,
    }
