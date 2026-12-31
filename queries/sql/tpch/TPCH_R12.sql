-- template_id: TPCH_R12
-- dataset_family: tpch
-- operation_type: SELECT
-- purpose: Forecasting revenue change range scan (TPC-H Q6-inspired)
-- is_synthetic_write: False
-- provenance: SYNTHETIC_WORKLOAD_DEFINITION
SELECT SUM(l_extendedprice * l_discount) AS revenue FROM lineitem WHERE l_shipdate >= {start_date} AND l_shipdate < {end_date} AND l_discount BETWEEN {disc_low} AND {disc_high} AND l_quantity < {max_qty};
