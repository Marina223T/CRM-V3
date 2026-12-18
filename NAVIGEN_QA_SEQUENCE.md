# Navigen CRM — Recommended QA Testing Sequence

> **Rule:** Execute workflows in dependency order below. Never test downstream transactions (e.g., Cash-In, Returns, Stock Count) before their Tier 1/2 prerequisites exist. For automated tests, always use `navigen_test_db`; never reset or corrupt `navigen_db`.

---

## Phase 0 — Environment & Health Pre-Check
1. Verify backend health: `GET /api/v1/health` → `200 OK`, `status: "healthy"`, `database: "ok"`.
2. Verify frontend loads (`http://localhost:3000/` or staging URL) with `0` console errors.

---

## Phase 1 — Identity, Users & Roles
1. **Admin Login & Session Persistence:** Log in as Admin → refresh page → confirm session persists (`GET /api/v1/auth/me` = `200`) → confirm `user_login` in `audit_logs`.
2. **Multi-Role Setup (if testing RBAC live):** Invite/approve at least 1 **BUM**, 1 **FLM** (under BUM), and 1 **Rep** (under FLM) so hierarchy scoping can be tested.

---

## Phase 2 — Master Data Setup (Parallel)
3. **Territories:** Create `QA Territory 001` → assign Rep → refresh and verify persistence.
4. **HCP & HCO:**
   - **Add Pharmacy (HCO):** Confirm **no** Class A/B/C field appears; select Rep; save and verify `hcos` row.
   - **Add Doctor (HCP):** Confirm Class A/B/C **is** present; assign territory/region; save and verify `hcps` row.
5. **Products & Packaging:**
   - Create `QA-PRD-001` with Arabic & English names and price `100.00 EGP`.
   - Open details → add packaging `Box of 10` (`conversion_factor = 10`, default).
   - Test English & Arabic search + page refresh.
6. **Warehouses & Assignments:**
   - Create `QA-WH-001` (and a second warehouse e.g. `WH-2326` for transfer testing).
   - Open `WarehouseDetailDrawer` → assign Admin/operator user → refresh and verify persistence.

---

## Phase 3 — Inventory Lifecycle
7. **Stock Receipt & Batch Creation:** Receive `20` packages (`200` base units) of `QA-PRD-001` into `QA-WH-001` batch `QA-BATCH-001` (exp `2027-12-31`).
   - Verify `StockDetailSheet` shows **On Hand: 200**, **Available: 200**, **Unit Price: EGP 100**, **Batch: QA-BATCH-001**.
8. **Ledger Reconciliation:** Click **Reconcile Ledger** → expected `0 discrepancies`.
9. **Stock Count:** Open **Stock Count** → select `QA-PRD-001`, `QA-WH-001`, `QA-BATCH-001` → verify `System Book Quantity = 200 units` and live Variance calculation.
10. **Stock Transfer, Issue, Adjustment & Reversal:**
    - Transfer `10` units from `QA-WH-001` to second warehouse → verify both balances update.
    - Issue `2` units → reverse that movement → verify immutable reversal movement restores exact balance and reconciliation remains `0 discrepancies`.

---

## Phase 4 — Field Operations (Visit Plans & Visits)
11. **Visit Plan Create & Submit:** Create a plan with ≥ 1 HCP stop → save Draft → click **Submit** → status becomes `Pending Approval`, appears in **Approval Queue**.
12. **Edit Preservation & Approval Reset:**
    - Click **Edit Plan** → verify Title, Period Start/End, Notes, and Planned Stops load.
    - Approve plan → confirm `Approved` status and `Today's Scheduled Route` (with `Africa/Cairo` date) displays today's stops.
    - Edit an `Approved` plan → confirm status resets to `Pending Approval` and returns to Approval Queue (`1`).
13. **Visit Execution:** Log a planned visit against an approved stop → complete visit → verify plan item becomes `Completed`. *(Skip per-user sample buffer deduction until feature is implemented.)*

---

## Phase 5 — Commercial Sales, Cash-In & Returns
14. **Sell-In & Invoice Issue:** Create Sell-In order / Draft Invoice for `QA-PRD-001` → **Admin** issues invoice (`POST /api/v1/invoices/{id}/issue`) → verify non-Admin gets `403`, invoice status becomes `issued`, and saleable stock deducts via FEFO.
15. **Cash-In Collection:** Record a partial Cash-In receipt allocated to the issued invoice → verify `Invoice.remaining_receivable` decreases and status becomes `partially_paid`.
16. **Physical Returns & Credit Notes:**
    - Create a **Return Request** against the issued invoice (`request_status = pending`).
    - **Admin** receives goods into `QA-WH-001` (`receiving_status = received`) → verify stock enters **Quarantine** (not Available).
    - **Admin** inspects & classifies (`saleable_qty` / `quarantine_qty` / `damaged_qty`) → verify only `saleable_qty` enters Available stock and `Reconcile Ledger` stays `0 discrepancies`.
    - **Admin** approves financial credit (`financial_status = approved`) → verify `CreditNote` is created and `Invoice.remaining_receivable` updates accurately.
    - Verify non-Admin gets `403` on Receive, Inspect, and Approve Credit.
17. **Sell-Out:** Create Distributor/Warehouse → record Sell-Out transaction → verify Sell-Out analytics update.

---

## Phase 6 — Targets, Budgets, Reports & Audit Logs
18. **Targets & Budgets:** Create a Territory/Product Target and a Budget + Expense → verify achievement/summary updates.
19. **Reports & Exports:** Load Sales, Inventory, Financial, Visits, and Targets reports → export CSV/XLSX → verify `report_export_logs` records the export.
20. **Audit Logs:** Open Audit Logs → confirm every create/approve/reject/stock/invoice/return action above is recorded with actor and timestamp.
