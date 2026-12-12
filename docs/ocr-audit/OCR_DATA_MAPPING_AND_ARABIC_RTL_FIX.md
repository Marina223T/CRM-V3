# Navigen — OCR Data Mapping & Arabic RTL Line-Item Extraction Fix Report

**Date:** 2026-12-09  
**Project Root:** `D:\CRM-V3`  
**Scope:** Eliminate hardcoded/mock OCR fallbacks in `UploadInvoiceModal.tsx`, implement Arabic RTL header & line-item table parsing in `ocr_engine.py`, flag incomplete/unparseable rows without guessing, and verify two distinct uploads end-to-end against `navigen_test_db`.

---

## 1. Exact Files Changed

1. [`src/lib/ocr/ocr-review-view.ts`](file:///d:/CRM-V3/src/lib/ocr/ocr-review-view.ts) — Added pure `mapOcrDocumentToFormState(doc, customers)` mapper preserving `null`/empty fields, matching `buyer_name` strictly when extracted, preserving `documentId`/`documentNumber`/`rawText`/`validationErrors`/`validationWarnings`, and flagging missing/incomplete fields.
2. [`src/ui/pages/invoices/components/UploadInvoiceModal.tsx`](file:///d:/CRM-V3/src/ui/pages/invoices/components/UploadInvoiceModal.tsx) — Removed `generateInvoiceNumber()`, `extractInvoiceDataFromImage()`, hardcoded `'Navigen Pharmaceuticals'`, `activeCustomers[0]` (`Dr. Sarah Kim`) fallback, and `getSystemCurrentDate()` fallback; wired `mapOcrDocumentToFormState()`, unmatched customer option, validation warnings/errors, raw OCR text viewer, and OCR document ID display.
3. [`backend/app/services/ocr_engine.py`](file:///d:/CRM-V3/backend/app/services/ocr_engine.py) — Added 3–4 decimal preservation in `clean_amount_str()`, OCR-tolerant Arabic label normalization (`_arabic_label_normalize()`, preserving original `raw_text`), RTL `VALUE  LABEL` header extraction (same-line bounded so dates never leak into PO/invoice numbers), RTL table header direction detection, `_parse_rtl_row()` with `^` merged-token separation and Decimal arithmetic disambiguation, and unparseable table-row preservation (`quantity=None, unit_price=None, line_total=None, confidence=30.00`).
4. [`backend/app/services/document_validation_service.py`](file:///d:/CRM-V3/backend/app/services/document_validation_service.py) — Added explicit warning for lines with incomplete numeric fields (`quantity`/`price`/`total`) so unparseable rows are flagged for human review without altering values.
5. [`tests/ocr-data-mapping.test.ts`](file:///d:/CRM-V3/tests/ocr-data-mapping.test.ts) — New frontend regression test suite (3 tests) verifying zero mock fallbacks and independent mapping for distinct documents.
6. [`backend/tests/test_arabic_rtl_and_mapping.py`](file:///d:/CRM-V3/backend/tests/test_arabic_rtl_and_mapping.py) — New backend Arabic RTL & two-image E2E runtime test suite (5 tests) against `navigen_test_db`.

---

## 2. Frontend Mock Fallback Removals (`UploadInvoiceModal.tsx`)

- Removed `generateInvoiceNumber` import and fallback (previously generated `'INV-1051'` whenever `extracted_invoice_number` was `null`).
- Removed `extractInvoiceDataFromImage` mock import and fallback branch; missing `fileData.dataUrl` now raises an explicit error.
- Removed `useState('Navigen Pharmaceuticals')` and `supplierName: 'Navigen Pharmaceuticals'` constant override.
- Removed `activeCustomers[0]` (`Dr. Sarah Kim`) fallback; added explicit `-- Unmatched / Select Customer --` placeholder option (`value=""`).
- Removed `getSystemCurrentDate()` / `+30 days` fallbacks on initial state, `resetAll()`, and OCR extraction mapping.

### Before / After API-to-Form Field Mapping

| Form Field | Before (`UploadInvoiceModal.tsx`) | After (`mapOcrDocumentToFormState`) |
| :--- | :--- | :--- |
| **OCR Document ID** | Not tracked | `doc.id` & `doc.document_number` displayed in review header |
| **Invoice Number** | `doc.extracted_invoice_number \|\| ''` → `generateInvoiceNumber()` (`INV-1051`) | `doc.extracted_invoice_number \|\| doc.purchase_order_ref \|\| ''` (empty + `"Not detected"` badge if missing) |
| **Supplier Name** | Hardcoded `'Navigen Pharmaceuticals'` | `doc.seller_name \|\| ''` (empty + `"Not detected"` badge if missing) |
| **Customer Name / ID** | Hardcoded `''` → `activeCustomers[0]` (`Dr. Sarah Kim`) | Matches `doc.buyer_name` against active customers; if missing or unmatched, `selectedCustomerId = ''` and shows `"Unmatched"` |
| **Invoice Date** | `doc.extracted_invoice_date \|\| getSystemCurrentDate()` | `doc.extracted_invoice_date \|\| ''` |
| **Due Date** | `doc.extracted_due_date \|\| getSystemCurrentDate()` | `doc.extracted_due_date \|\| ''` |
| **Currency & Terms** | Hardcoded `'EGP'` & `'Net 30 Days'` | `doc.currency \|\| ''` & `doc.payment_terms \|\| ''` |
| **Line Items** | `quantity ?? 1` (invented `1` when null) | Preserves null/incomplete status (`isIncomplete = true`, `isUncertain = true`), maps `discount_percent` and `line_confidence` |
| **Errors & Raw Text** | Hidden | Displays `doc.validation_errors`, `doc.validation_warnings`, `doc.overall_confidence`, extracted header total, and collapsible `doc.raw_text` |

---

## 3. Arabic RTL Parsing Improvements (`ocr_engine.py`)

1. **Same-Line RTL Header Extraction (`VALUE  LABEL`):**
   - Matches both LTR (`LABEL: VALUE`) and RTL (`VALUE  LABEL`) using horizontal whitespace `[ \t]+` and rejects date-shaped strings so adjacent lines' dates never leak into `invoice_number` or `purchase_order_ref`.
   - Tolerates common Arabic EasyOCR letter/dot variants (`اجمالى`/`اجمالي`, `رقم`/`رفم`, `تاريخ`/`تاربخ`, `فاتورة`/`فتوره`/`فترره`) in `_arabic_label_normalize()` while keeping `raw_text` untouched.
2. **Three-or-More Decimal Precision (`clean_amount_str`):**
   - Preserves 2 decimals when `.xx` / `.x00` (`360.000` → `360.00`) and up to 4 decimals when non-zero (`12.345` → `12.345`).
3. **Merged Numeric Separator Handling:**
   - Splits `^`, `|`, `~` artifacts between digits (`25.000^360.000` → `25.000  360.000`) before column parsing.
4. **RTL Table Direction & Row Parsing (`_parse_rtl_row`):**
   - Detects RTL column order when `الإجمالي` precedes `الصنف`/`الكمية` in the header row, or when a row starts with numeric columns and ends with Arabic text.
   - Evaluates `k ∈ {4, 3, 5}` leading numeric columns (`TOTAL  [TAX]  [DISCOUNT]  PRICE  QTY  DESCRIPTION`) plus single stray-column skip (e.g., batch/location between price and qty) using `Decimal` reconciliation (`qty * price * (1 - d/100) ≈ total` or `qty * price - d ≈ total`).
5. **Unparseable Row Preservation:**
   - Rows inside a detected table that fail numeric parsing are preserved as `ExtractedLineItem(description=raw_line, quantity=None, unit_price=None, line_total=None, confidence=30.00)` and flagged by `DocumentValidationService`.

---

## 4. Real Invoice & Two-Document E2E Verification Evidence

### A. Real Arabic RTL Supply-Order Images (Read-Only Extraction Check)

| Sanitized Image Sample | Header Extracted | Line Items Extracted | Line Math & Confidence |
| :--- | :--- | :--- | :--- |
| **Sample 1** (`10.20.05_PM`) | `po=14294`, `date=2026-11-08`, `total=8100.00` | Line 1 (`20 نرص سلاتر`) | `qty=30`, `price=360.00`, `disc_pct=25.00%` (`2700.00`), `total=8100.00`, `conf=73.81%` (exact math) |
| **Sample 2** (`10.20.06_PM`) | `inv_no=28731`, `date=2026-11-08`, `total=10800.00` | Line 1 (`0-34-3 20 نرص...`) | `qty=40`, `price=360.00`, `disc_pct=25.00%` (`3600.00`), `total=10800.00`, `conf=75.47%` (exact math) |
| **Sample 3** (`10.20.11_PM`, 2 items) | `date=2026-10-26`, `total=None` | Line 1 (`افراص بلتر`)<br>Line 2 (`انراص نرسبزم`)<br>+ 3 unparseable footer lines | L1: `qty=10`, `price=360.00`, `disc_pct=25.00%` (`900.00`), `total=2700.00` (`72.03%`)<br>L2: `qty=10`, `price=165.00`, `disc_pct=30.00%` (`495.00`), `total=1155.00` (`72.03%`)<br>Unparseable rows preserved with `qty=None`, `conf=30.00%` |
| **Sample 4** (`10.20.16_PM`, degraded) | `po=20642`, `date=2026-11-04`, `total=None` | Line 1 (`01/01/020 6 افراص تربسسزبم`) | `qty=None`, `price=None`, `total=None`, `conf=30.00%` (preserved & flagged; nothing guessed) |

### B. Full API Flow on Two Distinct Sanitized Images (`navigen_test_db`, `test_05`)

- **Upload A (`sanitized_arabic.png`):** `POST /api/v1/ocr/upload?auto_process=true` → `201` → `GET /api/v1/ocr/documents/{id_ar}` returned `extracted_invoice_date="2026-11-08"`, `total_amount=10800.00`, Arabic `seller_name`, `lines` >= 1, distinct `raw_text`.
- **Upload B (`sanitized_english.png`):** `POST /api/v1/ocr/upload?auto_process=true` → `201` → `GET /api/v1/ocr/documents/{id_en}` returned `extracted_invoice_number="INV-ENG-9920"`, `extracted_invoice_date="2026-12-03"`, `seller_name="Nile Med Distribution"`, `total_amount=420.00`, `lines` = 2 (`Amoxicillin 500mg` 12×25=300, `Ibuprofen 400mg` 8×15=120).
- **Financial Safety:** `Invoice`, `CashReceipt`, and `StockMovement` counts in `navigen_test_db` remained completely unchanged (`0` records created).

---

## 5. Full Test Results

| Suite | Command | Result |
| :--- | :--- | :--- |
| **Frontend OCR Mapping, Polling & Review UI** | `node --loader ./tests/loader.mjs --experimental-strip-types --test tests/ocr-data-mapping.test.ts tests/ocr-review-ui.test.ts tests/ocr-inbox-polling.test.ts` | **12 passed, 0 failed** (3 suites) |
| **Frontend TypeScript Check** | `npx tsc --noEmit` | **Exit 0** (0 errors) |
| **Backend Arabic RTL, Mapping & Phase 2K Suites (`navigen_test_db`)** | `pytest tests/test_arabic_rtl_and_mapping.py tests/test_phase2k_ocr.py tests/test_invoice_ocr_pipeline.py -v` | **46 passed, 0 failed** (101.44s) |
| **Backend English & Dependency Regression (`navigen_test_db`)** | `pytest tests/test_ocr_local_accuracy.py -k "test_01 or test_04 or test_06" -v` | **3 passed, 0 failed** (73.70s) |

---

## 6. Remaining Limitations

1. **Degraded Handwritten / Low-Contrast Arabic Scans (Sample 4):** When EasyOCR misses numeric columns on blurry WhatsApp photos, rows are preserved with `null` quantities/prices (`conf=30%`) for manual entry rather than guessed.
2. **Footer Noise Inside Table Region:** When EasyOCR splits Arabic summary keywords (e.g., `اللاتررة` / `حملى` / `عسرن منبها`) past the last item row without a recognized stop keyword, those trailing text lines may appear as low-confidence (`30%`) incomplete rows for human dismissal.
3. **Arabic Seller/Buyer Extraction Without Colons:** Supply orders that omit `المورد:` / `العميل:` labels before company/warehouse names still leave `seller_name` / `buyer_name` blank (`""`) in the review form so the human reviewer selects/enters them explicitly instead of showing mock defaults.
4. **Pre-existing `UploadInvoiceModal.tsx` Save Target:** `UploadInvoiceModal.tsx` still calls `addInvoice()` on final confirmation rather than `ocrApi.reviewDocument()` (intentionally left untouched per scope boundaries).
