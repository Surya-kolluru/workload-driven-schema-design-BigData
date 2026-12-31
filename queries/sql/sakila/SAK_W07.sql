-- template_id: SAK_W07
-- dataset_family: sakila
-- operation_type: DELETE
-- purpose: Delete synthetic payment record by payment_id
-- is_synthetic_write: True
-- provenance: SYNTHETIC_WORKLOAD_DEFINITION
DELETE FROM payment WHERE payment_id = {payment_id};
