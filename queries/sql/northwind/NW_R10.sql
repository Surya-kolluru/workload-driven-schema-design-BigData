-- template_id: NW_R10
-- dataset_family: northwind
-- operation_type: SELECT
-- purpose: Sales revenue aggregated by category
-- is_synthetic_write: False
-- provenance: SYNTHETIC_WORKLOAD_DEFINITION
SELECT c.CategoryID, c.CategoryName, SUM(od.UnitPrice * od.Quantity * (1 - od.Discount)) AS net_sales, COUNT(DISTINCT o.OrderID) AS order_cnt FROM categories c JOIN products p ON c.CategoryID = p.CategoryID JOIN `order details` od ON p.ProductID = od.ProductID JOIN orders o ON od.OrderID = o.OrderID WHERE o.OrderDate >= {start_date} GROUP BY c.CategoryID, c.CategoryName ORDER BY net_sales DESC;
