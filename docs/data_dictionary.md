# Data Dictionary — Workload-Driven Embed/Reference Schema Design

Authoritative summary of the four validated **MySQL 8.4.13 LTS** canonical dataset snapshots loaded under `<REPO_ROOT>/runtime\data\mysql\`. Machine-readable details live in `artifacts/datasets/catalogs/*.json`, `table_profiles.csv`, `relationship_profiles.json`, and `schema_graphs/*.mmd`.

> **Note on Windows MySQL 8.4 identifiers:** Under Windows `lower_case_table_names=1`, table names are stored lowercase in `INFORMATION_SCHEMA` (e.g., `order details`, `employees`). All column names preserve original casing.

---

## 1. Sakila (`sakila`)
- **Source:** Official MySQL Sakila sample DB (`https://downloads.mysql.com/docs/sakila-db.zip`, `729,654` B, SHA-256 `1374949903c68593e809f369b2de754644f9fd53f8cc13006fe47007c5142821`, BSD-3-Clause).
- **Scale:** `16` base tables, `7` views, `22` declared FKs, `47,268` exact rows, `24.20 MB` on disk.
- **Composite PK / M:N junctions:** `film_actor (actor_id, film_id)`, `film_category (film_id, category_id)`.
- **Cycles:** `staff ↔ store` (`fk_staff_store` + `fk_store_staff`).
- **Special columns requiring deliberate MongoDB 8 handling:**
  - `address.location`: `GEOMETRY SRID 0` (`SPATIAL` index) — requires GeoJSON/WKB mapping decision.
  - `film.rating`: `ENUM('G','PG','PG-13','R','NC-17')`; `film.special_features`: `SET(...)`; `film.release_year`: `YEAR`.
  - `film.rental_rate` (`DECIMAL(4,2)`), `film.replacement_cost` (`DECIMAL(5,2)`), `payment.amount` (`DECIMAL(5,2)`).
  - `staff.picture`: `BLOB` (max logical row payload `36,461` B).
  - `*.last_update`: `TIMESTAMP` with `DEFAULT_GENERATED on update CURRENT_TIMESTAMP` (correctly classified as `AUTO_UPDATED_TIMESTAMP`, not a computed `GENERATED` column).
- **Triggers & routines verified via controlled read-only admin `INFORMATION_SCHEMA` inspection** *(invisible as `0` to the `SELECT, SHOW VIEW`-only `catalog_ro` account — see `artifacts/datasets/metadata_visibility_report.json`)*:
  - **`6` triggers:** `customer_create_date` (`BEFORE INSERT ON customer`), `del_film` (`AFTER DELETE ON film`), `ins_film` (`AFTER INSERT ON film`), `payment_date` (`BEFORE INSERT ON payment`), `rental_date` (`BEFORE INSERT ON rental`), `upd_film` (`AFTER UPDATE ON film`).
  - **`6` stored routines:** `film_in_stock`, `film_not_in_stock`, `get_customer_balance`, `inventory_held_by_customer`, `inventory_in_stock`, `rewards_report`.
- **Key anomaly preserved:** `film.original_language_id` is `NULL` for all `1,000` rows (`1,000` nullable refs, `6` zero-child `language` parents).

## 2. Northwind (`northwind`)
- **Source:** Official Microsoft `sql-server-samples` (`instnwnd.sql` at commit `7f0630c531f83af7b78e371e55401c71b2c0de9c`, `1,049,720` B, SHA-256 `3cc62b3fca6d244a47dbde698b809331e4f85988a0685b2b370717d431e94871`, MIT License).
- **Derived MySQL 8.4 SQL:** `data/processed/northwind_mysql84.sql` (deterministic conversion; raw `instnwnd.sql` unmodified).
- **Scale:** `13` base tables, `0` views (T-SQL views/procs omitted), `13` declared FKs, `3,308` exact rows, `2.45 MB` on disk.
- **Composite PK / M:N junctions:** `order details (OrderID, ProductID)`, `employeeterritories (EmployeeID, TerritoryID)`, `customercustomerdemo (CustomerID, CustomerTypeID)`.
- **Self-reference / cycle:** `employees.ReportsTo → employees.EmployeeID` (`1` NULL ref for top manager; max fan-out `5`).
- **Empty schema tables preserved:** `customerdemographics` (`0` rows), `customercustomerdemo` (`0` rows).
- **Special columns:** `categories.Picture` (`LONGBLOB`, avg `10,789.62` B/row), `employees.Photo` (`LONGBLOB`, avg `22,051.11` B/row), `DECIMAL(19,4)` money columns (`UnitPrice`, `Freight`), `DOUBLE` (`order details.Discount`), `TINYINT(1)` (`Discontinued`).

## 3. TPC-H Derived — `tpch_sf001` & `tpch_sf01`
- **Specification:** [https://www.tpc.org/tpch/](https://www.tpc.org/tpch/). **Non-official scaled-down research datasets** (not TPC-certified benchmark metrics).
- **Offline generator:** Isolated `runtime\tpch_gen_venv` running `duckdb==2.0.1` (`tpch v2.0.1 core`). DuckDB is never used as a query engine or result oracle.
- **Scale:**
  - `tpch_sf001` (`SF=0.01`, dev): `8` tables, `8` declared FKs, `86,805` exact rows, `43.23 MB` on disk.
  - `tpch_sf01` (`SF=0.1`, primary): `8` tables, `8` declared FKs, `866,602` exact rows, `225.53 MB` on disk.
- **Composite PKs & composite FK:** `partsupp (ps_partkey, ps_suppkey)`, `lineitem (l_orderkey, l_linenumber)`, composite FK `lineitem (l_partkey, l_suppkey) → partsupp (ps_partkey, ps_suppkey)`.
- **Cycles / self-refs:** None (`0` cycles — strict DAG).
- **Special columns:** Exact `DECIMAL(15,2)` financial/quantity fields, `DATE` fields (`o_orderdate`, `l_shipdate`, `l_commitdate`, `l_receiptdate`), fixed-width `CHAR` columns.
- **Skew highlight (`tpch_sf01`):** `orders → customer` has `5,000` zero-child customers (`mean=10.0`, `nonzero_mean=15.0`, `p95=25.0`, `p99=29.0`, `max=36`); `lineitem → orders` has `0` zero-child orders (`mean=4.0038`, `max=7`); `customer → nation` reaches `max=633` (`avg=155.99` B/child row).

## 4. Restoring Canonical Snapshots
Raw archives/CSVs under `data/raw/` are immutable. To restore cleanly into MySQL 8.4:
```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File <REPO_ROOT>/scripts\environment\start-mysql.ps1
<REPO_ROOT>/.venv\Scripts\python.exe <REPO_ROOT>/scripts\datasets\load_datasets.py --force-reload
<REPO_ROOT>/.venv\Scripts\python.exe <REPO_ROOT>/scripts\datasets\validate_datasets.py
powershell -NoProfile -ExecutionPolicy Bypass -File <REPO_ROOT>/scripts\environment\stop-mysql.ps1
```
