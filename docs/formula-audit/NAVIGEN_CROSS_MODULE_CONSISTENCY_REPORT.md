# Navigen Distribution Suite — Cross-Module Consistency Report

This report compares identical business metrics across different modules, dashboards, reports, and frontend views in Navigen Distribution Suite, documenting every discrepancy found in the source code.

---

## Summary of Cross-Module Discrepancies

| ID | Severity | Metric / Domain | Module A | Module B | Impact |
| --- | --- | --- | --- | --- | --- |
| `DISC-01` | **Critical** | Warehouse & Product Stock Totals | `WarehouseService.list_warehouses`, `get_product_stock_summary`, `StockPage` | `InventoryService.record_receipt`, `ReportService.get_inventory_report` | **2x double-counting** of all batched stock |
| `DISC-02` | **Critical** | Stock Ledger Reconciliation | `SellInService.dispatch_stock` (`+qty`) | `InventoryService.record_issue` (`-qty`) & `reconcile_ledger` | Permanent ledger discrepancy for all Sell-In dispatches |
| `DISC-03` | **Critical** | Sell-In Sales Value | `SellInService.create_order` (`pkg_qty * unit_price`) | `target_service._calc_sales_value`, `report_service.get_sales_distribution_report`, `admin_dashboard_service` (`delivered_base_qty * unit_price`) | **10x–30x inflation** + join fan-out + missing discounts |
| `DISC-04` | **Critical** | Invoice Workspace KPIs | `InvoiceService.get_summary_kpis` | `CashInService.get_kpis`, `admin_dashboard_service` | Excludes `partially_paid` and `fully_paid` invoices |
| `DISC-05` | **High** | Collection Rate % | `CashInService.get_kpis` (Gross denominator, mixed dates) | `report_service.get_financial_report` (Net denominator, `issue_date`) | Different collection rates for same data |
| `DISC-06` | **High** | AR Aging Buckets | `InvoiceService.get_receivables_summary` (`issue_date`) | `report_service.get_financial_report` (`due_date`) | Invoices shift aging buckets between screens |
| `DISC-07` | **High** | Voided Invoices in Financial Totals | `report_service.get_financial_report` (`!= 'draft'`) | `FinancialReconciliationService.get_distributor_balances` (`!= 'voided'`) | Voided invoices inflate Financial Report totals |
| `DISC-08` | **High** | Sell-Out Target vs Analytics | `target_service._calc_sellout_quantity` (Gross only) | `SellOutAnalyticsService`, `admin_dashboard_service`, `report_service` (Net of returns) | Targets ignore returns |
| `DISC-09` | **High** | Collection Target Scoping | `target_service._calc_collection_value` (Company-wide fallback) | `target_service._calc_sales_value` / `_calc_visit_count` | Rep/FLM/BU collection targets show company total |
| `DISC-10` | **High** | Non-Admin Dashboards vs Backend | `BUMDashboard`, `FLMDashboard`, `RepDashboard`, `MarketingDashboard`, `DistributionOverviewPage` | `AdminDashboard` (`/api/v1/admin/dashboard`) | Non-admin dashboards use mock stores + `2.8x`/`10.5x` multipliers |
| `DISC-11` | **Medium** | Sample Quota Consumption | `report_service.get_visits_medical_report` | `QuotaService.consumed_quantity` | Report omits `product_id`, reversal, and period filters |
| `DISC-12` | **Medium** | Batch Expiry Boundary & Unbatched Stock | `api/v1/inventory.py:list_balances` (`<= 0`, includes `batch_id=None`) | `report_service.get_inventory_report` (`< today`, excludes `batch_id=None`) | Expiry status differs on `exp == today`; unbatched stock omitted |

---

## Detailed Cross-Module Comparisons

### 1. Stock Page vs. Warehouses Page vs. Inventory Report (`DISC-01`, `DISC-12`)
- **Inventory Mutation (`InventoryService.record_receipt`):** When stock is received with a batch, it creates/updates **two** rows in `stock_balances`: `(warehouse_id, product_id, batch_id)` AND an aggregate row `(warehouse_id, product_id, batch_id=None)`.
- **Inventory Report (`report_service.py:568`):** Correctly filters `.where(StockBalance.batch_id.isnot(None))` so it does not double-count, though it misses unbatched stock.
- **Warehouse List/Detail (`inventory_service.py:125-128, 174-177`) & Product Summary (`api/v1/inventory.py:150`) & Stock Page UI (`src/ui/pages/stock/index.tsx:96`):** Query `StockBalance` **without** filtering `batch_id IS NOT NULL`, summing both the batch row and the aggregate row — **doubling every batched unit**.
- **Expiry Boundary (`DISC-12`):** `list_balances` marks `(expiry_date - today).days <= 0` as `"expired"`, whereas `get_inventory_report` marks `expiry_date < today` as `"expired"` (so a batch expiring today is `"expired"` in the UI and `"near_expiry"` in the report).

### 2. Sell-In Orders vs. Targets vs. Sales Report vs. Admin Dashboard (`DISC-03`)
- **`SellInService.create_order`:** Computes `line_total = ordered_package_quantity * unit_price`. Here `unit_price` is explicitly the price **per packaging unit** (e.g., per box of 12).
- **`_calc_sales_value` (`target_service.py:204`), `get_sales_distribution_report` (`report_service.py:175`), `get_product_commercial_matrix` (`admin_dashboard_service.py:412`), `get_top_reps_leaderboard` (`admin_dashboard_service.py:699`):** All four multiply `SellInOrderLine.unit_price * SellInDispatchLine.delivered_quantity` where `delivered_quantity` is in **base units**! Furthermore, all four join `SellInOrderLine` on `(order_id, product_id)` instead of `SellInDispatchLine.order_line_id == SellInOrderLine.id`, and ignore `SellInOrder.discount_amount`.

### 3. Invoices Page vs. Cash In Page vs. Financial Report (`DISC-04`, `DISC-05`, `DISC-06`, `DISC-07`)
- **Invoice Status Filter (`DISC-04`):** `InvoiceService.get_summary_kpis` filters `status in ("issued", "partially_credited", "fully_credited")`, omitting `"partially_paid"` and `"fully_paid"`. `CashInService.get_kpis` and `admin_dashboard_service` include them.
- **Collection Rate (`DISC-05`):** `CashInService.get_kpis` divides `total_collected` (filtered by `receipt_date`) by gross `total_invoiced` (filtered by `issue_date`). `report_service.get_financial_report` divides `total_collected` by net `total_invoiced - total_credited` (both filtered by `issue_date`).
- **Aging Buckets (`DISC-06`):** `InvoiceService.get_receivables_summary` computes `days_old = (today - inv.issue_date).days`, whereas `report_service.get_financial_report` computes `days_over = max(0, (today - inv.due_date).days)`.
- **Voided Invoices (`DISC-07`):** `report_service.get_financial_report` filters `Invoice.status != "draft"`, thereby including `"voided"` invoices, unlike `FinancialReconciliationService` and `admin_dashboard_service`.

### 4. Sell-Out Page vs. Admin Dashboard vs. Targets (`DISC-08`, `SO-05`)
- **`SellOutAnalyticsService.get_summary_kpis`:** Sums `SellOutLine.total_value_egp` (returns `None` if all null); subtracts `return` transactions.
- **`admin_dashboard_service.calculate_sell_out_kpi`:** Uses `COALESCE(total_value_egp, quantity * COALESCE(unit_price, 0))`; subtracts `return` transactions.
- **`target_service._calc_sellout_quantity` (`DISC-08`):** Only sums `transaction_type == 'sale'` and does **not** subtract returns.

### 5. Admin Dashboard vs. BUM / FLM / Rep / Marketing Dashboards & Distribution Overview (`DISC-10`)
- **`AdminDashboard.tsx`:** Fetches live PostgreSQL metrics from `/api/v1/admin/dashboard`.
- **`BUMDashboard.tsx`, `FLMDashboard.tsx`, `RepDashboard.tsx`, `MarketingDashboard.tsx`, `distribution-overview/index.tsx`:** Read from local frontend mock stores (`@/data/mock/*` via `roleAnalytics.ts`) and apply synthetic multipliers (`2.8` for quarter, `10.5` for year) and hardcoded trend badges (`+15.8%`, `+8.2%`, etc.).

### 6. Visit Reports vs. Sample Quota Service (`DISC-11`)
- **`QuotaService.consumed_quantity`:** Filters by `hcp_id`, `product_id`, `is_reversed == False`, `reversed_transaction_id IS NULL`, and rolling period window.
- **`report_service.get_visits_medical_report`:** Filters only by `hcp_id` and `is_reversed == False`, omitting `product_id`, `reversed_transaction_id IS NULL`, and period dates.
