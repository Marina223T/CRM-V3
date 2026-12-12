# Formula Gaps, Conflicts & Risks — Navigen Distribution Suite

## 1. Conflicting Implementations

1. **Draft & Voided Invoice Handling in Financial Audit (`F-FIN-05`)**:
   - `backend/audit_financial_invariants.py` (L37) does not exclude `voided` or `draft` invoices, flagging them as `RECEIVABLE_MISMATCH`.
   - `FinancialReconciliationService.compute_invoice_financial_state` (`backend/app/services/financial_reconciliation_service.py:121-127`) excludes `voided` (`0.00`), but does **not** exclude `draft` invoices.
   - `CashInService.get_kpis` and `ReportService.get_financial_report` exclude both `draft` and `voided`.
2. **Sample Quota Period Filtering (`F-SMP-01`)**:
   - `QuotaService.consumed_quantity` (`visit_service.py`) filters `SampleTransaction` by `_effective_period` (`period_start..period_end`).
   - `ReportService.get_visits_medical_report` (`report_service.py`) sums all `SampleTransaction` records for `hcp_id + product_id` without date-range filtering.
3. **Sell-Out EGP Value Fallback (`F-SO-03`)**:
   - `SellOutAnalyticsService.get_summary_kpis` returns `None` if no line has `total_value_egp`.
   - `AdminDashboardService.calculate_sell_out_kpi` falls back to `COALESCE(total_value_egp, quantity * COALESCE(unit_price, 0))`.
4. **Pagination `total_pages` Formula**:
   - `inventory.py` and `warehouses.py` return `0` when `total == 0`; `sell_in.py` returns `1` (`max(1, ...)`).

## 2. Potentially Incorrect Implementation

- **Credit Note Header Subtotal (`F-FIN-04`)** (`backend/app/services/invoice_service.py`):
  - `cn_subtotal = sum(line_sub)` does not subtract `line_disc`, whereas `line_tot = (line_sub - line_disc) + line_tax`.

## 3. Hardcoded / Mock Metrics & Missing Implementations

- **Role Dashboards (`F-FE-01`)**: `BUMDashboard.tsx`, `FLMDashboard.tsx`, `MarketingDashboard.tsx`, `RepDashboard.tsx` compute KPIs client-side from `@/data/mock/*` via `src/lib/analytics/roleAnalytics.ts` instead of backend APIs.
- **Performance Analytics (`F-FE-02`)**: `src/ui/pages/performance-analytics/index.tsx` computes all metrics from `@/data/mock/*`.
- **Feature Page KPIs (`F-FE-03`)**: `SellOutMetrics.tsx`, `TargetProgressCard.tsx`, and `QuotaBreakdown.tsx` display hardcoded `mock-data`.
- **Admin Dashboard Fallbacks (`F-ADM-02`)**: `get_admin_dashboard_metrics` falls back to `net_rev * 1.15` or `500000.0` when no company/active target exists; `get_top_reps_leaderboard` defaults achievement to `100.0%` if `sales > 0` and no target exists.

## 4. Duplicate Logic

- `has_batch_row` subquery (`exists().where(batch_id.is_not(None))`) is duplicated in 5 places across `inventory_service.py`, `inventory.py`, and `warehouses.py`.
- `SellOutAnalyticsService` duplicates `gross_quantity`, `returned_quantity`, `net_quantity`, and EGP accumulation across 5 `breakdown_by_*` methods.
