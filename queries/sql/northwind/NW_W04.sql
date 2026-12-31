-- template_id: NW_W04
-- dataset_family: northwind
-- operation_type: UPDATE
-- purpose: Update order details Quantity and Discount (composite PK)
-- is_synthetic_write: True
-- provenance: SYNTHETIC_WORKLOAD_DEFINITION
UPDATE `order details` SET Quantity = {quantity}, Discount = {discount} WHERE OrderID = {order_id} AND ProductID = {product_id};
