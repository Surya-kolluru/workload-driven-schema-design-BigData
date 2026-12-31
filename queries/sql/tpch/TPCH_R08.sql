-- template_id: TPCH_R08
-- dataset_family: tpch
-- operation_type: SELECT
-- purpose: Pricing summary report (TPC-H Q1-inspired analytical scan)
-- is_synthetic_write: False
-- provenance: SYNTHETIC_WORKLOAD_DEFINITION
SELECT l_returnflag, l_linestatus, SUM(l_quantity) AS sum_qty, SUM(l_extendedprice) AS sum_base_price, SUM(l_extendedprice * (1 - l_discount)) AS sum_disc_price, AVG(l_discount) AS avg_disc, COUNT(*) AS count_order FROM lineitem WHERE l_shipdate <= {ship_date} GROUP BY l_returnflag, l_linestatus ORDER BY l_returnflag, l_linestatus;
