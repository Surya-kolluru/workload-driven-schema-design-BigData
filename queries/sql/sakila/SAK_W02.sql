-- template_id: SAK_W02
-- dataset_family: sakila
-- operation_type: UPDATE
-- purpose: Update rental return_date for a rental
-- is_synthetic_write: True
-- provenance: SYNTHETIC_WORKLOAD_DEFINITION
UPDATE rental SET return_date = {return_date} WHERE rental_id = {rental_id};
