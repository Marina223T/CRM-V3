# Master Formula Catalog — Navigen Distribution Suite

Every distinct business formula, mathematical equation, KPI, ratio, and derived value discovered in `d:\CRM-V3` is cataloged below with a unique Formula ID.

---

## Module 1: Inventory, Warehouse & Stock Movements

| ID | Business Name | Mathematical Equation | Layer | Storage | Verification |
|---|---|---|---|---|---|
| **F-INV-01** | Package-to-Base-Unit Conversion | `base_qty = package_quantity * conversion_factor` (fallback `1` if no packaging) | Backend | Dynamic | Verified |
| **F-INV-02** | Packaging Creation Factor | `conversion_factor = Decimal(str(units_per_pack))` | Backend | Stored (`product_packagings`) | Verified |
| **F-INV-03** | Available Stock Quantity | `available = quantity - reserved_quantity` | Backend / Frontend | Dynamic | Verified |
| **F-INV-04** | Warehouse Product Count | `COUNT(DISTINCT product_id)` (excluding batchless aggregate if batch rows exist) | SQL / Backend | Dynamic | Verified |
| **F-INV-05** | Warehouse Total Units | `COALESCE(SUM(quantity), 0)` (excluding batchless aggregate if batch rows exist) | SQL / Backend | Dynamic | Verified |
| **F-INV-06** | Product Stock Summary | `total_stock = SUM(quantity)`; `available = SUM(quantity - reserved_quantity)` | Backend | Dynamic | Verified |
| **F-INV-07** | Days to Expiry & Stock Status | `days_to_expiry = (expiry_date - today).days`; `expired` (`<=0`), `expiring_soon` (`1..90`), `low_stock` (`available <= min_threshold`), `healthy` | Backend | Dynamic | Verified |
| **F-INV-08** | Stock Movement Sign Convention | Receipt: `+base_qty`; Issue: `-base_qty`; Transfer: `-base_qty` / `+base_qty`; Adjustment: `new_qty - prev_qty`; Reversal: `-orig.quantity` | Backend | Stored (`stock_movements`) | Verified |
| **F-INV-09** | Ledger Reconciliation | `ledger_val = SUM(ABS(in_qty)) - SUM(ABS(out_qty))`; `is_balanced = ABS(materialized_val - ledger_val) < 0.0001` | Backend | Dynamic | Verified |
| **F-INV-10** | FEFO Expiry Buckets (Report) | `expired` (`<= today`), `near_expiry` (`today < d <= today + 90d`), `healthy` (`> today + 90d` or `NULL`) | Backend | Dynamic | Verified |

- **Example (F-INV-01)**: `5` boxes × `12` units/box = `60.0000` base units.
- **Example (F-INV-03)**: `quantity = 100`, `reserved_quantity = 25` → `available = 75`.

---

## Module 2: Sell-In & Dispatch

| ID | Business Name | Mathematical Equation | Layer | Storage | Verification |
|---|---|---|---|---|---|
| **F-SI-01** | Order Line Total | `line_total = round(ordered_package_quantity * unit_price, 2)` | Backend | Stored (`sell_in_order_lines`) | Verified |
| **F-SI-02** | Order Subtotal & Discount | `subtotal = SUM(line_total)`; `discount = round(subtotal * pct / 100, 2)` or `fixed_amount` | Backend | Stored (`sell_in_orders`) | Verified |
| **F-SI-03** | Order Total Amount | `total_amount = max(0.00, subtotal - discount_amount)` | Backend | Stored (`sell_in_orders`) | Verified |
| **F-SI-04** | Remaining Dispatch Quantity | `remaining_dispatch = max(0, ordered_quantity - dispatched_quantity)` | Backend | Dynamic | Verified |
| **F-SI-05** | Delivery Confirmation Accounting | `total_accounted = delivered + shortage + damaged <= dispatch_line.quantity` | Backend | Stored (`sell_in_dispatch_lines`) | Verified |
| **F-SI-06** | Net Order Factor (`net_factor`) | `CASE WHEN subtotal > 0 THEN total_amount / subtotal ELSE 1 END` | SQL / Backend | Dynamic | Verified |
| **F-SI-07** | Delivered Value (EGP) | `delivered_qty * (line_total / ordered_qty) * net_factor` | SQL / Backend | Dynamic | Verified |
| **F-SI-08** | Sell-In Fulfillment Rate % | `(total_delivered_qty / total_ordered_qty) * 100` (if `> 0`, else `None`) | Backend | Dynamic | Verified |

- **Example (F-SI-07)**: `delivered_qty = 50`, `line_total = 1000`, `ordered_qty = 100`, `net_factor = 0.90` → `50 * 10 * 0.90 = 450.00 EGP`.

---

## Module 3: Sell-Out & Returns

| ID | Business Name | Mathematical Equation | Layer | Storage | Verification |
|---|---|---|---|---|---|
| **F-SO-01** | Remaining Returnable Quantity | `rem_returnable = max(0, line.quantity - line.returned_quantity)` | Backend | Dynamic | Verified |
| **F-SO-02** | Net Sell-Out Quantity | `net_qty = SUM(sale.quantity) - SUM(return.quantity)` | SQL / Backend | Dynamic | Verified |
| **F-SO-03** | Net Sell-Out Value (EGP) | `net_egp = SUM(sale.total_value_egp) - SUM(return.total_value_egp)` (fallback `quantity * COALESCE(unit_price, 0)` in Admin Dashboard) | SQL / Backend | Dynamic | Conflicting (fallback differs) |

---

## Module 4: Invoices & Credit Notes

| ID | Business Name | Mathematical Equation | Layer | Storage | Verification |
|---|---|---|---|---|---|
| **F-FIN-01** | Invoice Line Subtotal & Tax | `line_sub = round(pkg_qty * unit_price, 2)`; `taxable = line_sub - line_disc`; `line_tax = round(taxable * tax_rate / 100, 2)`; `line_tot = taxable + line_tax` | Backend | Stored (`invoice_lines`) | Verified |
| **F-FIN-02** | Invoice Header Totals | `subtotal = SUM(line_sub)`; `discount = SUM(line_disc)`; `taxable = subtotal - discount`; `tax = SUM(line_tax)`; `total = taxable + tax` | Backend | Stored (`invoices`) | Verified |
| **F-FIN-03** | Credit Note Line Proration | `ratio = credited_pkg_qty / invoiced_pkg_qty`; `cn_sub = round(credited_pkg_qty * unit_price, 2)`; `cn_disc = round(line_disc * ratio, 2)`; `cn_tax = round(line_tax * ratio, 2)`; `cn_tot = (cn_sub - cn_disc) + cn_tax` | Backend | Stored (`credit_note_lines`) | Verified |
| **F-FIN-04** | Credit Note Header Total | `cn_subtotal = SUM(line_sub)`; `cn_tax = SUM(line_tax)`; `cn_total = cn_subtotal + cn_tax` | Backend | Stored (`credit_notes`) | Potentially Incorrect (`cn_subtotal` ignores `line_disc`) |
| **F-FIN-05** | Authoritative Remaining Receivable | `remaining = total_amount - approved_credit_amount - confirmed_paid_amount` (`0.00` if `voided`; raises `FinancialIntegrityError` if `< 0`) | Backend | Stored (`invoices.remaining_receivable`) & Dynamic | Conflicting (`draft` not excluded; `audit_financial_invariants.py` omits `voided`) |

---

## Module 5: Cash-In, Collections & AR Aging

| ID | Business Name | Mathematical Equation | Layer | Storage | Verification |
|---|---|---|---|---|---|
| **F-CASH-01** | Receipt Allocation Balance | `SUM(allocations.allocated_amount) == receipt.amount`; `unallocated_amount = 0.00` | Backend | Stored (`cash_receipts`) | Verified |
| **F-CASH-02** | Total Collected (EGP) | `SUM(CashReceipt.amount)` where `status == 'confirmed'` | SQL / Backend | Dynamic | Verified |
| **F-CASH-03** | Outstanding & Overdue Receivables | `outstanding = SUM(remaining_receivable)` (`status IN ('issued','partially_credited','partially_paid')`, `rem > 0`); `overdue` adds `due_date < today` | SQL / Backend | Dynamic | Verified |
| **F-CASH-04** | Overall Collection Rate % | `(total_collected / (total_invoiced - total_credited)) * 100` (if denominator `> 0`, else `0.00` / `None`) | Backend | Dynamic | Verified |
| **F-CASH-05** | Days Overdue & AR Aging Buckets | `days_overdue = max(0, (today - due_date).days)`; buckets: `0-30`, `31-60`, `61-90`, `90+` | Backend | Dynamic | Verified |

---

## Module 6: Targets & Achievement

| ID | Business Name | Mathematical Equation | Layer | Storage | Verification |
|---|---|---|---|---|---|
| **F-TGT-01** | Target Achievement % | `(achieved_value / target_value) * 100` (if `target_value > 0`, else `0.00`) | Backend | Dynamic | Verified |
| **F-TGT-02** | Target Type Calculators | `sales_value` (F-SI-07), `sales_quantity` (`SUM(delivered_qty)`), `sellout_quantity` (F-SO-02), `visit_count` (`COUNT(completed)`), `sample_quantity` (`SUM(non-reversed)`), `collection_value` (`SUM(confirmed allocations)`) | SQL / Backend | Dynamic | Verified |
| **F-TGT-03** | Rep Leaderboard & Summary Attainment | `(SUM(achieved_value) / SUM(target_value)) * 100` (summary omits overall if `>1` target type) | Backend | Dynamic | Verified |

---

## Module 7: Visits, Doctors & Samples

| ID | Business Name | Mathematical Equation | Layer | Storage | Verification |
|---|---|---|---|---|---|
| **F-VIS-01** | Visit Completion Rate % | `(completed_visits / total_visits) * 100` (if `total_visits > 0`, else `None`) | Backend | Dynamic | Verified |
| **F-VIS-02** | HCP / HCO Coverage | `COUNT(DISTINCT hcp_id)` / `COUNT(DISTINCT hco_id)` where `Visit.status == 'completed'` | SQL / Backend | Dynamic | Verified |
| **F-VIS-03** | Doctor Visit Frequency | `avg = round(completed_visits / distinct_doctors, 2)`; buckets `1`, `2`, `3-4`, `5+` | Backend | Dynamic | Verified |
| **F-SMP-01** | Sample Quota Consumption | `consumed = SUM(SampleTransaction.quantity)` (`is_reversed=False`, `reversed_transaction_id IS NULL`); `remaining = max(0, allowed - consumed)`; `pct = int(min(100, consumed / allowed * 100))` | Backend | Dynamic | Conflicting (`report_service.py` omits period filter) |

---

## Module 8: Admin Dashboard & OCR

| ID | Business Name | Mathematical Equation | Layer | Storage | Verification |
|---|---|---|---|---|---|
| **F-ADM-01** | Admin Net Revenue & Growth % | `net_rev = SUM(total_amount) - SUM(credited_amount)`; `growth = round((net_rev - prev) / prev * 100, 1)` | Backend | Dynamic | Verified |
| **F-ADM-02** | Enterprise Quota % | `round(net_rev / tgt_amount * 100, 1)`; fallback `tgt_amount = net_rev * 1.15` or `500000.0` | Backend | Dynamic / Fallback | Business Definition Required |
| **F-OCR-01** | OCR Line & Invoice Reconciliation | `expected_tot = round(qty * unit_price, 2) - disc + tax`; tolerance `0.05` (line), `0.10` (invoice) | Backend | Dynamic | Verified |
| **F-OCR-02** | OCR Product Match Confidence | Exact code: `99.00`; substring: `max(ratio, 0.85)`; threshold `>= 0.65` | Backend | Stored (`ocr_document_lines`) | Verified |

---

## Module 9: Frontend-Only / Mock Calculations

| ID | Business Name | Mathematical Equation | Layer | Storage | Verification |
|---|---|---|---|---|---|
| **F-FE-01** | Role Dashboard Metrics (`BUM`, `FLM`, `Rep`, `Marketing`) | `achievementPct = round(revenue / targetAmount * 100)`, `collectionRate = round(collected / invoiced * 100)`, `visitCompletionPct = round(completed / planned * 100)` | Frontend (`roleAnalytics.ts`) | Mock (`@/data/mock/*`) | Conflicting (not wired to API) |
| **F-FE-02** | Performance Analytics | `reportingCompliance`, `areaPerformanceData`, `productPerformanceData` (`sharePct`) | Frontend (`performance-analytics/index.tsx`) | Mock (`@/data/mock/*`) | Conflicting (not wired to API) |
| **F-FE-03** | Hardcoded Feature KPIs | `SellOutMetrics.tsx` (`dispensedValue`, `pharmacyCount`), `TargetProgressCard.tsx`, `QuotaBreakdown.tsx` | Frontend | Hardcoded (`mock-data`) | Missing Implementation |
