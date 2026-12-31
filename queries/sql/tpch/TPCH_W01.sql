-- template_id: TPCH_W01
-- dataset_family: tpch
-- operation_type: INSERT
-- purpose: SYNTHETIC WRITE (not official TPC-H): Insert synthetic order
-- is_synthetic_write: True
-- provenance: SYNTHETIC_WORKLOAD_DEFINITION
INSERT INTO orders (o_orderkey, o_custkey, o_orderstatus, o_totalprice, o_orderdate, o_orderpriority, o_clerk, o_shippriority, o_comment) VALUES ({o_orderkey}, {c_custkey}, 'O', {o_totalprice}, {o_orderdate}, '3-MEDIUM', 'Clerk#000000001', 0, 'synthetic workload order');
