-- template_id: NW_R11
-- dataset_family: northwind
-- operation_type: SELECT
-- purpose: Supplier product count and order-detail quantity sold
-- is_synthetic_write: False
-- provenance: SYNTHETIC_WORKLOAD_DEFINITION
SELECT s.SupplierID, s.CompanyName, s.Country, SUM(od.Quantity) AS units_sold FROM suppliers s JOIN products p ON s.SupplierID = p.SupplierID JOIN `order details` od ON p.ProductID = od.ProductID GROUP BY s.SupplierID, s.CompanyName, s.Country ORDER BY units_sold DESC LIMIT 15;
