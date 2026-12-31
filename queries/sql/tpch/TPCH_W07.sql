-- template_id: TPCH_W07
-- dataset_family: tpch
-- operation_type: DELETE
-- purpose: SYNTHETIC WRITE (not official TPC-H): Delete synthetic lineitem (composite PK)
-- is_synthetic_write: True
-- provenance: SYNTHETIC_WORKLOAD_DEFINITION
DELETE FROM lineitem WHERE l_orderkey = {l_orderkey} AND l_linenumber = {l_linenumber};
