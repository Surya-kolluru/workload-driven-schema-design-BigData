# Mutation Semantics, Application Emulation & Crash Recovery (Phase 7)

Implemented across [queries/mql/sakila/writes.py](../queries/mql/sakila/writes.py), [queries/mql/northwind/writes.py](../queries/mql/northwind/writes.py), [queries/mql/tpch/writes.py](../queries/mql/tpch/writes.py), and [mutation_verifier.py](../src/schema_mig/verification/mutation_verifier.py).

## Standalone MongoDB Write Scope & Explicit App-Layer Emulations

Because the local environment runs a single-node standalone MongoDB 8.0.40 instance (`replication=disabled`), multi-document ACID replica-set transactions are intentionally unavailable and explicitly flagged (`standalone_mongo_multi_doc_tx: False`). To preserve exact relational state equivalence across embedded, referenced, and duplicated strategies:

1. **Pre-Insert Reference & Unique Guards:**
   - Every child insert (`SAK_W01`, `SAK_W03`, `NW_W01`, `NW_W02`, `TPCH_W01`, `TPCH_W02`) checks target parent existence before mutating documents, raising `SakilaConstraintError` / `NorthwindConstraintError` / `TpchConstraintError` matching MySQL `FK RESTRICT`.
   - `AUTO_INCREMENT` ID assignment (`SAK_W01`, `SAK_W03`, `NW_W01`) uses synchronized deterministic next-ID binding matching MySQL's `LAST_INSERT_ID()`.

2. **Strict `$jsonSchema` Embedded-Array Initialization:**
   - All root document inserts invoke `init_collection_embedded_arrays(doc, table, plan)` ([queries/mql/__init__.py](../queries/mql/__init__.py)) so newly created parent documents initialize empty embedded arrays (`[]`) and `R1` bidirectional reference arrays matching strict Phase 6 validators.

3. **Explicit Propagation of Embedded & `DUPLICATED_EMBEDDING` Writes:**
   - All `INSERT`, `UPDATE`, and `DELETE` operations fan out symmetrically across every parent collection hosting `EMBED_MANY` or `DUPLICATED_EMBEDDING` copies via Phase 6 `apply_insert_child`, `apply_update_nonduplicated_field`, and `apply_delete_child` ([consistency.py](../src/schema_mig/migration/consistency.py)).
   - `UPDATE` handlers return `modified_count` (matching MySQL's default modified-rows semantics, where idempotent updates report `0`).
   - All financial/quantity decimals use explicit scale (`scale=4` for Northwind `DECIMAL(19,4)`; `scale=2` for Sakila and TPC-H `DECIMAL(p,2)`), ensuring byte-exact `Decimal128` round-trips against MySQL canonical row digests.

4. **Database Trigger & Cascading FK Emulation:**
   - Sakila `BEFORE INSERT` timestamp triggers (`rental.rental_date`, `payment.payment_date`) and `ON UPDATE CURRENT_TIMESTAMP` are deterministically bound via shared epoch timestamps (`deterministic_now_utc`).
   - Sakila `fk_payment_rental` (`ON DELETE SET NULL`) is emulated cleanly in `SAK_W08` across both root `payment` documents and embedded copies under `customer`/`staff`.

5. **Post-Mutation Full-Table Reconstruction & Interrupted-Write Recovery:**
   - After every isolated write sequence and held-out write schedule, `compute_mongo_table_digests()` reconstructs every source table in MongoDB back into canonical source rows using `hash_reconstructed_sql_row()` and checks per-table multiset SHA-256 parity against MySQL `*_exp`.
   - `run_write_recovery_check()` simulates an interrupted multi-step write (`NW_W01`/`NW_W03`) and verifies deterministic rollback/resync restores exact MongoDB-vs-MySQL table parity.
