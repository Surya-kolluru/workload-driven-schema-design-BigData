-- template_id: TPCH_R04
-- dataset_family: tpch
-- operation_type: SELECT
-- purpose: Part availability across suppliers via partsupp
-- is_synthetic_write: False
-- provenance: SYNTHETIC_WORKLOAD_DEFINITION
SELECT p.p_partkey, p.p_name, p.p_brand, ps.ps_suppkey, s.s_name, ps.ps_availqty, ps.ps_supplycost FROM part p JOIN partsupp ps ON p.p_partkey = ps.ps_partkey JOIN supplier s ON ps.ps_suppkey = s.s_suppkey WHERE p.p_partkey = {p_partkey} ORDER BY ps.ps_supplycost ASC;
