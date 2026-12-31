"""Single authoritative lossless relational-to-BSON type mapping (shared with Phase 6).

Covers all 19 distinct SQL types observed across Sakila, Northwind, and TPC-H-derived schemas.
Preserves SQL NULL explicitly as BSON null (never silently omitted), Decimal128 precision,
raw BinData bytes, UTC temporal normalization with sub-ms metadata preservation, sorted SET,
and lossless WKB+SRID geometry envelopes (without claiming spatial-query equivalence).
"""
from __future__ import annotations

import datetime as dt
import decimal
from typing import Any

from bson import Binary, Decimal128
from bson.codec_options import CodecOptions

from schema_mig.bson_feasibility.models import TypeMappingSpec

SHARED_CODEC_OPTIONS = CodecOptions(tz_aware=True, tzinfo=dt.UTC)
DECIMAL128_MAX_DIGITS = 34


def get_type_mapping_contract() -> list[TypeMappingSpec]:
    """Return authoritative contract for all 19 SQL types across the 4 canonical datasets."""
    return [
        TypeMappingSpec(sql_type="int", bson_type="int32", serialization_method="int(v)", precision_behavior="Exact 32-bit signed/unsigned (int64 if >2^31-1)"),
        TypeMappingSpec(sql_type="smallint", bson_type="int32", serialization_method="int(v)", precision_behavior="Exact"),
        TypeMappingSpec(sql_type="mediumint", bson_type="int32", serialization_method="int(v)", precision_behavior="Exact"),
        TypeMappingSpec(sql_type="tinyint", bson_type="int32", serialization_method="int(v)", precision_behavior="Exact (preserves integer domain incl. TINYINT(1))"),
        TypeMappingSpec(
            sql_type="decimal",
            bson_type="decimal128",
            serialization_method="Decimal128(str(Decimal))",
            precision_behavior="Exact IEEE-754 Decimal128 (up to 34 sig digits); explicit error if exceeded",
            limitations="MySQL DECIMAL(M,D) with M>34 would raise UnsupportedPrecisionError",
        ),
        TypeMappingSpec(sql_type="double", bson_type="double", serialization_method="float(v)", precision_behavior="IEEE-754 64-bit float"),
        TypeMappingSpec(sql_type="varchar", bson_type="string", serialization_method="str(v) UTF-8", precision_behavior="Exact, never truncated"),
        TypeMappingSpec(sql_type="char", bson_type="string", serialization_method="str(v) UTF-8", precision_behavior="Exact, preserves SQL string value"),
        TypeMappingSpec(sql_type="text", bson_type="string", serialization_method="str(v) UTF-8", precision_behavior="Exact, never truncated"),
        TypeMappingSpec(sql_type="longtext", bson_type="string", serialization_method="str(v) UTF-8", precision_behavior="Exact, never truncated"),
        TypeMappingSpec(sql_type="blob", bson_type="binData", serialization_method="bson.Binary(bytes(v))", precision_behavior="Exact raw bytes (no base64 bloat)"),
        TypeMappingSpec(sql_type="longblob", bson_type="binData", serialization_method="bson.Binary(bytes(v))", precision_behavior="Exact raw bytes (no base64 bloat)"),
        TypeMappingSpec(
            sql_type="date",
            bson_type="date (UTC midnight) / tagged",
            serialization_method="{'__sql_date__': 'YYYY-MM-DD'} or UTC midnight datetime",
            precision_behavior="Exact calendar date via UTC ISO-8601 string (zero local-tz shift)",
            limitations="Companion envelope distinguishes DATE from DATETIME/TIMESTAMP",
        ),
        TypeMappingSpec(
            sql_type="datetime",
            bson_type="date (UTC)",
            serialization_method="datetime(..., tzinfo=UTC) (+ sub_ms_us field if microsecond % 1000 != 0)",
            precision_behavior="Exact to ms natively; sub-ms microseconds preserved losslessly via companion int",
            limitations="MySQL DATETIME carries no timezone; treated consistently as UTC",
        ),
        TypeMappingSpec(
            sql_type="timestamp",
            bson_type="date (UTC)",
            serialization_method="datetime(..., tzinfo=UTC) (+ sub_ms_us field if microsecond % 1000 != 0)",
            precision_behavior="Exact to ms natively; sub-ms preserved via companion int",
            limitations="ON UPDATE CURRENT_TIMESTAMP trigger semantics deferred to app layer (Phase 6)",
        ),
        TypeMappingSpec(sql_type="year", bson_type="int32", serialization_method="int(v)", precision_behavior="Exact 4-digit year"),
        TypeMappingSpec(sql_type="enum", bson_type="string", serialization_method="str(v)", precision_behavior="Exact enum label; $jsonSchema constraint deferred to Phase 6"),
        TypeMappingSpec(sql_type="set", bson_type="array[string]", serialization_method="sorted(v.split(',')) if v else []", precision_behavior="Exact sorted member list; NULL distinct from empty set"),
        TypeMappingSpec(
            sql_type="geometry",
            bson_type="object (WKB+SRID)",
            serialization_method="{'__sql_type__': 'geometry', 'srid': int, 'wkb': Binary(raw_wkb)}",
            precision_behavior="Lossless raw WKB byte & SRID preservation",
            limitations="Preserves bytes losslessly; does NOT claim MongoDB 2dsphere spatial-query equivalence (Phase 6/7)",
        ),
    ]


def sql_value_to_bson(val: Any, sql_data_type: str, *, srid: int = 0) -> Any:
    """Convert a single Python/PyMySQL column value into its canonical lossless BSON value."""
    if val is None:
        return None
    dtype = sql_data_type.lower().strip()

    if dtype in ("int", "smallint", "mediumint", "tinyint", "bigint", "year"):
        iv = int(val)
        return iv
    if dtype == "decimal":
        dec = val if isinstance(val, decimal.Decimal) else decimal.Decimal(str(val))
        if not dec.is_finite():
            raise ValueError(f"Non-finite DECIMAL value unsupported: {dec}")
        digits = len(dec.as_tuple().digits)
        if digits > DECIMAL128_MAX_DIGITS:
            raise ValueError(f"DECIMAL precision {digits} exceeds BSON Decimal128 limit ({DECIMAL128_MAX_DIGITS})")
        return Decimal128(dec)
    if dtype in ("float", "double"):
        return float(val)
    if dtype in ("varchar", "char", "text", "mediumtext", "longtext", "enum"):
        return str(val)
    if dtype == "set":
        if isinstance(val, (set, frozenset, list, tuple)):
            return sorted(str(x) for x in val)
        s = str(val)
        return sorted(s.split(",")) if s else []
    if dtype in ("blob", "tinyblob", "mediumblob", "longblob", "binary", "varbinary"):
        return Binary(bytes(val))
    if dtype == "bit":
        return Binary(bytes(val)) if isinstance(val, (bytes, bytearray)) else int(val)
    if dtype == "date":
        if isinstance(val, dt.datetime):
            d = val.date()
        elif isinstance(val, dt.date):
            d = val
        else:
            return {"__sql_date__": str(val)}
        return {"__sql_date__": d.isoformat()}
    if dtype in ("datetime", "timestamp"):
        if not isinstance(val, dt.datetime):
            return str(val)
        aware = val.replace(tzinfo=dt.UTC) if val.tzinfo is None else val.astimezone(dt.UTC)
        rem_us = aware.microsecond % 1000
        if rem_us != 0:
            # Preserve sub-millisecond precision losslessly alongside BSON UTC Date
            trunc = aware.replace(microsecond=(aware.microsecond // 1000) * 1000)
            return {"__sql_ts__": trunc, "sub_ms_us": rem_us}
        return aware
    if dtype == "geometry":
        raw_wkb = bytes(val) if isinstance(val, (bytes, bytearray, memoryview)) else str(val).encode("utf-8")
        return {"__sql_type__": "geometry", "srid": int(srid), "wkb": Binary(raw_wkb)}
    raise ValueError(f"Unsupported SQL data type for BSON mapping: '{sql_data_type}'")


def bson_value_to_logical_sql(val: Any, sql_data_type: str) -> Any:
    """Reversible projection from canonical BSON value back to comparable logical SQL value."""
    if val is None:
        return None
    dtype = sql_data_type.lower().strip()
    if dtype == "decimal":
        return val.to_decimal() if isinstance(val, Decimal128) else decimal.Decimal(str(val))
    if dtype == "date" and isinstance(val, dict) and "__sql_date__" in val:
        return dt.date.fromisoformat(val["__sql_date__"])
    if dtype in ("datetime", "timestamp") and isinstance(val, dict) and "__sql_ts__" in val:
        base: dt.datetime = val["__sql_ts__"]
        return base.replace(microsecond=base.microsecond + int(val["sub_ms_us"]))
    if dtype in ("datetime", "timestamp") and isinstance(val, dt.datetime):
        return val.replace(tzinfo=dt.UTC) if val.tzinfo is None else val.astimezone(dt.UTC)
    if dtype in ("blob", "tinyblob", "mediumblob", "longblob", "binary", "varbinary") and isinstance(val, (Binary, bytes)):
        return bytes(val)
    if dtype == "geometry" and isinstance(val, dict) and val.get("__sql_type__") == "geometry":
        return {"srid": int(val["srid"]), "wkb": bytes(val["wkb"])}
    if dtype == "set" and isinstance(val, list):
        return sorted(val)
    return val
