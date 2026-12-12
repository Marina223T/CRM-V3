# Legacy Invoice Credit Trace

## 1. Affected Invoices

1. **`INV-DASH-98512b`** (`ebcd1fcc-f421-46c1-82b7-0eaea0f5fc4b`)
   - `status`: `issued` | `created_at`: `2026-12-04 15:46:37.1405+02`
   - `total_amount`: `10000.00` | `credited_amount`: `1500.00` | `remaining_receivable`: `8500.00`
   - `credit_notes`: **0 rows** | `cash_receipt_allocations`: **0 rows**

2. **`INV-REP-9a8e9c`** (`328986ba-eaf8-49bf-bc22-16d1494dbdb6`)
   - `status`: `issued` | `created_at`: `2026-12-04 15:46:16.971218+02`
   - `total_amount`: `8000.00` | `credited_amount`: `1000.00` | `remaining_receivable`: `3000.00`
   - `credit_notes`: **0 rows**
   - `cash_receipt_allocations`: `9fc2fc36-8505-43d2-ade0-b0f9fb867c6e` (`4000.00`) → `RCT-REP-9a8e9c` (`edc7754a-0898-4519-9e24-5c8509dce151`, `confirmed`, `4000.00`)

3. **`INV-REP-fccf5b`** (`2c671f62-0a42-4afc-b152-7cabc7eb94d4`)
   - `status`: `issued` | `created_at`: `2026-11-30 02:38:57.652191+02`
   - `total_amount`: `8000.00` | `credited_amount`: `1000.00` | `remaining_receivable`: `3000.00`
   - `credit_notes`: **0 rows**
   - `cash_receipt_allocations`: `739fa270-e2ce-4198-93b0-f01a7b81c1b4` (`4000.00`) → `RCT-REP-fccf5b` (`f02c0252-0984-45f4-bac2-d93121a48c9c`, `confirmed`, `4000.00`)

## 2. Codebase Assignment Search (`credited_amount` & `remaining_receivable`)

Every production code path that writes `credited_amount` or `remaining_receivable`:
- `app/services/invoice_service.py:457, 486-487` (`create_draft`): initializes `credited_amount = 0.00`, `remaining_receivable = tot_amount`.
- `app/services/invoice_service.py:610` (`void_invoice`): sets `remaining_receivable = 0.00`.
- `app/services/invoice_service.py:718` (`create_credit_note`): increments `inv_line.credited_amount += line_tot`, then calls `FinancialReconciliationService.reconcile_invoice`.
- `app/services/financial_reconciliation_service.py:170, 174, 176` (`reconcile_invoice`): sets `inv.credited_amount = state.approved_credit_amount` (from `SUM(CreditNote.total_amount WHERE status = 'approved')`) and `inv.remaining_receivable = state.remaining_receivable`.
- `app/services/document_intake_service.py:497` (`create_draft_invoice_from_document`): sets `remaining_receivable` on draft creation.

## 3. Root Cause & Recurrence

- **Classification**: Test/seed data artifacts (`INV-DASH-*` and `INV-REP-*` prefixes).
- **Root Cause**: No application code path writes `invoice.credited_amount` without a `CreditNote` record. These 3 records were inserted directly (e.g., via test fixtures or seed scripts) with `credited_amount` (`1500.00` / `1000.00`) and `remaining_receivable` (`8500.00` / `3000.00`) populated on `invoices` without creating corresponding `credit_notes` rows.
- **Can it recur in production?**: **No**, via API/service paths, because `FinancialReconciliationService.reconcile_invoice` always derives `credited_amount` from `SUM(CreditNote.total_amount WHERE status = 'approved')`.
