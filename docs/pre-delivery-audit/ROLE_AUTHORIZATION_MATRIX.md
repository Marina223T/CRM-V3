# Role Authorization Matrix
| Role | Scope | Evidence |
|---|---|---|
| **Admin** | Full system access | `test_admin_dashboard.py` (8 passed) |
| **BUM** | Own BU hierarchy | `test_24_bum_scoping_enforced`, `test_02_bum_a_cannot_expand_scope_to_rep_b` (PASSED) |
| **FLM** | Assigned Reps | `test_23_flm_scoping_enforced`, `test_03_flm_a_cannot_expand_scope_to_rep_b` (PASSED) |
| **Rep** | Own records only | `test_22_rep_scoping_enforced` (PASSED) |
| **Marketing Manager** | Commercial/inventory; `403` on financial | `test_25_marketing_manager_access_restrictions`, `test_04_marketing_manager_rejected_on_financial_report` (PASSED) |
