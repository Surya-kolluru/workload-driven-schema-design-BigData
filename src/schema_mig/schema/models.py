"""Common typed schema-plan contract shared across baselines B1-B4 and future B5."""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

MappingType = Literal[
    "EMBED_ONE",
    "EMBED_MANY",
    "REFERENCE",
    "REFERENCE_ARRAY",
    "BIDIRECTIONAL_REFERENCE_ARRAY",
    "DUPLICATED_EMBEDDING",
    "ASSOCIATION_COLLECTION",
    "UNSUPPORTED",
    "INFEASIBLE",
]

FeasibilityStatus = Literal[
    "FEASIBLE_STRUCTURALLY",
    "INFEASIBLE_STRUCTURALLY",
    "SIZE_CHECK_PENDING",
    "EXACT_BSON_CHECK_PENDING",
    "SEMANTIC_TRANSFORMATION_PENDING",
    "INFEASIBLE_CYCLE",
    "INFEASIBLE_OWNERSHIP",
    "INFEASIBLE_SEMANTICS",
    "UNSUPPORTED_FEATURE",
]

PlanValidationStatus = Literal["PLAN_VALIDATION_PASS", "PLAN_VALIDATION_FAIL", "UNVALIDATED"]
BsonFeasibilityStatus = Literal["EXACT_BSON_CHECK_PENDING", "NOT_APPLICABLE_INFEASIBLE", "FEASIBLE_WITHIN_16MIB", "INFEASIBLE_BSON_16MIB"]
SemanticStatus = Literal["SEMANTIC_TRANSFORMATION_PENDING", "NOT_REQUIRED", "VERIFIED"]


class IndexSpec(BaseModel):
    name: str
    keys: list[tuple[str, int]]
    unique: bool = False
    sparse: bool = False
    purpose: str = ""


class SpecialTypeNote(BaseModel):
    table: str
    column: str
    source_type: str
    flags: list[str] = Field(default_factory=list)
    handling_note: str


class CollectionSpec(BaseModel):
    collection_name: str
    root_table: str
    source_tables: list[str]
    primary_key_fields: list[str]
    composite_pk: bool = False
    embedded_paths: list[str] = Field(default_factory=list)
    reference_fields: list[str] = Field(default_factory=list)
    duplicated_fields: list[str] = Field(default_factory=list)
    required_fields: list[str] = Field(default_factory=list)
    nullable_fields: list[str] = Field(default_factory=list)
    indexes: list[IndexSpec] = Field(default_factory=list)
    estimated_doc_count: int | None = None


class RelationshipMappingRecord(BaseModel):
    relationship_id: str
    parent_table: str
    child_table: str
    fk_columns: list[str]
    referenced_columns: list[str]
    mapping_type: MappingType
    ownership_direction: str
    physical_representation: str
    target_collection: str
    target_field_path: str
    duplicated_source_fields: list[str] = Field(default_factory=list)
    is_nullable: bool = False
    is_composite: bool = False
    is_self_reference: bool = False
    is_junction_edge: bool = False
    rule_id: str | None = None
    rule_classification: str | None = None
    feasibility_status: FeasibilityStatus = "SIZE_CHECK_PENDING"
    rationale: str = ""


class InfeasibilityDiagnostic(BaseModel):
    category: Literal["STRUCTURAL", "SEMANTIC", "SIZE_PENDING", "UNSUPPORTED"]
    code: str
    relationship_ids: list[str] = Field(default_factory=list)
    tables: list[str] = Field(default_factory=list)
    description: str


class SourceLineageEntry(BaseModel):
    source_table: str
    source_columns: list[str]
    target_collections: list[str]
    represented: bool = True
    notes: str = ""


class SchemaMappingPlan(BaseModel):
    dataset: str
    snapshot_fingerprint: str | None = None
    strategy_id: str
    strategy_name: str
    strategy_version: str
    uses_workload: bool = False
    deployable: bool = True
    production_ready: bool = False
    plan_validation_status: PlanValidationStatus = "UNVALIDATED"
    structural_feasibility_status: FeasibilityStatus = "FEASIBLE_STRUCTURALLY"
    bson_feasibility_status: BsonFeasibilityStatus = "EXACT_BSON_CHECK_PENDING"
    semantic_status: SemanticStatus = "SEMANTIC_TRANSFORMATION_PENDING"
    feasibility_status: FeasibilityStatus = "SIZE_CHECK_PENDING"
    collections: list[CollectionSpec] = Field(default_factory=list)
    relationships: list[RelationshipMappingRecord] = Field(default_factory=list)
    lineage: list[SourceLineageEntry] = Field(default_factory=list)
    special_type_notes: list[SpecialTypeNote] = Field(default_factory=list)
    deferred_semantic_requirements: list[str] = Field(default_factory=list)
    unsupported_features: list[str] = Field(default_factory=list)
    infeasibility_diagnostics: list[InfeasibilityDiagnostic] = Field(default_factory=list)
    decision_notes: list[str] = Field(default_factory=list)

    def locate_table(self, table_name: str) -> list[str]:
        tl = table_name.lower()
        return next((ln.target_collections for ln in self.lineage if ln.source_table.lower() == tl), [])

    def locate_column(self, table_name: str, column_name: str) -> list[str]:
        tl = table_name.lower()
        cl = column_name.lower()
        for ln in self.lineage:
            if ln.source_table.lower() == tl and any(c.lower() == cl for c in ln.source_columns):
                return ln.target_collections
        return []
