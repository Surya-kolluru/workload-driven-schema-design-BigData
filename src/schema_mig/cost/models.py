"""Typed Pydantic models for cost-model inputs, candidate scores & objective weights."""
from __future__ import annotations

import math
from typing import Literal

from pydantic import BaseModel, Field, model_validator

CandidateOption = Literal["EMBED_MANY", "EMBED_ONE", "REFERENCE", "DUPLICATED_EMBEDDING", "ASSOCIATION_COLLECTION"]
PreliminaryStatus = Literal[
    "PRELIMINARY_EMBED_PREFERENCE",
    "PRELIMINARY_REFERENCE_PREFERENCE",
    "PRELIMINARY_DUPLICATED_EMBED_PREFERENCE",
    "STRUCTURALLY_INVALID",
    "EXACT_BSON_CHECK_PENDING",
    "INSUFFICIENT_COST_EVIDENCE",
]


class ObjectiveWeights(BaseModel):
    profile_name: str = "balanced"
    lambda_read: float = 0.25
    lambda_write: float = 0.25
    lambda_duplication: float = 0.25
    lambda_storage: float = 0.25

    @model_validator(mode="after")
    def _validate_weights(self) -> ObjectiveWeights:
        vals = [self.lambda_read, self.lambda_write, self.lambda_duplication, self.lambda_storage]
        if any(not math.isfinite(v) for v in vals):
            raise ValueError(f"Weights must be finite numbers, got {vals}")
        if any(v < 0.0 for v in vals):
            raise ValueError(f"Negative objective weights are forbidden: {vals}")
        s = sum(vals)
        if abs(s - 1.0) > 1e-6:
            raise ValueError(f"Objective weights must sum to 1.0, got {s:.8f} ({vals})")
        return self


class CostCoefficients(BaseModel):
    read_embedded_base_ms: float
    read_embedded_per_kb_ms: float
    read_lookup_base_ms: float
    read_lookup_per_child_ms: float
    read_parent_only_ref_ms: float
    read_parent_only_emb_ms: float
    write_single_ref_update_ms: float
    write_dup_update_base_ms: float
    write_dup_update_per_copy_ms: float
    write_emb_child_update_base_ms: float
    write_emb_child_update_per_kb_ms: float
    write_emb_child_update_reliable: bool = False
    write_emb_child_update_fallback_ms: float = 0.7444
    write_emb_ins_del_ms: float
    write_ref_ins_del_ms: float
    assumed_bson_doc_overhead_bytes: int = 24
    assumed_bson_field_overhead_bytes: int = 8
    assumed_ref_id_bytes: int = 16
    assumed_index_entry_overhead_bytes: int = 24


class RelationshipCostInput(BaseModel):
    dataset: str
    workload_tag: str
    relationship_id: str
    parent_table: str
    child_table: str
    fk_columns: list[str]
    is_composite: bool = False
    is_self_reference: bool = False
    is_nullable: bool = False
    in_cycle: bool = False
    is_junction_child: bool = False
    parent_row_count: int
    child_row_count: int
    parent_col_count: int
    child_col_count: int
    parent_avg_payload_bytes: float
    child_avg_payload_bytes: float
    mean_fanout: float
    p95_fanout: float
    max_fanout: int
    # Observed fitting workload counts (strictly NOT held-out!)
    direct_join_ops: int = 0
    parent_only_read_ops: int = 0
    child_only_read_ops: int = 0
    parent_update_ops: int = 0
    parent_dup_update_ops: int | None = None
    child_insert_ops: int = 0
    child_update_ops: int = 0
    child_delete_ops: int = 0
    fk_column_update_ops: int = 0
    updated_column_freqs: dict[str, int] = Field(default_factory=dict)
    selectivity_hint: float | None = None
    unreliable_selectivity_flagged: bool = False


class CandidateCostBreakdown(BaseModel):
    dataset: str
    workload_tag: str
    relationship_id: str
    parent_table: str
    child_table: str
    candidate_option: CandidateOption
    structurally_valid: bool = True
    invalid_reason: str | None = None
    # Raw component estimates (explicit units!)
    raw_read_proxy_ms: float
    raw_write_proxy_ms: float
    raw_duplication_bytes: float
    raw_storage_bytes: float
    # Normalized dimensionless terms [0..1]
    norm_read: float = 0.0
    norm_write: float = 0.0
    norm_duplication: float = 0.0
    norm_storage: float = 0.0
    normalization_context_id: str = "edge_local_fitting_v1"
    zero_denom_flags: list[str] = Field(default_factory=list)
    total_weighted_score: float = 0.0
    weight_profile: str = "balanced"
    provenance_tag: str = "MODELED_PROXY_FROM_FITTING_WORKLOAD"
    assumptions: list[str] = Field(default_factory=list)


class GlobalSchemaCostContract(BaseModel):
    """Interface contract for Phase 5 whole-schema optimization (NOT an optimizer)."""
    contract_version: str = "1.0.0"
    dataset: str
    workload_tag: str
    normalization_context_id: str
    collection_roots: list[str]
    document_access_paths: list[str]
    nested_embedding_chains: list[list[str]]
    shared_collection_reads: list[str]
    deduplicated_multi_traversal_queries: bool = True
    cumulative_payload_bytes_by_root: dict[str, float] = Field(default_factory=dict)
    bson_hard_limit_bytes: int = 16_777_216
    frozen_scale_parameters: dict[str, float] = Field(default_factory=dict)
