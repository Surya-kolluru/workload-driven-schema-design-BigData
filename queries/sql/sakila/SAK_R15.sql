-- template_id: SAK_R15
-- dataset_family: sakila
-- operation_type: SELECT
-- purpose: Store payment revenue in date window
-- is_synthetic_write: False
-- provenance: SYNTHETIC_WORKLOAD_DEFINITION
SELECT s.store_id, COUNT(p.payment_id) AS tx_count, SUM(p.amount) AS total_revenue, AVG(p.amount) AS avg_payment FROM payment p JOIN staff st ON p.staff_id = st.staff_id JOIN store s ON st.store_id = s.store_id WHERE p.payment_date >= {start_date} AND p.payment_date < {end_date} GROUP BY s.store_id ORDER BY s.store_id;
