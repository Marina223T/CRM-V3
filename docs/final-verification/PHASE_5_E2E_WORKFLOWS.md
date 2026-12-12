# Phase 5 — End-to-End Business Workflows

**Date:** 2026-12-06  
**Target Database:** `navigen_test_db` (reconfirmed via `SELECT current_database()`)  
**Exclusions:** OCR Engine & Telegram Bot (explicitly excluded/deferred).

---

## E2E Workflow Verification Matrix

| Workflow | Backend E2E (`pytest` on `navigen_test_db`) | Frontend Data Source | Browser E2E | Overall Verdict |
|---|---|---|---|---|
| **A. Rep Workflow** (Login, territory/customers, visit, samples, GPS, quota) | **PASS** (`test_phase2a_crm.py`, `test_phase2d_visits_samples.py`) | Hybrid (`visits/index.tsx`, `clients/index.tsx` + mock stores) | **BLOCKED** (no isolated test frontend) | **PASS (Backend) / BLOCKED (Browser)** |
| **B. Inventory Workflow** (Warehouse stock, movements, transfers, RBAC) | **PASS** (`test_phase2c_inventory.py`) | Hybrid (`stock/index.tsx`, `warehouses/index.tsx`) | **BLOCKED** | **PASS (Backend) / BLOCKED (Browser)** |
| **C. Sales & Invoice Workflow** (Manual invoice, validation, approval, credit notes, returns) | **PASS** (`test_phase2f_sell_in.py`, `test_phase2g_invoices.py`, `test_phase2e_sell_out.py`) | Hybrid (`invoices/index.tsx`) + Mock-only (`invoice-review`, `invoices-sell-in`, `returns`) | **BLOCKED** | **PASS (Backend) / Mock UI Gaps** |
| **D. Cash-In Workflow** (Collection, Decimal math, balances, no inventory mutation) | **PASS** (`test_phase2h_cash_in.py`) | Hybrid (`cash-in/index.tsx`) | **BLOCKED** | **PASS (Backend) / BLOCKED (Browser)** |
| **E. Medical Plan Workflow** (Submit plan, manager approval, edit resets to Pending) | **NOT IMPLEMENTED** (No separate backend medical plan module) | Mock-only (`budgets/index.tsx`, `visit-plan/index.tsx`) | **BLOCKED** | **GAP (Mock-only, no backend)** |
| **F. Targets & Reporting** (Targets, dashboard aggregations, role visibility, exports) | **PASS** (`test_phase2i_targets.py`, `test_phase2j_reports.py`, `test_admin_dashboard.py`) | API-only (`reports`, `performance-analytics`) + Hybrid (`targets`, `home`) | **BLOCKED** | **PASS (Backend) / BLOCKED (Browser)** |

---

## Root Causes of the 3 Failing Frontend Unit Tests (`pnpm test`: 326 passed, 3 failed)
1. `tests/cross-module-consistency.test.ts:529` — `totalOverdue` assertion `25000 !== 15000` (mock store overdue fixture drift).
2. `tests/double-visit-regional-participants.test.ts:391` — `0 !== 1` (mock store date filter vs. hardcoded fixture date).
3. `tests/three-enhancements.test.ts:80` — Excel export returned `{ count: 2, exported: true }` instead of `{ exported: false }` (mock `invoicesStore` contains 2 pre-seeded confirmed invoices).
