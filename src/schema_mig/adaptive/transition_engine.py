"""Offline MongoDB-to-MongoDB physical schema transition preserving committed writes (Section 12)."""
from __future__ import annotations

import hashlib
import json
import time
from collections import defaultdict
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from pymongo.database import Database

from schema_mig.adaptive.models import TransitionMeasurement
from schema_mig.bson_feasibility.document_builder import (
    make_doc_id,
    make_ref_value,
    row_dict_to_bson_doc,
)
from schema_mig.bson_feasibility.size_calculator import (
    HARD_BSON_LIMIT_BYTES,
    check_bson_boundary,
    encode_exact_bson_bytes,
)
from schema_mig.bson_feasibility.type_mapping import (
    SHARED_CODEC_OPTIONS,
    bson_value_to_logical_sql,
)
from schema_mig.migration.index_manager import provision_indexes_for_database
from schema_mig.migration.models import TargetOwnershipRecord
from schema_mig.migration.schema_validation import build_collection_validator
from schema_mig.migration.target_provisioner import (
    OWNERSHIP_COLLECTION,
    drop_owned_target_safely,
)
from schema_mig.schema.models import RelationshipMappingRecord, SchemaMappingPlan
from schema_mig.verification.mutation_verifier import compute_mongo_table_digests


def _norm(s: str) -> str:
    return s.strip("`").lower()


def _pk_tuple(row: dict[str, Any], pk_cols: list[str]) -> tuple[Any, ...]:
    return tuple(row[c] for c in pk_cols)


def reconstruct_logical_tables_from_mongo(
    db: Database[dict[str, Any]],
    plan: SchemaMappingPlan,
    catalog: dict[str, Any],
) -> dict[str, list[dict[str, Any]]]:
    """Reconstruct complete relational table rows from persisted MongoDB documents (preserving committed writes!)."""
    cat_tables = {_norm(k): v for k, v in catalog.get("tables", {}).items()}
    root_by_tbl = {_norm(c.root_table): _norm(c.collection_name) for c in plan.collections}
    tables_by_pk: dict[str, dict[tuple[Any, ...], dict[str, Any]]] = defaultdict(dict)

    # 1. Extract all root collections directly
    for tname, cname in sorted(root_by_tbl.items()):
        tinfo = cat_tables[tname]
        pk_cols = list(tinfo.get("primary_key", []))
        col = db.get_collection(cname, codec_options=SHARED_CODEC_OPTIONS)
        for doc in col.find({}):
            row: dict[str, Any] = {}
            for c in tinfo.get("columns", []):
                cn = c["name"]
                dt_str = c["data_type"].lower()
                if dt_str == "geometry" and isinstance(doc.get(cn), dict) and "wkb" in doc[cn]:
                    row[cn] = bytes(doc[cn]["wkb"])
                    row[f"__srid_{cn}"] = int(doc[cn].get("srid", 0) or 0)
                else:
                    row[cn] = bson_value_to_logical_sql(doc.get(cn), dt_str)
            pk_key = _pk_tuple(row, pk_cols) if pk_cols else (len(tables_by_pk[tname]),)
            tables_by_pk[tname][pk_key] = row

    # 2. Extract any non-root tables exclusively stored as EMBED_ONE / EMBED_MANY subdocs
    for rr in plan.relationships:
        ct = _norm(rr.child_table)
        if ct in root_by_tbl:
            continue
        if rr.mapping_type not in ("EMBED_ONE", "EMBED_MANY"):
            continue
        cname = _norm(rr.target_collection)
        tinfo = cat_tables[ct]
        pk_cols = list(tinfo.get("primary_key", []))
        field_name = rr.target_field_path.split(".")[-1].removesuffix("[]")
        col = db.get_collection(cname, codec_options=SHARED_CODEC_OPTIONS)
        for pdoc in col.find({}):
            sub_raw = pdoc.get(field_name)
            if sub_raw is None:
                continue
            sub_list = sub_raw if isinstance(sub_raw, list) else [sub_raw]
            for sdoc in sub_list:
                row = {}
                for c in tinfo.get("columns", []):
                    cn = c["name"]
                    row[cn] = bson_value_to_logical_sql(sdoc.get(cn), c["data_type"].lower())
                pk_key = _pk_tuple(row, pk_cols) if pk_cols else (len(tables_by_pk[ct]),)
                tables_by_pk[ct][pk_key] = row

    # Sort rows deterministically by PK
    out: dict[str, list[dict[str, Any]]] = {}
    for tname, tinfo in sorted(cat_tables.items()):
        pk_cols = list(tinfo.get("primary_key", []))
        items = list(tables_by_pk[tname].items())
        items.sort(key=lambda kv: repr(kv[0]) if pk_cols else str(kv[0]))
        out[tname] = [kv[1] for kv in items]
    return out


def transform_logical_tables_to_plan_docs(
    tables_rows: dict[str, list[dict[str, Any]]],
    target_plan: SchemaMappingPlan,
    catalog: dict[str, Any],
) -> dict[str, list[dict[str, Any]]]:
    """Assemble exact target MongoDB documents directly from reconstructed logical rows."""
    cat_tables = {_norm(k): v for k, v in catalog.get("tables", {}).items()}
    emb_by_parent: dict[str, list[RelationshipMappingRecord]] = defaultdict(list)
    r1_by_parent: dict[str, list[tuple[RelationshipMappingRecord, RelationshipMappingRecord]]] = defaultdict(list)
    r1_groups: dict[str, list[RelationshipMappingRecord]] = defaultdict(list)
    out_refs_by_child: dict[str, list[RelationshipMappingRecord]] = defaultdict(list)

    for rr in target_plan.relationships:
        if rr.mapping_type in ("REFERENCE", "ASSOCIATION_COLLECTION", "DUPLICATED_EMBEDDING"):
            out_refs_by_child[_norm(rr.child_table)].append(rr)
        if rr.mapping_type in ("EMBED_ONE", "EMBED_MANY", "DUPLICATED_EMBEDDING"):
            emb_by_parent[_norm(rr.parent_table)].append(rr)
        elif rr.mapping_type == "BIDIRECTIONAL_REFERENCE_ARRAY":
            r1_groups[_norm(rr.child_table)].append(rr)

    for edges in r1_groups.values():
        if len(edges) == 2:
            r1_by_parent[_norm(edges[0].parent_table)].append((edges[0], edges[1]))
            r1_by_parent[_norm(edges[1].parent_table)].append((edges[1], edges[0]))

    # Index child rows by parent FK tuple for O(1) lookup
    child_groups: dict[tuple[str, str], dict[tuple[Any, ...], list[dict[str, Any]]]] = {}
    for parent_t, rels in emb_by_parent.items():
        for rr in rels:
            ct = _norm(rr.child_table)
            fk_cols = list(rr.fk_columns)
            grp: dict[tuple[Any, ...], list[dict[str, Any]]] = defaultdict(list)
            for crow in tables_rows.get(ct, []):
                k = tuple(crow[c] for c in fk_cols)
                if all(v is not None for v in k):
                    grp[k].append(crow)
            child_groups[(parent_t, rr.relationship_id)] = grp

    r1_peer_groups: dict[tuple[str, str], dict[tuple[Any, ...], list[Any]]] = {}
    for p_tbl, pairs in r1_by_parent.items():
        for local_e, peer_e in pairs:
            junc = _norm(local_e.child_table)
            mp: dict[tuple[Any, ...], list[Any]] = defaultdict(list)
            for jrow in tables_rows.get(junc, []):
                lk = tuple(jrow[c] for c in local_e.fk_columns)
                pk_peer = tuple(jrow[c] for c in peer_e.fk_columns)
                pv = pk_peer[0] if len(pk_peer) == 1 else list(pk_peer)
                if pv not in mp[lk]:
                    mp[lk].append(pv)
            r1_peer_groups[(p_tbl, local_e.relationship_id)] = mp

    docs_by_col: dict[str, list[dict[str, Any]]] = {}
    for col_spec in sorted(target_plan.collections, key=lambda c: c.collection_name):
        cname = _norm(col_spec.collection_name)
        rtbl = _norm(col_spec.root_table)
        tinfo = cat_tables[rtbl]
        pk_cols = list(tinfo.get("primary_key", []))
        docs: list[dict[str, Any]] = []

        for prow in tables_rows.get(rtbl, []):
            doc = row_dict_to_bson_doc(rtbl, prow, tinfo, include_doc_id=True)
            # Attach outgoing FK __ref_* descriptors matching schema_validation & document_builder
            for rr in out_refs_by_child.get(rtbl, []):
                fk_cols = list(rr.fk_columns)
                ref_tbl = _norm(rr.parent_table)
                fk_vals = tuple(prow[c] for c in fk_cols)
                ref_name = f"__ref_{'_'.join(fk_cols)}"
                if any(v is None for v in fk_vals):
                    doc[ref_name] = None
                else:
                    doc[ref_name] = make_ref_value(ref_tbl, fk_vals)

            pk_vals = tuple(prow[c] for c in pk_cols)
            for rr in emb_by_parent.get(rtbl, []):
                ct = _norm(rr.child_table)
                ct_info = cat_tables[ct]
                field_name = rr.target_field_path.split(".")[-1].removesuffix("[]")
                matched = child_groups.get((rtbl, rr.relationship_id), {}).get(pk_vals, [])
                subdocs: list[dict[str, Any]] = []
                for crow in matched:
                    sd = row_dict_to_bson_doc(ct, crow, ct_info, include_doc_id=True)
                    for crr in out_refs_by_child.get(ct, []):
                        cfk_cols = list(crr.fk_columns)
                        cref_tbl = _norm(crr.parent_table)
                        cfk_vals = tuple(crow[c] for c in cfk_cols)
                        cref_name = f"__ref_{'_'.join(cfk_cols)}"
                        sd[cref_name] = None if any(v is None for v in cfk_vals) else make_ref_value(cref_tbl, cfk_vals)
                    subdocs.append(sd)
                if rr.mapping_type == "EMBED_ONE":
                    doc[field_name] = subdocs[0] if subdocs else None
                else:
                    doc[field_name] = subdocs

            for local_e, _peer_e in r1_by_parent.get(rtbl, []):
                field_name = local_e.target_field_path.split(".")[-1].removesuffix("[]")
                doc[field_name] = sorted(r1_peer_groups.get((rtbl, local_e.relationship_id), {}).get(pk_vals, []))

            docs.append(doc)
        docs_by_col[cname] = docs
    return docs_by_col


def execute_offline_mongo_transition(
    client: Any,
    *,
    transition_id: str,
    dataset: str,
    source_db_name: str,
    target_db_name: str,
    old_plan: SchemaMappingPlan,
    new_plan: SchemaMappingPlan,
    catalog: dict[str, Any],
    old_logical_id: str,
    new_logical_id: str,
    transition_label: str = "FORCED_FUNCTIONAL_TRANSITION",
    inject_validation_failure: bool = False,
) -> TransitionMeasurement:
    """Reconstruct committed MongoDB state -> rebuild target plan -> validate -> safe cutover/rollback."""
    for dbn in (source_db_name, target_db_name):
        if not dbn.startswith("smig_"):
            raise PermissionError(f"REFUSING_UNOWNED_TRANSITION_DB: '{dbn}'")

    old_db = client[source_db_name]
    new_db = client[target_db_name]
    if new_db.list_collection_names():
        drop_owned_target_safely(client, target_db_name)

    t_all0 = time.perf_counter()

    # 1. Reconstruct committed logical tables from source MongoDB
    t0 = time.perf_counter()
    old_digests = compute_mongo_table_digests(old_db, old_plan, catalog)
    tables_rows = reconstruct_logical_tables_from_mongo(old_db, old_plan, catalog)
    t_recon = time.perf_counter() - t0

    # 2. Transform into new_plan BSON documents + validate hard 16 MiB limit
    t0 = time.perf_counter()
    docs_by_col = transform_logical_tables_to_plan_docs(tables_rows, new_plan, catalog)
    max_doc_bytes = 0
    total_root_docs = 0
    for col_docs in docs_by_col.values():
        for d in col_docs:
            b, depth = encode_exact_bson_bytes(d)
            b_ok, b_err = check_bson_boundary(b, depth, hard_limit=HARD_BSON_LIMIT_BYTES)
            if not b_ok:
                raise RuntimeError(f"TRANSITION_BSON_EXCEEDED: {b} > {HARD_BSON_LIMIT_BYTES} ({b_err})")
            max_doc_bytes = max(max_doc_bytes, b)
            total_root_docs += 1
    t_trans = time.perf_counter() - t0

    # 3. Provision validators + bulk insert into staging target_db
    t0 = time.perf_counter()
    now_str = datetime.now(UTC).isoformat()
    own_rec = TargetOwnershipRecord(
        target_db_name=target_db_name,
        run_id=transition_id,
        source_dataset=dataset,
        source_snapshot_fingerprint=hashlib.sha256(source_db_name.encode("utf-8")).hexdigest(),
        representative_logical_id=new_logical_id,
        covered_logical_ids=[new_logical_id],
        plan_sha256=hashlib.sha256(new_plan.model_dump_json().encode("utf-8")).hexdigest(),
        physical_fingerprint=hashlib.sha256(target_db_name.encode("utf-8")).hexdigest(),
        deployment_fingerprint=hashlib.sha256(target_db_name.encode("utf-8")).hexdigest(),
        creation_state="PROVISIONED",
        completion_state="IN_PROGRESS",
        data_integrity_status="PENDING",
        index_status="PENDING",
        created_at_utc=now_str,
        updated_at_utc=now_str,
    )
    new_db[OWNERSHIP_COLLECTION].replace_one(
        {"_id": "project_ownership"},
        {"_id": "project_ownership", **own_rec.model_dump()},
        upsert=True,
    )
    for col_spec in sorted(new_plan.collections, key=lambda c: c.collection_name):
        cname = _norm(col_spec.collection_name)
        val_cfg = build_collection_validator(new_plan, col_spec, catalog)
        new_db.create_collection(
            cname,
            validator=val_cfg["validator"],
            validationLevel=val_cfg["validationLevel"],
            validationAction=val_cfg["validationAction"],
        )
        col_docs = docs_by_col.get(cname, [])
        if col_docs:
            new_db[cname].insert_many(col_docs, ordered=True)
    t_load = time.perf_counter() - t0

    # 4. Provision indexes cleanly
    t0 = time.perf_counter()
    provision_indexes_for_database(new_db, new_plan, catalog)
    t_idx = time.perf_counter() - t0

    # Controlled failure-injection recovery drill (corrupt staging target before validation!)
    if inject_validation_failure:
        first_col = min(docs_by_col.keys())
        new_db[first_col].delete_one({})

    # 5. Pre-cutover logical equivalence + reference integrity check
    t0 = time.perf_counter()
    new_digests = compute_mongo_table_digests(new_db, new_plan, catalog)
    logical_eq = (old_digests == new_digests)

    # Check every root __ref_* target exists in target DB
    root_pks: dict[str, set[str]] = defaultdict(set)
    for col_spec in new_plan.collections:
        rtbl = _norm(col_spec.root_table)
        cname = _norm(col_spec.collection_name)
        for d in new_db[cname].find({}, {"_id": 1}):
            root_pks[rtbl].add(json.dumps(d["_id"], sort_keys=True, default=str))
    out_refs_new: dict[str, list[RelationshipMappingRecord]] = defaultdict(list)
    for rr in new_plan.relationships:
        if rr.mapping_type in ("REFERENCE", "ASSOCIATION_COLLECTION", "DUPLICATED_EMBEDDING"):
            out_refs_new[_norm(rr.child_table)].append(rr)
    broken_refs = 0
    for col_spec in new_plan.collections:
        cname = _norm(col_spec.collection_name)
        rtbl = _norm(col_spec.root_table)
        rels = out_refs_new.get(rtbl, [])
        for d in new_db[cname].find({}):
            for rr in rels:
                ref_name = f"__ref_{'_'.join(rr.fk_columns)}"
                rv = d.get(ref_name)
                if rv is not None:
                    reft = _norm(rr.parent_table)
                    if json.dumps(rv, sort_keys=True, default=str) not in root_pks[reft]:
                        broken_refs += 1
    ref_ok = (broken_refs == 0)
    t_ver = time.perf_counter() - t0

    # 6. Atomic cutover or safe rollback keeping old_db intact!
    t0 = time.perf_counter()
    if logical_eq and ref_ok:
        new_db[OWNERSHIP_COLLECTION].update_one(
            {"_id": "project_ownership"},
            {"$set": {"completion_state": "COMPLETED", "cutover_at_utc": datetime.now(UTC).isoformat()}},
        )
        t_cut = time.perf_counter() - t0
        t_tot = time.perf_counter() - t_all0
        return TransitionMeasurement(
            transition_id=transition_id,
            dataset=dataset,
            source_db=source_db_name,
            target_db=target_db_name,
            old_logical_id=old_logical_id,
            new_logical_id=new_logical_id,
            transition_label=transition_label,  # type: ignore[arg-type]
            committed_writes_preserved=True,
            logical_state_equivalent=True,
            reference_integrity_ok=True,
            max_doc_bson_bytes=max_doc_bytes,
            root_docs_migrated=total_root_docs,
            reconstruction_s=round(t_recon, 4),
            transformation_s=round(t_trans, 4),
            target_load_s=round(t_load, 4),
            index_creation_s=round(t_idx, 4),
            verification_s=round(t_ver, 4),
            cutover_s=round(t_cut, 4),
            total_transition_s=round(t_tot, 4),
            service_interruption_s=round(t_cut, 4),
            active_db_after=target_db_name,
            status="PASS",
        )

    # Validation failed -> roll back cleanly, preserve source_db_name intact!
    client.drop_database(target_db_name)
    t_cut = time.perf_counter() - t0
    t_tot = time.perf_counter() - t_all0
    _ = make_doc_id, make_ref_value, Path
    return TransitionMeasurement(
        transition_id=transition_id,
        dataset=dataset,
        source_db=source_db_name,
        target_db=target_db_name,
        old_logical_id=old_logical_id,
        new_logical_id=new_logical_id,
        transition_label=transition_label,  # type: ignore[arg-type]
        committed_writes_preserved=True,
        logical_state_equivalent=logical_eq,
        reference_integrity_ok=ref_ok,
        max_doc_bson_bytes=max_doc_bytes,
        root_docs_migrated=total_root_docs,
        reconstruction_s=round(t_recon, 4),
        transformation_s=round(t_trans, 4),
        target_load_s=round(t_load, 4),
        index_creation_s=round(t_idx, 4),
        verification_s=round(t_ver, 4),
        cutover_s=round(t_cut, 4),
        total_transition_s=round(t_tot, 4),
        service_interruption_s=0.0,
        active_db_after=source_db_name,
        status="ROLLED_BACK_SAFELY",
    )
