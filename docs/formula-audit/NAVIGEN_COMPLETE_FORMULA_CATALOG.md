# Navigen Distribution Suite — Complete Formula Catalog

> **Audit Scope:** Source-code-based audit of all implemented calculations, equations, KPIs, and derived metrics across the Navigen Distribution Suite backend (`backend/app/`) and frontend (`src/`).
> **Audit Mode:** Read-only documentation. No application code, formulas, or database records were modified.
> **Total Formulas Documented:** 70

## Summary by Module

| Module | Total | Verified | Inconsistent | Questionable | Missing |
| --- | ---: | ---: | ---: | ---: | ---: |
| Inventory & Warehouse | 15 | 6 | 5 | 2 | 2 |
| Sell-In | 8 | 6 | 0 | 2 | 0 |
| Sell-Out | 6 | 4 | 1 | 0 | 1 |
| Financials | 14 | 9 | 3 | 2 | 0 |
| Targets & Achievement | 10 | 3 | 4 | 3 | 0 |
| Visits & Samples | 8 | 7 | 1 | 0 | 0 |
| Dashboards & Reports | 6 | 1 | 4 | 1 | 0 |
| OCR Documents | 3 | 3 | 0 | 0 | 0 |
| **TOTAL** | **70** | **39** | **18** | **10** | **3** |

---
## Module: Inventory & Warehouse

### INV-01: Package-to-Base Unit Conversion

- **Formula ID:** `INV-01`
- **Module:** Inventory & Warehouse
- **Metric name:** Package-to-Base Unit Conversion
- **Business definition:** Converts an entered packaging quantity into normalized base units.
- **Mathematical formula:** `Q_base = Q_pkg * conversion_factor`
- **Variable definitions:** Q_pkg: entered package quantity; conversion_factor: base units per package
- **Data source:** `product_packagings (id, product_id, conversion_factor, base_unit, is_default)`
- **Backend source reference:** `backend/app/services/inventory_service.py :: InventoryService.convert_to_base_units`
- **Frontend source reference:** `N/A (Backend-only conversion)`
- **Filters and exclusions:** Active packaging for product_id; falls back to is_default=True else 1:1 'unit'
- **Aggregation scope:** Line item / Movement
- **Time basis:** Transaction time
- **Unit and currency:** Base unit (Numeric 14,4)
- **Rounding and precision:** Decimal exact multiplication, 4 decimal places
- **Null and zero handling:** If no packaging found, defaults to 1:1 'unit'
- **Worked numerical example:** 10 boxes * 12 = 120 tablets
- **Related tests:** `backend/tests/test_phase2c_inventory.py`
- **Audit status:** **VERIFIED**

### INV-02: Available Stock Balance

- **Formula ID:** `INV-02`
- **Module:** Inventory & Warehouse
- **Metric name:** Available Stock Balance
- **Business definition:** Unreserved physical stock available for issue or transfer.
- **Mathematical formula:** `Available = quantity - reserved_quantity`
- **Variable definitions:** quantity: on-hand base units; reserved_quantity: reserved base units
- **Data source:** `stock_balances (quantity, reserved_quantity, base_unit)`
- **Backend source reference:** `backend/app/api/v1/inventory.py :: list_balances; InventoryService.record_issue / transfer_stock`
- **Frontend source reference:** `src/ui/pages/stock/index.tsx :: kpis.totalAvailable`
- **Filters and exclusions:** Excludes quantity <= 0 in list_balances; DB check quantity >= reserved_quantity
- **Aggregation scope:** Warehouse x Product x Batch
- **Time basis:** Real-time snapshot
- **Unit and currency:** Base unit
- **Rounding and precision:** Decimal Numeric(14,4)
- **Null and zero handling:** DB defaults both to 0.0000; check constraint prevents negative
- **Worked numerical example:** 500 - 50 = 450 units
- **Related tests:** `backend/tests/test_phase2c_inventory.py`
- **Audit status:** **VERIFIED**

### INV-03: Stock Receipt Balance Mutation

- **Formula ID:** `INV-03`
- **Module:** Inventory & Warehouse
- **Metric name:** Stock Receipt Balance Mutation
- **Business definition:** Increases warehouse stock balance on receipt and maintains batchless aggregate row.
- **Mathematical formula:** `Bal_batch' = Bal_batch + Q_base; Bal_agg' = Bal_agg + Q_base (if batch_id != NULL)`
- **Variable definitions:** Bal_batch: batch balance; Bal_agg: batch_id=NULL aggregate balance; Q_base: base units
- **Data source:** `stock_balances, stock_movements (movement_type='receipt')`
- **Backend source reference:** `backend/app/services/inventory_service.py :: InventoryService.record_receipt`
- **Frontend source reference:** `src/ui/pages/stock/components/StockActionModal.tsx`
- **Filters and exclusions:** Active warehouse & active product; idempotency_key dedup
- **Aggregation scope:** Warehouse x Product x Batch (+ batchless row)
- **Time basis:** created_at (UTC)
- **Unit and currency:** Base unit
- **Rounding and precision:** Decimal Numeric(14,4)
- **Null and zero handling:** Creates zero-balance row if missing
- **Worked numerical example:** Receive 100 units Batch B1 -> B1=100, batchless=100
- **Related tests:** `backend/tests/test_phase2c_inventory.py`
- **Audit status:** **VERIFIED**

### INV-04: Stock Issue Balance Mutation

- **Formula ID:** `INV-04`
- **Module:** Inventory & Warehouse
- **Metric name:** Stock Issue Balance Mutation
- **Business definition:** Deducts warehouse stock on issue and records negative ledger movement.
- **Mathematical formula:** `Bal_batch' = Bal_batch - Q_base; Bal_agg' = max(0, Bal_agg - Q_base); Movement.quantity = -Q_base`
- **Variable definitions:** Q_base: issued base units; Bal_batch: source batch balance
- **Data source:** `stock_balances, stock_movements (movement_type='issue')`
- **Backend source reference:** `backend/app/services/inventory_service.py :: InventoryService.record_issue`
- **Frontend source reference:** `src/ui/pages/stock/components/StockActionModal.tsx`
- **Filters and exclusions:** Rejects expired batch (expiry_date <= today) and available < Q_base
- **Aggregation scope:** Warehouse x Product x Batch
- **Time basis:** created_at (UTC)
- **Unit and currency:** Base unit
- **Rounding and precision:** Decimal Numeric(14,4)
- **Null and zero handling:** Clamps aggregate row at 0 via max(0, ...); raises 400 if insufficient
- **Worked numerical example:** Issue 30 from 100 -> 70; movement=-30
- **Related tests:** `backend/tests/test_phase2c_inventory.py`
- **Audit status:** **VERIFIED**

### INV-05: Inter-Warehouse Stock Transfer

- **Formula ID:** `INV-05`
- **Module:** Inventory & Warehouse
- **Metric name:** Inter-Warehouse Stock Transfer
- **Business definition:** Moves stock atomically from source to destination warehouse with dual movement entries.
- **Mathematical formula:** `Src' = Src - Q_base; Dst' = Dst + Q_base; Out_Mvt = -Q_base; In_Mvt = +Q_base`
- **Variable definitions:** Src/Dst: source & destination StockBalance; Q_base: transferred base units
- **Data source:** `stock_balances, stock_movements (movement_type='transfer'), warehouse_transfers`
- **Backend source reference:** `backend/app/services/inventory_service.py :: InventoryService.transfer_stock`
- **Frontend source reference:** `src/ui/pages/stock/components/StockActionModal.tsx`
- **Filters and exclusions:** Src != Dst; active warehouses; batch not expired; available >= Q_base
- **Aggregation scope:** Source WH -> Destination WH
- **Time basis:** posted_at (UTC)
- **Unit and currency:** Base unit
- **Rounding and precision:** Decimal Numeric(14,4)
- **Null and zero handling:** Deadlock-free UUID sort lock; creates Dst row if missing
- **Worked numerical example:** Transfer 40 WH1->WH2: WH1-=40, WH2+=40
- **Related tests:** `backend/tests/test_phase2c_inventory.py`
- **Audit status:** **VERIFIED**

### INV-06: Stock Adjustment Difference

- **Formula ID:** `INV-06`
- **Module:** Inventory & Warehouse
- **Metric name:** Stock Adjustment Difference
- **Business definition:** Adjusts balance to physical count and logs signed delta movement.
- **Mathematical formula:** `diff = new_quantity - previous_quantity; Bal' = new_quantity; Bal_agg' = max(0, Bal_agg + diff)`
- **Variable definitions:** new_quantity: target count; previous_quantity: current StockBalance.quantity
- **Data source:** `stock_balances, stock_movements (movement_type='adjustment')`
- **Backend source reference:** `backend/app/services/inventory_service.py :: InventoryService.adjust_stock`
- **Frontend source reference:** `src/ui/pages/stock/components/StockActionModal.tsx`
- **Filters and exclusions:** Admin or BUM only; diff != 0; mandatory reason
- **Aggregation scope:** Warehouse x Product x Batch
- **Time basis:** created_at (UTC)
- **Unit and currency:** Base unit
- **Rounding and precision:** Decimal Numeric(14,4)
- **Null and zero handling:** Rejects diff == 0 with 400
- **Worked numerical example:** Previous=100, New=85 -> diff=-15
- **Related tests:** `backend/tests/test_phase2c_inventory.py`
- **Audit status:** **VERIFIED**

### INV-07: Stock Movement Reversal

- **Formula ID:** `INV-07`
- **Module:** Inventory & Warehouse
- **Metric name:** Stock Movement Reversal
- **Business definition:** Reverses a posted movement via inverse movement without deleting history.
- **Mathematical formula:** `inverse_qty = -orig.quantity; Dst' -= orig.quantity; Src' += |orig.quantity|`
- **Variable definitions:** orig.quantity: signed original movement quantity
- **Data source:** `stock_movements (is_reversed, reversal_movement_id, reversed_movement_id), stock_balances`
- **Backend source reference:** `backend/app/services/inventory_service.py :: InventoryService.reverse_movement`
- **Frontend source reference:** `N/A (Admin API)`
- **Filters and exclusions:** Admin only; excludes already reversed or reversal movements
- **Aggregation scope:** Movement x Warehouse x Product x Batch
- **Time basis:** created_at (UTC)
- **Unit and currency:** Base unit
- **Rounding and precision:** Decimal Numeric(14,4)
- **Null and zero handling:** Does NOT sync batch_id=None aggregate row (defect)
- **Worked numerical example:** Reverse +100 receipt -> -100 reversal movement
- **Related tests:** `backend/tests/test_phase2c_inventory.py`
- **Audit status:** **QUESTIONABLE**

### INV-08: Inventory Ledger Reconciliation

- **Formula ID:** `INV-08`
- **Module:** Inventory & Warehouse
- **Metric name:** Inventory Ledger Reconciliation
- **Business definition:** Compares ledger-derived balance against materialized StockBalance.
- **Mathematical formula:** `Ledger = SUM(|qty| where dst=wh AND qty>0) - SUM(|qty| where src=wh AND qty<0); Diff = Materialized - Ledger`
- **Variable definitions:** Ledger: net sum of StockMovement; Materialized: StockBalance.quantity
- **Data source:** `stock_movements, stock_balances`
- **Backend source reference:** `backend/app/services/inventory_service.py :: InventoryService.reconcile_ledger`
- **Frontend source reference:** `N/A (Admin API)`
- **Filters and exclusions:** Balanced if |Diff| < 0.0001; includes batch_id=None rows & positive Sell-In issue movements (defect)
- **Aggregation scope:** Warehouse x Product x Batch
- **Time basis:** All-time
- **Unit and currency:** Base unit
- **Rounding and precision:** Decimal Numeric(14,4), tolerance 0.0001
- **Null and zero handling:** Missing ledger key defaults to 0
- **Worked numerical example:** In=100, Out=30 -> Ledger=70; Mat=70 -> Diff=0
- **Related tests:** `backend/tests/test_phase2c_inventory.py`
- **Audit status:** **INCONSISTENT**

### INV-09: Warehouse Total Units Stored

- **Formula ID:** `INV-09`
- **Module:** Inventory & Warehouse
- **Metric name:** Warehouse Total Units Stored
- **Business definition:** Total units stored in a warehouse displayed on Warehouses page.
- **Mathematical formula:** `Total_Units = SUM(StockBalance.quantity) WHERE warehouse_id = wh.id`
- **Variable definitions:** StockBalance.quantity across all rows for warehouse
- **Data source:** `stock_balances (warehouse_id, quantity, batch_id)`
- **Backend source reference:** `backend/app/services/inventory_service.py :: WarehouseService.list_warehouses / get_warehouse_detail`
- **Frontend source reference:** `src/ui/pages/warehouses/index.tsx :: currentStockUnits`
- **Filters and exclusions:** No filter on batch_id IS NOT NULL -> double-counts batched stock
- **Aggregation scope:** Warehouse
- **Time basis:** Real-time snapshot
- **Unit and currency:** Base unit
- **Rounding and precision:** Decimal
- **Null and zero handling:** COALESCE(..., 0)
- **Worked numerical example:** 100 batched units -> batch row (100) + agg row (100) = 200
- **Related tests:** `None`
- **Audit status:** **INCONSISTENT**

### INV-10: Product Total Stock Summary

- **Formula ID:** `INV-10`
- **Module:** Inventory & Warehouse
- **Metric name:** Product Total Stock Summary
- **Business definition:** Total stock of a product across accessible warehouses.
- **Mathematical formula:** `Total_Stock = SUM(StockBalance.quantity) WHERE product_id = pid`
- **Variable definitions:** StockBalance.quantity across accessible warehouses
- **Data source:** `stock_balances (product_id, warehouse_id, quantity, reserved_quantity)`
- **Backend source reference:** `backend/app/api/v1/inventory.py :: get_product_stock_summary`
- **Frontend source reference:** `N/A`
- **Filters and exclusions:** No filter on batch_id IS NOT NULL -> double-counts batched stock
- **Aggregation scope:** Product x Warehouse
- **Time basis:** Real-time snapshot
- **Unit and currency:** Base unit
- **Rounding and precision:** Decimal
- **Null and zero handling:** Defaults to 0
- **Worked numerical example:** 100 batched units -> 200 reported
- **Related tests:** `None`
- **Audit status:** **INCONSISTENT**

### INV-11: Batch Expiry & Low Stock Classification

- **Formula ID:** `INV-11`
- **Module:** Inventory & Warehouse
- **Metric name:** Batch Expiry & Low Stock Classification
- **Business definition:** Classifies stock balance into expired, expiring_soon/near_expiry, low_stock, or healthy.
- **Mathematical formula:** `list_balances: (exp - today).days <= 0 -> expired; <= 90 -> expiring_soon; report: exp < today -> expired`
- **Variable definitions:** exp: Batch.expiry_date; today: current date
- **Data source:** `batches (expiry_date), stock_balances (min_threshold, quantity, reserved_quantity)`
- **Backend source reference:** `backend/app/api/v1/inventory.py :: list_balances vs backend/app/services/report_service.py :: get_inventory_report`
- **Frontend source reference:** `src/ui/pages/stock/index.tsx`
- **Filters and exclusions:** Boundary mismatch on exp == today; list_balances skips low_stock if batch has expiry_date
- **Aggregation scope:** Batch / StockBalance
- **Time basis:** Date.today()
- **Unit and currency:** Days / Status
- **Rounding and precision:** Integer days
- **Null and zero handling:** If no expiry_date, checks min_threshold > 0
- **Worked numerical example:** exp == today -> 'expired' in list_balances, 'near_expiry' in Inventory Report
- **Related tests:** `backend/tests/test_phase2c_inventory.py`
- **Audit status:** **INCONSISTENT**

### INV-12: Warehouse Utilization Percentage

- **Formula ID:** `INV-12`
- **Module:** Inventory & Warehouse
- **Metric name:** Warehouse Utilization Percentage
- **Business definition:** Percentage of warehouse capacity currently occupied.
- **Mathematical formula:** `Utilization % = round((totalStoredUnits / totalCapacity) * 100)`
- **Variable definitions:** totalStoredUnits: sum of currentStockUnits; totalCapacity: sum of capacityUnits
- **Data source:** `warehouses (capacity_units), stock_balances`
- **Backend source reference:** `N/A (Frontend-only calculation)`
- **Frontend source reference:** `src/ui/pages/warehouses/index.tsx :: kpis.utilizationRate`
- **Filters and exclusions:** Defaults capacityUnits=0 to 10000; uses double-counted total_units_stored
- **Aggregation scope:** All visible warehouses
- **Time basis:** Real-time snapshot
- **Unit and currency:** Percentage (%)
- **Rounding and precision:** Math.round integer %
- **Null and zero handling:** If totalCapacity == 0 returns 0
- **Worked numerical example:** 2000 stored / 10000 cap = 20%
- **Related tests:** `None`
- **Audit status:** **QUESTIONABLE**

### INV-13: Available Warehouse Capacity

- **Formula ID:** `INV-13`
- **Module:** Inventory & Warehouse
- **Metric name:** Available Warehouse Capacity
- **Business definition:** Remaining unused storage capacity in a warehouse.
- **Mathematical formula:** `Not Implemented`
- **Variable definitions:** N/A
- **Data source:** `warehouses (capacity_units)`
- **Backend source reference:** `Not Implemented`
- **Frontend source reference:** `Not Implemented`
- **Filters and exclusions:** N/A
- **Aggregation scope:** Warehouse
- **Time basis:** N/A
- **Unit and currency:** Units
- **Rounding and precision:** N/A
- **Null and zero handling:** N/A
- **Worked numerical example:** N/A
- **Related tests:** `None`
- **Audit status:** **MISSING**

### INV-14: Quarantined & Damaged Stock Balance

- **Formula ID:** `INV-14`
- **Module:** Inventory & Warehouse
- **Metric name:** Quarantined & Damaged Stock Balance
- **Business definition:** Total stock in quarantined or damaged batches.
- **Mathematical formula:** `Not Implemented (Batch.status='quarantined'|'damaged' exists in schema, not aggregated)`
- **Variable definitions:** N/A
- **Data source:** `batches (status), stock_balances (quantity)`
- **Backend source reference:** `Not Implemented`
- **Frontend source reference:** `Not Implemented`
- **Filters and exclusions:** N/A
- **Aggregation scope:** Warehouse / Company
- **Time basis:** N/A
- **Unit and currency:** Base unit
- **Rounding and precision:** N/A
- **Null and zero handling:** N/A
- **Worked numerical example:** N/A
- **Related tests:** `None`
- **Audit status:** **MISSING**

### INV-15: Frontend Stock Page KPIs & Derived Sell-Through

- **Formula ID:** `INV-15`
- **Module:** Inventory & Warehouse
- **Metric name:** Frontend Stock Page KPIs & Derived Sell-Through
- **Business definition:** Stock page summary KPIs and product card sell-in/sell-out estimates.
- **Mathematical formula:** `totalAvailable = SUM(available_quantity); sell_in = round(tot*0.72); sell_out = round(tot*0.52); sell_through = 72%`
- **Variable definitions:** balances: first 100 rows from /inventory/balances (includes both batch & batchless rows)
- **Data source:** `/api/v1/inventory/balances (stock_balances)`
- **Backend source reference:** `N/A (Frontend-only)`
- **Frontend source reference:** `src/ui/pages/stock/index.tsx :: kpis, groupedProducts`
- **Filters and exclusions:** Double-counts batched rows; hardcoded 0.72 / 0.52 / 72% mock ratios
- **Aggregation scope:** Page 1 (max 100 rows)
- **Time basis:** Real-time
- **Unit and currency:** Units / %
- **Rounding and precision:** JS Number / Math.round
- **Null and zero handling:** Defaults empty totalUnits to 12000
- **Worked numerical example:** 100 batched units -> totalAvailable=200; sell_in=144
- **Related tests:** `None`
- **Audit status:** **INCONSISTENT**

---
## Module: Sell-In

### SI-01: Sell-In Order Line Total

- **Formula ID:** `SI-01`
- **Module:** Sell-In
- **Metric name:** Sell-In Order Line Total
- **Business definition:** Gross monetary value of an order line before order-level discount.
- **Mathematical formula:** `line_total = round(ordered_package_quantity * unit_price, 2)`
- **Variable definitions:** ordered_package_quantity: boxes/packs ordered; unit_price: agreed price per package
- **Data source:** `sell_in_order_lines (ordered_package_quantity, unit_price, line_total)`
- **Backend source reference:** `backend/app/services/sell_in_service.py :: SellInService.create_order`
- **Frontend source reference:** `src/ui/pages/sell-in/components/CreateSalesOrderDrawer.tsx`
- **Filters and exclusions:** ordered_package_quantity > 0; unit_price >= 0 (falls back to active ProductPrice)
- **Aggregation scope:** Order Line
- **Time basis:** order_date
- **Unit and currency:** EGP
- **Rounding and precision:** Decimal rounded to 2 decimals
- **Null and zero handling:** If no active ProductPrice, defaults to 0.00
- **Worked numerical example:** 10 boxes * 150.00 EGP = 1,500.00 EGP
- **Related tests:** `backend/tests/test_phase2f_sell_in.py`
- **Audit status:** **VERIFIED**

### SI-02: Sell-In Order Subtotal, Discount & Total

- **Formula ID:** `SI-02`
- **Module:** Sell-In
- **Metric name:** Sell-In Order Subtotal, Discount & Total
- **Business definition:** Order net total after percentage or fixed discount.
- **Mathematical formula:** `subtotal = SUM(line_total); disc = round(subtotal * pct/100, 2) or fixed; total = max(0, subtotal - disc)`
- **Variable definitions:** subtotal: sum of line_total; disc: discount_amount; pct: discount_value
- **Data source:** `sell_in_orders (subtotal, discount_type, discount_value, discount_amount, total_amount)`
- **Backend source reference:** `backend/app/services/sell_in_service.py :: SellInService.create_order`
- **Frontend source reference:** `src/ui/pages/sell-in/components/CreateSalesOrderDrawer.tsx`
- **Filters and exclusions:** pct in [0,100]; fixed <= subtotal
- **Aggregation scope:** Order
- **Time basis:** order_date
- **Unit and currency:** EGP
- **Rounding and precision:** Decimal 2 decimals
- **Null and zero handling:** discount_type='none' -> 0.00; total floored at 0.00
- **Worked numerical example:** Subtotal 10,000, 10% disc = 1,000 -> Total = 9,000.00 EGP
- **Related tests:** `backend/tests/test_phase2f_sell_in.py`
- **Audit status:** **VERIFIED**

### SI-03: Remaining Dispatch Quantity

- **Formula ID:** `SI-03`
- **Module:** Sell-In
- **Metric name:** Remaining Dispatch Quantity
- **Business definition:** Undispatched base-unit quantity remaining on a sales order line.
- **Mathematical formula:** `remaining_dispatch = max(0, ordered_quantity - dispatched_quantity)`
- **Variable definitions:** ordered_quantity: base units ordered; dispatched_quantity: base units dispatched
- **Data source:** `sell_in_order_lines (ordered_quantity, dispatched_quantity)`
- **Backend source reference:** `backend/app/services/sell_in_service.py :: SellInService._enrich_order / dispatch_stock`
- **Frontend source reference:** `src/ui/pages/sell-in/components/SalesOrderDetailDrawer.tsx`
- **Filters and exclusions:** DB constraint dispatched_quantity <= ordered_quantity
- **Aggregation scope:** Order Line
- **Time basis:** Real-time
- **Unit and currency:** Base unit
- **Rounding and precision:** Decimal Numeric(12,4)
- **Null and zero handling:** Floored at 0.0000
- **Worked numerical example:** 120 ordered - 80 dispatched = 40 remaining
- **Related tests:** `backend/tests/test_phase2f_sell_in.py`
- **Audit status:** **VERIFIED**

### SI-04: Order Line Delivered Quantity

- **Formula ID:** `SI-04`
- **Module:** Sell-In
- **Metric name:** Order Line Delivered Quantity
- **Business definition:** Cumulative confirmed delivered base units across all dispatches for an order line.
- **Mathematical formula:** `order_line.delivered_quantity = SUM(SellInDispatchLine.delivered_quantity) WHERE order_line_id = line.id`
- **Variable definitions:** SellInDispatchLine.delivered_quantity: confirmed delivered qty per dispatch line
- **Data source:** `sell_in_dispatch_lines, sell_in_order_lines`
- **Backend source reference:** `backend/app/services/sell_in_service.py :: SellInService.confirm_delivery`
- **Frontend source reference:** `src/ui/pages/sell-in/components/SalesOrderDetailDrawer.tsx`
- **Filters and exclusions:** Aggregates all dispatch lines for order_line_id
- **Aggregation scope:** Order Line
- **Time basis:** confirmed_at
- **Unit and currency:** Base unit
- **Rounding and precision:** Decimal Numeric(12,4)
- **Null and zero handling:** COALESCE(..., 0)
- **Worked numerical example:** Dispatch1=50 + Dispatch2=40 = 90 delivered
- **Related tests:** `backend/tests/test_phase2f_sell_in.py`
- **Audit status:** **VERIFIED**

### SI-05: Dispatch Delivery Acceptance Guard

- **Formula ID:** `SI-05`
- **Module:** Sell-In
- **Metric name:** Dispatch Delivery Acceptance Guard
- **Business definition:** Validates that delivered, shortage, and damaged quantities do not exceed dispatched quantity.
- **Mathematical formula:** `delivered_quantity + shortage_quantity + damaged_quantity <= dispatch_line.quantity`
- **Variable definitions:** quantity: dispatched base units
- **Data source:** `sell_in_dispatch_lines (quantity, delivered_quantity, shortage_quantity, damaged_quantity)`
- **Backend source reference:** `backend/app/services/sell_in_service.py :: SellInService.confirm_delivery`
- **Frontend source reference:** `src/ui/pages/sell-in/components/SalesOrderDetailDrawer.tsx`
- **Filters and exclusions:** Rejects if sum > dispatched quantity (400)
- **Aggregation scope:** Dispatch Line
- **Time basis:** confirmed_at
- **Unit and currency:** Base unit
- **Rounding and precision:** Decimal Numeric(12,4)
- **Null and zero handling:** Defaults shortage/damaged to 0.0000
- **Worked numerical example:** Dispatched 100: 95 delivered + 3 shortage + 2 damaged = 100 <= 100
- **Related tests:** `backend/tests/test_phase2f_sell_in.py`
- **Audit status:** **VERIFIED**

### SI-06: Sell-In Workspace Summary KPIs

- **Formula ID:** `SI-06`
- **Module:** Sell-In
- **Metric name:** Sell-In Workspace Summary KPIs
- **Business definition:** Total revenue and unit counts for the Sell-In page.
- **Mathematical formula:** `total_revenue_egp = SUM(total_amount) WHERE status != 'cancelled'; units = SUM(ordered/dispatched/delivered)`
- **Variable definitions:** All non-cancelled SellInOrder records in date range
- **Data source:** `sell_in_orders (status, total_amount, order_date), sell_in_order_lines`
- **Backend source reference:** `backend/app/services/sell_in_service.py :: SellInService.get_summary_kpis`
- **Frontend source reference:** `src/ui/pages/sell-in/components/SellInMetrics.tsx`
- **Filters and exclusions:** Excludes 'cancelled', but INCLUDES 'draft', 'pending', and 'rejected' orders
- **Aggregation scope:** Accessible reps / Date range
- **Time basis:** order_date
- **Unit and currency:** EGP / Base unit
- **Rounding and precision:** Decimal
- **Null and zero handling:** Defaults to 0.00
- **Worked numerical example:** Approved 50k + Pending 20k + Rejected 10k = 80k EGP
- **Related tests:** `backend/tests/test_phase2f_sell_in.py`
- **Audit status:** **QUESTIONABLE**

### SI-07: Invoice-Eligible Delivered Quantity

- **Formula ID:** `SI-07`
- **Module:** Sell-In
- **Metric name:** Invoice-Eligible Delivered Quantity
- **Business definition:** Confirmed delivered quantity not yet allocated to any non-voided invoice.
- **Mathematical formula:** `remaining_invoicable = dispatch_line.delivered_quantity - SUM(InvoiceDeliveryAllocation.allocated_quantity WHERE Invoice.status != 'voided')`
- **Variable definitions:** delivered_quantity: confirmed delivered; allocated_quantity: previously invoiced
- **Data source:** `sell_in_dispatch_lines, sell_in_dispatches, invoice_delivery_allocations, invoices`
- **Backend source reference:** `backend/app/services/invoice_service.py :: InvoiceService.list_uninvoiced_deliveries / create_draft`
- **Frontend source reference:** `src/ui/pages/invoices-sell-in/index.tsx`
- **Filters and exclusions:** Dispatch status in ('partially_delivered','delivered'); excludes voided invoices
- **Aggregation scope:** Dispatch Line
- **Time basis:** dispatch_date
- **Unit and currency:** Base unit
- **Rounding and precision:** Decimal Numeric(12,4)
- **Null and zero handling:** COALESCE(..., 0)
- **Worked numerical example:** 100 delivered - 60 invoiced = 40 eligible
- **Related tests:** `backend/tests/test_phase2g_invoices.py`
- **Audit status:** **VERIFIED**

### SI-08: Sell-In Fulfillment Rate (Sales Report)

- **Formula ID:** `SI-08`
- **Module:** Sell-In
- **Metric name:** Sell-In Fulfillment Rate (Sales Report)
- **Business definition:** Percentage of ordered quantity that was delivered.
- **Mathematical formula:** `fulfillment_rate_pct = (SUM(delivered_quantity) / SUM(ordered_quantity_per_row)) * 100`
- **Variable definitions:** ordered_quantity_per_row: SellInOrderLine.ordered_quantity joined to each dispatch line
- **Data source:** `sell_in_dispatch_lines, sell_in_order_lines, sell_in_dispatches, sell_in_orders`
- **Backend source reference:** `backend/app/services/report_service.py :: get_sales_distribution_report`
- **Frontend source reference:** `src/ui/pages/reports/components/SalesPerformanceReport.tsx`
- **Filters and exclusions:** Double-counts ordered_quantity if an order line is split across multiple dispatches
- **Aggregation scope:** Filtered dispatches
- **Time basis:** dispatch_date
- **Unit and currency:** Percentage (%)
- **Rounding and precision:** Decimal
- **Null and zero handling:** Returns None if total_ordered_qty == 0
- **Worked numerical example:** 100 ordered split into 2 dispatches (60+40) -> 100 / 200 = 50% (bug)
- **Related tests:** `backend/tests/test_phase2j_reports.py`
- **Audit status:** **QUESTIONABLE**

---
## Module: Sell-Out

### SO-01: Sell-Out Transaction Gross Quantity & Value

- **Formula ID:** `SO-01`
- **Module:** Sell-Out
- **Metric name:** Sell-Out Transaction Gross Quantity & Value
- **Business definition:** Total base-unit quantity and recorded EGP value on a single sell-out transaction.
- **Mathematical formula:** `total_quantity = SUM(line.quantity); total_value_egp = SUM(line.total_value_egp) if any non-null else None`
- **Variable definitions:** line.quantity: base units; line.total_value_egp: nullable EGP value
- **Data source:** `sell_out_transactions, sell_out_lines`
- **Backend source reference:** `backend/app/services/sell_out_service.py :: SellOutService._enrich`
- **Frontend source reference:** `src/ui/pages/sell-out/components/SellOutTable.tsx`
- **Filters and exclusions:** Never fabricates EGP if all lines have total_value_egp IS NULL
- **Aggregation scope:** Transaction
- **Time basis:** sale_date / reporting_month
- **Unit and currency:** Base unit / EGP
- **Rounding and precision:** Decimal Numeric(14,4)
- **Null and zero handling:** Returns None for total_value_egp if all lines null
- **Worked numerical example:** Line1=50 (500 EGP) + Line2=30 (None) -> Qty=80, Val=500
- **Related tests:** `backend/tests/test_phase2e_sell_out.py`
- **Audit status:** **VERIFIED**

### SO-02: Remaining Returnable Sell-Out Quantity

- **Formula ID:** `SO-02`
- **Module:** Sell-Out
- **Metric name:** Remaining Returnable Sell-Out Quantity
- **Business definition:** Quantity on a sell-out sale line still eligible to be returned.
- **Mathematical formula:** `remaining_returnable = max(0, line.quantity - line.returned_quantity)`
- **Variable definitions:** line.quantity: original sold base units; returned_quantity: cumulative returned
- **Data source:** `sell_out_lines (quantity, returned_quantity)`
- **Backend source reference:** `backend/app/services/sell_out_service.py :: SellOutService._enrich / create_return`
- **Frontend source reference:** `src/ui/pages/returns/components/CreateReturnDrawer.tsx`
- **Filters and exclusions:** Rejects return > remaining_returnable (400)
- **Aggregation scope:** Sell-Out Line
- **Time basis:** Original sale_date & reporting_month
- **Unit and currency:** Base unit
- **Rounding and precision:** Decimal Numeric(14,4)
- **Null and zero handling:** Floored at 0
- **Worked numerical example:** Sold 100, returned 25 -> 75 remaining returnable
- **Related tests:** `backend/tests/test_phase2e_sell_out.py`
- **Audit status:** **VERIFIED**

### SO-03: Net Sell-Out Quantity & Value (Analytics)

- **Formula ID:** `SO-03`
- **Module:** Sell-Out
- **Metric name:** Net Sell-Out Quantity & Value (Analytics)
- **Business definition:** Gross sell-out minus returns attributed to the original sale period.
- **Mathematical formula:** `net_qty = gross_qty - ret_qty; net_egp = (gross_egp - ret_egp) if has_valid_egp else None`
- **Variable definitions:** gross: transaction_type='sale'; ret: transaction_type='return'
- **Data source:** `sell_out_transactions (transaction_type, sale_date, reporting_month), sell_out_lines`
- **Backend source reference:** `backend/app/services/sell_out_service.py :: SellOutAnalyticsService.get_summary_kpis`
- **Frontend source reference:** `src/ui/pages/sell-out/components/SellOutMetrics.tsx`
- **Filters and exclusions:** Returns inherit original sale_date & reporting_month; scoped by rep
- **Aggregation scope:** Filtered scope
- **Time basis:** sale_date / reporting_month
- **Unit and currency:** Base unit / EGP
- **Rounding and precision:** Decimal Numeric(14,4)
- **Null and zero handling:** Returns None for net_egp if no lines have recorded EGP
- **Worked numerical example:** Gross 500 (5,000 EGP) - Return 50 (500 EGP) = Net 450 (4,500 EGP)
- **Related tests:** `backend/tests/test_phase2e_sell_out.py`
- **Audit status:** **VERIFIED**

### SO-04: Sell-Out Breakdowns (Product/Distributor/WH/Rep/Territory)

- **Formula ID:** `SO-04`
- **Module:** Sell-Out
- **Metric name:** Sell-Out Breakdowns (Product/Distributor/WH/Rep/Territory)
- **Business definition:** Net sell-out quantity and value grouped by commercial dimension.
- **Mathematical formula:** `dim_net_qty = SUM(sale.qty) - SUM(return.qty); dim_net_egp = SUM(sale.egp) - SUM(return.egp)`
- **Variable definitions:** Grouped by Product, Distributor, DistributorWarehouse, Rep, or Territory
- **Data source:** `sell_out_transactions, sell_out_lines`
- **Backend source reference:** `backend/app/services/sell_out_service.py :: SellOutAnalyticsService.breakdown_by_*`
- **Frontend source reference:** `src/ui/pages/sell-out/components/AreaAggregationView.tsx`
- **Filters and exclusions:** Same scope & date filters as SO-03; sorted descending by net_quantity
- **Aggregation scope:** Product / Distributor / Warehouse / Rep / Territory
- **Time basis:** sale_date / reporting_month
- **Unit and currency:** Base unit / EGP
- **Rounding and precision:** Decimal Numeric(14,4)
- **Null and zero handling:** Returns None for total_value_egp if no valid EGP in group
- **Worked numerical example:** Dist A: 300 sale - 20 return = 280 net
- **Related tests:** `backend/tests/test_phase2e_sell_out.py`
- **Audit status:** **VERIFIED**

### SO-05: Admin Dashboard Sell-Out KPI

- **Formula ID:** `SO-05`
- **Module:** Sell-Out
- **Metric name:** Admin Dashboard Sell-Out KPI
- **Business definition:** Net secondary sales EGP and quantity on Admin Dashboard.
- **Mathematical formula:** `line_val = COALESCE(total_value_egp, quantity * COALESCE(unit_price, 0)); net = sale - return`
- **Variable definitions:** quantity: base units; unit_price: SellOutLine.unit_price
- **Data source:** `sell_out_transactions, sell_out_lines`
- **Backend source reference:** `backend/app/services/admin_dashboard_service.py :: calculate_sell_out_kpi`
- **Frontend source reference:** `src/ui/pages/home/components/AdminDashboard.tsx`
- **Filters and exclusions:** Inconsistent with SO-03 (falls back to quantity*unit_price when total_value_egp is NULL)
- **Aggregation scope:** Company-wide
- **Time basis:** sale_date
- **Unit and currency:** EGP / Base unit
- **Rounding and precision:** Decimal -> float
- **Null and zero handling:** COALESCE(..., 0.00)
- **Worked numerical example:** Line with total_value_egp=NULL, qty=10, price=50 -> 500 EGP here, NULL in SO-03
- **Related tests:** `backend/tests/test_admin_dashboard.py`
- **Audit status:** **INCONSISTENT**

### SO-06: Sell-Through %, In-Market Stock & Distributor Stock Balance

- **Formula ID:** `SO-06`
- **Module:** Sell-Out
- **Metric name:** Sell-Through %, In-Market Stock & Distributor Stock Balance
- **Business definition:** Ratio of sell-out to sell-in and estimated distributor on-hand inventory.
- **Mathematical formula:** `Not Implemented in Backend (Mocked in StockPage: sell_in=0.72*tot, sell_out=0.52*tot, sell_through=72%)`
- **Variable definitions:** N/A
- **Data source:** `N/A`
- **Backend source reference:** `Not Implemented`
- **Frontend source reference:** `src/ui/pages/stock/index.tsx :: groupedProducts (hardcoded ratios)`
- **Filters and exclusions:** No backend distributor stock ledger exists
- **Aggregation scope:** Product
- **Time basis:** N/A
- **Unit and currency:** Units / %
- **Rounding and precision:** N/A
- **Null and zero handling:** N/A
- **Worked numerical example:** N/A
- **Related tests:** `None`
- **Audit status:** **MISSING**

---
## Module: Financials

### FIN-01: Invoice Line Subtotal, Discount, Tax & Total

- **Formula ID:** `FIN-01`
- **Module:** Financials
- **Metric name:** Invoice Line Subtotal, Discount, Tax & Total
- **Business definition:** Computes line-level financial amounts from invoiced packages and agreed order price.
- **Mathematical formula:** `sub = round(pkg_qty * unit_price, 2); taxable = sub - disc; tax = round(taxable * rate/100, 2); tot = taxable + tax`
- **Variable definitions:** pkg_qty: invoiced_package_quantity; unit_price: snapshot from SellInOrderLine; disc: line_discount
- **Data source:** `invoice_lines (invoiced_package_quantity, unit_price, line_subtotal, line_discount, tax_amount, line_total)`
- **Backend source reference:** `backend/app/services/invoice_service.py :: InvoiceService.create_draft`
- **Frontend source reference:** `src/ui/pages/invoices-sell-in/index.tsx`
- **Filters and exclusions:** disc in [0, sub]; tax_rate in [0, 100]; default tax_rate=0
- **Aggregation scope:** Invoice Line
- **Time basis:** issue_date
- **Unit and currency:** EGP
- **Rounding and precision:** Decimal 2 decimals
- **Null and zero handling:** Zero tax_rate -> tax=0.00
- **Worked numerical example:** 10 * 100 = 1000; disc=50 -> taxable=950; 14% tax=133 -> tot=1083.00
- **Related tests:** `backend/tests/test_phase2g_invoices.py`
- **Audit status:** **VERIFIED**

### FIN-02: Invoice Header Totals

- **Formula ID:** `FIN-02`
- **Module:** Financials
- **Metric name:** Invoice Header Totals
- **Business definition:** Aggregates line-level subtotals, discounts, taxable base, taxes, and grand total.
- **Mathematical formula:** `subtotal = SUM(line_sub); discount = SUM(line_disc); taxable = subtotal - discount; tax = SUM(line_tax); total = taxable + tax`
- **Variable definitions:** Header sums over all InvoiceLine rows of the Invoice
- **Data source:** `invoices (subtotal, discount_amount, taxable_amount, tax_amount, total_amount)`
- **Backend source reference:** `backend/app/services/invoice_service.py :: InvoiceService.create_draft`
- **Frontend source reference:** `src/ui/pages/invoices-sell-in/index.tsx`
- **Filters and exclusions:** All fields >= 0 enforced by DB CheckConstraints
- **Aggregation scope:** Invoice
- **Time basis:** issue_date
- **Unit and currency:** EGP
- **Rounding and precision:** Decimal Numeric(14,2)
- **Null and zero handling:** Initializes credited_amount=0.00, remaining_receivable=total_amount
- **Worked numerical example:** Line1 1083 + Line2 500 = Total 1,583.00 EGP
- **Related tests:** `backend/tests/test_phase2g_invoices.py`
- **Audit status:** **VERIFIED**

### FIN-03: Credit Note Line & Tax Calculation

- **Formula ID:** `FIN-03`
- **Module:** Financials
- **Metric name:** Credit Note Line & Tax Calculation
- **Business definition:** Calculates credited subtotal and proportionate tax for a credit note line.
- **Mathematical formula:** `line_sub = round(cred_pkg_qty * inv_line.unit_price, 2); line_tax = round(line_sub * (inv_line.tax_amount / inv_line.line_subtotal), 2)`
- **Variable definitions:** cred_pkg_qty: credited packages; inv_line.unit_price: original unit price
- **Data source:** `credit_note_lines, credit_notes, invoice_lines`
- **Backend source reference:** `backend/app/services/invoice_service.py :: InvoiceService.create_credit_note`
- **Frontend source reference:** `src/ui/pages/invoices-sell-in/index.tsx`
- **Filters and exclusions:** Ignores inv_line.line_discount when computing line_sub and divides tax by line_subtotal instead of taxable
- **Aggregation scope:** Credit Note Line
- **Time basis:** issue_date
- **Unit and currency:** EGP
- **Rounding and precision:** Decimal 2 decimals
- **Null and zero handling:** If inv_line.tax_amount == 0 -> line_tax = 0.00
- **Worked numerical example:** If inv_line had 10% discount, crediting full qty exceeds remaining line_total
- **Related tests:** `backend/tests/test_phase2g_invoices.py`
- **Audit status:** **QUESTIONABLE**

### FIN-04: Invoice Line Remaining Creditable Qty & Amount

- **Formula ID:** `FIN-04`
- **Module:** Financials
- **Metric name:** Invoice Line Remaining Creditable Qty & Amount
- **Business definition:** Remaining quantity and amount on an invoice line available for future credit notes.
- **Mathematical formula:** `rem_qty = invoiced_quantity - credited_quantity; rem_amt = line_total - credited_amount`
- **Variable definitions:** invoiced_quantity/line_total: original; credited_*: cumulative approved credits
- **Data source:** `invoice_lines (invoiced_quantity, credited_quantity, line_total, credited_amount)`
- **Backend source reference:** `backend/app/services/invoice_service.py :: InvoiceService._enrich_invoice`
- **Frontend source reference:** `N/A`
- **Filters and exclusions:** Raises FinancialIntegrityError (409) if either is negative
- **Aggregation scope:** Invoice Line
- **Time basis:** Real-time
- **Unit and currency:** Base unit / EGP
- **Rounding and precision:** Decimal
- **Null and zero handling:** No silent clamping
- **Worked numerical example:** Line total 1000 - credited 250 = 750.00 EGP remaining
- **Related tests:** `backend/tests/test_phase2g_invoices.py`
- **Audit status:** **VERIFIED**

### FIN-05: Authoritative Remaining Invoice Receivable

- **Formula ID:** `FIN-05`
- **Module:** Financials
- **Metric name:** Authoritative Remaining Invoice Receivable
- **Business definition:** Unpaid, uncredited balance owed on an invoice. Approved credits deducted exactly once.
- **Mathematical formula:** `Remaining = total_amount - SUM(CreditNote.total_amount WHERE status='approved') - SUM(CashReceiptAllocation.allocated_amount WHERE CashReceipt.status='confirmed')`
- **Variable definitions:** total_amount: invoice total; approved credits; confirmed cash allocations
- **Data source:** `invoices, credit_notes, cash_receipt_allocations, cash_receipts`
- **Backend source reference:** `backend/app/services/financial_reconciliation_service.py :: FinancialReconciliationService.calculate_remaining_receivable / compute_invoice_financial_state`
- **Frontend source reference:** `src/ui/pages/cash-in/components/OutstandingInvoicesView.tsx`
- **Filters and exclusions:** Voided invoices -> 0.00; Draft invoices excluded from AR; raises 409 if < 0
- **Aggregation scope:** Invoice
- **Time basis:** Real-time
- **Unit and currency:** EGP
- **Rounding and precision:** Decimal Numeric(14,2)
- **Null and zero handling:** Strict non-negative guard; zero silent clamping
- **Worked numerical example:** 100,000 - 10,000 CN - 60,000 Cash = 30,000.00 EGP
- **Related tests:** `backend/tests/test_phase2g_invoices.py; test_phase2h_cash_in.py`
- **Audit status:** **VERIFIED**

### FIN-06: Authoritative Invoice Status Derivation

- **Formula ID:** `FIN-06`
- **Module:** Financials
- **Metric name:** Authoritative Invoice Status Derivation
- **Business definition:** Derives invoice status from remaining receivable, credits, and payments.
- **Mathematical formula:** `if rem==0: 'fully_credited' if cred==total else 'fully_paid'; elif paid>0: 'partially_paid'; elif cred>0: 'partially_credited'; else 'issued'`
- **Variable definitions:** rem: remaining_receivable; cred: approved_credit_amount; paid: confirmed_paid_amount
- **Data source:** `invoices (status, credited_amount, remaining_receivable)`
- **Backend source reference:** `backend/app/services/financial_reconciliation_service.py :: FinancialReconciliationService.reconcile_invoice`
- **Frontend source reference:** `src/ui/pages/invoices-sell-in/index.tsx`
- **Filters and exclusions:** Voided invoices remain 'voided' with remaining_receivable=0.00
- **Aggregation scope:** Invoice
- **Time basis:** Real-time
- **Unit and currency:** Status enum
- **Rounding and precision:** Exact Decimal comparison
- **Null and zero handling:** Preserves 'draft' if unissued
- **Worked numerical example:** 100k inv, 10k CN, 90k cash -> rem=0, cred<total -> 'fully_paid'
- **Related tests:** `backend/tests/test_phase2h_cash_in.py`
- **Audit status:** **VERIFIED**

### FIN-07: Cash Receipt Allocation Balance Validation

- **Formula ID:** `FIN-07`
- **Module:** Financials
- **Metric name:** Cash Receipt Allocation Balance Validation
- **Business definition:** Ensures every confirmed cash receipt is 100% allocated to eligible invoices of the same distributor.
- **Mathematical formula:** `SUM(allocations.allocated_amount) == receipt.amount; unallocated_amount = 0.00`
- **Variable definitions:** allocations: list of CashReceiptAllocation; receipt.amount: cash collected
- **Data source:** `cash_receipts (amount, unallocated_amount, status), cash_receipt_allocations`
- **Backend source reference:** `backend/app/services/cash_in_service.py :: CashInService.create_receipt`
- **Frontend source reference:** `src/ui/pages/cash-in/components/RecordCollectionDrawer.tsx`
- **Filters and exclusions:** Confirmed receipts must have unallocated_amount=0 (DB constraint); voided receipts reverse allocations
- **Aggregation scope:** Cash Receipt
- **Time basis:** receipt_date
- **Unit and currency:** EGP
- **Rounding and precision:** Decimal Numeric(14,2)
- **Null and zero handling:** Rejects <= 0 or mismatch with 400
- **Worked numerical example:** Receipt 50k -> Inv1 30k + Inv2 20k = 50k; unallocated=0
- **Related tests:** `backend/tests/test_phase2h_cash_in.py`
- **Audit status:** **VERIFIED**

### FIN-08: Distributor Accounts Receivable Balance

- **Formula ID:** `FIN-08`
- **Module:** Financials
- **Metric name:** Distributor Accounts Receivable Balance
- **Business definition:** Aggregates invoiced, credited, paid, outstanding, and overdue balances for a distributor.
- **Mathematical formula:** `Outstanding = SUM(rem_receivable); Overdue = SUM(rem_receivable WHERE due_date < today); Verify Invoiced - Credited - Paid == Outstanding`
- **Variable definitions:** Summed over all non-draft, non-voided invoices for distributor_id
- **Data source:** `invoices, credit_notes, cash_receipt_allocations, cash_receipts`
- **Backend source reference:** `backend/app/services/financial_reconciliation_service.py :: FinancialReconciliationService.get_distributor_balances`
- **Frontend source reference:** `src/ui/pages/cash-in/components/CustomerStatementView.tsx`
- **Filters and exclusions:** Excludes 'draft' and 'voided'; raises FinancialIntegrityError on mismatch
- **Aggregation scope:** Distributor
- **Time basis:** All-time / today
- **Unit and currency:** EGP
- **Rounding and precision:** Decimal Numeric(14,2)
- **Null and zero handling:** Defaults to 0.00
- **Worked numerical example:** Inv 100k - CN 10k - Paid 60k = 30k Outstanding
- **Related tests:** `backend/tests/test_phase2h_cash_in.py`
- **Audit status:** **VERIFIED**

### FIN-09: Total Collected Cash & Period Trend

- **Formula ID:** `FIN-09`
- **Module:** Financials
- **Metric name:** Total Collected Cash & Period Trend
- **Business definition:** Total confirmed cash receipts collected in a reporting period.
- **Mathematical formula:** `total_collected = SUM(CashReceipt.amount) WHERE status = 'confirmed' AND receipt_date IN [date_from, date_to]`
- **Variable definitions:** CashReceipt.amount: confirmed receipt amount
- **Data source:** `cash_receipts (amount, status, receipt_date)`
- **Backend source reference:** `backend/app/services/cash_in_service.py :: CashInService.get_kpis / get_trend`
- **Frontend source reference:** `src/ui/pages/cash-in/index.tsx`
- **Filters and exclusions:** Excludes 'voided' receipts; scoped by accessible distributors
- **Aggregation scope:** Accessible distributors / Period
- **Time basis:** receipt_date
- **Unit and currency:** EGP
- **Rounding and precision:** Decimal Numeric(14,2)
- **Null and zero handling:** COALESCE(..., 0.00)
- **Worked numerical example:** Confirmed 40k + 25k (Voided 10k excluded) = 65,000.00 EGP
- **Related tests:** `backend/tests/test_phase2h_cash_in.py`
- **Audit status:** **VERIFIED**

### FIN-10: Invoice Workspace Summary KPIs

- **Formula ID:** `FIN-10`
- **Module:** Financials
- **Metric name:** Invoice Workspace Summary KPIs
- **Business definition:** Total invoiced, credited, net receivable, and overdue values on Invoices page.
- **Mathematical formula:** `active_issued = status IN ('issued','partially_credited','fully_credited'); sums total_amount, credited_amount, remaining_receivable`
- **Variable definitions:** Filtered subset of invoices in date range
- **Data source:** `invoices (status, total_amount, credited_amount, remaining_receivable, due_date)`
- **Backend source reference:** `backend/app/services/invoice_service.py :: InvoiceService.get_summary_kpis`
- **Frontend source reference:** `src/ui/pages/invoices-sell-in/index.tsx`
- **Filters and exclusions:** BUG: Excludes 'partially_paid' and 'fully_paid' invoices from active_issued!
- **Aggregation scope:** Accessible reps / Date range
- **Time basis:** issue_date
- **Unit and currency:** EGP
- **Rounding and precision:** Decimal
- **Null and zero handling:** Defaults to 0.00
- **Worked numerical example:** 100k invoice receives 10k partial payment -> drops out of total_invoiced & net_receivable!
- **Related tests:** `backend/tests/test_phase2g_invoices.py`
- **Audit status:** **INCONSISTENT**

### FIN-11: Collection Rate Percentage

- **Formula ID:** `FIN-11`
- **Module:** Financials
- **Metric name:** Collection Rate Percentage
- **Business definition:** Ratio of collected cash to billed amount.
- **Mathematical formula:** `CashInService: (total_collected / total_invoiced) * 100; ReportService: (total_collected / (total_invoiced - total_credited)) * 100`
- **Variable definitions:** total_invoiced: gross; total_credited: credits; total_collected: confirmed cash
- **Data source:** `cash_receipts, cash_receipt_allocations, invoices`
- **Backend source reference:** `backend/app/services/cash_in_service.py :: get_kpis vs backend/app/services/report_service.py :: get_financial_report`
- **Frontend source reference:** `src/ui/pages/cash-in/index.tsx; src/ui/pages/reports/index.tsx`
- **Filters and exclusions:** INCONSISTENT: Gross vs Net denominator; CashInService uses receipt_date vs issue_date
- **Aggregation scope:** Period / Report scope
- **Time basis:** receipt_date vs issue_date
- **Unit and currency:** Percentage (%)
- **Rounding and precision:** CashIn: 2 decimals; Report: unrounded Decimal
- **Null and zero handling:** Returns 0.00 (CashIn) or None (Report) if denom <= 0
- **Worked numerical example:** Inv 100k, CN 20k, Paid 80k -> CashIn=80.00%, Report=100.00%
- **Related tests:** `backend/tests/test_phase2h_cash_in.py; test_phase2j_reports.py`
- **Audit status:** **INCONSISTENT**

### FIN-12: Accounts Receivable Aging Buckets

- **Formula ID:** `FIN-12`
- **Module:** Financials
- **Metric name:** Accounts Receivable Aging Buckets
- **Business definition:** Categorizes remaining receivables into 0-30, 31-60, 61-90, and >90 day buckets.
- **Mathematical formula:** `InvoiceService: days = today - issue_date; ReportService: days = max(0, today - due_date)`
- **Variable definitions:** issue_date vs due_date
- **Data source:** `invoices (issue_date, due_date, remaining_receivable, status)`
- **Backend source reference:** `backend/app/services/invoice_service.py :: get_receivables_summary vs backend/app/services/report_service.py :: get_financial_report`
- **Frontend source reference:** `src/ui/pages/reports/components/InvoicesApprovalsReport.tsx`
- **Filters and exclusions:** INCONSISTENT: Aging clock starts at issue_date in InvoiceService vs due_date in ReportService
- **Aggregation scope:** Outstanding invoices
- **Time basis:** today - issue_date vs today - due_date
- **Unit and currency:** EGP
- **Rounding and precision:** Decimal Numeric(14,2)
- **Null and zero handling:** Only invoices with remaining_receivable > 0
- **Worked numerical example:** Issued 45 days ago, due in -15 days (net-30): 31-60 bucket in InvoiceService, 0-30 in ReportService
- **Related tests:** `backend/tests/test_phase2g_invoices.py; test_phase2j_reports.py`
- **Audit status:** **INCONSISTENT**

### FIN-13: Overdue Receivables Balance

- **Formula ID:** `FIN-13`
- **Module:** Financials
- **Metric name:** Overdue Receivables Balance
- **Business definition:** Sum of remaining receivables on invoices past their due date.
- **Mathematical formula:** `Overdue = SUM(remaining_receivable) WHERE status IN ('issued','partially_credited','partially_paid') AND remaining_receivable > 0 AND due_date < today`
- **Variable definitions:** due_date: invoice payment due date; today: current date
- **Data source:** `invoices (status, remaining_receivable, due_date)`
- **Backend source reference:** `backend/app/services/cash_in_service.py :: get_kpis; admin_dashboard_service.py :: get_cash_collection_kpi`
- **Frontend source reference:** `src/ui/pages/cash-in/components/OverdueCollectionsView.tsx`
- **Filters and exclusions:** Excludes draft, voided, fully_paid, fully_credited, and invoices with due_date >= today or NULL
- **Aggregation scope:** Accessible distributors / Company
- **Time basis:** due_date < today
- **Unit and currency:** EGP
- **Rounding and precision:** Decimal Numeric(14,2)
- **Null and zero handling:** Null due_date is never overdue
- **Worked numerical example:** Inv1 due yesterday (30k rem) + Inv2 due tomorrow (20k rem) -> Overdue=30,000
- **Related tests:** `backend/tests/test_phase2h_cash_in.py`
- **Audit status:** **VERIFIED**

### FIN-14: Financial Report Totals (Voided Inclusion)

- **Formula ID:** `FIN-14`
- **Module:** Financials
- **Metric name:** Financial Report Totals (Voided Inclusion)
- **Business definition:** Aggregates invoiced, credited, collected, and remaining AR for Financial Report.
- **Mathematical formula:** `SUM(total_amount), SUM(credited_amount), SUM(paid_amount), SUM(rem) WHERE Invoice.status != 'draft'`
- **Variable definitions:** All non-draft invoices matching filters
- **Data source:** `invoices, cash_receipt_allocations, cash_receipts`
- **Backend source reference:** `backend/app/services/report_service.py :: get_financial_report`
- **Frontend source reference:** `src/ui/pages/reports/components/InvoicesApprovalsReport.tsx`
- **Filters and exclusions:** QUESTIONABLE: Only filters status != 'draft', so VOIDED invoices are included in totals!
- **Aggregation scope:** Filtered invoices
- **Time basis:** issue_date
- **Unit and currency:** EGP
- **Rounding and precision:** Decimal Numeric(14,2)
- **Null and zero handling:** Raises 409 if rem < 0
- **Worked numerical example:** Voided 50k invoice included in total_invoiced_egp & total_remaining_receivable_egp
- **Related tests:** `backend/tests/test_phase2j_reports.py`
- **Audit status:** **QUESTIONABLE**

---
## Module: Targets & Achievement

### TGT-01: Target Achievement: Sales Value

- **Formula ID:** `TGT-01`
- **Module:** Targets & Achievement
- **Metric name:** Target Achievement: Sales Value
- **Business definition:** Actual primary sales value achieved against a sales_value target.
- **Mathematical formula:** `Achieved = SUM(SellInOrderLine.unit_price * SellInDispatchLine.delivered_quantity)`
- **Variable definitions:** unit_price: price per PACKAGING unit; delivered_quantity: BASE units
- **Data source:** `sell_in_dispatch_lines, sell_in_order_lines, sell_in_dispatches, sell_in_orders`
- **Backend source reference:** `backend/app/services/target_service.py :: _calc_sales_value`
- **Frontend source reference:** `src/ui/pages/targets/components/TargetDetailModal.tsx`
- **Filters and exclusions:** BUG: Unit mismatch (pack price * base qty) + (order_id, product_id) join fan-out + ignores discount
- **Aggregation scope:** company/BU/territory/flm_team/rep/distributor (+ product_id)
- **Time basis:** dispatch_date
- **Unit and currency:** EGP
- **Rounding and precision:** Decimal
- **Null and zero handling:** COALESCE(..., 0.0000)
- **Worked numerical example:** 10 boxes (120 units) @ 100 EGP/box -> 100 * 120 = 12,000 EGP instead of 1,000 EGP
- **Related tests:** `backend/tests/test_phase2i_targets.py`
- **Audit status:** **INCONSISTENT**

### TGT-02: Target Achievement: Sales Quantity

- **Formula ID:** `TGT-02`
- **Module:** Targets & Achievement
- **Metric name:** Target Achievement: Sales Quantity
- **Business definition:** Actual delivered sell-in quantity in base units against a sales_quantity target.
- **Mathematical formula:** `Achieved = SUM(SellInDispatchLine.delivered_quantity) WHERE dispatch.status IN ('delivered','partially_delivered')`
- **Variable definitions:** delivered_quantity: confirmed delivered base units
- **Data source:** `sell_in_dispatch_lines, sell_in_dispatches, sell_in_orders`
- **Backend source reference:** `backend/app/services/target_service.py :: _calc_sales_quantity`
- **Frontend source reference:** `src/ui/pages/targets/components/TargetDetailModal.tsx`
- **Filters and exclusions:** dispatch_date in [period_start, period_end]; scoped by territory/distributor/rep_ids
- **Aggregation scope:** company/BU/territory/flm_team/rep/distributor (+ product_id)
- **Time basis:** dispatch_date
- **Unit and currency:** Base unit
- **Rounding and precision:** Decimal Numeric(12,4)
- **Null and zero handling:** COALESCE(..., 0.0000)
- **Worked numerical example:** Dispatch1 80 + Dispatch2 40 = 120 base units
- **Related tests:** `backend/tests/test_phase2i_targets.py`
- **Audit status:** **VERIFIED**

### TGT-03: Target Achievement: Sell-Out Quantity

- **Formula ID:** `TGT-03`
- **Module:** Targets & Achievement
- **Metric name:** Target Achievement: Sell-Out Quantity
- **Business definition:** Actual sell-out quantity achieved against a sellout_quantity target.
- **Mathematical formula:** `Achieved = SUM(SellOutLine.quantity) WHERE transaction_type = 'sale'`
- **Variable definitions:** SellOutLine.quantity: gross sold base units
- **Data source:** `sell_out_lines, sell_out_transactions`
- **Backend source reference:** `backend/app/services/target_service.py :: _calc_sellout_quantity`
- **Frontend source reference:** `src/ui/pages/targets/components/TargetDetailModal.tsx`
- **Filters and exclusions:** INCONSISTENT: Docstring says net of returns, but code does NOT subtract returns!
- **Aggregation scope:** company/BU/territory/flm_team/rep/distributor (+ product_id)
- **Time basis:** sale_date
- **Unit and currency:** Base unit
- **Rounding and precision:** Decimal Numeric(14,4)
- **Null and zero handling:** COALESCE(..., 0.0000)
- **Worked numerical example:** Gross 200 - Return 30 -> Target shows 200 instead of 170
- **Related tests:** `backend/tests/test_phase2i_targets.py`
- **Audit status:** **INCONSISTENT**

### TGT-04: Target Achievement: Visit Count

- **Formula ID:** `TGT-04`
- **Module:** Targets & Achievement
- **Metric name:** Target Achievement: Visit Count
- **Business definition:** Completed field visits counted against a visit_count target.
- **Mathematical formula:** `Achieved = COUNT(Visit.id) WHERE status = 'completed' AND actual_date IN [period_start, period_end]`
- **Variable definitions:** Visit.id: completed visit records
- **Data source:** `visits (id, status, actual_date, rep_id)`
- **Backend source reference:** `backend/app/services/target_service.py :: _calc_visit_count`
- **Frontend source reference:** `src/ui/pages/targets/components/TargetDetailModal.tsx`
- **Filters and exclusions:** Excludes scheduled/cancelled; territory/distributor scopes fall back to company-wide
- **Aggregation scope:** company/BU/flm_team/rep
- **Time basis:** actual_date
- **Unit and currency:** Visits (Count)
- **Rounding and precision:** Integer -> Decimal
- **Null and zero handling:** Defaults to 0
- **Worked numerical example:** 42 completed visits in period = 42
- **Related tests:** `backend/tests/test_phase2i_targets.py`
- **Audit status:** **VERIFIED**

### TGT-05: Target Achievement: Sample Quantity

- **Formula ID:** `TGT-05`
- **Module:** Targets & Achievement
- **Metric name:** Target Achievement: Sample Quantity
- **Business definition:** Base-unit doctor samples distributed against a sample_quantity target.
- **Mathematical formula:** `Achieved = SUM(SampleTransaction.quantity) WHERE is_reversed = FALSE AND Visit.actual_date IN [period_start, period_end]`
- **Variable definitions:** SampleTransaction.quantity: base units
- **Data source:** `sample_transactions, visits`
- **Backend source reference:** `backend/app/services/target_service.py :: _calc_sample_quantity`
- **Frontend source reference:** `src/ui/pages/targets/components/TargetDetailModal.tsx`
- **Filters and exclusions:** QUESTIONABLE: Missing reversed_transaction_id IS NULL -> counts reversal rows! Excludes samples without visit_id
- **Aggregation scope:** company/BU/flm_team/rep (+ product_id)
- **Time basis:** Visit.actual_date
- **Unit and currency:** Base unit
- **Rounding and precision:** Decimal Numeric(14,4)
- **Null and zero handling:** COALESCE(..., 0.0000)
- **Worked numerical example:** 10 samples issued then reversed -> original excluded, reversal (+10) still counted!
- **Related tests:** `backend/tests/test_phase2i_targets.py`
- **Audit status:** **QUESTIONABLE**

### TGT-06: Target Achievement: Collection Value

- **Formula ID:** `TGT-06`
- **Module:** Targets & Achievement
- **Metric name:** Target Achievement: Collection Value
- **Business definition:** Confirmed cash receipt allocations counted against a collection_value target.
- **Mathematical formula:** `Achieved = SUM(CashReceiptAllocation.allocated_amount) WHERE CashReceipt.status = 'confirmed' AND receipt_date IN [start, end]`
- **Variable definitions:** allocated_amount: confirmed allocated EGP
- **Data source:** `cash_receipt_allocations, cash_receipts, invoices`
- **Backend source reference:** `backend/app/services/target_service.py :: _calc_collection_value`
- **Frontend source reference:** `src/ui/pages/targets/components/TargetDetailModal.tsx`
- **Filters and exclusions:** INCONSISTENT: Only filters distributor scope; rep/territory/flm_team/BU targets return COMPANY-WIDE collections!
- **Aggregation scope:** distributor or company-wide fallback
- **Time basis:** receipt_date
- **Unit and currency:** EGP
- **Rounding and precision:** Decimal Numeric(14,2)
- **Null and zero handling:** COALESCE(..., 0.0000)
- **Worked numerical example:** Rep target for collection_value returns entire company's collections
- **Related tests:** `backend/tests/test_phase2i_targets.py`
- **Audit status:** **INCONSISTENT**

### TGT-07: Individual Target Achievement Percentage

- **Formula ID:** `TGT-07`
- **Module:** Targets & Achievement
- **Metric name:** Individual Target Achievement Percentage
- **Business definition:** Percentage of a single target achieved.
- **Mathematical formula:** `achievement_pct = (achieved_value / target_value) * 100`
- **Variable definitions:** achieved_value: dimension calculator output; target_value: Target.target_value
- **Data source:** `targets (target_value)`
- **Backend source reference:** `backend/app/services/target_service.py :: compute_achievement`
- **Frontend source reference:** `src/ui/pages/targets/components/TargetCard.tsx`
- **Filters and exclusions:** Remaining target & variance are NOT computed in backend
- **Aggregation scope:** Single Target
- **Time basis:** Target period
- **Unit and currency:** Percentage (%)
- **Rounding and precision:** Unrounded Decimal
- **Null and zero handling:** If target_value <= 0 returns 0.00
- **Worked numerical example:** 80,000 / 100,000 * 100 = 80%
- **Related tests:** `backend/tests/test_phase2i_targets.py`
- **Audit status:** **VERIFIED**

### TGT-08: Targets Summary Overall Attainment

- **Formula ID:** `TGT-08`
- **Module:** Targets & Achievement
- **Metric name:** Targets Summary Overall Attainment
- **Business definition:** Overall attainment across all active targets.
- **Mathematical formula:** `overall_attainment_pct = (SUM(achieved_value) / SUM(target_value)) * 100`
- **Variable definitions:** Sums target_value & achieved_value across ALL target_types
- **Data source:** `targets`
- **Backend source reference:** `backend/app/services/target_service.py :: get_summary`
- **Frontend source reference:** `src/ui/pages/targets/index.tsx`
- **Filters and exclusions:** QUESTIONABLE: Aggregates incompatible units (EGP + base units + visit counts) into one sum!
- **Aggregation scope:** Permission-scoped active targets
- **Time basis:** Mixed target periods
- **Unit and currency:** Percentage (%)
- **Rounding and precision:** Unrounded Decimal
- **Null and zero handling:** Returns None if total_target_value == 0
- **Worked numerical example:** 100,000 EGP + 50 visits = 100,050 meaningless denominator
- **Related tests:** `backend/tests/test_phase2i_targets.py`
- **Audit status:** **QUESTIONABLE**

### TGT-09: Rep Targets Leaderboard Attainment

- **Formula ID:** `TGT-09`
- **Module:** Targets & Achievement
- **Metric name:** Rep Targets Leaderboard Attainment
- **Business definition:** Ranks reps by overall target attainment.
- **Mathematical formula:** `rep_attainment_pct = (SUM(achieved_value for rep) / SUM(target_value for rep)) * 100`
- **Variable definitions:** Sums all active rep-scoped targets per rep
- **Data source:** `targets (scope_type='rep', status='active')`
- **Backend source reference:** `backend/app/services/target_service.py :: get_rep_leaderboard`
- **Frontend source reference:** `src/ui/pages/targets/index.tsx`
- **Filters and exclusions:** QUESTIONABLE: Sums incompatible units across target types per rep
- **Aggregation scope:** Rep
- **Time basis:** Mixed target periods
- **Unit and currency:** Percentage (%)
- **Rounding and precision:** Unrounded Decimal
- **Null and zero handling:** Returns None if total_target_value == 0
- **Worked numerical example:** Rep with 100k EGP + 40 visits sums to 100,040
- **Related tests:** `backend/tests/test_phase2i_targets.py`
- **Audit status:** **QUESTIONABLE**

### TGT-10: Targets Report Overall Attainment

- **Formula ID:** `TGT-10`
- **Module:** Targets & Achievement
- **Metric name:** Targets Report Overall Attainment
- **Business definition:** Report-level overall target attainment.
- **Mathematical formula:** `overall_attainment_pct = (achieved_targets_count / total_targets_count) * 100`
- **Variable definitions:** achieved_targets_count: count of targets with pct >= 100
- **Data source:** `targets`
- **Backend source reference:** `backend/app/services/report_service.py :: get_targets_performance_report`
- **Frontend source reference:** `src/ui/pages/reports/index.tsx`
- **Filters and exclusions:** INCONSISTENT with TGT-08: counts % of targets >= 100% instead of value ratio
- **Aggregation scope:** Filtered non-archived targets
- **Time basis:** Mixed target periods
- **Unit and currency:** Percentage (%)
- **Rounding and precision:** Unrounded Decimal
- **Null and zero handling:** Returns None if total_targets_count == 0
- **Worked numerical example:** 2 of 4 targets >= 100% -> 50%
- **Related tests:** `backend/tests/test_phase2j_reports.py`
- **Audit status:** **INCONSISTENT**

---
## Module: Visits & Samples

### VIS-01: Completed Visit Count

- **Formula ID:** `VIS-01`
- **Module:** Visits & Samples
- **Metric name:** Completed Visit Count
- **Business definition:** Total number of completed field visits.
- **Mathematical formula:** `Completed_Visits = COUNT(Visit.id) WHERE status = 'completed'`
- **Variable definitions:** Visit.id: visit record
- **Data source:** `visits (id, status, actual_date, planned_date, rep_id, hcp_id)`
- **Backend source reference:** `backend/app/services/admin_dashboard_service.py :: calculate_doctor_visit_frequency; report_service.py :: get_visits_medical_report`
- **Frontend source reference:** `src/ui/pages/visits/index.tsx`
- **Filters and exclusions:** Excludes scheduled & cancelled; Admin uses COALESCE(actual_date, planned_date), Report uses planned_date
- **Aggregation scope:** Company / Accessible reps
- **Time basis:** actual_date or planned_date
- **Unit and currency:** Count
- **Rounding and precision:** Integer
- **Null and zero handling:** 0 if none
- **Worked numerical example:** 35 completed visits
- **Related tests:** `backend/tests/test_phase2d_visits_samples.py`
- **Audit status:** **VERIFIED**

### VIS-02: Distinct Doctors Visited (HCP Coverage)

- **Formula ID:** `VIS-02`
- **Module:** Visits & Samples
- **Metric name:** Distinct Doctors Visited (HCP Coverage)
- **Business definition:** Number of unique doctors with at least one completed visit.
- **Mathematical formula:** `Distinct_Doctors = COUNT(DISTINCT Visit.hcp_id) WHERE status = 'completed'`
- **Variable definitions:** Visit.hcp_id: doctor UUID
- **Data source:** `visits (hcp_id, status)`
- **Backend source reference:** `backend/app/services/admin_dashboard_service.py :: calculate_doctor_visit_frequency; report_service.py :: get_visits_medical_report`
- **Frontend source reference:** `src/ui/pages/home/components/AdminDashboard.tsx`
- **Filters and exclusions:** Excludes scheduled & cancelled visits
- **Aggregation scope:** Company / Accessible reps
- **Time basis:** actual_date or planned_date
- **Unit and currency:** Doctors (Count)
- **Rounding and precision:** Integer
- **Null and zero handling:** 0 if no completed visits
- **Worked numerical example:** 35 visits across 14 doctors -> 14
- **Related tests:** `backend/tests/test_admin_dashboard.py`
- **Audit status:** **VERIFIED**

### VIS-03: Average Visits per Doctor

- **Formula ID:** `VIS-03`
- **Module:** Visits & Samples
- **Metric name:** Average Visits per Doctor
- **Business definition:** Mean number of completed visits per visited doctor.
- **Mathematical formula:** `Avg_Frequency = round(total_completed_visits / distinct_doctors, 2)`
- **Variable definitions:** total_completed_visits; distinct_doctors
- **Data source:** `visits (hcp_id, status)`
- **Backend source reference:** `backend/app/services/admin_dashboard_service.py :: calculate_doctor_visit_frequency`
- **Frontend source reference:** `src/ui/pages/home/components/AdminDashboard.tsx`
- **Filters and exclusions:** Completed visits only
- **Aggregation scope:** Company-wide
- **Time basis:** COALESCE(actual_date, planned_date)
- **Unit and currency:** Visits / HCP
- **Rounding and precision:** Float rounded to 2 decimals (UI formats .toFixed(1))
- **Null and zero handling:** Returns 0.0 if distinct_doctors == 0
- **Worked numerical example:** 35 / 14 = 2.50 visits/doctor
- **Related tests:** `backend/tests/test_admin_dashboard.py`
- **Audit status:** **VERIFIED**

### VIS-04: Doctor Visit Frequency Buckets

- **Formula ID:** `VIS-04`
- **Module:** Visits & Samples
- **Metric name:** Doctor Visit Frequency Buckets
- **Business definition:** Distribution of visited doctors across visit frequency tiers (1, 2, 3-4, 5+).
- **Mathematical formula:** `bucket_pct = round((bucket_doctor_count / distinct_doctors) * 100, 1)`
- **Variable definitions:** bucket_doctor_count: HCPs with 1, 2, 3-4, or >=5 completed visits
- **Data source:** `visits (hcp_id, status)`
- **Backend source reference:** `backend/app/services/admin_dashboard_service.py :: calculate_doctor_visit_frequency`
- **Frontend source reference:** `src/ui/pages/home/components/AdminDashboard.tsx`
- **Filters and exclusions:** Completed visits only
- **Aggregation scope:** Company-wide
- **Time basis:** COALESCE(actual_date, planned_date)
- **Unit and currency:** Count & %
- **Rounding and precision:** Float rounded to 1 decimal
- **Null and zero handling:** Returns 0.0% if distinct_doctors == 0
- **Worked numerical example:** 5 of 14 doctors visited twice -> 35.7%
- **Related tests:** `backend/tests/test_admin_dashboard.py`
- **Audit status:** **VERIFIED**

### VIS-05: Visit Completion Rate (Planned vs Completed)

- **Formula ID:** `VIS-05`
- **Module:** Visits & Samples
- **Metric name:** Visit Completion Rate (Planned vs Completed)
- **Business definition:** Percentage of total visits that were completed.
- **Mathematical formula:** `completion_rate_pct = (completed_visits / total_visits) * 100`
- **Variable definitions:** completed_visits: status='completed'; total_visits: all statuses in period
- **Data source:** `visits (status, planned_date)`
- **Backend source reference:** `backend/app/services/report_service.py :: get_visits_medical_report`
- **Frontend source reference:** `src/ui/pages/reports/components/VisitCoverageReport.tsx`
- **Filters and exclusions:** Includes scheduled and cancelled in denominator
- **Aggregation scope:** Accessible reps
- **Time basis:** planned_date
- **Unit and currency:** Percentage (%)
- **Rounding and precision:** Decimal
- **Null and zero handling:** Returns None if total_visits == 0
- **Worked numerical example:** 40 completed / 50 total = 80%
- **Related tests:** `backend/tests/test_phase2j_reports.py`
- **Audit status:** **VERIFIED**

### VIS-06: Visit Denormalized Sample Quantity

- **Formula ID:** `VIS-06`
- **Module:** Visits & Samples
- **Metric name:** Visit Denormalized Sample Quantity
- **Business definition:** Total base-unit samples distributed during a visit, net of reversals.
- **Mathematical formula:** `Visit.samples_quantity += base_qty (on distribute); Visit.samples_quantity = max(0, samples_quantity - txn.quantity) (on reverse)`
- **Variable definitions:** base_qty: distributed base units; txn.quantity: reversed sample quantity
- **Data source:** `visits (samples_quantity), sample_transactions`
- **Backend source reference:** `backend/app/services/visit_service.py :: SampleService.distribute / reverse_transaction`
- **Frontend source reference:** `src/ui/pages/visits/components/VisitDetailDrawer.tsx`
- **Filters and exclusions:** Updated atomically with SampleTransaction & StockMovement
- **Aggregation scope:** Visit
- **Time basis:** transaction_date
- **Unit and currency:** Base unit
- **Rounding and precision:** Decimal Numeric(14,4)
- **Null and zero handling:** Floored at 0 on reversal
- **Worked numerical example:** Give 10, reverse 4 -> Visit.samples_quantity = 6
- **Related tests:** `backend/tests/test_phase2d_visits_samples.py`
- **Audit status:** **VERIFIED**

### VIS-07: Sample Quota Consumed, Remaining & Usage %

- **Formula ID:** `VIS-07`
- **Module:** Visits & Samples
- **Metric name:** Sample Quota Consumed, Remaining & Usage %
- **Business definition:** Derives consumed, remaining, and % used for an HCP+Product quota policy.
- **Mathematical formula:** `consumed = SUM(quantity WHERE is_reversed=FALSE AND reversed_transaction_id IS NULL); remaining = max(0, allowed - consumed); pct = int(min(100, round(consumed/allowed*100)))`
- **Variable definitions:** allowed: SampleQuotaPolicy.allowed_quantity; consumed: active transactions in rolling period
- **Data source:** `sample_quota_policies, sample_transactions`
- **Backend source reference:** `backend/app/services/visit_service.py :: QuotaService.consumed_quantity / get_quota_status`
- **Frontend source reference:** `src/ui/pages/visits/components/NewVisitWizard.tsx`
- **Filters and exclusions:** Excludes both reversed originals and reversal rows; rolling calendar window
- **Aggregation scope:** HCP x Product x Policy Period
- **Time basis:** transaction_date
- **Unit and currency:** Base unit / %
- **Rounding and precision:** Decimal Numeric(14,4); pct as int
- **Null and zero handling:** Returns 0 if no policy or allowed <= 0
- **Worked numerical example:** Allowed 20, Consumed 15 -> Remaining 5, Usage 75%
- **Related tests:** `backend/tests/test_phase2d_visits_samples.py`
- **Audit status:** **VERIFIED**

### VIS-08: Visits Report Quota Consumption

- **Formula ID:** `VIS-08`
- **Module:** Visits & Samples
- **Metric name:** Visits Report Quota Consumption
- **Business definition:** Quota consumption table in Visits & Medical Report.
- **Mathematical formula:** `consumed = SUM(SampleTransaction.quantity) WHERE hcp_id = q_hcp_id AND is_reversed = FALSE`
- **Variable definitions:** q_hcp_id: policy HCP ID
- **Data source:** `sample_quota_policies, sample_transactions`
- **Backend source reference:** `backend/app/services/report_service.py :: get_visits_medical_report`
- **Frontend source reference:** `src/ui/pages/reports/index.tsx`
- **Filters and exclusions:** BUG: Missing product_id filter, missing reversed_transaction_id IS NULL, and missing period date filter!
- **Aggregation scope:** HCP (missing Product & Period)
- **Time basis:** All-time
- **Unit and currency:** Base unit
- **Rounding and precision:** Decimal
- **Null and zero handling:** max(0, allowed - consumed)
- **Worked numerical example:** HCP receives 10 of Prod A & 5 of Prod B -> both policies show 15 consumed!
- **Related tests:** `backend/tests/test_phase2j_reports.py`
- **Audit status:** **INCONSISTENT**

---
## Module: Dashboards & Reports

### DASH-01: Admin Dashboard Net Revenue & Growth %

- **Formula ID:** `DASH-01`
- **Module:** Dashboards & Reports
- **Metric name:** Admin Dashboard Net Revenue & Growth %
- **Business definition:** Net invoice revenue (eligible invoices minus credits) and period-over-period growth.
- **Mathematical formula:** `net_rev = SUM(Invoice.total_amount) - SUM(Invoice.credited_amount); growth_pct = round((net_rev - prev) / prev * 100, 1)`
- **Variable definitions:** Eligible statuses: issued, partially_credited, fully_credited, partially_paid, fully_paid
- **Data source:** `invoices (total_amount, credited_amount, status, issue_date)`
- **Backend source reference:** `backend/app/services/admin_dashboard_service.py :: calculate_invoice_net_revenue / get_admin_dashboard_metrics`
- **Frontend source reference:** `src/ui/pages/home/components/AdminDashboard.tsx`
- **Filters and exclusions:** Excludes draft, rejected, voided; raises 500 if credited > gross or net < 0
- **Aggregation scope:** Company-wide
- **Time basis:** issue_date
- **Unit and currency:** EGP / %
- **Rounding and precision:** Decimal -> float; growth 1 decimal
- **Null and zero handling:** growth_pct=None if prev <= 0
- **Worked numerical example:** Gross 500k - Cred 50k = 450k; prev 400k -> +12.5%
- **Related tests:** `backend/tests/test_admin_dashboard.py`
- **Audit status:** **VERIFIED**

### DASH-02: Admin Dashboard Enterprise Quota %

- **Formula ID:** `DASH-02`
- **Module:** Dashboards & Reports
- **Metric name:** Admin Dashboard Enterprise Quota %
- **Business definition:** Enterprise quota attainment displayed in Admin Dashboard dark hero card.
- **Mathematical formula:** `quota_pct = round((net_rev / tgt_amount) * 100, 1)`
- **Variable definitions:** tgt_amount: first company Target.target_value, else SUM(all active Target.target_value), else net_rev*1.15 or 500000
- **Data source:** `targets (scope_type, target_value, status, period_start, period_end)`
- **Backend source reference:** `backend/app/services/admin_dashboard_service.py :: get_admin_dashboard_metrics`
- **Frontend source reference:** `src/ui/pages/home/components/AdminDashboard.tsx`
- **Filters and exclusions:** QUESTIONABLE: Does not filter target_type='sales_value'; fallback mixes units & fabricates 1.15x
- **Aggregation scope:** Company-wide
- **Time basis:** period_start..period_end
- **Unit and currency:** EGP / %
- **Rounding and precision:** Float rounded to 1 decimal
- **Null and zero handling:** Synthetic 87.0% if no targets exist
- **Worked numerical example:** 450k net_rev / 500k target = 90.0%
- **Related tests:** `backend/tests/test_admin_dashboard.py`
- **Audit status:** **QUESTIONABLE**

### DASH-03: Admin Product Commercial Matrix Sell-In Value

- **Formula ID:** `DASH-03`
- **Module:** Dashboards & Reports
- **Metric name:** Admin Product Commercial Matrix Sell-In Value
- **Business definition:** Product-level delivered sell-in value in Admin Dashboard matrix.
- **Mathematical formula:** `sell_in_value_egp = SUM(SellInDispatchLine.delivered_quantity * SellInOrderLine.unit_price)`
- **Variable definitions:** delivered_quantity: base units; unit_price: price per packaging unit
- **Data source:** `sell_in_dispatch_lines, sell_in_order_lines, sell_in_dispatches, sell_in_orders`
- **Backend source reference:** `backend/app/services/admin_dashboard_service.py :: get_product_commercial_matrix`
- **Frontend source reference:** `src/ui/pages/home/components/AdminDashboard.tsx`
- **Filters and exclusions:** INCONSISTENT: Unit mismatch (base qty * pack price) + (order_id, product_id) join fan-out
- **Aggregation scope:** Product
- **Time basis:** dispatch_date
- **Unit and currency:** EGP
- **Rounding and precision:** Decimal -> float
- **Null and zero handling:** 0.00 if no dispatches
- **Worked numerical example:** 10 boxes (120 units) @ 100 EGP/box -> 12,000 EGP instead of 1,000 EGP
- **Related tests:** `backend/tests/test_admin_dashboard.py`
- **Audit status:** **INCONSISTENT**

### DASH-04: Admin Top Reps Leaderboard Sales

- **Formula ID:** `DASH-04`
- **Module:** Dashboards & Reports
- **Metric name:** Admin Top Reps Leaderboard Sales
- **Business definition:** Ranks top 5 reps by delivered sell-in value in period.
- **Mathematical formula:** `sales_egp = SUM(SellInDispatchLine.delivered_quantity * SellInOrderLine.unit_price)`
- **Variable definitions:** delivered_quantity: base units; unit_price: price per packaging unit
- **Data source:** `users, sell_in_orders, sell_in_dispatches, sell_in_dispatch_lines, sell_in_order_lines`
- **Backend source reference:** `backend/app/services/admin_dashboard_service.py :: get_top_reps_leaderboard`
- **Frontend source reference:** `src/ui/pages/home/components/TopRepsPanel.tsx`
- **Filters and exclusions:** INCONSISTENT: Unit mismatch + join fan-out; if no Target, defaults achieve=100.0% when val>0
- **Aggregation scope:** Rep (Top 5)
- **Time basis:** dispatch_date
- **Unit and currency:** EGP / %
- **Rounding and precision:** Decimal -> float
- **Null and zero handling:** 0.0 if no target and val==0
- **Worked numerical example:** 120 base units * 100 EGP/box = 12,000 EGP
- **Related tests:** `backend/tests/test_admin_dashboard.py`
- **Audit status:** **INCONSISTENT**

### DASH-05: Role Dashboards (BUM, FLM, Rep, Marketing) KPIs

- **Formula ID:** `DASH-05`
- **Module:** Dashboards & Reports
- **Metric name:** Role Dashboards (BUM, FLM, Rep, Marketing) KPIs
- **Business definition:** Sales, Cash In, Targets, and Visit KPIs on non-Admin dashboards.
- **Mathematical formula:** `displayed = metrics * multiplier (1 for month, 2.8 for quarter, 10.5 for year); computed from mock stores`
- **Variable definitions:** metrics: from roleAnalytics.ts reading local mock stores
- **Data source:** `Frontend mock stores (@/data/mock/invoices, targets, visits, collections, users)`
- **Backend source reference:** `N/A (Does not call backend API)`
- **Frontend source reference:** `src/lib/analytics/roleAnalytics.ts; BUMDashboard.tsx; FLMDashboard.tsx; RepDashboard.tsx; MarketingDashboard.tsx`
- **Filters and exclusions:** INCONSISTENT / MOCKED: Ignores PostgreSQL data; uses hardcoded 2.8x/10.5x multipliers & static trend strings
- **Aggregation scope:** Role-scoped mock stores
- **Time basis:** Mock month + synthetic multiplier
- **Unit and currency:** EGP / % / Count
- **Rounding and precision:** Math.round
- **Null and zero handling:** Returns 0 or fallback constants
- **Worked numerical example:** 100k monthly sales -> quarter shows 280k (100k * 2.8)
- **Related tests:** `tests/role-dashboard-reports.test.ts`
- **Audit status:** **INCONSISTENT**

### DASH-06: Distribution Overview Page KPIs

- **Formula ID:** `DASH-06`
- **Module:** Dashboards & Reports
- **Metric name:** Distribution Overview Page KPIs
- **Business definition:** Total Sell-In and Pending Invoices on Distribution Overview page.
- **Mathematical formula:** `totalOrdersAmount = SUM(salesOrders.total) || 1245000; pendingInvoices = COUNT(invoices.status == 'Pending')`
- **Variable definitions:** salesOrders: mock SalesOrder[]; invoices: mock StoredInvoice[]
- **Data source:** `Frontend mock stores (@/data/mock/sales-orders, @/data/mock/invoices)`
- **Backend source reference:** `N/A (Does not call backend API)`
- **Frontend source reference:** `src/ui/pages/distribution-overview/index.tsx`
- **Filters and exclusions:** INCONSISTENT / MOCKED: Reads local mock stores with hardcoded 1,245,000 EGP fallback
- **Aggregation scope:** Global mock store
- **Time basis:** None
- **Unit and currency:** EGP / Count
- **Rounding and precision:** JS Number
- **Null and zero handling:** || 1245000 fallback when 0
- **Worked numerical example:** Empty mock store displays 1,245,000 EGP
- **Related tests:** `None`
- **Audit status:** **INCONSISTENT**

---
## Module: OCR Documents

### OCR-01: OCR Line Total Expected Validation

- **Formula ID:** `OCR-01`
- **Module:** OCR Documents
- **Metric name:** OCR Line Total Expected Validation
- **Business definition:** Validates extracted OCR line total against quantity * unit_price - discount + tax.
- **Mathematical formula:** `expected_sub = round(qty * unit_price, 2); expected_tot = expected_sub - discount + tax; warn if |line_total - expected_tot| > 0.05`
- **Variable definitions:** qty, unit_price, discount, tax, line_total: OCR-extracted fields
- **Data source:** `invoice_document_lines`
- **Backend source reference:** `backend/app/services/document_validation_service.py :: DocumentValidationService.validate_and_match`
- **Frontend source reference:** `src/ui/pages/invoices/components/OcrDocumentReviewDrawer.tsx`
- **Filters and exclusions:** Tolerance 0.05; if line_total is None, auto-populates expected_tot
- **Aggregation scope:** OCR Document Line
- **Time basis:** extracted_invoice_date
- **Unit and currency:** Document Currency
- **Rounding and precision:** Decimal 2 decimals
- **Null and zero handling:** discount/tax default to 0.00; skips if qty or unit_price is None
- **Worked numerical example:** Qty 5 * 100 - 0 + 70 = 570.00; extracted 570.02 -> diff 0.02 <= 0.05 (OK)
- **Related tests:** `backend/tests/test_phase2k_ocr.py`
- **Audit status:** **VERIFIED**

### OCR-02: OCR Document Grand Total Reconciliation

- **Formula ID:** `OCR-02`
- **Module:** OCR Documents
- **Metric name:** OCR Document Grand Total Reconciliation
- **Business definition:** Reconciles sum of extracted line totals against extracted document grand total.
- **Mathematical formula:** `sum_lines = SUM(line.line_total WHERE qty AND unit_price); warn if |sum_lines - document.total_amount| > 0.10`
- **Variable definitions:** sum_lines: sum of valid line totals; document.total_amount: extracted grand total
- **Data source:** `invoice_documents, invoice_document_lines`
- **Backend source reference:** `backend/app/services/document_validation_service.py :: DocumentValidationService.validate_and_match`
- **Frontend source reference:** `src/ui/pages/invoices/components/OcrDocumentReviewDrawer.tsx`
- **Filters and exclusions:** Tolerance 0.10; skips lines missing qty or unit_price
- **Aggregation scope:** OCR Document
- **Time basis:** extracted_invoice_date
- **Unit and currency:** Document Currency
- **Rounding and precision:** Decimal 2 decimals
- **Null and zero handling:** Missing total_amount appends error
- **Worked numerical example:** Sum lines 1,000.00 vs Header 1,000.50 -> diff 0.50 > 0.10 (Warning)
- **Related tests:** `backend/tests/test_phase2k_ocr.py`
- **Audit status:** **VERIFIED**

### OCR-03: OCR Product Catalog Match Confidence

- **Formula ID:** `OCR-03`
- **Module:** OCR Documents
- **Metric name:** OCR Product Catalog Match Confidence
- **Business definition:** Scores fuzzy text similarity between OCR line description and active Product catalog.
- **Mathematical formula:** `Exact code match -> 99.00%; else max(SequenceMatcher(desc, name), 0.85 if name in desc) * 100; accept if >= 65%`
- **Variable definitions:** desc: lowercased line description; name: Product.name / name_ar
- **Data source:** `invoice_document_lines (matched_product_id, match_confidence), products`
- **Backend source reference:** `backend/app/services/document_validation_service.py :: DocumentValidationService._match_products`
- **Frontend source reference:** `src/ui/pages/invoices/components/OcrDocumentReviewDrawer.tsx`
- **Filters and exclusions:** Active products only; skips lines already matched
- **Aggregation scope:** OCR Document Line
- **Time basis:** N/A
- **Unit and currency:** Percentage (%)
- **Rounding and precision:** Decimal 2 decimals
- **Null and zero handling:** If score < 0.65, matched_product_id remains None
- **Worked numerical example:** Exact code -> 99.00%; substring name match -> >= 85.00%
- **Related tests:** `backend/tests/test_phase2k_ocr.py`
- **Audit status:** **VERIFIED**
