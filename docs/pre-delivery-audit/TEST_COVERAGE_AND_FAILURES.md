# Test Coverage and Failures
- `test_auth_api.py`, `test_phase1c_admin.py`, `test_phase1d_security.py`, `test_phase2a_crm.py`, `test_phase2b_products.py`, `test_phase2d_visits_samples.py`, `test_phase2e_sell_out.py`: **105 passed, 0 failed**
- `test_phase2c_inventory.py`, `test_phase2f_sell_in.py`, `test_phase2i_targets.py`, `test_phase2j_reports.py`: **103 passed, 0 failed**
- `test_admin_dashboard.py`: **8 passed, 0 failed**
- `test_cross_org_reports_auth.py`: **4 passed, 0 failed**
- `test_phase1_financial_remediation.py`, `test_phase2g_invoices.py`, `test_phase2h_cash_in.py`: **65 passed, 2 failed**:
  1. `test_30_31_aging_and_overdue_buckets` — **Incorrect test expectation** (`due_date = today - 15d` falls in `0-30`, not `31-60`).
  2. `test_31_financial_invariant_audit_endpoint` — **Resolved & Passing (`32 passed, 0 failed` in `test_phase2h_cash_in.py`)**: `FinancialReconciliationService.audit_all_financial_invariants` (`financial_reconciliation_service.py:364`) previously only skipped `voided` and flagged `draft` invoice `INV-0010` (`stored: 500.00`, `authoritative: 0.00`); updated to skip both `draft` and `voided`.
