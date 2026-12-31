-- template_id: SAK_R01
-- dataset_family: sakila
-- operation_type: SELECT
-- purpose: Customer point lookup by primary key
-- is_synthetic_write: False
-- provenance: SYNTHETIC_WORKLOAD_DEFINITION
SELECT customer_id, first_name, last_name, email, active, store_id, address_id FROM customer WHERE customer_id = {customer_id};
