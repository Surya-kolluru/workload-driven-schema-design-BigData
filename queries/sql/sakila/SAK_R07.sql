-- template_id: SAK_R07
-- dataset_family: sakila
-- operation_type: SELECT
-- purpose: Film and category mapping via M:N junction table
-- is_synthetic_write: False
-- provenance: SYNTHETIC_WORKLOAD_DEFINITION
SELECT c.name AS category_name, f.film_id, f.title, f.rental_rate FROM category c JOIN film_category fc ON c.category_id = fc.category_id JOIN film f ON fc.film_id = f.film_id WHERE c.category_id = {category_id} ORDER BY f.rental_rate DESC, f.title LIMIT 30;
