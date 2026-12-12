# Financial Integrity Remediation Report

## 1. Summary of Corrections

| Finding ID | Location | Before Behavior | Corrected Behavior | Status |
| --- | --- | --- | --- | --- |
| `FIN-03` | `backend/app/services/invoice_service.py` (`create_credit_note`) | Ignored `inv_line.line_discount` and divided tax by `line_subtotal` instead of taxable amount. | Prorates `inv_line.line_discount` and `inv_line.tax_amount` by `credited_package_quantity / invoiced_package_quantity`. | **Fixed** |
| `FIN-10` | `backend/app/services/invoice_service.py` (`get_summary_kpis`) | Filtered `status in ('issued', 'partially_credited', 'fully_credited')`, excluding `'partially_paid'` and `'fully_paid'`. | Includes `'partially_paid'` and `'fully_paid'` in `active_issued`. | **Fixed** |
| `FIN-11` | `backend/app/services/cash_in_service.py` (`get_kpis`) | Divided `total_collected` by gross `total_invoiced` (ignoring credit notes). | Standardized to net invoiced (`Invoice.total_amount - Invoice.credited_amount`), matching `report_service.get_financial_report`. | **Fixed** |
| `FIN-12` | `backend/app/services/invoice_service.py` (`get_receivables_summary`) | Aged receivables from `issue_date` while `report_service` aged from `due_date`. | Standardized to `due_date` (with fallback to `issue_date` if `due_date` is `NULL`). | **Fixed** |
| `FIN-14` | `backend/app/services/report_service.py` (`get_financial_report`) | Filtered `Invoice.status != 'draft'`, including `'voided'` invoices in financial totals. | Excludes both `'draft'` and `'voided'` (`Invoice.status.notin_(["draft", "voided"])`). | **Fixed** |

## 2. Preserved Financial Invariants

- `Remaining Receivable = Invoice Total - Approved Credit Notes - Confirmed Payment Allocations`
- Approved credit notes are deducted **exactly once**.
- Negative remaining receivables are never silently clamped to zero (`FinancialIntegrityError` HTTP 409).
- All monetary calculations use `Decimal` (`Numeric(14, 2)`).
