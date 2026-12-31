-- template_id: SAK_R11
-- dataset_family: sakila
-- operation_type: SELECT
-- purpose: Rental joined to nullable payment and staff
-- is_synthetic_write: False
-- provenance: SYNTHETIC_WORKLOAD_DEFINITION
SELECT r.rental_id, r.rental_date, r.staff_id, st.last_name AS staff_name, p.payment_id, p.amount FROM rental r JOIN staff st ON r.staff_id = st.staff_id LEFT JOIN payment p ON r.rental_id = p.rental_id WHERE r.rental_id = {rental_id};
