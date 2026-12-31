-- template_id: NW_W01
-- dataset_family: northwind
-- operation_type: INSERT
-- purpose: Insert new synthetic order
-- is_synthetic_write: True
-- provenance: SYNTHETIC_WORKLOAD_DEFINITION
INSERT INTO orders (CustomerID, EmployeeID, OrderDate, ShipVia, Freight, ShipCountry) VALUES ({customer_id}, {employee_id}, {order_date}, {shipper_id}, {freight}, {ship_country});
