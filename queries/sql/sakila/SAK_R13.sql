-- template_id: SAK_R13
-- dataset_family: sakila
-- operation_type: SELECT
-- purpose: Top-rented categories analytical revenue rollup
-- is_synthetic_write: False
-- provenance: SYNTHETIC_WORKLOAD_DEFINITION
SELECT cat.name AS category_name, COUNT(r.rental_id) AS rental_cnt, SUM(p.amount) AS revenue FROM category cat JOIN film_category fc ON cat.category_id = fc.category_id JOIN film f ON fc.film_id = f.film_id JOIN inventory i ON f.film_id = i.film_id JOIN rental r ON i.inventory_id = r.inventory_id JOIN payment p ON r.rental_id = p.rental_id WHERE p.payment_date >= {start_date} GROUP BY cat.name ORDER BY revenue DESC LIMIT 10;
