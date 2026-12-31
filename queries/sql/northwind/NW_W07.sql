-- template_id: NW_W07
-- dataset_family: northwind
-- operation_type: DELETE
-- purpose: Delete synthetic order details line (composite PK)
-- is_synthetic_write: True
-- provenance: SYNTHETIC_WORKLOAD_DEFINITION
DELETE FROM `order details` WHERE OrderID = {order_id} AND ProductID = {product_id};
