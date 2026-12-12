# API Endpoint Coverage
All core v1 routers are mounted and exercised by automated tests:
- `/api/v1/auth/*` (`test_auth_api.py`: 8 passed)
- `/api/v1/admin/*` (`test_phase1c_admin.py`, `test_admin_dashboard.py`: 8 passed)
- `/api/v1/crm/*` (`test_phase2a_crm.py`)
- `/api/v1/products/*` (`test_phase2b_products.py`)
- `/api/v1/inventory/*`, `/warehouses/*` (`test_phase2c_inventory.py`)
- `/api/v1/visits/*`, `/samples/*` (`test_phase2d_visits_samples.py`)
- `/api/v1/sell-out/*` (`test_phase2e_sell_out.py`)
- `/api/v1/sell-in/*` (`test_phase2f_sell_in.py`)
- `/api/v1/invoices/*` (`test_phase2g_invoices.py`)
- `/api/v1/cash-in/*` (`test_phase2h_cash_in.py`)
- `/api/v1/targets/*` (`test_phase2i_targets.py`)
- `/api/v1/reports/*` (`test_phase2j_reports.py`: 31 passed; `test_cross_org_reports_auth.py`: 4 passed)
