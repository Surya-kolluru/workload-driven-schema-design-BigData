-- template_id: TPCH_W06
-- dataset_family: tpch
-- operation_type: UPDATE
-- purpose: SYNTHETIC WRITE (not official TPC-H): Update customer account balance
-- is_synthetic_write: True
-- provenance: SYNTHETIC_WORKLOAD_DEFINITION
UPDATE customer SET c_acctbal = {c_acctbal} WHERE c_custkey = {c_custkey};
