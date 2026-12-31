"""Typed models for parsed query log events, templates, and relationship profiles."""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

LogCategory = Literal[
    "workload",
    "admin",
    "connection",
    "transaction_control",
    "ignored",
    "unclassified",
]


class RawLogEvent(BaseModel):
    event_id: str
    source_file: str
    line_start: int
    timestamp_utc: str
    thread_id: int
    command: str
    argument: str
    category: LogCategory
    category_reason: str


class RelationshipMatch(BaseModel):
    relationship_id: str
    parent_table: str
    child_table: str
    fk_columns: list[str]
    referenced_columns: list[str]
    join_type: str
    match_kind: Literal[
        "read_join",
        "self_join",
        "write_fk_insert",
        "write_fk_update_or_delete",
    ]
    write_role: Literal[
        "none",
        "child_insert",
        "parent_update",
        "child_update",
        "parent_delete",
        "child_delete",
    ] = "none"
    fk_column_modified: bool = False
    occurrence_count: int = 1
    is_composite: bool = False
    is_self_reference: bool = False
    is_nullable: bool = False


class UnresolvedJoinEdge(BaseModel):
    left_table: str
    left_col: str
    right_table: str
    right_col: str
    reason: str
    template_fingerprint: str = ""
    raw_sql_preview: str = ""


class ParsedQueryRecord(BaseModel):
    event_id: str
    timestamp_utc: str
    source_file: str
    raw_sql: str
    canonical_sql: str
    template_fingerprint: str
    statement_type: str
    tables_accessed: list[str] = Field(default_factory=list)
    write_target_table: str | None = None
    write_target_columns: list[str] = Field(default_factory=list)
    where_key_columns: list[str] = Field(default_factory=list)
    join_count: int = 0
    join_types: list[str] = Field(default_factory=list)
    matched_relationships: list[RelationshipMatch] = Field(default_factory=list)
    unresolved_joins: list[UnresolvedJoinEdge] = Field(default_factory=list)
    has_where: bool = False
    has_group_by: bool = False
    has_having: bool = False
    has_order_by: bool = False
    has_limit: bool = False
    aggregates: list[str] = Field(default_factory=list)
    is_read: bool = False
    is_write: bool = False
    parse_status: Literal["PARSED", "DEAD_LETTER"] = "PARSED"
    error_reason: str | None = None
