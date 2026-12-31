"""Typed Pydantic contracts and configuration loader for Phase 7 differential verification."""
from __future__ import annotations

from pathlib import Path
from typing import Any, Literal

import yaml
from pydantic import BaseModel, Field

from schema_mig.datasets.db import PROJECT_ROOT

FAILURE_CATEGORIES = (
    "SQL_EXECUTION_ERROR",
    "MQL_EXECUTION_ERROR",
    "ROW_COUNT_MISMATCH",
    "MISSING_ROW",
    "UNEXPECTED_ROW",
    "DUPLICATE_MULTIPLICITY_MISMATCH",
    "FIELD_VALUE_MISMATCH",
    "TYPE_MISMATCH",
    "NULL_SEMANTICS_MISMATCH",
    "ORDERING_MISMATCH",
    "AGGREGATE_MISMATCH",
    "JOIN_SEMANTICS_MISMATCH",
    "DUPLICATE_COPY_INCONSISTENCY",
    "REFERENCE_INTEGRITY_FAILURE",
    "UNSUPPORTED_SEMANTIC_BEHAVIOR",
    "SNAPSHOT_MISMATCH",
    "QUERY_PROVENANCE_MISMATCH",
)

EquivalenceStatus = Literal[
    "EQUIVALENT",
    "MISMATCH",
    "SQL_ERROR",
    "MQL_ERROR",
    "UNSUPPORTED",
    "INFEASIBLE_EXCLUDED",
    "NOT_EXECUTED",
]

OrderingMode = Literal["ORDERED", "ORDERED_TIE_TOLERANT_LIMIT", "UNORDERED_MULTISET", "SCALAR_SINGLE_ROW"]


class VerificationConfig(BaseModel):
    phase: str
    objective_version_expected: str
    bson_hard_limit_bytes: int = 16_777_216
    execution: dict[str, Any]
    resource_guardrails: dict[str, Any]
    numeric_tolerance_policy: dict[str, Any]
    write_verification: dict[str, Any]
    random_seeds: dict[str, int]
    artifacts_dir: str
    plots_dir: str


def load_verification_config(path: Path | None = None) -> VerificationConfig:
    p = path or (PROJECT_ROOT / "configs" / "verification.yaml")
    data = yaml.safe_load(p.read_text(encoding="utf-8"))
    return VerificationConfig(**data)


class QueryCorrespondenceRecord(BaseModel):
    template_id: str
    dataset_family: Literal["sakila", "northwind", "tpch"]
    applicable_datasets: list[str]
    sql_source_file: str
    sql_statement_hash: str
    sql_template: str
    operation_type: Literal["SELECT", "INSERT", "UPDATE", "DELETE"]
    is_supplemental: bool = False
    is_synthetic_write: bool = False
    parameters: list[str]
    parameter_types: dict[str, str]
    accessed_tables: list[str]
    required_relationships: list[str]
    expected_output_columns: list[str]
    expected_output_types: dict[str, str]
    ordering_mode: OrderingMode
    order_by_keys: list[str] = Field(default_factory=list)
    has_limit: bool = False
    has_unique_order_tiebreaker: bool = True
    duplicate_row_semantics: str
    null_behavior: str
    aggregate_semantics: str
    uses_float_arithmetic: bool = False
    collation_sensitive: bool = False
    applicable_strategies: list[str]
    required_semantic_maintenance: list[str]
    mql_implementation_file: str
    mql_implementation_hash: str
    supported_for_benchmark: bool = True
    support_notes: str = ""
    current_correctness_status: str = "PENDING"


class ParameterCase(BaseModel):
    case_id: str
    template_id: str
    dataset_family: str
    dataset: str
    parameters: dict[str, Any]
    case_category: str
    parameter_generation_method: str
    seed: int
    snapshot_fingerprint: str
    ordering_mode: OrderingMode
    expected_output_columns: list[str]
    is_supplemental: bool = False


class DifferentialCaseResult(BaseModel):
    run_scope: Literal["read_matrix", "write_single", "write_sequence", "heldout_schedule", "supplemental"]
    dataset: str
    logical_id: str
    strategy_id: str
    physical_target_id: str
    target_db_name: str
    frozen_plan_sha256: str
    template_id: str
    case_id: str
    operation_type: str
    sql_sha256: str
    mql_sha256: str
    access_path_type: str
    access_path_detail: str
    status: EquivalenceStatus
    failure_category: str | None = None
    expected_row_count: int = 0
    actual_row_count: int = 0
    expected_fingerprint: str = ""
    actual_fingerprint: str = ""
    matched_rows: int = 0
    missing_rows: int = 0
    unexpected_rows: int = 0
    mismatched_field_values: int = 0
    duplicate_multiplicity_diffs: int = 0
    ordering_diffs: int = 0
    float_tolerance_used: bool = False
    logical_affected_rows: int = 0
    physical_writes_executed: int = 0
    diagnostic_duration_ms: float = 0.0
    error_detail: str | None = None
    representative_diffs: list[dict[str, Any]] = Field(default_factory=list)


class MismatchRecord(BaseModel):
    failure_id: str
    detected_at_utc: str
    failure_category: str
    dataset: str
    strategy_id: str
    logical_id: str
    template_id: str
    case_id: str
    sql_sha256: str
    mql_sha256: str
    parameters: dict[str, Any]
    expected_sample: Any = None
    actual_sample: Any = None
    root_cause: str
    implemented_correction: str | None = None
    regression_test: str | None = None
    final_status: Literal["OPEN", "RESOLVED_REVERIFIED", "DOCUMENTED_LIMITATION", "BLOCKED"] = "OPEN"


class BenchmarkEligibilityRecord(BaseModel):
    dataset: str
    logical_id: str
    strategy_id: str
    frozen_plan_sha256: str | None
    physical_target_id: str | None
    target_db_name: str | None
    template_id: str
    operation_type: str
    mql_implementation_hash: str | None
    read_equivalence_status: str
    write_equivalence_status: str
    snapshot_verified: bool
    semantic_support: str
    required_mutation_maintenance: list[str]
    benchmark_eligible: bool
    exclusion_reason: str | None = None
