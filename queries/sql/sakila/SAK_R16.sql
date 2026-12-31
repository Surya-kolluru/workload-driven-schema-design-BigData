-- template_id: SAK_R16
-- dataset_family: sakila
-- operation_type: SELECT
-- purpose: Actor filmography count and average rental rate
-- is_synthetic_write: False
-- provenance: SYNTHETIC_WORKLOAD_DEFINITION
SELECT a.actor_id, a.first_name, a.last_name, COUNT(fa.film_id) AS film_cnt, AVG(f.rental_rate) AS avg_rate FROM actor a JOIN film_actor fa ON a.actor_id = fa.actor_id JOIN film f ON fa.film_id = f.film_id GROUP BY a.actor_id, a.first_name, a.last_name HAVING COUNT(fa.film_id) >= {min_films} ORDER BY film_cnt DESC, a.actor_id LIMIT 20;
