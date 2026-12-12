# Phase 3: Frontend Real-Data Report

## Connected to Real Backend APIs (3 of 8)
1. **`SellOutMetrics.tsx`**: Connected to `sellOutApi.getSummaryKPIs()` (`GET /api/v1/sell-out/analytics/summary`).
2. **`TargetProgressCard.tsx`**: Connected to `targetsApi.getSummary()` (`GET /api/v1/targets/summary`).
3. **`QuotaBreakdown.tsx`**: Connected to `targetsApi.getSummary()` (`GET /api/v1/targets/summary`, rendering `by_type` with loading/error/empty states).

## Still Using Mock / Hardcoded Data (5 of 8 + ReportFilters)
- `BUMDashboard.tsx`, `FLMDashboard.tsx`, `RepDashboard.tsx`, `MarketingDashboard.tsx` (`src/lib/analytics/roleAnalytics.ts` -> `@/data/mock/*`)
- `src/ui/pages/performance-analytics/index.tsx` (`@/data/mock/*`)
- `ReportFilters.tsx` (`usersStore` from `@/data/mock/users`)

## TypeScript Check
- `npx tsc --noEmit`: **Passed (0 errors)**.
