-- template_id: SAK_R02
-- dataset_family: sakila
-- operation_type: SELECT
-- purpose: Customer rental history joined with inventory and film
-- is_synthetic_write: False
-- provenance: SYNTHETIC_WORKLOAD_DEFINITION
SELECT c.customer_id, c.last_name, r.rental_id, r.rental_date, r.return_date, f.title FROM customer c JOIN rental r ON c.customer_id = r.customer_id JOIN inventory i ON r.inventory_id = i.inventory_id JOIN film f ON i.film_id = f.film_id WHERE c.customer_id = {customer_id} ORDER BY r.rental_date DESC LIMIT 20;
