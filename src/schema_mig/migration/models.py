"""Typed Pydantic models for the Phase 6 MySQL-to-MongoDB migration engine."""
from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field

MigrationState = Literal[
    "CREATED",
    "SOURCE_VERIFIED",
    "PLAN_VERIFIED",
    "PROVISIONED",
    "EXTRACTING",
    "TRANSFORMING",
    "LOADING",
    "INDEXING",
    "VALIDATING",
    "COMPLETED",
    "FAILED",
    "BLOCKED",
]


class LogicalMatrixEntry(BaseModel):
    dataset: str
    strategy_id: str
    context_tag: str
    logical_id: str
    plan_file: str
    plan_sha256: str
    eligible: bool
    structural_status: str
    physical_fingerprint: str | None = None
    deployment_fingerprint: str | None = None
    target_db_name: str | None = None
    physical_target_id: str | None = None
    reused_from_logical_id: str | None = None


class PhysicalTargetSpec(BaseModel):
    physical_target_id: str
    dataset: str
    representative_logical_id: str
    covered_logical_ids: list[str]
    target_db_name: str
    snapshot_fingerprint: str
    physical_fingerprint: str
    deployment_fingerprint: str
    plan_file: str
    plan_sha256: str
    objective_version: str | None = None
    collections_count: int
    expected_source_rows: int
    expected_root_docs: int
    expected_bson_bytes: int
    expected_max_doc_bytes: int


class SpoolBatchMeta(BaseModel):
    target_db_name: str
    collection_name: str
    batch_seq: int
    snapshot_fingerprint: str
    physical_fingerprint: str
    codec_options: str
    doc_count: int
    total_bson_bytes: int
    max_doc_bytes: int
    batch_sha256: str
    data_file: str
    completed: bool = True


class BulkWriteStats(BaseModel):
    attempted_docs: int = 0
    inserted_docs: int = 0
    already_verified_docs: int = 0
    failed_docs: int = 0
    retried_batches: int = 0
    acknowledged_ops: int = 0
    batches_total: int = 0


class MigrationCheckpoint(BaseModel):
    run_id: str
    target_db_name: str
    dataset: str
    representative_logical_id: str
    state: MigrationState = "CREATED"
    snapshot_fingerprint: str
    plan_sha256: str
    physical_fingerprint: str
    last_completed_collection: str | None = None
    last_completed_batch: int = -1
    last_processed_key: str | None = None
    batch_content_hash: str | None = None
    acknowledged_docs: int = 0
    recovery_eligible: bool = True
    error_info: str | None = None
    updated_at_utc: str = ""


class TargetOwnershipRecord(BaseModel):
    target_db_name: str
    run_id: str
    project_name: str = "Workload-Driven Embed/Reference Schema Design"
    project_owned: bool = True
    source_dataset: str
    source_snapshot_fingerprint: str
    representative_logical_id: str
    covered_logical_ids: list[str]
    plan_sha256: str
    physical_fingerprint: str
    deployment_fingerprint: str
    creation_state: str = "PROVISIONED"
    completion_state: str = "PENDING"
    data_integrity_status: str = "PENDING"
    index_status: str = "PENDING"
    created_at_utc: str = ""
    updated_at_utc: str = ""


class StageTimings(BaseModel):
    source_verification_s: float = 0.0
    plan_verification_s: float = 0.0
    target_provisioning_s: float = 0.0
    source_extraction_and_transform_s: float = 0.0
    bson_encoding_and_spool_write_s: float = 0.0
    spool_read_and_validation_s: float = 0.0
    bulk_insertion_s: float = 0.0
    index_creation_s: float = 0.0
    post_migration_verification_s: float = 0.0
    wall_clock_total_s: float = 0.0
    stage_sum_s: float = 0.0


class SemanticRuleRecord(BaseModel):
    dataset: str
    category: str
    object_or_constraint: str
    enforcement_tier: Literal[
        "NATIVE_VALIDATOR",
        "UNIQUE_INDEX",
        "APPLICATION_LAYER",
        "SNAPSHOT_STATIC",
        "DEFERRED_UNSUPPORTED",
    ]
    detail: str


class MigrationRunSummary(BaseModel):
    run_id: str
    execution_mode: str
    dataset: str
    physical_target_id: str
    target_db_name: str
    covered_logical_ids: list[str]
    status: MigrationState
    source_rows: int = 0
    root_docs_inserted: int = 0
    embedded_occurrences: int = 0
    duplicate_occurrences: int = 0
    exact_bson_bytes_spooled: int = 0
    exact_bson_bytes_persisted: int = 0
    max_doc_bytes_persisted: int = 0
    server_bsonsize_bytes: int = 0
    timings: StageTimings = Field(default_factory=StageTimings)
    bulk_stats: BulkWriteStats = Field(default_factory=BulkWriteStats)
    integrity_status: str = "PENDING"
    metadata: dict[str, Any] = Field(default_factory=dict)
