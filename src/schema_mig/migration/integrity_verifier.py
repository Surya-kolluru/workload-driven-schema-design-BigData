"""Independent post-migration destination integrity & persisted BSON verifier (Phase 6 — Sections 20 & 21)."""
from __future__ import annotations

import sqlite3
from collections import defaultdict
from pathlib import Path
from typing import Any

from bson import BSON
from pymongo.database import Database

from schema_mig.bson_feasibility.identity import canonical_key_signature
from schema_mig.bson_feasibility.size_calculator import (
    HARD_BSON_LIMIT_BYTES,
    MAX_NESTING_DEPTH,
    check_bson_boundary,
    compute_nesting_depth,
)
from schema_mig.bson_feasibility.type_mapping import (
    SHARED_CODEC_OPTIONS,
    bson_value_to_logical_sql,
)
from schema_mig.migration.models import PhysicalTargetSpec
from schema_mig.migration.source_reader import hash_reconstructed_sql_row
from schema_mig.migration.target_provisioner import OWNERSHIP_COLLECTION
from schema_mig.schema.models import RelationshipMappingRecord, SchemaMappingPlan


def _norm(s: str) -> str:
    return s.strip("`").lower()


def _reconstruct_row_dict(doc: dict[str, Any], tinfo: dict[str, Any]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for c in tinfo.get("columns", []):
        cn = c["name"]
        dt_str = c["data_type"].lower()
        out[cn] = bson_value_to_logical_sql(doc.get(cn), dt_str)
    return out


def _pk_sig_from_doc_id(doc_id: dict[str, Any]) -> str:
    return canonical_key_signature(doc_id)


def _pk_sig_from_values(table_name: str, vals: tuple[Any, ...]) -> str:
    tn = _norm(table_name)
    if len(vals) == 1:
        v = vals[0]
        return f"{tn}({type(v).__name__}:{v!r})"
    parts = ",".join(f"{type(v).__name__}:{v!r}" for v in vals)
    return f"{tn}[{parts}]"


def verify_persisted_target_integrity(
    db: Database[dict[str, Any]],
    spec: PhysicalTargetSpec,
    plan: SchemaMappingPlan,
    catalog: dict[str, Any],
    *,
    source_digest_sqlite: Path,
    run_server_bsonsize: bool = True,
    batch_size: int = 500,
) -> dict[str, Any]:
    """Read back 100% of persisted MongoDB documents and verify against independent MySQL digests."""
    cat_tables = {_norm(k): v for k, v in catalog.get("tables", {}).items()}
    scon = sqlite3.connect(str(source_digest_sqlite))
    expected_rows_by_tbl: dict[str, int] = {tn: int(ti.get("exact_row_count", 0)) for tn, ti in cat_tables.items()}

    # Index relationships by target root collection and type
    emb_rels_by_root: dict[str, list[RelationshipMappingRecord]] = defaultdict(list)
    dup_rels_by_root: dict[str, list[RelationshipMappingRecord]] = defaultdict(list)
    r1_pairs: list[tuple[RelationshipMappingRecord, RelationshipMappingRecord]] = []
    r1_by_junc: dict[str, list[RelationshipMappingRecord]] = defaultdict(list)

    for rr in plan.relationships:
        if rr.mapping_type in ("EMBED_ONE", "EMBED_MANY"):
            emb_rels_by_root[_norm(rr.target_collection)].append(rr)
        elif rr.mapping_type == "DUPLICATED_EMBEDDING":
            dup_rels_by_root[_norm(rr.target_collection)].append(rr)
        elif rr.mapping_type == "BIDIRECTIONAL_REFERENCE_ARRAY":
            r1_by_junc[_norm(rr.child_table)].append(rr)
    for edges in r1_by_junc.values():
        if len(edges) == 2:
            r1_pairs.append((edges[0], edges[1]))

    # Track persisted root PKs per collection so we can resolve every __ref_* across the database
    persisted_root_pks: dict[str, set[str]] = defaultdict(set)
    seen_root_docs: dict[str, int] = {}
    reconstructed_count_by_tbl: dict[str, int] = defaultdict(int)
    dup_count_by_rel: dict[str, int] = defaultdict(int)
    mismatched_rows: list[dict[str, Any]] = []
    missing_source_rows: list[dict[str, Any]] = []
    unexpected_dest_rows: list[dict[str, Any]] = []
    broken_refs: list[dict[str, Any]] = []
    dup_inconsistencies: list[dict[str, Any]] = []
    r1_mismatches: list[dict[str, Any]] = []

    pending_refs: list[tuple[str, str, str]] = []  # (src_col, target_tbl, pk_sig)
    r1_reconstructed: dict[str, tuple[set[str], set[str]]] = {
        _norm(e0.child_table): (set(), set()) for e0, _ in r1_pairs
    }

    total_local_bson = 0
    total_server_bson = 0
    total_root_docs = 0
    total_embedded_occ = 0
    total_dup_occ = 0
    max_doc_bytes_local = 0
    max_doc_bytes_server = 0
    max_depth_seen = 0
    oversized_docs = 0
    encode_failures = 0
    per_collection_bson: list[dict[str, Any]] = []

    # 1. Enumerate actual collections in target DB (excluding metadata `_smig_ownership`)
    actual_cols = sorted(c for c in db.list_collection_names() if c != OWNERSHIP_COLLECTION)
    expected_cols = sorted(_norm(c.collection_name) for c in plan.collections)
    extra_cols = sorted(set(actual_cols) - set(expected_cols))
    missing_cols = sorted(set(expected_cols) - set(actual_cols))

    # Helper to load source digests per table on demand (keeps memory tiny even on TPC-H SF=0.1)
    def _load_tbl_digests(tbl: str) -> dict[str, str]:
        return dict(scon.execute("SELECT pk_sig, row_sha256 FROM row_digests WHERE tbl = ?", (tbl,)).fetchall())

    # First pass: read every root collection and verify root row hashes + collect embedded/dup/ref checks
    # (For large TPC-H tables, track seen_pks per table and reconcile against SQLite!)
    for cname in expected_cols:
        col = db[cname]
        tinfo = cat_tables[cname]
        cnt = col.count_documents({})
        seen_root_docs[cname] = cnt
        total_root_docs += cnt

        srv_sum = 0
        srv_max = 0
        if run_server_bsonsize and cnt > 0:
            agg = list(
                col.aggregate([
                    {"$project": {"sz": {"$bsonSize": "$$ROOT"}}},
                    {"$group": {"_id": None, "total": {"$sum": "$sz"}, "max": {"$max": "$sz"}, "n": {"$sum": 1}}},
                ])
            )
            if agg:
                srv_sum = int(agg[0]["total"])
                srv_max = int(agg[0]["max"])
        total_server_bson += srv_sum
        max_doc_bytes_server = max(max_doc_bytes_server, srv_max)

        root_src_map = _load_tbl_digests(cname)
        seen_root_pks: set[str] = set()
        col_local_bytes = 0
        col_max_local = 0

        # Preload source digests for directly embedded/duplicated child tables of this collection
        child_src_maps: dict[str, dict[str, str]] = {}
        child_seen_single_emb: dict[str, set[str]] = defaultdict(set)
        for rr in emb_rels_by_root.get(cname, []) + dup_rels_by_root.get(cname, []):
            ct_n = _norm(rr.child_table)
            if ct_n not in child_src_maps:
                child_src_maps[ct_n] = _load_tbl_digests(ct_n)

        r1_for_root = [
            (e0, e1) for e0, e1 in r1_pairs if _norm(e0.parent_table) == cname or _norm(e1.parent_table) == cname
        ]

        cursor = col.find({}).batch_size(batch_size)
        try:
            for doc in cursor:
                try:
                    raw = BSON.encode(doc, codec_options=SHARED_CODEC_OPTIONS)
                    sz = len(raw)
                    dp = compute_nesting_depth(doc)
                    col_local_bytes += sz
                    col_max_local = max(col_max_local, sz)
                    max_depth_seen = max(max_depth_seen, dp)
                    ok_b, _ = check_bson_boundary(sz, dp, hard_limit=HARD_BSON_LIMIT_BYTES, max_depth=MAX_NESTING_DEPTH)
                    if not ok_b:
                        oversized_docs += 1
                except (ValueError, TypeError, OverflowError):
                    encode_failures += 1

                # Verify root identity & reconstructed source content SHA-256
                did = doc.get("_id")
                if not isinstance(did, dict) or "t" not in did or "pk" not in did:
                    unexpected_dest_rows.append({"collection": cname, "reason": "INVALID_DOC_ID", "id": repr(did)})
                    continue
                psig = _pk_sig_from_doc_id(did)
                persisted_root_pks[cname].add(psig)
                seen_root_pks.add(psig)
                reconstructed_count_by_tbl[cname] += 1

                exp_sha = root_src_map.get(psig)
                if exp_sha is None:
                    unexpected_dest_rows.append({"collection": cname, "pk_sig": psig, "reason": "UNEXPECTED_ROOT_DOC"})
                else:
                    rec_vals = _reconstruct_row_dict(doc, tinfo)
                    act_sha = hash_reconstructed_sql_row(tinfo, rec_vals)
                    if act_sha != exp_sha:
                        mismatched_rows.append({"table": cname, "pk_sig": psig, "layer": "root", "expected_sha": exp_sha, "actual_sha": act_sha})

                # Record outgoing references to verify against target PKs once all collections are read
                for k, v in doc.items():
                    if k.startswith("__ref_") and isinstance(v, dict) and "t" in v and "pk" in v:
                        pending_refs.append((cname, _norm(str(v["t"])), _pk_sig_from_doc_id(v)))

                # Verify embedded single-owner & duplicated child arrays
                for rr in emb_rels_by_root.get(cname, []):
                    ct_n = _norm(rr.child_table)
                    fname = rr.target_field_path.split(".")[-1].removesuffix("[]")
                    val = doc.get(fname)
                    cdocs = [val] if (rr.mapping_type == "EMBED_ONE" and isinstance(val, dict)) else (val if isinstance(val, list) else [])
                    for cd in cdocs:
                        total_embedded_occ += 1
                        csig = _pk_sig_from_doc_id(cd["_id"])
                        child_seen_single_emb[ct_n].add(csig)
                        reconstructed_count_by_tbl[ct_n] += 1
                        c_exp = child_src_maps[ct_n].get(csig)
                        if c_exp is None:
                            unexpected_dest_rows.append({"collection": cname, "table": ct_n, "pk_sig": csig, "reason": "UNEXPECTED_EMBEDDED_CHILD"})
                        else:
                            c_act = hash_reconstructed_sql_row(cat_tables[ct_n], _reconstruct_row_dict(cd, cat_tables[ct_n]))
                            if c_act != c_exp:
                                mismatched_rows.append({"table": ct_n, "pk_sig": csig, "layer": "embedded", "expected_sha": c_exp, "actual_sha": c_act})

                for rr in dup_rels_by_root.get(cname, []):
                    ct_n = _norm(rr.child_table)
                    fname = rr.target_field_path.split(".")[-1].removesuffix("[]")
                    cdocs = doc.get(fname) or []
                    for cd in cdocs:
                        total_dup_occ += 1
                        dup_count_by_rel[rr.relationship_id] += 1
                        csig = _pk_sig_from_doc_id(cd["_id"])
                        c_exp = child_src_maps[ct_n].get(csig)
                        if c_exp is None:
                            dup_inconsistencies.append({"rel": rr.relationship_id, "pk_sig": csig, "reason": "UNEXPECTED_DUPLICATE_COPY"})
                        else:
                            c_act = hash_reconstructed_sql_row(cat_tables[ct_n], _reconstruct_row_dict(cd, cat_tables[ct_n]))
                            if c_act != c_exp:
                                dup_inconsistencies.append({"rel": rr.relationship_id, "pk_sig": csig, "reason": "DUPLICATE_CONTENT_MISMATCH"})

                # Reconstruct B1 R1 peer reference-array tuples in exact catalog PK column order
                for e0, e1 in r1_for_root:
                    jt = _norm(e0.child_table)
                    jt_pk_cols = [c.lower() for c in cat_tables[jt].get("primary_key", [])]
                    p_pk_val = did["pk"]
                    if _norm(e0.parent_table) == cname:
                        fn0 = e0.target_field_path.split(".")[-1].removesuffix("[]")
                        c0, c1 = e0.fk_columns[0].lower(), e1.fk_columns[0].lower()
                        for peer_v in doc.get(fn0, []):
                            kv = {c0: p_pk_val, c1: peer_v}
                            tup_sig = _pk_sig_from_values(jt, tuple(kv[k] for k in jt_pk_cols))
                            r1_reconstructed[jt][0].add(tup_sig)
                    elif _norm(e1.parent_table) == cname:
                        fn1 = e1.target_field_path.split(".")[-1].removesuffix("[]")
                        c0, c1 = e0.fk_columns[0].lower(), e1.fk_columns[0].lower()
                        for peer_v in doc.get(fn1, []):
                            kv = {c0: peer_v, c1: p_pk_val}
                            tup_sig = _pk_sig_from_values(jt, tuple(kv[k] for k in jt_pk_cols))
                            r1_reconstructed[jt][1].add(tup_sig)
        finally:
            cursor.close()

        # Check for missing source rows in root table
        missing_root = set(root_src_map) - seen_root_pks
        for ms in sorted(missing_root)[:20]:
            missing_source_rows.append({"table": cname, "pk_sig": ms, "reason": "MISSING_ROOT_DOC"})
        for ct_n, c_seen in child_seen_single_emb.items():
            missing_ch = set(child_src_maps[ct_n]) - c_seen
            for ms in sorted(missing_ch)[:20]:
                missing_source_rows.append({"table": ct_n, "pk_sig": ms, "reason": "MISSING_EMBEDDED_CHILD"})

        total_local_bson += col_local_bytes
        max_doc_bytes_local = max(max_doc_bytes_local, col_max_local)
        per_collection_bson.append({
            "collection_name": cname,
            "docs": cnt,
            "local_bson_bytes": col_local_bytes,
            "server_bsonsize_bytes": srv_sum,
            "local_max_bytes": col_max_local,
            "server_max_bytes": srv_max,
            "bson_match": (col_local_bytes == srv_sum and col_max_local == srv_max) if run_server_bsonsize else True,
        })

    # 2. Verify all collected __ref_* resolve to persisted root PKs
    for src_col, tgt_tbl, ref_sig in pending_refs:
        if ref_sig not in persisted_root_pks.get(tgt_tbl, set()):
            broken_refs.append({"source_collection": src_col, "target_table": tgt_tbl, "ref_sig": ref_sig})

    # 3. Verify B1 R1 reconstructed junction sets match source digests identically
    for jt, (left_set, right_set) in r1_reconstructed.items():
        src_junc = set(_load_tbl_digests(jt))
        reconstructed_count_by_tbl[jt] = len(left_set & right_set)
        if left_set != src_junc or right_set != src_junc:
            r1_mismatches.append({
                "junction_table": jt,
                "source_count": len(src_junc),
                "left_reconstructed_count": len(left_set),
                "right_reconstructed_count": len(right_set),
            })

    # 4. Verify DUPLICATED_EMBEDDING multiplicity matches source non-null FK child counts
    dup_multiplicity_checks = []
    for rr in plan.relationships:
        if rr.mapping_type != "DUPLICATED_EMBEDDING":
            continue
        ct_n = _norm(rr.child_table)
        # Note: if FK is non-null, every child row must appear once; for nullable FK verify <= expected_rows
        exp_c = expected_rows_by_tbl[ct_n]
        act_c = dup_count_by_rel.get(rr.relationship_id, 0)
        ok_m = (act_c == exp_c) if not rr.is_nullable else (0 <= act_c <= exp_c)
        if not ok_m:
            dup_inconsistencies.append({
                "rel": rr.relationship_id,
                "reason": "DUPLICATE_MULTIPLICITY_MISMATCH",
                "expected": exp_c,
                "actual": act_c,
            })
        dup_multiplicity_checks.append({
            "relationship_id": rr.relationship_id,
            "child_table": ct_n,
            "expected_copies": exp_c,
            "actual_copies": act_c,
            "multiplicity_ok": ok_m,
        })

    scon.close()

    bson_matches_phase5 = (
        total_local_bson == spec.expected_bson_bytes
        and max_doc_bytes_local == spec.expected_max_doc_bytes
        and total_root_docs == spec.expected_root_docs
        and (not run_server_bsonsize or (total_server_bson == total_local_bson and max_doc_bytes_server == max_doc_bytes_local))
    )
    all_passed = (
        not extra_cols
        and not missing_cols
        and encode_failures == 0
        and oversized_docs == 0
        and not mismatched_rows
        and not missing_source_rows
        and not unexpected_dest_rows
        and not broken_refs
        and not dup_inconsistencies
        and not r1_mismatches
        and bson_matches_phase5
    )

    return {
        "target_db_name": spec.target_db_name,
        "physical_target_id": spec.physical_target_id,
        "dataset": spec.dataset,
        "status": "PASS" if all_passed else "FAIL",
        "extra_collections": extra_cols,
        "missing_collections": missing_cols,
        "expected_root_docs": spec.expected_root_docs,
        "actual_root_docs": total_root_docs,
        "embedded_occurrences": total_embedded_occ,
        "duplicate_occurrences": total_dup_occ,
        "expected_phase5_bson_bytes": spec.expected_bson_bytes,
        "actual_local_bson_bytes": total_local_bson,
        "actual_server_bsonsize_bytes": total_server_bson,
        "expected_phase5_max_doc_bytes": spec.expected_max_doc_bytes,
        "actual_local_max_doc_bytes": max_doc_bytes_local,
        "actual_server_max_doc_bytes": max_doc_bytes_server,
        "bson_matches_phase5": bson_matches_phase5,
        "max_nesting_depth": max_depth_seen,
        "encode_failures": encode_failures,
        "oversized_docs": oversized_docs,
        "mismatched_rows_count": len(mismatched_rows),
        "mismatched_rows_sample": mismatched_rows[:10],
        "missing_source_rows_count": len(missing_source_rows),
        "missing_source_rows_sample": missing_source_rows[:10],
        "unexpected_dest_rows_count": len(unexpected_dest_rows),
        "unexpected_dest_rows_sample": unexpected_dest_rows[:10],
        "references_checked": len(pending_refs),
        "broken_refs_count": len(broken_refs),
        "broken_refs_sample": broken_refs[:10],
        "dup_multiplicity_checks": dup_multiplicity_checks,
        "dup_inconsistencies_count": len(dup_inconsistencies),
        "dup_inconsistencies_sample": dup_inconsistencies[:10],
        "r1_mismatches": r1_mismatches,
        "reconstructed_row_counts_by_table": dict(sorted(reconstructed_count_by_tbl.items())),
        "per_collection_bson": per_collection_bson,
    }
