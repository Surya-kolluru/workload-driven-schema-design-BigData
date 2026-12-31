-- template_id: SAK_W03
-- dataset_family: sakila
-- operation_type: INSERT
-- purpose: Insert new synthetic payment record
-- is_synthetic_write: True
-- provenance: SYNTHETIC_WORKLOAD_DEFINITION
INSERT INTO payment (customer_id, staff_id, rental_id, amount, payment_date) VALUES ({customer_id}, {staff_id}, {rental_id}, {amount}, {payment_date});
