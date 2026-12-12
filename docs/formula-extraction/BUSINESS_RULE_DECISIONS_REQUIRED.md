# Business Rule Decisions Required

## 1. `F-CASH-04` — Collection Rate Date & Invoice Scope
- **Question**: Should Collection Rate (`total_collected / net_invoiced * 100`) for a date range include all confirmed receipts in that period (which can exceed `100%` when collecting historical invoices), or only receipts allocated to invoices issued in that same period?
- **Recommended**: Keep period-based cash collected / period-based net invoiced, and cap or clearly label cross-period collections in the UI.

## 2. `F-ADM-02` — Missing Target Behavior
- **Question**: When no company/active target exists for the period, should `AdminDashboard` display `N/A` / `null` instead of falling back to `net_rev * 1.15` or `500000.0` (and `100.0%` for reps)?
- **Recommended**: Return `null` / `target_configured: false` and display `"No target set"` in the UI rather than fabricated estimates.

## 3. `F-SO-03` — Canonical EGP Sell-Out Value
- **Question**: Should `SellOutAnalyticsService` adopt `COALESCE(total_value_egp, quantity * COALESCE(unit_price, 0))` (matching `AdminDashboardService`), or should `total_value_egp` be required?
- **Recommended**: Standardize both services on `COALESCE(total_value_egp, quantity * COALESCE(unit_price, 0))`.

## 4. `F-SMP-01` — Sample Quota Reporting Period
- **Question**: Should `ReportService.get_visits_medical_report` filter `SampleTransaction` by the policy's `_effective_period` (matching `QuotaService.get_quota_status`)?
- **Recommended**: Yes, align `ReportService` with `QuotaService._effective_period`.
