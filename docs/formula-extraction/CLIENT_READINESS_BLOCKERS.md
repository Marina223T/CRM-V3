# Client-Readiness Blockers (Severity-Ranked)

| Severity | Blocker | Impact | Location |
|---|---|---|---|
| **P0 (Critical)** | `F-FIN-04`: Credit Note header `total_amount` ignores `line_discount` | Overstates credit notes and understates `remaining_receivable` on discounted invoices | `backend/app/services/invoice_service.py:720-740` |
| **P0 (Critical)** | `F-FE-01` / `F-FE-02` / `F-FE-03`: 4 role dashboards (`BUM`, `FLM`, `Marketing`, `Rep`), `PerformanceAnalyticsPage`, `SellOutMetrics`, `TargetProgressCard`, `QuotaBreakdown` display mock/hardcoded data | Client sees fake numbers instead of live database figures | `src/lib/analytics/roleAnalytics.ts`, `src/ui/pages/performance-analytics/index.tsx`, `SellOutMetrics.tsx`, `TargetProgressCard.tsx`, `QuotaBreakdown.tsx` |
| **P1 (High)** | `F-FIN-05`: `draft` invoices flagged as `RECEIVABLE_MISMATCH` by `audit_all_financial_invariants` and `audit_financial_invariants.py` | Financial invariant audit endpoint (`GET /api/v1/cash-in/audit/financial-invariants`) fails (`audit_passed: false`) | `financial_reconciliation_service.py:121-127`, `audit_financial_invariants.py:37` |
| **P1 (High)** | 3 test/seed invoices (`INV-DASH-98512b`, `INV-REP-9a8e9c`, `INV-REP-fccf5b`) have `credited_amount` with no `credit_notes` rows | Fails financial invariant audit | `navigen_db` (`invoices` table) |
| **P2 (Medium)** | `F-ADM-02`: `get_admin_dashboard_metrics` falls back to `net_rev * 1.15` or `500000.0` when no target exists | Displays estimated/hardcoded quota % as if it were an actual target | `backend/app/services/admin_dashboard_service.py` |
| **P2 (Medium)** | `F-SMP-01`: `ReportService.get_visits_medical_report` omits period filter on sample quota consumption | Medical report quota consumption disagrees with `QuotaService.get_quota_status` | `backend/app/services/report_service.py` |
| **P3 (Low)** | `F-SO-03`: `SellOutAnalyticsService` returns `None` when `total_value_egp` is null, while `AdminDashboardService` falls back to `quantity * unit_price` | Minor EGP discrepancy if `total_value_egp` is unpopulated | `sell_out_service.py` vs `admin_dashboard_service.py` |
