"""Strict fitting-only workload feature loader (enforces zero held-out/drift/replay leakage)."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from schema_mig.cost.models import RelationshipCostInput
from schema_mig.datasets.db import PROJECT_ROOT
from schema_mig.datasets.integrity import sha256_file
from schema_mig.schema.graph import SchemaGraph

PARTITION_MANIFEST = PROJECT_ROOT / "artifacts" / "workloads" / "workload_partition_manifest.json"
REL_WL_PROFILES = PROJECT_ROOT / "artifacts" / "miner" / "relationship_workload_profiles.json"
PARSED_QUERIES_PQ = PROJECT_ROOT / "artifacts" / "miner" / "parsed_queries.parquet"
CAT_DIR = PROJECT_ROOT / "artifacts" / "datasets" / "catalogs"
P2_TABLE_PROFILES = PROJECT_ROOT / "artifacts" / "datasets" / "table_profiles.csv"
P2_REL_PROFILES = PROJECT_ROOT / "artifacts" / "datasets" / "relationship_profiles.json"


def verify_partition_manifest_hashes(manifest_path: Path | None = None) -> dict[str, Any]:
    """Verify actual schedule SHA-256 hashes on disk against workload_partition_manifest.json."""
    mp = manifest_path or PARTITION_MANIFEST
    data = json.loads(mp.read_text(encoding="utf-8"))
    checked = 0
    mismatches: list[dict[str, str]] = []
    missing_files: list[str] = []
    for p in data["partitions"]:
        if p["partition_assignment"] != "FITTING":
            continue
        sp = PROJECT_ROOT / p["schedule_path"]
        if not sp.exists():
            missing_files.append(p["schedule_path"])
            continue
        actual_sha = sha256_file(sp)
        checked += 1
        if actual_sha != p["schedule_sha256"]:
            mismatches.append({
                "workload_id": p["workload_id"],
                "expected_sha256": p["schedule_sha256"],
                "actual_sha256": actual_sha,
            })
    return {
        "status": "PASS" if (not mismatches and not missing_files) else "FAIL",
        "fitting_schedules_checked": checked,
        "mismatches": mismatches,
        "missing_files": missing_files,
        "manifest_sha256": sha256_file(mp),
    }


def load_allowed_fitting_workload_ids(manifest_path: Path | None = None) -> set[tuple[str, str]]:
    """Return exact set of (dataset, workload_tag) pairs permitted for FITTING only."""
    mp = manifest_path or PARTITION_MANIFEST
    data = json.loads(mp.read_text(encoding="utf-8"))
    allowed: set[tuple[str, str]] = set()
    for p in data["partitions"]:
        if p["partition_assignment"] == "FITTING" and p["executed"]:
            wl_tag = f"{p['workload_mix']}_fitting"
            allowed.add((p["dataset"], wl_tag))
    return allowed


def assert_fitting_partition_only(
    dataset: str,
    workload_tag: str,
    allowed: set[tuple[str, str]] | None = None,
    *,
    source_log_sha256: str | None = None,
    allowed_log_hashes: set[str] | None = None,
) -> None:
    """Fail-closed leakage guard rejecting held-out, drift, smoke, replay, or wrong-hash records."""
    low = workload_tag.lower()
    if "heldout" in low or "drift" in low or "replay" in low or "smoke" in low or "mixed" in low:
        raise PermissionError(
            f"LEAKAGE_GUARD: Refusing unauthorized partition '{dataset}/{workload_tag}' in cost model fitting!"
        )
    ok_set = allowed if allowed is not None else load_allowed_fitting_workload_ids()
    if (dataset, workload_tag) not in ok_set:
        raise PermissionError(
            f"LEAKAGE_GUARD: '{dataset}/{workload_tag}' is NOT registered as FITTING in workload_partition_manifest.json"
        )
    if source_log_sha256 is not None and allowed_log_hashes is not None and source_log_sha256 not in allowed_log_hashes:
        raise PermissionError(
            f"LEAKAGE_GUARD: source_log_sha256 '{source_log_sha256}' for '{dataset}/{workload_tag}' "
            "does NOT match any authorized FITTING log hash!"
        )


def _load_table_payload_map() -> dict[tuple[str, str], float]:
    import csv

    out: dict[tuple[str, str], float] = {}
    with P2_TABLE_PROFILES.open(encoding="utf-8") as fh:
        for r in csv.DictReader(fh):
            out[(r["dataset"], r["table_name"].lower())] = float(r["avg_logical_payload_bytes"])
    return out


def build_fitting_cost_inputs() -> tuple[list[RelationshipCostInput], dict[str, Any]]:
    """Load all authorized fitting RelationshipCostInput records with provenance metadata."""
    hash_audit = verify_partition_manifest_hashes()
    if hash_audit["status"] != "PASS":
        raise PermissionError(f"LEAKAGE_GUARD: Fitting schedule hash verification failed: {hash_audit}")

    manifest_raw = json.loads(PARTITION_MANIFEST.read_text(encoding="utf-8"))
    allowed_log_hashes = {
        p["log_sha256"]
        for p in manifest_raw["partitions"]
        if p["partition_assignment"] == "FITTING" and p.get("executed") and p.get("log_sha256")
    }
    allowed = load_allowed_fitting_workload_ids()
    rel_wl_all = json.loads(REL_WL_PROFILES.read_text(encoding="utf-8"))
    p2_rel_data = json.loads(P2_REL_PROFILES.read_text(encoding="utf-8"))
    p2_rel_map = {(r["dataset"], r["relationship_id"]): r for r in p2_rel_data["relationships"]}
    tbl_pay = _load_table_payload_map()

    catalogs: dict[str, dict[str, Any]] = {}
    graphs: dict[str, SchemaGraph] = {}
    cyc_rels_by_ds: dict[str, set[str]] = {}
    for ds_key in sorted({d for d, _ in allowed}):
        cat = json.loads((CAT_DIR / f"{ds_key}.json").read_text(encoding="utf-8"))
        catalogs[ds_key] = cat
        g = SchemaGraph(cat)
        graphs[ds_key] = g
        cyc_rels_by_ds[ds_key] = g.relationship_ids_in_cycles()

    inputs: list[RelationshipCostInput] = []
    rejected_count = 0
    for r in rel_wl_all:
        ds_k = r["dataset"]
        wl_k = r["workload_tag"]
        if (ds_k, wl_k) not in allowed:
            rejected_count += 1
            continue
        assert_fitting_partition_only(
            ds_k,
            wl_k,
            allowed,
            source_log_sha256=r.get("source_log_sha256"),
            allowed_log_hashes=allowed_log_hashes,
        )

        cat = catalogs[ds_k]
        g = graphs[ds_k]
        rid = r["relationship_id"]
        pt = r["parent_table"].lower()
        ct = r["child_table"].lower()
        p_meta = cat["tables"].get(pt, {})
        c_meta = cat["tables"].get(ct, {})
        p2r = p2_rel_map[(ds_k, rid)]

        inputs.append(
            RelationshipCostInput(
                dataset=ds_k,
                workload_tag=wl_k,
                relationship_id=rid,
                parent_table=r["parent_table"],
                child_table=r["child_table"],
                fk_columns=[c for c in r["fk_columns"].split(",") if c],
                is_composite=bool(r["is_composite"]),
                is_self_reference=bool(r["is_self_reference"]),
                is_nullable=bool(r["is_nullable"]),
                in_cycle=rid in cyc_rels_by_ds[ds_k],
                is_junction_child=g.is_junction(ct),
                parent_row_count=int(p_meta.get("exact_row_count", 0)),
                child_row_count=int(c_meta.get("exact_row_count", 0)),
                parent_col_count=len(p_meta.get("columns", [])),
                child_col_count=len(c_meta.get("columns", [])),
                parent_avg_payload_bytes=float(tbl_pay.get((ds_k, pt), 64.0)),
                child_avg_payload_bytes=float(tbl_pay.get((ds_k, ct), 64.0)),
                mean_fanout=float(p2r["mean_fanout"]),
                p95_fanout=float(p2r["p95_fanout"]),
                max_fanout=int(p2r["max_fanout"]),
                direct_join_ops=int(r["direct_join_ops"]),
                parent_only_read_ops=int(r["parent_only_read_ops"]),
                child_only_read_ops=int(r["child_only_read_ops"]),
                parent_update_ops=int(r["parent_update_ops"]),
                parent_dup_update_ops=None,
                child_insert_ops=int(r["child_insert_ops"]),
                child_update_ops=int(r["child_update_ops"]),
                child_delete_ops=int(r["child_delete_ops"]),
                fk_column_update_ops=int(r["fk_column_update_ops"]),
                updated_column_freqs=dict(r.get("updated_column_freqs", {})),
                selectivity_hint=None,  # Deliberately NOT using unreliable EXPLAIN rows=1 values
                unreliable_selectivity_flagged=(ds_k == "tpch_sf01" and ct == "lineitem"),
            )
        )

    meta = {
        "allowed_fitting_runs": len(allowed),
        "fitting_relationship_records": len(inputs),
        "non_fitting_records_excluded": rejected_count,
        "schedule_hash_audit": hash_audit,
        "allowed_log_hash_count": len(allowed_log_hashes),
        "heldout_used": False,
        "drift_used": False,
        "replay_used": False,
    }
    return inputs, meta


def build_fitting_template_events() -> tuple[dict[tuple[str, str], list[Any]], dict[str, Any]]:
    """Load all authorized FITTING TemplateAccessEvent objects from parsed_queries.parquet.

    Verifies schedule hashes and partition rules against workload_partition_manifest.json
    so held-out, drift, replay, and smoke logs can NEVER leak into optimization.
    """
    from collections import Counter

    import pyarrow.parquet as pq
    import sqlglot
    from sqlglot import exp

    from schema_mig.optimizer.models import TemplateAccessEvent

    hash_audit = verify_partition_manifest_hashes()
    if hash_audit["status"] != "PASS":
        raise PermissionError(f"LEAKAGE_GUARD: Fitting schedule hash verification failed: {hash_audit}")

    manifest_raw = json.loads(PARTITION_MANIFEST.read_text(encoding="utf-8"))
    allowed_by_wid: dict[str, tuple[str, str, str | None]] = {}
    for p in manifest_raw["partitions"]:
        if p["partition_assignment"] == "FITTING" and p.get("executed"):
            wl_tag = f"{p['workload_mix']}_fitting"
            allowed_by_wid[p["workload_id"]] = (p["dataset"], wl_tag, p.get("log_sha256"))

    # Load catalogs to bind join column equalities cleanly to exact (parent_alias, child_alias)
    rel_lookup_by_ds: dict[str, dict[str, dict[str, Any]]] = {}
    for ds_key in sorted({v[0] for v in allowed_by_wid.values()}):
        cat = json.loads((CAT_DIR / f"{ds_key}.json").read_text(encoding="utf-8"))
        rel_lookup_by_ds[ds_key] = {r["relationship_id"]: r for r in cat.get("relationships", [])}

    tbl = pq.read_table(PARSED_QUERIES_PQ)
    freq_counter: Counter[tuple[str, str]] = Counter()
    sample_row: dict[tuple[str, str], dict[str, Any]] = {}
    excluded_ops = 0

    for row in tbl.to_pylist():
        wid = str(row["source_file"]).removesuffix(".log")
        if wid not in allowed_by_wid:
            excluded_ops += 1
            continue
        k = (wid, str(row["template_fingerprint"]))
        freq_counter[k] += 1
        if k not in sample_row:
            sample_row[k] = row

    events_by_ctx: dict[tuple[str, str], list[TemplateAccessEvent]] = {}
    total_fitting_ops = 0
    for (wid, fp), exec_cnt in sorted(freq_counter.items()):
        ds_k, wl_k, exp_log_sha = allowed_by_wid[wid]
        assert_fitting_partition_only(ds_k, wl_k, {(d, w) for d, w, _ in allowed_by_wid.values()})
        r = sample_row[(wid, fp)]
        stmt = str(r["statement_type"]).upper()
        total_fitting_ops += exec_cnt

        tree = sqlglot.parse_one(str(r["canonical_sql"]), read="mysql")
        alias_to_tbl: dict[str, str] = {}
        occ: list[tuple[str, str]] = []
        for t in tree.find_all(exp.Table):
            tn = t.name.strip("`").lower()
            al = (t.alias_or_name or tn).strip("`").lower()
            alias_to_tbl[al] = tn
            if (tn, al) not in occ:
                occ.append((tn, al))

        traversals: list[dict[str, str]] = []
        if stmt == "SELECT":
            eq_pairs: list[tuple[str, str, str, str]] = []
            for eq in tree.find_all(exp.EQ):
                if isinstance(eq.left, exp.Column) and isinstance(eq.right, exp.Column):
                    la, lc = (eq.left.table or "").lower(), eq.left.name.lower()
                    ra, rc = (eq.right.table or "").lower(), eq.right.name.lower()
                    if la and ra:
                        eq_pairs.append((la, lc, ra, rc))
            rel_by_id = rel_lookup_by_ds[ds_k]
            for mr in json.loads(r["matched_relationships_json"]):
                rid = mr["relationship_id"]
                crel = rel_by_id[rid]
                pt, ct = crel["parent_table"].lower(), crel["child_table"].lower()
                fk_c, ref_c = crel["fk_columns"][0].lower(), crel["referenced_columns"][0].lower()
                pa, ca = pt, ct
                for la, lc, ra, rc in eq_pairs:
                    if alias_to_tbl.get(la) == ct and lc == fk_c and alias_to_tbl.get(ra) == pt and rc == ref_c:
                        pa, ca = ra, la
                        break
                    if alias_to_tbl.get(ra) == ct and rc == fk_c and alias_to_tbl.get(la) == pt and lc == ref_c:
                        pa, ca = la, ra
                        break
                traversals.append({
                    "relationship_id": rid,
                    "parent_table": pt,
                    "child_table": ct,
                    "parent_alias": pa,
                    "child_alias": ca,
                    "join_type": str(mr.get("join_type", "JOIN")),
                })

        ev = TemplateAccessEvent(
            dataset=ds_k,
            workload_tag=wl_k,
            template_fingerprint=fp,
            statement_type=stmt,  # type: ignore[arg-type]
            exec_count=exec_cnt,
            table_occurrences=occ,
            traversals=traversals,
            write_target_table=str(r.get("write_target_table", "")).lower(),
            updated_columns=[str(c).lower() for c in json.loads(r["write_target_columns_json"])],
            source_log_sha256=exp_log_sha,
        )
        events_by_ctx.setdefault((ds_k, wl_k), []).append(ev)

    tmeta = {
        "fitting_contexts": len(events_by_ctx),
        "fitting_templates": sum(len(v) for v in events_by_ctx.values()),
        "fitting_operations_total": total_fitting_ops,
        "non_fitting_operations_excluded": excluded_ops,
        "schedule_hash_audit": hash_audit,
        "heldout_used": False,
        "drift_used": False,
        "replay_used": False,
    }
    return events_by_ctx, tmeta
