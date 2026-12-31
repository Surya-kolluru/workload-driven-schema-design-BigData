"""Typed Pydantic models for Phase 5 global schema optimization."""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

SchemaAction = Literal[
    "REFERENCE",
    "EMBED_ONE",
    "EMBED_MANY",
    "DUPLICATED_EMBEDDING",
    "ASSOCIATION_COLLECTION",
]
ConfidenceLevel = Literal["HIGH", "MEDIUM", "LOW_EXTRAPOLATED"]


class SearchConfig(BaseModel):
    seed: int = 20261229
    beam_width: int = 12
    max_iterations: int = 30
    max_evaluated_states: int = 800
    time_limit_seconds: float = 60.0
    max_exact_finalists: int = 8
    allow_duplicated_embedding: bool = True
    allow_embed_one: bool = True
    allow_embed_many: bool = True
    hard_bson_limit_bytes: int = 16_777_216
    max_nesting_depth: int = 100
    advisory_safety_ratio: float = 0.80
    primary_growth_factor: float = 2.0


class UncertaintyEnvelope(BaseModel):
    read_low_ms: float
    read_high_ms: float
    write_low_ms: float
    write_high_ms: float
    total_score_low: float
    total_score_high: float
    extrapolated_relationship_count: int = 0
    unreliable_coeff_triggered: bool = False
    unreliable_selectivity_flagged: bool = False
    confidence: ConfidenceLevel = "HIGH"
    notes: list[str] = Field(default_factory=list)


class GlobalObjectiveBreakdown(BaseModel):
    dataset: str
    workload_tag: str
    strategy_id: str
    normalization_context_id: str
    raw_read_ms: float
    raw_write_ms: float
    raw_duplication_bytes: float
    raw_storage_bytes: float
    norm_read: float
    norm_write: float
    norm_duplication: float
    norm_storage: float
    zero_denom_flags: list[str] = Field(default_factory=list)
    total_weighted_score: float
    deduplicated_read_queries: int = 0
    deduplicated_write_mutations: int = 0
    exact_storage_used: bool = False
    uncertainty: UncertaintyEnvelope | None = None
    provenance_tag: str = "MODELED_GLOBAL_PROXY_FITTING_ONLY"


class DecisionChangeRecord(BaseModel):
    dataset: str
    workload_tag: str
    relationship_id: str
    parent_table: str
    child_table: str
    preliminary_phase4_option: str | None = None
    final_phase5_option: str
    changed: bool
    primary_reason: str
    constraint_code: str | None = None
    explanation: str


class RepairEvent(BaseModel):
    relationship_id: str
    original_action: str
    repaired_action: str
    constraint_code: str
    offending_collection: str
    detail: str


class TemplateAccessEvent(BaseModel):
    """Canonical query-template access event extracted from verified fitting workload logs."""

    dataset: str
    workload_tag: str
    template_fingerprint: str
    statement_type: Literal["SELECT", "INSERT", "UPDATE", "DELETE"]
    exec_count: int
    table_occurrences: list[tuple[str, str]] = Field(default_factory=list)
    traversals: list[dict[str, str]] = Field(default_factory=list)
    write_target_table: str = ""
    updated_columns: list[str] = Field(default_factory=list)
    duplicated_fields_by_rel: dict[str, list[str]] = Field(default_factory=dict)
    source_log_sha256: str | None = None
