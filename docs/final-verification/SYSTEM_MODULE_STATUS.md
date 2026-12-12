# System Module Status Matrix (Phase 1 Baseline)

**Exclusions:** OCR Engine Integration & Telegram Bot Integration are explicitly **EXCLUDED / DEFERRED**.

| # | Module | Backend API | Frontend UI | Automated Tests | DB Verified | Browser Verified | Status |
|---|---|---|---|---|---|---|---|
| 1 | Authentication & Sessions (`/api/v1/auth/*`) | Implemented (9 endpoints) | Hybrid (`login/index.tsx`, `auth-service.ts` + `mock-users.ts`) | `test_auth_api.py` | Prior audit | Not Verified | **Partially Verified** |
| 2 | User Management & Invitations (`/api/v1/admin/*`) | Implemented (16 endpoints) | Hybrid (`admin/users`, `mock-users.ts`) | `test_phase1c_admin.py` | Prior audit | Not Verified | **Partially Verified** |
| 3 | Org Hierarchy & RBAC | Implemented (`admin.py`, `deps.py`) | Hybrid (`Sidebar.tsx` uses mock stores) | `test_phase1d_security.py`, `test_cross_org_reports_auth.py` | Prior audit | Not Verified | **Partially Verified** |
| 4 | HCO / HCP / Affiliations (`/api/v1/crm/*`) | Implemented (25 endpoints) | Hybrid (`clients`, `doctor-profile`) | `test_phase2a_crm.py` | Prior audit | Not Verified | **Partially Verified** |
| 5 | Specialties & Territories (`/api/v1/crm/*`) | Implemented | Hybrid (`admin/territories`) | `test_phase2a_crm.py` | Prior audit | Not Verified | **Partially Verified** |
| 6 | Products, Categories & Pricing (`/api/v1/products/*`) | Implemented (14 endpoints) | API-only (`admin/products`) | `test_phase2b_products.py` | Prior audit | Not Verified | **Partially Verified** |
| 7 | Warehouses (`/api/v1/warehouses/*`) | Implemented (6 endpoints) | Hybrid (`warehouses`, `ALL_MOCK_REPS`) | `test_phase2c_inventory.py` | Prior audit | Not Verified | **Partially Verified** |
| 8 | Inventory, Stock Movements & Transfers (`/api/v1/inventory/*`) | Implemented (10 endpoints) | Hybrid (`stock/index.tsx`, `StockDetailSheet.tsx`) | `test_phase2c_inventory.py` | Prior audit | Not Verified | **Partially Verified** |
| 9 | Visits & GPS Evidence (`/api/v1/visits/*`) | Implemented (6 endpoints) | Hybrid (`visits/index.tsx`) + Mock-only (`visit-plan`) | `test_phase2d_visits_samples.py` | Prior audit | Not Verified | **Partially Verified (Mocks in UI)** |
| 10 | Samples & Quotas (`/api/v1/samples/*`) | Implemented (8 endpoints) | Hybrid | `test_phase2d_visits_samples.py` | Prior audit | Not Verified | **Partially Verified** |
| 11 | Sell-Out (`/api/v1/sell-out/*`) | Implemented (17 endpoints) | Hybrid (`sell-out/index.tsx`, `SellOutVelocity.tsx`) | `test_phase2e_sell_out.py` | Prior audit | Not Verified | **Partially Verified (Mocks in UI)** |
| 12 | Sell-In (`/api/v1/sell-in/*`) | Implemented (10 endpoints) | API-only (`sell-in/index.tsx`) | `test_phase2f_sell_in.py` | Prior audit | Not Verified | **Partially Verified** |
| 13 | Invoice Management & Manual Web Upload (`/api/v1/invoices/*`) | Implemented (9 endpoints) | Hybrid (`invoices/index.tsx`) + Mock-only (`invoice-review`, `invoices-sell-in`) | `test_phase2g_invoices.py` (1 test failing) | Prior audit | Not Verified | **Partially Verified (Mocks in UI)** |
| 14 | Credit Notes & Returns (`/api/v1/invoices/credit-notes`, `sell-out/*/return`) | Implemented | Mock-only (`returns/index.tsx`) | `test_phase2g_invoices.py`, `test_phase2e_sell_out.py` | Prior audit | Not Verified | **Partially Verified (Mocks in UI)** |
| 15 | Cash-In (`/api/v1/cash-in/*`) | Implemented (8 endpoints) | Hybrid (`cash-in/index.tsx`) | `test_phase2h_cash_in.py` | Prior audit | Not Verified | **Partially Verified** |
| 16 | Targets (`/api/v1/targets/*`) | Implemented (8 endpoints) | Hybrid (`targets/index.tsx`) | `test_phase2i_targets.py` | Prior audit | Not Verified | **Partially Verified** |
| 17 | Medical Plans / Budgets | Not separate backend module | Mock-only (`budgets/index.tsx`, `visit-plan/index.tsx`) | Frontend unit tests only | No | Not Verified | **Mocked / Not Backend-Wired** |
| 18 | Dashboards (Admin, BUM, FLM, Rep, Marketing) | Implemented (`admin/dashboard`, `reports/*`) | Hybrid (`home/index.tsx` + 9 API components) | `test_admin_dashboard.py` | Prior audit | Not Verified | **Partially Verified** |
| 19 | Reports & Analytics (`/api/v1/reports/*`) | Implemented (7 endpoints) | API-only (`reports/index.tsx`, `performance-analytics/index.tsx`) | `test_phase2j_reports.py`, `test_cross_org_reports_auth.py` | Prior audit | Not Verified | **Partially Verified** |
| 20 | CSV & XLSX Exports (`/api/v1/reports/export`) | Implemented | API-only (`reportExport.ts`) | `test_phase2j_reports.py` | Prior audit | Not Verified | **Partially Verified** |
| 21 | Settings & Audit Log | Partial (`admin.py`) | Hybrid (`admin/settings`) + Mock-only (`admin/audit-log`) | Partial | No | Not Verified | **Mocked / Partial** |
| — | OCR Engine & Telegram Bot | Implemented (`ocr_documents.py`) | Hybrid (`mockOcrService.ts`) | `test_phase2k_ocr.py` | — | — | **EXCLUDED / DEFERRED** |
