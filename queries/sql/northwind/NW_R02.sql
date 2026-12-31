-- template_id: NW_R02
-- dataset_family: northwind
-- operation_type: SELECT
-- purpose: Customer order history
-- is_synthetic_write: False
-- provenance: SYNTHETIC_WORKLOAD_DEFINITION
SELECT c.CustomerID, c.CompanyName, o.OrderID, o.OrderDate, o.ShippedDate, o.Freight FROM customers c JOIN orders o ON c.CustomerID = o.CustomerID WHERE c.CustomerID = {customer_id} ORDER BY o.OrderDate DESC LIMIT 20;
