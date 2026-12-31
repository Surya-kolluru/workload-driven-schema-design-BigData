"""MongoDB 8.0 storage observations, WiredTiger telemetry & resource measurements (Phase 6 — Sections 23 & 24)."""
from __future__ import annotations

from typing import Any

import psutil
from pymongo.database import Database

from schema_mig.migration.target_provisioner import OWNERSHIP_COLLECTION


def collect_storage_observations(
    db: Database[dict[str, Any]],
    *,
    dataset: str,
    physical_target_id: str,
    exact_logical_bson_bytes: int,
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """Collect dbStats / collStats distinguishing logical BSON, WiredTiger physical storage & index bytes."""
    db_stats = db.command("dbStats", scale=1)
    user_cols = sorted(c for c in db.list_collection_names() if c != OWNERSHIP_COLLECTION)
    per_col: list[dict[str, Any]] = []
    tot_mongo_data = 0
    tot_phys_storage = 0
    tot_index_bytes = 0
    se_name = "wiredTiger"

    for cn in user_cols:
        st = db.command("collStats", cn, scale=1)
        if "wiredTiger" in st:
            se_name = "wiredTiger"
        d_sz = int(st.get("size", 0))
        p_sz = int(st.get("storageSize", 0))
        i_sz = int(st.get("totalIndexSize", 0))
        tot_mongo_data += d_sz
        tot_phys_storage += p_sz
        tot_index_bytes += i_sz
        per_col.append({
            "dataset": dataset,
            "physical_target_id": physical_target_id,
            "target_db_name": db.name,
            "collection_name": cn,
            "doc_count": int(st.get("count", 0)),
            "mongo_logical_data_size_bytes": d_sz,
            "wiredtiger_storage_size_bytes": p_sz,
            "index_size_bytes": i_sz,
        })

    own_meta_bytes = 0
    if OWNERSHIP_COLLECTION in db.list_collection_names():
        ost = db.command("collStats", OWNERSHIP_COLLECTION, scale=1)
        own_meta_bytes = int(ost.get("storageSize", 0)) + int(ost.get("totalIndexSize", 0))

    summary = {
        "dataset": dataset,
        "physical_target_id": physical_target_id,
        "target_db_name": db.name,
        "storage_engine": se_name,
        "exact_logical_bson_bytes": exact_logical_bson_bytes,
        "mongo_reported_data_size_bytes": tot_mongo_data,
        "wiredtiger_storage_size_bytes": tot_phys_storage,
        "total_index_size_bytes": tot_index_bytes,
        "db_fs_total_size_bytes": int(db_stats.get("fsTotalSize", 0)),
        "db_total_size_bytes": int(db_stats.get("totalSize", tot_phys_storage + tot_index_bytes)),
        "ownership_metadata_bytes": own_meta_bytes,
        "compression_ratio_vs_bson": round(exact_logical_bson_bytes / max(1, tot_phys_storage), 3),
    }
    return summary, per_col


def check_resource_guardrails(*, min_free_disk_gb: float = 10.0) -> dict[str, float]:
    """Verify RAM & D:/C: free disk headroom before starting resource-heavy operations."""
    import shutil

    vm = psutil.virtual_memory()
    c_free_gb = shutil.disk_usage("C:\\").free / (1024 ** 3)
    d_free_gb = shutil.disk_usage("D:\\").free / (1024 ** 3)
    if c_free_gb < min_free_disk_gb or d_free_gb < min_free_disk_gb:
        raise RuntimeError(
            f"LOW_DISK_GUARDRAIL_TRIGGERED: C={c_free_gb:.2f}GB, D={d_free_gb:.2f}GB < {min_free_disk_gb}GB"
        )
    return {
        "ram_free_gb": round(vm.available / (1024 ** 3), 2),
        "ram_total_gb": round(vm.total / (1024 ** 3), 2),
        "c_free_gb": round(c_free_gb, 2),
        "d_free_gb": round(d_free_gb, 2),
    }
