-- template_id: SAK_R06
-- dataset_family: sakila
-- operation_type: SELECT
-- purpose: Film and actor cast via M:N junction table
-- is_synthetic_write: False
-- provenance: SYNTHETIC_WORKLOAD_DEFINITION
SELECT f.film_id, f.title, a.actor_id, a.first_name, a.last_name FROM film f JOIN film_actor fa ON f.film_id = fa.film_id JOIN actor a ON fa.actor_id = a.actor_id WHERE f.film_id = {film_id} ORDER BY a.last_name, a.first_name;
