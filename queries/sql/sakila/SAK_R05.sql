-- template_id: SAK_R05
-- dataset_family: sakila
-- operation_type: SELECT
-- purpose: Film with nullable original language (LEFT JOIN)
-- is_synthetic_write: False
-- provenance: SYNTHETIC_WORKLOAD_DEFINITION
SELECT f.film_id, f.title, ol.name AS original_language_name FROM film f LEFT JOIN language ol ON f.original_language_id = ol.language_id WHERE f.rating = {rating} ORDER BY f.film_id LIMIT 50;
