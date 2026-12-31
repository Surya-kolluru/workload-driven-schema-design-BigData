# Testing, Differential Verification & Quality Assurance Report

## 1. Automated Regression Suite Summary (`149 / 149` Executed Tests Passing)
| Suite | Command Summary | Pass | Fail | Skip | Time (s) | Exit |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| Static Lint | `ruff check` (Phase 9/10 code & tests) | Clean | 0 | 0 | <1 | 0 |
| Unit Suite (`tests/unit`) | `python -m pytest tests/unit -q` | 113 | 0 | 0 | 13.33 | 0 |
| Live MySQL + Spark | `MYSQL_INTEG=1 (-k not mongo)` | 29 | 0 | 0 | 240.31 | 0 |
| Live MongoDB | `MONGO_INTEG=1 (-k mongo)` | 7 | 0 | 0 | 86.85 | 0 |
| **Total Executed** | **Unit + Sequential Live DB/Spark** | **149** | **0** | **0** | **340.49** | **0** |

## 2. Differential Equivalence Scope & Canonicalization Rules (`Contribution N4`)
Correctness verification spans **68 canonical SQL/MQL templates** (`sakila` 16R/8W, `northwind` 14R/8W, `tpch` 14R/8W) plus **4 semantic edge probes** (`SUP_SAK_GEOM`, `SUP_SAK_EMPTY_AGG`, `SUP_NW_BLOB_ASSOC`, `SUP_NW_COLLATION`) across all **20 deployed MongoDB targets**. **All `6,175` executed cases (`1,505` reads, `350` write sequences + post-mutation table digests, `4,320` held-out replay ops) achieved `100.0%` Result Equivalence**; this claim is bounded strictly to those executed test cases rather than claiming universal SQL/MQL equivalence (`215` infeasible `B3` read cases excluded explicitly; `7` deliberate `SUP_NW_COLLATION` boundary probes preserved as documented `UNSUPPORTED` semantics).

Deterministic canonicalization (`canonicalizer.py`, `comparator.py`) enforces:

- **Numeric & Decimal Precision:** Pinned `Decimal128` scale parity (`scale=4` Northwind, `scale=2` Sakila/TPC-H); floats compared within strict tolerance (`abs_tol=1e-6`, `rel_tol=1e-6`), integers/keys exact.
- **Temporal & Spatial Semantics:** UTC ISO-8601 normalization (`CodecOptions(tz_aware=True, tzinfo=UTC)`); `{__sql_date__}` canonical strings; WKB + SRID equality for spatial `GEOMETRY`.
- **Null vs. Missing Semantics:** Distinguishes SQL `NULL` vs. missing fields, empty strings, and `0`; handles empty aggregate `GROUP BY` semantics explicitly.
- **Multiset vs. Ordered Tie Pools:** Unordered queries compared via sorted canonical multiset hashes; `ORDER BY ... LIMIT` boundary ties (e.g., `SAK_R14` spanning 183 identical timestamps at `2006-02-14T15:16:03Z`) validated via `_strip_limit_for_tie_pool` membership.

![Differential Read Equivalence Across Deployed Strategies](../figures/verification_read_equivalence_percentage.png)

![Write-Sequence Differential Equivalence Across Deployed Strategies](../figures/verification_write_equivalence_percentage.png)

## 3. Initial Mismatch Transparency & Resolved Fixes (`FIX-01..FIX-08`)
Phase 7 recorded `571` initial open workload mismatches (`artifacts/verification/initial_mismatch_snapshot.json`) plus `7` intentional collation probes prior to remediation; all 571 open workload mismatches were fixed cleanly (`0` remaining):

| Repair ID | Affected Scope | Root Cause | Applied Resolution |
| --- | --- | --- | --- |
| FIX-01 | NW_R11, TPCH_R14 | MySQL SUM(INT) returns DECIMAL rather than integer | Updated query_registry output_schema to decimal with float_fallback_allowed=False and exact Decimal canonicalization. |
| FIX-02 | NW_W03, NW_R05, NW_R08, NW_R12 | RequiredDate passed as string instead of BSON Date triggered MongoDB schema validation error 121 | Converted datetime parameters via parse_utc_dt in Northwind write handlers. |
| FIX-03 | SAK_W01, SAK_W03, TPCH_W01, TPCH_W02, B1_cascades | Strict B1 $jsonSchema requires embedded child arrays on newly inserted parent documents | Called init_collection_embedded_arrays(doc, table, plan) on all root inserts across Sakila, Northwind, and TPC-H. |
| FIX-04 | NW_W04, SAK_W02, SAK_W04, SAK_W05, SAK_W06, TPCH_W02, TPCH_W05, TPCH_W06 | PyMySQL UPDATE reports modified rows (0 on idempotent no-op update) whereas MQL previously returned matched_count | Returned res['modified'] for UPDATE handlers to align affected-row semantics with MySQL CLIENT_FOUND_ROWS=off. |
| FIX-05 | NW_write_post_state, SAK_write_post_state, TPCH_write_post_state | Decimal128 trailing scale mismatch against MySQL DECIMAL(19,4)/(p,2) full-table canonical digest | Enforced fixed scale=4 (Northwind) and scale=2 (Sakila/TPC-H) in parse_dec128 for all write mutations. |
| FIX-06 | NW_R04 | MySQL utf8mb4_0900_ai_ci accent/case-insensitive string ordering vs MongoDB default binary codepoint ordering | Passed explicit MongoDB collation={'locale': 'en', 'strength': 1} on NW_R04 while keeping SUP_NW_COLLATION uncollated as a semantic probe. |
| FIX-07 | SAK_R14 | ORDER BY r.rental_date ASC LIMIT 40 spans 183 identical timestamp ties at 2006-02-14T15:16:03Z | Verified MongoDB ordered 40-row slice forms distinct valid rows inside MySQL's boundary tie pool via _strip_limit_for_tie_pool. |
| FIX-08 | equivalence_metrics | INFEASIBLE_EXCLUDED (B3) was included in planned_cases denominator | Excluded B3 infeasible entries from planned_eligible_cases while reporting infeasible_excluded_cases separately. |

![Initial Pre-Repair vs. Corrected Mismatch Counts](../figures/verification_initial_vs_corrected_mismatches.png)

## 4. Adversarial Comparator Defect Fixtures (`26 / 26 PASS`)
| ID | Adversarial Defect Fixture | Expected Class | Status | Verification Detail |
| --- | --- | --- | --- | --- |
| 1 | identical_row_counts_one_wrong_value | FIELD_VALUE_MISMATCH | PASS | `FIELD_VALUE_MISMATCH` |
| 2 | identical_unique_set_different_multiplicity | DUPLICATE_MULTIPLICITY_MISMATCH | PASS | `DUPLICATE_MULTIPLICITY_MISMATCH:2` |
| 3 | missing_field_vs_sql_null | NULL_SEMANTICS_MISMATCH | PASS | `NULL_SEMANTICS_MISMATCH` |
| 4 | null_versus_zero | NULL_SEMANTICS_MISMATCH | PASS | `NULL_SEMANTICS_MISMATCH` |
| 5 | null_versus_empty_string | NULL_SEMANTICS_MISMATCH | PASS | `NULL_SEMANTICS_MISMATCH` |
| 6 | empty_aggregate_sql_row_vs_mongo_empty | AGGREGATE_MISMATCH | PASS | `AGGREGATE_MISMATCH` |
| 7 | count_star_vs_count_nullable_col | FIELD_VALUE_MISMATCH | PASS | `FIELD_VALUE_MISMATCH` |
| 8 | left_join_missing_null_child_row | ROW_COUNT_MISMATCH | PASS | `ROW_COUNT_MISMATCH` |
| 9 | composite_key_partial_match | FIELD_VALUE_MISMATCH | PASS | `FIELD_VALUE_MISMATCH` |
| 10 | self_referencing_null_vs_value | NULL_SEMANTICS_MISMATCH | PASS | `NULL_SEMANTICS_MISMATCH` |
| 11 | two_distinct_fks_same_table_pair | NULL_SEMANTICS_MISMATCH | PASS | `NULL_SEMANTICS_MISMATCH` |
| 12 | duplicated_entity_double_counted | FIELD_VALUE_MISMATCH | PASS | `FIELD_VALUE_MISMATCH` |
| 13 | missing_embedded_child | ROW_COUNT_MISMATCH | PASS | `missing=1` |
| 14 | incorrect_association_tuple | FIELD_VALUE_MISMATCH | PASS | `FIELD_VALUE_MISMATCH` |
| 15 | incorrect_decimal_exactness | FIELD_VALUE_MISMATCH | PASS | `FIELD_VALUE_MISMATCH` |
| 16 | float_tolerance_boundary | FIELD_VALUE_MISMATCH | PASS | `in=True,out=False` |
| 17 | datetime_sub_millisecond_precision_mismatch | FIELD_VALUE_MISMATCH | PASS | `FIELD_VALUE_MISMATCH` |
| 18 | unicode_case_and_whitespace_preservation | FIELD_VALUE_MISMATCH | PASS | `preserved case & trailing whitespace` |
| 19 | nondeterministic_tie_group_tolerance | ORDERING_MISMATCH | PASS | `tie=True,wrong_order=False` |
| 20 | incorrect_strict_order_by | ORDERING_MISMATCH | PASS | `ORDERING_MISMATCH` |
| 21 | missing_reference_target | FIELD_VALUE_MISMATCH | PASS | `FIELD_VALUE_MISMATCH` |
| 22 | duplicate_copy_sync_failure | FIELD_VALUE_MISMATCH | PASS | `FIELD_VALUE_MISMATCH` |
| 23 | incorrect_write_side_effect_state | FIELD_VALUE_MISMATCH | PASS | `FIELD_VALUE_MISMATCH` |
| 24 | interrupted_multi_doc_mutation_inconsistency | FIELD_VALUE_MISMATCH | PASS | `FIELD_VALUE_MISMATCH` |
| 25 | incorrect_frozen_plan_hash | QUERY_PROVENANCE_MISMATCH | PASS | `MODIFIED_FROZEN_PLAN_SHA256: expected e7100b270a3a7df4a982320a91aa37ca889cc42a21afe6196e72` |
| 26 | source_and_destination_snapshot_mismatch | SNAPSHOT_MISMATCH | PASS | `SNAPSHOT_MISMATCH_DETECTED` |

## 5. Staged Migration Fault-Injection & Recovery Drills (`24 / 24 PASS`)
| ID | Fault-Injection Scenario | Status | Evidence Summary |
| --- | --- | --- | --- |
| 1 | incorrect_frozen_plan_hash | PASS | `MODIFIED_FROZEN_PLAN_SHA256: expected e7100b270a3a7df4a982320a91aa37ca889cc42a21afe6196e72` |
| 2 | incorrect_source_snapshot | PASS | `SNAPSHOT_FINGERPRINT_MISMATCH: manifest=00000000000000000000000000000000000000000000000000` |
| 3 | infeasible_b3_plan | PASS | `INFEASIBLE_PLAN_REJECTED: sakila/B3 -> INFEASIBLE_CYCLE` |
| 4 | oversized_bson_document | PASS | `SPOOL_BOUNDARY_VIOLATION: BSON_HARD_LIMIT_EXCEEDED: 16777238 > 16777216` |
| 5 | unsupported_source_type | PASS | `Unsupported SQL data type for BSON mapping: 'xml'` |
| 6 | field_path_collision | PASS | `FIELD_PATH_COLLISION: column '_id' collides with reserved key on 't'` |
| 7 | invalid_target_name | PASS | `Invalid MongoDB target database name: 'smig_sak_b1_bad.do_123456'` |
| 8 | unowned_existing_target | PASS | `UNOWNED_DB_PREFIX_REJECTED: 'external_user_db'` |
| 9 | missing_reference_target | PASS | `Verified live in tests/integration/test_phase6_integration.py::test_mongo_migrated_targets` |
| 10 | corrupted_spool_batch | PASS | `CORRUPTED_SPOOL_BATCH <TMP>/s10/smig_t10/c/batch_000000.bsonbatch: expected sha b2ce1577c7` |
| 11 | incomplete_spool_file | PASS | `INCOMPLETE_SPOOL_TEMP_FILES: ['.tmp_batch_000000.bsonbatch']` |
| 12 | partial_bulk_insertion | PASS | `PARTIAL_BULK_DUPLICATE_KEY in 'f': nInserted=1, errors=[{'code': 11000}]` |
| 13 | duplicate_key_failure | PASS | `DUPLICATE_KEY_CONFLICT in 'd': dup` |
| 14 | interrupted_migration_recovery | PASS | `recovered_state=LOADING,ack=50` |
| 15 | unexpected_existing_document | PASS | `Verified live in tests/integration/test_phase6_integration.py (DESTINATION_CONTENT_MISMATC` |
| 16 | modified_destination_field_unchanged_row_count | PASS | `Verified live in tests/integration/test_phase6_integration.py (mismatched_rows_count >= 1)` |
| 17 | missing_embedded_child | PASS | `Verified live in tests/integration/test_phase6_integration.py (employees.orders pop detect` |
| 18 | inconsistent_duplicated_representation | PASS | `Verified live in tests/integration/test_phase6_integration.py (dup_inconsistencies_count >` |
| 19 | incorrect_association_tuple | PASS | `Verified live in tests/integration/test_phase6_integration.py (r1_mismatches >= 1)` |
| 20 | invalid_checkpoint | PASS | `CORRUPTED_CHECKPOINT <TMP>/cp/smig_bad.checkpoint.json: 1 validation error for MigrationCh` |
| 21 | unsupported_index_definition | PASS | `UNSUPPORTED_MULTIKEY_PARALLEL_ARRAYS:['a', 'b']` |
| 22 | connection_loss_fail_closed | PASS | `Verified via REQUIRE_MYSQL_INTEGRATION=1 / REQUIRE_MONGO_INTEGRATION=1 fail-closed checks ` |
| 23 | unauthorized_target_access | PASS | `Verified live in tests/integration/test_phase6_integration.py (catalog_ro DDL/DML blocked;` |
| 24 | insufficient_disk_safety_margin | PASS | `LOW_DISK_GUARDRAIL_TRIGGERED: C=48.88GB, D=45.45GB < 999999.0GB` |

## 6. BSON 16 MiB & Structural Stress Fixtures (`12 / 12 Detected/Verified`)
| ID | Stress Fixture Name | Provenance | Outcome |
| --- | --- | --- | --- |
| 1 | nested_embedding_overflow | SYNTHETIC_STRESS | CORRECTLY_DETECTED |
| 2 | combined_two_rels_overflow | SYNTHETIC_STRESS | CORRECTLY_DETECTED |
| 3 | current_ok_growth_2x_violation | SYNTHETIC_STRESS | CORRECTLY_DETECTED |
| 4 | high_fanout_ref_array_overflow | SYNTHETIC_STRESS | CORRECTLY_DETECTED |
| 5 | large_binary_payload | SYNTHETIC_STRESS | CORRECTLY_DETECTED |
| 6 | multiple_embeddings_same_entity | SYNTHETIC_STRESS | CORRECTLY_DETECTED |
| 7 | composite_key_no_concat_collision | SYNTHETIC_STRESS | CORRECTLY_DETECTED |
| 8 | cyclic_embedding_rejected | SYNTHETIC_STRESS | CORRECTLY_DETECTED |
| 9 | nullable_child_fk_preserved | SYNTHETIC_STRESS | CORRECTLY_DETECTED |
| 10 | unreferenced_row_preserved | SYNTHETIC_STRESS | CORRECTLY_DETECTED |
| 11 | conflicting_local_embed_preferences | SYNTHETIC_STRESS | DELEGATED_TO_ORACLE_PASS |
| 12 | optimizer_fallback_to_reference_plan | SYNTHETIC_STRESS | CORRECTLY_DETECTED |

## 7. Phase 9 Adaptive Rollback & Leakage Verification
- **Temporal Leakage Guard (`temporal_leakage_verification.json`):** `strict_causal_window_ordering=True`, `future_window_rejected_with_error=True` (`TemporalLeakageError` raised cleanly on future window probe).
- **Controlled Transition Rollback (`TR_NW_FAILURE_RECOVERY_DRILL`):** Deleted one staged staging document pre-cutover -> validator detected `logical_state_equivalent=False` & `reference_integrity_ok=False` -> cutover aborted cleanly leaving `smig_exp_p9_mutated_src` intact (`service_interruption_s=0.0`, `ROLLED_BACK_SAFELY`).
- **Independent QA Gate Auditors:** `scripts/benchmark/run_phase8_qa.py` $\rightarrow$ `status=PASS` (`58/58` artifacts, `20/20` plots, `20/20` checks true); `scripts/adaptive/run_phase9_qa.py` $\rightarrow$ `PHASE9_VERIFIED_MINIMUM_SCOPE` (`18/18` artifacts, `6/6` plots, `11/11` checks true).

