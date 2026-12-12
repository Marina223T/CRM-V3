# Phase 11 — Remaining Backend & Frontend Integration Gaps

**Date:** 2026-12-06

## 1. Missing Backend Capabilities (Confirmed via `backend/app/api/v1/*.py`)
- **Medical Plans / Budgets (`budgets/index.tsx`):** No backend router, model, or approval-reset endpoint exists for Medical Plans / Budgets.
- **Visit Plans (`visit-plan/index.tsx`):** No backend router exists for Visit Plans / route stops.
- **Admin Audit Log (`admin/audit-log/index.tsx`):** `AuditLog` model exists, but no `GET /api/v1/admin/audit-logs` endpoint is exposed in `backend/app/api/v1/admin.py`.

## 2. Remaining Mock-Only / Hybrid UI Dependencies
- **Mock-Only Pages (8):** `admin/audit-log`, `budgets`, `distribution-overview`, `invoice-review`, `invoices-sell-in`, `more`, `returns`, `visit-plan`.
- **Shared Mock Dependencies:** `ALL_MOCK_REPS` in `RecordFormDrawer.tsx` (imported by 10 components); `Sidebar.tsx` / `Header.tsx` / `NotificationsDrawer.tsx` reading mock stores.
