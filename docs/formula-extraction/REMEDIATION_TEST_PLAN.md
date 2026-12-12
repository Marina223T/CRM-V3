# Remediation Test Plan

## 1. Unit & Integration Tests
- **`F-FIN-04` (Credit Note with Line Discount)**:
  - Create issued invoice with `line_sub=1000.00`, `line_discount=100.00`, `tax_rate=14%` (`line_tax=126.00`, `line_total=1026.00`).
  - Create full credit note; assert `cn.total_amount == Decimal("1026.00")` and `inv.remaining_receivable == Decimal("0.00")`.
- **`F-FIN-05` (Draft & Voided Invoices)**:
  - Assert `FinancialReconciliationService.compute_invoice_financial_state` returns `remaining_receivable == Decimal("0.00")` for both `draft` and `voided` invoices.
  - Assert `GET /api/v1/cash-in/audit/financial-invariants` returns `audit_passed == True` when `draft` and `voided` invoices exist.
- **`F-SMP-01` (Sample Quota Period)**:
  - Create sample transactions in previous and current periods; assert `ReportService.get_visits_medical_report` matches `QuotaService.get_quota_status` for the active period.
- **`F-ADM-02` (Missing Target)**:
  - With no active targets, assert `GET /api/v1/admin/dashboard` returns `null` / `target_configured: false` instead of `net_rev * 1.15` or `500000.0`.

## 2. Regression Suites
Run `pytest` on:
- `test_phase2c_inventory.py`
- `test_phase2f_sell_in.py`
- `test_phase2g_invoices.py`
- `test_phase2h_cash_in.py`
- `test_phase2i_targets.py`
- `test_phase2j_reports.py`
- `test_admin_dashboard.py`
