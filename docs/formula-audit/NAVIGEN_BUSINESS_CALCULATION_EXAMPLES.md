# Navigen Distribution Suite — Business Calculation Examples

This document provides step-by-step worked numerical examples (including edge cases) for Navigen's core financial, inventory, sales, target, and visit/sample calculations, based directly on the implemented source code.

---

## 1. Financial Management — Invoices, Credit Notes & Cash In

### Example 1.1: Invoice Creation, Line Discount & Tax (`FIN-01`, `FIN-02`)
**Source:** `InvoiceService.create_draft` ([invoice_service.py](file:///d:/Graduation_Full/backend/app/services/invoice_service.py#L424-L488))

- **Formula:**
  - `line_subtotal = round(invoiced_package_quantity * unit_price, 2)`
  - `taxable = line_subtotal - line_discount`
  - `tax_amount = round(taxable * (tax_rate / 100), 2)`
  - `line_total = taxable + tax_amount`
- **Inputs:**
  - `invoiced_package_quantity = 20` boxes
  - `unit_price = 500.00` EGP/box
  - `line_discount = 400.00` EGP
  - `tax_rate = 14%`
- **Calculation:**
  1. `line_subtotal = 20 * 500.00 = 10,000.00` EGP
  2. `taxable = 10,000.00 - 400.00 = 9,600.00` EGP
  3. `tax_amount = round(9,600.00 * 0.14, 2) = 1,344.00` EGP
  4. `line_total = 9,600.00 + 1,344.00 = 10,944.00` EGP
- **Result:** Invoice `total_amount = 10,944.00` EGP, `remaining_receivable = 10,944.00` EGP.

### Example 1.2: Authoritative Remaining Receivable with Multiple Credit Notes & Partial Payments (`FIN-05`, `FIN-06`)
**Source:** `FinancialReconciliationService.calculate_remaining_receivable` ([financial_reconciliation_service.py](file:///d:/Graduation_Full/backend/app/services/financial_reconciliation_service.py#L65-L83))

- **Formula:**
  `Remaining Receivable = Invoice Total - Approved Credit Notes - Confirmed Payment Allocations`
- **Inputs:**
  - Issued Invoice `INV-0001`: `total_amount = 100,000.00` EGP
  - Approved Credit Note `CN-0001` (damage allowance): `6,000.00` EGP
  - Approved Credit Note `CN-0002` (price correction): `4,000.00` EGP
  - Voided Credit Note `CN-0003`: `5,000.00` EGP *(excluded: `status != 'approved'`)*
  - Confirmed Cash Receipt `RCP-0001` allocation: `35,000.00` EGP
  - Confirmed Cash Receipt `RCP-0002` allocation: `25,000.00` EGP
  - Voided Cash Receipt `RCP-0003` allocation: `10,000.00` EGP *(excluded: `status != 'confirmed'`)*
- **Calculation:**
  1. `Approved Credit Notes = 6,000.00 + 4,000.00 = 10,000.00` EGP
  2. `Confirmed Payment Allocations = 35,000.00 + 25,000.00 = 60,000.00` EGP
  3. `Remaining Receivable = 100,000.00 - 10,000.00 - 60,000.00 = 30,000.00` EGP
  4. Derived Status (`reconcile_invoice`): `remaining_receivable > 0` and `confirmed_paid_amount > 0` → `partially_paid`.
- **Verification:** Approved credits are deducted **exactly once**.
- **Edge Case (Over-payment / Negative Balance):** If a concurrent or invalid operation attempted to apply `35,000.00` EGP instead of `25,000.00` EGP:
  `100,000.00 - 10,000.00 - 70,000.00` would not be reached because `validate_payable_amount` rejects `35,000 > 30,000` with HTTP 400, and `calculate_remaining_receivable` raises `FinancialIntegrityError` (HTTP 409) without silent zero-clamping.

### Example 1.3: Voided Receipt Reversal (`FIN-07`)
- Voiding `RCP-0002` (`25,000.00` EGP) sets `RCP-0002.status = 'voided'` and triggers `reconcile_invoice`:
  - `Confirmed Payment Allocations = 35,000.00` EGP
  - `Remaining Receivable = 100,000.00 - 10,000.00 - 35,000.00 = 55,000.00` EGP.

### Example 1.4: Collection Rate Discrepancy (`FIN-11`)
- **Inputs:** `Total Invoiced = 100,000.00` EGP, `Approved Credits = 20,000.00` EGP, `Confirmed Collected = 80,000.00` EGP.
- **CashInService.get_kpis:** `80,000 / 100,000 * 100 = 80.00%`
- **ReportService.get_financial_report:** `80,000 / (100,000 - 20,000) * 100 = 100.00%`

---

## 2. Inventory & Warehouse Management

### Example 2.1: Package-to-Base Unit Conversion & Receipt (`INV-01`, `INV-03`)
**Source:** `InventoryService.convert_to_base_units`, `record_receipt` ([inventory_service.py](file:///d:/Graduation_Full/backend/app/services/inventory_service.py#L490-L627))

- **Inputs:** Product P1, Packaging `Box (12 units)`, `quantity = 10` boxes, Batch `B1` (expiry `2027-06-30`), Warehouse `W1`.
- **Calculation:**
  1. `base_qty = 10 * 12 = 120.0000` base units.
  2. `StockBalance(W1, P1, B1).quantity += 120.0000` → `120.0000`.
  3. `StockBalance(W1, P1, None).quantity += 120.0000` → `120.0000` (aggregate row).
  4. `StockMovement` created: `movement_type='receipt'`, `quantity = +120.0000`, `batch_id = B1`.
- **Actual Physical Stock in W1:** `120.0000` units.
- **Observed Bug in `WarehouseService.list_warehouses` (`INV-09`):** Sums all `StockBalance` rows for `W1` without filtering `batch_id IS NOT NULL`, returning `120 + 120 = 240.0000` units (2x inflation).

### Example 2.2: Stock Issue, Transfer & Reversal (`INV-04`, `INV-05`, `INV-07`)
- **Issue 30 units** from `(W1, P1, B1)` where `reserved_quantity = 20`:
  - `available = 120 - 20 = 100 >= 30` (allowed).
  - `Bal(W1, P1, B1) = 120 - 30 = 90.0000`.
  - `Bal(W1, P1, None) = 120 - 30 = 90.0000`.
  - `StockMovement` created: `movement_type='issue'`, `quantity = -30.0000`.
- **Zero / Insufficient Edge Case:** Requesting `105` units when `available = 100` raises HTTP 400 (`Insufficient available stock`).

---

## 3. Sell-In & Sell-Out

### Example 3.1: Sell-In Order with Percentage Discount & Partial Delivery (`SI-01`..`SI-05`, `SI-07`)
- **Order:** 10 boxes of P1 (`conversion_factor = 12`, `ordered_quantity = 120` base units) @ `100.00` EGP/box, `discount = 10%`:
  - `line_total = 10 * 100.00 = 1,000.00` EGP.
  - `discount_amount = round(1,000.00 * 10 / 100, 2) = 100.00` EGP.
  - `total_amount = 1,000.00 - 100.00 = 900.00` EGP.
- **Partial Dispatch & Delivery:** Dispatch 6 boxes (`72` base units); delivery confirms `68` delivered, `2` shortage, `2` damaged (`68 + 2 + 2 = 72 <= 72`).
  - `order_line.dispatched_quantity = 72.0000`
  - `order_line.delivered_quantity = 68.0000`
  - `remaining_dispatch_quantity = 120 - 72 = 48.0000` base units.
  - `remaining_invoicable_quantity = 68.0000` base units.

### Example 3.2: Sell-Out Net Sales & Cross-Period Return (`SO-02`, `SO-03`)
**Source:** `SellOutService.create_return`, `SellOutAnalyticsService.get_summary_kpis` ([sell_out_service.py](file:///d:/Graduation_Full/backend/app/services/sell_out_service.py#L768-L805))

- **Sale:** `2026-10-15` (`reporting_month = '2026-10'`), `100` units, `total_value_egp = 5,000.00` EGP.
- **Partial Return:** Recorded on `2026-11-02` for `25` units, `total_value_egp = 1,250.00` EGP.
- **Period Attribution:** `create_return` copies `sale_date = 2026-10-15` and `reporting_month = '2026-10'` from the original sale!
- **Result for `2026-10`:**
  - `Gross Qty = 100`, `Returned Qty = 25`, `Net Qty = 75`.
  - `Gross EGP = 5,000.00`, `Returned EGP = 1,250.00`, `Net EGP = 3,750.00`.
- **Result for `2026-11`:** `0` (return is attributed to `2026-10`, not `2026-11`).

---

## 4. Targets & Achievement

### Example 4.1: Sales Value Target Unit-Mismatch Bug (`TGT-01`)
**Source:** `_calc_sales_value` ([target_service.py](file:///d:/Graduation_Full/backend/app/services/target_service.py#L204))

- **Inputs:** Order for `10` boxes (`conversion_factor = 12`, so `delivered_quantity = 120` base units) at `unit_price = 100.00` EGP/box. Target = `1,000.00` EGP.
- **Expected Commercial Value:** `10 boxes * 100.00 EGP/box = 1,000.00` EGP (`100%` achievement).
- **Actual Code Calculation:** `SUM(unit_price * delivered_quantity) = 100.00 * 120 = 12,000.00` EGP (`1,200%` achievement — **12x inflation**).

### Example 4.2: Incompatible Units in `target_service.get_summary` (`TGT-08`)
- Rep has Target A (`sales_value` = `100,000` EGP, achieved `80,000` EGP) and Target B (`visit_count` = `50` visits, achieved `50` visits).
- `get_summary` computes: `total_target_value = 100,000 + 50 = 100,050`, `total_achieved_value = 80,000 + 50 = 80,050`, `overall_attainment_pct = 80.01%`.

---

## 5. Visits & Doctor Samples

### Example 5.1: Doctor Visit Frequency & Buckets (`VIS-01`..`VIS-04`)
**Source:** `calculate_doctor_visit_frequency` ([admin_dashboard_service.py](file:///d:/Graduation_Full/backend/app/services/admin_dashboard_service.py#L270-L364))

- **Inputs:** 10 doctors visited (completed visits only): 4 doctors visited 1x, 3 doctors visited 2x, 2 doctors visited 3x, 1 doctor visited 5x.
- **Calculation:**
  - `distinct_doctors_visited = 10`
  - `total_completed_doctor_visits = (4*1) + (3*2) + (2*3) + (1*5) = 21`
  - `average_visits_per_doctor = round(21 / 10, 2) = 2.10`
  - Buckets: `1 visit: 4 (40.0%)`, `2 visits: 3 (30.0%)`, `3-4 visits: 2 (20.0%)`, `5+ visits: 1 (10.0%)`.
- **Zero-Visit Edge Case:** If `distinct_doctors_visited == 0`, returns `average_visits_per_doctor = 0.0` and `0.0%` for all buckets without division-by-zero.

### Example 5.2: Sample Quota Usage & Reversal (`VIS-07`)
- Policy allows `20` units/month for Dr. Ahmed + Product P1.
- Rep distributes `12` units, then reverses `4` units:
  - `QuotaService.consumed_quantity` filters `is_reversed = FALSE AND reversed_transaction_id IS NULL`.
  - Original `12` is `is_reversed=FALSE`? Wait: full transaction reversal marks the entire `12`-unit transaction `is_reversed=TRUE` and creates a reversal row with `reversed_transaction_id != NULL`. Thus `consumed = 0`, `remaining = 20`. If rep then distributes `8` units: `consumed = 8`, `remaining = 12`, `consumed_pct = 40%`.
