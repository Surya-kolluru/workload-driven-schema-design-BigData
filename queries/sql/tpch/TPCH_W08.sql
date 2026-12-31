-- template_id: TPCH_W08
-- dataset_family: tpch
-- operation_type: DELETE
-- purpose: SYNTHETIC WRITE (not official TPC-H): Delete synthetic order without child lineitems
-- is_synthetic_write: True
-- provenance: SYNTHETIC_WORKLOAD_DEFINITION
DELETE FROM orders WHERE o_orderkey = {o_orderkey};
