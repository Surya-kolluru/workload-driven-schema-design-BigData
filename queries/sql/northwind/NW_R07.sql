-- template_id: NW_R07
-- dataset_family: northwind
-- operation_type: SELECT
-- purpose: Employee assigned territories and regions
-- is_synthetic_write: False
-- provenance: SYNTHETIC_WORKLOAD_DEFINITION
SELECT e.EmployeeID, e.LastName, t.TerritoryID, t.TerritoryDescription, r.RegionDescription FROM employees e JOIN employeeterritories et ON e.EmployeeID = et.EmployeeID JOIN territories t ON et.TerritoryID = t.TerritoryID JOIN region r ON t.RegionID = r.RegionID WHERE e.EmployeeID = {employee_id} ORDER BY t.TerritoryID;
