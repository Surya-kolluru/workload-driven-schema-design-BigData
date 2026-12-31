"""Shared streaming relational-to-BSON document builder (Phase 5 & future Phase 6 ETL).

Reads MySQL 8 in bounded batches (never loads full TPC-H tables into RAM) and constructs
exact, deterministic BSON-ready Python dicts driven strictly by a `SchemaMappingPlan`.
"""
from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterator
from typing import Any

import pymysql
import pymysql.cursors

from schema_mig.bson_feasibility.identity import make_doc_id, make_ref_value
from schema_mig.bson_feasibility.type_mapping import sql_value_to_bson
from schema_mig.schema.models import (
    CollectionSpec,
    RelationshipMappingRecord,
    SchemaMappingPlan,
)


def _norm(s: str) -> str:
    return s.strip("`").lower()


def _q(name: str) -> str:
    return f"`{name.replace('`', '``')}`"


def _col_select_exprs(tinfo: dict[str, Any]) -> tuple[list[str], list[tuple[str, str]]]:
    """Return SQL SELECT expressions and (logical_col_name, sql_data_type) pairs."""
    exprs: list[str] = []
    meta: list[tuple[str, str]] = []
    for c in tinfo.get("columns", []):
        cn = c["name"]
        dt_str = c["data_type"].lower()
        if dt_str == "geometry":
            exprs.append(f"ST_AsWKB({_q(cn)}) AS {_q(cn)}")
            exprs.append(f"ST_SRID({_q(cn)}) AS {_q(f'__srid_{cn}')}")
        else:
            exprs.append(_q(cn))
        meta.append((cn, dt_str))
    return exprs, meta


def row_dict_to_bson_doc(
    table_name: str,
    row: dict[str, Any],
    tinfo: dict[str, Any],
    *,
    include_doc_id: bool = True,
) -> dict[str, Any]:
    """Convert one SQL row dict to a lossless BSON dict with collision detection."""
    pk_cols = list(tinfo.get("primary_key", []))
    doc: dict[str, Any] = {}
    if include_doc_id and pk_cols:
        pk_vals = tuple(row[c] for c in pk_cols)
        doc["_id"] = make_doc_id(table_name, pk_vals)
    for c in tinfo.get("columns", []):
        cn = c["name"]
        if cn in doc:
            raise ValueError(f"FIELD_PATH_COLLISION: column '{cn}' collides with reserved key on '{table_name}'")
        dt_str = c["data_type"].lower()
        srid = int(row.get(f"__srid_{cn}", 0) or 0) if dt_str == "geometry" else 0
        doc[cn] = sql_value_to_bson(row.get(cn), dt_str, srid=srid)
    return doc


def _field_name_from_path(target_field_path: str) -> str:
    """Extract leaf field name from 'parent.child_field[]' or 'parent.child_field'."""
    part = target_field_path.split(".")[-1]
    return part.removesuffix("[]")


def _fetch_children_by_fk_batch(
    conn: pymysql.Connection,
    database: str,
    child_table: str,
    child_tinfo: dict[str, Any],
    fk_cols: list[str],
    parent_keys: list[tuple[Any, ...]],
) -> dict[tuple[Any, ...], list[dict[str, Any]]]:
    """Indexed batched retrieval of child rows matching a batch of parent keys."""
    if not parent_keys:
        return {}
    exprs, _ = _col_select_exprs(child_tinfo)
    pk_cols = list(child_tinfo.get("primary_key", []))
    order_clause = ", ".join(_q(c) for c in pk_cols) if pk_cols else ", ".join(_q(c) for c in fk_cols)
    if len(fk_cols) == 1:
        placeholders = ", ".join(["%s"] * len(parent_keys))
        where_sql = f"{_q(fk_cols[0])} IN ({placeholders})"
        params = [k[0] for k in parent_keys]
    else:
        tuple_cols = "(" + ", ".join(_q(c) for c in fk_cols) + ")"
        one_ph = "(" + ", ".join(["%s"] * len(fk_cols)) + ")"
        where_sql = f"{tuple_cols} IN ({', '.join([one_ph] * len(parent_keys))})"
        params = [v for k in parent_keys for v in k]

    sql = f"SELECT {', '.join(exprs)} FROM {_q(database)}.{_q(child_table)} WHERE {where_sql} ORDER BY {order_clause}"
    grouped: dict[tuple[Any, ...], list[dict[str, Any]]] = defaultdict(list)
    with conn.cursor(pymysql.cursors.DictCursor) as cur:
        cur.execute(sql, params)
        for crow in cur.fetchall():
            k = tuple(crow[c] for c in fk_cols)
            grouped[k].append(crow)
    return grouped


def _fetch_r1_peer_ids_batch(
    conn: pymysql.Connection,
    database: str,
    junction_table: str,
    local_fk_cols: list[str],
    peer_fk_cols: list[str],
    parent_keys: list[tuple[Any, ...]],
) -> dict[tuple[Any, ...], list[Any]]:
    """Fetch peer FK IDs from pure binary junction table for B1 BIDIRECTIONAL_REFERENCE_ARRAY."""
    if not parent_keys:
        return {}
    sel_cols = ", ".join(_q(c) for c in local_fk_cols + peer_fk_cols)
    if len(local_fk_cols) == 1:
        placeholders = ", ".join(["%s"] * len(parent_keys))
        where_sql = f"{_q(local_fk_cols[0])} IN ({placeholders})"
        params = [k[0] for k in parent_keys]
    else:
        tuple_cols = "(" + ", ".join(_q(c) for c in local_fk_cols) + ")"
        one_ph = "(" + ", ".join(["%s"] * len(local_fk_cols)) + ")"
        where_sql = f"{tuple_cols} IN ({', '.join([one_ph] * len(parent_keys))})"
        params = [v for k in parent_keys for v in k]
    ord_sql = ", ".join(_q(c) for c in local_fk_cols + peer_fk_cols)
    sql = f"SELECT {sel_cols} FROM {_q(database)}.{_q(junction_table)} WHERE {where_sql} ORDER BY {ord_sql}"
    out: dict[tuple[Any, ...], list[Any]] = defaultdict(list)
    with conn.cursor(pymysql.cursors.DictCursor) as cur:
        cur.execute(sql, params)
        for r in cur.fetchall():
            lk = tuple(r[c] for c in local_fk_cols)
            pv = r[peer_fk_cols[0]] if len(peer_fk_cols) == 1 else [r[c] for c in peer_fk_cols]
            out[lk].append(pv)
    return out


def stream_collection_documents(
    conn_root: pymysql.Connection,
    conn_aux: pymysql.Connection,
    database: str,
    catalog: dict[str, Any],
    plan: SchemaMappingPlan,
    col_spec: CollectionSpec,
    *,
    batch_size: int = 500,
) -> Iterator[tuple[dict[str, Any], int]]:
    """Stream exact BSON-ready documents for one root collection.

    Yields `(document_dict, embedded_child_row_count)` using bounded memory.
    Uses two separate MySQL connections: `conn_root` for the unbuffered `SSCursor`,
    and `conn_aux` for indexed batched child/reference-array retrievals.
    """
    cat_tables = {_norm(k): v for k, v in catalog.get("tables", {}).items()}
    root_t = _norm(col_spec.root_table)
    root_tinfo = cat_tables[root_t]
    root_pk = list(root_tinfo.get("primary_key", []))
    exprs, _ = _col_select_exprs(root_tinfo)
    order_sql = f" ORDER BY {', '.join(_q(c) for c in root_pk)}" if root_pk else ""
    sql_root = f"SELECT {', '.join(exprs)} FROM {_q(database)}.{_q(root_t)}{order_sql}"

    # Determine incoming embedding / R1 ref-array relationships targeting THIS root collection
    emb_rels: list[RelationshipMappingRecord] = [
        r for r in plan.relationships
        if _norm(r.target_collection) == root_t
        and r.mapping_type in ("EMBED_ONE", "EMBED_MANY", "DUPLICATED_EMBEDDING")
        and _norm(r.parent_table) == root_t
    ]
    # Also find nested embedding edges (e.g., parent -> child -> grandchild)
    child_to_nested: dict[str, list[RelationshipMappingRecord]] = defaultdict(list)
    for r in plan.relationships:
        if (
            _norm(r.target_collection) == root_t
            and r.mapping_type in ("EMBED_ONE", "EMBED_MANY", "DUPLICATED_EMBEDDING")
            and _norm(r.parent_table) != root_t
        ):
            child_to_nested[_norm(r.parent_table)].append(r)

    # Pure binary junction R1 ref-array edges targeting THIS root collection
    r1_edges: list[tuple[RelationshipMappingRecord, RelationshipMappingRecord]] = []
    rels_by_child: dict[str, list[RelationshipMappingRecord]] = defaultdict(list)
    for r in plan.relationships:
        if r.mapping_type == "BIDIRECTIONAL_REFERENCE_ARRAY":
            rels_by_child[_norm(r.child_table)].append(r)
    for edges in rels_by_child.values():
        if len(edges) == 2:
            e0, e1 = edges[0], edges[1]
            if _norm(e0.parent_table) == root_t:
                r1_edges.append((e0, e1))
            elif _norm(e1.parent_table) == root_t:
                r1_edges.append((e1, e0))

    # Outgoing reference fields stored on THIS collection (preserve explicit typed ref metadata)
    out_ref_rels = [
        r for r in plan.relationships
        if _norm(r.child_table) == root_t and r.mapping_type in ("REFERENCE", "ASSOCIATION_COLLECTION", "DUPLICATED_EMBEDDING")
    ]

    with conn_root.cursor(pymysql.cursors.SSDictCursor) as cur_root:
        cur_root.execute(sql_root)
        while True:
            batch = cur_root.fetchmany(batch_size)
            if not batch:
                break

            parent_docs: list[dict[str, Any]] = []
            parent_pks: list[tuple[Any, ...]] = []
            for prow in batch:
                doc = row_dict_to_bson_doc(root_t, prow, root_tinfo, include_doc_id=True)
                # Store explicit typed reference descriptor alongside original FK column(s)
                for rr in out_ref_rels:
                    rk = f"__ref_{'_'.join(rr.fk_columns)}"
                    if rk in doc:
                        raise ValueError(f"FIELD_PATH_COLLISION: '{rk}' on '{root_t}'")
                    fvals = tuple(prow.get(c) for c in rr.fk_columns)
                    doc[rk] = make_ref_value(rr.parent_table, fvals)
                parent_docs.append(doc)
                parent_pks.append(tuple(prow[c] for c in root_pk))

            emb_counts = [0] * len(parent_docs)

            # Attach R1 bidirectional reference ID arrays (exact tuple endpoints)
            for local_e, peer_e in r1_edges:
                field_nm = _field_name_from_path(local_e.target_field_path)
                peer_map = _fetch_r1_peer_ids_batch(
                    conn_aux, database, _norm(local_e.child_table),
                    local_e.fk_columns, peer_e.fk_columns, parent_pks,
                )
                for doc, pk_t in zip(parent_docs, parent_pks):
                    if field_nm in doc:
                        raise ValueError(f"FIELD_PATH_COLLISION: '{field_nm}' on '{root_t}'")
                    doc[field_nm] = peer_map.get(pk_t, [])

            # Attach embedded child arrays / subdocs (and recursively attach nested edges if any)
            for er in emb_rels:
                ct = _norm(er.child_table)
                ct_info = cat_tables[ct]
                field_nm = _field_name_from_path(er.target_field_path)
                # Lookup keys on parent match er.referenced_columns
                ref_cols = er.referenced_columns
                lookup_keys = [tuple(row[c] for c in ref_cols) for row in batch]
                unique_keys = list(dict.fromkeys(lookup_keys))
                cmap = _fetch_children_by_fk_batch(conn_aux, database, ct, ct_info, er.fk_columns, unique_keys)

                # Recursively load nested children if this child itself embeds grandchildren
                nested_edges = child_to_nested.get(ct, [])
                nested_maps: dict[str, dict[tuple[Any, ...], list[dict[str, Any]]]] = {}
                if nested_edges:
                    all_child_rows = [r for k in cmap.values() for r in k]
                    for ne in nested_edges:
                        gct = _norm(ne.child_table)
                        ginfo = cat_tables[gct]
                        c_keys = list(dict.fromkeys(tuple(cr[c] for c in ne.referenced_columns) for cr in all_child_rows))
                        nested_maps[ne.relationship_id] = _fetch_children_by_fk_batch(
                            conn_aux, database, gct, ginfo, ne.fk_columns, c_keys
                        )

                for i, (doc, lkey) in enumerate(zip(parent_docs, lookup_keys)):
                    if field_nm in doc:
                        raise ValueError(f"FIELD_PATH_COLLISION: '{field_nm}' on '{root_t}'")
                    crows = cmap.get(lkey, [])
                    cdocs: list[dict[str, Any]] = []
                    for cr in crows:
                        cdoc = row_dict_to_bson_doc(ct, cr, ct_info, include_doc_id=True)
                        for ne in nested_edges:
                            gct = _norm(ne.child_table)
                            ginfo = cat_tables[gct]
                            gfield = _field_name_from_path(ne.target_field_path)
                            gkey = tuple(cr[c] for c in ne.referenced_columns)
                            grows = nested_maps[ne.relationship_id].get(gkey, [])
                            gdocs = [row_dict_to_bson_doc(gct, gr, ginfo, include_doc_id=True) for gr in grows]
                            cdoc[gfield] = gdocs[0] if (ne.mapping_type == "EMBED_ONE" and gdocs) else (None if ne.mapping_type == "EMBED_ONE" else gdocs)
                            emb_counts[i] += len(gdocs)
                        cdocs.append(cdoc)
                    emb_counts[i] += len(cdocs)
                    if er.mapping_type == "EMBED_ONE":
                        doc[field_nm] = cdocs[0] if cdocs else None
                    else:
                        doc[field_nm] = cdocs

            for doc, ec in zip(parent_docs, emb_counts):
                yield doc, ec
