# Relational-to-BSON Document Representation Contract (Phase 5 & Phase 6)

Single shared representation implemented in `src/schema_mig/bson_feasibility/type_mapping.py`, `identity.py`, and `document_builder.py` (reused directly by Phase 6 ETL).

## Type Mapping (All 19 Observed SQL Types)

- **Integers (`int`, `smallint`, `mediumint`, `tinyint`, `year`):** Exact BSON `int32` (or `int64`).
- **`decimal`:** Exact BSON `Decimal128` via `Decimal128(str(Decimal))` (explicit error if `>34` digits).
- **`double`:** IEEE-754 BSON `double`.
- **Strings (`varchar`, `char`, `text`, `longtext`, `enum`):** Exact UTF-8 BSON `string` (never truncated).
- **`set`:** Deterministic sorted `array[string]`; SQL `NULL` distinct from empty set `[]`.
- **`blob`, `longblob`:** Raw `bson.Binary(bytes)` (no base64 expansion).
- **`date`:** Tagged UTC ISO-8601 `{"__sql_date__": "YYYY-MM-DD"}` (no local-timezone drift).
- **`datetime`, `timestamp`:** UTC-aware BSON `date`; sub-millisecond fractional seconds preserved losslessly via companion `sub_ms_us` integer when `microsecond % 1000 != 0`.
- **`geometry` (Sakila `address.location`, SRID 0):** Lossless `{"__sql_type__": "geometry", "srid": <int>, "wkb": Binary(<raw_wkb>)}` via MySQL `ST_AsWKB()` / `ST_SRID()`. Preserves bytes without claiming MongoDB spatial-query equivalence.
- **SQL `NULL`:** Explicit BSON `null` (never silently omitted).

## Stable Document Identity

- Single PK: `{"t": "<table_lower>", "pk": <typed_value>}`
- Composite PK: `{"t": "<table_lower>", "pk": [<typed_values_in_pk_order>]}`
- Zero ambiguous string concatenation and zero truncated hash-only IDs. `IdentityRegistry` fails loudly on unexpected collisions.

## Streaming Bounded-Memory Construction

`stream_collection_documents()` reads root tables via MySQL `SSDictCursor` and retrieves embedded children / pure `R1` peer ID arrays via indexed batched `WHERE fk IN (...)` (`parent_batch_size=500`), keeping memory bounded to `O(batch × max_fanout)`.

*Phase 6 execution verification: All 20 deployment targets were persisted via `STAGED_BSON_SPOOL_SEQUENTIAL` using `stream_collection_documents()` and `SHARED_CODEC_OPTIONS` with `diff_bytes = 0` against Phase 5 BSON profiles.*
