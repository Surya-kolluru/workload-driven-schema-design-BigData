"""Typed Pydantic contracts for Phase 9 adaptive schema re-decision (N5)."""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


class WindowProfile(BaseModel):
    episode_id: str
    window_index: int
    dataset: str
    split_role: Literal["DEV_CALIBRATION", "TEST_EVALUATION", "LIVE_EXECUTION"]
    provenance_tag: Literal[
        "NEWLY_EXECUTED_SQL_LOG",
        "PREVIOUSLY_CAPTURED_REPLAY",
        "REPLAY_EXPANDED_SYNTHETIC_LOG",
        "SYNTHETIC_DETECTOR_FIXTURE",
    ]
    start_timestamp_utc: str
    end_timestamp_utc: str
    op_count: int
    read_ops: int
    write_ops: int
    read_ratio: float
    template_counts: dict[str, int]
    relationship_counts: dict[str, int]
    true_regime: str
    true_drift_boundary: bool = False


class DriftSignal(BaseModel):
    episode_id: str
    window_index: int
    op_count: int
    min_obs_met: bool
    jsd_template: float
    abs_rw_delta: float
    jsd_relationship: float
    raw_threshold_exceeded: bool
    persistence_streak: int
    cooldown_remaining: int
    drift_confirmed: bool
    reason: str
    evaluation_latency_ms: float


class CandidateEvaluation(BaseModel):
    candidate_id: str
    dataset: str
    window_index: int
    current_logical_id: str
    current_physical_fp: str
    candidate_physical_fp: str
    physically_equivalent_to_current: bool
    structural_coherent: bool
    bson_feasible: bool
    growth_feasible: bool
    query_mutation_supported: bool
    max_projected_bson_bytes: int
    current_analytical_score: float
    candidate_analytical_score: float
    analytical_score_delta: float
    changed_relationships: dict[str, tuple[str, str]] = Field(default_factory=dict)
    decision: Literal[
        "KEEP_CURRENT_EQUIVALENT",
        "REJECT_INFEASIBLE",
        "PROCEED_TO_PROBE",
    ]
    optimization_latency_ms: float


class EmpiricalProbeResult(BaseModel):
    probe_index: int
    block_id: str
    dataset: str
    current_logical_id: str
    candidate_id: str
    probe_ops: int
    warmup_ops: int
    current_wall_ms: float
    candidate_wall_ms: float
    paired_saving_ms: float
    current_failed_ops: int
    candidate_failed_ops: int


class TransitionMeasurement(BaseModel):
    transition_id: str
    dataset: str
    source_db: str
    target_db: str
    old_logical_id: str
    new_logical_id: str
    transition_label: Literal[
        "ADAPTIVE_ECONOMIC_SWITCH",
        "FORCED_FUNCTIONAL_TRANSITION",
        "CONTROLLED_FAILURE_RECOVERY_DRILL",
    ]
    committed_writes_preserved: bool
    logical_state_equivalent: bool
    reference_integrity_ok: bool
    max_doc_bson_bytes: int
    root_docs_migrated: int
    reconstruction_s: float
    transformation_s: float
    target_load_s: float
    index_creation_s: float
    verification_s: float
    cutover_s: float
    total_transition_s: float
    service_interruption_s: float
    active_db_after: str
    status: Literal["PASS", "ROLLED_BACK_SAFELY", "FAIL"]


class BreakEvenResult(BaseModel):
    dataset: str
    current_logical_id: str
    candidate_id: str
    planning_horizon_windows: int
    l_current_median_ms: float
    l_candidate_median_ms: float
    g_nominal_ms_per_window: float
    g_conservative_ms_per_window: float
    migration_cost_m_ms: float
    switching_overhead_o_ms: float
    break_even_nominal_windows: int | str
    break_even_conservative_windows: int | str
    net_benefit_nominal_by_horizon_ms: dict[str, float]
    net_benefit_conservative_by_horizon_ms: dict[str, float]
    decision: Literal["SWITCH_APPROVED", "KEEP_CURRENT_BREAK_EVEN_REJECTED"]
    rationale: str


class EpisodeStepRecord(BaseModel):
    episode_id: str
    policy: Literal["STATIC", "DRIFT_ONLY_SWITCH", "FULL_ADAPTIVE", "FULL_ADAPTIVE_NO_COOLDOWN"]
    window_index: int
    active_schema: str
    drift_confirmed: bool
    candidate_evaluated: bool
    switch_triggered: bool
    switch_accepted: bool
    measured_window_wall_ms: float | None = None
    step_overhead_ms: float = 0.0
    notes: str = ""
