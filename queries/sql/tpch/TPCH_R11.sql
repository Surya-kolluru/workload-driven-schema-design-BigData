-- template_id: TPCH_R11
-- dataset_family: tpch
-- operation_type: SELECT
-- purpose: Local supplier-customer revenue across 6 tables (TPC-H Q5-inspired)
-- is_synthetic_write: False
-- provenance: SYNTHETIC_WORKLOAD_DEFINITION
SELECT n.n_name, SUM(l.l_extendedprice * (1 - l.l_discount)) AS revenue FROM region r JOIN nation n ON r.r_regionkey = n.n_regionkey JOIN customer c ON n.n_nationkey = c.c_nationkey JOIN orders o ON c.c_custkey = o.o_custkey JOIN lineitem l ON o.o_orderkey = l.l_orderkey JOIN partsupp ps ON l.l_partkey = ps.ps_partkey AND l.l_suppkey = ps.ps_suppkey JOIN supplier s ON ps.ps_suppkey = s.s_suppkey AND s.s_nationkey = n.n_nationkey WHERE r.r_name = {r_name} AND o.o_orderdate >= {start_date} AND o.o_orderdate < {end_date} GROUP BY n.n_name ORDER BY revenue DESC;
