-- template_id: SAK_R12
-- dataset_family: sakila
-- operation_type: SELECT
-- purpose: Customer full address, city, country and store lookup
-- is_synthetic_write: False
-- provenance: SYNTHETIC_WORKLOAD_DEFINITION
SELECT c.customer_id, c.first_name, c.last_name, s.store_id, a.address, a.district, ci.city, co.country FROM customer c JOIN store s ON c.store_id = s.store_id JOIN address a ON c.address_id = a.address_id JOIN city ci ON a.city_id = ci.city_id JOIN country co ON ci.country_id = co.country_id WHERE c.customer_id = {customer_id};
