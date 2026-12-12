# Frontend Real-Data Readiness Audit

| Component / Page | Current Source | Status | Required Backend Endpoint |
|---|---|---|---|
| `AdminDashboard.tsx` | `GET /api/v1/admin/dashboard` | **Real API** | Existing |
| `BUMDashboard.tsx` | `roleAnalytics.ts` (`@/data/mock/*`) | **Mock** | Role-scoped dashboard endpoint (e.g. `GET /api/v1/reports/*` or dedicated `/dashboard/bum`) |
| `FLMDashboard.tsx` | `roleAnalytics.ts` (`@/data/mock/*`) | **Mock** | Role-scoped dashboard endpoint |
| `RepDashboard.tsx` | `roleAnalytics.ts` (`@/data/mock/*`) | **Mock** | Role-scoped dashboard endpoint |
| `MarketingDashboard.tsx` | `roleAnalytics.ts` (`@/data/mock/*`) | **Mock** | Role-scoped dashboard endpoint |
| `PerformanceAnalyticsPage` | `@/data/mock/*` | **Mock** | `GET /api/v1/sell-out/analytics/*` + `GET /api/v1/sell-in/analytics/summary` |
| `SellOutMetrics.tsx` | `../mock-data` | **Hardcoded** | `GET /api/v1/sell-out/analytics/summary` |
| `TargetProgressCard.tsx` | `../mock-data` | **Hardcoded** | `GET /api/v1/targets/summary` |
| `QuotaBreakdown.tsx` | `../mock-data` | **Hardcoded** | `GET /api/v1/targets` / `GET /api/v1/targets/summary` |
| `StockPage` | `inventoryClient` (API) | **Real API** (client-side sum of returned rows) | Existing |
| `ReportsPage` | `GET /api/v1/reports/*` | **Real API** (`ReportFilters.tsx` uses mock `usersStore` for dropdown) | Existing (replace `usersStore` with `/api/v1/users`) |
