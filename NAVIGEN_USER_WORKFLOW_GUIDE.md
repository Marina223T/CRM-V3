# Navigen CRM — Business User Workflow Guide

> **Scope & Accuracy Notice:** This guide reflects the **actual implemented behavior** of Navigen CRM (`D:\CRM-V3`) as verified in source code and database models. Telegram integration has been **removed**, OCR Engine Integration is **deferred** (`OCR_ENABLED=false` in production), and several specific UI gaps are explicitly flagged below.

---

## Quick Status Legend
- **Implemented:** End-to-end Frontend → FastAPI → PostgreSQL persistence & audit logging.
- **Partial / UI Gap:** Backend exists or UI exists, but a specific step has a known limitation.
- **Deferred:** Explicitly excluded from the current release (`OCR Engine` automatic extraction).

---

## 1. Authentication & User Management
- **Purpose:** Secure login/logout, session management, email verification, password reset, and Admin control over user invitations, registrations, roles, managers, and permissions.
- **Who can use it:** All users for login/profile (`POST /api/v1/auth/login`, `POST /api/v1/auth/logout`, `GET /api/v1/auth/me`, `POST /api/v1/auth/change-password`); **Admin only** for user administration (`backend/app/api/v1/admin.py`).
- **Prerequisites:** At least one initial Admin user (created via `backend/scripts/bootstrap_admin.py` using `ADMIN_BOOTSTRAP_PASSWORD`).
- **Step-by-step Workflow:**
  1. **Invite / Register:** Admin sends an invitation (`POST /api/v1/admin/invitations`) or a user registers (`POST /api/v1/auth/register`).
  2. **Approve Registration:** Admin reviews pending registrations (`GET /api/v1/admin/registrations/pending`) and approves (`POST /api/v1/admin/registrations/{id}/approve`) or rejects (`.../reject`).
  3. **Login:** User signs in on the Login page; backend sets `HttpOnly` `navigen_session` cookie + `navigen_csrf` double-submit token and creates a `SessionModel` row (`sessions` table).
  4. **Manage Users:** Admin can activate/deactivate users, assign direct managers (`POST /api/v1/admin/users/{id}/manager`), or update granular permissions (`PUT /api/v1/admin/users/{id}/permissions`).
- **DB Records & Dependencies:** `users`, `sessions`, `invitations`, `email_verification_tokens`, `password_reset_tokens`, `user_permissions`, `audit_logs`. Almost every module depends on `users` and `user.role`.
- **Common Mistakes:** Rate-limiter triggers `429 Too Many Requests` after 5 failed/repeated logins within 5 minutes.

---

## 2. Roles, Permissions & Organization Hierarchy
- **Roles (`User.role`):**
  1. `admin` — Full company-wide access, invoice issuance, credit-note approval, physical return receiving/inspection, stock adjustments, user management.
  2. `business_unit_manager` (BUM) — Scoped to users/data in the same `business_unit`.
  3. `first_line_manager` (FLM) — Scoped to direct reports (`User.manager_id == flm.id`) and assigned territories/warehouses.
  4. `rep` (Medical Representative) — Scoped to own visits, own visit plans, assigned HCPs/HCOs/territories, and assigned warehouses.
  5. `marketing_manager` — Analytics/campaigns/budgets visibility; blocked from OCR invoice documents (`_check_ocr_access` in `backend/app/api/v1/ocr_documents.py`).
- **Hierarchy:** `User.manager_id` defines Rep → FLM → BUM reporting lines (`GET /api/v1/admin/hierarchy`).

---

## 3. Territories
- **Purpose:** Group geographic sales areas, set regional targets, and restrict Rep/Manager access to HCPs, HCOs, and Visit Plans.
- **Who can use it:** Read for authenticated users; Create/Edit/Delete/Assign for Admin (`backend/app/api/v1/crm.py`).
- **Mandatory Fields:** `name` (Territory name). Optional: `name_ar`, `region`, `target`, `target_currency` (`EGP`).
- **Workflow:** Admin creates a territory (`POST /api/v1/crm/territories`) → assigns users (`POST /api/v1/crm/territories/{id}/assign`).
- **DB & Downstream:** `territories`, `user_territory_assignments`. Used by `hcps`, `hcos`, `visit_plans` (territory check on planned stops), `targets`, and `reports`.

---

## 4. HCP & HCO Management (`src/ui/pages/clients/index.tsx`)
- **Purpose:** Maintain directories of **HCPs** (Doctors / Healthcare Professionals) and **HCOs** (Pharmacies, Distributors, Warehouses, Hospitals, Clinics, Medical Centers).
- **Mandatory Fields:**
  - **HCP:** `full_name`, `classification` (`Class A`, `Class B`, or `Class C`). Optional: `specialty_id`, `territory_id`, `region`, `assigned_rep_id`, `latitude`/`longitude`.
  - **HCO:** `name`, `hco_type` (`pharmacy`, `distributor`, `warehouse`, `hospital`, `clinic`, `medical_center`). **Important Rule:** HCO forms do **not** display or require HCP Class A/B/C.
- **Workflow:** Open **Clients / Customers** → **Add Doctor** (HCP) or **Add Pharmacy / HCO** → assign Region, Territory, and Rep (optional) → Save (`POST /api/v1/crm/hcps` or `POST /api/v1/crm/hcos`).
- **Known UI Note:** The HCP/HCO **Affiliations** "Link" button in the UI (`HcpHcoAffiliation`) is currently unimplemented/deferred (do not rely on linking in the UI yet).
- **Downstream:** Required by `visit_plans`, `visits`, `samples`, `sell_in_orders`, and `invoices`.

---

## 5. Products & Pricing (`src/ui/pages/admin/products/`)
- **Purpose:** Master pharmaceutical catalog with base units, Arabic/English names, packaging conversions, and active unit prices.
- **Who can use it:** Read for all authenticated users; Create/Edit/Archive/Pricing/Packaging for Admin (`backend/app/api/v1/products.py`).
- **Mandatory Fields:** `code` (unique SKU), `name`, `price` (>= 0). Optional: `name_ar`, `category_id`, `dosage_form`, `strength`, `standard_pack`, `base_unit` (`unit`).
- **Workflow:**
  1. Create Product (`POST /api/v1/products`) → creates `Product` + active `ProductPrice` (`product_prices`) + `AuditLog` (`product_created`).
  2. Click product → open Detail Modal → add **Packaging** (`POST /api/v1/products/{id}/packagings`, e.g., `Box of 10`, `conversion_factor = 10`, `is_default = true`).
  3. Update Price or Edit/Archive (`PATCH /api/v1/products/{id}`). Products referenced by batches, movements, or invoices cannot be hard-deleted.
- **Downstream:** Required by `batches`, `stock_balances`, `stock_movements`, `sell_in_orders`, `invoices`, `sell_out_transactions`, `samples`, and `targets`.

---

## 6. Warehouses & Assignments (`src/ui/pages/warehouses/`)
- **Purpose:** Define physical storage hubs and control which users can view or operate each warehouse.
- **Who can use it:** Admin creates/edits warehouses and manages user assignments (`backend/app/api/v1/warehouses.py`). Non-Admin users only see warehouses assigned to them (`WarehouseService.get_accessible_warehouse_ids`).
- **Mandatory Fields:** `code`, `name`, `warehouse_type` (`main`, `sub`, `rep_custody`, etc.), `capacity_units`.
- **Workflow:** Create Warehouse (`POST /api/v1/warehouses`) → open `WarehouseDetailDrawer` → assign eligible users (`POST /api/v1/warehouses/{id}/assignments` with role `operator`/`viewer`) or unassign (`DELETE`).
- **DB & Downstream:** `warehouses`, `warehouse_user_assignments`, `audit_logs` (`WAREHOUSE_CREATE`, `WAREHOUSE_ASSIGN_USER`).

---

## 7. Batches, Stock Receipts, Issues, Transfers, Adjustments & Reversals (`src/ui/pages/stock/`)
- **Purpose:** Track batch-level pharmaceutical inventory with expiry dates, FEFO allocation, immutable movement ledger, and 3-bucket stock accounting (`available/saleable`, `quarantine`, `damaged`, plus `reserved`).
- **Prerequisites:** Active **Product** (with optional Packaging) and active **Warehouse**.
- **Workflows:**
  1. **Receive Stock (`POST /api/v1/inventory/movements/receipt`):** Creates/matches `Batch` (`batches` by `product_id + batch_number + expiry_date`), adds immutable `StockMovement` (`receipt`), and increments both batch-level and aggregate (`batch_id = NULL`) `StockBalance` (`stock_balances`). *Note:* If packaging is used/default, quantity is multiplied by `conversion_factor` into base units.
  2. **Issue Stock (`POST /api/v1/inventory/movements/issue`):** Deducts only from **saleable, non-expired** stock (uses FEFO if `batch_id` is omitted). Blocks negative stock, expired batches, quarantined, or damaged stock.
  3. **Transfer Stock (`POST /api/v1/inventory/transfers`):** Atomically moves stock between distinct `source_warehouse_id` and `destination_warehouse_id`, preserving `batch_id` and stock classification (`WarehouseTransfer` + `StockMovement`).
  4. **Adjust Stock (`POST /api/v1/inventory/movements/adjustment`, Admin only):** Sets physical quantity and records adjustment `StockMovement`.
  5. **Reverse Movement (`POST /api/v1/inventory/movements/{id}/reverse`):** Never deletes or overwrites history; creates a compensating reversal `StockMovement` restoring the exact original bucket/classification.
  6. **Reconcile Ledger (`GET /api/v1/inventory/reconciliation`):** Verifies `StockBalance` matches `StockMovement` sum across saleable, quarantine, and damaged buckets.
- **Common Mistake:** Entering package count vs base units — always verify whether a default packaging (e.g. `Box of 10`) is active when receiving/issuing.

---

## 8. Stock Count (`RecordFormDrawer` — `Stock count`)
- **Purpose:** Physical cycle count against a specific Product, Warehouse, and Batch, showing live `System Book Quantity` and `Variance` (`Counted - System`).
- **Who can use it:** Admin (`POST /api/v1/inventory/movements/adjustment` requires `require_admin`).
- **Prerequisites:** Active Product, authorized Warehouse, and existing Batch balance in that warehouse.
- **Workflow:** Open **Stock Count** → select **Product** → select **Warehouse / Hub** → select **Batch Number** → system loads `System Book Quantity` from `GET /api/v1/inventory/balances` → enter **Physical Counted Quantity** → review live Variance → Save (`adjustStock`).

---

## 9. Sell-In & Invoices (`src/ui/pages/invoices-sell-in/`, `src/ui/pages/invoices/`)
- **Purpose:** Manage commercial sales orders (`SellInOrder`), dispatches (`SellInDispatch`), and customer financial invoices (`Invoice`).
- **Prerequisites:** Active Customer (`HCO`), Active `Product` (with price), and `Warehouse` (with available saleable stock when issuing).
- **Workflow:**
  1. **Sell-In Order:** Create order (`POST /api/v1/sell-in/orders`) → manager/Admin approves (`.../approve`) or rejects (`.../reject`) → record dispatch (`SellInDispatch`) if applicable.
  2. **Draft Invoice:** Create draft invoice (`POST /api/v1/invoices/draft`) → status `draft`.
  3. **Issue Invoice (Admin Only):** Only `admin` can issue (`POST /api/v1/invoices/{id}/issue`). Non-Admin roles receive `403 Forbidden`. Issuing locks financial totals (`Decimal` arithmetic), deducts saleable stock via FEFO, and sets `remaining_receivable`.
- **Statuses:** `draft` → `issued` / `partially_paid` / `paid` / `credited` / `void`.

---

## 10. Sell-Out (`src/ui/pages/sell-out/`)
- **Purpose:** Track secondary sales from Distributors / Distributor Warehouses to pharmacies/clinics, with live analytics (`SellOutMetrics`, `SellOutVelocity`).
- **Prerequisites:** `Distributor` (`POST /api/v1/sell-out/distributors`), `DistributorWarehouse`, `Product`, and eligible Rep user.
- **Workflow:** Record transaction (`POST /api/v1/sell-out/transactions`) → creates `SellOutTransaction` & `SellOutLine` → updates live analytics endpoints (`/analytics/summary`, `/by-product`, `/by-distributor`, `/by-rep`, `/by-territory`).

---

## 11. Physical Goods Returns & Credit Notes (`src/ui/pages/returns/`)
- **Purpose:** Separately manage **Physical Returns** (warehouse receiving, inspection, and 3-bucket disposition) and **Financial Credit Notes** (Admin-only financial credit against issued invoices).
- **Prerequisites:** An **issued** `Invoice` (`remaining_receivable > 0`, returnable line quantities > 0).
- **Strict Role Rules:**
  - Authorized non-Rep roles (within territory/rep scope) may submit a **Return Request** (`POST /api/v1/returns`) or a pending commercial **Credit Note** (`POST /api/v1/invoices/credit-notes`).
  - **Only Admin** can receive goods, inspect/classify goods, approve/reject financial credit on returns, or approve/reject Credit Notes (`403 Forbidden` for all non-Admin roles).
- **4 Independent Statuses on Physical Returns (`ReturnRequest`):**
  1. `request_status`: `pending` → `completed` / `rejected`
  2. `receiving_status`: `not_received` → `partially_received` / `received` (`POST /api/v1/returns/{id}/receive`, Admin selects `receiving_warehouse_id` & `actual_received_qty` → enters **Quarantine**, never saleable!)
  3. `inspection_status`: `pending` → `partially_inspected` / `inspected` (`POST /api/v1/returns/{id}/inspect`, Admin classifies into `saleable_qty`, `quarantine_qty`, `damaged_qty` → creates immutable `StockMovement`s; only `saleable_qty` becomes available for sale)
  4. `financial_status`: `pending` → `approved` / `rejected` (`POST /api/v1/returns/{id}/approve-credit` based on physically received quantities & Admin review → creates `CreditNote` and reduces `Invoice.remaining_receivable`).
- **Commercial Credit Notes:** Follow `pending` → Admin `approve` / `reject` (`POST /api/v1/invoices/credit-notes/{id}/approve` or `.../reject`). Never alter physical inventory.

---

## 12. Cash-In & Collections (`src/ui/pages/cash-in/`)
- **Purpose:** Record customer payments and allocate them against issued invoices to reconcile receivables.
- **Prerequisites:** Active customer (`HCO`) and issued `Invoice` with `remaining_receivable > 0`.
- **Workflow:** Create receipt (`POST /api/v1/cash-in/receipts`) with `CashReceiptAllocation` lines → backend atomically reduces `Invoice.remaining_receivable` and updates invoice payment status (`partially_paid` / `paid`).

---

## 13. Medical Plans & Visits (`src/ui/pages/visit-plan/`, `src/ui/pages/visits/`)
- **Purpose:** Plan weekly/monthly doctor coverage routes (`VisitPlan` + `VisitPlanItem`), route through manager/Admin approval, and log actual field visits (`Visit` + `VisitProduct`).
- **Prerequisites:** Active `HCP`s (within Rep's assigned territory if territories are assigned).
- **Visit Plan Workflow:**
  1. Create plan (`POST /api/v1/visit-plans`, status `draft`) with non-overlapping period and ≥ 1 HCP stop.
  2. Submit for approval (`POST /api/v1/visit-plans/{id}/submit` → `pending`).
  3. **Approval Scoping:**
     - **Rep's FLM** sees & approves/rejects direct reports' plans (`User.manager_id == flm.id`).
     - **BUM** sees & approves/rejects plans in their `business_unit`.
     - **Admin** sees **all** company-wide `pending` plans (including plans without an assigned manager) and can approve/reject with a mandatory reason (`>= 3` chars).
     - Non-Admin users cannot approve their own plans.
  4. **Significant Edits:** Editing an `approved` plan (`PATCH /api/v1/visit-plans/{id}`) automatically resets `status` back to `pending` (`visit_plan_resubmitted_on_edit` in `audit_logs`).
  5. **Today's Scheduled Route:** Displays `approved` plan stops matching today's date in `Africa/Cairo`.
- **Visits Workflow:** Log planned (linked to approved `plan_item_id`) or unplanned visit → complete visit (`POST /api/v1/visits/{id}/complete` with optional GPS capture) → marks linked `VisitPlanItem` as `completed`.

---

## 14. Samples Management (`backend/app/api/v1/samples.py`, `NewVisitWizard.tsx`)
- **Current Implemented Behavior:**
  - Backend supports **HCP-Product Quota Policies** (`SampleQuotaPolicy`: `POST /api/v1/samples/quotas/policies`) and **Sample Distribution from a Warehouse** (`POST /api/v1/samples` → `SampleService.distribute` deducts stock from `warehouse_id` via `InventoryService`, enforces HCP quota, and records `SampleTransaction`) + reversal (`POST /api/v1/samples/{id}/reverse`).
- **Known Gap / Missing Feature:**
  - Per-user sample allocation balances (Admin allocating sample buffers to specific Reps/users, and deducting visit handovers from the Rep's personal balance) are **not yet implemented**. Currently, `NewVisitWizard.tsx` line 226 has `getAvailableSampleStock = () => 0`, so the Visit wizard displays `Left with you: 0 units`.

---

## 15. Targets & Budgets (`src/ui/pages/targets/`, `src/ui/pages/budgets/`)
- **Targets:** Admin/Managers set sales or collection targets by territory, product, or rep (`POST /api/v1/targets`), track achievement (`GET /api/v1/targets/{id}/achievement`) and leaderboard (`GET /api/v1/targets/rep-leaderboard`), with `TargetAuditLog`.
- **Budgets:** Create promotional/operational budgets (`POST /api/v1/budgets`), record expenses (`POST /api/v1/budgets/{id}/expenses`), or void expenses (`.../void`).

---

## 16. Dashboards, Reports, Exports & Audit Logs
- **Dashboards (`src/ui/pages/home/`, `distribution-overview/`, `performance-analytics/`):** Role-tailored live KPIs (`Admin`, `BUM`, `FLM`, `Rep`, `Marketing`).
- **Reports & Exports (`src/ui/pages/reports/`):** 5 live report endpoints (`/reports/sales-distribution`, `/visits-medical`, `/inventory`, `/financial`, `/targets-performance`) + CSV/XLSX export (`GET /api/v1/reports/export`), logged in `report_export_logs`.
- **Audit Logs (`admin/audit-log`):** Immutable trail of security, catalog, warehouse, inventory, return, invoice, and visit-plan actions (`GET /api/v1/admin/audit-logs`, exportable).

---

## 17. OCR Website Upload & Review (**Deferred OCR Engine**)
- **Status:** Website upload (`POST /api/v1/ocr/upload` from main **Invoices** → **Add Invoice**), human review drawer (`OcrDocumentReviewDrawer`), candidate matching, validation, and Admin-only draft invoice creation (`POST /api/v1/ocr/documents/{id}/create-draft-invoice`) exist in code, but automatic **OCR Engine extraction is deferred** (`OCR_ENABLED=false` in `.env.production.example`). Telegram upload/linking has been **completely removed**.
