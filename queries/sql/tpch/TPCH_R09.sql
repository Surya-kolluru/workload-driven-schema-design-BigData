-- template_id: TPCH_R09
-- dataset_family: tpch
-- operation_type: SELECT
-- purpose: Shipping priority join (TPC-H Q3-inspired)
-- is_synthetic_write: False
-- provenance: SYNTHETIC_WORKLOAD_DEFINITION
SELECT l.l_orderkey, SUM(l.l_extendedprice * (1 - l.l_discount)) AS revenue, o.o_orderdate, o.o_shippriority FROM customer c JOIN orders o ON c.c_custkey = o.o_custkey JOIN lineitem l ON o.o_orderkey = l.l_orderkey WHERE c.c_mktsegment = {mktsegment} AND o.o_orderdate < {order_date} AND l.l_shipdate > {order_date} GROUP BY l.l_orderkey, o.o_orderdate, o.o_shippriority ORDER BY revenue DESC, o.o_orderdate LIMIT 10;
