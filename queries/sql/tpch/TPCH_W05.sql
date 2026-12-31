-- template_id: TPCH_W05
-- dataset_family: tpch
-- operation_type: UPDATE
-- purpose: SYNTHETIC WRITE (not official TPC-H): Update partsupp available qty and cost (composite PK)
-- is_synthetic_write: True
-- provenance: SYNTHETIC_WORKLOAD_DEFINITION
UPDATE partsupp SET ps_availqty = {ps_availqty}, ps_supplycost = {ps_supplycost} WHERE ps_partkey = {ps_partkey} AND ps_suppkey = {ps_suppkey};
