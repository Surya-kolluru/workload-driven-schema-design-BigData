-- template_id: NW_R01
-- dataset_family: northwind
-- operation_type: SELECT
-- purpose: Customer point lookup by CustomerID
-- is_synthetic_write: False
-- provenance: SYNTHETIC_WORKLOAD_DEFINITION
SELECT CustomerID, CompanyName, ContactName, City, Country FROM customers WHERE CustomerID = {customer_id};
