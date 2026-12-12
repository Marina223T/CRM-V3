# Workflow Verification
All core workflows are verified end-to-end by automated backend tests:
- User registration, email verification, Admin approval, and login (`test_auth_api.py`, `test_phase1c_admin.py`)
- Inventory receipt, transfer, dispatch, and reversal (`test_phase2c_inventory.py`, `test_phase2f_sell_in.py`)
- Visits, sample quota consumption, and reversals (`test_phase2d_visits_samples.py`)
- Sell-out recording and returns (`test_phase2e_sell_out.py`)
- Invoices, credit notes, cash-in allocations, targets, and reports (`test_phase2g_invoices.py`, `test_phase2h_cash_in.py`, `test_phase2i_targets.py`, `test_phase2j_reports.py`)
