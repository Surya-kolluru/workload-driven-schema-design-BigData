"""Causal online workload-drift detector (JSD, R/W ratio change, relationship divergence, persistence, cooldown)."""
from __future__ import annotations

import math
import time
from collections import Counter

from schema_mig.adaptive.models import DriftSignal, WindowProfile


class TemporalLeakageError(PermissionError):
    """Raised whenever future workload information is accessed or non-causal ordering is violated."""


def _normalize_dist(counts: dict[str, int]) -> dict[str, float]:
    total = sum(v for v in counts.values() if v > 0)
    if total <= 0:
        return {}
    return {k: v / total for k, v in counts.items() if v > 0}


def compute_js_divergence(p_counts: dict[str, int], q_counts: dict[str, int]) -> float:
    """Symmetric base-2 Jensen-Shannon divergence bounded cleanly in [0.0, 1.0]."""
    p = _normalize_dist(p_counts)
    q = _normalize_dist(q_counts)
    if not p and not q:
        return 0.0
    if not p or not q:
        return 1.0
    keys = set(p) | set(q)
    js = 0.0
    for k in keys:
        pk = p.get(k, 0.0)
        qk = q.get(k, 0.0)
        mk = 0.5 * (pk + qk)
        if pk > 0.0 and mk > 0.0:
            js += 0.5 * pk * math.log2(pk / mk)
        if qk > 0.0 and mk > 0.0:
            js += 0.5 * qk * math.log2(qk / mk)
    # Clamp floating-point rounding near boundaries [0.0, 1.0]
    return max(0.0, min(1.0, round(js, 8)))


def compute_rw_delta(baseline_read_ratio: float, current_read_ratio: float) -> float:
    return round(abs(float(current_read_ratio) - float(baseline_read_ratio)), 8)


def merge_window_counts(windows: list[WindowProfile]) -> tuple[dict[str, int], dict[str, int], float]:
    """Aggregate past/baseline windows safely into reference distributions."""
    tpl: Counter[str] = Counter()
    rel: Counter[str] = Counter()
    tot_r = 0
    tot_ops = 0
    for w in windows:
        tpl.update(w.template_counts)
        rel.update(w.relationship_counts)
        tot_r += w.read_ops
        tot_ops += w.op_count
    rr = tot_r / max(1, tot_ops)
    return dict(tpl), dict(rel), rr


class CausalDriftDetector:
    """Stateful causal window-by-window drift detector with strict no-future-leakage checks."""

    def __init__(
        self,
        *,
        jsd_template_threshold: float,
        rw_ratio_delta_threshold: float,
        jsd_relationship_threshold: float,
        persistence_windows: int = 2,
        cooldown_windows: int = 2,
        min_observations_per_window: int = 30,
    ) -> None:
        self.jsd_template_threshold = float(jsd_template_threshold)
        self.rw_ratio_delta_threshold = float(rw_ratio_delta_threshold)
        self.jsd_relationship_threshold = float(jsd_relationship_threshold)
        self.persistence_windows = int(persistence_windows)
        self.cooldown_windows = int(cooldown_windows)
        self.min_observations_per_window = int(min_observations_per_window)

        self.baseline_templates: dict[str, int] | None = None
        self.baseline_rels: dict[str, int] | None = None
        self.baseline_read_ratio: float | None = None
        self.last_seen_window_index: int = -1
        self.last_seen_end_utc: str | None = None
        self.persistence_streak: int = 0
        self.cooldown_remaining: int = 0

    def reset_baseline(self, window: WindowProfile) -> None:
        self.baseline_templates = dict(window.template_counts)
        self.baseline_rels = dict(window.relationship_counts)
        self.baseline_read_ratio = float(window.read_ratio)
        self.persistence_streak = 0

    def trigger_cooldown(self) -> None:
        self.cooldown_remaining = self.cooldown_windows
        self.persistence_streak = 0

    def observe_window(
        self,
        window: WindowProfile,
        *,
        authorized_max_window_index: int | None = None,
    ) -> DriftSignal:
        t0 = time.perf_counter_ns()

        # Strict causal anti-leakage verification
        if authorized_max_window_index is not None and window.window_index > authorized_max_window_index:
            raise TemporalLeakageError(
                f"FUTURE_WINDOW_LEAKAGE: window {window.window_index} > authorized {authorized_max_window_index}"
            )
        if window.window_index <= self.last_seen_window_index:
            raise TemporalLeakageError(
                f"NON_CAUSAL_WINDOW_ORDER: window {window.window_index} <= last_seen {self.last_seen_window_index}"
            )
        if self.last_seen_end_utc is not None and window.end_timestamp_utc < self.last_seen_end_utc:
            raise TemporalLeakageError(
                f"NON_MONOTONIC_TIMESTAMP: {window.end_timestamp_utc} < {self.last_seen_end_utc}"
            )

        self.last_seen_window_index = window.window_index
        self.last_seen_end_utc = window.end_timestamp_utc

        if self.baseline_templates is None:
            self.reset_baseline(window)
            elapsed_ms = (time.perf_counter_ns() - t0) / 1e6
            return DriftSignal(
                episode_id=window.episode_id,
                window_index=window.window_index,
                op_count=window.op_count,
                min_obs_met=(window.op_count >= self.min_observations_per_window),
                jsd_template=0.0,
                abs_rw_delta=0.0,
                jsd_relationship=0.0,
                raw_threshold_exceeded=False,
                persistence_streak=0,
                cooldown_remaining=0,
                drift_confirmed=False,
                reason="BASELINE_INITIALIZED",
                evaluation_latency_ms=round(elapsed_ms, 4),
            )

        min_obs_ok = window.op_count >= self.min_observations_per_window
        jsd_t = compute_js_divergence(self.baseline_templates, window.template_counts)
        rw_d = compute_rw_delta(float(self.baseline_read_ratio or 0.0), window.read_ratio)
        jsd_r = compute_js_divergence(self.baseline_rels or {}, window.relationship_counts)

        if self.cooldown_remaining > 0:
            cd_now = self.cooldown_remaining
            self.cooldown_remaining -= 1
            elapsed_ms = (time.perf_counter_ns() - t0) / 1e6
            return DriftSignal(
                episode_id=window.episode_id,
                window_index=window.window_index,
                op_count=window.op_count,
                min_obs_met=min_obs_ok,
                jsd_template=jsd_t,
                abs_rw_delta=rw_d,
                jsd_relationship=jsd_r,
                raw_threshold_exceeded=False,
                persistence_streak=0,
                cooldown_remaining=cd_now,
                drift_confirmed=False,
                reason="COOLDOWN_SUPPRESSED",
                evaluation_latency_ms=round(elapsed_ms, 4),
            )

        if not min_obs_ok:
            self.persistence_streak = 0
            elapsed_ms = (time.perf_counter_ns() - t0) / 1e6
            return DriftSignal(
                episode_id=window.episode_id,
                window_index=window.window_index,
                op_count=window.op_count,
                min_obs_met=False,
                jsd_template=jsd_t,
                abs_rw_delta=rw_d,
                jsd_relationship=jsd_r,
                raw_threshold_exceeded=False,
                persistence_streak=0,
                cooldown_remaining=0,
                drift_confirmed=False,
                reason="INSUFFICIENT_OBSERVATIONS",
                evaluation_latency_ms=round(elapsed_ms, 4),
            )

        exceeded = (
            jsd_t >= self.jsd_template_threshold
            or rw_d >= self.rw_ratio_delta_threshold
            or jsd_r >= self.jsd_relationship_threshold
        )
        if exceeded:
            self.persistence_streak += 1
        else:
            self.persistence_streak = 0

        confirmed = self.persistence_streak >= self.persistence_windows
        reasons = []
        if jsd_t >= self.jsd_template_threshold:
            reasons.append("JSD_TEMPLATE")
        if rw_d >= self.rw_ratio_delta_threshold:
            reasons.append("RW_DELTA")
        if jsd_r >= self.jsd_relationship_threshold:
            reasons.append("JSD_REL")

        if confirmed:
            reason_str = f"CONFIRMED({'+'.join(reasons)})"
        elif exceeded:
            reason_str = f"PENDING_PERSISTENCE({self.persistence_streak}/{self.persistence_windows})"
        else:
            reason_str = "STABLE"

        elapsed_ms = (time.perf_counter_ns() - t0) / 1e6
        return DriftSignal(
            episode_id=window.episode_id,
            window_index=window.window_index,
            op_count=window.op_count,
            min_obs_met=True,
            jsd_template=jsd_t,
            abs_rw_delta=rw_d,
            jsd_relationship=jsd_r,
            raw_threshold_exceeded=exceeded,
            persistence_streak=self.persistence_streak,
            cooldown_remaining=0,
            drift_confirmed=confirmed,
            reason=reason_str,
            evaluation_latency_ms=round(elapsed_ms, 4),
        )
