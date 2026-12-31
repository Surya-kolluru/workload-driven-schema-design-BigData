-- template_id: NW_W06
-- dataset_family: northwind
-- operation_type: UPDATE
-- purpose: Update customer ContactName
-- is_synthetic_write: True
-- provenance: SYNTHETIC_WORKLOAD_DEFINITION
UPDATE customers SET ContactName = {contact_name} WHERE CustomerID = {customer_id};
