"""Generic MySQL 8.4 INFORMATION_SCHEMA catalog extractor (no hardcoded schemas)."""
from __future__ import annotations

import hashlib
import json
from collections import defaultdict
from datetime import UTC, datetime
from typing import Any

import pymysql


def stable_rel_id(child_table: str, fk_cols: list[str], parent_table: str, ref_cols: list[str]) -> str:
    sig = f"{child_table}({','.join(fk_cols)})->{parent_table}({','.join(ref_cols)})"
    digest = hashlib.sha256(sig.encode("utf-8")).hexdigest()[:10]
    return f"rel_{child_table}_to_{parent_table}_{digest}"


def detect_cycles(edges: list[dict[str, Any]]) -> list[list[str]]:
    """Detect directed cycles (including self-loops) in the FK graph (child -> parent)."""
    adj: dict[str, set[str]] = defaultdict(set)
    nodes: set[str] = set()
    for e in edges:
        c, p = e["child_table"], e["parent_table"]
        adj[c].add(p)
        nodes.add(c)
        nodes.add(p)

    cycles: list[list[str]] = []
    seen_sigs: set[tuple[str, ...]] = set()
    # Canonical DFS bounded to simple cycles
    for start in sorted(nodes):
        stack: list[tuple[str, list[str]]] = [(start, [start])]
        while stack:
            node, path = stack.pop()
            for nxt in sorted(adj.get(node, ())):
                if nxt == start:
                    cyc = path + [nxt]
                    sig = tuple(cyc)
                    if sig not in seen_sigs:
                        seen_sigs.add(sig)
                        cycles.append(cyc)
                elif nxt not in path and nxt > start:
                    stack.append((nxt, path + [nxt]))
    return cycles


def _special_type_flags(col_type: str, extra: str) -> list[str]:
    flags: list[str] = []
    low = col_type.lower()
    ex = (extra or "").lower()
    if any(k in low for k in ("geometry", "point", "linestring", "polygon", "multipoint")):
        flags.append("SPATIAL")
    if any(k in low for k in ("blob", "binary")):
        flags.append("BINARY_OR_BLOB")
    if "text" in low:
        flags.append("TEXT")
    if "decimal" in low:
        flags.append("DECIMAL")
    if "enum(" in low:
        flags.append("ENUM")
    if "set(" in low:
        flags.append("SET")
    if "json" in low:
        flags.append("JSON")
    if "year" in low:
        flags.append("YEAR")
    if "on update current_timestamp" in ex or "default_generated" in ex:
        flags.append("AUTO_UPDATED_TIMESTAMP" if "on update" in ex else "DEFAULT_EXPRESSION")
    if "virtual generated" in ex or "stored generated" in ex:
        flags.append("GENERATED")
    return flags


def extract_catalog(
    conn: pymysql.Connection,
    database: str,
    dataset_name: str,
    dataset_version: str,
) -> dict[str, Any]:
    with conn.cursor() as cur:
        cur.execute("SELECT VERSION()")
        mysql_version = str(cur.fetchone()[0])

        # Base tables vs views
        cur.execute(
            "SELECT TABLE_NAME, TABLE_TYPE, ENGINE, TABLE_COLLATION, DATA_LENGTH, INDEX_LENGTH "
            "FROM INFORMATION_SCHEMA.TABLES WHERE TABLE_SCHEMA = %s ORDER BY TABLE_NAME",
            (database,),
        )
        raw_objs = cur.fetchall()
        base_tables = [r for r in raw_objs if r[1] == "BASE TABLE"]
        views = [r[0] for r in raw_objs if r[1] == "VIEW"]

        # Triggers & routines (non-table objects preserved for audit)
        cur.execute(
            "SELECT TRIGGER_NAME, EVENT_OBJECT_TABLE, ACTION_TIMING, EVENT_MANIPULATION "
            "FROM INFORMATION_SCHEMA.TRIGGERS WHERE TRIGGER_SCHEMA = %s ORDER BY TRIGGER_NAME",
            (database,),
        )
        triggers = [
            {"name": r[0], "table": r[1], "timing": r[2], "event": r[3]} for r in cur.fetchall()
        ]
        cur.execute(
            "SELECT ROUTINE_NAME, ROUTINE_TYPE FROM INFORMATION_SCHEMA.ROUTINES "
            "WHERE ROUTINE_SCHEMA = %s ORDER BY ROUTINE_NAME",
            (database,),
        )
        routines = [{"name": r[0], "type": r[1]} for r in cur.fetchall()]

        # Columns
        cur.execute(
            """
            SELECT TABLE_NAME, COLUMN_NAME, ORDINAL_POSITION, DATA_TYPE, COLUMN_TYPE,
                   IS_NULLABLE, COLUMN_DEFAULT, CHARACTER_MAXIMUM_LENGTH,
                   NUMERIC_PRECISION, NUMERIC_SCALE, DATETIME_PRECISION,
                   CHARACTER_SET_NAME, COLLATION_NAME, EXTRA
            FROM INFORMATION_SCHEMA.COLUMNS
            WHERE TABLE_SCHEMA = %s
            ORDER BY TABLE_NAME, ORDINAL_POSITION
            """,
            (database,),
        )
        cols_by_tbl: dict[str, list[dict[str, Any]]] = defaultdict(list)
        for r in cur.fetchall():
            cols_by_tbl[r[0]].append(
                {
                    "name": r[1],
                    "ordinal_position": int(r[2]),
                    "data_type": r[3],
                    "column_type": r[4],
                    "is_nullable": r[5] == "YES",
                    "default": r[6],
                    "char_max_length": int(r[7]) if r[7] is not None else None,
                    "numeric_precision": int(r[8]) if r[8] is not None else None,
                    "numeric_scale": int(r[9]) if r[9] is not None else None,
                    "datetime_precision": int(r[10]) if r[10] is not None else None,
                    "charset": r[11],
                    "collation": r[12],
                    "extra": r[13] or "",
                    "special_flags": _special_type_flags(r[4], r[13] or ""),
                }
            )

        # Indexes, PKs, Unique constraints
        cur.execute(
            """
            SELECT TABLE_NAME, INDEX_NAME, NON_UNIQUE, SEQ_IN_INDEX, COLUMN_NAME, INDEX_TYPE
            FROM INFORMATION_SCHEMA.STATISTICS
            WHERE TABLE_SCHEMA = %s
            ORDER BY TABLE_NAME, INDEX_NAME, SEQ_IN_INDEX
            """,
            (database,),
        )
        idx_map: dict[str, dict[str, dict[str, Any]]] = defaultdict(dict)
        for tbl, idx_name, non_uniq, seq, col, idx_type in cur.fetchall():
            entry = idx_map[tbl].setdefault(
                idx_name,
                {"name": idx_name, "unique": non_uniq == 0, "type": idx_type, "columns": []},
            )
            entry["columns"].append(col)

        # Foreign keys (ordered column tuples)
        cur.execute(
            """
            SELECT kcu.CONSTRAINT_NAME, kcu.TABLE_NAME, kcu.COLUMN_NAME,
                   kcu.REFERENCED_TABLE_NAME, kcu.REFERENCED_COLUMN_NAME,
                   kcu.ORDINAL_POSITION, rc.UPDATE_RULE, rc.DELETE_RULE
            FROM INFORMATION_SCHEMA.KEY_COLUMN_USAGE kcu
            JOIN INFORMATION_SCHEMA.REFERENTIAL_CONSTRAINTS rc
              ON rc.CONSTRAINT_SCHEMA = kcu.CONSTRAINT_SCHEMA
             AND rc.CONSTRAINT_NAME = kcu.CONSTRAINT_NAME
             AND rc.TABLE_NAME = kcu.TABLE_NAME
            WHERE kcu.TABLE_SCHEMA = %s AND kcu.REFERENCED_TABLE_NAME IS NOT NULL
            ORDER BY kcu.TABLE_NAME, kcu.CONSTRAINT_NAME, kcu.ORDINAL_POSITION
            """,
            (database,),
        )
        fk_grouped: dict[tuple[str, str], dict[str, Any]] = {}
        for cname, ctbl, ccol, ptbl, pcol, ord_pos, upd_rule, del_rule in cur.fetchall():
            key = (ctbl, cname)
            entry = fk_grouped.setdefault(
                key,
                {
                    "constraint_name": cname,
                    "child_table": ctbl,
                    "fk_columns": [],
                    "parent_table": ptbl,
                    "referenced_columns": [],
                    "on_update": upd_rule,
                    "on_delete": del_rule,
                },
            )
            entry["fk_columns"].append(ccol)
            entry["referenced_columns"].append(pcol)

        # Build exact table entries with exact COUNT(*)
        tables_out: dict[str, Any] = {}
        for tbl_name, _, engine, collation, data_len, idx_len in base_tables:
            cur.execute(f"SELECT COUNT(*) FROM `{database}`.`{tbl_name}`")
            exact_rows = int(cur.fetchone()[0])

            idxs = list(idx_map[tbl_name].values())
            pk_cols = next((i["columns"] for i in idxs if i["name"] == "PRIMARY"), [])
            unique_constraints = [
                {"name": i["name"], "columns": i["columns"]}
                for i in idxs
                if i["unique"] and i["name"] != "PRIMARY"
            ]
            cols = cols_by_tbl[tbl_name]
            special_cols = [
                {"column": c["name"], "type": c["column_type"], "flags": c["special_flags"]}
                for c in cols
                if c["special_flags"]
            ]

            # Exact NULL count per nullable column (bounded single-pass SQL)
            null_counts: dict[str, int] = {}
            nullable_cols = [c["name"] for c in cols if c["is_nullable"]]
            if nullable_cols and exact_rows > 0:
                exprs = ", ".join(
                    f"SUM(CASE WHEN `{c}` IS NULL THEN 1 ELSE 0 END)" for c in nullable_cols
                )
                cur.execute(f"SELECT {exprs} FROM `{database}`.`{tbl_name}`")
                row = cur.fetchone()
                for c, cnt in zip(nullable_cols, row):
                    null_counts[c] = int(cnt or 0)
            else:
                for c in nullable_cols:
                    null_counts[c] = 0

            tables_out[tbl_name] = {
                "table_id": f"tbl_{tbl_name}",
                "table_name": tbl_name,
                "engine": engine,
                "collation": collation,
                "exact_row_count": exact_rows,
                "physical_data_bytes": int(data_len or 0),
                "physical_index_bytes": int(idx_len or 0),
                "primary_key": pk_cols,
                "is_composite_pk": len(pk_cols) > 1,
                "unique_constraints": unique_constraints,
                "indexes": idxs,
                "columns": cols,
                "null_counts": null_counts,
                "special_columns": special_cols,
            }

    # Build declared relationships + junction/self-ref/cycle metadata
    relationships: list[dict[str, Any]] = []
    fks_by_child: dict[str, list[dict[str, Any]]] = defaultdict(list)
    pair_counts: dict[tuple[str, str], int] = defaultdict(int)
    for fk in sorted(fk_grouped.values(), key=lambda x: (x["child_table"], x["constraint_name"])):
        ctbl = fk["child_table"]
        ptbl = fk["parent_table"]
        fk_cols = fk["fk_columns"]
        ref_cols = fk["referenced_columns"]
        fks_by_child[ctbl].append(fk)
        pair_counts[(ctbl, ptbl)] += 1

        c_meta = tables_out[ctbl]
        col_lookup = {c["name"]: c for c in c_meta["columns"]}
        is_nullable = any(col_lookup[c]["is_nullable"] for c in fk_cols)

        # Declared 1:1 if FK columns exactly match PK or a UNIQUE constraint
        uniq_sets = [tuple(c_meta["primary_key"])] + [
            tuple(u["columns"]) for u in c_meta["unique_constraints"]
        ]
        is_declared_unique = tuple(fk_cols) in uniq_sets
        declared_card = "1:1" if is_declared_unique else "N:1"

        relationships.append(
            {
                "relationship_id": stable_rel_id(ctbl, fk_cols, ptbl, ref_cols),
                "source": "DECLARED_FK",
                "constraint_name": fk["constraint_name"],
                "child_table": ctbl,
                "fk_columns": fk_cols,
                "parent_table": ptbl,
                "referenced_columns": ref_cols,
                "is_composite": len(fk_cols) > 1,
                "is_nullable": is_nullable,
                "is_self_reference": ctbl == ptbl,
                "declared_direction": "child_to_parent",
                "declared_cardinality_child_to_parent": declared_card,
                "on_update": fk["on_update"],
                "on_delete": fk["on_delete"],
            }
        )

    # Mark multi-edge pairs
    for rel in relationships:
        rel["multiple_fks_same_pair"] = pair_counts[(rel["child_table"], rel["parent_table"])] > 1

    # Identify pure/likely M:N junction tables (composite PK covered by >=2 FKs)
    junction_tables: list[dict[str, Any]] = []
    for tbl_name, tmeta in tables_out.items():
        if tmeta["is_composite_pk"] and len(fks_by_child[tbl_name]) >= 2:
            fk_col_union = {c for fk in fks_by_child[tbl_name] for c in fk["fk_columns"]}
            if set(tmeta["primary_key"]).issubset(fk_col_union):
                junction_tables.append(
                    {
                        "table": tbl_name,
                        "primary_key": tmeta["primary_key"],
                        "referenced_parents": sorted({fk["parent_table"] for fk in fks_by_child[tbl_name]}),
                    }
                )

    cycles = detect_cycles(relationships)

    schema_sig = hashlib.sha256(
        json.dumps(
            {
                "tables": {
                    k: {
                        "pk": v["primary_key"],
                        "cols": [(c["name"], c["column_type"], c["is_nullable"]) for c in v["columns"]],
                    }
                    for k, v in sorted(tables_out.items())
                },
                "fks": [
                    (r["child_table"], r["fk_columns"], r["parent_table"], r["referenced_columns"])
                    for r in relationships
                ],
            },
            sort_keys=True,
        ).encode("utf-8")
    ).hexdigest()

    return {
        "dataset": dataset_name,
        "dataset_version": dataset_version,
        "database": database,
        "mysql_version": mysql_version,
        "extracted_at_utc": datetime.now(UTC).isoformat(),
        "schema_fingerprint_sha256": schema_sig,
        "summary": {
            "base_table_count": len(tables_out),
            "view_count": len(views),
            "trigger_count": len(triggers),
            "routine_count": len(routines),
            "declared_fk_count": len(relationships),
            "composite_pk_tables": sorted(k for k, v in tables_out.items() if v["is_composite_pk"]),
            "self_reference_count": sum(1 for r in relationships if r["is_self_reference"]),
            "cycle_count": len(cycles),
            "junction_table_count": len(junction_tables),
            "total_exact_rows": sum(v["exact_row_count"] for v in tables_out.values()),
        },
        "views": views,
        "triggers": triggers,
        "routines": routines,
        "junction_tables": junction_tables,
        "cycles": cycles,
        "tables": tables_out,
        "relationships": relationships,
    }


def render_mermaid_er(catalog: dict[str, Any]) -> str:
    """Render a lightweight, reproducible Mermaid ER diagram from the extracted catalog."""
    lines = ["erDiagram"]
    for tname in sorted(catalog["tables"]):
        clean = tname.replace(" ", "_")
        t = catalog["tables"][tname]
        lines.append(f"    {clean} {{")
        for c in t["columns"]:
            tag = "PK" if c["name"] in t["primary_key"] else ""
            ctype = c["data_type"].replace(" ", "_")
            cname = c["name"].replace(" ", "_")
            lines.append(f"        {ctype} {cname}" + (f" {tag}" if tag else ""))
        lines.append("    }")
    for r in catalog["relationships"]:
        p = r["parent_table"].replace(" ", "_")
        c = r["child_table"].replace(" ", "_")
        card = "||--o|" if r["declared_cardinality_child_to_parent"] == "1:1" else "||--o{"
        label = r["constraint_name"].replace('"', "'")
        lines.append(f'    {p} {card} {c} : "{label}"')
    return "\n".join(lines) + "\n"
