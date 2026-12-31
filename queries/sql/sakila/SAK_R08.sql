-- template_id: SAK_R08
-- dataset_family: sakila
-- operation_type: SELECT
-- purpose: Inventory availability count for a film across stores
-- is_synthetic_write: False
-- provenance: SYNTHETIC_WORKLOAD_DEFINITION
SELECT i.store_id, f.film_id, f.title, COUNT(i.inventory_id) AS copies FROM inventory i JOIN film f ON i.film_id = f.film_id JOIN store s ON i.store_id = s.store_id WHERE f.film_id = {film_id} GROUP BY i.store_id, f.film_id, f.title;
