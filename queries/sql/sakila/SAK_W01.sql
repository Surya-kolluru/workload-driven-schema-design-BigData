-- template_id: SAK_W01
-- dataset_family: sakila
-- operation_type: INSERT
-- purpose: Insert new synthetic rental record
-- is_synthetic_write: True
-- provenance: SYNTHETIC_WORKLOAD_DEFINITION
INSERT INTO rental (rental_date, inventory_id, customer_id, return_date, staff_id) VALUES ({rental_date}, {inventory_id}, {customer_id}, NULL, {staff_id});
