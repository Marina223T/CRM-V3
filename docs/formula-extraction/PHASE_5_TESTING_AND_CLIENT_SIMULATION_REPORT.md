# Phase 5: Testing & Client Simulation Report

## Automated Test Results (`d:\CRM-V3\backend\.venv\Scripts\python.exe -m pytest`)
1. `tests/test_phase1_financial_remediation.py tests/test_phase2g_invoices.py tests/test_phase2h_cash_in.py`: **65 passed, 2 failed**
   - `test_30_31_aging_and_overdue_buckets` (`due_date = today - 15d` falls in `0-30`, not `31-60`).
   - `test_31_financial_invariant_audit_endpoint` (fails due to the 3 legacy test/seed invoices in `navigen_db`).
2. `tests/test_phase2c_inventory.py tests/test_phase2f_sell_in.py tests/test_phase2i_targets.py tests/test_phase2j_reports.py`: **103 passed, 0 failed**.
3. `tests/test_admin_dashboard.py`: **8 passed, 0 failed**.

**Total**: **176 passed, 2 failed** across 8 backend test suites.
