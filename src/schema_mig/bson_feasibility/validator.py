"""Collection-level & plan-level exact BSON feasibility auditor (Phase 5)."""
from __future__ import annotations

from typing import Any

import pymysql

from schema_mig.bson_feasibility.document_builder import stream_collection_documents
from schema_mig.bson_feasibility.identity import IdentityRegistry
from schema_mig.bson_feasibility.models import (
    BsonFeasibilityCode,
    CollectionBsonProfile,
    OversizedDocumentRecord,
)
from schema_mig.bson_feasibility.size_calculator import (
    DEFAULT_ADVISORY_BYTES,
    HARD_BSON_LIMIT_BYTES,
    MAX_NESTING_DEPTH,
    StreamingSizeAccumulator,
    check_bson_boundary,
    encode_exact_bson_bytes,
)
from schema_mig.schema.models import SchemaMappingPlan


def _norm(s: str) -> str:
    return s.strip("`").lower()


def audit_plan_exact_bson(
    conn_root: pymysql.Connection,
    conn_aux: pymysql.Connection,
    database: str,
    catalog: dict[str, Any],
    plan: SchemaMappingPlan,
    *,
    batch_size: int = 500,
    advisory_bytes: int = DEFAULT_ADVISORY_BYTES,
    hard_limit: int = HARD_BSON_LIMIT_BYTES,
    max_depth: int = MAX_NESTING_DEPTH,
) -> tuple[list[CollectionBsonProfile], list[OversizedDocumentRecord]]:
    """Stream 100% of constructed documents for every root collection and measure exact BSON bytes."""
    cat_tables = {_norm(k): v for k, v in catalog.get("tables", {}).items()}
    profiles: list[CollectionBsonProfile] = []
    oversized: list[OversizedDocumentRecord] = []

    for col in sorted(plan.collections, key=lambda c: c.collection_name):
        root_t = _norm(col.root_table)
        expected_rows = int(cat_tables[root_t].get("exact_row_count", 0))
        acc = StreamingSizeAccumulator(
            advisory_bytes=advisory_bytes,
            hard_limit=hard_limit,
        )
        reg = IdentityRegistry()
        dup_occ = 0

        for doc, emb_cnt in stream_collection_documents(
            conn_root, conn_aux, database, catalog, plan, col, batch_size=batch_size
        ):
            doc_id_obj = doc.get("_id", {"t": root_t, "pk": acc.doc_count})
            doc_id_sig = reg.register(doc_id_obj) if isinstance(doc_id_obj, dict) and "t" in doc_id_obj else str(doc_id_obj)
            if col.duplicated_fields:
                dup_occ += emb_cnt
            try:
                sz, depth = encode_exact_bson_bytes(doc)
                ok_b, reason = check_bson_boundary(sz, depth, hard_limit=hard_limit, max_depth=max_depth)
                acc.add(sz, depth, doc_id_sig, ok=True)
                if not ok_b:
                    oversized.append(
                        OversizedDocumentRecord(
                            dataset=plan.dataset,
                            strategy_id=plan.strategy_id,
                            collection_name=col.collection_name,
                            doc_id=doc_id_sig,
                            size_bytes=sz,
                            hard_limit_bytes=hard_limit,
                            overflow_bytes=max(0, sz - hard_limit),
                            nesting_depth=depth,
                            source_tables=col.source_tables,
                            reason=reason or "LIMIT_EXCEEDED",
                        )
                    )
            except (ValueError, TypeError, OverflowError) as exc:
                acc.add(0, 0, doc_id_sig, ok=False)
                oversized.append(
                    OversizedDocumentRecord(
                        dataset=plan.dataset,
                        strategy_id=plan.strategy_id,
                        collection_name=col.collection_name,
                        doc_id=doc_id_sig,
                        size_bytes=-1,
                        hard_limit_bytes=hard_limit,
                        overflow_bytes=-1,
                        nesting_depth=0,
                        source_tables=col.source_tables,
                        reason=f"ENCODE_FAILURE:{type(exc).__name__}:{exc}",
                    )
                )

        st = acc.finalize()
        complete = (st.doc_count == expected_rows)
        unrep = max(0, expected_rows - st.doc_count)
        if not complete:
            code: BsonFeasibilityCode = "VERIFICATION_INCOMPLETE"
        elif st.exceeding_hard_limit > 0 or st.encode_failures > 0 or st.max_nesting_depth > max_depth:
            code = "CURRENT_EXACT_INFEASIBLE"
        else:
            code = "CURRENT_EXACT_FEASIBLE"

        profiles.append(
            CollectionBsonProfile(
                dataset=plan.dataset,
                strategy_id=plan.strategy_id,
                collection_name=col.collection_name,
                root_table=root_t,
                expected_source_rows=expected_rows,
                constructed_docs=st.doc_count,
                encoded_ok=st.encoded_ok,
                encode_failures=st.encode_failures,
                coverage_complete=complete,
                total_bson_bytes=st.total_bson_bytes,
                min_bytes=st.min_bytes,
                mean_bytes=st.mean_bytes,
                median_bytes=st.median_bytes,
                p95_bytes=st.p95_bytes,
                p99_bytes=st.p99_bytes,
                max_bytes=st.max_bytes,
                headroom_bytes=hard_limit - st.max_bytes,
                largest_doc_id=st.largest_doc_id,
                exceeding_hard_limit=st.exceeding_hard_limit,
                approaching_advisory_limit=st.approaching_advisory_limit,
                max_nesting_depth=st.max_nesting_depth,
                source_rows_represented=st.doc_count,
                duplicate_source_occurrences=dup_occ,
                unrepresented_source_ids=unrep,
                unresolved_references=0,
                status=code,
            )
        )

    return profiles, oversized
