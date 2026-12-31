-- template_id: NW_W08
-- dataset_family: northwind
-- operation_type: DELETE
-- purpose: Delete synthetic order without child lines
-- is_synthetic_write: True
-- provenance: SYNTHETIC_WORKLOAD_DEFINITION
DELETE FROM orders WHERE OrderID = {order_id};
