-- template_id: SAK_R14
-- dataset_family: sakila
-- operation_type: SELECT
-- purpose: Unreturned rentals selective scan
-- is_synthetic_write: False
-- provenance: SYNTHETIC_WORKLOAD_DEFINITION
SELECT r.rental_id, r.rental_date, c.customer_id, c.last_name, f.title FROM rental r JOIN customer c ON r.customer_id = c.customer_id JOIN inventory i ON r.inventory_id = i.inventory_id JOIN film f ON i.film_id = f.film_id WHERE r.return_date IS NULL ORDER BY r.rental_date ASC LIMIT 40;
