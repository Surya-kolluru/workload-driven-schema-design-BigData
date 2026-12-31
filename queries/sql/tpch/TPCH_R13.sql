-- template_id: TPCH_R13
-- dataset_family: tpch
-- operation_type: SELECT
-- purpose: Returned lineitems revenue summary per customer
-- is_synthetic_write: False
-- provenance: SYNTHETIC_WORKLOAD_DEFINITION
SELECT c.c_custkey, c.c_name, COUNT(l.l_linenumber) AS returned_lines, SUM(l.l_extendedprice * (1 - l.l_discount)) AS lost_revenue FROM customer c JOIN orders o ON c.c_custkey = o.o_custkey JOIN lineitem l ON o.o_orderkey = l.l_orderkey WHERE l.l_returnflag = 'R' AND o.o_orderdate >= {start_date} AND o.o_orderdate < {end_date} GROUP BY c.c_custkey, c.c_name ORDER BY lost_revenue DESC LIMIT 15;
