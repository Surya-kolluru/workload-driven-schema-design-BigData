-- template_id: NW_R09
-- dataset_family: northwind
-- operation_type: SELECT
-- purpose: Historical order line price vs current product price
-- is_synthetic_write: False
-- provenance: SYNTHETIC_WORKLOAD_DEFINITION
SELECT od.OrderID, od.ProductID, p.ProductName, od.UnitPrice AS historical_price, p.UnitPrice AS current_price FROM `order details` od JOIN products p ON od.ProductID = p.ProductID WHERE od.UnitPrice <> p.UnitPrice AND p.ProductID = {product_id} ORDER BY od.OrderID LIMIT 25;
