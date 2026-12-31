-- template_id: TPCH_R06
-- dataset_family: tpch
-- operation_type: SELECT
-- purpose: Customer count and balance by nation and region
-- is_synthetic_write: False
-- provenance: SYNTHETIC_WORKLOAD_DEFINITION
SELECT r.r_name, n.n_name, COUNT(c.c_custkey) AS cust_cnt, AVG(c.c_acctbal) AS avg_bal FROM customer c JOIN nation n ON c.c_nationkey = n.n_nationkey JOIN region r ON n.n_regionkey = r.r_regionkey WHERE r.r_name = {r_name} GROUP BY r.r_name, n.n_name ORDER BY n.n_name;
