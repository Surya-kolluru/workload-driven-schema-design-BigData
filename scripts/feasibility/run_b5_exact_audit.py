"""Incremental Exact BSON Scan of ALL 16 Final B5 Plans (reusing unchanged verified physical
fingerprints, live-scanning ONLY genuinely new representations) + Primary 2x Growth Evidence.

Runs MySQL 8.4 safely in streaming batches. Keeps MongoDB stopped and never mutates canonical DBs.
"""
from __future__ import annotations

import csv
import json
import subprocess
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import psutil
import pyarrow as pa
import pyarrow.parquet as pq
import pymysql
import pymysql.cursors

from schema_mig.bson_feasibility.document_builder import (
    _col_select_exprs,
    row_dict_to_bson_doc,
    stream_collection_documents,
)
from schema_mig.bson_feasibility.growth import project_multi_edge_collection_growth
from schema_mig.bson_feasibility.identity import (
    IdentityRegistry,
    canonical_key_signature,
)
from schema_mig.bson_feasibility.lineage import verify_row_round_trip
from schema_mig.bson_feasibility.size_calculator import (
    DEFAULT_ADVISORY_BYTES,
    HARD_BSON_LIMIT_BYTES,
    MAX_NESTING_DEPTH,
    StreamingSizeAccumulator,
    check_bson_boundary,
    encode_exact_bson_bytes,
)
from schema_mig.datasets.db import PROJECT_ROOT, connect_readonly
from schema_mig.datasets.integrity import sha256_file
from schema_mig.optimizer.candidates import compute_physical_representation_fingerprint
from schema_mig.schema.models import SchemaMappingPlan

CAT_DIR = PROJECT_ROOT / "artifacts" / "datasets" / "catalogs"
SNAP_VER = PROJECT_ROOT / "artifacts" / "workloads" / "snapshot_verification.json"
OPT_PLANS = PROJECT_ROOT / "artifacts" / "optimizer" / "schema_plans"
P2_REL = PROJECT_ROOT / "artifacts" / "datasets" / "relationship_profiles.json"
P2_TBL = PROJECT_ROOT / "artifacts" / "datasets" / "table_profiles.csv"
REL_WL = PROJECT_ROOT / "artifacts" / "miner" / "relationship_workload_profiles.json"
ART_FEAS = PROJECT_ROOT / "artifacts" / "feasibility"
TYPE_MAP_PY = PROJECT_ROOT / "src" / "schema_mig" / "bson_feasibility" / "type_mapping.py"
DOC_BUILD_PY = PROJECT_ROOT / "src" / "schema_mig" / "bson_feasibility" / "document_builder.py"
START_MYSQL = PROJECT_ROOT / "scripts" / "environment" / "start-mysql.ps1"
STOP_MYSQL = PROJECT_ROOT / "scripts" / "environment" / "stop-mysql.ps1"
CODEC_DESC = "CodecOptions(tz_aware=True,tzinfo=UTC)"


def _utc_now() -> str:
    return datetime.now(UTC).isoformat()


def _run_ps(script: Path) -> None:
    res = subprocess.run(
        ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(script)],
        check=False, capture_output=True, text=True,
    )
    print(res.stdout.strip())
    if res.returncode != 0:
        raise RuntimeError(f"{script.name} failed (rc={res.returncode}): {res.stderr}")


def _write_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2), encoding="utf-8")


def _write_csv(path: Path, rows: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if not rows:
        path.write_text("", encoding="utf-8")
        return
    with path.open("w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)


def _scan_plan_with_integrity(
    conn_r: pymysql.Connection,
    conn_a: pymysql.Connection,
    ds: str,
    cat: dict[str, Any],
    plan: SchemaMappingPlan,
    *,
    batch_size: int = 500,
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """Stream 100% of root documents for `plan`, checking BSON size, depth, identity, refs & dup consistency."""
    t0 = time.perf_counter()
    cat_tables = {k.lower(): v for k, v in cat["tables"].items()}
    pk_sets: dict[str, set[str]] = {}
    for tn, tinfo in cat_tables.items():
        if int(tinfo.get("exact_row_count", 0)) <= 200_000:
            pk_cols = list(tinfo.get("primary_key", []))
            if pk_cols:
                cols_sql = ", ".join(f"`{c}`" for c in pk_cols)
                with conn_a.cursor() as cur:
                    cur.execute(f"SELECT {cols_sql} FROM `{ds}`.`{tn}`")
                    pk_sets[tn] = {
                        canonical_key_signature({"t": tn, "pk": row[0] if len(pk_cols) == 1 else list(row)})
                        for row in cur.fetchall()
                    }

    col_rows: list[dict[str, Any]] = []
    tot_docs = 0
    tot_enc = 0
    tot_fail = 0
    tot_bytes = 0
    tot_exc = 0
    tot_unrep = 0
    tot_unres_refs = 0
    tot_dup_inconsistent = 0
    global_min: int | None = None
    global_max = 0
    global_largest_id: str | None = None
    global_max_depth = 0
    sample_all_sizes: list[int] = []

    dup_child_tables = {
        r.child_table.lower()
        for r in plan.relationships
        if r.mapping_type == "DUPLICATED_EMBEDDING"
    }
    root_doc_hashes: dict[str, dict[str, str]] = {}
    emb_doc_hashes: dict[str, dict[str, str]] = {ct: {} for ct in dup_child_tables}

    for col in sorted(plan.collections, key=lambda c: c.collection_name):
        rt = col.root_table.lower()
        exp_rows = int(cat_tables[rt].get("exact_row_count", 0))
        acc = StreamingSizeAccumulator(advisory_bytes=DEFAULT_ADVISORY_BYTES, hard_limit=HARD_BSON_LIMIT_BYTES)
        reg = IdentityRegistry()
        track_dup_root = rt in dup_child_tables and exp_rows <= 50_000
        if track_dup_root:
            root_doc_hashes[rt] = {}

        for doc, _ in stream_collection_documents(conn_r, conn_a, ds, cat, plan, col, batch_size=batch_size):
            did = doc["_id"]
            dsig = reg.register(did)
            for k, v in doc.items():
                if k.startswith("__ref_") and isinstance(v, dict) and "t" in v:
                    tgt = str(v["t"]).lower()
                    if tgt in pk_sets and canonical_key_signature(v) not in pk_sets[tgt]:
                        tot_unres_refs += 1
            if track_dup_root:
                core = {k: v for k, v in doc.items() if not k.startswith("__ref_") and k != "_id" and not isinstance(v, list)}
                root_doc_hashes[rt][dsig] = repr(sorted(core.items()))
            for er in plan.relationships:
                if er.mapping_type == "DUPLICATED_EMBEDDING" and er.target_collection.lower() == col.collection_name.lower():
                    ct_n = er.child_table.lower()
                    if int(cat_tables[ct_n].get("exact_row_count", 0)) <= 50_000:
                        fname = er.target_field_path.split(".")[-1].rstrip("[]")
                        for cdoc in doc.get(fname, []):
                            csig = canonical_key_signature(cdoc["_id"])
                            ccore = {k: v for k, v in cdoc.items() if not k.startswith("__ref_") and k != "_id" and not isinstance(v, list)}
                            chash = repr(sorted(ccore.items()))
                            prev_h = emb_doc_hashes[ct_n].get(csig)
                            if prev_h is not None and prev_h != chash:
                                tot_dup_inconsistent += 1
                            emb_doc_hashes[ct_n][csig] = chash

            try:
                sz, dp = encode_exact_bson_bytes(doc)
                ok_b, _ = check_bson_boundary(sz, dp, hard_limit=HARD_BSON_LIMIT_BYTES, max_depth=MAX_NESTING_DEPTH)
                acc.add(sz, dp, dsig, ok=True)
                if not ok_b:
                    tot_exc += 1
            except (ValueError, TypeError, OverflowError):
                acc.add(0, 0, dsig, ok=False)
                tot_fail += 1

        st = acc.finalize()
        tot_docs += st.doc_count
        tot_enc += st.encoded_ok
        tot_bytes += st.total_bson_bytes
        tot_unrep += max(0, exp_rows - st.doc_count)
        if st.doc_count > 0:
            if global_min is None or st.min_bytes < global_min:
                global_min = st.min_bytes
            if st.max_bytes >= global_max:
                global_max = st.max_bytes
                global_largest_id = st.largest_doc_id
        global_max_depth = max(global_max_depth, st.max_nesting_depth)
        sample_all_sizes.extend(acc._sample[:256])

        col_rows.append({
            "dataset": ds,
            "strategy_id": plan.strategy_id,
            "collection_name": col.collection_name,
            "expected_source_rows": exp_rows,
            "constructed_docs": st.doc_count,
            "encoded_ok": st.encoded_ok,
            "encode_failures": st.encode_failures,
            "total_bson_bytes": st.total_bson_bytes,
            "min_bytes": st.min_bytes,
            "mean_bytes": st.mean_bytes,
            "median_bytes": st.median_bytes,
            "p95_bytes": st.p95_bytes,
            "p99_bytes": st.p99_bytes,
            "max_bytes": st.max_bytes,
            "largest_doc_id": st.largest_doc_id,
            "max_nesting_depth": st.max_nesting_depth,
            "exceeding_hard_limit": st.exceeding_hard_limit,
        })

    dup_checks = 0
    for ct_n, rmap in root_doc_hashes.items():
        emap = emb_doc_hashes.get(ct_n, {})
        for csig, chash in emap.items():
            dup_checks += 1
            if rmap.get(csig) != chash:
                tot_dup_inconsistent += 1

    rev_ok = 0
    rev_fail = 0
    for tn, tinfo in sorted(cat_tables.items()):
        exprs, _ = _col_select_exprs(tinfo)
        with conn_a.cursor(pymysql.cursors.DictCursor) as cur:
            cur.execute(f"SELECT {', '.join(exprs)} FROM `{ds}`.`{tn}` LIMIT 3")
            for srow in cur.fetchall():
                bdoc = row_dict_to_bson_doc(tn, srow, tinfo)
                ok_rt, _ = verify_row_round_trip(srow, bdoc, tinfo)
                if ok_rt:
                    rev_ok += 1
                else:
                    rev_fail += 1

    elapsed_s = round(time.perf_counter() - t0, 3)
    s_sorted = sorted(sample_all_sizes)

    def _pct(q: float) -> float:
        if not s_sorted:
            return 0.0
        idx = int((len(s_sorted) - 1) * q)
        return float(s_sorted[idx])

    exp_root_total = sum(int(cat_tables[c.root_table.lower()]["exact_row_count"]) for c in plan.collections)
    status = "CURRENT_EXACT_FEASIBLE" if (
        tot_exc == 0 and tot_fail == 0 and tot_unrep == 0 and tot_unres_refs == 0 and tot_dup_inconsistent == 0 and rev_fail == 0
    ) else "CURRENT_EXACT_INFEASIBLE"

    summary = {
        "source_row_count": sum(int(t["exact_row_count"]) for t in cat_tables.values()),
        "expected_root_docs": exp_root_total,
        "actual_root_docs": tot_docs,
        "encoded_docs": tot_enc,
        "encode_failures": tot_fail,
        "total_bson_bytes": tot_bytes,
        "min_bytes": global_min or 0,
        "mean_bytes": round(tot_bytes / tot_enc, 2) if tot_enc else 0.0,
        "median_bytes": _pct(0.50),
        "p95_bytes": _pct(0.95),
        "p99_bytes": _pct(0.99),
        "max_bytes": global_max,
        "largest_doc_id": global_largest_id,
        "max_nesting_depth": global_max_depth,
        "oversized_docs": tot_exc,
        "unrepresented_source_ids": tot_unrep,
        "unresolved_references": tot_unres_refs,
        "dup_consistency_checked": dup_checks,
        "dup_inconsistent_count": tot_dup_inconsistent,
        "reversible_roundtrip_ok": rev_ok,
        "reversible_roundtrip_fail": rev_fail,
        "scan_elapsed_seconds": elapsed_s,
        "status": status,
    }
    return summary, col_rows


def _load_cached_verified_scans(
    tm_sha: str,
    db_sha: str,
) -> dict[str, tuple[str, dict[str, Any], list[dict[str, Any]]]]:
    """Load prior exact BSON scans ONLY when physical FP + snapshot + type_mapping + document_builder + codec match."""
    cached: dict[str, tuple[str, dict[str, Any], list[dict[str, Any]]]] = {}
    man_p = ART_FEAS / "b5_physical_equivalence_manifest.json"
    sum_p = ART_FEAS / "b5_exact_feasibility_summary.csv"
    col_p = ART_FEAS / "b5_exact_document_profiles.parquet"
    if not (man_p.exists() and sum_p.exists() and col_p.exists()):
        return cached

    man = json.loads(man_p.read_text(encoding="utf-8"))
    sum_rows = {r["plan_id"]: r for r in csv.DictReader(sum_p.open(encoding="utf-8"))}
    col_all = pq.read_table(col_p).to_pylist()
    cols_by_pid: dict[str, list[dict[str, Any]]] = {}
    for c in col_all:
        cols_by_pid.setdefault(c["plan_id"], []).append(c)

    for p in man["plans"]:
        if (
            p.get("independent_scan")
            and p.get("type_mapping_sha256") == tm_sha
            and p.get("document_builder_sha256") == db_sha
            and p.get("codec_options") == CODEC_DESC
        ):
            pid = p["plan_id"]
            sr = sum_rows.get(pid)
            if sr and sr.get("status") == "CURRENT_EXACT_FEASIBLE" and pid in cols_by_pid:
                summ = {
                    "source_row_count": int(sr["source_row_count"]),
                    "expected_root_docs": int(sr["expected_root_docs"]),
                    "actual_root_docs": int(sr["actual_root_docs"]),
                    "encoded_docs": int(sr["encoded_docs"]),
                    "encode_failures": int(sr["encode_failures"]),
                    "total_bson_bytes": int(sr["total_bson_bytes"]),
                    "min_bytes": int(sr["min_bytes"]),
                    "mean_bytes": float(sr["mean_bytes"]),
                    "median_bytes": float(sr["median_bytes"]),
                    "p95_bytes": float(sr["p95_bytes"]),
                    "p99_bytes": float(sr["p99_bytes"]),
                    "max_bytes": int(sr["max_bytes"]),
                    "largest_doc_id": sr["largest_doc_id"],
                    "max_nesting_depth": int(sr["max_nesting_depth"]),
                    "oversized_docs": int(sr["oversized_docs"]),
                    "unrepresented_source_ids": int(sr["unrepresented_source_ids"]),
                    "unresolved_references": int(sr["unresolved_references"]),
                    "dup_consistency_checked": int(sr["dup_consistency_checked"]),
                    "dup_inconsistent_count": int(sr["dup_inconsistent_count"]),
                    "reversible_roundtrip_ok": int(sr["reversible_roundtrip_ok"]),
                    "reversible_roundtrip_fail": int(sr["reversible_roundtrip_fail"]),
                    "scan_elapsed_seconds": float(sr["scan_elapsed_seconds"]),
                    "status": sr["status"],
                }
                crows = [{k: v for k, v in cr.items() if k != "plan_id"} for cr in cols_by_pid[pid]]
                cached[p["physical_fingerprint"]] = (pid, summ, crows)
    return cached


def main() -> int:
    vm0 = psutil.virtual_memory()
    print(f"B5_INCREMENTAL_AUDIT_PRE RAM_FREE={vm0.available/1e9:.2f}GB/{vm0.total/1e9:.2f}GB")
    snap = json.loads(SNAP_VER.read_text(encoding="utf-8"))
    tm_sha = sha256_file(TYPE_MAP_PY)
    db_sha = sha256_file(DOC_BUILD_PY)
    cached_by_fp = _load_cached_verified_scans(tm_sha, db_sha)

    # 1. Group all 16 final v2_template B5 plans by exact canonical physical fingerprint
    b5_entries: list[dict[str, Any]] = []
    fp_groups: dict[str, list[dict[str, Any]]] = {}
    for p in sorted(OPT_PLANS.rglob("B5_*.json")):
        plan = SchemaMappingPlan.model_validate_json(p.read_text(encoding="utf-8"))
        ds = plan.dataset
        sfp = snap["datasets"][ds]["pre_canonical_sha256"]
        pfp = compute_physical_representation_fingerprint(
            plan,
            snapshot_fingerprint=sfp,
            type_mapping_sha256=tm_sha,
            document_builder_sha256=db_sha,
            codec_options_str=CODEC_DESC,
        )
        ent = {
            "plan_path": str(p.relative_to(PROJECT_ROOT)).replace("\\", "/"),
            "plan_id": f"{ds}/{p.stem}",
            "dataset": ds,
            "workload_tag": p.stem.replace("B5_", ""),
            "snapshot_fp": sfp,
            "physical_fp": pfp,
            "plan": plan,
        }
        b5_entries.append(ent)
        fp_groups.setdefault(pfp, []).append(ent)

    new_fps = [fp for fp in sorted(fp_groups) if fp not in cached_by_fp]
    reused_fps = [fp for fp in sorted(fp_groups) if fp in cached_by_fp]
    print(f"B5_PLANS={len(b5_entries)} DISTINCT_FPS={len(fp_groups)} REUSED_PRIOR={len(reused_fps)} NEW_SCANS={len(new_fps)}")

    scanned_by_fp: dict[str, tuple[str, dict[str, Any], list[dict[str, Any]], bool]] = {}
    for fp in reused_fps:
        prev_pid, summ, crows = cached_by_fp[fp]
        scanned_by_fp[fp] = (prev_pid, summ, crows, False)
        print(f"  [REUSE_PRIOR_V1 {fp[:12]} <- {prev_pid}] docs={summ['actual_root_docs']:,} max={summ['max_bytes']:,}B")

    # 2. Scan ONLY genuinely new physical representations live on MySQL 8.4
    if new_fps:
        _run_ps(START_MYSQL)
        try:
            for pfp in new_fps:
                rep = fp_groups[pfp][0]
                ds = rep["dataset"]
                cat = json.loads((CAT_DIR / f"{ds}.json").read_text(encoding="utf-8"))
                conn_r = connect_readonly(ds)
                conn_a = connect_readonly(ds)
                try:
                    summ, crows = _scan_plan_with_integrity(conn_r, conn_a, ds, cat, rep["plan"], batch_size=500)
                    scanned_by_fp[pfp] = (rep["plan_id"], summ, crows, True)
                    print(
                        f"  [NEW_SCAN {rep['plan_id']} fp={pfp[:12]}] docs={summ['actual_root_docs']:,} "
                        f"bytes={summ['total_bson_bytes']:,} max={summ['max_bytes']:,}B "
                        f"exc={summ['oversized_docs']} unres={summ['unresolved_references']} "
                        f"dup_bad={summ['dup_inconsistent_count']} rt_fail={summ['reversible_roundtrip_fail']} "
                        f"t={summ['scan_elapsed_seconds']}s status={summ['status']}"
                    )
                finally:
                    conn_r.close()
                    conn_a.close()
        finally:
            _run_ps(STOP_MYSQL)

    # 3. Assemble complete feasibility, lineage, equivalence manifest & primary 2x growth evidence
    b5_summary_rows: list[dict[str, Any]] = []
    b5_col_profile_rows: list[dict[str, Any]] = []
    b5_lineage_rows: list[dict[str, Any]] = []
    equiv_manifest: list[dict[str, Any]] = []

    p2_rel_data = json.loads(P2_REL.read_text(encoding="utf-8"))
    p2_tbl_map: dict[tuple[str, str], dict[str, str]] = {}
    with P2_TBL.open(encoding="utf-8") as fh:
        for r in csv.DictReader(fh):
            p2_tbl_map[(r["dataset"], r["table_name"].lower())] = r
    rel_wl = json.loads(REL_WL.read_text(encoding="utf-8"))
    net_ins_by_ctx_rel: dict[tuple[str, str, str], int] = {}
    for r in rel_wl:
        rk = (r["dataset"], r["workload_tag"], r["relationship_id"])
        net_ins_by_ctx_rel[rk] = net_ins_by_ctx_rel.get(rk, 0) + (int(r["child_insert_ops"]) - int(r["child_delete_ops"]))

    b5_growth_results: list[dict[str, Any]] = []

    for pfp, group in sorted(fp_groups.items()):
        origin_pid, summ, crows, scanned_now = scanned_by_fp[pfp]
        crows_by_col = {c["collection_name"].lower(): c for c in crows}

        for idx, ent in enumerate(group):
            pid = ent["plan_id"]
            ds = ent["dataset"]
            wl = ent["workload_tag"]
            plan: SchemaMappingPlan = ent["plan"]
            is_direct_now = scanned_now and (idx == 0)
            if is_direct_now:
                method = "DIRECT_FULL_EXACT_SCAN_V2"
                reused_from = None
            elif not scanned_now:
                method = f"REUSED_VERIFIED_V1_SCAN({origin_pid})"
                reused_from = origin_pid
            else:
                method = f"REUSED_VERIFIED_V2_SCAN({origin_pid})"
                reused_from = origin_pid

            equiv_manifest.append({
                "plan_id": pid,
                "dataset": ds,
                "workload_tag": wl,
                "snapshot_fingerprint": ent["snapshot_fp"],
                "physical_fingerprint": pfp,
                "verification_method": method,
                "independent_scan": is_direct_now,
                "reused_prior_verified": not scanned_now,
                "reused_from": reused_from,
                "type_mapping_sha256": tm_sha,
                "document_builder_sha256": db_sha,
                "codec_options": CODEC_DESC,
            })
            b5_summary_rows.append({
                "dataset": ds,
                "workload_tag": wl,
                "plan_id": pid,
                "physical_fingerprint": pfp[:16],
                "verification_method": method,
                **summ,
            })
            b5_lineage_rows.append({
                "plan_id": pid,
                "dataset": ds,
                "physical_fingerprint": pfp[:16],
                "unrepresented_source_ids": summ["unrepresented_source_ids"],
                "unresolved_references": summ["unresolved_references"],
                "dup_consistency_checked": summ["dup_consistency_checked"],
                "dup_inconsistent_count": summ["dup_inconsistent_count"],
                "reversible_roundtrip_ok": summ["reversible_roundtrip_ok"],
                "reversible_roundtrip_fail": summ["reversible_roundtrip_fail"],
                "status": "PASS" if (
                    summ["unrepresented_source_ids"] == 0
                    and summ["unresolved_references"] == 0
                    and summ["dup_inconsistent_count"] == 0
                    and summ["reversible_roundtrip_fail"] == 0
                ) else "FAIL",
            })
            for cr in crows:
                b5_col_profile_rows.append({"plan_id": pid, **cr})

            # Primary 2.0x growth verification for this plan's embedded collections
            worst_2x_upper = summ["max_bytes"]
            worst_2x_status = "GROWTH_SCENARIO_FEASIBLE"
            emb_col_details: list[dict[str, Any]] = []
            for col in sorted(plan.collections, key=lambda c: c.collection_name):
                cname = col.collection_name.lower()
                cmax = int(crows_by_col[cname]["max_bytes"])
                emb_rels = [
                    r for r in plan.relationships
                    if r.mapping_type in ("EMBED_ONE", "EMBED_MANY", "DUPLICATED_EMBEDDING")
                    and r.target_collection.lower() == cname
                ]
                if not emb_rels:
                    continue
                emb_edges = []
                for er in emb_rels:
                    p2r = next(r for r in p2_rel_data["relationships"] if r["dataset"] == ds and r["relationship_id"] == er.relationship_id)
                    ct_tbl = p2_tbl_map[(ds, er.child_table.lower())]
                    emb_edges.append({
                        "relationship_id": er.relationship_id,
                        "max_fanout": int(p2r["max_fanout"]),
                        "child_min_bytes": int(float(ct_tbl["min_logical_payload_bytes"] or 32)) + 64,
                        "child_mean_bytes": float(ct_tbl["avg_logical_payload_bytes"] or 64) + 128,
                        "child_max_bytes": int(float(ct_tbl["max_logical_payload_bytes"] or 128)) + 192,
                    })
                p_base = int(float(p2_tbl_map[(ds, col.root_table.lower())]["avg_logical_payload_bytes"] or 64)) + 48
                net_ins = sum(net_ins_by_ctx_rel.get((ds, wl, er.relationship_id), 0) for er in emb_rels)
                gr2 = project_multi_edge_collection_growth(
                    dataset=ds, strategy_id="B5", collection_name=cname,
                    scenario_name="child_2x", current_max_bytes=cmax,
                    base_parent_bytes=p_base, embedded_edges=emb_edges,
                    growth_factor=2.0, payload_factor=1.0,
                    net_inserts_per_rep=net_ins if net_ins > 0 else None,
                )
                worst_2x_upper = max(worst_2x_upper, gr2.projected_upper_bytes)
                if gr2.status in ("GROWTH_RISK", "GROWTH_SCENARIO_INFEASIBLE"):
                    worst_2x_status = gr2.status
                emb_col_details.append(gr2.model_dump())

            b5_growth_results.append({
                "plan_id": pid,
                "dataset": ds,
                "workload_tag": wl,
                "current_max_bytes": summ["max_bytes"],
                "advisory_threshold_bytes": DEFAULT_ADVISORY_BYTES,
                "hard_limit_bytes": HARD_BSON_LIMIT_BYTES,
                "primary_2x_max_upper_bytes": worst_2x_upper,
                "primary_2x_status": worst_2x_status,
                "embedded_collections_evaluated": len(emb_col_details),
                "details": emb_col_details,
            })

    _write_json(ART_FEAS / "b5_physical_equivalence_manifest.json", {
        "generated_at_utc": _utc_now(),
        "total_b5_plans": len(b5_entries),
        "distinct_physical_fingerprints": len(fp_groups),
        "reused_prior_verified_representations": len(reused_fps),
        "new_physical_representations_scanned": len(new_fps),
        "plans": equiv_manifest,
    })
    _write_csv(ART_FEAS / "b5_exact_feasibility_summary.csv", b5_summary_rows)
    pq.write_table(pa.Table.from_pylist(b5_col_profile_rows), ART_FEAS / "b5_exact_document_profiles.parquet")
    _write_json(ART_FEAS / "b5_lineage_verification.json", {
        "generated_at_utc": _utc_now(),
        "status": "PASS" if all(r["status"] == "PASS" for r in b5_lineage_rows) else "FAIL",
        "plans_verified": len(b5_lineage_rows),
        "results": b5_lineage_rows,
    })
    _write_json(ART_FEAS / "b5_growth_verification.json", {
        "generated_at_utc": _utc_now(),
        "primary_growth_factor": 2.0,
        "all_2x_feasible": all(r["primary_2x_status"] == "GROWTH_SCENARIO_FEASIBLE" for r in b5_growth_results),
        "status": "PASS" if all(r["primary_2x_status"] == "GROWTH_SCENARIO_FEASIBLE" for r in b5_growth_results) else "GROWTH_WARNING",
        "plans": b5_growth_results,
    })

    all_ok = all(r["status"] == "CURRENT_EXACT_FEASIBLE" for r in b5_summary_rows) and all(r["status"] == "PASS" for r in b5_lineage_rows)
    print(f"B5_INCREMENTAL_AUDIT_COMPLETE: all_16_exact={all_ok} all_2x_ok={all(r['primary_2x_status'] == 'GROWTH_SCENARIO_FEASIBLE' for r in b5_growth_results)}")
    return 0 if all_ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
