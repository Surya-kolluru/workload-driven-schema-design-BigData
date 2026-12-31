-- template_id: SAK_W05
-- dataset_family: sakila
-- operation_type: UPDATE
-- purpose: Update film rental_rate (exercises upd_film trigger on film_text)
-- is_synthetic_write: True
-- provenance: SYNTHETIC_WORKLOAD_DEFINITION
UPDATE film SET rental_rate = {rental_rate} WHERE film_id = {film_id};
