-- template_id: SAK_W06
-- dataset_family: sakila
-- operation_type: UPDATE
-- purpose: Update customer email address
-- is_synthetic_write: True
-- provenance: SYNTHETIC_WORKLOAD_DEFINITION
UPDATE customer SET email = {email} WHERE customer_id = {customer_id};
