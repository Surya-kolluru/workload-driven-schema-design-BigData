"""Authoritative manually reviewed SQL workload template library.

- Sakila: 24 templates (16 SELECT, 8 DML), covering 22/22 (100%) declared FKs.
- Northwind: 22 templates (14 SELECT, 8 DML), covering 11/13 (84.6%) declared FKs
  (the 2 omitted FKs belong to empty tables `customercustomerdemo` and `customerdemographics`).
- TPC-H-derived: 22 templates (14 SELECT, 8 synthetic DML), covering 8/8 (100%) declared FKs.
  Synthetic write operations are explicitly labeled `is_synthetic_write=True` and are NOT
  official TPC-H benchmark queries.

Note: NO template uses schema-qualified table names so queries strictly target whichever
connection database is active (`catalog_ro` on canonical DBs for read-only workloads,
`workload_rw` on `*_exp` experimental copies for read/write workloads).
"""
from __future__ import annotations

from pathlib import Path

from schema_mig.workloads.models import ExpectedRelationship, SqlTemplate

_OLTP_ALL = ["read_heavy", "balanced", "write_heavy"]
_READ_ALL = ["read_heavy", "balanced", "write_heavy", "analytical"]


def _rel(parent: str, child: str, fk: list[str], ref: list[str], role: str = "read_join") -> ExpectedRelationship:
    return ExpectedRelationship(
        parent_table=parent,
        child_table=child,
        fk_columns=fk,
        referenced_columns=ref,
        join_role=role,  # type: ignore[arg-type]
    )


def build_sakila_templates() -> list[SqlTemplate]:
    fam = "sakila"
    return [
        SqlTemplate(
            template_id="SAK_R01",
            dataset_family=fam,
            purpose="Customer point lookup by primary key",
            sql_file="queries/sql/sakila/SAK_R01.sql",
            sql_template="SELECT customer_id, first_name, last_name, email, active, store_id, address_id FROM customer WHERE customer_id = {customer_id}",
            operation_type="SELECT",
            expected_tables=["customer"],
            param_policy="existing customer_id sampled uniformly",
            transaction_semantics="single-row point read",
            workload_classes=_OLTP_ALL,
            selectivity_class="point",
            verification_expectation="Returns 1 row for valid customer_id",
            weight=1.4,
        ),
        SqlTemplate(
            template_id="SAK_R02",
            dataset_family=fam,
            purpose="Customer rental history joined with inventory and film",
            sql_file="queries/sql/sakila/SAK_R02.sql",
            sql_template=(
                "SELECT c.customer_id, c.last_name, r.rental_id, r.rental_date, r.return_date, f.title "
                "FROM customer c "
                "JOIN rental r ON c.customer_id = r.customer_id "
                "JOIN inventory i ON r.inventory_id = i.inventory_id "
                "JOIN film f ON i.film_id = f.film_id "
                "WHERE c.customer_id = {customer_id} "
                "ORDER BY r.rental_date DESC LIMIT 20"
            ),
            operation_type="SELECT",
            expected_tables=["customer", "rental", "inventory", "film"],
            expected_relationships=[
                _rel("customer", "rental", ["customer_id"], ["customer_id"]),
                _rel("inventory", "rental", ["inventory_id"], ["inventory_id"]),
                _rel("film", "inventory", ["film_id"], ["film_id"]),
            ],
            param_policy="existing customer_id sampled uniformly",
            transaction_semantics="read-only multi-table join",
            workload_classes=_READ_ALL,
            selectivity_class="selective",
            verification_expectation="Returns up to 20 most recent rentals for customer",
            weight=1.5,
        ),
        SqlTemplate(
            template_id="SAK_R03",
            dataset_family=fam,
            purpose="Customer payment history and total spend",
            sql_file="queries/sql/sakila/SAK_R03.sql",
            sql_template=(
                "SELECT c.customer_id, c.email, p.payment_id, p.amount, p.payment_date "
                "FROM customer c "
                "JOIN payment p ON c.customer_id = p.customer_id "
                "WHERE c.customer_id = {customer_id} "
                "ORDER BY p.payment_date DESC LIMIT 25"
            ),
            operation_type="SELECT",
            expected_tables=["customer", "payment"],
            expected_relationships=[_rel("customer", "payment", ["customer_id"], ["customer_id"])],
            param_policy="existing customer_id sampled uniformly",
            transaction_semantics="read-only 1:N join",
            workload_classes=_READ_ALL,
            selectivity_class="selective",
            verification_expectation="Returns payment rows for customer",
            weight=1.4,
        ),
        SqlTemplate(
            template_id="SAK_R04",
            dataset_family=fam,
            purpose="Film details with primary language",
            sql_file="queries/sql/sakila/SAK_R04.sql",
            sql_template=(
                "SELECT f.film_id, f.title, f.rating, f.rental_rate, f.replacement_cost, l.name AS language_name "
                "FROM film f "
                "JOIN language l ON f.language_id = l.language_id "
                "WHERE f.film_id = {film_id}"
            ),
            operation_type="SELECT",
            expected_tables=["film", "language"],
            expected_relationships=[_rel("language", "film", ["language_id"], ["language_id"])],
            param_policy="existing film_id sampled uniformly",
            transaction_semantics="read-only lookup join",
            workload_classes=_OLTP_ALL,
            selectivity_class="point",
            verification_expectation="Returns 1 row with film language",
            weight=1.1,
        ),
        SqlTemplate(
            template_id="SAK_R05",
            dataset_family=fam,
            purpose="Film with nullable original language (LEFT JOIN)",
            sql_file="queries/sql/sakila/SAK_R05.sql",
            sql_template=(
                "SELECT f.film_id, f.title, ol.name AS original_language_name "
                "FROM film f "
                "LEFT JOIN language ol ON f.original_language_id = ol.language_id "
                "WHERE f.rating = {rating} "
                "ORDER BY f.film_id LIMIT 50"
            ),
            operation_type="SELECT",
            expected_tables=["film", "language"],
            expected_relationships=[_rel("language", "film", ["original_language_id"], ["language_id"])],
            param_policy="rating ENUM value sampled uniformly",
            transaction_semantics="read-only nullable FK left join",
            workload_classes=_READ_ALL,
            selectivity_class="moderate",
            verification_expectation="original_language_name is NULL in canonical Sakila",
            weight=0.8,
        ),
        SqlTemplate(
            template_id="SAK_R06",
            dataset_family=fam,
            purpose="Film and actor cast via M:N junction table",
            sql_file="queries/sql/sakila/SAK_R06.sql",
            sql_template=(
                "SELECT f.film_id, f.title, a.actor_id, a.first_name, a.last_name "
                "FROM film f "
                "JOIN film_actor fa ON f.film_id = fa.film_id "
                "JOIN actor a ON fa.actor_id = a.actor_id "
                "WHERE f.film_id = {film_id} "
                "ORDER BY a.last_name, a.first_name"
            ),
            operation_type="SELECT",
            expected_tables=["film", "film_actor", "actor"],
            expected_relationships=[
                _rel("film", "film_actor", ["film_id"], ["film_id"]),
                _rel("actor", "film_actor", ["actor_id"], ["actor_id"]),
            ],
            param_policy="existing film_id sampled uniformly",
            transaction_semantics="read-only M:N join",
            workload_classes=_READ_ALL,
            selectivity_class="selective",
            verification_expectation="Returns all actors for film (0..15)",
            weight=1.3,
        ),
        SqlTemplate(
            template_id="SAK_R07",
            dataset_family=fam,
            purpose="Film and category mapping via M:N junction table",
            sql_file="queries/sql/sakila/SAK_R07.sql",
            sql_template=(
                "SELECT c.name AS category_name, f.film_id, f.title, f.rental_rate "
                "FROM category c "
                "JOIN film_category fc ON c.category_id = fc.category_id "
                "JOIN film f ON fc.film_id = f.film_id "
                "WHERE c.category_id = {category_id} "
                "ORDER BY f.rental_rate DESC, f.title LIMIT 30"
            ),
            operation_type="SELECT",
            expected_tables=["category", "film_category", "film"],
            expected_relationships=[
                _rel("category", "film_category", ["category_id"], ["category_id"]),
                _rel("film", "film_category", ["film_id"], ["film_id"]),
            ],
            param_policy="existing category_id sampled uniformly",
            transaction_semantics="read-only M:N join",
            workload_classes=_READ_ALL,
            selectivity_class="moderate",
            verification_expectation="Returns films in category",
            weight=1.1,
        ),
        SqlTemplate(
            template_id="SAK_R08",
            dataset_family=fam,
            purpose="Inventory availability count for a film across stores",
            sql_file="queries/sql/sakila/SAK_R08.sql",
            sql_template=(
                "SELECT i.store_id, f.film_id, f.title, COUNT(i.inventory_id) AS copies "
                "FROM inventory i "
                "JOIN film f ON i.film_id = f.film_id "
                "JOIN store s ON i.store_id = s.store_id "
                "WHERE f.film_id = {film_id} "
                "GROUP BY i.store_id, f.film_id, f.title"
            ),
            operation_type="SELECT",
            expected_tables=["inventory", "film", "store"],
            expected_relationships=[
                _rel("film", "inventory", ["film_id"], ["film_id"]),
                _rel("store", "inventory", ["store_id"], ["store_id"]),
            ],
            param_policy="existing film_id sampled uniformly",
            transaction_semantics="read-only aggregation",
            workload_classes=_READ_ALL,
            selectivity_class="selective",
            verification_expectation="Returns inventory count per store",
            weight=1.2,
        ),
        SqlTemplate(
            template_id="SAK_R09",
            dataset_family=fam,
            purpose="Store manager profile with store and staff addresses",
            sql_file="queries/sql/sakila/SAK_R09.sql",
            sql_template=(
                "SELECT s.store_id, st.staff_id, st.last_name, sa.address AS store_addr, "
                "sta.address AS staff_addr, ci.city, co.country "
                "FROM store s "
                "JOIN staff st ON s.manager_staff_id = st.staff_id "
                "JOIN address sa ON s.address_id = sa.address_id "
                "JOIN address sta ON st.address_id = sta.address_id "
                "JOIN city ci ON sa.city_id = ci.city_id "
                "JOIN country co ON ci.country_id = co.country_id "
                "WHERE s.store_id = {store_id}"
            ),
            operation_type="SELECT",
            expected_tables=["store", "staff", "address", "city", "country"],
            expected_relationships=[
                _rel("staff", "store", ["manager_staff_id"], ["staff_id"]),
                _rel("address", "store", ["address_id"], ["address_id"]),
                _rel("address", "staff", ["address_id"], ["address_id"]),
                _rel("city", "address", ["city_id"], ["city_id"]),
                _rel("country", "city", ["country_id"], ["country_id"]),
            ],
            param_policy="store_id in {1, 2}",
            transaction_semantics="read-only hierarchy join",
            workload_classes=_OLTP_ALL,
            selectivity_class="point",
            verification_expectation="Returns store manager and geographic info",
            weight=0.7,
        ),
        SqlTemplate(
            template_id="SAK_R10",
            dataset_family=fam,
            purpose="Staff rental and payment volume aggregation (high fan-out)",
            sql_file="queries/sql/sakila/SAK_R10.sql",
            sql_template=(
                "SELECT st.staff_id, st.last_name, s.store_id, COUNT(p.payment_id) AS payment_cnt, SUM(p.amount) AS total_amount "
                "FROM staff st "
                "JOIN store s ON st.store_id = s.store_id "
                "JOIN payment p ON st.staff_id = p.staff_id "
                "WHERE st.staff_id = {staff_id} AND p.payment_date >= {start_date} "
                "GROUP BY st.staff_id, st.last_name, s.store_id"
            ),
            operation_type="SELECT",
            expected_tables=["staff", "store", "payment"],
            expected_relationships=[
                _rel("store", "staff", ["store_id"], ["store_id"]),
                _rel("staff", "payment", ["staff_id"], ["staff_id"]),
            ],
            param_policy="staff_id in {1, 2}, start_date from 2005-05 to 2005-08",
            transaction_semantics="read-only high fan-out aggregate",
            workload_classes=_READ_ALL,
            is_analytical=True,
            selectivity_class="broad",
            verification_expectation="Aggregates payments processed by staff member",
            weight=1.0,
        ),
        SqlTemplate(
            template_id="SAK_R11",
            dataset_family=fam,
            purpose="Rental joined to nullable payment and staff",
            sql_file="queries/sql/sakila/SAK_R11.sql",
            sql_template=(
                "SELECT r.rental_id, r.rental_date, r.staff_id, st.last_name AS staff_name, p.payment_id, p.amount "
                "FROM rental r "
                "JOIN staff st ON r.staff_id = st.staff_id "
                "LEFT JOIN payment p ON r.rental_id = p.rental_id "
                "WHERE r.rental_id = {rental_id}"
            ),
            operation_type="SELECT",
            expected_tables=["rental", "staff", "payment"],
            expected_relationships=[
                _rel("staff", "rental", ["staff_id"], ["staff_id"]),
                _rel("rental", "payment", ["rental_id"], ["rental_id"]),
            ],
            param_policy="existing rental_id sampled uniformly",
            transaction_semantics="read-only nullable 1:1/1:N join",
            workload_classes=_OLTP_ALL,
            selectivity_class="point",
            verification_expectation="Returns rental with optional matching payment",
            weight=1.2,
        ),
        SqlTemplate(
            template_id="SAK_R12",
            dataset_family=fam,
            purpose="Customer full address, city, country and store lookup",
            sql_file="queries/sql/sakila/SAK_R12.sql",
            sql_template=(
                "SELECT c.customer_id, c.first_name, c.last_name, s.store_id, a.address, a.district, ci.city, co.country "
                "FROM customer c "
                "JOIN store s ON c.store_id = s.store_id "
                "JOIN address a ON c.address_id = a.address_id "
                "JOIN city ci ON a.city_id = ci.city_id "
                "JOIN country co ON ci.country_id = co.country_id "
                "WHERE c.customer_id = {customer_id}"
            ),
            operation_type="SELECT",
            expected_tables=["customer", "store", "address", "city", "country"],
            expected_relationships=[
                _rel("store", "customer", ["store_id"], ["store_id"]),
                _rel("address", "customer", ["address_id"], ["address_id"]),
                _rel("city", "address", ["city_id"], ["city_id"]),
                _rel("country", "city", ["country_id"], ["country_id"]),
            ],
            param_policy="existing customer_id sampled uniformly",
            transaction_semantics="read-only dimension join",
            workload_classes=_OLTP_ALL,
            selectivity_class="point",
            verification_expectation="Returns 1 row with normalized customer address hierarchy",
            weight=1.1,
        ),
        SqlTemplate(
            template_id="SAK_R13",
            dataset_family=fam,
            purpose="Top-rented categories analytical revenue rollup",
            sql_file="queries/sql/sakila/SAK_R13.sql",
            sql_template=(
                "SELECT cat.name AS category_name, COUNT(r.rental_id) AS rental_cnt, SUM(p.amount) AS revenue "
                "FROM category cat "
                "JOIN film_category fc ON cat.category_id = fc.category_id "
                "JOIN film f ON fc.film_id = f.film_id "
                "JOIN inventory i ON f.film_id = i.film_id "
                "JOIN rental r ON i.inventory_id = r.inventory_id "
                "JOIN payment p ON r.rental_id = p.rental_id "
                "WHERE p.payment_date >= {start_date} "
                "GROUP BY cat.name "
                "ORDER BY revenue DESC LIMIT 10"
            ),
            operation_type="SELECT",
            expected_tables=["category", "film_category", "film", "inventory", "rental", "payment"],
            expected_relationships=[
                _rel("category", "film_category", ["category_id"], ["category_id"]),
                _rel("film", "film_category", ["film_id"], ["film_id"]),
                _rel("film", "inventory", ["film_id"], ["film_id"]),
                _rel("inventory", "rental", ["inventory_id"], ["inventory_id"]),
                _rel("rental", "payment", ["rental_id"], ["rental_id"]),
            ],
            param_policy="start_date sampled across 2005 rental months",
            transaction_semantics="read-only analytical star/snowflake join",
            workload_classes=["analytical", "read_heavy"],
            is_analytical=True,
            selectivity_class="broad",
            verification_expectation="Returns up to 10 categories ranked by revenue",
            weight=1.3,
        ),
        SqlTemplate(
            template_id="SAK_R14",
            dataset_family=fam,
            purpose="Unreturned rentals selective scan",
            sql_file="queries/sql/sakila/SAK_R14.sql",
            sql_template=(
                "SELECT r.rental_id, r.rental_date, c.customer_id, c.last_name, f.title "
                "FROM rental r "
                "JOIN customer c ON r.customer_id = c.customer_id "
                "JOIN inventory i ON r.inventory_id = i.inventory_id "
                "JOIN film f ON i.film_id = f.film_id "
                "WHERE r.return_date IS NULL "
                "ORDER BY r.rental_date ASC LIMIT 40"
            ),
            operation_type="SELECT",
            expected_tables=["rental", "customer", "inventory", "film"],
            expected_relationships=[
                _rel("customer", "rental", ["customer_id"], ["customer_id"]),
                _rel("inventory", "rental", ["inventory_id"], ["inventory_id"]),
                _rel("film", "inventory", ["film_id"], ["film_id"]),
            ],
            param_policy="fixed NULL return_date filter",
            transaction_semantics="read-only selective scan",
            workload_classes=_READ_ALL,
            is_analytical=True,
            selectivity_class="selective",
            verification_expectation="Returns currently unreturned rentals",
            weight=0.8,
        ),
        SqlTemplate(
            template_id="SAK_R15",
            dataset_family=fam,
            purpose="Store payment revenue in date window",
            sql_file="queries/sql/sakila/SAK_R15.sql",
            sql_template=(
                "SELECT s.store_id, COUNT(p.payment_id) AS tx_count, SUM(p.amount) AS total_revenue, AVG(p.amount) AS avg_payment "
                "FROM payment p "
                "JOIN staff st ON p.staff_id = st.staff_id "
                "JOIN store s ON st.store_id = s.store_id "
                "WHERE p.payment_date >= {start_date} AND p.payment_date < {end_date} "
                "GROUP BY s.store_id "
                "ORDER BY s.store_id"
            ),
            operation_type="SELECT",
            expected_tables=["payment", "staff", "store"],
            expected_relationships=[
                _rel("staff", "payment", ["staff_id"], ["staff_id"]),
                _rel("store", "staff", ["store_id"], ["store_id"]),
            ],
            param_policy="30-day window within 2005-05 to 2005-08",
            transaction_semantics="read-only analytical aggregation",
            workload_classes=["analytical", "read_heavy"],
            is_analytical=True,
            selectivity_class="broad",
            verification_expectation="Returns store revenue summary for window",
            weight=1.2,
        ),
        SqlTemplate(
            template_id="SAK_R16",
            dataset_family=fam,
            purpose="Actor filmography count and average rental rate",
            sql_file="queries/sql/sakila/SAK_R16.sql",
            sql_template=(
                "SELECT a.actor_id, a.first_name, a.last_name, COUNT(fa.film_id) AS film_cnt, AVG(f.rental_rate) AS avg_rate "
                "FROM actor a "
                "JOIN film_actor fa ON a.actor_id = fa.actor_id "
                "JOIN film f ON fa.film_id = f.film_id "
                "GROUP BY a.actor_id, a.first_name, a.last_name "
                "HAVING COUNT(fa.film_id) >= {min_films} "
                "ORDER BY film_cnt DESC, a.actor_id LIMIT 20"
            ),
            operation_type="SELECT",
            expected_tables=["actor", "film_actor", "film"],
            expected_relationships=[
                _rel("actor", "film_actor", ["actor_id"], ["actor_id"]),
                _rel("film", "film_actor", ["film_id"], ["film_id"]),
            ],
            param_policy="min_films in {20, 25, 30, 35}",
            transaction_semantics="read-only analytical group-by/having",
            workload_classes=["analytical", "read_heavy"],
            is_analytical=True,
            selectivity_class="broad",
            verification_expectation="Returns top actors meeting film count threshold",
            weight=1.1,
        ),
        # --- Sakila writes (experimental copy ONLY) ---
        SqlTemplate(
            template_id="SAK_W01",
            dataset_family=fam,
            purpose="Insert new synthetic rental record",
            sql_file="queries/sql/sakila/SAK_W01.sql",
            sql_template=(
                "INSERT INTO rental (rental_date, inventory_id, customer_id, return_date, staff_id) "
                "VALUES ({rental_date}, {inventory_id}, {customer_id}, NULL, {staff_id})"
            ),
            operation_type="INSERT",
            expected_tables=["rental"],
            expected_relationships=[
                _rel("inventory", "rental", ["inventory_id"], ["inventory_id"], "write_fk_check"),
                _rel("customer", "rental", ["customer_id"], ["customer_id"], "write_fk_check"),
                _rel("staff", "rental", ["staff_id"], ["staff_id"], "write_fk_check"),
            ],
            affected_tables=["rental"],
            affected_columns=["rental_date", "inventory_id", "customer_id", "return_date", "staff_id"],
            param_policy="valid existing inventory_id, customer_id, staff_id; unique synthetic rental_date",
            transaction_semantics="single-row insert on experimental copy (sakila_exp)",
            workload_classes=_OLTP_ALL,
            is_synthetic_write=True,
            selectivity_class="write_single",
            verification_expectation="Inserts 1 rental row; tracks new rental_id for follow-up updates/deletes",
            weight=1.2,
        ),
        SqlTemplate(
            template_id="SAK_W02",
            dataset_family=fam,
            purpose="Update rental return_date for a rental",
            sql_file="queries/sql/sakila/SAK_W02.sql",
            sql_template="UPDATE rental SET return_date = {return_date} WHERE rental_id = {rental_id}",
            operation_type="UPDATE",
            expected_tables=["rental"],
            affected_tables=["rental"],
            affected_columns=["return_date"],
            param_policy="tracked synthetic rental_id or existing unreturned rental_id",
            transaction_semantics="single-row PK update on experimental copy",
            workload_classes=_OLTP_ALL,
            is_synthetic_write=True,
            selectivity_class="write_single",
            verification_expectation="Updates return_date of 1 rental row",
            weight=1.2,
        ),
        SqlTemplate(
            template_id="SAK_W03",
            dataset_family=fam,
            purpose="Insert new synthetic payment record",
            sql_file="queries/sql/sakila/SAK_W03.sql",
            sql_template=(
                "INSERT INTO payment (customer_id, staff_id, rental_id, amount, payment_date) "
                "VALUES ({customer_id}, {staff_id}, {rental_id}, {amount}, {payment_date})"
            ),
            operation_type="INSERT",
            expected_tables=["payment"],
            expected_relationships=[
                _rel("customer", "payment", ["customer_id"], ["customer_id"], "write_fk_check"),
                _rel("staff", "payment", ["staff_id"], ["staff_id"], "write_fk_check"),
                _rel("rental", "payment", ["rental_id"], ["rental_id"], "write_fk_check"),
            ],
            affected_tables=["payment"],
            affected_columns=["customer_id", "staff_id", "rental_id", "amount", "payment_date"],
            param_policy="valid customer_id, staff_id, rental_id; DECIMAL amount in [0.99, 9.99]",
            transaction_semantics="single-row insert on experimental copy (sakila_exp)",
            workload_classes=_OLTP_ALL,
            is_synthetic_write=True,
            selectivity_class="write_single",
            verification_expectation="Inserts 1 payment row; tracks payment_id",
            weight=1.3,
        ),
        SqlTemplate(
            template_id="SAK_W04",
            dataset_family=fam,
            purpose="Update payment amount on existing/synthetic payment",
            sql_file="queries/sql/sakila/SAK_W04.sql",
            sql_template="UPDATE payment SET amount = {amount} WHERE payment_id = {payment_id}",
            operation_type="UPDATE",
            expected_tables=["payment"],
            affected_tables=["payment"],
            affected_columns=["amount"],
            param_policy="valid payment_id; DECIMAL amount in [0.99, 11.99]",
            transaction_semantics="single-row PK update on experimental copy",
            workload_classes=_OLTP_ALL,
            is_synthetic_write=True,
            selectivity_class="write_single",
            verification_expectation="Updates amount of 1 payment row",
            weight=1.0,
        ),
        SqlTemplate(
            template_id="SAK_W05",
            dataset_family=fam,
            purpose="Update film rental_rate (exercises upd_film trigger on film_text)",
            sql_file="queries/sql/sakila/SAK_W05.sql",
            sql_template="UPDATE film SET rental_rate = {rental_rate} WHERE film_id = {film_id}",
            operation_type="UPDATE",
            expected_tables=["film"],
            affected_tables=["film"],
            affected_columns=["rental_rate"],
            param_policy="existing film_id; rental_rate in {0.99, 2.99, 4.99}",
            transaction_semantics="single-row update invoking AFTER UPDATE trigger upd_film",
            workload_classes=_OLTP_ALL,
            is_synthetic_write=True,
            selectivity_class="write_single",
            verification_expectation="Updates film.rental_rate cleanly on sakila_exp",
            weight=0.9,
        ),
        SqlTemplate(
            template_id="SAK_W06",
            dataset_family=fam,
            purpose="Update customer email address",
            sql_file="queries/sql/sakila/SAK_W06.sql",
            sql_template="UPDATE customer SET email = {email} WHERE customer_id = {customer_id}",
            operation_type="UPDATE",
            expected_tables=["customer"],
            affected_tables=["customer"],
            affected_columns=["email"],
            param_policy="existing customer_id; deterministic synthetic email",
            transaction_semantics="single-row PK update on experimental copy",
            workload_classes=_OLTP_ALL,
            is_synthetic_write=True,
            selectivity_class="write_single",
            verification_expectation="Updates email on 1 customer row",
            weight=0.9,
        ),
        SqlTemplate(
            template_id="SAK_W07",
            dataset_family=fam,
            purpose="Delete synthetic payment record by payment_id",
            sql_file="queries/sql/sakila/SAK_W07.sql",
            sql_template="DELETE FROM payment WHERE payment_id = {payment_id}",
            operation_type="DELETE",
            expected_tables=["payment"],
            affected_tables=["payment"],
            affected_columns=["payment_id"],
            param_policy="previously inserted synthetic payment_id (from SAK_W03)",
            transaction_semantics="single-row PK delete on experimental copy",
            workload_classes=_OLTP_ALL,
            is_synthetic_write=True,
            selectivity_class="write_single",
            verification_expectation="Deletes at most 1 synthetic payment row",
            weight=0.7,
        ),
        SqlTemplate(
            template_id="SAK_W08",
            dataset_family=fam,
            purpose="Delete synthetic rental record without child payments",
            sql_file="queries/sql/sakila/SAK_W08.sql",
            sql_template="DELETE FROM rental WHERE rental_id = {rental_id}",
            operation_type="DELETE",
            expected_tables=["rental"],
            affected_tables=["rental"],
            affected_columns=["rental_id"],
            param_policy="previously inserted synthetic rental_id without child payment",
            transaction_semantics="single-row PK delete on experimental copy",
            workload_classes=_OLTP_ALL,
            is_synthetic_write=True,
            selectivity_class="write_single",
            verification_expectation="Deletes at most 1 synthetic rental row",
            weight=0.6,
        ),
    ]


def build_northwind_templates() -> list[SqlTemplate]:
    fam = "northwind"
    return [
        SqlTemplate(
            template_id="NW_R01",
            dataset_family=fam,
            purpose="Customer point lookup by CustomerID",
            sql_file="queries/sql/northwind/NW_R01.sql",
            sql_template="SELECT CustomerID, CompanyName, ContactName, City, Country FROM customers WHERE CustomerID = {customer_id}",
            operation_type="SELECT",
            expected_tables=["customers"],
            param_policy="existing CustomerID sampled uniformly",
            transaction_semantics="single-row point read",
            workload_classes=_OLTP_ALL,
            selectivity_class="point",
            verification_expectation="Returns 1 row for valid CustomerID",
            weight=1.3,
        ),
        SqlTemplate(
            template_id="NW_R02",
            dataset_family=fam,
            purpose="Customer order history",
            sql_file="queries/sql/northwind/NW_R02.sql",
            sql_template=(
                "SELECT c.CustomerID, c.CompanyName, o.OrderID, o.OrderDate, o.ShippedDate, o.Freight "
                "FROM customers c "
                "JOIN orders o ON c.CustomerID = o.CustomerID "
                "WHERE c.CustomerID = {customer_id} "
                "ORDER BY o.OrderDate DESC LIMIT 20"
            ),
            operation_type="SELECT",
            expected_tables=["customers", "orders"],
            expected_relationships=[_rel("customers", "orders", ["CustomerID"], ["CustomerID"])],
            param_policy="existing CustomerID sampled uniformly",
            transaction_semantics="read-only 1:N join",
            workload_classes=_READ_ALL,
            selectivity_class="selective",
            verification_expectation="Returns orders placed by customer",
            weight=1.5,
        ),
        SqlTemplate(
            template_id="NW_R03",
            dataset_family=fam,
            purpose="Order details joined with orders and products",
            sql_file="queries/sql/northwind/NW_R03.sql",
            sql_template=(
                "SELECT o.OrderID, o.OrderDate, od.ProductID, p.ProductName, od.UnitPrice, od.Quantity, od.Discount "
                "FROM orders o "
                "JOIN `order details` od ON o.OrderID = od.OrderID "
                "JOIN products p ON od.ProductID = p.ProductID "
                "WHERE o.OrderID = {order_id} "
                "ORDER BY od.ProductID"
            ),
            operation_type="SELECT",
            expected_tables=["orders", "order details", "products"],
            expected_relationships=[
                _rel("orders", "order details", ["OrderID"], ["OrderID"]),
                _rel("products", "order details", ["ProductID"], ["ProductID"]),
            ],
            param_policy="existing OrderID sampled uniformly",
            transaction_semantics="read-only order-header/line-item join",
            workload_classes=_READ_ALL,
            selectivity_class="selective",
            verification_expectation="Returns line items with historical UnitPrice",
            weight=1.6,
        ),
        SqlTemplate(
            template_id="NW_R04",
            dataset_family=fam,
            purpose="Products with category and supplier",
            sql_file="queries/sql/northwind/NW_R04.sql",
            sql_template=(
                "SELECT p.ProductID, p.ProductName, p.UnitPrice, p.UnitsInStock, c.CategoryName, s.CompanyName AS SupplierName "
                "FROM products p "
                "JOIN categories c ON p.CategoryID = c.CategoryID "
                "JOIN suppliers s ON p.SupplierID = s.SupplierID "
                "WHERE c.CategoryID = {category_id} "
                "ORDER BY p.ProductName"
            ),
            operation_type="SELECT",
            expected_tables=["products", "categories", "suppliers"],
            expected_relationships=[
                _rel("categories", "products", ["CategoryID"], ["CategoryID"]),
                _rel("suppliers", "products", ["SupplierID"], ["SupplierID"]),
            ],
            param_policy="existing CategoryID in [1..8]",
            transaction_semantics="read-only catalog join",
            workload_classes=_READ_ALL,
            selectivity_class="moderate",
            verification_expectation="Returns products in category with supplier info",
            weight=1.2,
        ),
        SqlTemplate(
            template_id="NW_R05",
            dataset_family=fam,
            purpose="Employee order fulfillment count and freight total",
            sql_file="queries/sql/northwind/NW_R05.sql",
            sql_template=(
                "SELECT e.EmployeeID, e.LastName, e.Title, COUNT(o.OrderID) AS order_cnt, SUM(o.Freight) AS total_freight "
                "FROM employees e "
                "JOIN orders o ON e.EmployeeID = o.EmployeeID "
                "WHERE e.EmployeeID = {employee_id} "
                "GROUP BY e.EmployeeID, e.LastName, e.Title"
            ),
            operation_type="SELECT",
            expected_tables=["employees", "orders"],
            expected_relationships=[_rel("employees", "orders", ["EmployeeID"], ["EmployeeID"])],
            param_policy="existing EmployeeID in [1..9]",
            transaction_semantics="read-only aggregation",
            workload_classes=_READ_ALL,
            is_analytical=True,
            selectivity_class="moderate",
            verification_expectation="Returns employee order summary",
            weight=1.1,
        ),
        SqlTemplate(
            template_id="NW_R06",
            dataset_family=fam,
            purpose="Employee self-referencing reporting hierarchy",
            sql_file="queries/sql/northwind/NW_R06.sql",
            sql_template=(
                "SELECT e.EmployeeID, e.LastName AS employee_name, e.ReportsTo, m.LastName AS manager_name "
                "FROM employees e "
                "LEFT JOIN employees m ON e.ReportsTo = m.EmployeeID "
                "ORDER BY e.EmployeeID"
            ),
            operation_type="SELECT",
            expected_tables=["employees"],
            expected_relationships=[_rel("employees", "employees", ["ReportsTo"], ["EmployeeID"], "self_join")],
            param_policy="parameterless full org hierarchy read",
            transaction_semantics="read-only self-join (cycle relationship)",
            workload_classes=_READ_ALL,
            selectivity_class="broad",
            verification_expectation="Returns 9 employees with NULL manager for root employee",
            weight=1.0,
        ),
        SqlTemplate(
            template_id="NW_R07",
            dataset_family=fam,
            purpose="Employee assigned territories and regions",
            sql_file="queries/sql/northwind/NW_R07.sql",
            sql_template=(
                "SELECT e.EmployeeID, e.LastName, t.TerritoryID, t.TerritoryDescription, r.RegionDescription "
                "FROM employees e "
                "JOIN employeeterritories et ON e.EmployeeID = et.EmployeeID "
                "JOIN territories t ON et.TerritoryID = t.TerritoryID "
                "JOIN region r ON t.RegionID = r.RegionID "
                "WHERE e.EmployeeID = {employee_id} "
                "ORDER BY t.TerritoryID"
            ),
            operation_type="SELECT",
            expected_tables=["employees", "employeeterritories", "territories", "region"],
            expected_relationships=[
                _rel("employees", "employeeterritories", ["EmployeeID"], ["EmployeeID"]),
                _rel("territories", "employeeterritories", ["TerritoryID"], ["TerritoryID"]),
                _rel("region", "territories", ["RegionID"], ["RegionID"]),
            ],
            param_policy="existing EmployeeID in [1..9]",
            transaction_semantics="read-only M:N + lookup join",
            workload_classes=_READ_ALL,
            selectivity_class="selective",
            verification_expectation="Returns territories and regions for employee",
            weight=1.0,
        ),
        SqlTemplate(
            template_id="NW_R08",
            dataset_family=fam,
            purpose="Orders shipped by shipper with freight aggregation",
            sql_file="queries/sql/northwind/NW_R08.sql",
            sql_template=(
                "SELECT s.ShipperID, s.CompanyName, COUNT(o.OrderID) AS shipped_orders, AVG(o.Freight) AS avg_freight "
                "FROM shippers s "
                "JOIN orders o ON s.ShipperID = o.ShipVia "
                "WHERE s.ShipperID = {shipper_id} "
                "GROUP BY s.ShipperID, s.CompanyName"
            ),
            operation_type="SELECT",
            expected_tables=["shippers", "orders"],
            expected_relationships=[_rel("shippers", "orders", ["ShipVia"], ["ShipperID"])],
            param_policy="existing ShipperID in {1, 2, 3}",
            transaction_semantics="read-only aggregation",
            workload_classes=_READ_ALL,
            is_analytical=True,
            selectivity_class="broad",
            verification_expectation="Returns order count and mean freight per shipper",
            weight=0.9,
        ),
        SqlTemplate(
            template_id="NW_R09",
            dataset_family=fam,
            purpose="Historical order line price vs current product price",
            sql_file="queries/sql/northwind/NW_R09.sql",
            sql_template=(
                "SELECT od.OrderID, od.ProductID, p.ProductName, od.UnitPrice AS historical_price, p.UnitPrice AS current_price "
                "FROM `order details` od "
                "JOIN products p ON od.ProductID = p.ProductID "
                "WHERE od.UnitPrice <> p.UnitPrice AND p.ProductID = {product_id} "
                "ORDER BY od.OrderID LIMIT 25"
            ),
            operation_type="SELECT",
            expected_tables=["order details", "products"],
            expected_relationships=[_rel("products", "order details", ["ProductID"], ["ProductID"])],
            param_policy="existing ProductID sampled uniformly",
            transaction_semantics="read-only price-history drift query",
            workload_classes=_READ_ALL,
            selectivity_class="selective",
            verification_expectation="Returns order lines whose historical price differs from current product price",
            weight=1.0,
        ),
        SqlTemplate(
            template_id="NW_R10",
            dataset_family=fam,
            purpose="Sales revenue aggregated by category",
            sql_file="queries/sql/northwind/NW_R10.sql",
            sql_template=(
                "SELECT c.CategoryID, c.CategoryName, SUM(od.UnitPrice * od.Quantity * (1 - od.Discount)) AS net_sales, COUNT(DISTINCT o.OrderID) AS order_cnt "
                "FROM categories c "
                "JOIN products p ON c.CategoryID = p.CategoryID "
                "JOIN `order details` od ON p.ProductID = od.ProductID "
                "JOIN orders o ON od.OrderID = o.OrderID "
                "WHERE o.OrderDate >= {start_date} "
                "GROUP BY c.CategoryID, c.CategoryName "
                "ORDER BY net_sales DESC"
            ),
            operation_type="SELECT",
            expected_tables=["categories", "products", "order details", "orders"],
            expected_relationships=[
                _rel("categories", "products", ["CategoryID"], ["CategoryID"]),
                _rel("products", "order details", ["ProductID"], ["ProductID"]),
                _rel("orders", "order details", ["OrderID"], ["OrderID"]),
            ],
            param_policy="start_date across 1996-07 to 1998-04",
            transaction_semantics="read-only analytical rollup",
            workload_classes=["analytical", "read_heavy"],
            is_analytical=True,
            selectivity_class="broad",
            verification_expectation="Returns net sales by category",
            weight=1.4,
        ),
        SqlTemplate(
            template_id="NW_R11",
            dataset_family=fam,
            purpose="Supplier product count and order-detail quantity sold",
            sql_file="queries/sql/northwind/NW_R11.sql",
            sql_template=(
                "SELECT s.SupplierID, s.CompanyName, s.Country, SUM(od.Quantity) AS units_sold "
                "FROM suppliers s "
                "JOIN products p ON s.SupplierID = p.SupplierID "
                "JOIN `order details` od ON p.ProductID = od.ProductID "
                "GROUP BY s.SupplierID, s.CompanyName, s.Country "
                "ORDER BY units_sold DESC LIMIT 15"
            ),
            operation_type="SELECT",
            expected_tables=["suppliers", "products", "order details"],
            expected_relationships=[
                _rel("suppliers", "products", ["SupplierID"], ["SupplierID"]),
                _rel("products", "order details", ["ProductID"], ["ProductID"]),
            ],
            param_policy="parameterless supplier sales rollup",
            transaction_semantics="read-only analytical join",
            workload_classes=["analytical", "read_heavy"],
            is_analytical=True,
            selectivity_class="broad",
            verification_expectation="Returns top 15 suppliers by units sold",
            weight=1.2,
        ),
        SqlTemplate(
            template_id="NW_R12",
            dataset_family=fam,
            purpose="Unshipped orders selective scan with customer and employee",
            sql_file="queries/sql/northwind/NW_R12.sql",
            sql_template=(
                "SELECT o.OrderID, o.OrderDate, c.CompanyName, e.LastName AS employee_name "
                "FROM orders o "
                "JOIN customers c ON o.CustomerID = c.CustomerID "
                "JOIN employees e ON o.EmployeeID = e.EmployeeID "
                "WHERE o.ShippedDate IS NULL "
                "ORDER BY o.OrderDate ASC"
            ),
            operation_type="SELECT",
            expected_tables=["orders", "customers", "employees"],
            expected_relationships=[
                _rel("customers", "orders", ["CustomerID"], ["CustomerID"]),
                _rel("employees", "orders", ["EmployeeID"], ["EmployeeID"]),
            ],
            param_policy="fixed ShippedDate IS NULL filter",
            transaction_semantics="read-only selective scan",
            workload_classes=_READ_ALL,
            is_analytical=True,
            selectivity_class="selective",
            verification_expectation="Returns orders not yet shipped",
            weight=0.9,
        ),
        SqlTemplate(
            template_id="NW_R13",
            dataset_family=fam,
            purpose="Top customers by total order revenue",
            sql_file="queries/sql/northwind/NW_R13.sql",
            sql_template=(
                "SELECT c.CustomerID, c.CompanyName, c.Country, SUM(od.UnitPrice * od.Quantity * (1 - od.Discount)) AS total_spend "
                "FROM customers c "
                "JOIN orders o ON c.CustomerID = o.CustomerID "
                "JOIN `order details` od ON o.OrderID = od.OrderID "
                "WHERE c.Country = {country} "
                "GROUP BY c.CustomerID, c.CompanyName, c.Country "
                "ORDER BY total_spend DESC LIMIT 10"
            ),
            operation_type="SELECT",
            expected_tables=["customers", "orders", "order details"],
            expected_relationships=[
                _rel("customers", "orders", ["CustomerID"], ["CustomerID"]),
                _rel("orders", "order details", ["OrderID"], ["OrderID"]),
            ],
            param_policy="country sampled from customers.Country",
            transaction_semantics="read-only analytical join",
            workload_classes=["analytical", "read_heavy"],
            is_analytical=True,
            selectivity_class="moderate",
            verification_expectation="Returns customers in country ranked by spend",
            weight=1.3,
        ),
        SqlTemplate(
            template_id="NW_R14",
            dataset_family=fam,
            purpose="Composite primary-key point lookup on order details",
            sql_file="queries/sql/northwind/NW_R14.sql",
            sql_template=(
                "SELECT OrderID, ProductID, UnitPrice, Quantity, Discount "
                "FROM `order details` "
                "WHERE OrderID = {order_id} AND ProductID = {product_id}"
            ),
            operation_type="SELECT",
            expected_tables=["order details"],
            param_policy="existing (OrderID, ProductID) composite key pair",
            transaction_semantics="single-row composite PK lookup",
            workload_classes=_OLTP_ALL,
            selectivity_class="point",
            verification_expectation="Returns exactly 1 row for existing composite PK",
            weight=1.3,
        ),
        # --- Northwind writes (experimental copy ONLY) ---
        SqlTemplate(
            template_id="NW_W01",
            dataset_family=fam,
            purpose="Insert new synthetic order",
            sql_file="queries/sql/northwind/NW_W01.sql",
            sql_template=(
                "INSERT INTO orders (CustomerID, EmployeeID, OrderDate, ShipVia, Freight, ShipCountry) "
                "VALUES ({customer_id}, {employee_id}, {order_date}, {shipper_id}, {freight}, {ship_country})"
            ),
            operation_type="INSERT",
            expected_tables=["orders"],
            expected_relationships=[
                _rel("customers", "orders", ["CustomerID"], ["CustomerID"], "write_fk_check"),
                _rel("employees", "orders", ["EmployeeID"], ["EmployeeID"], "write_fk_check"),
                _rel("shippers", "orders", ["ShipVia"], ["ShipperID"], "write_fk_check"),
            ],
            affected_tables=["orders"],
            affected_columns=["CustomerID", "EmployeeID", "OrderDate", "ShipVia", "Freight", "ShipCountry"],
            param_policy="valid CustomerID, EmployeeID, ShipperID; synthetic OrderDate/Freight",
            transaction_semantics="single-row insert on experimental copy (northwind_exp)",
            workload_classes=_OLTP_ALL,
            is_synthetic_write=True,
            selectivity_class="write_single",
            verification_expectation="Inserts 1 order row; tracks new OrderID",
            weight=1.2,
        ),
        SqlTemplate(
            template_id="NW_W02",
            dataset_family=fam,
            purpose="Insert new synthetic order detail line (composite PK)",
            sql_file="queries/sql/northwind/NW_W02.sql",
            sql_template=(
                "INSERT INTO `order details` (OrderID, ProductID, UnitPrice, Quantity, Discount) "
                "VALUES ({order_id}, {product_id}, {unit_price}, {quantity}, {discount})"
            ),
            operation_type="INSERT",
            expected_tables=["order details"],
            expected_relationships=[
                _rel("orders", "order details", ["OrderID"], ["OrderID"], "write_fk_check"),
                _rel("products", "order details", ["ProductID"], ["ProductID"], "write_fk_check"),
            ],
            affected_tables=["order details"],
            affected_columns=["OrderID", "ProductID", "UnitPrice", "Quantity", "Discount"],
            param_policy="tracked synthetic OrderID + unused ProductID for that order",
            transaction_semantics="single-row composite-PK insert on northwind_exp",
            workload_classes=_OLTP_ALL,
            is_synthetic_write=True,
            selectivity_class="write_single",
            verification_expectation="Inserts 1 line item row preserving historical UnitPrice",
            weight=1.3,
        ),
        SqlTemplate(
            template_id="NW_W03",
            dataset_family=fam,
            purpose="Update order ShippedDate and Freight",
            sql_file="queries/sql/northwind/NW_W03.sql",
            sql_template="UPDATE orders SET ShippedDate = {shipped_date}, Freight = {freight} WHERE OrderID = {order_id}",
            operation_type="UPDATE",
            expected_tables=["orders"],
            affected_tables=["orders"],
            affected_columns=["ShippedDate", "Freight"],
            param_policy="existing/synthetic OrderID",
            transaction_semantics="single-row PK update on northwind_exp",
            workload_classes=_OLTP_ALL,
            is_synthetic_write=True,
            selectivity_class="write_single",
            verification_expectation="Updates 1 order row",
            weight=1.2,
        ),
        SqlTemplate(
            template_id="NW_W04",
            dataset_family=fam,
            purpose="Update order details Quantity and Discount (composite PK)",
            sql_file="queries/sql/northwind/NW_W04.sql",
            sql_template=(
                "UPDATE `order details` SET Quantity = {quantity}, Discount = {discount} "
                "WHERE OrderID = {order_id} AND ProductID = {product_id}"
            ),
            operation_type="UPDATE",
            expected_tables=["order details"],
            affected_tables=["order details"],
            affected_columns=["Quantity", "Discount"],
            param_policy="existing/synthetic composite PK (OrderID, ProductID)",
            transaction_semantics="single-row composite-PK update on northwind_exp",
            workload_classes=_OLTP_ALL,
            is_synthetic_write=True,
            selectivity_class="write_single",
            verification_expectation="Updates 1 line item row",
            weight=1.2,
        ),
        SqlTemplate(
            template_id="NW_W05",
            dataset_family=fam,
            purpose="Update product UnitsInStock and UnitPrice",
            sql_file="queries/sql/northwind/NW_W05.sql",
            sql_template="UPDATE products SET UnitsInStock = {units_in_stock}, UnitPrice = {unit_price} WHERE ProductID = {product_id}",
            operation_type="UPDATE",
            expected_tables=["products"],
            affected_tables=["products"],
            affected_columns=["UnitsInStock", "UnitPrice"],
            param_policy="existing ProductID in [1..77]",
            transaction_semantics="single-row PK update on northwind_exp",
            workload_classes=_OLTP_ALL,
            is_synthetic_write=True,
            selectivity_class="write_single",
            verification_expectation="Updates 1 product row without rewriting historical order details",
            weight=0.9,
        ),
        SqlTemplate(
            template_id="NW_W06",
            dataset_family=fam,
            purpose="Update customer ContactName",
            sql_file="queries/sql/northwind/NW_W06.sql",
            sql_template="UPDATE customers SET ContactName = {contact_name} WHERE CustomerID = {customer_id}",
            operation_type="UPDATE",
            expected_tables=["customers"],
            affected_tables=["customers"],
            affected_columns=["ContactName"],
            param_policy="existing CustomerID",
            transaction_semantics="single-row PK update on northwind_exp",
            workload_classes=_OLTP_ALL,
            is_synthetic_write=True,
            selectivity_class="write_single",
            verification_expectation="Updates 1 customer row",
            weight=0.8,
        ),
        SqlTemplate(
            template_id="NW_W07",
            dataset_family=fam,
            purpose="Delete synthetic order details line (composite PK)",
            sql_file="queries/sql/northwind/NW_W07.sql",
            sql_template="DELETE FROM `order details` WHERE OrderID = {order_id} AND ProductID = {product_id}",
            operation_type="DELETE",
            expected_tables=["order details"],
            affected_tables=["order details"],
            affected_columns=["OrderID", "ProductID"],
            param_policy="previously inserted synthetic (OrderID, ProductID)",
            transaction_semantics="single-row composite-PK delete on northwind_exp",
            workload_classes=_OLTP_ALL,
            is_synthetic_write=True,
            selectivity_class="write_single",
            verification_expectation="Deletes at most 1 synthetic line item row",
            weight=0.7,
        ),
        SqlTemplate(
            template_id="NW_W08",
            dataset_family=fam,
            purpose="Delete synthetic order without child lines",
            sql_file="queries/sql/northwind/NW_W08.sql",
            sql_template="DELETE FROM orders WHERE OrderID = {order_id}",
            operation_type="DELETE",
            expected_tables=["orders"],
            affected_tables=["orders"],
            affected_columns=["OrderID"],
            param_policy="previously inserted synthetic OrderID with no remaining order details",
            transaction_semantics="single-row PK delete on northwind_exp",
            workload_classes=_OLTP_ALL,
            is_synthetic_write=True,
            selectivity_class="write_single",
            verification_expectation="Deletes at most 1 synthetic order row",
            weight=0.6,
        ),
    ]


def build_tpch_templates() -> list[SqlTemplate]:
    fam = "tpch"
    return [
        SqlTemplate(
            template_id="TPCH_R01",
            dataset_family=fam,
            purpose="Customer point lookup by c_custkey",
            sql_file="queries/sql/tpch/TPCH_R01.sql",
            sql_template="SELECT c_custkey, c_name, c_mktsegment, c_acctbal, c_nationkey FROM customer WHERE c_custkey = {c_custkey}",
            operation_type="SELECT",
            expected_tables=["customer"],
            param_policy="existing c_custkey sampled uniformly",
            transaction_semantics="single-row point read",
            workload_classes=_OLTP_ALL,
            selectivity_class="point",
            verification_expectation="Returns 1 row for valid c_custkey",
            weight=1.2,
        ),
        SqlTemplate(
            template_id="TPCH_R02",
            dataset_family=fam,
            purpose="Customer order history",
            sql_file="queries/sql/tpch/TPCH_R02.sql",
            sql_template=(
                "SELECT c.c_custkey, c.c_name, o.o_orderkey, o.o_orderdate, o.o_orderstatus, o.o_totalprice "
                "FROM customer c "
                "JOIN orders o ON c.c_custkey = o.o_custkey "
                "WHERE c.c_custkey = {c_custkey} "
                "ORDER BY o.o_orderdate DESC LIMIT 20"
            ),
            operation_type="SELECT",
            expected_tables=["customer", "orders"],
            expected_relationships=[_rel("customer", "orders", ["o_custkey"], ["c_custkey"])],
            param_policy="existing c_custkey sampled uniformly",
            transaction_semantics="read-only 1:N join",
            workload_classes=_READ_ALL,
            selectivity_class="selective",
            verification_expectation="Returns orders for customer",
            weight=1.5,
        ),
        SqlTemplate(
            template_id="TPCH_R03",
            dataset_family=fam,
            purpose="Order header with all lineitems",
            sql_file="queries/sql/tpch/TPCH_R03.sql",
            sql_template=(
                "SELECT o.o_orderkey, o.o_orderdate, l.l_linenumber, l.l_partkey, l.l_suppkey, l.l_quantity, l.l_extendedprice, l.l_discount "
                "FROM orders o "
                "JOIN lineitem l ON o.o_orderkey = l.l_orderkey "
                "WHERE o.o_orderkey = {o_orderkey} "
                "ORDER BY l.l_linenumber"
            ),
            operation_type="SELECT",
            expected_tables=["orders", "lineitem"],
            expected_relationships=[_rel("orders", "lineitem", ["l_orderkey"], ["o_orderkey"])],
            param_policy="existing o_orderkey sampled uniformly",
            transaction_semantics="read-only 1:N join",
            workload_classes=_READ_ALL,
            selectivity_class="selective",
            verification_expectation="Returns 1..7 lineitems for order",
            weight=1.6,
        ),
        SqlTemplate(
            template_id="TPCH_R04",
            dataset_family=fam,
            purpose="Part availability across suppliers via partsupp",
            sql_file="queries/sql/tpch/TPCH_R04.sql",
            sql_template=(
                "SELECT p.p_partkey, p.p_name, p.p_brand, ps.ps_suppkey, s.s_name, ps.ps_availqty, ps.ps_supplycost "
                "FROM part p "
                "JOIN partsupp ps ON p.p_partkey = ps.ps_partkey "
                "JOIN supplier s ON ps.ps_suppkey = s.s_suppkey "
                "WHERE p.p_partkey = {p_partkey} "
                "ORDER BY ps.ps_supplycost ASC"
            ),
            operation_type="SELECT",
            expected_tables=["part", "partsupp", "supplier"],
            expected_relationships=[
                _rel("part", "partsupp", ["ps_partkey"], ["p_partkey"]),
                _rel("supplier", "partsupp", ["ps_suppkey"], ["s_suppkey"]),
            ],
            param_policy="existing p_partkey sampled uniformly",
            transaction_semantics="read-only M:N lookup join",
            workload_classes=_READ_ALL,
            selectivity_class="selective",
            verification_expectation="Returns suppliers offering the part (typically 4)",
            weight=1.3,
        ),
        SqlTemplate(
            template_id="TPCH_R05",
            dataset_family=fam,
            purpose="Suppliers with nation and region hierarchy",
            sql_file="queries/sql/tpch/TPCH_R05.sql",
            sql_template=(
                "SELECT s.s_suppkey, s.s_name, n.n_name, r.r_name, s.s_acctbal "
                "FROM supplier s "
                "JOIN nation n ON s.s_nationkey = n.n_nationkey "
                "JOIN region r ON n.n_regionkey = r.r_regionkey "
                "WHERE r.r_name = {r_name} "
                "ORDER BY s.s_acctbal DESC LIMIT 25"
            ),
            operation_type="SELECT",
            expected_tables=["supplier", "nation", "region"],
            expected_relationships=[
                _rel("nation", "supplier", ["s_nationkey"], ["n_nationkey"]),
                _rel("region", "nation", ["n_regionkey"], ["r_regionkey"]),
            ],
            param_policy="r_name sampled from region.r_name",
            transaction_semantics="read-only dimension join",
            workload_classes=_READ_ALL,
            selectivity_class="moderate",
            verification_expectation="Returns suppliers in selected region",
            weight=1.0,
        ),
        SqlTemplate(
            template_id="TPCH_R06",
            dataset_family=fam,
            purpose="Customer count and balance by nation and region",
            sql_file="queries/sql/tpch/TPCH_R06.sql",
            sql_template=(
                "SELECT r.r_name, n.n_name, COUNT(c.c_custkey) AS cust_cnt, AVG(c.c_acctbal) AS avg_bal "
                "FROM customer c "
                "JOIN nation n ON c.c_nationkey = n.n_nationkey "
                "JOIN region r ON n.n_regionkey = r.r_regionkey "
                "WHERE r.r_name = {r_name} "
                "GROUP BY r.r_name, n.n_name "
                "ORDER BY n.n_name"
            ),
            operation_type="SELECT",
            expected_tables=["customer", "nation", "region"],
            expected_relationships=[
                _rel("nation", "customer", ["c_nationkey"], ["n_nationkey"]),
                _rel("region", "nation", ["n_regionkey"], ["r_regionkey"]),
            ],
            param_policy="r_name sampled from region.r_name",
            transaction_semantics="read-only aggregation",
            workload_classes=_READ_ALL,
            is_analytical=True,
            selectivity_class="moderate",
            verification_expectation="Returns nations in region with customer counts",
            weight=1.0,
        ),
        SqlTemplate(
            template_id="TPCH_R07",
            dataset_family=fam,
            purpose="Lineitem joined to partsupp via composite foreign key",
            sql_file="queries/sql/tpch/TPCH_R07.sql",
            sql_template=(
                "SELECT l.l_orderkey, l.l_linenumber, l.l_partkey, l.l_suppkey, l.l_quantity, ps.ps_availqty, ps.ps_supplycost "
                "FROM lineitem l "
                "JOIN partsupp ps ON l.l_partkey = ps.ps_partkey AND l.l_suppkey = ps.ps_suppkey "
                "WHERE l.l_partkey = {ps_partkey} AND l.l_suppkey = {ps_suppkey} "
                "ORDER BY l.l_shipdate DESC LIMIT 25"
            ),
            operation_type="SELECT",
            expected_tables=["lineitem", "partsupp"],
            expected_relationships=[
                _rel("partsupp", "lineitem", ["l_partkey", "l_suppkey"], ["ps_partkey", "ps_suppkey"]),
            ],
            param_policy="existing composite (ps_partkey, ps_suppkey) pair",
            transaction_semantics="read-only composite-FK join",
            workload_classes=_READ_ALL,
            selectivity_class="selective",
            verification_expectation="Returns lineitems matching composite partsupp key",
            weight=1.4,
        ),
        SqlTemplate(
            template_id="TPCH_R08",
            dataset_family=fam,
            purpose="Pricing summary report (TPC-H Q1-inspired analytical scan)",
            sql_file="queries/sql/tpch/TPCH_R08.sql",
            sql_template=(
                "SELECT l_returnflag, l_linestatus, SUM(l_quantity) AS sum_qty, "
                "SUM(l_extendedprice) AS sum_base_price, "
                "SUM(l_extendedprice * (1 - l_discount)) AS sum_disc_price, "
                "AVG(l_discount) AS avg_disc, COUNT(*) AS count_order "
                "FROM lineitem "
                "WHERE l_shipdate <= {ship_date} "
                "GROUP BY l_returnflag, l_linestatus "
                "ORDER BY l_returnflag, l_linestatus"
            ),
            operation_type="SELECT",
            expected_tables=["lineitem"],
            param_policy="ship_date in 1998-06-01 to 1998-09-15",
            transaction_semantics="read-only analytical full/range aggregation",
            workload_classes=["analytical", "read_heavy"],
            is_analytical=True,
            selectivity_class="broad",
            verification_expectation="Returns grouped pricing summary (non-official scaled TPC-H)",
            weight=1.2,
        ),
        SqlTemplate(
            template_id="TPCH_R09",
            dataset_family=fam,
            purpose="Shipping priority join (TPC-H Q3-inspired)",
            sql_file="queries/sql/tpch/TPCH_R09.sql",
            sql_template=(
                "SELECT l.l_orderkey, SUM(l.l_extendedprice * (1 - l.l_discount)) AS revenue, o.o_orderdate, o.o_shippriority "
                "FROM customer c "
                "JOIN orders o ON c.c_custkey = o.o_custkey "
                "JOIN lineitem l ON o.o_orderkey = l.l_orderkey "
                "WHERE c.c_mktsegment = {mktsegment} AND o.o_orderdate < {order_date} AND l.l_shipdate > {order_date} "
                "GROUP BY l.l_orderkey, o.o_orderdate, o.o_shippriority "
                "ORDER BY revenue DESC, o.o_orderdate LIMIT 10"
            ),
            operation_type="SELECT",
            expected_tables=["customer", "orders", "lineitem"],
            expected_relationships=[
                _rel("customer", "orders", ["o_custkey"], ["c_custkey"]),
                _rel("orders", "lineitem", ["l_orderkey"], ["o_orderkey"]),
            ],
            param_policy="c_mktsegment value and order_date in 1995-01 to 1995-06",
            transaction_semantics="read-only selective 3-table analytical join",
            workload_classes=["analytical", "read_heavy"],
            is_analytical=True,
            selectivity_class="selective",
            verification_expectation="Returns top 10 orders by discounted revenue",
            weight=1.3,
        ),
        SqlTemplate(
            template_id="TPCH_R10",
            dataset_family=fam,
            purpose="Order priority count with late lineitem check (TPC-H Q4-inspired)",
            sql_file="queries/sql/tpch/TPCH_R10.sql",
            sql_template=(
                "SELECT o.o_orderpriority, COUNT(DISTINCT o.o_orderkey) AS order_count "
                "FROM orders o "
                "JOIN lineitem l ON o.o_orderkey = l.l_orderkey "
                "WHERE o.o_orderdate >= {start_date} AND o.o_orderdate < {end_date} AND l.l_commitdate < l.l_receiptdate "
                "GROUP BY o.o_orderpriority "
                "ORDER BY o.o_orderpriority"
            ),
            operation_type="SELECT",
            expected_tables=["orders", "lineitem"],
            expected_relationships=[_rel("orders", "lineitem", ["l_orderkey"], ["o_orderkey"])],
            param_policy="quarterly date window in 1993..1997",
            transaction_semantics="read-only analytical join",
            workload_classes=["analytical", "read_heavy"],
            is_analytical=True,
            selectivity_class="moderate",
            verification_expectation="Returns order priority counts with delayed shipments",
            weight=1.1,
        ),
        SqlTemplate(
            template_id="TPCH_R11",
            dataset_family=fam,
            purpose="Local supplier-customer revenue across 6 tables (TPC-H Q5-inspired)",
            sql_file="queries/sql/tpch/TPCH_R11.sql",
            sql_template=(
                "SELECT n.n_name, SUM(l.l_extendedprice * (1 - l.l_discount)) AS revenue "
                "FROM region r "
                "JOIN nation n ON r.r_regionkey = n.n_regionkey "
                "JOIN customer c ON n.n_nationkey = c.c_nationkey "
                "JOIN orders o ON c.c_custkey = o.o_custkey "
                "JOIN lineitem l ON o.o_orderkey = l.l_orderkey "
                "JOIN partsupp ps ON l.l_partkey = ps.ps_partkey AND l.l_suppkey = ps.ps_suppkey "
                "JOIN supplier s ON ps.ps_suppkey = s.s_suppkey AND s.s_nationkey = n.n_nationkey "
                "WHERE r.r_name = {r_name} AND o.o_orderdate >= {start_date} AND o.o_orderdate < {end_date} "
                "GROUP BY n.n_name "
                "ORDER BY revenue DESC"
            ),
            operation_type="SELECT",
            expected_tables=["region", "nation", "customer", "orders", "lineitem", "partsupp", "supplier"],
            expected_relationships=[
                _rel("region", "nation", ["n_regionkey"], ["r_regionkey"]),
                _rel("nation", "customer", ["c_nationkey"], ["n_nationkey"]),
                _rel("customer", "orders", ["o_custkey"], ["c_custkey"]),
                _rel("orders", "lineitem", ["l_orderkey"], ["o_orderkey"]),
                _rel("partsupp", "lineitem", ["l_partkey", "l_suppkey"], ["ps_partkey", "ps_suppkey"]),
                _rel("supplier", "partsupp", ["ps_suppkey"], ["s_suppkey"]),
                _rel("nation", "supplier", ["s_nationkey"], ["n_nationkey"]),
            ],
            param_policy="r_name and 1-year window in 1994..1997",
            transaction_semantics="read-only multi-table snowflake join",
            workload_classes=["analytical"],
            is_analytical=True,
            selectivity_class="moderate",
            verification_expectation="Returns revenue by nation within selected region",
            weight=1.2,
        ),
        SqlTemplate(
            template_id="TPCH_R12",
            dataset_family=fam,
            purpose="Forecasting revenue change range scan (TPC-H Q6-inspired)",
            sql_file="queries/sql/tpch/TPCH_R12.sql",
            sql_template=(
                "SELECT SUM(l_extendedprice * l_discount) AS revenue "
                "FROM lineitem "
                "WHERE l_shipdate >= {start_date} AND l_shipdate < {end_date} "
                "AND l_discount BETWEEN {disc_low} AND {disc_high} "
                "AND l_quantity < {max_qty}"
            ),
            operation_type="SELECT",
            expected_tables=["lineitem"],
            param_policy="1-year shipdate window, discount band, quantity cutoff",
            transaction_semantics="read-only range scan aggregate",
            workload_classes=["analytical", "read_heavy"],
            is_analytical=True,
            selectivity_class="selective",
            verification_expectation="Returns scalar revenue delta estimate",
            weight=1.0,
        ),
        SqlTemplate(
            template_id="TPCH_R13",
            dataset_family=fam,
            purpose="Returned lineitems revenue summary per customer",
            sql_file="queries/sql/tpch/TPCH_R13.sql",
            sql_template=(
                "SELECT c.c_custkey, c.c_name, COUNT(l.l_linenumber) AS returned_lines, SUM(l.l_extendedprice * (1 - l.l_discount)) AS lost_revenue "
                "FROM customer c "
                "JOIN orders o ON c.c_custkey = o.o_custkey "
                "JOIN lineitem l ON o.o_orderkey = l.l_orderkey "
                "WHERE l.l_returnflag = 'R' AND o.o_orderdate >= {start_date} AND o.o_orderdate < {end_date} "
                "GROUP BY c.c_custkey, c.c_name "
                "ORDER BY lost_revenue DESC LIMIT 15"
            ),
            operation_type="SELECT",
            expected_tables=["customer", "orders", "lineitem"],
            expected_relationships=[
                _rel("customer", "orders", ["o_custkey"], ["c_custkey"]),
                _rel("orders", "lineitem", ["l_orderkey"], ["o_orderkey"]),
            ],
            param_policy="quarterly date window in 1993..1995",
            transaction_semantics="read-only analytical join",
            workload_classes=["analytical", "read_heavy"],
            is_analytical=True,
            selectivity_class="selective",
            verification_expectation="Returns top 15 customers by returned item value",
            weight=1.1,
        ),
        SqlTemplate(
            template_id="TPCH_R14",
            dataset_family=fam,
            purpose="Part supply cost by supplier nation",
            sql_file="queries/sql/tpch/TPCH_R14.sql",
            sql_template=(
                "SELECT p.p_brand, n.n_name, AVG(ps.ps_supplycost) AS avg_cost, SUM(ps.ps_availqty) AS total_avail "
                "FROM part p "
                "JOIN partsupp ps ON p.p_partkey = ps.ps_partkey "
                "JOIN supplier s ON ps.ps_suppkey = s.s_suppkey "
                "JOIN nation n ON s.s_nationkey = n.n_nationkey "
                "WHERE p.p_brand = {p_brand} "
                "GROUP BY p.p_brand, n.n_name "
                "ORDER BY avg_cost ASC LIMIT 15"
            ),
            operation_type="SELECT",
            expected_tables=["part", "partsupp", "supplier", "nation"],
            expected_relationships=[
                _rel("part", "partsupp", ["ps_partkey"], ["p_partkey"]),
                _rel("supplier", "partsupp", ["ps_suppkey"], ["s_suppkey"]),
                _rel("nation", "supplier", ["s_nationkey"], ["n_nationkey"]),
            ],
            param_policy="p_brand sampled from part.p_brand",
            transaction_semantics="read-only analytical join",
            workload_classes=["analytical", "read_heavy"],
            is_analytical=True,
            selectivity_class="moderate",
            verification_expectation="Returns avg supply cost and qty per supplier nation",
            weight=1.1,
        ),
        # --- Synthetic TPC-H-derived writes (experimental copy ONLY; NOT official TPC-H) ---
        SqlTemplate(
            template_id="TPCH_W01",
            dataset_family=fam,
            purpose="SYNTHETIC WRITE (not official TPC-H): Insert synthetic order",
            sql_file="queries/sql/tpch/TPCH_W01.sql",
            sql_template=(
                "INSERT INTO orders (o_orderkey, o_custkey, o_orderstatus, o_totalprice, o_orderdate, o_orderpriority, o_clerk, o_shippriority, o_comment) "
                "VALUES ({o_orderkey}, {c_custkey}, 'O', {o_totalprice}, {o_orderdate}, '3-MEDIUM', 'Clerk#000000001', 0, 'synthetic workload order')"
            ),
            operation_type="INSERT",
            expected_tables=["orders"],
            expected_relationships=[_rel("customer", "orders", ["o_custkey"], ["c_custkey"], "write_fk_check")],
            affected_tables=["orders"],
            affected_columns=["o_orderkey", "o_custkey", "o_orderstatus", "o_totalprice", "o_orderdate", "o_orderpriority", "o_clerk", "o_shippriority", "o_comment"],
            param_policy="fresh synthetic o_orderkey > max_key and existing c_custkey",
            transaction_semantics="single-row insert on experimental copy only",
            workload_classes=_OLTP_ALL,
            is_synthetic_write=True,
            selectivity_class="write_single",
            verification_expectation="Inserts 1 synthetic order row into *_exp DB",
            weight=1.2,
        ),
        SqlTemplate(
            template_id="TPCH_W02",
            dataset_family=fam,
            purpose="SYNTHETIC WRITE (not official TPC-H): Insert synthetic lineitem (composite FK to partsupp)",
            sql_file="queries/sql/tpch/TPCH_W02.sql",
            sql_template=(
                "INSERT INTO lineitem (l_orderkey, l_partkey, l_suppkey, l_linenumber, l_quantity, l_extendedprice, l_discount, l_tax, "
                "l_returnflag, l_linestatus, l_shipdate, l_commitdate, l_receiptdate, l_shipinstruct, l_shipmode, l_comment) "
                "VALUES ({o_orderkey}, {ps_partkey}, {ps_suppkey}, {l_linenumber}, {l_quantity}, {l_extendedprice}, {l_discount}, 0.05, "
                "'N', 'O', {l_shipdate}, {l_commitdate}, {l_receiptdate}, 'DELIVER IN PERSON', 'TRUCK', 'synthetic lineitem')"
            ),
            operation_type="INSERT",
            expected_tables=["lineitem"],
            expected_relationships=[
                _rel("orders", "lineitem", ["l_orderkey"], ["o_orderkey"], "write_fk_check"),
                _rel("partsupp", "lineitem", ["l_partkey", "l_suppkey"], ["ps_partkey", "ps_suppkey"], "write_fk_check"),
            ],
            affected_tables=["lineitem"],
            affected_columns=[
                "l_orderkey", "l_partkey", "l_suppkey", "l_linenumber", "l_quantity",
                "l_extendedprice", "l_discount", "l_tax", "l_returnflag", "l_linestatus",
                "l_shipdate", "l_commitdate", "l_receiptdate", "l_shipinstruct", "l_shipmode", "l_comment",
            ],
            param_policy="tracked synthetic o_orderkey, valid composite (ps_partkey, ps_suppkey), unique l_linenumber",
            transaction_semantics="single-row composite-PK/FK insert on experimental copy only",
            workload_classes=_OLTP_ALL,
            is_synthetic_write=True,
            selectivity_class="write_single",
            verification_expectation="Inserts 1 synthetic lineitem row respecting composite partsupp FK",
            weight=1.4,
        ),
        SqlTemplate(
            template_id="TPCH_W03",
            dataset_family=fam,
            purpose="SYNTHETIC WRITE (not official TPC-H): Update order status and total price",
            sql_file="queries/sql/tpch/TPCH_W03.sql",
            sql_template="UPDATE orders SET o_orderstatus = {o_orderstatus}, o_totalprice = {o_totalprice} WHERE o_orderkey = {o_orderkey}",
            operation_type="UPDATE",
            expected_tables=["orders"],
            affected_tables=["orders"],
            affected_columns=["o_orderstatus", "o_totalprice"],
            param_policy="existing/synthetic o_orderkey",
            transaction_semantics="single-row PK update on experimental copy only",
            workload_classes=_OLTP_ALL,
            is_synthetic_write=True,
            selectivity_class="write_single",
            verification_expectation="Updates 1 order row",
            weight=1.1,
        ),
        SqlTemplate(
            template_id="TPCH_W04",
            dataset_family=fam,
            purpose="SYNTHETIC WRITE (not official TPC-H): Update lineitem quantity and returnflag (composite PK)",
            sql_file="queries/sql/tpch/TPCH_W04.sql",
            sql_template=(
                "UPDATE lineitem SET l_quantity = {l_quantity}, l_returnflag = {l_returnflag} "
                "WHERE l_orderkey = {l_orderkey} AND l_linenumber = {l_linenumber}"
            ),
            operation_type="UPDATE",
            expected_tables=["lineitem"],
            affected_tables=["lineitem"],
            affected_columns=["l_quantity", "l_returnflag"],
            param_policy="existing/synthetic composite PK (l_orderkey, l_linenumber)",
            transaction_semantics="single-row composite-PK update on experimental copy only",
            workload_classes=_OLTP_ALL,
            is_synthetic_write=True,
            selectivity_class="write_single",
            verification_expectation="Updates 1 lineitem row",
            weight=1.3,
        ),
        SqlTemplate(
            template_id="TPCH_W05",
            dataset_family=fam,
            purpose="SYNTHETIC WRITE (not official TPC-H): Update partsupp available qty and cost (composite PK)",
            sql_file="queries/sql/tpch/TPCH_W05.sql",
            sql_template=(
                "UPDATE partsupp SET ps_availqty = {ps_availqty}, ps_supplycost = {ps_supplycost} "
                "WHERE ps_partkey = {ps_partkey} AND ps_suppkey = {ps_suppkey}"
            ),
            operation_type="UPDATE",
            expected_tables=["partsupp"],
            affected_tables=["partsupp"],
            affected_columns=["ps_availqty", "ps_supplycost"],
            param_policy="existing composite PK (ps_partkey, ps_suppkey)",
            transaction_semantics="single-row composite-PK update on experimental copy only",
            workload_classes=_OLTP_ALL,
            is_synthetic_write=True,
            selectivity_class="write_single",
            verification_expectation="Updates 1 partsupp row",
            weight=1.0,
        ),
        SqlTemplate(
            template_id="TPCH_W06",
            dataset_family=fam,
            purpose="SYNTHETIC WRITE (not official TPC-H): Update customer account balance",
            sql_file="queries/sql/tpch/TPCH_W06.sql",
            sql_template="UPDATE customer SET c_acctbal = {c_acctbal} WHERE c_custkey = {c_custkey}",
            operation_type="UPDATE",
            expected_tables=["customer"],
            affected_tables=["customer"],
            affected_columns=["c_acctbal"],
            param_policy="existing c_custkey",
            transaction_semantics="single-row PK update on experimental copy only",
            workload_classes=_OLTP_ALL,
            is_synthetic_write=True,
            selectivity_class="write_single",
            verification_expectation="Updates 1 customer row",
            weight=0.9,
        ),
        SqlTemplate(
            template_id="TPCH_W07",
            dataset_family=fam,
            purpose="SYNTHETIC WRITE (not official TPC-H): Delete synthetic lineitem (composite PK)",
            sql_file="queries/sql/tpch/TPCH_W07.sql",
            sql_template="DELETE FROM lineitem WHERE l_orderkey = {l_orderkey} AND l_linenumber = {l_linenumber}",
            operation_type="DELETE",
            expected_tables=["lineitem"],
            affected_tables=["lineitem"],
            affected_columns=["l_orderkey", "l_linenumber"],
            param_policy="previously inserted synthetic (l_orderkey, l_linenumber)",
            transaction_semantics="single-row composite-PK delete on experimental copy only",
            workload_classes=_OLTP_ALL,
            is_synthetic_write=True,
            selectivity_class="write_single",
            verification_expectation="Deletes at most 1 synthetic lineitem row",
            weight=0.7,
        ),
        SqlTemplate(
            template_id="TPCH_W08",
            dataset_family=fam,
            purpose="SYNTHETIC WRITE (not official TPC-H): Delete synthetic order without child lineitems",
            sql_file="queries/sql/tpch/TPCH_W08.sql",
            sql_template="DELETE FROM orders WHERE o_orderkey = {o_orderkey}",
            operation_type="DELETE",
            expected_tables=["orders"],
            affected_tables=["orders"],
            affected_columns=["o_orderkey"],
            param_policy="previously inserted synthetic o_orderkey with no child lineitems",
            transaction_semantics="single-row PK delete on experimental copy only",
            workload_classes=_OLTP_ALL,
            is_synthetic_write=True,
            selectivity_class="write_single",
            verification_expectation="Deletes at most 1 synthetic order row",
            weight=0.6,
        ),
    ]


def get_all_templates() -> dict[str, list[SqlTemplate]]:
    return {
        "sakila": build_sakila_templates(),
        "northwind": build_northwind_templates(),
        "tpch": build_tpch_templates(),
    }


def get_templates_for_family(family: str) -> list[SqlTemplate]:
    all_t = get_all_templates()
    if family not in all_t:
        raise ValueError(f"Unknown dataset family '{family}'. Expected one of {sorted(all_t)}")
    return all_t[family]


def get_template_index() -> dict[str, SqlTemplate]:
    idx: dict[str, SqlTemplate] = {}
    for tlist in get_all_templates().values():
        for t in tlist:
            if t.template_id in idx:
                raise ValueError(f"Duplicate template_id: {t.template_id}")
            idx[t.template_id] = t
    return idx


def materialize_sql_files(project_root: Path) -> list[Path]:
    """Write every template SQL file under queries/sql/{sakila,northwind,tpch}/."""
    written: list[Path] = []
    for tlist in get_all_templates().values():
        for t in tlist:
            out = project_root / t.sql_file
            out.parent.mkdir(parents=True, exist_ok=True)
            header = [
                f"-- template_id: {t.template_id}",
                f"-- dataset_family: {t.dataset_family}",
                f"-- operation_type: {t.operation_type}",
                f"-- purpose: {t.purpose}",
                f"-- is_synthetic_write: {t.is_synthetic_write}",
                "-- provenance: SYNTHETIC_WORKLOAD_DEFINITION",
            ]
            out.write_text("\n".join(header) + "\n" + t.sql_template.strip() + ";\n", encoding="utf-8")
            written.append(out)
    return written
