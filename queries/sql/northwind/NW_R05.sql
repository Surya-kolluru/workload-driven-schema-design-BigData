-- template_id: NW_R05
-- dataset_family: northwind
-- operation_type: SELECT
-- purpose: Employee order fulfillment count and freight total
-- is_synthetic_write: False
-- provenance: SYNTHETIC_WORKLOAD_DEFINITION
SELECT e.EmployeeID, e.LastName, e.Title, COUNT(o.OrderID) AS order_cnt, SUM(o.Freight) AS total_freight FROM employees e JOIN orders o ON e.EmployeeID = o.EmployeeID WHERE e.EmployeeID = {employee_id} GROUP BY e.EmployeeID, e.LastName, e.Title;
