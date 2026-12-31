-- template_id: SAK_W08
-- dataset_family: sakila
-- operation_type: DELETE
-- purpose: Delete synthetic rental record without child payments
-- is_synthetic_write: True
-- provenance: SYNTHETIC_WORKLOAD_DEFINITION
DELETE FROM rental WHERE rental_id = {rental_id};
