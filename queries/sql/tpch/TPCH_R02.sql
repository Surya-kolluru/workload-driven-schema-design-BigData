-- template_id: TPCH_R02
-- dataset_family: tpch
-- operation_type: SELECT
-- purpose: Customer order history
-- is_synthetic_write: False
-- provenance: SYNTHETIC_WORKLOAD_DEFINITION
SELECT c.c_custkey, c.c_name, o.o_orderkey, o.o_orderdate, o.o_orderstatus, o.o_totalprice FROM customer c JOIN orders o ON c.c_custkey = o.o_custkey WHERE c.c_custkey = {c_custkey} ORDER BY o.o_orderdate DESC LIMIT 20;
