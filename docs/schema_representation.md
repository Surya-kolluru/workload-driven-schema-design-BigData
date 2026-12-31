# Formal Schema Representation Contract

All baseline strategies (`B1`–`B4`) and future `B5` emit a unified `SchemaMappingPlan` JSON document (`src/schema_mig/schema/models.py`):

- **Plan Header:** `dataset`, `snapshot_fingerprint`, `strategy_id`, `strategy_name`, `strategy_version`, `uses_workload`, `deployable`, `feasibility_status`.
- **Collections (`CollectionSpec`):** `collection_name`, `root_table`, `source_tables`, `primary_key_fields`, `composite_pk`, `embedded_paths`, `reference_fields`, `duplicated_fields`, `required_fields`, `nullable_fields`, `indexes`, `estimated_doc_count`.
- **Relationships (`RelationshipMappingRecord`):** Every declared catalog FK has an explicit mapping record using one of `EMBED_ONE`, `EMBED_MANY`, `REFERENCE`, `REFERENCE_ARRAY`, `BIDIRECTIONAL_REFERENCE_ARRAY`, `DUPLICATED_EMBEDDING`, `ASSOCIATION_COLLECTION`, `UNSUPPORTED`, or `INFEASIBLE`, carrying `rule_id`, `rule_classification`, `ownership_direction`, `target_collection`, `target_field_path`, `duplicated_source_fields`, `feasibility_status`, and `rationale`.
- **Source-to-Target Lineage (`SourceLineageEntry`):** Maps every source table and column to target collection(s) with lookup helpers `locate_table()` and `locate_column()`.
- **Graph Analysis (`src/schema_mig/schema/graph.py`):** Tarjan strongly connected components, cycle/self-reference detection, multiple-ownership detection, junction/payload detection, unique-FK (`1:1`) detection, and disconnected components.
- **Validation (`src/schema_mig/schema/validator.py`):** Fails closed on missing tables/columns/relationships, duplicate identifiers, unknown mapping types, unresolvable references, empty embedding paths, nondeployable plans marked `deployable=True`, or baselines setting `uses_workload=True`.
