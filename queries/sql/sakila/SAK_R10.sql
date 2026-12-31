-- template_id: SAK_R10
-- dataset_family: sakila
-- operation_type: SELECT
-- purpose: Staff rental and payment volume aggregation (high fan-out)
-- is_synthetic_write: False
-- provenance: SYNTHETIC_WORKLOAD_DEFINITION
SELECT st.staff_id, st.last_name, s.store_id, COUNT(p.payment_id) AS payment_cnt, SUM(p.amount) AS total_amount FROM staff st JOIN store s ON st.store_id = s.store_id JOIN payment p ON st.staff_id = p.staff_id WHERE st.staff_id = {staff_id} AND p.payment_date >= {start_date} GROUP BY st.staff_id, st.last_name, s.store_id;
