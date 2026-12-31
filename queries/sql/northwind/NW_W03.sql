-- template_id: NW_W03
-- dataset_family: northwind
-- operation_type: UPDATE
-- purpose: Update order ShippedDate and Freight
-- is_synthetic_write: True
-- provenance: SYNTHETIC_WORKLOAD_DEFINITION
UPDATE orders SET ShippedDate = {shipped_date}, Freight = {freight} WHERE OrderID = {order_id};
