"""Shared helpers and abstract base class for baseline strategies B1-B4."""
from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any

from schema_mig.schema.models import (
    CollectionSpec,
    IndexSpec,
    SchemaMappingPlan,
    SourceLineageEntry,
    SpecialTypeNote,
)


def _norm(name: str) -> str:
    return name.strip("`").lower()


def collect_special_types_and_semantics(catalog: dict[str, Any]) -> tuple[list[SpecialTypeNote], list[str]]:
    """Extract special MySQL column types and deferred views/triggers/routines."""
    notes: list[SpecialTypeNote] = []
    for tname, tinfo in sorted(catalog.get("tables", {}).items()):
        for col in tinfo.get("columns", []):
            flags = list(col.get("special_flags", []))
            if flags:
                notes.append(
                    SpecialTypeNote(
                        table=tname,
                        column=col["name"],
                        source_type=col.get("column_type", col.get("data_type", "")),
                        flags=flags,
                        handling_note=_type_note(flags),
                    )
                )
    deferred: list[str] = []
    views = catalog.get("views", [])
    if views:
        deferred.append(f"VIEWS_DEFERRED:{len(views)} (MongoDB createView / aggregation pipelines in Phase 6)")
    triggers = catalog.get("triggers", [])
    if triggers:
        deferred.append(f"TRIGGERS_DEFERRED:{len(triggers)} (application-layer CRUD logic in Phase 6)")
    routines = catalog.get("routines", [])
    if routines:
        deferred.append(f"ROUTINES_DEFERRED:{len(routines)} (application-layer logic in Phase 6)")
    return notes, deferred


def _type_note(flags: list[str]) -> str:
    parts = []
    if "DECIMAL" in flags:
        parts.append("Map DECIMAL to BSON Decimal128 (never binary float)")
    if "BINARY_OR_BLOB" in flags:
        parts.append("Map BLOB to BSON BinData; verify 16,777,216 B limit in Phase 5")
    if "SPATIAL" in flags:
        parts.append("Map GEOMETRY to GeoJSON Point/Geometry (Phase 6)")
    if "AUTO_UPDATED_TIMESTAMP" in flags:
        parts.append("Store UTC BSON Date; update-time trigger is application-managed")
    if "ENUM" in flags or "SET" in flags:
        parts.append("Map ENUM/SET to string / string array with $jsonSchema enum validator")
    return "; ".join(parts) if parts else "Verify type fidelity during Phase 6 ETL"


def build_base_collection_spec(tname: str, tinfo: dict[str, Any], *, add_pk_unique_index: bool = True) -> CollectionSpec:
    """Create standard base CollectionSpec preserving PK, nullability & source indexes."""
    pk_cols = list(tinfo.get("primary_key", []))
    req_cols = [c["name"] for c in tinfo.get("columns", []) if not c.get("is_nullable", False)]
    null_cols = [c["name"] for c in tinfo.get("columns", []) if c.get("is_nullable", False)]
    indexes: list[IndexSpec] = []
    if add_pk_unique_index and pk_cols:
        indexes.append(
            IndexSpec(
                name=f"ux_pk_{_norm(tname).replace(' ', '_')}",
                keys=[(c, 1) for c in pk_cols],
                unique=True,
                purpose="Preserve relational primary-key uniqueness alongside MongoDB _id (Fig. 19)",
            )
        )
    for idx in tinfo.get("indexes", []):
        iname = str(idx.get("name", ""))
        if iname.upper() == "PRIMARY":
            continue
        icols = list(idx.get("columns", []))
        if icols:
            indexes.append(
                IndexSpec(
                    name=iname,
                    keys=[(c, 1) for c in icols],
                    unique=bool(idx.get("unique", False)),
                    purpose="Preserved source relational index",
                )
            )
    return CollectionSpec(
        collection_name=_norm(tname),
        root_table=_norm(tname),
        source_tables=[_norm(tname)],
        primary_key_fields=pk_cols,
        composite_pk=len(pk_cols) > 1,
        required_fields=req_cols,
        nullable_fields=null_cols,
        indexes=indexes,
        estimated_doc_count=int(tinfo.get("exact_row_count", 0)),
    )


def build_lineage_from_collections(
    catalog: dict[str, Any],
    table_to_collections: dict[str, list[str]],
) -> list[SourceLineageEntry]:
    entries: list[SourceLineageEntry] = []
    for tname, tinfo in sorted(catalog.get("tables", {}).items()):
        tl = _norm(tname)
        tcols = sorted(set(table_to_collections.get(tl, [])))
        entries.append(
            SourceLineageEntry(
                source_table=tl,
                source_columns=[c["name"] for c in tinfo.get("columns", [])],
                target_collections=tcols,
                represented=len(tcols) > 0,
            )
        )
    return entries


class BaselineStrategy(ABC):
    strategy_id: str
    strategy_name: str
    strategy_version: str

    @abstractmethod
    def generate_plan(
        self,
        catalog: dict[str, Any],
        rel_profiles: dict[str, dict[str, Any]] | None = None,
        snapshot_fingerprint: str | None = None,
    ) -> SchemaMappingPlan:
        raise NotImplementedError
