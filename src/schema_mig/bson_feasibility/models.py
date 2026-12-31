"""Typed Pydantic contracts for Phase 5 exact BSON feasibility & document growth projection."""
from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field

BsonFeasibilityCode = Literal[
    "CURRENT_EXACT_FEASIBLE",
    "CURRENT_EXACT_INFEASIBLE",
    "GROWTH_SCENARIO_FEASIBLE",
    "GROWTH_RISK",
    "GROWTH_SCENARIO_INFEASIBLE",
    "PROJECTION_UNCERTAIN",
    "STRUCTURALLY_INFEASIBLE",
    "SEMANTICALLY_UNSUPPORTED",
    "VERIFICATION_INCOMPLETE",
]


class TypeMappingSpec(BaseModel):
    sql_type: str
    bson_type: str
    serialization_method: str
    null_behavior: str = "EXPLICIT_BSON_NULL"
    precision_behavior: str
    reversible: bool = True
    limitations: str = ""


class IdentitySpec(BaseModel):
    table: str
    pk_columns: list[str]
    is_composite: bool
    id_format: str
    collision_strategy: str = "NO_TRUNCATED_HASH_FULL_TYPED_KEY"


class DocumentSizeStats(BaseModel):
    doc_count: int = 0
    encoded_ok: int = 0
    encode_failures: int = 0
    total_bson_bytes: int = 0
    min_bytes: int = 0
    mean_bytes: float = 0.0
    median_bytes: float = 0.0
    p95_bytes: float = 0.0
    p99_bytes: float = 0.0
    max_bytes: int = 0
    largest_doc_id: str | None = None
    exceeding_hard_limit: int = 0
    approaching_advisory_limit: int = 0
    max_nesting_depth: int = 0


class CollectionBsonProfile(BaseModel):
    dataset: str
    strategy_id: str
    collection_name: str
    root_table: str
    expected_source_rows: int
    constructed_docs: int
    encoded_ok: int
    encode_failures: int
    coverage_complete: bool
    total_bson_bytes: int
    min_bytes: int
    mean_bytes: float
    median_bytes: float
    p95_bytes: float
    p99_bytes: float
    max_bytes: int
    headroom_bytes: int
    largest_doc_id: str | None = None
    exceeding_hard_limit: int
    approaching_advisory_limit: int
    max_nesting_depth: int
    source_rows_represented: int
    duplicate_source_occurrences: int
    unrepresented_source_ids: int
    unresolved_references: int
    status: BsonFeasibilityCode


class OversizedDocumentRecord(BaseModel):
    dataset: str
    strategy_id: str
    collection_name: str
    doc_id: str
    size_bytes: int
    hard_limit_bytes: int = 16_777_216
    overflow_bytes: int
    nesting_depth: int
    source_tables: list[str] = Field(default_factory=list)
    reason: str


class GrowthScenarioResult(BaseModel):
    dataset: str
    strategy_id: str
    collection_name: str
    scenario_name: str
    growth_factor: float
    payload_factor: float
    method: Literal["EXACT_CONCRETE_BSON", "ANALYTICAL_LOWER_UPPER_BOUND", "STATISTICAL_ESTIMATE"]
    provenance_tag: Literal["OBSERVED_CURRENT", "SYNTHETIC_SCENARIO", "ASSUMPTION_BOUND"]
    current_max_bytes: int
    projected_lower_bytes: int
    projected_upper_bytes: int
    projected_est_bytes: int
    headroom_vs_hard_limit_bytes: int
    max_additional_children_est: int | None = None
    reps_to_advisory_threshold: int | None = None
    reps_to_hard_limit: int | None = None
    status: BsonFeasibilityCode
    notes: str = ""


class LineageVerificationResult(BaseModel):
    dataset: str
    strategy_id: str
    complete_table_coverage: bool
    complete_column_coverage: bool
    total_source_rows_expected: int
    total_source_rows_represented: int
    duplicate_source_occurrences: int
    unrepresented_source_rows: int
    unresolved_references: int
    association_tuples_reconstructible: bool
    null_relationships_preserved: bool
    unreferenced_rows_preserved: bool
    field_path_collisions: list[str] = Field(default_factory=list)
    reversible_sample_checks: int = 0
    reversible_sample_failures: int = 0
    status: Literal["PASS", "FAIL"]
    details: dict[str, Any] = Field(default_factory=dict)
