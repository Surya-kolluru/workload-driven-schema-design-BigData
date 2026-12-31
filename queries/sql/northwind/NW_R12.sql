-- template_id: NW_R12
-- dataset_family: northwind
-- operation_type: SELECT
-- purpose: Unshipped orders selective scan with customer and employee
-- is_synthetic_write: False
-- provenance: SYNTHETIC_WORKLOAD_DEFINITION
SELECT o.OrderID, o.OrderDate, c.CompanyName, e.LastName AS employee_name FROM orders o JOIN customers c ON o.CustomerID = c.CustomerID JOIN employees e ON o.EmployeeID = e.EmployeeID WHERE o.ShippedDate IS NULL ORDER BY o.OrderDate ASC;
