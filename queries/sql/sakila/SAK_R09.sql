-- template_id: SAK_R09
-- dataset_family: sakila
-- operation_type: SELECT
-- purpose: Store manager profile with store and staff addresses
-- is_synthetic_write: False
-- provenance: SYNTHETIC_WORKLOAD_DEFINITION
SELECT s.store_id, st.staff_id, st.last_name, sa.address AS store_addr, sta.address AS staff_addr, ci.city, co.country FROM store s JOIN staff st ON s.manager_staff_id = st.staff_id JOIN address sa ON s.address_id = sa.address_id JOIN address sta ON st.address_id = sta.address_id JOIN city ci ON sa.city_id = ci.city_id JOIN country co ON ci.country_id = co.country_id WHERE s.store_id = {store_id};
