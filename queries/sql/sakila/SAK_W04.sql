-- template_id: SAK_W04
-- dataset_family: sakila
-- operation_type: UPDATE
-- purpose: Update payment amount on existing/synthetic payment
-- is_synthetic_write: True
-- provenance: SYNTHETIC_WORKLOAD_DEFINITION
UPDATE payment SET amount = {amount} WHERE payment_id = {payment_id};
