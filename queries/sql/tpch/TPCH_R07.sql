-- template_id: TPCH_R07
-- dataset_family: tpch
-- operation_type: SELECT
-- purpose: Lineitem joined to partsupp via composite foreign key
-- is_synthetic_write: False
-- provenance: SYNTHETIC_WORKLOAD_DEFINITION
SELECT l.l_orderkey, l.l_linenumber, l.l_partkey, l.l_suppkey, l.l_quantity, ps.ps_availqty, ps.ps_supplycost FROM lineitem l JOIN partsupp ps ON l.l_partkey = ps.ps_partkey AND l.l_suppkey = ps.ps_suppkey WHERE l.l_partkey = {ps_partkey} AND l.l_suppkey = {ps_suppkey} ORDER BY l.l_shipdate DESC LIMIT 25;
