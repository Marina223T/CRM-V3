# Phase 1: Financial Integrity Remediation Report

## 1. Files & Functions Changed
1. `backend/app/services/invoice_service.py` — `InvoiceService.create_credit_note` (L720):
   - Changed `cn_subtotal += line_sub` to `cn_subtotal += (line_sub - line_disc)` so `cn_total = cn_subtotal + cn_tax == SUM(CreditNoteLine.line_total)`.
2. `backend/app/services/financial_reconciliation_service.py` — `FinancialReconciliationService.compute_invoice_financial_state` (L123):
   - Changed `if is_voided:` to `if invoice.status in ("draft", "voided"):` so both `draft` and `voided` invoices return `remaining_receivable = Decimal("0.00")`.
3. `backend/audit_financial_invariants.py` (L20-21):
   - Added `if inv.status in ("draft", "voided"): continue` so non-financial `draft` and `voided` invoices are excluded from receivable mismatch checks.
4. `backend/tests/test_phase1_financial_remediation.py`:
   - Added unit tests for `draft`, `voided`, and `issued` invoice states in `compute_invoice_financial_state`.

## 2. Historical Credit Notes Audit (Read-Only)
- Queried `credit_notes` joined to `credit_note_lines` and `invoice_lines` in `navigen_db`: **0 rows** had `invoice_lines.line_discount > 0` or `credit_notes.total_amount <> SUM(credit_note_lines.line_total)`.

## 3. Test & Verification Results
- `python -m unittest tests/test_phase1_financial_remediation.py -v`: **2 passed** (`OK` in `0.052s`).
- `pytest` regression suites (`test_phase2g_invoices.py`, `test_phase2h_cash_in.py`, `test_phase2j_reports.py`, `test_admin_dashboard.py`): **Not run** because `pytest` and `psycopg` are not installed in the available Python 3.10/3.13 environments.

## 4. Safety Confirmation
- No database records, migrations, or seeds were modified.
- No Phase 2 or Phase 3 work was started.
