"""MongoDB 8.0 WiredTiger physical storage, index size & BSON logical size collector (Phase 8 — Section 17)."""
from __future__ import annotations

import json
from datetime import UTC, datetime
from typing import Any

from pymongo import MongoClient

from schema_mig.benchmark.models import (
    DeploymentEquivalenceEntry,
    StorageObservationRow,
)
from schema_mig.datasets.db import PROJECT_ROOT
from schema_mig.migration.orchestrator import _load_plan_for_target
from schema_mig.migration.plan_loader import build_migration_matrix
from schema_mig.migration.target_provisioner import OWNERSHIP_COLLECTION

ART_MIG = PROJECT_ROOT / "artifacts" / "migration"


def collect_storage_observations(
    client: MongoClient[dict[str, Any]],
    dep_entries: list[DeploymentEquivalenceEntry],
) -> list[StorageObservationRow]:
    """Measure server `dbStats`/`collStats` across all 20 canonical migrated targets (no selective compaction!)."""
    _, targets, _ = build_migration_matrix()
    target_by_db = {t.target_db_name: t for t in targets}
    p6_storage = {
        r["target_db_name"]: r
        for r in _read_csv_dicts(ART_MIG / "storage_observations.csv")
    }
    now_iso = datetime.now(UTC).isoformat()

    out: list[StorageObservationRow] = []
    cached_by_db: dict[str, dict[str, Any]] = {}

    for ent in dep_entries:
        if not ent.eligible:
            continue
        dbn = str(ent.target_db_name)
        if dbn not in cached_by_db:
            db = client[dbn]
            t_spec = target_by_db[dbn]
            plan, _ = _load_plan_for_target(t_spec)
            db_stats = db.command("dbStats", scale=1)
            root_docs = 0
            emb_count = 0
            dup_occ = 0
            wt_col_bytes = 0
            srv_logical_bytes = 0
            total_idx_bytes = 0
            own_meta_bytes = 0

            emb_fields_by_col: dict[str, list[str]] = {}
            dup_fields_by_col: dict[str, list[str]] = {}
            for rr in plan.relationships:
                if rr.mapping_type in ("EMBED_ONE", "EMBED_MANY", "DUPLICATED_EMBEDDING"):
                    arr = rr.target_field_path.split(".")[-1].removesuffix("[]")
                    col_n = rr.parent_table.lower()
                    emb_fields_by_col.setdefault(col_n, []).append(arr)
                    if rr.mapping_type == "DUPLICATED_EMBEDDING":
                        dup_fields_by_col.setdefault(col_n, []).append(arr)

            for cn in sorted(db.list_collection_names()):
                cs = db.command("collStats", cn, scale=1)
                if cn == OWNERSHIP_COLLECTION:
                    own_meta_bytes += int(cs.get("storageSize", 0)) + int(cs.get("totalIndexSize", 0))
                    continue
                root_docs += int(cs.get("count", 0))
                srv_logical_bytes += int(cs.get("size", 0))
                wt_col_bytes += int(cs.get("storageSize", 0))
                total_idx_bytes += int(cs.get("totalIndexSize", 0))

                efs = sorted(set(emb_fields_by_col.get(cn.lower(), [])))
                dfs = sorted(set(dup_fields_by_col.get(cn.lower(), [])))
                if efs:
                    proj = {f: {"$cond": [{"$isArray": f"${f}"}, {"$size": f"${f}"}, {"$cond": [{"$ifNull": [f"${f}", False]}, 1, 0]}]} for f in efs}
                    grp: dict[str, Any] = {"_id": None}
                    for f in efs:
                        grp[f] = {"$sum": f"${f}"}
                    agg = list(db[cn].aggregate([{"$project": proj}, {"$group": grp}]))
                    if agg:
                        for f in efs:
                            v = int(agg[0].get(f, 0))
                            emb_count += v
                            if f in dfs:
                                dup_occ += v

            p6_row = p6_storage.get(dbn, {})
            exact_bson = int(p6_row.get("exact_logical_bson_bytes", srv_logical_bytes))
            comp_ratio = round(exact_bson / wt_col_bytes, 3) if wt_col_bytes > 0 else 0.0
            cached_by_db[dbn] = {
                "storage_engine": "wiredTiger",
                "root_document_count": root_docs,
                "embedded_representation_count": emb_count,
                "duplicate_source_occurrence_count": dup_occ,
                "exact_logical_bson_bytes": exact_bson,
                "server_logical_data_size_bytes": srv_logical_bytes,
                "wiredtiger_storage_size_bytes": wt_col_bytes,
                "total_index_size_bytes": total_idx_bytes,
                "total_allocated_storage_bytes": wt_col_bytes + total_idx_bytes,
                "db_total_size_bytes": int(db_stats.get("totalSize", wt_col_bytes + total_idx_bytes + own_meta_bytes)),
                "ownership_metadata_bytes": own_meta_bytes,
                "compression_ratio_vs_bson": comp_ratio,
            }

        m = cached_by_db[dbn]
        out.append(
            StorageObservationRow(
                dataset=ent.dataset,
                logical_id=ent.logical_id,
                strategy_id=ent.strategy_id,
                physical_target_id=str(ent.physical_target_id),
                target_db_name=dbn,
                deployment_group=str(ent.deployment_equivalence_group),
                reused_equivalent_deployment=ent.reused_equivalent_deployment,
                measurement_context="canonical_migrated_target_post_phase7_verified",
                measured_at_utc=now_iso,
                notes=("Reused equivalent deployment measurement." if ent.reused_equivalent_deployment else "Direct server measurement; no compaction."),
                **m,
            )
        )
    return out


def _read_csv_dicts(path: Any) -> list[dict[str, str]]:
    import csv
    if not path.exists():
        return []
    with path.open(encoding="utf-8") as fh:
        return list(csv.DictReader(fh))


def _unused_json_ref() -> Any:
    return json
