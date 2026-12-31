-- template_id: TPCH_R01
-- dataset_family: tpch
-- operation_type: SELECT
-- purpose: Customer point lookup by c_custkey
-- is_synthetic_write: False
-- provenance: SYNTHETIC_WORKLOAD_DEFINITION
SELECT c_custkey, c_name, c_mktsegment, c_acctbal, c_nationkey FROM customer WHERE c_custkey = {c_custkey};
