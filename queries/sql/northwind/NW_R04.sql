-- template_id: NW_R04
-- dataset_family: northwind
-- operation_type: SELECT
-- purpose: Products with category and supplier
-- is_synthetic_write: False
-- provenance: SYNTHETIC_WORKLOAD_DEFINITION
SELECT p.ProductID, p.ProductName, p.UnitPrice, p.UnitsInStock, c.CategoryName, s.CompanyName AS SupplierName FROM products p JOIN categories c ON p.CategoryID = c.CategoryID JOIN suppliers s ON p.SupplierID = s.SupplierID WHERE c.CategoryID = {category_id} ORDER BY p.ProductName;
