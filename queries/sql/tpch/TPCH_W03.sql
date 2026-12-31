-- template_id: TPCH_W03
-- dataset_family: tpch
-- operation_type: UPDATE
-- purpose: SYNTHETIC WRITE (not official TPC-H): Update order status and total price
-- is_synthetic_write: True
-- provenance: SYNTHETIC_WORKLOAD_DEFINITION
UPDATE orders SET o_orderstatus = {o_orderstatus}, o_totalprice = {o_totalprice} WHERE o_orderkey = {o_orderkey};
