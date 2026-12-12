# Phase 11 — Frontend–Backend Integration Inventory

**Date:** 2026-12-06  
**Exclusions:** OCR Engine Integration & Telegram Bot Integration (explicitly OUT OF SCOPE).

---

## Summary Counts (28 Page Entrypoints in `src/ui/pages/`)
- **Fully API-Backed (`index.tsx` + services):** **5** (`admin/products`, `performance-analytics`, `reports`, `sell-in`, `profile`)
- **Hybrid (API services + mock stores/`ALL_MOCK_REPS`/child mock components):** **15** (`admin`, `admin/settings`, `admin/territories`, `admin/users`, `cash-in`, `clients`, `doctor-profile`, `home`, `invoices`, `login`, `sell-out`, `stock`, `targets`, `visits`, `warehouses`)
- **Mock-Only (0 backend API imports):** **8** (`admin/audit-log`, `budgets`, `distribution-overview`, `invoice-review`, `invoices-sell-in`, `more`, `returns`, `visit-plan`)
