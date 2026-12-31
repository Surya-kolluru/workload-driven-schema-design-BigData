-- template_id: TPCH_R14
-- dataset_family: tpch
-- operation_type: SELECT
-- purpose: Part supply cost by supplier nation
-- is_synthetic_write: False
-- provenance: SYNTHETIC_WORKLOAD_DEFINITION
SELECT p.p_brand, n.n_name, AVG(ps.ps_supplycost) AS avg_cost, SUM(ps.ps_availqty) AS total_avail FROM part p JOIN partsupp ps ON p.p_partkey = ps.ps_partkey JOIN supplier s ON ps.ps_suppkey = s.s_suppkey JOIN nation n ON s.s_nationkey = n.n_nationkey WHERE p.p_brand = {p_brand} GROUP BY p.p_brand, n.n_name ORDER BY avg_cost ASC LIMIT 15;
