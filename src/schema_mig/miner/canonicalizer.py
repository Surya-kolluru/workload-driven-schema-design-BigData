"""SQL AST canonicalization and structural query-template fingerprinting.

Replaces literal constants with deterministic placeholders (`?`) while preserving:
- statement type (`SELECT`, `INSERT`, `UPDATE`, `DELETE`)
- table names (lowercased, preserving spaces like `order details`)
- join types (`INNER`, `LEFT`, `RIGHT`, `CROSS`) and ON predicate structure
- WHERE operator structure (including `IS NULL`, `BETWEEN`, `<>`, comparisons)
- GROUP BY, HAVING, ORDER BY, LIMIT clauses
- aggregate function names (`COUNT`, `SUM`, `AVG`, `MIN`, `MAX`)
- write target table and updated/inserted columns (`write_target_columns`)
- predicate/selector columns for `UPDATE`/`DELETE` (`where_key_columns`, kept separate)

Notice: Never reads or receives expected template IDs from the execution ledger.
"""
from __future__ import annotations

import hashlib
import re
from typing import Any

from sqlglot import exp

from schema_mig.miner.sql_parser import detect_statement_type

_AGG_TYPES = (exp.Count, exp.Sum, exp.Avg, exp.Min, exp.Max)


def _normalize_ident(name: str) -> str:
    return name.strip("`").lower()


def _replace_literals_in_ast(node: exp.Expression) -> exp.Expression:
    cloned = node.copy()

    def _transformer(n: exp.Expression) -> exp.Expression:
        # Keep SQL NULL literal intact so `IS NULL` vs `= ?` stays distinct.
        if isinstance(n, exp.Literal):
            return exp.Placeholder()
        if isinstance(n, exp.Neg) and isinstance(n.this, exp.Literal):
            return exp.Placeholder()
        if isinstance(n, exp.Boolean):
            return exp.Placeholder()
        return n

    return cloned.transform(_transformer)


def _canonicalize_whitespace(sql: str) -> str:
    return re.sub(r"\s+", " ", sql).strip()


def canonicalize_ast(ast: exp.Expression) -> dict[str, Any]:
    """Produce canonical SQL, stable structural fingerprint, and extracted features."""
    stmt_type = detect_statement_type(ast)
    anon_ast = _replace_literals_in_ast(ast)

    canonical_raw = anon_ast.sql(dialect="mysql", normalize_functions="upper")
    canonical_sql = _canonicalize_whitespace(canonical_raw)
    fingerprint_basis = canonical_sql.lower()
    template_fp = "tpl_" + hashlib.sha256(fingerprint_basis.encode()).hexdigest()[:16]

    tables_seen: list[str] = []
    for tbl in ast.find_all(exp.Table):
        if tbl.name:
            tname = _normalize_ident(tbl.name)
            if tname and tname not in tables_seen:
                tables_seen.append(tname)

    write_target_table: str | None = None
    write_target_cols: list[str] = []
    where_key_cols: list[str] = []

    if isinstance(ast, exp.Insert):
        target = ast.this
        if isinstance(target, exp.Schema) and isinstance(target.this, exp.Table):
            write_target_table = _normalize_ident(target.this.name)
            write_target_cols = [_normalize_ident(c.name) for c in target.expressions if c.name]
        elif isinstance(target, exp.Table):
            write_target_table = _normalize_ident(target.name)
    elif isinstance(ast, exp.Update):
        if isinstance(ast.this, exp.Table):
            write_target_table = _normalize_ident(ast.this.name)
        for assign in ast.expressions:
            if isinstance(assign, exp.EQ) and isinstance(assign.this, exp.Column):
                cname = _normalize_ident(assign.this.name)
                if cname not in write_target_cols:
                    write_target_cols.append(cname)
        where_expr = ast.args.get("where")
        if where_expr:
            for col in where_expr.find_all(exp.Column):
                cname = _normalize_ident(col.name)
                if cname not in where_key_cols:
                    where_key_cols.append(cname)
    elif isinstance(ast, exp.Delete):
        if isinstance(ast.this, exp.Table):
            write_target_table = _normalize_ident(ast.this.name)
        elif tables_seen:
            write_target_table = tables_seen[0]
        where_expr = ast.args.get("where")
        if where_expr:
            for col in where_expr.find_all(exp.Column):
                cname = _normalize_ident(col.name)
                if cname not in where_key_cols:
                    where_key_cols.append(cname)

    join_types: list[str] = []
    for j in ast.find_all(exp.Join):
        side = (j.args.get("side") or "").upper()
        kind = (j.args.get("kind") or "").upper()
        label = " ".join(p for p in (side, kind, "JOIN") if p)
        join_types.append(label)

    aggregates: list[str] = []
    for agg_node in ast.find_all(_AGG_TYPES):
        aname = type(agg_node).__name__.upper()
        if aname not in aggregates:
            aggregates.append(aname)

    return {
        "statement_type": stmt_type,
        "canonical_sql": canonical_sql,
        "template_fingerprint": template_fp,
        "tables_accessed": sorted(tables_seen),
        "write_target_table": write_target_table,
        "write_target_columns": write_target_cols,
        "where_key_columns": where_key_cols,
        "join_count": len(join_types),
        "join_types": join_types,
        "has_where": ast.args.get("where") is not None or bool(list(ast.find_all(exp.Where))),
        "has_group_by": ast.args.get("group") is not None or bool(list(ast.find_all(exp.Group))),
        "has_having": ast.args.get("having") is not None or bool(list(ast.find_all(exp.Having))),
        "has_order_by": ast.args.get("order") is not None or bool(list(ast.find_all(exp.Order))),
        "has_limit": ast.args.get("limit") is not None or bool(list(ast.find_all(exp.Limit))),
        "aggregates": sorted(aggregates),
        "is_read": stmt_type == "SELECT",
        "is_write": stmt_type in ("INSERT", "UPDATE", "DELETE", "REPLACE"),
    }
