# Financial Integrity Audit
- `audit_financial_invariants.py` scanned **173** invoices and **65** cash receipts in `navigen_db`.
- **0** receipt violations.
- **14** invoice violations — all **14** are confirmed test/seed records (`INV-DASH-*` from `test_admin_dashboard.py:295` and `INV-REP-*` from `test_phase2j_reports.py:451`) with `stored_credited` and `0.00` `credit_notes`.
