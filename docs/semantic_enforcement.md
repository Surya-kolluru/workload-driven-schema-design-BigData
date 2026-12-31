# Relational Semantic Enforcement & Index Policy (Phase 6)

Implemented in `src/schema_mig/migration/schema_validation.py`, `semantic_constraints.py`, and `index_manager.py`.

## Enforcement Tier Classification (No Overclaiming)

| Semantic Category | Enforcement Tier | Details |
|---|---|---|
| Primary-key uniqueness | `UNIQUE_INDEX` | Enforced via MongoDB `_id` AND `ux_pk_*` unique B-tree index on every root collection. |
| Source UNIQUE indexes | `UNIQUE_INDEX` | Preserved on root collections; embedded-array uniqueness requires app-layer checks. |
| `NOT NULL` columns & `__ref_*` | `NATIVE_VALIDATOR` | Enforced strictly by `$jsonSchema` (`validationLevel="strict"`, `validationAction="error"`). |
| Foreign keys & composite FKs | `APPLICATION_LAYER` | Static snapshot verified pre-migration; MongoDB `$jsonSchema` does NOT enforce cross-collection FKs; Phase 7 write handlers check target parent keys pre-insert and emulate `fk_payment_rental ON DELETE SET NULL` (`SAK_W08`). |
| Default values & generated cols | `SNAPSHOT_STATIC` | Materialized values preserved in migrated snapshot; runtime inserts require app defaults (`init_collection_embedded_arrays()` in Phase 7). |
| Auto-updated timestamps | `APPLICATION_LAYER` | Snapshot UTC dates preserved; Phase 7 mutations bind `deterministic_now_utc` for `ON UPDATE CURRENT_TIMESTAMP` and Sakila `BEFORE INSERT` triggers. |
| `DUPLICATED_EMBEDDING` sync | `APPLICATION_LAYER` | Standalone MongoDB lacks multi-doc replica-set transactions (`standalone_mongo_multi_doc_tx: False`); `consistency.py` and Phase 7 write handlers fan out explicit multi-step sync and are verified via interrupted-write recovery. |
| `CHECK`, triggers, routines, views | `DEFERRED_UNSUPPORTED` | Catalog objects preserved in `semantic_enforcement_matrix.json`; never auto-translated to MQL. Runtime `rental_date`/`payment_date` triggers emulated explicitly at app layer in Phase 7. |
| Spatial (`sakila.address.location`) | `DEFERRED_UNSUPPORTED` | Lossless WKB+SRID binary preserved and verified in `SUP_SAK_GEOM` (2dsphere spatial ops remain out of scope). |
| Collation comparisons | `DEFERRED_UNSUPPORTED` | Collections use simple binary collation; `NW_R04` uses explicit `{locale: 'en', strength: 1}` collation while `SUP_NW_COLLATION` documents binary collation divergence. |

## Uniform Cross-Strategy Indexing (`UNIFORM_STRUCTURAL_AND_FK_POLICY_V1`)

Applied identically across `B1`–`B5` without inspecting held-out queries:
1. Preserved structural/PK/secondary indexes (deduplicated per `(keys, unique)`).
2. Explicit FK lookup (`ix_fk_*`) and typed reference (`ix_ref_*`) indexes for all `REFERENCE`, `ASSOCIATION_COLLECTION`, and `DUPLICATED_EMBEDDING` edges (eliminating `B2` vs. `B4` asymmetry).
3. Embedded array `_id` lookup (`ix_emb_<arr>_id`) and `R1` peer array (`ix_r1_*`) indexes.
4. `validate_index_spec()` explicitly catches MongoDB limitations such as parallel compound multikey arrays (`UNSUPPORTED_MULTIKEY_PARALLEL_ARRAYS`).
