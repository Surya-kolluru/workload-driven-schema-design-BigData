"""SQLGlot (MySQL dialect) AST parsing helpers with fail-loud dead-letter handling."""
from __future__ import annotations

import sqlglot
from sqlglot import exp
from sqlglot.errors import ErrorLevel, SqlglotError


def parse_mysql_sql(sql_text: str) -> tuple[exp.Expression | None, str | None]:
    """Parse a single MySQL SQL statement into a SQLGlot AST.

    Returns ``(ast, None)`` on success or ``(None, error_reason)`` on failure.
    Never silently drops or guesses unparseable SQL.
    """
    cleaned = sql_text.strip()
    if not cleaned:
        return None, "EMPTY_SQL"
    # Strip trailing semicolon only for single-statement parsing
    if cleaned.endswith(";"):
        cleaned = cleaned[:-1].strip()
    try:
        statements = sqlglot.parse(cleaned, read="mysql", error_level=ErrorLevel.RAISE)
    except (SqlglotError, ValueError, TypeError, KeyError, AttributeError) as exc:
        return None, f"{type(exc).__name__}: {str(exc)[:300]}"

    non_empty = [s for s in statements if s is not None]
    if len(non_empty) == 0:
        return None, "NO_STATEMENT_PARSED"
    if len(non_empty) > 1:
        return None, f"MULTI_STATEMENT_UNSUPPORTED:{len(non_empty)}"
    return non_empty[0], None


def detect_statement_type(ast: exp.Expression) -> str:
    if isinstance(ast, (exp.Select, exp.Union)):
        return "SELECT"
    if isinstance(ast, exp.Insert):
        return "INSERT"
    if isinstance(ast, exp.Update):
        return "UPDATE"
    if isinstance(ast, exp.Delete):
        return "DELETE"
    return type(ast).__name__.upper()
