-- template_id: NW_W05
-- dataset_family: northwind
-- operation_type: UPDATE
-- purpose: Update product UnitsInStock and UnitPrice
-- is_synthetic_write: True
-- provenance: SYNTHETIC_WORKLOAD_DEFINITION
UPDATE products SET UnitsInStock = {units_in_stock}, UnitPrice = {unit_price} WHERE ProductID = {product_id};
