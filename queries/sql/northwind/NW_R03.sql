-- template_id: NW_R03
-- dataset_family: northwind
-- operation_type: SELECT
-- purpose: Order details joined with orders and products
-- is_synthetic_write: False
-- provenance: SYNTHETIC_WORKLOAD_DEFINITION
SELECT o.OrderID, o.OrderDate, od.ProductID, p.ProductName, od.UnitPrice, od.Quantity, od.Discount FROM orders o JOIN `order details` od ON o.OrderID = od.OrderID JOIN products p ON od.ProductID = p.ProductID WHERE o.OrderID = {order_id} ORDER BY od.ProductID;
