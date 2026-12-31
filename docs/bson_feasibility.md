# Exact BSON Feasibility (`16,777,216` Bytes) — Phase 5 (N3)

## Hard MongoDB 8 Constraints

- **Maximum BSON document size:** `16,777,216` bytes (`16 × 1024 × 1024`, enforced by `bson.BSON.encode` with shared UTC `CodecOptions`).
- **Maximum nesting depth:** `100` levels (checked recursively by `compute_nesting_depth()`).
- **Advisory safety threshold:** `80%` (`13,421,772` bytes) — configurable research assumption in `configs/bson_feasibility.yaml`, NOT a MongoDB-imposed limit.

## Measurement Contract

Exact BSON sizing (`src/schema_mig/bson_feasibility/size_calculator.py`) encodes the **final document** including `_id`, field names, nested objects, array-index string keys (`'0'`, `'1'`, `'10'`, ...), BSON type tags, typed `__ref_*` descriptors, `Decimal128`, raw `BinData`, geometry WKB+SRID envelopes, and duplicated payloads.

JSON length, `sys.getsizeof()`, SQL row size, and average fan-out estimates are **never** used to claim exact feasibility.

## Boundary Verification

Verified directly against isolated MongoDB `8.0.40` (`p5_boundary_tests`, dropped post-run):
- `16,777,215` B and `16,777,216` B insert cleanly and match `$bsonSize`.
- `16,777,217` B is rejected cleanly (zero partial/corrupted state persisted).
- Depth `106` (`> 100`, fixture `"depth_105_rejected_by_validator"`) rejected by local validator.
- Composite typed `_id`, embedded `_id` lookup, duplicate composite key rejection (`DuplicateKeyError`), nested `_id` index creation, and composite-`_id` `$bsonSize` exact match (`130 B`) verified on live MongoDB `8.0.40` (`identity_mongodb_validation.json`).
- **Complete `B5` Exact Verification:** All `16` final `B5` plans map to `7` distinct canonical physical-representation SHA-256 fingerprints (`compute_physical_representation_fingerprint()`). All `7` were scanned 100% row-by-row from MySQL `8.4.13` (`0` oversized, `0` encode failures, `0` unresolved references, `0` duplicate-copy inconsistencies, `0` round-trip failures), reusing exact verified scans across `9` byte-identical workload variants (`316.028s` saved; `b5_physical_equivalence_manifest.json`, `b5_exact_feasibility_summary.csv`).

See **feasibility_report.md** (`artifacts/feasibility/feasibility_report.md`, generated on full local pipeline run), **bson_boundary_tests.json** (`artifacts/feasibility/bson_boundary_tests.json`, generated on full local pipeline run), and **identity_mongodb_validation.json** (`artifacts/feasibility/identity_mongodb_validation.json`, generated on full local pipeline run).
