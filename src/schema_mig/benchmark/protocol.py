"""Frozen experimental protocol emission & environment manifest collector (Phase 8 — Sections 5, 9)."""
from __future__ import annotations

import hashlib
import json
import os
import platform
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import psutil
import pymongo
import pymysql

from schema_mig.benchmark.models import BenchmarkConfig
from schema_mig.datasets.db import PROJECT_ROOT
from schema_mig.datasets.integrity import sha256_file


def _utc_now() -> str:
    return datetime.now(UTC).isoformat()


def freeze_experimental_protocol(cfg: BenchmarkConfig, cfg_path: Path | None = None) -> dict[str, Any]:
    """Serialize frozen Phase 8 experimental protocol with exact SHA-256 fingerprint."""
    cp = cfg_path or (PROJECT_ROOT / "configs" / "benchmark.yaml")
    cfg_sha = sha256_file(cp)
    protocol: dict[str, Any] = {
        "protocol_id": "PHASE8_CONTROLLED_BENCHMARK_PROTOCOL_V1",
        "frozen_at_utc": _utc_now(),
        "config_path": str(cp.relative_to(PROJECT_ROOT)).replace("\\", "/"),
        "config_sha256": cfg_sha,
        "version": cfg.version,
        "objective_version_expected": cfg.objective_version_expected,
        "bson_hard_limit_bytes": cfg.bson_hard_limit_bytes,
        "primary_experiment": cfg.primary_experiment,
        "secondary_experiment": cfg.secondary_experiment,
        "mysql_reference": cfg.mysql_reference,
        "migration_experiment": cfg.migration_experiment,
        "cache_policy": cfg.cache_policy,
        "statistics": cfg.statistics,
        "ablation_a": cfg.ablation_a,
        "ablation_b": cfg.ablation_b,
        "sensitivity": cfg.sensitivity,
        "seeds": cfg.seeds,
        "outlier_and_exclusion_policy": {
            "iqr_outlier_removal": False,
            "drop_slow_valid_trials": False,
            "replace_failed_ops_with_zero": False,
            "allowed_invalidation_reasons": [
                "INCORRECT_STARTING_SNAPSHOT",
                "DATABASE_SERVICE_INTERRUPTION",
                "RESOURCE_SAFETY_THRESHOLD_VIOLATION",
                "INVALID_QUERY_PROVENANCE",
                "INCORRECT_QUERY_OUTPUT",
                "INCOMPLETE_WORKLOAD_EXECUTION",
                "UNRECOVERABLE_CONNECTION_FAILURE",
            ],
        },
        "timing_boundaries": {
            "timer": "time.perf_counter_ns()",
            "logical_op_includes": [
                "parameter_binding",
                "database_execution",
                "complete_result_materialization",
                "app_layer_fk_and_trigger_emulation",
                "duplicate_embedding_and_r1_sync",
                "acknowledged_write_completion",
            ],
            "workload_wall_excludes": [
                "db_startup",
                "connection_establishment_before_trial",
                "snapshot_restoration",
                "cache_warmup_passes",
                "artifact_serialization",
                "post_trial_differential_verification",
                "explain_diagnostics",
                "plot_generation",
            ],
        },
    }
    blob = json.dumps(protocol, sort_keys=True, separators=(",", ":")).encode("utf-8")
    protocol["protocol_sha256"] = hashlib.sha256(blob).hexdigest()
    return protocol


def _detect_power_scheme() -> str:
    try:
        r = subprocess.run(["powercfg", "/getactivescheme"], capture_output=True, text=True, timeout=5, check=False)
        if r.returncode == 0 and r.stdout.strip():
            return r.stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return "UNKNOWN"
    return "UNKNOWN"


def _detect_cpu_model() -> str:
    try:
        r = subprocess.run(
            ["powershell", "-NoProfile", "-Command", "(Get-CimInstance Win32_Processor).Name"],
            capture_output=True, text=True, timeout=10, check=False,
        )
        if r.returncode == 0 and r.stdout.strip():
            return r.stdout.strip().splitlines()[0]
    except (OSError, subprocess.SubprocessError):
        return platform.processor() or "UNKNOWN"
    return platform.processor() or "UNKNOWN"


def _safe_file_sha(rel_path: str) -> str | None:
    p = PROJECT_ROOT / rel_path
    return sha256_file(p) if p.exists() else None


def collect_environment_manifest() -> dict[str, Any]:
    """Capture hardware, OS, runtime, DB config hashes, and storage headroom (zero credentials!)."""
    vm = psutil.virtual_memory()
    c_disk = psutil.disk_usage("C:\\")
    d_disk = psutil.disk_usage("D:\\")

    mysql_cfg_path = "runtime/config/my.ini"
    mongo_cfg_path = "runtime/config/mongod.cfg"

    mysql_cfg_text = (PROJECT_ROOT / mysql_cfg_path).read_text(encoding="utf-8", errors="ignore") if (PROJECT_ROOT / mysql_cfg_path).exists() else ""
    mongo_cfg_text = (PROJECT_ROOT / mongo_cfg_path).read_text(encoding="utf-8", errors="ignore") if (PROJECT_ROOT / mongo_cfg_path).exists() else ""

    return {
        "captured_at_utc": _utc_now(),
        "os": {
            "platform": platform.platform(),
            "release": platform.release(),
            "version": platform.version(),
            "machine": platform.machine(),
        },
        "cpu": {
            "model": _detect_cpu_model(),
            "logical_cores": os.cpu_count(),
            "physical_cores": psutil.cpu_count(logical=False),
        },
        "memory": {
            "total_gb": round(vm.total / (1024**3), 2),
            "available_gb": round(vm.available / (1024**3), 2),
            "percent_used": vm.percent,
        },
        "disk": {
            "c_free_gb": round(c_disk.free / (1024**3), 2),
            "d_free_gb": round(d_disk.free / (1024**3), 2),
            "storage_location": "D:\\PROJECTS\\BigData (all datasets, runtime data, spools, scratch, artifacts)",
        },
        "power_scheme": _detect_power_scheme(),
        "software": {
            "python_version": sys.version.split()[0],
            "mysql_version_target": "8.4.13",
            "mongodb_version_target": "8.0.40",
            "pymongo_version": pymongo.__version__,
            "pymysql_version": pymysql.__version__,
            "spark_status": "STOPPED_DURING_DATABASE_BENCHMARKS",
        },
        "db_configs": {
            "mysql_config_path": mysql_cfg_path,
            "mysql_config_sha256": _safe_file_sha(mysql_cfg_path),
            "mysql_buffer_pool_setting": next((ln.strip() for ln in mysql_cfg_text.splitlines() if "innodb_buffer_pool_size" in ln), "NOT_FOUND"),
            "mysql_general_log_default": next((ln.strip() for ln in mysql_cfg_text.splitlines() if "general_log" in ln), "NOT_FOUND"),
            "mysql_flush_log_setting": next((ln.strip() for ln in mysql_cfg_text.splitlines() if "innodb_flush_log_at_trx_commit" in ln), "default (1)"),
            "mongo_config_path": mongo_cfg_path,
            "mongo_config_sha256": _safe_file_sha(mongo_cfg_path),
            "mongo_wiredtiger_cache_setting": next((ln.strip() for ln in mongo_cfg_text.splitlines() if "cacheSizeGB" in ln), "NOT_FOUND"),
            "mongo_journal_setting": "wiredTiger journaling enabled (MongoDB 8 default, standalone single-node)",
            "mongo_replication_mode": "standalone (no multi-document ACID transactions)",
        },
        "isolation_disclaimer": (
            "Shared Windows 11 laptop environment: background OS services may cause variance; "
            "no strict bare-metal isolation is claimed."
        ),
    }
