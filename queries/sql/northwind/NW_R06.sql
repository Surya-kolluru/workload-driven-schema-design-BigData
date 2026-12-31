-- template_id: NW_R06
-- dataset_family: northwind
-- operation_type: SELECT
-- purpose: Employee self-referencing reporting hierarchy
-- is_synthetic_write: False
-- provenance: SYNTHETIC_WORKLOAD_DEFINITION
SELECT e.EmployeeID, e.LastName AS employee_name, e.ReportsTo, m.LastName AS manager_name FROM employees e LEFT JOIN employees m ON e.ReportsTo = m.EmployeeID ORDER BY e.EmployeeID;
