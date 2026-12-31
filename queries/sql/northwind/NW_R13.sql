-- template_id: NW_R13
-- dataset_family: northwind
-- operation_type: SELECT
-- purpose: Top customers by total order revenue
-- is_synthetic_write: False
-- provenance: SYNTHETIC_WORKLOAD_DEFINITION
SELECT c.CustomerID, c.CompanyName, c.Country, SUM(od.UnitPrice * od.Quantity * (1 - od.Discount)) AS total_spend FROM customers c JOIN orders o ON c.CustomerID = o.CustomerID JOIN `order details` od ON o.OrderID = od.OrderID WHERE c.Country = {country} GROUP BY c.CustomerID, c.CompanyName, c.Country ORDER BY total_spend DESC LIMIT 10;
