-- template_id: NW_R14
-- dataset_family: northwind
-- operation_type: SELECT
-- purpose: Composite primary-key point lookup on order details
-- is_synthetic_write: False
-- provenance: SYNTHETIC_WORKLOAD_DEFINITION
SELECT OrderID, ProductID, UnitPrice, Quantity, Discount FROM `order details` WHERE OrderID = {order_id} AND ProductID = {product_id};
