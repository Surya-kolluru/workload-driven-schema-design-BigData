# Migration Checkpointing, Failure Recovery & Negative Testing

Implemented in `src/schema_mig/migration/checkpoint.py`, `recovery.py`, `bson_spool.py`, `bulk_loader.py`, and `orchestrator.py`.

## Durable Checkpoints

Checkpoints persist atomically on `D:` (`runtime/tmp/migration_checkpoints/<target_db>.checkpoint.json`) via write-temp + `fsync` + `os.replace`, tracking:
- `CREATED` → `PLAN_VERIFIED` → `EXTRACTING` → `TRANSFORMING` → `PROVISIONED` → `LOADING` → `INDEXING` → `COMPLETED` (or `FAILED` / `BLOCKED`).
- Run ID, target DB, snapshot fingerprint, plan SHA-256, physical fingerprint, last completed collection/batch sequence, batch content SHA-256, acknowledged doc count, and `recovery_eligible` flag.

## Recovery & Conflict Guarantees

- **Interrupted Extraction (`EXTRACTING`):** Dangling `.tmp_*` spool files cause `list_verified_collection_batches()` to fail loudly (`SpoolIntegrityError`), and fresh extraction cleans target-owned spool directories via `cleanup_target_spool()`.
- **Spool Integrity Verification:** Every `.bsonbatch` is verified against its `.meta.json` SHA-256, byte total, doc count, sequence continuity, snapshot fingerprint, physical fingerprint, and codec before bulk insertion begins.
- **Resumed / Partial Bulk Writes (`reconcile_existing_batch_documents()`):** Before retrying any partial or resumed batch, existing destination documents matching batch `_id`s are fetched and compared **byte-for-byte in BSON**. Byte-identical already-migrated docs are counted under `already_verified_docs` without duplication; ANY field difference raises `UnexpectedDestinationContentError` (`zero blind upserts`).
- **Completed Target Re-Execution:** Idempotently skips rewriting when `_smig_ownership` confirms `COMPLETED` + `PASS` integrity and destination re-verification passes (`IDEMPOTENT_ALREADY_VERIFIED`). Explicit replacement requires `--replace` plus ownership verification.
