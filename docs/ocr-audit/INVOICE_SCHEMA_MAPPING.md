# Navigen — Canonical Invoice Schema Mapping (Old Schema → New Schema)

**Project:** `D:\CRM-V3`  
**Scope:** Unify commercial invoices (`invoices`, `invoice_lines`) and OCR intake documents (`invoice_documents`, `invoice_document_lines`) onto one consistent canonical schema while preserving 100% backward compatibility with historical Sell-In, Cash-In, Credit Note, and Financial Report records.

---

## 1. Compatibility Strategy

- **Zero Destructive Drops in Phase 1:** All existing legacy columns (`invoice_number`, `extracted_invoice_number`, `extracted_invoice_date`, `extracted_due_date`, `due_date`, `seller_name`, `buyer_name`, `issue_date`, `line_discount`, `discount`) remain in PostgreSQL during the compatibility window so historical invoices, Cash Receipts, Credit Notes, Aging Reports, and API consumers continue working without breakage.
- **Additive Columns & Explicit Data Backfill:** New canonical columns are added safely via Alembic revision `n2b3c4d5e6f7` (`down_revision = m1a2b3c4d5e6`) and populated strictly from unambiguous existing values:
  - `invoices.order_number` ← `invoices.invoice_number` (when NULL)
  - `invoices.supplier_id` ← `'NAVIGEN_PHARM'`, `invoices.supplier_name` ← `'Navigen Pharm'`
  - `invoices.supply_date` ← `invoices.issue_date` (when NULL)
  - `invoices.employee_id` ← `sell_in_orders.rep_id` (via `order_id` when NULL), `invoices.employee_name` ← `users.full_name`
  - `invoices.order_id` altered to `nullable=True` so OCR-originated commercial invoices without a Sell-In order can enter AR/Cash-In safely.
  - `invoice_lines.order_line_id` and `invoice_lines.product_id` altered to `nullable=True` for OCR-originated lines; `invoice_lines.product_name` ← `products.name` (when NULL); `invoice_lines.discount_value` ← `line_discount`; `invoice_lines.discount_type` ← `'fixed'` (if `line_discount > 0` else `'none'`).
  - `invoice_documents.order_number` ← `COALESCE(extracted_invoice_number, purchase_order_ref)`
  - `invoice_documents.supplier_id` ← `'NAVIGEN_PHARM'`, `invoice_documents.supplier_name` ← `'Navigen Pharm'`
  - `invoice_documents.supply_date` ← `invoice_documents.extracted_invoice_date`
  - `invoice_documents.customer_name` ← `invoice_documents.buyer_name`
  - `invoice_documents.whatsapp` ← `extra_fields->>'whatsapp'` (when present)
  - `invoice_documents.previous_account_balance` / `current_account_balance` ← numeric values from `extra_fields->>'previous_balance'` / `'current_balance'` when cleanly parseable (otherwise left `NULL`).
  - `invoice_document_lines.product_name` ← `description`; `invoice_document_lines.location` ← `extra_fields->>'location'`; `invoice_document_lines.discount_type` ← `'percentage'` if `discount_percent IS NOT NULL`, `'fixed'` if `discount > 0`, else `NULL`; `invoice_document_lines.discount_value` ← `COALESCE(discount_percent, discount)`.
- **Ambiguous Historical Data:** On legacy OCR rows where `discount_percent` is `NULL` and `discount` is `> 0` (e.g., `25.00` without an explicit type flag), migration marks `discount_type = 'fixed'` only on existing `invoice_lines` (`Sell-In` has fixed currency `line_discount`) and sets `discount_type = NULL` on ambiguous historical `invoice_document_lines` so totals are never silently rewritten.

---

## 2. Main Header Field Mapping

| Arabic Display Label | Canonical Internal Field | `invoice_documents` Storage | `invoices` Storage | Legacy / Compat Column(s) | Business / Extraction Rule |
|---|---|---|---|---|---|
| **رقم الطلب** | `order_number` | `order_number` (`String(100)`) | `order_number` (`String(100)`) | `extracted_invoice_number`, `purchase_order_ref`, `invoice_number` | Maps `رقم الفاتورة` or `رقم الطلب` (e.g., `28731`). Supplier code (`رقم المورد` `7782`) is excluded (`extra_fields.supplier_code`). No separate required Invoice Number input in new UI. |
| **شركة التوريد** | `supplier_id`, `supplier_name` | `supplier_id` (`String(64)`), `supplier_name` (`String(255)`) | `supplier_id` (`String(64)`), `supplier_name` (`String(255)`) | `seller_name` (`'Navigen Pharm'`) | Fixed business value: `supplier_id = 'NAVIGEN_PHARM'`, `supplier_name = 'Navigen Pharm'`. Raw detected seller label saved to `extra_fields.raw_seller_text` only for traceability. |
| **تاريخ التوريد** | `supply_date` | `supply_date` (`Date`) | `supply_date` (`Date`) | `extracted_invoice_date`, `issue_date` | Actual invoice/supply date (`تاريخ الفاتورة` / `تاريخ التوريد`). Never uses `تاريخ الطباعة` or today's date as fallback. |
| **الموظف** | `employee_id`, `employee_name` | `employee_id` (`UUID` → `users.id`), `employee_name` (`String(255)`) | `employee_id` (`UUID` → `users.id`), `employee_name` (`String(255)`) | `extra_fields.employee_name` | Extracted text next to `الموظف`, matched against active `users` (`>= 0.85`). Unmatched text kept in `employee_name` with `employee_id = NULL`. |
| **واتس** | `whatsapp` | `whatsapp` (`String(50)`) | `whatsapp` (`String(50)`) | `extra_fields.whatsapp` | WhatsApp contact phone number printed next to `واتس` on invoice header. |
| **العميل / الحساب (للتحصيل)** | `distributor_id`, `hco_id`, `distributor_warehouse_id`, `customer_name` | Existing `distributor_id` + `hco_id`, `distributor_warehouse_id`, `customer_name` | Existing `distributor_id` + `hco_id`, `distributor_warehouse_id`, `customer_name` | `buyer_name`, `distributor_name` | Buyer/warehouse name resolved against `Distributor`, `DistributorWarehouse` (parent distributor linked), and `HCO`. Mandatory before financial posting/approval into Cash-In. Never auto-picks mock or first customer. |
| *(Removed from OCR workflow)* | `due_date` / `extracted_due_date` | Retained nullable in DB | Retained nullable in DB | `due_date`, `extracted_due_date` | Removed from OCR form, OCR schema validation, and Excel export header requirements. Optional only on legacy Sell-In invoices; reporting handles `due_date = NULL` safely without crashing. |

---

## 3. Canonical Line-Item Schema Mapping (Exact Column Order)

| # | Arabic Display Label | Canonical Internal Field | `invoice_document_lines` | `invoice_lines` | Legacy / Compat Column(s) | Rules |
|---|---|---|---|---|---|---|
| 1 | **الصنف** | `product_name`, `product_id` | `product_name` (`String(500)`), `matched_product_id` | `product_name` (`String(500)`), `product_id` (`nullable=True`) | `description` | Raw OCR/user product description always preserved even when catalog match (`product_id`) is `NULL`. |
| 2 | **الكمية** | `quantity` | `quantity` (`Numeric(14, 4)`) | `invoiced_package_quantity`, `invoiced_quantity` (`Numeric(12, 4)`) | `quantity` | Paid quantity (`1` if `1+15`, bonus stored in `extra_fields.bonus_quantity`). |
| 3 | **السعر** | `unit_price` | `unit_price` (`Numeric(14, 4)`) | `unit_price` (`Numeric(12, 4)`) | `unit_price` | Decimal unit price (upgraded from `(14,2)` to `(14,4)` on OCR lines so `360.000` stores without precision loss). |
| 4 | **الخصم** | `discount_value`, `discount_type` | `discount_value` (`Numeric(14, 2)`), `discount_type` (`String(20)`) | `discount_value` (`Numeric(14, 2)`), `discount_type` (`String(20)`), `line_discount` | `discount`, `discount_percent` | Supports `'percentage'`, `'fixed'`, `'none'`, or `NULL` (unresolved). Derived flat discount amount stays synced in `discount` / `line_discount` when resolved. |
| 5 | **الإجمالي** | `line_total` | `line_total` (`Numeric(14, 2)`) | `line_total` (`Numeric(14, 2)`) | `line_total` | Net line total preserved from source / calculated server-side via Decimal on manual/conversion paths. |
| 6 | **التشغيلية** | `batch_number` | `batch_number` (`String(100)`) | `batch_number` (`String(100)`) | `batch_number` | Extracted strictly from `التشغيلة` column; never populated from `الموقع` (`D-34-3`). |
| 7 | **الصلاحية** | `expiry_date` | `expiry_date` (`Date`) | `expiry_date` (`Date`) | `expiry_date` | Extracted strictly from `الصلاحية` column (`DD/MM/YYYY` or `MM/YYYY` → end of month); left `NULL` if absent. |
| *(Stock / Aux)* | `الموقع` | `location` | `location` (`String(100)`) | `location` (`String(100)`) | `extra_fields.location` | Stored in dedicated `location` column (e.g., `D-34-3`), kept distinct from `batch_number`. |

---

## 4. Account Balance Fields (Separate from Line Totals & Cash Receipts)

| Arabic Display Label | Canonical Internal Field | Storage | Rules |
|---|---|---|---|
| **الحساب السابق (دائن)** | `previous_account_balance` | `invoice_documents.previous_account_balance`, `invoices.previous_account_balance` (`Numeric(14, 2)`) | Statement balance prior to this invoice. Never treated as `amount_paid`; never generates a Cash Receipt. |
| **الحساب الحالي** | `current_account_balance` | `invoice_documents.current_account_balance`, `invoices.current_account_balance` (`Numeric(14, 2)`) | Statement balance after this invoice (`previous +/- total_amount` checked for discrepancy warnings without mutating extracted numbers). |

---

## 5. Legacy Columns Candidates for Future Retirement (After Compatibility Period)

Once all external clients, BI scripts, and historical exports are migrated exclusively onto the canonical field names:
- `invoice_documents`: `extracted_invoice_number`, `extracted_invoice_date`, `extracted_due_date`, `seller_name`, `buyer_name`, `purchase_order_ref` (when redundant with `order_number`), `line.description`, `line.discount_percent`.
- `invoices`: keep `invoice_number` only as unique internal sequence or alias once all queries use `order_number`; `due_date` retained only if credit-term aging remains enabled for Sell-In contracts.
