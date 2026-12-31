"""Phase 2 deterministic unit tests (no MySQL connection required)."""
from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from pathlib import Path

import pytest

from schema_mig.catalog.extractor import detect_cycles, stable_rel_id
from schema_mig.catalog.profiler import compute_fanout_stats
from schema_mig.datasets.db import load_datasets_config
from schema_mig.datasets.integrity import (
    canonicalize_value,
    compute_streaming_table_checksum,
    scan_sql_safety,
    sha256_file,
    verify_sha256,
)
from schema_mig.datasets.northwind_convert import (
    _normalize_tsql_date,
    _split_sql_values,
)
from schema_mig.datasets.validator import count_sakila_expected_rows_from_sql


def test_load_datasets_config_rejects_invalid(tmp_path: Path) -> None:
    bad = tmp_path / "bad.yaml"
    bad.write_text("foo: bar\n", encoding="utf-8")
    with pytest.raises(ValueError):
        load_datasets_config(bad)


def test_sha256_reproducibility_and_mismatch(tmp_path: Path) -> None:
    f = tmp_path / "sample.bin"
    f.write_bytes(b"hello world")
    h1 = sha256_file(f)
    h2 = sha256_file(f)
    assert h1 == h2 == "b94d27b9934d3e08a52e52d7da7dabfac484efe37a5380ee9088f7ace2efcde9"
    verify_sha256(f, h1)
    with pytest.raises(ValueError, match="SHA-256 mismatch"):
        verify_sha256(f, "0" * 64)


def test_sql_safety_scanner() -> None:
    safe = "-- GRANT ALL\nSELECT * FROM foo;\n/* INTO OUTFILE 'x' */"
    assert scan_sql_safety(safe) == []
    unsafe = "CREATE USER 'bad'@'%' IDENTIFIED BY 'pw';\nLOAD DATA INFILE '/etc/passwd' INTO TABLE x;"
    hits = scan_sql_safety(unsafe)
    assert any("CREATE USER" in h for h in hits)
    assert any("LOAD DATA" in h for h in hits)


def test_canonicalize_value_preserves_types() -> None:
    assert canonicalize_value(None) == "<NULL>"
    assert canonicalize_value(Decimal("12.5000")) == "12.5"
    assert canonicalize_value(Decimal("0.00")) == "0"
    assert canonicalize_value(True) == "1"
    assert canonicalize_value(date(2026, 12, 28)) == "2026-12-28"
    assert canonicalize_value(datetime(2026, 12, 28, 1, 2, 3)) == "2026-12-28 01:02:03.000000"
    assert canonicalize_value(b"\xab\xcd") == "0xabcd"
    assert canonicalize_value("a\r\nb") == "a\nb"


def test_streaming_checksum_deterministic_and_order_sensitive() -> None:
    n1, c1 = compute_streaming_table_checksum([(1, Decimal("10.00")), (2, None)])
    n2, c2 = compute_streaming_table_checksum([(1, Decimal(10)), (2, None)])
    n3, c3 = compute_streaming_table_checksum([(2, None), (1, Decimal("10.00"))])
    assert n1 == n2 == n3 == 2
    assert c1 == c2
    assert c1 != c3


def test_tsql_date_and_value_splitter() -> None:
    assert _normalize_tsql_date("7/4/1996") == "1996-07-04 00:00:00"
    assert _normalize_tsql_date("Dec 08 1948") == "1948-12-08 00:00:00"
    with pytest.raises(ValueError):
        _normalize_tsql_date("not-a-date")
    parts = _split_sql_values("10248, N'59 rue de l''Abbaye, Paris', NULL, 32.38, 0x0A0B")
    assert len(parts) == 5
    assert parts[1] == "N'59 rue de l''Abbaye, Paris'"
    assert parts[2] == "NULL"


def test_sakila_insert_counter(tmp_path: Path) -> None:
    sql = tmp_path / "mini.sql"
    sql.write_text(
        "INSERT INTO `actor` VALUES (1,'A','B'),(2,'C','D,(E)');\n"
        "INSERT INTO film (id, title) VALUES (10,'X');\n",
        encoding="utf-8",
    )
    counts = count_sakila_expected_rows_from_sql(sql)
    assert counts == {"actor": 2, "film": 1}


def test_stable_rel_id_composite_and_cycle_detection() -> None:
    r1 = stable_rel_id("lineitem", ["l_partkey", "l_suppkey"], "partsupp", ["ps_partkey", "ps_suppkey"])
    r2 = stable_rel_id("lineitem", ["l_partkey", "l_suppkey"], "partsupp", ["ps_partkey", "ps_suppkey"])
    r3 = stable_rel_id("lineitem", ["l_suppkey", "l_partkey"], "partsupp", ["ps_partkey", "ps_suppkey"])
    assert r1 == r2
    assert r1 != r3  # order matters for composite keys!

    cycles = detect_cycles(
        [
            {"child_table": "Employees", "parent_table": "Employees"},
            {"child_table": "Orders", "parent_table": "Customers"},
            {"child_table": "A", "parent_table": "B"},
            {"child_table": "B", "parent_table": "A"},
        ]
    )
    assert ["Employees", "Employees"] in cycles
    assert ["A", "B", "A"] in cycles


def test_fanout_stats_includes_zeros_and_separate_nonzero() -> None:
    stats = compute_fanout_stats([0, 0, 1, 2, 7])
    assert stats["count"] == 5
    assert stats["zero_child_parents"] == 2
    assert stats["min"] == 0
    assert stats["mean"] == 2.0
    assert stats["median"] == 1.0
    assert stats["max"] == 7
    assert stats["nonzero_mean"] == round((1 + 2 + 7) / 3, 4)
    assert stats["percentile_method"] == "linear_interpolation_type7"

    empty = compute_fanout_stats([])
    assert empty["count"] == 0 and empty["max"] == 0


def test_negative_zip_path_traversal_rejected(tmp_path: Path) -> None:
    import zipfile

    from schema_mig.datasets.integrity import validate_zip_members

    bad_zip = tmp_path / "traversal.zip"
    with zipfile.ZipFile(bad_zip, "w") as zf:
        zf.writestr("../escape.txt", "bad")
    with pytest.raises(ValueError, match="Unsafe ZIP entries"):
        validate_zip_members(bad_zip)


def test_negative_missing_source_file(tmp_path: Path) -> None:
    missing = tmp_path / "does_not_exist.csv"
    with pytest.raises(FileNotFoundError):
        sha256_file(missing)


def test_negative_invalid_relationship_metadata() -> None:
    # Missing required parent_table key must fail explicitly
    with pytest.raises(KeyError):
        detect_cycles([{"child_table": "orders"}])


def test_nullable_fk_and_zero_child_parent_fanout_exact() -> None:
    # Manual hand-calculated fixture: parent fan-outs = [0, 0, 0, 1, 3]
    stats = compute_fanout_stats([0, 0, 0, 1, 3])
    assert stats["count"] == 5
    assert stats["zero_child_parents"] == 3
    assert stats["mean"] == 0.8
    assert stats["median"] == 0.0
    assert stats["p90"] == 2.2
    assert stats["max"] == 3
    assert stats["nonzero_mean"] == 2.0
    assert stats["nonzero_max"] == 3
