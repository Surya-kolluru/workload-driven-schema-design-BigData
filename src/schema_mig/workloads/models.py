"""Typed Pydantic models for SQL workload templates, schedules, and execution ledgers."""
from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field

OperationType = Literal["SELECT", "INSERT", "UPDATE", "DELETE"]
WorkloadMixName = Literal["read_heavy", "balanced", "write_heavy", "analytical"]
DatasetSplit = Literal["fitting", "heldout", "drift_a", "drift_b", "drift_c", "smoke"]


class ExpectedRelationship(BaseModel):
    parent_table: str
    child_table: str
    fk_columns: list[str]
    referenced_columns: list[str]
    join_role: Literal["read_join", "write_fk_check", "self_join"] = "read_join"


class SqlTemplate(BaseModel):
    template_id: str
    dataset_family: Literal["sakila", "northwind", "tpch"]
    purpose: str
    sql_file: str
    sql_template: str
    operation_type: OperationType
    expected_tables: list[str]
    expected_relationships: list[ExpectedRelationship] = Field(default_factory=list)
    affected_tables: list[str] = Field(default_factory=list)
    affected_columns: list[str] = Field(default_factory=list)
    param_policy: str
    transaction_semantics: str
    workload_classes: list[WorkloadMixName]
    is_synthetic_write: bool = False
    is_analytical: bool = False
    selectivity_class: Literal["point", "selective", "moderate", "broad", "write_single"] = "selective"
    verification_expectation: str
    weight: float = 1.0


class ScheduledOperation(BaseModel):
    op_id: str
    run_id: str
    dataset: str
    dataset_family: str
    workload_mix: WorkloadMixName
    split: DatasetSplit
    seed: int
    seq_no: int
    template_id: str
    operation_type: OperationType
    sql_text: str
    params_summary: dict[str, Any] = Field(default_factory=dict)
    is_synthetic_write: bool = False
    provenance_tag: str = "SYNTHETIC_WORKLOAD_DEFINITION"


class ExecutionRecord(BaseModel):
    op_id: str
    run_id: str
    dataset: str
    target_db: str
    dataset_family: str
    workload_mix: WorkloadMixName
    split: DatasetSplit
    seq_no: int
    template_id: str
    operation_type: OperationType
    sql_sha256: str
    started_at_utc: str
    finished_at_utc: str
    elapsed_ms: float
    status: Literal["OK", "ERROR"]
    rows_returned_or_affected: int
    error_message: str | None = None
    is_synthetic_write: bool = False
    provenance_tag: str = "OBSERVED_LOG"
