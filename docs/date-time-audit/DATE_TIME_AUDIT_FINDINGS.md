# Date & Time Audit Findings

## Confirmed Defect Fixed
1. **Frontend `toISOString().slice(0, 10)` 1-Day Shift in `Africa/Cairo` (UTC+2 / UTC+3)**:
   - **Files**: `BUMDashboard.tsx`, `FLMDashboard.tsx`, `RepDashboard.tsx`, `MarketingDashboard.tsx`, `performance-analytics/index.tsx`.
   - **Cause**: `new Date(year, month, 1).toISOString().slice(0, 10)` converted local midnight (`00:00` Cairo) to UTC (`22:00` or `21:00` on the **previous day**), shifting `start_date` back by 1 day into the prior month.
   - **Fix**: Replaced with local `YYYY-MM-DD` formatting (`getFullYear()`, `getMonth() + 1`, `getDate()`).

## Remaining Observations
- `backend/app/api/v1/inventory.py:95` uses `date.today()` (server local date) for expiry status classification.
- Legacy `src/data/mock/*` files still contain `toISOString()`, but they are no longer used by the 9 real-API-backed components.
