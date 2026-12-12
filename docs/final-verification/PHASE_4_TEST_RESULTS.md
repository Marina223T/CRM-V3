# Phase 4 — Automated Test Results

**Date:** 2026-12-06  
**Target Database:** `navigen_test_db`

---

## 1. Backend Business Module Suites (`pytest`)
**Command:** `.\.venv\Scripts\python.exe -m pytest tests/test_phase2a_crm.py tests/test_phase2b_products.py tests/test_phase2c_inventory.py tests/test_phase2d_visits_samples.py tests/test_phase2e_sell_out.py tests/test_phase2f_sell_in.py tests/test_phase2g_invoices.py tests/test_phase2h_cash_in.py tests/test_phase2i_targets.py tests/test_phase2j_reports.py tests/test_phase1_financial_remediation.py -q`  
**Result:** **226 passed, 0 failed, 16 warnings** (215.67s)

*(Combined with Phase 2 [49 passed] and Phase 3 [12 passed]: **287 passed, 0 failed** across all in-scope backend suites.)*

## 2. Frontend Test Suite (`pnpm test`)
**Command:** `pnpm test` (`node --loader ./tests/loader.mjs --experimental-strip-types --test ...`)  
**Result:** **326 passed, 3 failed** (16.53s)

- **Phase 3 Investigation:** The 3 Phase 3 hierarchy/RBAC test files (`authorization-permission-integrity.test.ts`, `hierarchy-approval-engine.test.ts`, `hierarchy-location-roles.test.ts`) **all PASSED** when invoked via `pnpm test`. The earlier `ERR_MODULE_NOT_FOUND` was a test-runner invocation issue (missing `--loader ./tests/loader.mjs --experimental-strip-types`).
- **3 Remaining Frontend Unit Test Failures:**
  1. `Authoritative Dashboard & Reporting Convergence: Dashboard KPIs and Reports match primary store aggregations exactly`
  2. `Double Visit counts as ONE customer visit and primary rep remains visit owner`
  3. `1.4 Excel Export: Bulk export strictly excludes unconfirmed invoices and returns { exported: false } when empty`
