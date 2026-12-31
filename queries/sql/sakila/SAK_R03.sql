-- template_id: SAK_R03
-- dataset_family: sakila
-- operation_type: SELECT
-- purpose: Customer payment history and total spend
-- is_synthetic_write: False
-- provenance: SYNTHETIC_WORKLOAD_DEFINITION
SELECT c.customer_id, c.email, p.payment_id, p.amount, p.payment_date FROM customer c JOIN payment p ON c.customer_id = p.customer_id WHERE c.customer_id = {customer_id} ORDER BY p.payment_date DESC LIMIT 25;
