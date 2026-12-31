-- template_id: TPCH_R05
-- dataset_family: tpch
-- operation_type: SELECT
-- purpose: Suppliers with nation and region hierarchy
-- is_synthetic_write: False
-- provenance: SYNTHETIC_WORKLOAD_DEFINITION
SELECT s.s_suppkey, s.s_name, n.n_name, r.r_name, s.s_acctbal FROM supplier s JOIN nation n ON s.s_nationkey = n.n_nationkey JOIN region r ON n.n_regionkey = r.r_regionkey WHERE r.r_name = {r_name} ORDER BY s.s_acctbal DESC LIMIT 25;
