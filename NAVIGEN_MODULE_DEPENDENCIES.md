# Navigen CRM — Module Dependency Map

> **Purpose:** Shows exact prerequisite relationships between modules based on foreign keys, service validations, and RBAC rules in `D:\CRM-V3`.

---

## 1. Dependency Tiers (Configuration Order)

```
TIER 0 — Identity & Access Foundation
  ├── Users & Roles (Admin bootstrap / Invite / Approve)
  ├── Hierarchy (User.manager_id, User.business_unit)
  └── Permissions (UserPermission)
        │
        ▼
TIER 1 — Master Data (Can be configured in parallel after Tier 0)
  ├── Territories ──────────────────────► UserTerritoryAssignment
  ├── Products + Prices + Packaging ────► (Required by all Stock & Sales)
  ├── Warehouses + User Assignments ────► (Required by all Stock & Invoices)
  └── HCPs (Doctors) & HCOs (Pharmacies/Distributors)
        │
        ▼
TIER 2 — Operational Baselines
  ├── Batches + Initial Stock Receipt (Product + Warehouse ──► StockBalance + StockMovement)
  ├── Distributors & Distributor Warehouses (for Sell-Out)
  ├── Targets & Budgets (Territory / Product / Rep)
  └── Sample Quota Policies (HCP + Product)
        │
        ▼
TIER 3 — Core Transactions
  ├── Inventory Ops: Stock Count / Adjustment / Transfer / Issue / Reversal
  ├── Field Ops: Visit Plans (Draft → Submit → Approve) ──► Visits (Planned/Unplanned)
  ├── Commercial Sell-In: Sell-In Orders ──► Draft Invoices ──► Issued Invoices (Admin)
  └── Secondary Sell-Out: SellOutTransactions (Distributor + Warehouse + Product + Rep)
        │
        ▼
TIER 4 — Post-Sale & Financial Settlement
  ├── Cash-In Receipts & Allocations (requires Issued Invoice with receivable > 0)
  ├── Commercial Credit Notes (requires Issued Invoice + Admin Approval)
  └── Physical Returns: Return Request ──► Receive to Quarantine (Admin) ──► Inspect & Classify (Admin) ──► Financial Credit (Admin)
        │
        ▼
TIER 5 — Reporting & Governance (Read-only consumers of Tiers 0–4)
  ├── Dashboards (Executive HQ, Distribution Overview, Performance Analytics)
  ├── Reports & Exports (CSV/XLSX + ReportExportLog)
  └── Audit Logs (immutable record across all mutations)
```

---

## 2. Detailed Prerequisite Matrix

| Module / Action | Mandatory Prerequisites | Optional Relationships | Enforced By (Code Evidence) |
|---|---|---|---|
| **Login / Any API** | Active, approved `User` | `SessionModel` | `backend/app/api/deps.py` (`get_current_user`) |
| **Create HCP / HCO** | Authenticated user | `Territory`, `Specialty`, `assigned_rep_id` | `backend/app/api/v1/crm.py` |
| **Create Product** | Admin role, unique `code`, `price >= 0` | `ProductCategory`, `ProductPackaging` | `backend/app/api/v1/products.py` |
| **Receive Stock** | Active `Product`, Active `Warehouse` | `ProductPackaging`, `batch_number`, `expiry_date` | `backend/app/services/inventory_service.py` |
| **Issue / Transfer Stock** | Existing saleable, non-expired `StockBalance` in `source_warehouse_id` | Specific `batch_id` (otherwise FEFO) | `InventoryService.record_issue`, `transfer_stock` |
| **Stock Count Adjustment** | Admin role, `Product`, `Warehouse`, `Batch` | `reason`, `notes` | `backend/app/api/v1/inventory.py` (`require_admin`) |
| **Create Visit Plan** | `User` (Rep/Mgr/Admin), `≥ 1 HCP` (for submit), non-overlapping dates | `Territory` (enforced if user has territory assignments) | `VisitPlanService.create_plan`, `submit_plan` |
| **Approve Visit Plan** | Plan in `pending`; Approver = FLM (`manager_id`), BUM (`business_unit`), or Admin (any) | Rejection reason (`>= 3` chars) | `VisitPlanService.approve_plan`, `reject_plan` |
| **Log Planned Visit** | `VisitPlan` must be `approved` | `VisitProduct`, GPS coordinates | `VisitService.create_visit` |
| **Distribute Samples (API)** | `HCP`, `Product`, `Warehouse` with saleable stock, `SampleQuotaPolicy` | `visit_id` | `SampleService.distribute` *(Note: per-user buffer UI/model not implemented)* |
| **Issue Commercial Invoice** | **Admin role**, `HCO`, `InvoiceLine`s with `Product`, `Warehouse` with saleable stock | `SellInOrder` | `InvoiceService.issue_invoice` (`backend/app/api/v1/invoices.py`) |
| **Record Cash-In** | Active `HCO`, Issued `Invoice` with `remaining_receivable > 0` | Multiple invoice allocations | `backend/app/api/v1/cash_in.py` |
| **Create Return Request** | Issued `Invoice` with returnable line qty > 0; non-Rep within territory scope | `reason`, `notes` | `ReturnService.create_return_request` (`backend/app/api/v1/returns.py`) |
| **Receive / Inspect / Credit Return** | **Admin role**, Return Request, Receiving `Warehouse` | Original `Batch` | `ReturnService.receive_goods`, `inspect_receipt_lines`, `approve_return_credit` |
| **Approve / Reject Credit Note** | **Admin role**, `CreditNote` in `pending` | — | `InvoiceService.approve_credit_note`, `reject_credit_note` |

---

## 3. Modules That Can Operate Independently
- **Territories** (no dependency on Products/Warehouses)
- **Products & Pricing** (no dependency on Territories/Warehouses/Clients)
- **Warehouses** (no dependency on Products/Clients)
- **Budgets** (only requires User/Admin; optional territory/product link)
- **Audit Logs & Health Check** (read-only system observability)

## 4. Known Unimplemented / Deferred Links
1. **HCP ↔ HCO Affiliation Link Button:** UI button exists, linking flow is deferred.
2. **Per-User Sample Allocation Buffer:** `NewVisitWizard.tsx` shows `Left with you: 0 units` because per-user sample allocation balances are not yet implemented.
3. **Automatic OCR Engine Extraction:** Deferred (`OCR_ENABLED=false` in production); Telegram Bot is completely removed.
