-- template_id: TPCH_W04
-- dataset_family: tpch
-- operation_type: UPDATE
-- purpose: SYNTHETIC WRITE (not official TPC-H): Update lineitem quantity and returnflag (composite PK)
-- is_synthetic_write: True
-- provenance: SYNTHETIC_WORKLOAD_DEFINITION
UPDATE lineitem SET l_quantity = {l_quantity}, l_returnflag = {l_returnflag} WHERE l_orderkey = {l_orderkey} AND l_linenumber = {l_linenumber};
