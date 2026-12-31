-- template_id: NW_R08
-- dataset_family: northwind
-- operation_type: SELECT
-- purpose: Orders shipped by shipper with freight aggregation
-- is_synthetic_write: False
-- provenance: SYNTHETIC_WORKLOAD_DEFINITION
SELECT s.ShipperID, s.CompanyName, COUNT(o.OrderID) AS shipped_orders, AVG(o.Freight) AS avg_freight FROM shippers s JOIN orders o ON s.ShipperID = o.ShipVia WHERE s.ShipperID = {shipper_id} GROUP BY s.ShipperID, s.CompanyName;
