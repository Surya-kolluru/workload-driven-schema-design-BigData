"""Typed Pydantic contracts and YAML configuration loader for Phase 8 benchmarking."""
from __future__ import annotations

from pathlib import Path
from typing import Any, Literal

import yaml
from pydantic import BaseModel, Field

from schema_mig.datasets.db import PROJECT_ROOT


class BenchmarkConfig(BaseModel):
    version: str
    phase: str
    objective_version_expected: str
    bson_hard_limit_bytes: int = 16_777_216
    seeds: dict[str, int]
    primary_experiment: dict[str, Any]
    secondary_experiment: dict[str, Any]
    mysql_reference: dict[str, Any]
    migration_experiment: dict[str, Any]
    cache_policy: dict[str, Any]
    statistics: dict[str, Any]
    ablation_a: dict[str, Any]
    ablation_b: dict[str, Any]
    sensitivity: dict[str, Any]
    resource_guardrails: dict[str, Any]
    artifacts_dir: str
    plots_dir: str


def load_benchmark_config(path: Path | None = None) -> BenchmarkConfig:
    p = path or (PROJECT_ROOT / "configs" / "benchmark.yaml")
    data = yaml.safe_load(p.read_text(encoding="utf-8"))
    return BenchmarkConfig(**data)


class DeploymentEquivalenceEntry(BaseModel):
    dataset: str
    logical_id: str
    strategy_id: str
    physical_target_id: str | None = None
    target_db_name: str | None = None
    physical_fingerprint: str | None = None
    deployment_equivalence_group: str | None = None
    canonical_representative_logical_id: str | None = None
    reused_equivalent_deployment: bool = False
    index_set_sha256: str | None = None
    validator_set_sha256: str | None = None
    eligible: bool = True
    exclusion_reason: str | None = None


class ScheduledTrial(BaseModel):
    trial_id: str
    experiment_group: Literal[
        "primary_heldout",
        "secondary_fitting",
        "secondary_bounded_exploratory",
        "mysql_reference_primary",
        "mysql_reference_secondary",
        "ablation_a",
    ]
    block_id: str
    block_index: int
    order_within_block: int
    seed: int
    dataset: str
    workload_id: str
    workload_mix: str
    schedule_path: str
    schedule_sha256: str
    strategy_id: str
    logical_id: str
    deployment_group: str
    target_db_name: str
    physical_target_id: str
    plan_sha256: str
    snapshot_fingerprint: str
    is_pure_read: bool
    warmup_passes: int
    reused_from_trial_id: str | None = None
    reused_equivalent_deployment: bool = False


class OperationTimingRecord(BaseModel):
    trial_id: str
    block_id: str
    experiment_group: str
    dataset: str
    strategy_id: str
    logical_id: str
    deployment_group: str
    workload_id: str
    template_id: str
    operation_id: str
    operation_position: int
    operation_type: Literal["SELECT", "INSERT", "UPDATE", "DELETE"]
    query_impl_hash: str
    parameter_fingerprint: str
    start_timestamp_utc: str
    duration_ns: int
    duration_ms: float
    success: bool
    returned_row_count: int
    logical_affected_rows: int
    physical_document_mutations: int
    retry_count: int = 0
    error_category: str | None = None
    result_fingerprint: str | None = None


class TrialTimingSummary(BaseModel):
    trial_id: str
    block_id: str
    experiment_group: str
    dataset: str
    strategy_id: str
    logical_id: str
    deployment_group: str
    workload_id: str
    workload_mix: str
    engine: Literal["mongodb", "mysql"]
    reused_equivalent_deployment: bool = False
    reused_from_trial_id: str | None = None
    starting_state_fingerprint: str
    warmup_passes: int
    restore_duration_ms: float
    cache_prep_duration_ms: float
    start_timestamp_utc: str
    end_timestamp_utc: str
    total_ops: int
    read_ops: int
    write_ops: int
    successful_ops: int
    failed_ops: int
    workload_wall_ns: int
    workload_wall_ms: float
    sum_op_ms: float
    ops_per_sec: float
    logical_rows_returned: int
    logical_rows_modified: int
    physical_document_mutations: int
    valid_trial: bool = True
    invalidation_reason: str | None = None
    ram_free_gb_start: float | None = None
    ram_free_gb_end: float | None = None
    cpu_pct_avg: float | None = None
    disk_d_free_gb: float | None = None
    extra_notes: str | None = None
    correctness_verified: bool = False


class StatisticalComparisonRow(BaseModel):
    comparison_family: str
    dataset: str
    workload_id: str
    reference_strategy: str
    candidate_strategy: str
    n_independent_blocks: int
    n_nonzero_diffs: int
    reference_median_ms: float
    candidate_median_ms: float
    median_paired_diff_ms: float
    median_paired_speedup: float
    latency_reduction_pct: float
    ci_95_diff_low_ms: float
    ci_95_diff_high_ms: float
    ci_95_speedup_low: float
    ci_95_speedup_high: float
    wilcoxon_statistic: float | None
    raw_p_value: float | None
    holm_adjusted_p_value: float | None
    rank_biserial_r: float | None
    direction: str
    practical_magnitude: str
    statistically_significant: bool
    interpretation: str
    test_note: str = ""
    bootstrap_resamples: int = 10000
    is_exploratory: bool = False
    excluded_reused_note: str = ""


class StorageObservationRow(BaseModel):
    dataset: str
    logical_id: str
    strategy_id: str
    physical_target_id: str
    target_db_name: str
    deployment_group: str
    reused_equivalent_deployment: bool
    storage_engine: str
    measurement_context: str
    measured_at_utc: str
    root_document_count: int
    embedded_representation_count: int
    duplicate_source_occurrence_count: int
    exact_logical_bson_bytes: int
    server_logical_data_size_bytes: int
    wiredtiger_storage_size_bytes: int
    total_index_size_bytes: int
    total_allocated_storage_bytes: int
    db_total_size_bytes: int
    ownership_metadata_bytes: int
    compression_ratio_vs_bson: float
    wt_cache_config_gb: float = 1.0
    notes: str = Field(default="")
