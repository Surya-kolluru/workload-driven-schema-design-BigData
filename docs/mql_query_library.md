# Hand-Written MongoDB Query & Mutation Library (`queries/mql/`)

## Strictly Manual Authoring Policy

Every evaluation query and write handler under [queries/mql/](../queries/mql/__init__.py) is **manually authored** directly against Phase 5/6 `SchemaMappingPlan` collections, embedded child arrays, typed `__ref_*` pointers, and `R1` bidirectional reference arrays (`auto_sql_to_mql_translation: False`).

- SQLGlot is used **exclusively** in [query_registry.py](../src/schema_mig/verification/query_registry.py) to audit SQL AST structure (table references, `ORDER BY` / `LIMIT` metadata, and parameter sets).
- All authored MQL source modules are SHA-256 fingerprinted in `artifacts/verification/mql_implementation_manifest.json` and audited by `run_phase7_qa.py`.

## Module Inventory & Strategy-Adaptive Access Paths

| Module | Coverage | Strategy-Aware Access-Path Adaptation |
|---|---|---|
| [queries/mql/__init__.py](../queries/mql/__init__.py) | Dispatch & shared BSON helpers | `plan_edge_map()`, `has_embedded_edge()`, `has_r1_ref_array()`, `init_collection_embedded_arrays()`, `parse_utc_dt()`, `parse_dec128()` |
| [queries/mql/sakila/reads.py](../queries/mql/sakila/reads.py) | `SAK_R01`–`SAK_R16`, `SUP_SAK_GEOM`, `SUP_SAK_EMPTY_AGG` | Reads embedded arrays directly under `B1`/`B5` (`customer.rental[]`, `film.film_actor[]`, `rental.payment[]`) or `$lookup` when referenced under `B2`/`B4`; handles empty `$group` zero-row fallback (`SUP_SAK_EMPTY_AGG`) |
| [queries/mql/sakila/writes.py](../queries/mql/sakila/writes.py) | `SAK_W01`–`SAK_W08` | Deterministic PK binding, FK parent existence checks, trigger/`ON DELETE SET NULL` emulation, multi-parent embed sync |
| [queries/mql/northwind/reads.py](../queries/mql/northwind/reads.py) | `NW_R01`–`NW_R14`, `SUP_NW_BLOB_ASSOC`, `SUP_NW_COLLATION` | Traverses `orders.order_details[]` embedded lines (`NW_R03`, `NW_R09`, `NW_R10`), self-join `employees -> employees` (`NW_R06`), `R1` peer array `employee_territories` (`NW_R07`), binary photo projection (`SUP_NW_BLOB_ASSOC`), explicit locale collation (`NW_R04`) vs. binary probe (`SUP_NW_COLLATION`) |
| [queries/mql/northwind/writes.py](../queries/mql/northwind/writes.py) | `NW_W01`–`NW_W08` | Order & composite-key `order_details` CRUD + `B1` (`NW_W08` customer-embedded orders / `orders.order_details`) & `B5` duplicate sync |
| [queries/mql/tpch/reads.py](../queries/mql/tpch/reads.py) | `TPCH_R01`–`TPCH_R14` | Adapts across `orders.lineitem[]` / `customer.orders[]` embeddings vs. referenced collections; implements TPC-H Q1/Q3/Q5/Q6-style aggregates including SQL scalar-single-row empty input compliance (`TPCH_R12`) |
| [queries/mql/tpch/writes.py](../queries/mql/tpch/writes.py) | `TPCH_W01`–`TPCH_W08` | `orders` and composite-key `lineitem` `(l_orderkey, l_linenumber)` inserts, discount/qty/priority updates, deletes, and embedded propagation |
