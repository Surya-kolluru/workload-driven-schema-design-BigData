-- template_id: TPCH_R03
-- dataset_family: tpch
-- operation_type: SELECT
-- purpose: Order header with all lineitems
-- is_synthetic_write: False
-- provenance: SYNTHETIC_WORKLOAD_DEFINITION
SELECT o.o_orderkey, o.o_orderdate, l.l_linenumber, l.l_partkey, l.l_suppkey, l.l_quantity, l.l_extendedprice, l.l_discount FROM orders o JOIN lineitem l ON o.o_orderkey = l.l_orderkey WHERE o.o_orderkey = {o_orderkey} ORDER BY l.l_linenumber;
