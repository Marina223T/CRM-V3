# Formula Remediation Plan

## 1. Confirmed Defects (Code Fixes)

1. **`F-FIN-04` — Credit Note Header Total Ignores Line Discounts**
   - **File**: `backend/app/services/invoice_service.py` (`InvoiceService.create_credit_note`, L720, L740)
   - **Current**: `cn_subtotal += line_sub`; `cn_total = cn_subtotal + cn_tax`
   - **Fix**: Subtract `line_disc` (`cn_subtotal += (line_sub - line_disc)` or track `cn_discount += line_disc` and compute `cn_total = (cn_subtotal - cn_discount) + cn_tax`) so header `total_amount` equals `SUM(CreditNoteLine.line_total)`.
   - **Historical Data Risk**: Any existing approved `CreditNote` with `line_discount > 0` would have an overstated `total_amount`; requires read-only audit before any data repair.

2. **`F-FIN-05` — Draft & Voided Invoice Handling**
   - **Files**:
     - `backend/app/services/financial_reconciliation_service.py` (`compute_invoice_financial_state`, L121-127)
     - `backend/audit_financial_invariants.py` (L37)
   - **Fix**: Treat `draft` and `voided` invoices consistently as having `remaining_receivable = Decimal("0.00")` in `compute_invoice_financial_state` and skip `draft`/`voided` in `audit_financial_invariants.py` (matching `CashInService.get_kpis` and `ReportService.get_financial_report`).

3. **Existing Test/Seed Invoice Discrepancies (`INV-DASH-98512b`, `INV-REP-9a8e9c`, `INV-REP-fccf5b`)**
   - **Action**: Pending business decision — either remove test/seed records from the demo DB or backfill corresponding `credit_notes` rows.

## 2. Recommended Implementation Order
1. Fix `F-FIN-04` (`create_credit_note`) and `F-FIN-05` (`compute_invoice_financial_state` + `audit_financial_invariants.py`).
2. Resolve Business Rule Decisions (`F-CASH-04`, `F-ADM-02`, `F-SO-03`, `F-SMP-01`).
3. Wire Frontend role dashboards and feature KPIs (`BUM`, `FLM`, `Rep`, `Marketing`, `PerformanceAnalytics`, `SellOutMetrics`, `TargetProgressCard`, `QuotaBreakdown`) to backend APIs.
4. Run full regression + financial invariant audit.
