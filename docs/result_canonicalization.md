# Result Canonicalization & Numeric Precision Contract (Phase 7)

Implemented in [canonicalizer.py](../src/schema_mig/verification/canonicalizer.py) and exported to `artifacts/verification/result_canonicalization_contract.json` and `artifacts/verification/numeric_tolerance_policy.json`.

## Core Type & Semantic Mapping Rules

Every cell emitted by MySQL 8.4 (`PyMySQL`) and MongoDB 8.0 (`PyMongo`) is projected through `canonicalize_scalar()` and `canonicalize_row()` into collision-free `(tag, value)` pairs:

1. **NULL vs. Missing vs. Empty Distinction (Strict):**
   - SQL `NULL` and BSON `null` → `("NULL", None)`
   - Missing BSON document attribute → `("MISSING", "__MISSING__")` (`!= NULL`)
   - Empty array `[]` → `("LIST", ())` (`!= NULL` and `!= ""`)
   - Empty string `""` → `("STR", "")` (`!= NULL` and `!= 0`)
   - Numeric zero `0` / `0.00` → `("INT", 0)` / `("DEC", "0")` (`!= NULL` and `!= False`)
   - `TINYINT(1)` / boolean flag compatibility checks `bool` before `int`, mapping to `("INT", int(val))` only when `expected_type` is `"int"` or `"tinyint_bool_as_int"`.

2. **Numeric Exactness & Strict Float-Tolerance Isolation:**
   - **Exact Integers (`INT`, `BIGINT`, `SMALLINT`):** Compared as arbitrary-precision Python `int` (`("INT", int)`).
   - **Exact Fixed-Point Decimals (`DECIMAL(p, s)` / `Decimal128`):** Normalized without trailing zeros via `_norm_decimal_str()` (`("DEC", str)`). Zero floating-point conversion is permitted (`allow_float_tol=False`), catching even `0.0001` differences. Note: MySQL `SUM(INT)` returns `DECIMAL`, which is explicitly typed `"decimal"` in [query_registry.py](../src/schema_mig/verification/query_registry.py).
   - **IEEE-754 Double Expressions (`FLOAT` / `DOUBLE`):** Applied strictly to templates classified with floating-point arithmetic (`NW_R10`, `NW_R13` using `float` discount math) with policy `abs_tol = 1e-12`, `rel_tol = 1e-9` (from [verification.yaml](../configs/verification.yaml)).

3. **Temporal Normalization (UTC Microsecond Precision):**
   - Pure calendar dates (`DATE`) map to `("DATE", "YYYY-MM-DD")`.
   - `DATETIME` and `TIMESTAMP` values are UTC-normalized and formatted at microsecond granularity (`%Y-%m-%dT%H:%M:%S.%fZ`), catching sub-millisecond drift cleanly.

4. **Strings, Collations & Whitespace Preservation:**
   - `canonicalize_scalar()` preserves exact Unicode code points, letter case, and trailing/leading whitespace (no global lowercasing or `.strip()`).
   - MySQL uses `utf8mb4_0900_ai_ci` (accent/case-insensitive), whereas MongoDB defaults to binary codepoint collation. Templates requiring MySQL collation ordering (`NW_R04`) use explicit MongoDB `collation={"locale": "en", "strength": 1}`, while `SUP_NW_COLLATION` intentionally probes binary default divergence.

5. **Binary & Spatial (`GEOMETRY`) Values:**
   - `BLOB` / `VARBINARY` / `Binary` map to `("BYTES", "<len>:<sha256>")`.
   - Spatial `sakila.address.location` maps to `("GEOMETRY", (srid, "<len>:<wkb_sha256>"))` for lossless representation parity (2dsphere spatial operators remain out of scope).
