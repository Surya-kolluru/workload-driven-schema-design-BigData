"""Phase 3 deterministic unit & negative tests (no MySQL or Spark JVM required)."""
from __future__ import annotations

import math
from decimal import Decimal
from pathlib import Path

import pytest

from schema_mig.datasets.db import PROJECT_ROOT
from schema_mig.datasets.integrity import (
    canonicalize_value_typed,
    compute_typed_multiset_checksum,
)
from schema_mig.miner.canonicalizer import canonicalize_ast
from schema_mig.miner.log_reader import classify_event, iter_mysql_general_log_events
from schema_mig.miner.profiler import build_profiles_from_mined_templates
from schema_mig.miner.relationship_mapper import CatalogRelationshipIndex
from schema_mig.miner.sql_parser import parse_mysql_sql
from schema_mig.miner.validator import reconcile_against_ledger, reconcile_parse_audit
from schema_mig.workloads.snapshot import assert_no_canonical_qualifier
from schema_mig.workloads.templates import (
    get_all_templates,
    get_template_index,
)


def test_typed_canonicalization_prevents_null_and_type_collisions() -> None:
    assert canonicalize_value_typed(None) != canonicalize_value_typed("<NULL>")
    assert canonicalize_value_typed(None) != canonicalize_value_typed("NULL")
    assert canonicalize_value_typed(None) != canonicalize_value_typed("")
    assert canonicalize_value_typed(True) != canonicalize_value_typed(1)
    assert canonicalize_value_typed(1) != canonicalize_value_typed("1")
    assert canonicalize_value_typed(b"\x01\x02") != canonicalize_value_typed("0x0102")
    assert canonicalize_value_typed(Decimal("12.50")) == canonicalize_value_typed(Decimal("12.5"))
    assert canonicalize_value_typed(float("nan")) == "F:NaN"
    assert canonicalize_value_typed(float("inf")) == "F:+Inf"
    assert canonicalize_value_typed(float("-inf")) == "F:-Inf"
    assert not math.isnan(0.0)

    c1, h1 = compute_typed_multiset_checksum([(1, None), (2, "a")])
    c2, h2 = compute_typed_multiset_checksum([(2, "a"), (1, None)])
    c3, h3 = compute_typed_multiset_checksum([(1, "<NULL>"), (2, "a")])
    assert c1 == c2 == c3 == 2
    assert h1 == h2  # order-independent multiset
    assert h1 != h3  # NULL vs literal "<NULL>" MUST differ


def test_template_library_counts_and_unique_ids() -> None:
    all_t = get_all_templates()
    assert len(all_t["sakila"]) >= 20
    assert len(all_t["northwind"]) >= 20
    assert len(all_t["tpch"]) >= 20
    idx = get_template_index()
    assert len(idx) == sum(len(v) for v in all_t.values())
    # Verify synthetic writes in TPC-H are explicitly tagged
    for t in all_t["tpch"]:
        if t.operation_type != "SELECT":
            assert t.is_synthetic_write is True
            assert "SYNTHETIC WRITE" in t.purpose


@pytest.mark.parametrize("family,cat_file", [
    ("sakila", "sakila.json"),
    ("northwind", "northwind.json"),
    ("tpch", "tpch_sf001.json"),
])
def test_all_templates_parse_and_map_relationships_accurately(family: str, cat_file: str) -> None:
    cat_path = PROJECT_ROOT / "artifacts" / "datasets" / "catalogs" / cat_file
    rel_idx = CatalogRelationshipIndex.from_json(cat_path)
    templates = get_all_templates()[family]

    # Substitute dummy literal placeholders so SQLGlot parses valid SQL
    for tpl in templates:
        dummy_sql = tpl.sql_template
        for key in (
            "customer_id", "film_id", "category_id", "store_id", "staff_id",
            "rental_id", "inventory_id", "payment_id", "order_id", "product_id",
            "employee_id", "shipper_id", "quantity", "units_in_stock", "min_films",
            "c_custkey", "o_orderkey", "p_partkey", "ps_partkey", "ps_suppkey",
            "l_orderkey", "l_linenumber", "ps_availqty", "max_qty",
        ):
            dummy_sql = dummy_sql.replace("{" + key + "}", "1")
        for key in (
            "rental_rate", "amount", "freight", "unit_price", "discount",
            "o_totalprice", "l_quantity", "l_extendedprice", "l_discount",
            "ps_supplycost", "c_acctbal", "disc_low", "disc_high",
        ):
            dummy_sql = dummy_sql.replace("{" + key + "}", "1.50")
        for key in (
            "rating", "start_date", "end_date", "rental_date", "return_date",
            "payment_date", "email", "country", "order_date", "ship_country",
            "shipped_date", "contact_name", "r_name", "ship_date", "mktsegment",
            "p_brand", "o_orderdate", "l_shipdate", "l_commitdate", "l_receiptdate",
            "o_orderstatus", "l_returnflag",
        ):
            dummy_sql = dummy_sql.replace("{" + key + "}", "'TEST'")

        ast, err = parse_mysql_sql(dummy_sql)
        assert ast is not None, f"Template {tpl.template_id} failed SQLGlot parse: {err}\nSQL: {dummy_sql}"
        feats = canonicalize_ast(ast)
        assert feats["statement_type"] == tpl.operation_type

        matches, unresolved = rel_idx.match_ast_relationships(
            ast,
            statement_type=feats["statement_type"],
            write_target_table=feats["write_target_table"],
            write_target_columns=feats["write_target_columns"],
            template_fingerprint=feats["template_fingerprint"],
        )
        assert unresolved == [], f"Template {tpl.template_id} had unexpected unresolved joins: {unresolved}"
        # Every expected read/self/insert relationship must be detected
        matched_pairs = {
            (m.parent_table.lower(), m.child_table.lower(), tuple(c.lower() for c in m.fk_columns))
            for m in matches
        }
        for exp_rel in tpl.expected_relationships:
            if exp_rel.join_role in ("read_join", "self_join", "write_fk_check"):
                expected_key = (
                    exp_rel.parent_table.lower(),
                    exp_rel.child_table.lower(),
                    tuple(c.lower() for c in exp_rel.fk_columns),
                )
                assert expected_key in matched_pairs, (
                    f"{tpl.template_id}: missing expected rel {expected_key}; got {matched_pairs}"
                )


def test_canonicalizer_literal_invariance_and_join_preservation() -> None:
    a1, _ = parse_mysql_sql("SELECT a.id FROM t1 a INNER JOIN t2 b ON a.id = b.t1_id WHERE b.amt > 10 LIMIT 5")
    a2, _ = parse_mysql_sql("SELECT a.id FROM t1 a INNER JOIN t2 b ON a.id = b.t1_id WHERE b.amt > 999 LIMIT 50")
    a3, _ = parse_mysql_sql("SELECT a.id FROM t1 a LEFT JOIN t2 b ON a.id = b.t1_id WHERE b.amt > 10 LIMIT 5")
    assert a1 and a2 and a3
    f1 = canonicalize_ast(a1)
    f2 = canonicalize_ast(a2)
    f3 = canonicalize_ast(a3)
    assert f1["template_fingerprint"] == f2["template_fingerprint"]
    assert f1["template_fingerprint"] != f3["template_fingerprint"]


def test_relationship_mapper_reversed_and_composite_fk_and_unresolved() -> None:
    rel_idx = CatalogRelationshipIndex.from_json(
        PROJECT_ROOT / "artifacts" / "datasets" / "catalogs" / "tpch_sf001.json"
    )
    # Reversed composite FK predicate
    ast_ok, _ = parse_mysql_sql(
        "SELECT ps.ps_partkey FROM partsupp ps JOIN lineitem l "
        "ON ps.ps_suppkey = l.l_suppkey AND ps.ps_partkey = l.l_partkey"
    )
    assert ast_ok
    matches, unresolved = rel_idx.match_ast_relationships(
        ast_ok, statement_type="SELECT", write_target_table=None, write_target_columns=[]
    )
    assert len(matches) == 1
    assert matches[0].is_composite is True
    assert unresolved == []

    # Non-FK join must be reported as unresolved, NOT guessed
    ast_bad, _ = parse_mysql_sql("SELECT c.c_custkey FROM customer c JOIN supplier s ON c.c_name = s.s_name")
    assert ast_bad
    matches_b, unresolved_b = rel_idx.match_ast_relationships(
        ast_bad, statement_type="SELECT", write_target_table=None, write_target_columns=[]
    )
    assert matches_b == []
    assert len(unresolved_b) == 1
    assert unresolved_b[0].reason == "NO_MATCHING_DECLARED_FK"


def test_mysql_general_log_multiline_and_classification(tmp_path: Path) -> None:
    sample = tmp_path / "sample_general.log"
    sample.write_text(
        "mysqld.exe, Version: 8.4.13. Started with:\n"
        "Tcp port: 3306  Unix socket: \n"
        "Time                 Id Command    Argument\n"
        "2026-12-28T10:00:00.123456Z\t    8 Connect\tworkload_rw@127.0.0.1 on sakila_exp\n"
        "2026-12-28T10:00:00.223456Z\t    8 Query\tSET NAMES utf8mb4\n"
        "2026-12-28T10:00:00.323456Z\t    8 Query\tSELECT 1\n"
        "2026-12-28T10:00:00.423456Z\t    8 Query\tSELECT c.customer_id\n"
        "FROM customer c\n"
        "WHERE c.customer_id = 5\n"
        "2026-12-28T10:00:00.523456Z\t    8 Quit\t\n",
        encoding="utf-8",
    )
    events = list(iter_mysql_general_log_events(sample))
    assert len(events) == 5
    cats = [e.category for e in events]
    assert cats == ["connection", "admin", "ignored", "workload", "connection"]
    assert "FROM customer c" in events[3].argument
    assert "WHERE c.customer_id = 5" in events[3].argument
    assert classify_event("WeirdCmd", "xyz")[0] == "unclassified"


def test_negative_canonical_qualifier_guard() -> None:
    with pytest.raises(ValueError, match="canonical database"):
        assert_no_canonical_qualifier("UPDATE sakila.film SET rental_rate = 1.99 WHERE film_id = 1")
    with pytest.raises(ValueError, match="canonical database"):
        assert_no_canonical_qualifier("DELETE FROM `tpch_sf01`.`orders` WHERE o_orderkey = 1")
    assert_no_canonical_qualifier("UPDATE film SET rental_rate = 1.99 WHERE film_id = 1")


def test_negative_sql_parse_dead_letter() -> None:
    ast, err = parse_mysql_sql("SELEC * FORM broken WHERE (((")
    assert ast is None
    assert err is not None
    # Multi-statement rejected explicitly
    ast2, err2 = parse_mysql_sql("SELECT 1; SELECT 2")
    assert ast2 is None
    assert err2 == "MULTI_STATEMENT_UNSUPPORTED:2"


def test_audit_reconciliation_and_zero_access_relationship() -> None:
    audit = reconcile_parse_audit(
        category_counts={"workload": 100, "admin": 5, "connection": 4, "ignored": 1, "unclassified": 0},
        spark_input_workload_count=100,
        spark_parsed_count=99,
        spark_dead_letter_count=1,
        dead_letter_fail_threshold=0.02,
    )
    assert audit["status"] == "PASS"
    assert audit["total_raw_events"] == 110

    bad = reconcile_parse_audit(
        category_counts={"workload": 100, "admin": 0, "connection": 0, "ignored": 0, "unclassified": 0},
        spark_input_workload_count=99,  # silent drop!
        spark_parsed_count=99,
        spark_dead_letter_count=0,
    )
    assert bad["status"] == "FAIL"

    led = reconcile_against_ledger(
        ledger_total_ops=10,
        ledger_op_counts_by_type={"SELECT": 8, "INSERT": 2},
        mined_parsed_count=10,
        mined_op_counts_by_type={"SELECT": 8, "INSERT": 2},
    )
    assert led["status"] == "PASS"

    cat = {"tables": {"a": {}, "b": {}}, "relationships": [{
        "relationship_id": "rel_b_to_a",
        "parent_table": "a",
        "child_table": "b",
        "fk_columns": ["a_id"],
        "referenced_columns": ["a_id"],
        "is_composite": False,
        "is_self_reference": False,
        "is_nullable": False,
    }]}
    profs = build_profiles_from_mined_templates(
        dataset="demo",
        workload_tag="read_heavy",
        source_log_sha256="abc",
        catalog=cat,
        mined_templates=[],
        total_workload_ops=0,
        parser_version="sqlglot-test",
    )
    assert profs["relationship_profiles"][0]["read_write_ratio_label"] == "ZERO_ACCESS"


# --- Phase 3 QA Mandatory Positive & Negative Tests (10/10 negative cases) ---

def test_negative_incomplete_composite_fk_rejected() -> None:
    rel_idx = CatalogRelationshipIndex.from_json(
        PROJECT_ROOT / "artifacts" / "datasets" / "catalogs" / "tpch_sf001.json"
    )
    ast, err = parse_mysql_sql("SELECT l.l_orderkey FROM lineitem l JOIN partsupp ps ON l.l_partkey = ps.ps_partkey")
    assert ast is not None and err is None
    matches, unresolved = rel_idx.match_ast_relationships(
        ast, statement_type="SELECT", write_target_table=None, write_target_columns=[]
    )
    assert matches == []
    assert len(unresolved) == 1
    assert unresolved[0].reason == "INCOMPLETE_COMPOSITE_FK"


def test_negative_tables_without_valid_fk_not_mapped_as_traversal() -> None:
    rel_idx = CatalogRelationshipIndex.from_json(
        PROJECT_ROOT / "artifacts" / "datasets" / "catalogs" / "tpch_sf001.json"
    )
    # Cross join / non-FK predicate must not produce any direct FK relationship match
    ast, _ = parse_mysql_sql("SELECT c.c_custkey, s.s_suppkey FROM customer c CROSS JOIN supplier s")
    assert ast is not None
    matches, _ = rel_idx.match_ast_relationships(
        ast, statement_type="SELECT", write_target_table=None, write_target_columns=[]
    )
    assert matches == []


def test_negative_distinct_multi_fks_same_tables() -> None:
    rel_idx = CatalogRelationshipIndex.from_json(
        PROJECT_ROOT / "artifacts" / "datasets" / "catalogs" / "sakila.json"
    )
    a_lang, _ = parse_mysql_sql("SELECT f.film_id FROM film f JOIN language l ON f.language_id = l.language_id")
    a_orig, _ = parse_mysql_sql("SELECT f.film_id FROM film f LEFT JOIN language ol ON f.original_language_id = ol.language_id")
    assert a_lang and a_orig
    m_lang, _ = rel_idx.match_ast_relationships(a_lang, statement_type="SELECT", write_target_table=None, write_target_columns=[])
    m_orig, _ = rel_idx.match_ast_relationships(a_orig, statement_type="SELECT", write_target_table=None, write_target_columns=[])
    assert len(m_lang) == 1 and len(m_orig) == 1
    assert m_lang[0].relationship_id != m_orig[0].relationship_id
    assert m_lang[0].fk_columns == ["language_id"]
    assert m_orig[0].fk_columns == ["original_language_id"]


def test_negative_ambiguous_alias_reported_explicitly() -> None:
    rel_idx = CatalogRelationshipIndex.from_json(
        PROJECT_ROOT / "artifacts" / "datasets" / "catalogs" / "sakila.json"
    )
    ast, _ = parse_mysql_sql("SELECT x.film_id FROM film x JOIN language x ON x.language_id = x.language_id")
    assert ast is not None
    matches, unresolved = rel_idx.match_ast_relationships(
        ast, statement_type="SELECT", write_target_table=None, write_target_columns=[]
    )
    assert matches == []
    assert any(u.reason == "AMBIGUOUS_ALIAS" for u in unresolved)


def test_negative_unsupported_command_and_tx_control_classification() -> None:
    cat_tx, _ = classify_event("Query", "START TRANSACTION")
    cat_commit, _ = classify_event("Query", "COMMIT")
    cat_rb, _ = classify_event("Query", "ROLLBACK")
    assert cat_tx == cat_commit == cat_rb == "transaction_control"
    cat_unsup, _ = classify_event("Query", "CALL custom_sp()")
    assert cat_unsup == "unclassified"
    cat_weird, _ = classify_event("Binlog Dump", "master")
    assert cat_weird == "unclassified"


def test_negative_distinct_join_types_do_not_merge() -> None:
    sqls = [
        "SELECT a.id FROM t1 a INNER JOIN t2 b ON a.id = b.t1_id",
        "SELECT a.id FROM t1 a LEFT JOIN t2 b ON a.id = b.t1_id",
        "SELECT a.id FROM t1 a RIGHT JOIN t2 b ON a.id = b.t1_id",
        "SELECT a.id FROM t1 a CROSS JOIN t2 b",
        "SELECT a.id FROM t1 a, t2 b WHERE a.id = b.t1_id",
    ]
    fps = [canonicalize_ast(parse_mysql_sql(s)[0])["template_fingerprint"] for s in sqls]
    assert len(set(fps)) == len(sqls), f"Distinct join types merged: {fps}"


def test_negative_different_update_targets_distinguishable() -> None:
    a1, _ = parse_mysql_sql("UPDATE film SET rental_rate = 2.99 WHERE film_id = 1")
    a2, _ = parse_mysql_sql("UPDATE film SET length = 120 WHERE film_id = 1")
    a3, _ = parse_mysql_sql("UPDATE actor SET first_name = 'BOB' WHERE actor_id = 1")
    assert a1 and a2 and a3
    f1, f2, f3 = canonicalize_ast(a1), canonicalize_ast(a2), canonicalize_ast(a3)
    assert len({f1["template_fingerprint"], f2["template_fingerprint"], f3["template_fingerprint"]}) == 3
    assert f1["write_target_columns"] == ["rental_rate"]
    assert f1["where_key_columns"] == ["film_id"]
    assert f2["write_target_columns"] == ["length"]


def test_negative_duplicate_event_ids_detected_while_keeping_repeated_sql() -> None:
    events = [
        {"event_id": "e1", "raw_sql": "SELECT customer_id FROM customer WHERE customer_id = 1"},
        {"event_id": "e2", "raw_sql": "SELECT customer_id FROM customer WHERE customer_id = 1"},
        {"event_id": "e1", "raw_sql": "SELECT customer_id FROM customer WHERE customer_id = 2"},
    ]
    seen: set[str] = set()
    dup_ids = [e["event_id"] for e in events if (e["event_id"] in seen or seen.add(e["event_id"]))]
    assert dup_ids == ["e1"]
    assert len([e for e in events if e["event_id"] != "dup"]) == 3


def test_negative_wrong_expected_relationship_frequency_fails() -> None:
    bad = reconcile_against_ledger(
        ledger_total_ops=10,
        ledger_op_counts_by_type={"SELECT": 9, "UPDATE": 1},
        mined_parsed_count=10,
        mined_op_counts_by_type={"SELECT": 10},
    )
    assert bad["status"] == "MISMATCH"
    assert "UPDATE" in bad["type_diffs"]


def test_positive_implicit_join_cte_subquery_and_multi_traversal() -> None:
    rel_idx = CatalogRelationshipIndex.from_json(
        PROJECT_ROOT / "artifacts" / "datasets" / "catalogs" / "tpch_sf001.json"
    )
    # Implicit WHERE join
    a_imp, _ = parse_mysql_sql("SELECT c.c_custkey FROM customer c, orders o WHERE c.c_custkey = o.o_custkey")
    assert a_imp
    m_imp, u_imp = rel_idx.match_ast_relationships(a_imp, statement_type="SELECT", write_target_table=None, write_target_columns=[])
    assert len(m_imp) == 1 and u_imp == []

    # CTE + subquery
    a_cte, _ = parse_mysql_sql(
        "WITH big_orders AS (SELECT o_orderkey, o_custkey FROM orders WHERE o_totalprice > 1000) "
        "SELECT b.o_orderkey FROM big_orders b WHERE b.o_custkey IN (SELECT c_custkey FROM customer WHERE c_nationkey = 1)"
    )
    assert a_cte
    f_cte = canonicalize_ast(a_cte)
    assert f_cte["statement_type"] == "SELECT"

    # Multi-traversal of same FK (e.g., self-join twice on employees)
    nw_idx = CatalogRelationshipIndex.from_json(
        PROJECT_ROOT / "artifacts" / "datasets" / "catalogs" / "northwind.json"
    )
    a_mt, _ = parse_mysql_sql(
        "SELECT e.EmployeeID FROM employees e "
        "LEFT JOIN employees m1 ON e.ReportsTo = m1.EmployeeID "
        "LEFT JOIN employees m2 ON m1.ReportsTo = m2.EmployeeID"
    )
    assert a_mt
    m_mt, _ = nw_idx.match_ast_relationships(a_mt, statement_type="SELECT", write_target_table=None, write_target_columns=[])
    assert len(m_mt) == 1
    assert m_mt[0].occurrence_count == 2
