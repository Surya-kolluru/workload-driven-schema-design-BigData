-- template_id: TPCH_W02
-- dataset_family: tpch
-- operation_type: INSERT
-- purpose: SYNTHETIC WRITE (not official TPC-H): Insert synthetic lineitem (composite FK to partsupp)
-- is_synthetic_write: True
-- provenance: SYNTHETIC_WORKLOAD_DEFINITION
INSERT INTO lineitem (l_orderkey, l_partkey, l_suppkey, l_linenumber, l_quantity, l_extendedprice, l_discount, l_tax, l_returnflag, l_linestatus, l_shipdate, l_commitdate, l_receiptdate, l_shipinstruct, l_shipmode, l_comment) VALUES ({o_orderkey}, {ps_partkey}, {ps_suppkey}, {l_linenumber}, {l_quantity}, {l_extendedprice}, {l_discount}, 0.05, 'N', 'O', {l_shipdate}, {l_commitdate}, {l_receiptdate}, 'DELIVER IN PERSON', 'TRUCK', 'synthetic lineitem');
