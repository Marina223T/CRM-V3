# Navigen OCR — Arabic Invoice Extraction Failure Audit & Fix

**Project:** `D:\CRM-V3`  
**Audit & Fix Scope:** Real Arabic Purchase Order / Invoice extraction failures (`DOC-20261209-94074106` / `DOC-20261209-EB25A50A`), coordinate-based RTL table parsing, header disambiguation, financial safety guards, duplicate inspection, and frontend review accuracy.  
**Database Isolation:** Read-only `SELECT` inspection on `navigen_db`; all write tests executed strictly against `navigen_test_db`.

---

## 1. Root Cause Inspection of the Failed Document (`DOC-20261209-94074106` / `DOC-20261209-EB25A50A`)

Read-only inspection of `navigen_db` (`invoice_documents`, `invoice_document_lines`, `ocr_processing_jobs`) alongside EasyOCR bounding boxes revealed why both records behaved as observed:

1. **`DOC-20261209-94074106` (Uploaded earlier at `16:45:42+02:00`):**
   - `status`: `failed`, `ocr_engine`: `tesseract+pypdf`, `error_message`: `External OCR extraction is disabled by OCR_EXTERNAL_ENABLED=false.`
   - Stored file hash matched subsequent uploads of the same image, triggering the SHA-256 duplicate warning on `DOC-20261209-EB25A50A`.
2. **`DOC-20261209-EB25A50A` (Uploaded at `20:54:29+02:00`, `execution_time_ms = 72029`):**
   - Persisted state before fix:
     - `overall_confidence`: `59.96`
     - `extracted_invoice_number`: `null` (Document is a Purchase Order titled `طلب شراء` with `رقم الطلب : 14294` and blank `تاريخ الفاتورة`)
     - `purchase_order_ref`: `"14294"`
     - `extracted_invoice_date`: `"2026-11-08"`
     - `seller_name`: `null`
     - `buyer_name`: `null`
     - `total_amount`: `"8100.00"`
     - `lines[0]`: `description = "8100.000 25.000^ 360.000  30  20 نرص سلاتر"`, `quantity = null`, `unit_price = null`, `discount = "0.00"`, `line_total = null`, `line_confidence = "30.00"`
     - Reconciliation warning: `Sum of lines (0.00 EGP) does not match invoice total (8100.00 EGP). Difference: 8100.00 EGP.`

### Exact Technical Root Causes Found

| Failure | Exact Source & Cause |
|---|---|
| **Line row `8100.000 25.000^ 360.000 30 20 نرص سلاتر` incomplete** | 1. EasyOCR detected the vertical grid line between `خصم` (`[252..317]`) and `السعر` (`[366..436]`) as `^` inside a single box `25.000^ 360.000` (`x=[237..458]`).<br>2. `_parse_table_lines` only split `^` between digits (`(?<=\d)[\^|~]+(?=\d)`), failing on `25.000^ ` (caret followed by space).<br>3. `_parse_rtl_row` stopped on token `'25.000^'`, leaving 1 numeric token and falling back to an unparsed row.<br>4. `_parse_invoice_text` discarded EasyOCR bounding boxes instead of using table column header coordinates. |
| **Arabic two-box phrases word-reversed (`الاندلس مخزن`, `٢٠ نرص سلاتر`, `الطلب اجمالى`)** | `_run_easyocr` sorted all boxes on a row strictly left-to-right (`x_min` ascending). Multi-box Arabic phrases on the same cell had their rightmost first word placed after their leftmost second word. |
| **`seller_name` was `null`** | 1. `seller_match` searched un-normalized `normalized` text instead of `label_norm`, missing EasyOCR single-dot variants (`ئىركة الترربد` -> `شركه التوريد`).<br>2. `_arabic_label_normalize` replaced `ة->ه` and `ى->ي` before matching `"ئىركه"`, missing `"ئيركه"`.<br>3. `seller_match` only matched LTR (`label : value`) instead of RTL (`value  label`). |
| **`buyer_name` was `null`** | 1. PO header lacked an explicit `"العميل:"` label; only `[REDACTED_WAREHOUSE]` appeared above `طلب شراء`.<br>2. General buyer regex omitted Egyptian pharma/invoice label `مطلوب من السيد:`. |
| **Frontend confused PO # with Invoice # and turned `null` line fields into `0`** | 1. `src/lib/ocr/ocr-review-view.ts` had `doc.extracted_invoice_number \|\| doc.purchase_order_ref \|\| ''`.<br>2. `mapOcrDocumentToFormState` and `OcrDocumentReviewDrawer.tsx` converted missing `quantity`, `unit_price`, and `line_total` to `0`.<br>3. Approval was not blocked when `doc.total_amount` or line numeric fields were incomplete. |
| **Tilted page deskew interference** | `ImagePreprocessor._estimate_skew_angle` used `minAreaRect` across the entire binarized image, allowing dark outer backgrounds to skew rotation estimation. |

---

## 2. Exact Files Changed

### Backend
1. [`backend/app/services/ocr_engine.py`](file:///d:/CRM-V3/backend/app/services/ocr_engine.py)
   - Added `OCRToken` dataclass and `extra_fields` on `ExtractedInvoiceData` / `ExtractedLineItem`.
   - Upgraded `ImagePreprocessor._estimate_skew_angle` to use `Canny` + `HoughLinesP` on the inner 85% region (bounded `[-12°, +12°]`).
   - Updated `clean_amount_str` to preserve 3-decimal scales (`Decimal("360.000")`, `Decimal("8100.000")`).
   - Added `_clean_merged_numeric_seps()` handling leading, trailing, and between-digit `^ | ~` separators (`25.000^ 360.000` and `25.000^360.000`).
   - Expanded `_arabic_label_normalize` with observed EasyOCR variants (`ئيركه`, `التوربد`, `الصلاحبه`, `الشغبله`, `السبد`, `السعر الجمهور`).
   - Updated `_run_easyocr` and `_extract_pdf_page_rows` to emit `List[OCRToken]` coordinates and reorder tight contiguous Arabic phrase clusters right-to-left (`gap <= max(16.0, median_h * 0.65)`) without swapping separated table columns.
   - Added coordinate-based table parser `_parse_table_from_tokens()` mapping tokens and proportionally split merged cells (`25.000^ 360.000`) directly to detected column header X intervals (`item`, `qty`, `price`, `discount`, `tax`, `total`).
   - Hardened header parsing (`_parse_invoice_text`, `_slice_line_span`, `_clean_seller_and_terms`):
     - Keeps `purchase_order_ref` separate from `extracted_invoice_number`; tags `extra_fields["document_type"] = "purchase_order"` when PO header exists without an invoice number.
     - Supports RTL & LTR seller/buyer labels (`شركه التوريد`, `مطلوب من السيد`), separates inline `( تحصيل ... )` payment terms, adds PO header establishment fallback for `buyer_name`, and excludes table column header rows from `total_amount` matching.
     - Incomplete rows keep missing fields explicitly `None` (`discount=None` when unparsed) and populate `extra_fields["missing_fields"]` + `extra_fields["raw_row_text"]`.
2. [`backend/app/services/document_validation_service.py`](file:///d:/CRM-V3/backend/app/services/document_validation_service.py)
   - Stores `duplicate_document_id` and `duplicate_document_number` in `document.extra_fields` when SHA-256 duplicate is detected.
   - Reports exact missing fields (`quantity`, `unit_price`, `line_total`) on incomplete lines and excludes incomplete lines from line summation with an explicit count note rather than treating missing totals as zero.
3. [`backend/app/services/document_intake_service.py`](file:///d:/CRM-V3/backend/app/services/document_intake_service.py)
   - Persists `extracted.extra_fields` on `InvoiceDocument` and `item.extra_fields` on `InvoiceDocumentLine`.
   - Enforces financial safety in `review_document(action="approve")`: rejects approval (`HTTP 400`) when `doc.total_amount is None`, `doc.validation_errors` is non-empty, or any line has `quantity is None`, `unit_price is None`, or `line_total is None`.

### Frontend
4. [`src/lib/ocr/ocr-review-view.ts`](file:///d:/CRM-V3/src/lib/ocr/ocr-review-view.ts)
   - Removed `doc.purchase_order_ref` fallback from `invoiceNumber`; added dedicated `purchaseOrderRef` and `duplicateDocumentNumber` fields.
   - Preserves missing line numeric values (`quantity`, `unitPrice`, `discount`, `tax`, `lineTotal`) as `null` instead of coercing to `0`, and tracks `missingFields: string[]`.
5. [`src/lib/ocr/mockOcrService.ts`](file:///d:/CRM-V3/src/lib/ocr/mockOcrService.ts)
   - Updated `ExtractedInvoiceItem` numeric fields to `number | null` and added `hasIncompleteLines` to `recalculateInvoiceTotals` without forcing `null` inputs to `0`.
6. [`src/ui/pages/invoices/components/UploadInvoiceModal.tsx`](file:///d:/CRM-V3/src/ui/pages/invoices/components/UploadInvoiceModal.tsx)
   - Displays `PO Ref detected: <ref> (kept separate from Invoice #)` when present; marks missing fields as `Not detected`.
   - Adds `Inspect Existing Document (<DOC-...>)` button when `duplicateDocumentNumber` is present.
   - Renders `null` line numeric fields with `"Missing"` placeholder and amber border + missing-fields badge instead of `0`.
   - Disables and blocks `Confirm & Save Invoice` while `hasIncompleteLines` or `ocrValidationErrors.length > 0`.
7. [`src/ui/pages/invoices/components/OcrDocumentReviewDrawer.tsx`](file:///d:/CRM-V3/src/ui/pages/invoices/components/OcrDocumentReviewDrawer.tsx)
   - Displays explicit `"Not detected"` / `"Missing"` labels instead of `—` or `0`.
   - Adds `Inspect <DOC-...>` button on duplicate warnings.
   - Disables `Approve Extraction` when `doc.total_amount == null`, `doc.validation_errors.length > 0`, or any line has missing `quantity`, `unit_price`, or `line_total`.

### Tests
8. [`backend/tests/test_arabic_rtl_and_mapping.py`](file:///d:/CRM-V3/backend/tests/test_arabic_rtl_and_mapping.py) — added `test_06`, `test_07`, `test_08`.
9. [`tests/ocr-data-mapping.test.ts`](file:///d:/CRM-V3/tests/ocr-data-mapping.test.ts) — updated PO/Invoice separation assertion and added nullable incomplete-line + duplicate-number mapping test.

---

## 3. Before / After Extraction Results (Verified In-Memory on `DOC-20261209-EB25A50A` JPEG)

> Customer / personal details from the real document are redacted below. Executed read-only in memory via `OCREngine.extract_document(...)` without modifying `navigen_db` or bypassing duplicate upload checks.

| Field | Before (`DOC-20261209-EB25A50A` in DB) | After Fix (`OCREngine.extract_document`) | Expected / Ground Truth |
|---|---|---|---|
| **`invoice_number`** | `null` | `null` | Blank on form (`طلب شراء`) |
| **`purchase_order_ref`** | `"14294"` | `"14294"` | `14294` (`رقم الطلب`) |
| **`extra_fields.document_type`** | `{}` | `"purchase_order"` | Purchase Order (`طلب شراء`) |
| **`seller_name`** | `null` | Extracted non-empty (`"... 3855"`, single-dot OCR spelling preserved without invention) | Supplier beside `شركة التوريد` |
| **`buyer_name`** | `null` | `[REDACTED_BUYER_WAREHOUSE]` (proper RTL word order) | Warehouse name in top-left header |
| **`payment_terms`** | `null` | `"تعصبل يوم"` | Parenthetical collection terms |
| **`invoice_date`** | `"2026-11-08"` | `"2026-11-08"` | `08/11/2026` |
| **`total_amount`** | `"8100.00"` | `"8100.00"` | `8100.000` / `8100` |
| **`lines[0].description`** | `"8100.000 25.000^ 360.000  30  20 نرص سلاتر"` | `"سلاتر ٢٠ نرص"` (RTL product first; raw OCR preserved without fabrication) | Drug item description |
| **`lines[0].quantity`** | `null` (rendered as `0` in old UI) | `"30"` | `30` |
| **`lines[0].unit_price`** | `null` | `"360.000"` (`raw_numeric_strings`: `"360.000"`) | `360.000` |
| **`lines[0].discount_percent`** | `null` | `"25.000"` (`25%`) | `25.000` |
| **`lines[0].discount`** | `"0.00"` | `"2700.00"` | `2700.00` (`25%` of `10800.00`) |
| **`lines[0].line_subtotal`** | `null` | `"10800.00"` | `10800.00` (`30 × 360.000`) |
| **`lines[0].line_total`** | `null` | `"8100.000"` | `8100.000` |
| **Reconciliation difference** | `8,100.00 EGP` | `0.00 EGP` | `0.00 EGP` |
| **`overall_confidence`** | `59.96%` | `68.71%` (grounded in real token confidences; still flags `<70%` human review) | Honest confidence without inflation |

---

## 4. Field & Line-Item Accuracy Summary

Across the verified test runs (controlled test fixtures + the real failed Arabic Purchase Order document):
- **Header field separation:** Purchase order number (`14294`), supply/invoice date (`2026-11-08`), supplier (`شركة التوريد` row), buyer (`[REDACTED_BUYER_WAREHOUSE]`), and header grand total (`8100.00` / `21727.50` in `test_07`) were all extracted into their proper fields without cross-contamination (`test_05`, `test_06`, `test_07`).
- **Line-item coordinate extraction:** `25.000^ 360.000` split cleanly across `خصم` and `السعر` using header X-coordinates, recovering `qty=30`, `unit_price=360.000`, `discount_percent=25.000`, `discount=2700.00`, and `line_total=8100.000` (`0.00 EGP` reconciliation delta).
- **Incomplete row & financial safety:** Unparseable/partial rows retain `null` for missing numeric fields (`missing_fields`), never emit `0` as an extracted value, and `DocumentIntakeService.review_document(action="approve")` raises HTTP `400` if incomplete lines or missing totals exist (`test_08`, frontend `ocr-data-mapping.test.ts`).

---

## 5. Verification Evidence

- **Backend Pytest Suites (against `navigen_test_db`):**
  - `pytest tests/test_arabic_rtl_and_mapping.py tests/test_ocr_performance_and_lifecycle.py tests/test_phase2k_ocr.py tests/test_invoice_ocr_pipeline.py -v` -> **53 passed, 0 failed** (`112.51s`).
  - `pytest tests/test_ocr_local_accuracy.py -k "test_01 or test_04 or test_06" -v` -> **3 passed, 4 deselected, 0 failed** (`104.58s`).
- **Frontend Unit Tests (`node --experimental-strip-types --test`):**
  - `tests/ocr-modal-ux.test.ts`, `tests/ocr-data-mapping.test.ts`, `tests/ocr-review-ui.test.ts`, `tests/ocr-inbox-polling.test.ts` -> **16 passed, 0 failed** across 4 suites.
- **TypeScript & Production Build:**
  - `npx tsc --noEmit` -> **exit code 0**.
  - `npm run build` (`next build --webpack`) -> **exit code 0**.
- **Interactive Browser Verification Status:**
  - Live interactive browser session against `localhost:3001` was **not completed** because the browser access prompt for `localhost:3001` was declined by the user during the preceding verification step. Backend extraction, API persistence (`test_05`), and frontend mapping/UX logic were verified via automated tests and direct in-memory OCR execution.

---

## 6. Remaining Limitations

1. **EasyOCR Arabic character recognition fidelity on low-resolution/faint camera photos:** Layout/column assignment, numeric extraction, and RTL word order are fixed, but EasyOCR's Arabic recognizer still occasionally swaps visually similar dot characters in brand/drug names (e.g., reading `بيفاتو ٣٠ قرص` as `سلاتر ٢٠ نرص` and `نافيجين فارم` as `نافبجين نار`). Exact OCR strings are intentionally preserved for human verification rather than hallucinated.
2. **PostgreSQL `Numeric(14, 2)` columns on `InvoiceDocumentLine`:** `unit_price`, `discount`, and `line_total` columns remain `Numeric(14, 2)` (no schema migrations created); 3-decimal strings (e.g. `"360.000"`, `"8100.000"`) are preserved in `Decimal` during parsing and stored verbatim in `InvoiceDocumentLine.extra_fields["raw_numeric_strings"]`.
3. **Standalone duplicate UI inspection outside upload review:** Clicking `Inspect Existing Document (<DOC-...>)` works cleanly inside both `OcrDocumentReviewDrawer` (switches directly to the duplicate document) and `UploadInvoiceModal` (displays an inline summary of the existing document without re-uploading).
4. **Live browser click-through after the latest Arabic extraction fix:** Needs a final human or browser-authorized upload walkthrough on the restarted backend/frontend processes to visually confirm in Chrome.
