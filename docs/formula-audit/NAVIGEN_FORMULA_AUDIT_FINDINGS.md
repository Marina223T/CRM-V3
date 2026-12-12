# Navigen Distribution Suite — Formula Audit Findings

This document catalogs all **critical, high, medium, and missing/unimplemented** calculation findings discovered during the source-code audit of Navigen Distribution Suite.

---

## 1. Critical Findings (Immediate Financial & Operational Risk)

### FIND-01: Unit Mismatch & Join Fan-Out in Sell-In Delivered Value (`TGT-01`, `DASH-03`, `DASH-04`, `SI-08`)
- **Locations:**
  - `backend/app/services/target_service.py :: _calc_sales_value` (lines 204–214)
  - `backend/app/services/report_service.py :: get_sales_distribution_report` (lines 175–188)
  - `backend/app/services/admin_dashboard_service.py :: get_product_commercial_matrix` (lines 412–425)
  - `backend/app/services/admin_dashboard_service.py :: get_top_reps_leaderboard` (lines 699–713)
- **Issue:** `SellInOrderLine.unit_price` is stored **per packaging unit** (e.g., per box), whereas `SellInDispatchLine.delivered_quantity` is normalized **in base units** (e.g., tablets/vials). Multiplying them inflates sales value by `conversion_factor` (e.g., 10x–30x). Additionally, joining `SellInOrderLine` on `(order_id, product_id)` instead of `SellInDispatchLine.order_line_id` causes a Cartesian fan-out if an order has multiple lines for the same product, and `SellInOrder.discount_amount` is ignored.
- **Confirmed by Independent Recalculation:** `10 boxes (120 base units) @ 100 EGP/box` → actual `1,000.00 EGP`, `_calc_sales_value` outputs `12,000.00 EGP` (12x).

### FIND-02: Stock Balance Double-Counting Across Warehouses & Product Summaries (`INV-09`, `INV-10`, `INV-15`)
- **Locations:**
  - `backend/app/services/inventory_service.py :: WarehouseService.list_warehouses` (lines 125–128) & `get_warehouse_detail` (lines 174–177)
  - `backend/app/api/v1/inventory.py :: get_product_stock_summary` (lines 150–175) & `list_balances`
  - `src/ui/pages/stock/index.tsx :: kpis` (lines 95–115)
- **Issue:** `InventoryService.record_receipt` maintains both a batch-specific `StockBalance` row (`batch_id != NULL`) and a batchless aggregate `StockBalance` row (`batch_id == NULL`). However, `WarehouseService`, `get_product_stock_summary`, and `StockPage` sum **all** `StockBalance` rows without filtering `batch_id IS NOT NULL`, causing **2x inflation** of all batched stock.
- **Confirmed by Independent Recalculation:** `100` batched units received → `WarehouseService` reports `200` units.

### FIND-03: Sell-In Dispatch StockMovement Sign Error Breaks Ledger Reconciliation (`INV-08`, `SI-04`)
- **Locations:**
  - `backend/app/services/sell_in_service.py :: SellInService.dispatch_stock` (line 766)
  - `backend/app/services/inventory_service.py :: InventoryService.reconcile_ledger` (lines 1143–1145)
- **Issue:** `InventoryService.record_issue` records `StockMovement(movement_type="issue", quantity=-base_qty)` (negative). `SellInService.dispatch_stock` records `StockMovement(movement_type="issue", quantity=disp_base_qty)` (**positive**). Because `reconcile_ledger` only counts outgoing movements where `quantity < 0`, Sell-In dispatches are never deducted from the ledger-derived balance. Furthermore, `dispatch_stock` checks `batch.status != "active"` (line 719) whereas `Batch` defaults to `"healthy"`.

### FIND-04: Invoice Workspace Summary KPIs Exclude Paid Invoices (`FIN-10`)
- **Location:** `backend/app/services/invoice_service.py :: InvoiceService.get_summary_kpis` (line 1007)
- **Issue:** Filters `i.status in ("issued", "partially_credited", "fully_credited")`, omitting `"partially_paid"` and `"fully_paid"`. Any invoice that receives a cash payment disappears from `total_invoiced_value_egp`, `net_receivable_egp`, and `overdue_receivable_egp` on the Invoices page.

---

## 2. High-Severity Findings

### FIND-05: Non-Admin Dashboards & Distribution Overview Use Mock Stores & Synthetic Multipliers (`DASH-05`, `DASH-06`)
- **Locations:** `src/lib/analytics/roleAnalytics.ts`, `BUMDashboard.tsx`, `FLMDashboard.tsx`, `RepDashboard.tsx`, `MarketingDashboard.tsx`, `src/ui/pages/distribution-overview/index.tsx`, `src/ui/pages/stock/index.tsx`
- **Issue:** While `AdminDashboard.tsx` queries `/api/v1/admin/dashboard`, the BUM, FLM, Rep, and Marketing dashboards compute metrics from local mock stores (`@/data/mock/*`) and multiply monthly figures by hardcoded `2.8` (quarter) and `10.5` (year) with static trend strings (`+15.8%`). `DistributionOverviewPage` has a hardcoded `|| 1245000` fallback, and `StockPage` computes `sell_in = 0.72 * totalUnits` and `sell_out = 0.52 * totalUnits`.

### FIND-06: Financial Report Includes Voided Invoices & Uses Different Aging/Collection Formulas (`FIN-11`, `FIN-12`, `FIN-14`)
- **Location:** `backend/app/services/report_service.py :: get_financial_report` (lines 719, 760–771, 808–810)
- **Issues:**
  1. Filters `Invoice.status != "draft"`, including `"voided"` invoices in `total_invoiced_egp` and `total_remaining_receivable_egp`.
  2. Computes aging from `due_date`, whereas `InvoiceService.get_receivables_summary` computes aging from `issue_date`.
  3. Computes `collection_rate` against net invoiced (`total_invoiced - total_credited`), whereas `CashInService.get_kpis` divides by gross `total_invoiced`.

### FIND-07: Target Calculators Have Scope, Return, and Reversal Defects (`TGT-03`, `TGT-05`, `TGT-06`, `TGT-08`, `TGT-09`)
- **Location:** `backend/app/services/target_service.py`
- **Issues:**
  1. `_calc_sellout_quantity` (line 322) sums gross `sale` rows only and does **not** subtract returns (contradicting its own docstring).
  2. `_calc_collection_value` (line 450) only scopes `distributor`; `rep`, `territory`, `flm_team`, and `business_unit` targets return company-wide collections.
  3. `_calc_sample_quantity` (line 398) filters `is_reversed == False` without `reversed_transaction_id.is_(None)`, counting reversal transactions as positive samples.
  4. `get_summary` and `get_rep_leaderboard` sum incompatible units (`EGP + base units + visit counts`) into `total_target_value` and `overall_attainment_pct`.

### FIND-08: Credit Note Line Calculation Ignores Line Discount (`FIN-03`)
- **Location:** `backend/app/services/invoice_service.py :: InvoiceService.create_credit_note` (lines 702–708)
- **Issue:** Computes `line_sub = round(credited_package_quantity * inv_line.unit_price, 2)` without prorating `inv_line.line_discount`, and computes `tax_ratio = inv_line.tax_amount / inv_line.line_subtotal` instead of dividing by `(inv_line.line_subtotal - inv_line.line_discount)`.

---

## 3. Medium-Severity Findings

- **FIND-09 (`VIS-08`):** `report_service.get_visits_medical_report` quota consumption query (lines 495–506) omits `product_id`, `reversed_transaction_id IS NULL`, and policy period date filters.
- **FIND-10 (`SI-06`):** `SellInService.get_summary_kpis` excludes `cancelled` orders but includes `draft`, `pending`, and `rejected` orders in `total_revenue_egp`.
- **FIND-11 (`SI-08`):** `report_service.get_sales_distribution_report` sums `SellInOrderLine.ordered_quantity` per dispatch line row, double-counting ordered quantity when an order is split across multiple dispatches.
- **FIND-12 (`DASH-02`):** `admin_dashboard_service.get_admin_dashboard_metrics` (`enterprise_quota`) does not filter `Target.target_type == "sales_value"` and falls back to summing all active targets regardless of unit or fabricating `net_rev * 1.15`.
- **FIND-13 (`INV-07`):** `InventoryService.reverse_movement` does not update the `batch_id=None` aggregate `StockBalance` row when reversing a batched movement.
- **FIND-14 (`INV-11`, `INV-12`):** `list_balances` and `get_inventory_report` disagree on `expiry_date == today` (`expired` vs `near_expiry`), and `WarehousesPage` defaults `capacity_units = 0` to `10000`.

---

## 4. Missing or Unimplemented Calculations

- **Available Warehouse Capacity (`INV-13`):** `capacity_units` exists on `Warehouse`, but `capacity_units - total_units_stored` is not computed in backend or frontend.
- **Quarantined / Damaged Stock Balance (`INV-14`):** `Batch.status` supports `'quarantined'` and `'damaged'`, but no service or report aggregates stock by batch health status.
- **Sell-Through %, In-Market Stock & Distributor Stock Balance (`SO-06`):** No backend distributor inventory ledger or sell-through calculation exists (only mocked in `StockPage`).
- **Target Remaining Amount & Variance (`TGT-07`):** `target_service.py` computes `achieved_value` and `achievement_pct`, but not `remaining = target_value - achieved_value` or `variance`.
