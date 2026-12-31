-- template_id: TPCH_R10
-- dataset_family: tpch
-- operation_type: SELECT
-- purpose: Order priority count with late lineitem check (TPC-H Q4-inspired)
-- is_synthetic_write: False
-- provenance: SYNTHETIC_WORKLOAD_DEFINITION
SELECT o.o_orderpriority, COUNT(DISTINCT o.o_orderkey) AS order_count FROM orders o JOIN lineitem l ON o.o_orderkey = l.l_orderkey WHERE o.o_orderdate >= {start_date} AND o.o_orderdate < {end_date} AND l.l_commitdate < l.l_receiptdate GROUP BY o.o_orderpriority ORDER BY o.o_orderpriority;
