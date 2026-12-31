-- template_id: NW_W02
-- dataset_family: northwind
-- operation_type: INSERT
-- purpose: Insert new synthetic order detail line (composite PK)
-- is_synthetic_write: True
-- provenance: SYNTHETIC_WORKLOAD_DEFINITION
INSERT INTO `order details` (OrderID, ProductID, UnitPrice, Quantity, Discount) VALUES ({order_id}, {product_id}, {unit_price}, {quantity}, {discount});
