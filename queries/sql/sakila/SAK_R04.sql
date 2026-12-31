-- template_id: SAK_R04
-- dataset_family: sakila
-- operation_type: SELECT
-- purpose: Film details with primary language
-- is_synthetic_write: False
-- provenance: SYNTHETIC_WORKLOAD_DEFINITION
SELECT f.film_id, f.title, f.rating, f.rental_rate, f.replacement_cost, l.name AS language_name FROM film f JOIN language l ON f.language_id = l.language_id WHERE f.film_id = {film_id};
