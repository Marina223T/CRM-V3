# Critical Formula Deep Review

## 1. `F-INV-09` — Ledger Reconciliation
- **Source**: `backend/app/services/inventory_service.py:1142-1246` (`reconcile_ledger`).
- **Verification**: **Mathematically verified**.
  - `record_receipt` stores `+base_qty` with `destination_warehouse_id = wh.id`.
  - `record_issue` stores `-base_qty` with `source_warehouse_id = wh.id`.
  - `transfer_stock` creates two rows: `-base_qty` (`source_warehouse_id`) and `+base_qty` (`destination_warehouse_id`).
  - `adjust_stock` stores `diff`: if `diff > 0`, `destination_warehouse_id = wh.id`; if `diff < 0`, `source_warehouse_id = wh.id`.
  - `reverse_movement` swaps `source_warehouse_id` and `destination_warehouse_id` and negates `quantity`.
  - Therefore `SUM(ABS(in_qty)) - SUM(ABS(out_qty))` where `in_qty > 0` (`destination_warehouse_id IS NOT NULL`) and `out_qty < 0` (`source_warehouse_id IS NOT NULL`) accurately reconstructs net warehouse stock.

## 2. `F-SI-07` — Delivered Value
- **Source**: `backend/app/services/report_service.py:160-188`, `target_service.py`, `admin_dashboard_service.py`.
- **Verification**: **Mathematically verified**.
  - Both `SellInDispatchLine.delivered_quantity` and `SellInOrderLine.ordered_quantity` are stored in **base units**.
  - `net_factor = total_amount / subtotal` (fallback `1` if `subtotal <= 0`) prorates order-level discounts across lines.
  - `report_service.py` deduplicates `total_ordered_amount` (`seen_orders`) and `total_ordered_qty` (`seen_order_lines`) to prevent SQL join fan-out.

## 3. `F-CASH-04` — Collection Rate
- **Source**: `backend/app/services/cash_in_service.py` (`get_kpis`), `backend/app/services/report_service.py` (`get_financial_report`).
- **Verification**: **Verified but dependent on an unresolved business rule**.
  - Numerator: `SUM(CashReceipt.amount)` where `status == 'confirmed'`.
  - Denominator: `SUM(Invoice.total_amount - Invoice.credited_amount)` for non-draft, non-voided invoices.
  - Note: If receipts are confirmed in a date range for historical invoices outside that date range, collection rate can exceed `100%` unless filtered consistently.

## 4. `F-ADM-01` — Net Revenue
- **Source**: `backend/app/services/admin_dashboard_service.py` (`calculate_invoice_net_revenue`).
- **Verification**: **Mathematically verified** (with data dependency).
  - Filters `Invoice.status IN ('issued', 'partially_credited', 'fully_credited', 'partially_paid', 'fully_paid')` (excludes `draft` and `voided`).
  - Uses stored `Invoice.credited_amount`, which is kept in sync by `FinancialReconciliationService.reconcile_invoice` for all API-created credit notes, but reflects any direct DB/seed `credited_amount` (such as `INV-DASH-98512b`).

## 5. `F-FIN-04` — Credit Note Header Total
- **Source**: `backend/app/services/invoice_service.py:720-740`.
- **Verification**: **Incorrect implementation (Proven Defect)**.
  - Line 720: `cn_subtotal += line_sub` (does **not** subtract `line_disc`).
  - Line 740: `cn_total = cn_subtotal + cn_tax`.
  - Meanwhile, `CreditNoteLine.line_total` is `(line_sub - line_disc) + line_tax`. Thus `cn_total` overstates the credit note total by `SUM(line_disc)` whenever `line_discount > 0`.

## 6. `F-FIN-05` — Financial Reconciliation
- **Source**: `FinancialReconciliationService`, `CashInService`, `ReportService`, `audit_financial_invariants.py`.
- **Verification**: **Conflicting implementations**.
  - `CashInService.get_kpis` & `ReportService.get_financial_report`: exclude both `draft` and `voided`.
  - `FinancialReconciliationService.compute_invoice_financial_state`: excludes `voided` (`0.00`), does **not** exclude `draft`.
  - `audit_financial_invariants.py`: excludes neither `voided` nor `draft`.

## 7. `F-SMP-01` — Sample Quota Consumption
- **Source**: `visit_service.py` (`QuotaService`) vs. `report_service.py` (`get_visits_medical_report`).
- **Verification**: **Conflicting implementations**.
  - Both filter `is_reversed == False` and `reversed_transaction_id IS NULL`, but `QuotaService` filters by `_effective_period` whereas `report_service.py` sums all-time transactions.

## 8. `F-SO-03` — Net Sell-Out Value
- **Source**: `sell_out_service.py` (`SellOutAnalyticsService`) vs. `admin_dashboard_service.py` (`calculate_sell_out_kpi`).
- **Verification**: **Conflicting implementations**.
  - `SellOutAnalyticsService` returns `None` when no line has `total_value_egp`.
  - `AdminDashboardService` falls back to `COALESCE(total_value_egp, quantity * COALESCE(unit_price, 0))`.
