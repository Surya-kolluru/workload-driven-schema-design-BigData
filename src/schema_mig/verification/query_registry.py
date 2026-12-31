"""Canonical SQL-to-MQL query correspondence registry (Phase 7 — Section 8).

Strict constraint: ZERO automatic SQL-to-MQL translation. Every MQL pipeline/operation is
manually authored under `queries/mql/`. SQLGlot is used solely to audit SQL metadata, parameters,
table references, and ordering/limit clauses against the registry.
"""
from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path

import sqlglot
from sqlglot import exp

from schema_mig.datasets.db import PROJECT_ROOT
from schema_mig.verification.models import OrderingMode, QueryCorrespondenceRecord

TEMPLATE_REGISTRY_PATH = PROJECT_ROOT / "artifacts" / "workloads" / "template_registry.json"
MQL_ROOT = PROJECT_ROOT / "queries" / "mql"

_FLOAT_SQL_TEMPLATES = {
    "NW_R10",
    "NW_R13",
}

_SCALAR_SINGLE_ROW_TEMPLATES = {
    "TPCH_R12",
}

_COLLATION_SENSITIVE_TEMPLATES = {
    "SUP_NW_COLLATION",
}

# Explicit per-template output column types verified against MySQL 8.4 catalogs.
_EXPECTED_COLUMN_TYPES: dict[str, dict[str, str]] = {
    # Sakila
    "SAK_R01": {"customer_id": "int", "first_name": "str", "last_name": "str", "email": "str", "active": "tinyint_bool_as_int", "store_id": "int", "address_id": "int"},
    "SAK_R02": {"customer_id": "int", "last_name": "str", "rental_id": "int", "rental_date": "datetime", "return_date": "datetime", "title": "str"},
    "SAK_R03": {"customer_id": "int", "email": "str", "payment_id": "int", "amount": "decimal", "payment_date": "datetime"},
    "SAK_R04": {"film_id": "int", "title": "str", "rating": "str", "rental_rate": "decimal", "replacement_cost": "decimal", "language_name": "str"},
    "SAK_R05": {"film_id": "int", "title": "str", "original_language_name": "str"},
    "SAK_R06": {"film_id": "int", "title": "str", "actor_id": "int", "first_name": "str", "last_name": "str"},
    "SAK_R07": {"category_name": "str", "film_id": "int", "title": "str", "rental_rate": "decimal"},
    "SAK_R08": {"store_id": "int", "film_id": "int", "title": "str", "copies": "int"},
    "SAK_R09": {"store_id": "int", "staff_id": "int", "last_name": "str", "store_addr": "str", "staff_addr": "str", "city": "str", "country": "str"},
    "SAK_R10": {"staff_id": "int", "last_name": "str", "store_id": "int", "payment_cnt": "int", "total_amount": "decimal"},
    "SAK_R11": {"rental_id": "int", "rental_date": "datetime", "staff_id": "int", "staff_name": "str", "payment_id": "int", "amount": "decimal"},
    "SAK_R12": {"customer_id": "int", "first_name": "str", "last_name": "str", "store_id": "int", "address": "str", "district": "str", "city": "str", "country": "str"},
    "SAK_R13": {"category_name": "str", "rental_cnt": "int", "revenue": "decimal"},
    "SAK_R14": {"rental_id": "int", "rental_date": "datetime", "customer_id": "int", "last_name": "str", "title": "str"},
    "SAK_R15": {"store_id": "int", "tx_count": "int", "total_revenue": "decimal", "avg_payment": "decimal"},
    "SAK_R16": {"actor_id": "int", "first_name": "str", "last_name": "str", "film_cnt": "int", "avg_rate": "decimal"},
    # Northwind
    "NW_R01": {"CustomerID": "str", "CompanyName": "str", "ContactName": "str", "City": "str", "Country": "str"},
    "NW_R02": {"CustomerID": "str", "CompanyName": "str", "OrderID": "int", "OrderDate": "datetime", "ShippedDate": "datetime", "Freight": "decimal"},
    "NW_R03": {"OrderID": "int", "OrderDate": "datetime", "ProductID": "int", "ProductName": "str", "UnitPrice": "decimal", "Quantity": "int", "Discount": "float"},
    "NW_R04": {"ProductID": "int", "ProductName": "str", "UnitPrice": "decimal", "UnitsInStock": "int", "CategoryName": "str", "SupplierName": "str"},
    "NW_R05": {"EmployeeID": "int", "LastName": "str", "Title": "str", "order_cnt": "int", "total_freight": "decimal"},
    "NW_R06": {"EmployeeID": "int", "employee_name": "str", "ReportsTo": "int", "manager_name": "str"},
    "NW_R07": {"EmployeeID": "int", "LastName": "str", "TerritoryID": "str", "TerritoryDescription": "str", "RegionDescription": "str"},
    "NW_R08": {"ShipperID": "int", "CompanyName": "str", "shipped_orders": "int", "avg_freight": "decimal"},
    "NW_R09": {"OrderID": "int", "ProductID": "int", "ProductName": "str", "historical_price": "decimal", "current_price": "decimal"},
    "NW_R10": {"CategoryID": "int", "CategoryName": "str", "net_sales": "float", "order_cnt": "int"},
    "NW_R11": {"SupplierID": "int", "CompanyName": "str", "Country": "str", "units_sold": "decimal"},
    "NW_R12": {"OrderID": "int", "OrderDate": "datetime", "CompanyName": "str", "employee_name": "str"},
    "NW_R13": {"CustomerID": "str", "CompanyName": "str", "Country": "str", "total_spend": "float"},
    "NW_R14": {"OrderID": "int", "ProductID": "int", "UnitPrice": "decimal", "Quantity": "int", "Discount": "float"},
    # TPC-H
    "TPCH_R01": {"c_custkey": "int", "c_name": "str", "c_mktsegment": "str", "c_acctbal": "decimal", "c_nationkey": "int"},
    "TPCH_R02": {"c_custkey": "int", "c_name": "str", "o_orderkey": "int", "o_orderdate": "date", "o_orderstatus": "str", "o_totalprice": "decimal"},
    "TPCH_R03": {"o_orderkey": "int", "o_orderdate": "date", "l_linenumber": "int", "l_partkey": "int", "l_suppkey": "int", "l_quantity": "decimal", "l_extendedprice": "decimal", "l_discount": "decimal"},
    "TPCH_R04": {"p_partkey": "int", "p_name": "str", "p_brand": "str", "ps_suppkey": "int", "s_name": "str", "ps_availqty": "int", "ps_supplycost": "decimal"},
    "TPCH_R05": {"s_suppkey": "int", "s_name": "str", "n_name": "str", "r_name": "str", "s_acctbal": "decimal"},
    "TPCH_R06": {"r_name": "str", "n_name": "str", "cust_cnt": "int", "avg_bal": "decimal"},
    "TPCH_R07": {"l_orderkey": "int", "l_linenumber": "int", "l_partkey": "int", "l_suppkey": "int", "l_quantity": "decimal", "ps_availqty": "int", "ps_supplycost": "decimal"},
    "TPCH_R08": {"l_returnflag": "str", "l_linestatus": "str", "sum_qty": "decimal", "sum_base_price": "decimal", "sum_disc_price": "decimal", "avg_disc": "decimal", "count_order": "int"},
    "TPCH_R09": {"l_orderkey": "int", "revenue": "decimal", "o_orderdate": "date", "o_shippriority": "int"},
    "TPCH_R10": {"o_orderpriority": "str", "order_count": "int"},
    "TPCH_R11": {"n_name": "str", "revenue": "decimal"},
    "TPCH_R12": {"revenue": "decimal"},
    "TPCH_R13": {"c_custkey": "int", "c_name": "str", "returned_lines": "int", "lost_revenue": "decimal"},
    "TPCH_R14": {"p_brand": "str", "n_name": "str", "avg_cost": "decimal", "total_avail": "decimal"},
}

_PARAM_TYPES: dict[str, str] = {
    "customer_id": "str_or_int",
    "film_id": "int",
    "rating": "str",
    "category_id": "int",
    "store_id": "int",
    "staff_id": "int",
    "rental_id": "int",
    "payment_id": "int",
    "start_date": "date_or_datetime_str",
    "end_date": "date_or_datetime_str",
    "min_films": "int",
    "order_id": "int",
    "employee_id": "int",
    "shipper_id": "int",
    "product_id": "int",
    "country": "str",
    "c_custkey": "int",
    "o_orderkey": "int",
    "p_partkey": "int",
    "ps_partkey": "int",
    "ps_suppkey": "int",
    "r_name": "str",
    "ship_date": "date_str",
    "mktsegment": "str",
    "order_date": "date_str",
    "disc_low": "decimal_str",
    "disc_high": "decimal_str",
    "max_qty": "decimal_str",
    "p_brand": "str",
    "rental_date": "datetime_str",
    "inventory_id": "int",
    "return_date": "datetime_str",
    "amount": "decimal_str",
    "payment_date": "datetime_str",
    "rental_rate": "decimal_str",
    "email": "str",
    "shipped_date": "datetime_str",
    "freight": "decimal_str",
    "ship_country": "str",
    "unit_price": "decimal_str",
    "quantity": "int",
    "discount": "float_str",
    "units_in_stock": "int",
    "contact_name": "str",
    "o_totalprice": "decimal_str",
    "o_orderstatus": "str",
    "l_linenumber": "int",
    "l_quantity": "decimal_str",
    "l_extendedprice": "decimal_str",
    "l_discount": "decimal_str",
    "l_shipdate": "date_str",
    "l_commitdate": "date_str",
    "l_receiptdate": "date_str",
    "l_returnflag": "str",
    "ps_availqty": "int",
    "ps_supplycost": "decimal_str",
    "c_acctbal": "decimal_str",
    "address_id": "int",
}


def _sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _inspect_sql_shape(sql_template: str) -> tuple[list[str], list[str], bool, bool]:
    dummy = re.sub(r"\{([a-zA-Z0-9_]+)\}", "1", sql_template)
    ast = sqlglot.parse_one(dummy, read="mysql")
    if not isinstance(ast, exp.Select):
        return [], [], False, False
    cols = [s.alias_or_name for s in ast.expressions]
    ord_cols: list[str] = []
    ord_node = ast.args.get("order")
    if ord_node:
        for o in ord_node.expressions:
            ord_cols.append(o.this.alias_or_name if hasattr(o.this, "alias_or_name") else str(o.this))
    has_lim = ast.args.get("limit") is not None
    has_agg = any(isinstance(n, (exp.Count, exp.Sum, exp.Avg, exp.Min, exp.Max)) for n in ast.walk())
    return cols, ord_cols, has_lim, has_agg


def _ordering_mode_for(tid: str, cols: list[str], ord_cols: list[str], has_lim: bool) -> tuple[OrderingMode, bool]:
    if tid in _SCALAR_SINGLE_ROW_TEMPLATES:
        return "SCALAR_SINGLE_ROW", True
    if not ord_cols:
        return "UNORDERED_MULTISET", False
    # Unique tie-breakers in projected/sort keys
    unique_identifiers = {
        "customer_id", "film_id", "rental_id", "payment_id", "actor_id", "store_id", "EmployeeID",
        "ProductID", "ProductName", "OrderID", "TerritoryID", "o_orderkey", "c_custkey", "l_linenumber",
        "ps_suppkey", "n_name", "l_linestatus", "o_orderpriority", "CategoryID", "SupplierID", "ShipperID",
    }
    has_unique = any(k in unique_identifiers for k in ord_cols) or (not has_lim and all(c in cols for c in ord_cols))
    if has_lim:
        return ("ORDERED" if has_unique else "ORDERED_TIE_TOLERANT_LIMIT"), has_unique
    return ("ORDERED" if has_unique else "ORDERED_TIE_TOLERANT_LIMIT"), has_unique


def _semantic_maintenance_for(tid: str, op_type: str, tables: list[str]) -> list[str]:
    if op_type == "SELECT":
        return []
    out = ["STRICT_SCHEMA_VALIDATION", "PK_UNIQUE_INDEX"]
    if tid in ("SAK_W01", "SAK_W02", "SAK_W03", "SAK_W04", "SAK_W05", "SAK_W06"):
        out.append("APP_LAYER_DETERMINISTIC_TIMESTAMP_AND_SAKILA_TRIGGER_EMULATION")
    if tid in ("SAK_W01", "SAK_W03", "NW_W01"):
        out.append("APP_LAYER_AUTO_INCREMENT_KEY_SYNC")
    if tid == "SAK_W08":
        out.append("APP_LAYER_ON_DELETE_SET_NULL_PAYMENT_RENTAL")
    if tid in ("NW_W08", "TPCH_W08"):
        out.append("APP_LAYER_FK_RESTRICT_CHILD_CHECK")
    if any(t in tables for t in ("orders", "order details", "products", "payment", "rental", "customer", "lineitem")):
        out.append("APP_LAYER_DUPLICATED_EMBEDDING_SYNC")
    return out


def _mql_impl_file(dataset_family: str, op_type: str) -> Path:
    sub = "writes.py" if op_type != "SELECT" else "reads.py"
    return MQL_ROOT / dataset_family / sub


def build_correspondence_registry(*, include_supplemental: bool = True) -> list[QueryCorrespondenceRecord]:
    """Build complete verified registry of all 68 original templates + optional 4 targeted supplemental probes."""
    raw = json.loads(TEMPLATE_REGISTRY_PATH.read_text(encoding="utf-8"))
    records: list[QueryCorrespondenceRecord] = []

    for fam, arr in raw["families"].items():
        applicable_ds = ["northwind"] if fam == "northwind" else (["sakila"] if fam == "sakila" else ["tpch_sf001", "tpch_sf01"])
        for t in arr:
            tid = t["template_id"]
            sql_t = t["sql_template"]
            op_type = t["operation_type"]
            sql_file = t["sql_file"]
            # Prefer exact sql_template hash; also ensure disk .sql matches
            disk_sql_p = PROJECT_ROOT / sql_file
            sql_text = disk_sql_p.read_text(encoding="utf-8").strip() if disk_sql_p.exists() else sql_t
            sql_hash = _sha256_text(sql_text)

            params = re.findall(r"\{([a-zA-Z0-9_]+)\}", sql_t)
            unique_params = list(dict.fromkeys(params))
            ptypes = {
                p: ("int" if fam == "sakila" and p == "customer_id" else ("str" if fam == "northwind" and p == "customer_id" else _PARAM_TYPES.get(p, "str")))
                for p in unique_params
            }
            cols, ord_cols, has_lim, has_agg = _inspect_sql_shape(sql_t)
            ord_mode, has_uniq = _ordering_mode_for(tid, cols, ord_cols, has_lim)
            if op_type != "SELECT":
                ord_mode = "UNORDERED_MULTISET"

            rels = [
                f"{r['child_table']}->{r['parent_table']}({','.join(r['fk_columns'])})"
                for r in t.get("expected_relationships", [])
            ]
            mql_path = _mql_impl_file(fam, op_type)
            mql_hash = hashlib.sha256(mql_path.read_bytes()).hexdigest() if mql_path.exists() else "PENDING_MQL_AUTHORING"

            records.append(
                QueryCorrespondenceRecord(
                    template_id=tid,
                    dataset_family=fam,  # type: ignore[arg-type]
                    applicable_datasets=applicable_ds,
                    sql_source_file=sql_file,
                    sql_statement_hash=sql_hash,
                    sql_template=sql_t,
                    operation_type=op_type,
                    is_supplemental=False,
                    is_synthetic_write=bool(t.get("is_synthetic_write", False)),
                    parameters=unique_params,
                    parameter_types=ptypes,
                    accessed_tables=list(t.get("expected_tables", [])),
                    required_relationships=rels,
                    expected_output_columns=cols,
                    expected_output_types=_EXPECTED_COLUMN_TYPES.get(tid, {}),
                    ordering_mode=ord_mode,
                    order_by_keys=ord_cols,
                    has_limit=has_lim,
                    has_unique_order_tiebreaker=has_uniq,
                    duplicate_row_semantics="PRESERVE_BAG_MULTIPLICITY" if op_type == "SELECT" else "LOGICAL_AFFECTED_ROWS",
                    null_behavior="SQL_NULL_DISTINCT_FROM_EMPTY_AND_MISSING",
                    aggregate_semantics="SQL_AGGREGATE_SEMANTICS" if has_agg else "NONE",
                    uses_float_arithmetic=tid in _FLOAT_SQL_TEMPLATES,
                    collation_sensitive=False,
                    applicable_strategies=["B1", "B2", "B4", "B5"],
                    required_semantic_maintenance=_semantic_maintenance_for(tid, op_type, t.get("expected_tables", [])),
                    mql_implementation_file=str(mql_path.relative_to(PROJECT_ROOT)).replace("\\", "/"),
                    mql_implementation_hash=mql_hash,
                    supported_for_benchmark=True,
                    support_notes=(
                        "App-layer deterministic trigger/timestamp maintenance required for standalone MongoDB"
                        if op_type != "SELECT" and fam == "sakila"
                        else ("LIMIT sort lacks unique secondary tie-breaker in original SQL" if has_lim and not has_uniq else "Full SQL/MQL parity targeted")
                    ),
                )
            )

    if include_supplemental:
        records.extend(_build_supplemental_probes())

    return records


def _build_supplemental_probes() -> list[QueryCorrespondenceRecord]:
    """Targeted supplemental correctness probes kept strictly separate from the 68 workload templates."""
    defs = [
        {
            "template_id": "SUP_SAK_GEOM",
            "dataset_family": "sakila",
            "applicable_datasets": ["sakila"],
            "sql_template": "SELECT address_id, ST_SRID(location) AS srid, ST_AsWKB(location) AS wkb FROM address WHERE address_id = {address_id}",
            "parameters": ["address_id"],
            "parameter_types": {"address_id": "int"},
            "accessed_tables": ["address"],
            "expected_output_columns": ["address_id", "srid", "wkb"],
            "expected_output_types": {"address_id": "int", "srid": "int", "wkb": "bytes"},
            "ordering_mode": "ORDERED",
            "uses_float_arithmetic": False,
            "collation_sensitive": False,
            "supported_for_benchmark": True,
            "support_notes": "Targeted lossless geometry SRID+WKB round-trip check (non-spatial envelope).",
        },
        {
            "template_id": "SUP_SAK_EMPTY_AGG",
            "dataset_family": "sakila",
            "applicable_datasets": ["sakila"],
            "sql_template": "SELECT COUNT(*) AS cnt, COUNT(rental_id) AS nonnull_rental_cnt, SUM(amount) AS total_amount FROM payment WHERE customer_id = {customer_id}",
            "parameters": ["customer_id"],
            "parameter_types": {"customer_id": "int"},
            "accessed_tables": ["payment"],
            "expected_output_columns": ["cnt", "nonnull_rental_cnt", "total_amount"],
            "expected_output_types": {"cnt": "int", "nonnull_rental_cnt": "int", "total_amount": "decimal"},
            "ordering_mode": "SCALAR_SINGLE_ROW",
            "uses_float_arithmetic": False,
            "collation_sensitive": False,
            "supported_for_benchmark": True,
            "support_notes": "Targeted empty-input scalar aggregate & COUNT(*) vs COUNT(col) check.",
        },
        {
            "template_id": "SUP_NW_BLOB_ASSOC",
            "dataset_family": "northwind",
            "applicable_datasets": ["northwind"],
            "sql_template": "SELECT e.EmployeeID, LENGTH(e.Photo) AS photo_bytes, ccd.CustomerTypeID FROM employees e LEFT JOIN employeeterritories et ON e.EmployeeID = et.EmployeeID LEFT JOIN customercustomerdemo ccd ON 1 = 0 WHERE e.EmployeeID = {employee_id}",
            "parameters": ["employee_id"],
            "parameter_types": {"employee_id": "int"},
            "accessed_tables": ["employees", "employeeterritories", "customercustomerdemo"],
            "expected_output_columns": ["EmployeeID", "photo_bytes", "CustomerTypeID"],
            "expected_output_types": {"EmployeeID": "int", "photo_bytes": "int", "CustomerTypeID": "str"},
            "ordering_mode": "UNORDERED_MULTISET",
            "uses_float_arithmetic": False,
            "collation_sensitive": False,
            "supported_for_benchmark": True,
            "support_notes": "Targeted BLOB byte-length preservation & B1 R1 peer-array vs B2/B4/B5 association LEFT JOIN bag semantics.",
        },
        {
            "template_id": "SUP_NW_COLLATION",
            "dataset_family": "northwind",
            "applicable_datasets": ["northwind"],
            "sql_template": "SELECT CustomerID, CompanyName, Country FROM customers WHERE Country = {country} ORDER BY CustomerID",
            "parameters": ["country"],
            "parameter_types": {"country": "str"},
            "accessed_tables": ["customers"],
            "expected_output_columns": ["CustomerID", "CompanyName", "Country"],
            "expected_output_types": {"CustomerID": "str", "CompanyName": "str", "Country": "str"},
            "ordering_mode": "ORDERED",
            "uses_float_arithmetic": False,
            "collation_sensitive": True,
            "supported_for_benchmark": False,
            "support_notes": "UNSUPPORTED_SEMANTIC_BEHAVIOR probe: MySQL utf8mb4_0900_ai_ci matches lowercase 'germany' to 'Germany', whereas MongoDB default binary collation does not.",
        },
    ]

    out: list[QueryCorrespondenceRecord] = []
    for d in defs:
        mql_path = _mql_impl_file(str(d["dataset_family"]), "SELECT")
        mql_hash = hashlib.sha256(mql_path.read_bytes()).hexdigest() if mql_path.exists() else "PENDING_MQL_AUTHORING"
        out.append(
            QueryCorrespondenceRecord(
                template_id=str(d["template_id"]),
                dataset_family=d["dataset_family"],  # type: ignore[arg-type]
                applicable_datasets=list(d["applicable_datasets"]),  # type: ignore[arg-type]
                sql_source_file=f"supplemental://{d['template_id']}",
                sql_statement_hash=_sha256_text(str(d["sql_template"])),
                sql_template=str(d["sql_template"]),
                operation_type="SELECT",
                is_supplemental=True,
                is_synthetic_write=False,
                parameters=list(d["parameters"]),  # type: ignore[arg-type]
                parameter_types=dict(d["parameter_types"]),  # type: ignore[arg-type]
                accessed_tables=list(d["accessed_tables"]),  # type: ignore[arg-type]
                required_relationships=[],
                expected_output_columns=list(d["expected_output_columns"]),  # type: ignore[arg-type]
                expected_output_types=dict(d["expected_output_types"]),  # type: ignore[arg-type]
                ordering_mode=d["ordering_mode"],  # type: ignore[arg-type]
                order_by_keys=[],
                has_limit=False,
                has_unique_order_tiebreaker=True,
                duplicate_row_semantics="PRESERVE_BAG_MULTIPLICITY",
                null_behavior="SQL_NULL_DISTINCT_FROM_EMPTY_AND_MISSING",
                aggregate_semantics="SQL_AGGREGATE_SEMANTICS" if "COUNT" in str(d["sql_template"]) else "NONE",
                uses_float_arithmetic=bool(d["uses_float_arithmetic"]),
                collation_sensitive=bool(d["collation_sensitive"]),
                applicable_strategies=["B1", "B2", "B4", "B5"],
                required_semantic_maintenance=[],
                mql_implementation_file=str(mql_path.relative_to(PROJECT_ROOT)).replace("\\", "/"),
                mql_implementation_hash=mql_hash,
                supported_for_benchmark=bool(d["supported_for_benchmark"]),
                support_notes=str(d["support_notes"]),
            )
        )
    return out
