# Formula Source Index — Navigen Distribution Suite

## 1. Backend Services & Endpoints

| Module | File Path | Key Functions / Methods | API Endpoints |
|---|---|---|---|
| **Inventory** | `backend/app/services/inventory_service.py`, `backend/app/api/v1/inventory.py`, `warehouses.py` | `convert_to_base_units`, `record_receipt`, `record_issue`, `transfer_stock`, `adjust_stock`, `reverse_movement`, `reconcile_ledger`, `list_balances`, `get_product_stock_summary` | `GET /api/v1/inventory/balances`, `GET /api/v1/inventory/reconciliation`, `POST /api/v1/inventory/movements/*`, `GET /api/v1/warehouses` |
| **Products** | `backend/app/services/product_service.py` | `create_product` | `POST /api/v1/products` |
| **Sell-In** | `backend/app/services/sell_in_service.py`, `backend/app/api/v1/sell_in.py` | `create_order`, `_enrich_order`, `dispatch_stock`, `confirm_delivery`, `get_summary_kpis` | `POST /api/v1/sell-in/orders`, `POST /api/v1/sell-in/orders/{id}/dispatch`, `GET /api/v1/sell-in/analytics/summary` |
| **Sell-Out** | `backend/app/services/sell_out_service.py` | `_enrich`, `create_transaction`, `create_return`, `SellOutAnalyticsService.get_summary_kpis`, `breakdown_by_*` | `POST /api/v1/sell-out/transactions/{id}/return`, `GET /api/v1/sell-out/analytics/summary` |
| **Invoices & Credit Notes** | `backend/app/services/invoice_service.py`, `backend/app/api/v1/invoices.py` | `create_draft`, `void_invoice`, `create_credit_note`, `_enrich_invoice` | `POST /api/v1/invoices`, `POST /api/v1/invoices/{id}/credit-notes` |
| **Cash-In** | `backend/app/services/cash_in_service.py`, `backend/app/api/v1/cash_in.py` | `create_receipt`, `void_receipt`, `get_kpis` | `POST /api/v1/cash-in/receipts`, `GET /api/v1/cash-in/audit/financial-invariants` |
| **Financial Reconciliation** | `backend/app/services/financial_reconciliation_service.py`, `backend/audit_financial_invariants.py` | `calculate_remaining_receivable`, `compute_invoice_financial_state`, `reconcile_invoice`, `get_distributor_balances`, `audit_all_financial_invariants` | `GET /api/v1/cash-in/audit/financial-invariants` |
| **Reports** | `backend/app/services/report_service.py`, `backend/app/api/v1/reports.py` | `get_sales_distribution_report`, `get_visits_medical_report`, `get_inventory_report`, `get_financial_report`, `get_targets_performance_report` | `GET /api/v1/reports/*` |
| **Targets** | `backend/app/services/target_service.py`, `backend/app/api/v1/targets.py` | `compute_achievement`, `CALCULATORS`, `get_summary`, `get_rep_leaderboard` | `GET /api/v1/targets/*` |
| **Admin Dashboard** | `backend/app/services/admin_dashboard_service.py`, `backend/app/api/v1/admin.py` | `calculate_invoice_net_revenue`, `calculate_sell_out_kpi`, `calculate_doctor_visit_frequency`, `get_product_commercial_matrix`, `get_cash_collection_kpi`, `get_admin_dashboard_metrics`, `get_top_reps_leaderboard` | `GET /api/v1/admin/dashboard` |
| **Visits & Samples** | `backend/app/services/visit_service.py`, `backend/app/api/v1/samples.py` | `QuotaService.get_quota_status`, `SampleService.distribute`, `list_quota_policies` | `GET /api/v1/samples/quotas/status` |
| **OCR** | `backend/app/services/document_validation_service.py`, `document_intake_service.py` | `validate_and_match`, `_match_products`, `create_draft_invoice_from_document` | `POST /api/v1/ocr-documents/*` |

## 2. Frontend Consumers & Client-Side Calculators

| File Path | Component / Function | Data Source |
|---|---|---|
| `src/ui/pages/home/components/AdminDashboard.tsx` | `AdminDashboard` | API (`GET /api/v1/admin/dashboard`) |
| `src/lib/analytics/roleAnalytics.ts` | `getBUMDashboardMetrics`, `getFLMDashboardMetrics`, `getRepDashboardMetrics`, `getMarketingDashboardMetrics` | Mock (`@/data/mock/*`) |
| `src/ui/pages/performance-analytics/index.tsx` | `PerformanceAnalyticsPage` | Mock (`@/data/mock/*`) |
| `src/ui/pages/reports/index.tsx` | `ReportsPage` | API (`GET /api/v1/reports/*`) |
| `src/ui/pages/sell-in/components/SellInMetrics.tsx` | `SellInMetrics` | API (`sell-in-service.ts`) |
| `src/ui/pages/sell-out/components/SellOutMetrics.tsx` | `SellOutMetrics` | Hardcoded (`../mock-data`) |
| `src/ui/pages/targets/components/TargetProgressCard.tsx`, `QuotaBreakdown.tsx` | `TargetProgressCard`, `QuotaBreakdown` | Hardcoded (`../mock-data`) |
| `src/ui/pages/stock/index.tsx` | `StockPage` | API (`inventoryClient`) + client-side sum |
