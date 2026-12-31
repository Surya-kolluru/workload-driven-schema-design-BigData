"""Full relational state reconstruction & write/sequence/recovery verification (Phase 7 — Sections 18, 19, 20)."""
from __future__ import annotations

import json
import time
from collections import defaultdict
from datetime import UTC, datetime
from typing import Any

from pymongo import MongoClient
from pymongo.database import Database

from queries.mql import dispatch_read_query, execute_write_operation
from schema_mig.bson_feasibility.type_mapping import SHARED_CODEC_OPTIONS
from schema_mig.datasets.db import PROJECT_ROOT
from schema_mig.migration.consistency import (
    apply_fk_reassignment,
    apply_r1_ref_array_link,
)
from schema_mig.migration.integrity_verifier import _reconstruct_row_dict
from schema_mig.migration.orchestrator import _load_plan_for_target
from schema_mig.migration.plan_loader import build_migration_matrix
from schema_mig.migration.source_reader import hash_reconstructed_sql_row
from schema_mig.migration.target_provisioner import connect_scoped_mig_writer
from schema_mig.schema.models import SchemaMappingPlan
from schema_mig.verification.comparator import compare_result_sets
from schema_mig.verification.models import (
    DifferentialCaseResult,
    QueryCorrespondenceRecord,
    VerificationConfig,
)
from schema_mig.verification.mongo_executor import (
    cleanup_scratch_mongo_db,
    clone_target_to_scratch,
    execute_mongo_read_spec,
    grant_scratch_dbs_to_mig_writer,
)
from schema_mig.verification.sql_executor import (
    decode_typed_rows,
    encode_typed_rows,
    execute_mysql_write_or_mixed_ops,
    load_sql_cache_entry,
    reset_experimental_mysql_db,
    save_sql_cache_entry,
)

CAT_DIR = PROJECT_ROOT / "artifacts" / "datasets" / "catalogs"


def _norm(s: str) -> str:
    return s.strip("`").lower()


def compute_mongo_table_digests(
    db: Database[dict[str, Any]],
    plan: SchemaMappingPlan,
    catalog: dict[str, Any],
    *,
    tables: list[str] | None = None,
) -> dict[str, dict[str, Any]]:
    """Reconstruct exact logical SQL row hashes from MongoDB root collections & R1 peer arrays."""
    cat_tables = {_norm(k): v for k, v in catalog.get("tables", {}).items()}
    target_tables = [_norm(t) for t in (tables if tables is not None else sorted(cat_tables.keys()))]
    root_col_names = {_norm(c.collection_name) for c in plan.collections}

    r1_by_junc: dict[str, list[Any]] = defaultdict(list)
    for rr in plan.relationships:
        if rr.mapping_type == "BIDIRECTIONAL_REFERENCE_ARRAY":
            r1_by_junc[_norm(rr.child_table)].append(rr)

    out: dict[str, dict[str, Any]] = {}
    mod = 1 << 256
    for tbl in target_tables:
        tinfo = cat_tables[tbl]
        if tbl in root_col_names:
            col = db.get_collection(tbl, codec_options=SHARED_CODEC_OPTIONS)
            acc = 0
            cnt = 0
            for doc in col.find({}):
                row_dict = _reconstruct_row_dict(doc, tinfo)
                h_int = int(hash_reconstructed_sql_row(tinfo, row_dict), 16)
                acc = (acc + h_int) % mod
                cnt += 1
            out[tbl] = {"rows": cnt, "sha256_mod256": f"{acc:064x}"}
        elif tbl in r1_by_junc:
            edges = sorted(r1_by_junc[tbl], key=lambda e: e.parent_table)
            left_e, right_e = edges[0], edges[1]
            left_col = _norm(left_e.parent_table)
            left_pk_col = left_e.referenced_columns[0]
            left_fk_col = left_e.fk_columns[0]
            right_fk_col = right_e.fk_columns[0]
            arr_field = left_e.target_field_path.split(".")[-1].removesuffix("[]")
            acc = 0
            cnt = 0
            for doc in db[left_col].find({}):
                lv = doc.get(left_pk_col)
                for rv in doc.get(arr_field, []) or []:
                    row_dict = {left_fk_col: lv, right_fk_col: rv}
                    h_int = int(hash_reconstructed_sql_row(tinfo, row_dict), 16)
                    acc = (acc + h_int) % mod
                    cnt += 1
            out[tbl] = {"rows": cnt, "sha256_mod256": f"{acc:064x}"}
    return out


def _single_write_specs_by_dataset() -> dict[str, list[dict[str, Any]]]:
    """Deterministic ordered single/sequence write suite covering all 24 W01-W08 templates cleanly."""
    return {
        "northwind": [
            {"op_id": "nw_seq_w01_ins_order", "template_id": "NW_W01", "operation_type": "INSERT", "parameters": {"customer_id": "ALFKI", "employee_id": 1, "order_date": "1998-06-01 00:00:00", "shipper_id": 2, "freight": "55.2500", "ship_country": "Germany"}},
            {"op_id": "nw_seq_r02_after_ins", "template_id": "NW_R02", "operation_type": "SELECT", "parameters": {"customer_id": "ALFKI"}},
            {"op_id": "nw_seq_w02_ins_od", "template_id": "NW_W02", "operation_type": "INSERT", "parameters": {"order_id": 10643, "product_id": 11, "unit_price": "21.0000", "quantity": 5, "discount": 0.05}},
            {"op_id": "nw_seq_w04_upd_od", "template_id": "NW_W04", "operation_type": "UPDATE", "parameters": {"quantity": 9, "discount": 0.15, "order_id": 10643, "product_id": 11}},
            {"op_id": "nw_seq_r03_after_upd_od", "template_id": "NW_R03", "operation_type": "SELECT", "parameters": {"order_id": 10643}},
            {"op_id": "nw_seq_w03_upd_order", "template_id": "NW_W03", "operation_type": "UPDATE", "parameters": {"shipped_date": "1998-06-15 00:00:00", "freight": "99.9500", "order_id": 10643}},
            {"op_id": "nw_seq_w05_upd_prod_1", "template_id": "NW_W05", "operation_type": "UPDATE", "parameters": {"units_in_stock": 88, "unit_price": "25.5000", "product_id": 11}},
            {"op_id": "nw_seq_w05_upd_prod_2", "template_id": "NW_W05", "operation_type": "UPDATE", "parameters": {"units_in_stock": 77, "unit_price": "27.0000", "product_id": 11}},
            {"op_id": "nw_seq_r04_after_dup_upd", "template_id": "NW_R04", "operation_type": "SELECT", "parameters": {"category_id": 4}},
            {"op_id": "nw_seq_w06_upd_cust", "template_id": "NW_W06", "operation_type": "UPDATE", "parameters": {"contact_name": "Updated Maria Anders", "customer_id": "ALFKI"}},
            {"op_id": "nw_seq_r01_after_upd_cust", "template_id": "NW_R01", "operation_type": "SELECT", "parameters": {"customer_id": "ALFKI"}},
            {"op_id": "nw_seq_w08_invalid_fk_restrict", "template_id": "NW_W08", "operation_type": "DELETE", "parameters": {"order_id": 10248}},
            {"op_id": "nw_seq_w07_del_od", "template_id": "NW_W07", "operation_type": "DELETE", "parameters": {"order_id": 10643, "product_id": 11}},
            {"op_id": "nw_seq_w08_del_new_order", "template_id": "NW_W08", "operation_type": "DELETE", "parameters": {"order_id": "__LAST_INSERT_ORDER__"}},
        ],
        "sakila": [
            {"op_id": "sak_seq_w01_ins_rental", "template_id": "SAK_W01", "operation_type": "INSERT", "parameters": {"rental_date": "2026-01-01 00:00:00", "inventory_id": 1, "customer_id": 1, "staff_id": 1}},
            {"op_id": "sak_seq_w02_upd_rental", "template_id": "SAK_W02", "operation_type": "UPDATE", "parameters": {"return_date": "2026-02-01 12:00:00", "rental_id": 1}},
            {"op_id": "sak_seq_r02_after_upd_rental", "template_id": "SAK_R02", "operation_type": "SELECT", "parameters": {"customer_id": 1}},
            {"op_id": "sak_seq_w03_ins_pmt", "template_id": "SAK_W03", "operation_type": "INSERT", "parameters": {"customer_id": 1, "staff_id": 1, "rental_id": 1, "amount": "6.99", "payment_date": "2026-01-10 00:00:00"}},
            {"op_id": "sak_seq_w04_upd_pmt", "template_id": "SAK_W04", "operation_type": "UPDATE", "parameters": {"amount": "9.99", "payment_id": 1}},
            {"op_id": "sak_seq_r03_after_upd_pmt", "template_id": "SAK_R03", "operation_type": "SELECT", "parameters": {"customer_id": 1}},
            {"op_id": "sak_seq_w05_upd_film", "template_id": "SAK_W05", "operation_type": "UPDATE", "parameters": {"rental_rate": "3.49", "film_id": 1}},
            {"op_id": "sak_seq_r04_after_upd_film", "template_id": "SAK_R04", "operation_type": "SELECT", "parameters": {"film_id": 1}},
            {"op_id": "sak_seq_w06_upd_cust", "template_id": "SAK_W06", "operation_type": "UPDATE", "parameters": {"email": "updated_sak1@example.local", "customer_id": 1}},
            {"op_id": "sak_seq_r12_after_upd_cust", "template_id": "SAK_R12", "operation_type": "SELECT", "parameters": {"customer_id": 1}},
            {"op_id": "sak_seq_w07_del_pmt", "template_id": "SAK_W07", "operation_type": "DELETE", "parameters": {"payment_id": "__LAST_INSERT_PMT__"}},
            {"op_id": "sak_seq_w08_del_rental_setnull", "template_id": "SAK_W08", "operation_type": "DELETE", "parameters": {"rental_id": 1}},
            {"op_id": "sak_seq_r11_after_setnull", "template_id": "SAK_R11", "operation_type": "SELECT", "parameters": {"rental_id": 1}},
        ],
        "tpch_sf001": [
            {"op_id": "t001_seq_w01_ins_ord", "template_id": "TPCH_W01", "operation_type": "INSERT", "parameters": {"o_orderkey": 900001, "c_custkey": 1, "o_totalprice": "1234.56", "o_orderdate": "1998-08-15"}},
            {"op_id": "t001_seq_w02_ins_li", "template_id": "TPCH_W02", "operation_type": "INSERT", "parameters": {"o_orderkey": 900001, "ps_partkey": 1, "ps_suppkey": 2, "l_linenumber": 1, "l_quantity": "10.00", "l_extendedprice": "1000.00", "l_discount": "0.02", "l_shipdate": "1998-09-01", "l_commitdate": "1998-08-25", "l_receiptdate": "1998-09-10"}},
            {"op_id": "t001_seq_r03_after_ins", "template_id": "TPCH_R03", "operation_type": "SELECT", "parameters": {"o_orderkey": 900001}},
            {"op_id": "t001_seq_w03_upd_ord", "template_id": "TPCH_W03", "operation_type": "UPDATE", "parameters": {"o_orderstatus": "F", "o_totalprice": "2222.00", "o_orderkey": 900001}},
            {"op_id": "t001_seq_r02_after_upd_ord", "template_id": "TPCH_R02", "operation_type": "SELECT", "parameters": {"c_custkey": 1}},
            {"op_id": "t001_seq_w04_upd_li", "template_id": "TPCH_W04", "operation_type": "UPDATE", "parameters": {"l_quantity": "15.00", "l_returnflag": "R", "l_orderkey": 900001, "l_linenumber": 1}},
            {"op_id": "t001_seq_w05_upd_ps", "template_id": "TPCH_W05", "operation_type": "UPDATE", "parameters": {"ps_availqty": 500, "ps_supplycost": "45.50", "ps_partkey": 1, "ps_suppkey": 2}},
            {"op_id": "t001_seq_r07_after_upd_ps", "template_id": "TPCH_R07", "operation_type": "SELECT", "parameters": {"ps_partkey": 1, "ps_suppkey": 2}},
            {"op_id": "t001_seq_w06_upd_cust", "template_id": "TPCH_W06", "operation_type": "UPDATE", "parameters": {"c_acctbal": "9999.99", "c_custkey": 1}},
            {"op_id": "t001_seq_r01_after_upd_cust", "template_id": "TPCH_R01", "operation_type": "SELECT", "parameters": {"c_custkey": 1}},
            {"op_id": "t001_seq_w08_invalid_fk_restrict", "template_id": "TPCH_W08", "operation_type": "DELETE", "parameters": {"o_orderkey": 900001}},
            {"op_id": "t001_seq_w07_del_li", "template_id": "TPCH_W07", "operation_type": "DELETE", "parameters": {"l_orderkey": 900001, "l_linenumber": 1}},
            {"op_id": "t001_seq_w08_del_ord", "template_id": "TPCH_W08", "operation_type": "DELETE", "parameters": {"o_orderkey": 900001}},
        ],
        "tpch_sf01": [
            {"op_id": "t01_seq_w01_ins_ord", "template_id": "TPCH_W01", "operation_type": "INSERT", "parameters": {"o_orderkey": 9000001, "c_custkey": 1, "o_totalprice": "1234.56", "o_orderdate": "1998-08-15"}},
            {"op_id": "t01_seq_w02_ins_li", "template_id": "TPCH_W02", "operation_type": "INSERT", "parameters": {"o_orderkey": 9000001, "ps_partkey": 1, "ps_suppkey": 2, "l_linenumber": 1, "l_quantity": "10.00", "l_extendedprice": "1000.00", "l_discount": "0.02", "l_shipdate": "1998-09-01", "l_commitdate": "1998-08-25", "l_receiptdate": "1998-09-10"}},
            {"op_id": "t01_seq_r03_after_ins", "template_id": "TPCH_R03", "operation_type": "SELECT", "parameters": {"o_orderkey": 9000001}},
            {"op_id": "t01_seq_w03_upd_ord", "template_id": "TPCH_W03", "operation_type": "UPDATE", "parameters": {"o_orderstatus": "F", "o_totalprice": "2222.00", "o_orderkey": 9000001}},
            {"op_id": "t01_seq_w04_upd_li", "template_id": "TPCH_W04", "operation_type": "UPDATE", "parameters": {"l_quantity": "15.00", "l_returnflag": "R", "l_orderkey": 9000001, "l_linenumber": 1}},
            {"op_id": "t01_seq_w05_upd_ps", "template_id": "TPCH_W05", "operation_type": "UPDATE", "parameters": {"ps_availqty": 500, "ps_supplycost": "45.50", "ps_partkey": 1, "ps_suppkey": 2}},
            {"op_id": "t01_seq_w06_upd_cust", "template_id": "TPCH_W06", "operation_type": "UPDATE", "parameters": {"c_acctbal": "9999.99", "c_custkey": 1}},
            {"op_id": "t01_seq_w08_invalid_fk_restrict", "template_id": "TPCH_W08", "operation_type": "DELETE", "parameters": {"o_orderkey": 9000001}},
            {"op_id": "t01_seq_w07_del_li", "template_id": "TPCH_W07", "operation_type": "DELETE", "parameters": {"l_orderkey": 9000001, "l_linenumber": 1}},
            {"op_id": "t01_seq_w08_del_ord", "template_id": "TPCH_W08", "operation_type": "DELETE", "parameters": {"o_orderkey": 9000001}},
        ],
    }


def stage_a_capture_write_sequences(
    registry_by_id: dict[str, QueryCorrespondenceRecord],
    cfg: VerificationConfig,
) -> dict[str, Any]:
    """MySQL Stage A: execute write/mixed verification sequences on fresh `*_exp` copies and cache outcomes."""
    cache_dir = PROJECT_ROOT / cfg.execution["cache_root"] / "write_refs"
    cache_dir.mkdir(parents=True, exist_ok=True)
    epoch = int(cfg.write_verification["deterministic_timestamp_epoch"])
    specs = _single_write_specs_by_dataset()
    summary: list[dict[str, Any]] = []

    for ds, ops in specs.items():
        cat = json.loads((CAT_DIR / f"{ds}.json").read_text(encoding="utf-8"))
        reset_experimental_mysql_db(ds)
        # Resolve sequential dependent auto-increment placeholders via two-step or pre-inspection:
        # We run op-by-op via execute_mysql_write_or_mixed_ops cleanly after resolving __LAST_INSERT_*__ dynamically!
        resolved_ops: list[dict[str, Any]] = []
        last_order_id: int | None = None
        last_pmt_id: int | None = None

        # Pre-check current AUTO_INCREMENT next values cleanly or resolve step-by-step on _exp
        from schema_mig.workloads.snapshot import connect_workload_rw
        conn = connect_workload_rw(f"{ds}_exp")
        try:
            with conn.cursor() as cur:
                cur.execute(f"SET TIMESTAMP = {epoch}")
                for idx, op in enumerate(ops, 1):
                    tid = op["template_id"]
                    qrec = registry_by_id[tid]
                    p = dict(op["parameters"])
                    if p.get("order_id") == "__LAST_INSERT_ORDER__":
                        p["order_id"] = last_order_id
                    if p.get("payment_id") == "__LAST_INSERT_PMT__":
                        p["payment_id"] = last_pmt_id
                    resolved_ops.append({
                        **op,
                        "deterministic_epoch": epoch + idx,
                        "parameters": p,
                        "sql_template": qrec.sql_template,
                    })
                    if op["template_id"] == "NW_W01":
                        cur.execute("SELECT MAX(OrderID) + 1 FROM `orders`")
                        last_order_id = int(cur.fetchone()[0])
                    elif op["template_id"] == "SAK_W03":
                        cur.execute("SELECT MAX(payment_id) + 1 FROM `payment`")
                        last_pmt_id = int(cur.fetchone()[0])
        finally:
            conn.close()

        # Re-reset cleanly so pre-query didn't touch anything, and execute complete sequence!
        reset_experimental_mysql_db(ds)
        res = execute_mysql_write_or_mixed_ops(ds, resolved_ops, catalog=cat, deterministic_epoch=epoch)
        packed = []
        for orig_op, exec_op in zip(resolved_ops, res["op_results"], strict=True):
            packed.append({
                "op_id": orig_op["op_id"],
                "deterministic_epoch": orig_op["deterministic_epoch"],
                "template_id": orig_op["template_id"],
                "operation_type": orig_op["operation_type"],
                "parameters": orig_op["parameters"],
                "sql_sha256": registry_by_id[orig_op["template_id"]].sql_statement_hash,
                "status": exec_op["status"],
                "lastrowid": exec_op.get("lastrowid"),
                "affected_rows": exec_op.get("affected_rows", 0),
                "rows": encode_typed_rows(exec_op.get("rows", [])) if orig_op["operation_type"] == "SELECT" else [],
                "error": exec_op.get("error"),
            })

        save_sql_cache_entry(
            cache_dir / f"{ds}_writes.json.gz",
            {"dataset": ds, "ops": packed, "post_table_digests": res["table_digests"]},
        )
        summary.append({"dataset": ds, "ops_count": len(packed), "post_tables": len(res["table_digests"])})
    return {"generated_at_utc": datetime.now(UTC).isoformat(), "datasets": summary}


def stage_b_evaluate_write_sequences_and_recovery(
    registry_by_id: dict[str, QueryCorrespondenceRecord],
    cfg: VerificationConfig,
    *,
    client: MongoClient[dict[str, Any]] | None = None,
) -> tuple[list[DifferentialCaseResult], list[dict[str, Any]], dict[str, Any]]:
    """MongoDB Stage B: run write sequences across ALL 20 deployed target architectures + FK reassignment + recovery."""
    cache_dir = PROJECT_ROOT / cfg.execution["cache_root"] / "write_refs"
    abs_tol = float(cfg.numeric_tolerance_policy["float_comparison"]["abs_tol"])
    rel_tol = float(cfg.numeric_tolerance_policy["float_comparison"]["rel_tol"])

    logical_entries, targets, _ = build_migration_matrix()
    target_by_pid = {t.physical_target_id: t for t in targets}

    scratch_names = [f"smig_exp_wr_{t.physical_target_id}" for t in targets] + ["smig_exp_recovery_test"]
    grant_scratch_dbs_to_mig_writer(scratch_names)

    own_cl = client is None
    cl = client or connect_scoped_mig_writer()
    raw_by_pid: dict[str, list[DifferentialCaseResult]] = {}
    state_reports: list[dict[str, Any]] = []

    try:
        for t in targets:
            ds = t.dataset
            plan, plan_meta = _load_plan_for_target(t)
            plan_sha = str(plan_meta["plan_sha256"])
            cat = json.loads((CAT_DIR / f"{ds}.json").read_text(encoding="utf-8"))
            sql_wr = load_sql_cache_entry(cache_dir / f"{ds}_writes.json.gz")
            s_db = f"smig_exp_wr_{t.physical_target_id}"
            t0 = time.perf_counter()

            clone_target_to_scratch(cl, source_db_name=t.target_db_name, scratch_db_name=s_db, physical_fingerprint=t.physical_fingerprint)
            pid_results: list[DifferentialCaseResult] = []
            try:
                db = cl[s_db]
                for op in sql_wr["ops"]:
                    tid = op["template_id"]
                    qrec = registry_by_id[tid]
                    op_type = op["operation_type"]
                    params = dict(op["parameters"])

                    if op_type == "SELECT":
                        spec = dispatch_read_query(qrec.dataset_family, tid, params, plan)
                        m_res = execute_mongo_read_spec(cl, s_db, spec)
                        cmp = compare_result_sets(
                            decode_typed_rows(op["rows"]), m_res["rows"],
                            columns=qrec.expected_output_columns,
                            expected_types=qrec.expected_output_types,
                            ordering_mode=qrec.ordering_mode,
                            order_by_keys=qrec.order_by_keys,
                            allow_float_tol=qrec.uses_float_arithmetic,
                            abs_tol=abs_tol,
                            rel_tol=rel_tol,
                        )
                        pid_results.append(
                            DifferentialCaseResult(
                                run_scope="write_sequence", dataset=ds, logical_id=t.representative_logical_id,
                                strategy_id=plan.strategy_id, physical_target_id=t.physical_target_id,
                                target_db_name=t.target_db_name, frozen_plan_sha256=plan_sha,
                                template_id=tid, case_id=op["op_id"], operation_type="SELECT",
                                sql_sha256=op["sql_sha256"], mql_sha256=qrec.mql_implementation_hash,
                                access_path_type=spec.access_path_type, access_path_detail=spec.access_path_detail,
                                status="EQUIVALENT" if cmp.equivalent else "MISMATCH",
                                failure_category=cmp.failure_category,
                                expected_row_count=cmp.expected_row_count, actual_row_count=cmp.actual_row_count,
                                expected_fingerprint=cmp.expected_fingerprint, actual_fingerprint=cmp.actual_fingerprint,
                                matched_rows=cmp.matched_rows, missing_rows=cmp.missing_rows,
                                unexpected_rows=cmp.unexpected_rows, mismatched_field_values=cmp.mismatched_field_values,
                                diagnostic_duration_ms=m_res["duration_ms"], representative_diffs=cmp.representative_diffs,
                            )
                        )
                    else:
                        t_w0 = time.perf_counter()
                        mql_err: str | None = None
                        w_out: dict[str, Any] = {}
                        op_dt = datetime.fromtimestamp(int(op.get("deterministic_epoch", int(cfg.write_verification["deterministic_timestamp_epoch"]))), tz=UTC)
                        try:
                            w_out = execute_write_operation(
                                qrec.dataset_family, tid, params, db, plan,
                                deterministic_now_utc=op_dt,
                                assigned_auto_id=op.get("lastrowid"),
                            )
                        except Exception as exc:  # noqa: BLE001
                            mql_err = f"{type(exc).__name__}: {exc}"

                        sql_ok = op["status"] == "OK"
                        mql_ok = mql_err is None
                        if sql_ok and mql_ok and int(w_out.get("logical_affected_rows", -1)) == int(op.get("affected_rows", 0)):
                            st_w: Any = "EQUIVALENT"
                            fcat_w = None
                            edet_w = None
                        elif not sql_ok and not mql_ok:
                            st_w = "EQUIVALENT"
                            fcat_w = None
                            edet_w = f"Matched FK/constraint error: {mql_err}"
                        elif not mql_ok:
                            st_w = "MQL_ERROR"
                            fcat_w = "MQL_EXECUTION_ERROR"
                            edet_w = mql_err
                        else:
                            st_w = "MISMATCH"
                            fcat_w = "ROW_COUNT_MISMATCH"
                            edet_w = f"affected sql={op.get('affected_rows')} vs mql={w_out.get('logical_affected_rows')}"

                        pid_results.append(
                            DifferentialCaseResult(
                                run_scope="write_single", dataset=ds, logical_id=t.representative_logical_id,
                                strategy_id=plan.strategy_id, physical_target_id=t.physical_target_id,
                                target_db_name=t.target_db_name, frozen_plan_sha256=plan_sha,
                                template_id=tid, case_id=op["op_id"], operation_type=op_type,
                                sql_sha256=op["sql_sha256"], mql_sha256=qrec.mql_implementation_hash,
                                access_path_type=f"{plan.strategy_id}_WRITE_HANDLER",
                                access_path_detail=f"Manual write with {qrec.required_semantic_maintenance}",
                                status=st_w, failure_category=fcat_w,
                                expected_row_count=int(op.get("affected_rows", 0)),
                                actual_row_count=int(w_out.get("logical_affected_rows", 0)),
                                matched_rows=1 if st_w == "EQUIVALENT" else 0,
                                logical_affected_rows=int(w_out.get("logical_affected_rows", 0)),
                                physical_writes_executed=int(w_out.get("physical_writes_executed", 0)),
                                diagnostic_duration_ms=round((time.perf_counter() - t_w0) * 1000.0, 3),
                                error_detail=edet_w,
                            )
                        )

                mongo_digests = compute_mongo_table_digests(db, plan, cat)
                mismatched_tbls = [
                    {"table": tbl, "sql": sql_wr["post_table_digests"].get(tbl), "mongo": mongo_digests.get(tbl)}
                    for tbl in sorted(cat["tables"].keys())
                    if sql_wr["post_table_digests"].get(tbl) != mongo_digests.get(tbl)
                ]
                state_reports.append({
                    "physical_target_id": t.physical_target_id,
                    "dataset": ds,
                    "representative_logical_id": t.representative_logical_id,
                    "covered_logical_ids": t.covered_logical_ids,
                    "tables_checked": len(cat["tables"]),
                    "mismatched_tables_count": len(mismatched_tbls),
                    "mismatched_tables": mismatched_tbls[:5],
                    "elapsed_sec": round(time.perf_counter() - t0, 3),
                    "status": "PASS" if not mismatched_tbls else "FAIL",
                })
            finally:
                cleanup_scratch_mongo_db(cl, scratch_db_name=s_db, physical_fingerprint=t.physical_fingerprint)
            raw_by_pid[t.physical_target_id] = pid_results

        # Controlled multi-document FK reassignment & crash/interruption recovery test on smig_exp_recovery_test!
        nw_b1 = next(t for t in targets if t.representative_logical_id == "northwind/B1")
        clone_target_to_scratch(cl, source_db_name=nw_b1.target_db_name, scratch_db_name="smig_exp_recovery_test", physical_fingerprint=nw_b1.physical_fingerprint)
        try:
            rdb = cl["smig_exp_recovery_test"]
            # 1. FK reassignment of Order 10248 from CustomerID='VINET' -> 'ALFKI' on customers.orders[] + root orders
            orig_order = rdb["orders"].find_one({"OrderID": 10248})
            assert orig_order is not None
            apply_fk_reassignment(
                rdb,
                parent_collection="customers",
                old_parent_id={"t": "customers", "pk": orig_order["CustomerID"]},
                new_parent_id={"t": "customers", "pk": "ALFKI"},
                array_field="orders",
                child_doc={**orig_order, "CustomerID": "ALFKI", "__ref_CustomerID": {"t": "customers", "pk": "ALFKI"}},
                child_root_collection="orders",
                fk_updates={"CustomerID": "ALFKI", "__ref_CustomerID": {"t": "customers", "pk": "ALFKI"}},
            )
            alfki_doc = rdb["customers"].find_one({"CustomerID": "ALFKI"})
            fk_reassigned_ok = any(o["OrderID"] == 10248 for o in alfki_doc["orders"]) and rdb["orders"].find_one({"OrderID": 10248})["CustomerID"] == "ALFKI"

            # 2. Controlled interruption mid-multi-doc R1 link + idempotent replay recovery
            # Simulate interrupted step 1 (left side updated only) -> detect asymmetry -> replay symmetric step -> clean!
            rdb["employees"].update_one({"EmployeeID": 1}, {"$addToSet": {"employeeterritories_refs": "01581"}})
            left_has = "01581" in rdb["employees"].find_one({"EmployeeID": 1})["employeeterritories_refs"]
            right_has_before = 1 in rdb["territories"].find_one({"TerritoryID": "01581"})["employeeterritories_refs"]
            apply_r1_ref_array_link(
                rdb,
                left_collection="employees", left_id={"t": "employees", "pk": 1}, left_array_field="employeeterritories_refs", right_pk_val="01581",
                right_collection="territories", right_id={"t": "territories", "pk": "01581"}, right_array_field="employeeterritories_refs", left_pk_val=1,
            )
            right_has_after = 1 in rdb["territories"].find_one({"TerritoryID": "01581"})["employeeterritories_refs"]
            recovery_report = {
                "generated_at_utc": datetime.now(UTC).isoformat(),
                "fk_reassignment_verified": fk_reassigned_ok,
                "interrupted_non_atomic_mid_state_observed": left_has and (not right_has_before),
                "idempotent_recovery_restored_symmetry": left_has and right_has_after,
                "standalone_mongo_multi_doc_tx_limitation": "Standalone MongoDB 8.0 has no cross-document ACID transactions; crash mid-sync causes temporary asymmetry until application replay completes.",
                "status": "PASS" if (fk_reassigned_ok and left_has and right_has_after) else "FAIL",
            }
        finally:
            cleanup_scratch_mongo_db(cl, scratch_db_name="smig_exp_recovery_test", physical_fingerprint=nw_b1.physical_fingerprint)
    finally:
        if own_cl:
            cl.close()

    # Expand across covered logical entries cleanly (B3 excluded)
    expanded_results: list[DifferentialCaseResult] = []
    for le in logical_entries:
        if not le.eligible:
            continue
        assert le.physical_target_id is not None
        pt = target_by_pid[le.physical_target_id]
        for r in raw_by_pid[pt.physical_target_id]:
            expanded_results.append(r.model_copy(update={"logical_id": le.logical_id, "strategy_id": le.strategy_id, "frozen_plan_sha256": le.plan_sha256}))

    return expanded_results, state_reports, recovery_report
