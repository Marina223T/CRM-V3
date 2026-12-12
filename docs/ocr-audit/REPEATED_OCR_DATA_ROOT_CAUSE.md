# Navigen — Root Cause Investigation: Repeated Identical OCR Data & Empty Line Items

**Date:** 2026-12-09  
**Project Root:** `D:\CRM-V3`  
**Mode:** Strictly Read-Only Investigation (no code, migrations, dependencies, or database records modified).

---

## Executive Summary

The reported symptoms have **two independent, compounding root causes** — one in the **frontend upload/review modal (`UploadInvoiceModal.tsx`)** that causes **every** invoice upload to display identical hardcoded/fallback values, and one in the **local Arabic OCR parser (`ocr_engine.py`)** that causes RTL Arabic supply-order images to produce `null` header fields and empty `lines: []`:

1. **Frontend Hardcoded & Mock-Store Fallbacks ([`UploadInvoiceModal.tsx`](file:///d:/CRM-V3/src/ui/pages/invoices/components/UploadInvoiceModal.tsx)):**
   The global "Upload Invoice" overlay wired in [`App.tsx`](file:///d:/CRM-V3/src/ui/App.tsx#L585-L592) uses `UploadInvoiceModal.tsx`. Even though `UploadInvoiceModal` calls `ocrApi.uploadDocument()` and polls `ocrApi.getDocumentDetails()`, it **discards `doc.seller_name`, `doc.buyer_name`, `doc.purchase_order_ref`, `doc.currency`, and `doc.payment_terms`**, and falls back to mock stores/constants:
   - **Supplier:** Hardcoded `'Navigen Pharmaceuticals'` ([`UploadInvoiceModal.tsx:72, 111, 209, 229`](file:///d:/CRM-V3/src/ui/pages/invoices/components/UploadInvoiceModal.tsx#L209)).
   - **Customer:** Hardcoded `customerName: ''` ([`UploadInvoiceModal.tsx:210`](file:///d:/CRM-V3/src/ui/pages/invoices/components/UploadInvoiceModal.tsx#L210)), which falls back to `activeCustomers[0]` from the mock `customersStore` ([`customers.ts:26`](file:///d:/CRM-V3/src/data/mock/customers.ts#L26)) → `clientsMockData[0]` = **`'Dr. Sarah Kim'`** (`د. سارة كيم`, [`clients/mock-data.ts:89-92`](file:///d:/CRM-V3/src/ui/pages/clients/mock-data.ts#L89-L92)).
   - **Invoice Number:** Reads only `doc.extracted_invoice_number || ''` ([`UploadInvoiceModal.tsx:206`](file:///d:/CRM-V3/src/ui/pages/invoices/components/UploadInvoiceModal.tsx#L206)), then falls back to `generateInvoiceNumber()` ([`UploadInvoiceModal.tsx:226`](file:///d:/CRM-V3/src/ui/pages/invoices/components/UploadInvoiceModal.tsx#L226)), which reduces `invoicesStore` from base `1050` and **always returns `'INV-1051'`** ([`invoices.ts:164-170`](file:///d:/CRM-V3/src/data/mock/invoices.ts#L164-L170)).
   - **Repeated Dates:** `setIssueDate(extracted.invoiceDate || getSystemCurrentDate())` and `setDueDate(extracted.dueDate || getSystemCurrentDate())` ([`UploadInvoiceModal.tsx:227-228`](file:///d:/CRM-V3/src/ui/pages/invoices/components/UploadInvoiceModal.tsx#L227-L228)) default missing dates to today's system date (`2026-12-09`) or the same date (`2026-11-08`) when re-uploading the same sample file.

2. **Backend Local OCR Parser RTL / Decimal-Precision Gaps ([`ocr_engine.py`](file:///d:/CRM-V3/backend/app/services/ocr_engine.py)):**
   Real local OCR (`easyocr`) **is executing** and producing distinct `raw_text` per image, and persisting it to `navigen_db`. However, on real Egyptian Arabic RTL supply-order photos (`WhatsApp_Image_2026-11-09_at_10.20.05_PM__1_.jpeg`), EasyOCR outputs RTL rows (`VALUE  LABEL` and `TOTAL  DISCOUNT  PRICE  QTY  PRODUCT`) with 3-decimal amounts (`8100.000`) and spelling variants (`اجمالى` with `ى`, `طلب شراء`). Because `OCREngine._parse_invoice_text()` and `_parse_table_lines()` only match LTR `LABEL: VALUE` headers, LTR item rows, and 1–2 decimal places, `extracted_invoice_number`, `purchase_order_ref`, `seller_name`, `buyer_name`, `total_amount` became `None`, and `lines` became `[]`.

---

## 1. Search Results for Repeated Values (`INV-1051`, `Navigen Pharmaceuticals`, `Sara`, Dates)

| Displayed Value | Exact Source File & Lines | Origin Type |
| :--- | :--- | :--- |
| **`INV-1051`** | [`src/data/mock/invoices.ts#L164-L170`](file:///d:/CRM-V3/src/data/mock/invoices.ts#L164-L170) (`generateInvoiceNumber`, base `1050` → `1050 + 1 = INV-1051`) called by [`UploadInvoiceModal.tsx#L226`](file:///d:/CRM-V3/src/ui/pages/invoices/components/UploadInvoiceModal.tsx#L226) | Mock store sequence generator fallback when `doc.extracted_invoice_number` is `null`/empty |
| **`Navigen Pharmaceuticals`** | [`src/ui/pages/invoices/components/UploadInvoiceModal.tsx#L72`](file:///d:/CRM-V3/src/ui/pages/invoices/components/UploadInvoiceModal.tsx#L72), [`#L111`](file:///d:/CRM-V3/src/ui/pages/invoices/components/UploadInvoiceModal.tsx#L111), [`#L209`](file:///d:/CRM-V3/src/ui/pages/invoices/components/UploadInvoiceModal.tsx#L209), [`#L229`](file:///d:/CRM-V3/src/ui/pages/invoices/components/UploadInvoiceModal.tsx#L229) | Hardcoded string literal inside `UploadInvoiceModal` (ignores `doc.seller_name`) |
| **`Dr. Sarah Kim` (Sara)** | [`src/ui/pages/clients/mock-data.ts#L89-L92`](file:///d:/CRM-V3/src/ui/pages/clients/mock-data.ts#L89-L92) → [`src/data/mock/customers.ts#L26`](file:///d:/CRM-V3/src/data/mock/customers.ts#L26) → [`UploadInvoiceModal.tsx#L56-L58, L210, L230-L231`](file:///d:/CRM-V3/src/ui/pages/invoices/components/UploadInvoiceModal.tsx#L210) | `UploadInvoiceModal` hardcodes `customerName: ''` (ignoring `doc.buyer_name`) and falls back to `activeCustomers[0]` (`Dr. Sarah Kim`) |
| **Repeated Dates** | [`src/ui/pages/invoices/components/UploadInvoiceModal.tsx#L73-L78, L227-L228`](file:///d:/CRM-V3/src/ui/pages/invoices/components/UploadInvoiceModal.tsx#L227-L228) (`getSystemCurrentDate()`) + `2026-11-08` from re-uploading the same JPEG | Fallback to today's date when `extracted_invoice_date` / `extracted_due_date` is `null` |
| **Mock OCR Service (secondary fallback)** | [`src/lib/ocr/mockOcrService.ts#L121-L218`](file:///d:/CRM-V3/src/lib/ocr/mockOcrService.ts#L121-L218) | Used if `fileData.dataUrl` is absent (`UploadInvoiceModal.tsx:219`); returns `Navigen Pharmaceuticals Egypt S.A.E.` and `customers[0]` (`Dr. Sarah Kim`) |

*Note:* The dedicated OCR Inbox drawer ([`OcrDocumentReviewDrawer.tsx#L80-L89`](file:///d:/CRM-V3/src/ui/pages/invoices/components/OcrDocumentReviewDrawer.tsx#L80-L89)) **does** bind directly to `res.extracted_invoice_number`, `res.seller_name`, `res.buyer_name`, `res.total_amount`, and `res.lines` without mock fallbacks. The repeated `Sara` / `Navigen Pharmaceuticals` / `INV-1051` behavior occurs exclusively in `UploadInvoiceModal.tsx` (opened via `App.tsx:585`).

---

## 2. Live Database & Upload Trace (`navigen_db`, Read-Only)

Inspected the latest uploaded records in `navigen_db` (`invoice_documents`, `ocr_processing_jobs`, `invoice_document_lines`):

- **Latest Uploaded Document:**
  - **Document ID:** `8fcb3e38-c363-4d97-80ad-cd404386d612` (`DOC-20261209-8FCB3E38`)
  - **Filename:** `WhatsApp_Image_2026-11-09_at_10.20.05_PM__1_.jpeg` (SHA-256 prefix `c237f50e392be3ae`, uploaded 3 consecutive times at `19:26:12`, `19:27:52`, `19:28:08`)
  - **Status:** `needs_review` | **Confidence:** `63.28%`
  - **OCR Processing Job:** `eb19b00f-927f-45d4-80ed-3b6e55561762` | `job_status='completed'` | `ocr_engine='easyocr'` | `execution_time_ms=61789` | `error_message=None`
  - **Persisted Header Fields:**
    - `extracted_invoice_number`: `None`
    - `purchase_order_ref`: `None`
    - `extracted_invoice_date`: `2026-11-08`
    - `extracted_due_date`: `None`
    - `seller_name`: `None`
    - `buyer_name`: `None`
    - `total_amount`: `None`
  - **Persisted `InvoiceDocumentLine` count:** `0` (`[]`)
  - **Validation Errors/Warnings:** `['Grand total amount is missing.']`, `['Invoice number was not detected.', 'Seller name was not detected.', 'Buyer name was not detected.', 'Duplicate document detected: Identical file already uploaded as DOC-20261209-94074106.', 'Low OCR confidence (63.28%): Human verification required.']`
  - **Actual Persisted `raw_text` (excerpt):**
    ```text
    الاندلس مخزن  طلب شراء
    14294  رقم الطلب
    تاربخ الفاتورة  م ) تعصيل يوم نار نافبجىن 3855  الترربد ئىركة
    فتارى محمود الزا  الموظف  08/11/2026  تاريخ التوريد
    01221895965  رانس
    الاجمالى  خمم  السر  الشغبلةاالصلاحبة  الكمبة  الصنف
    8100.000 25.000^360.000  30  ٢٠ نرص سلاتر
    اجمالى اصنان
    8100  الطلب اجمالى
    ```

- **Comparison with API Response & Review Form:**
  - `GET /api/v1/ocr/documents/8fcb3e38-c363-4d97-80ad-cd404386d612` returns the persisted record accurately (`seller_name: null`, `buyer_name: null`, `extracted_invoice_number: null`, `extracted_invoice_date: "2026-11-08"`, `extracted_due_date: null`, `total_amount: null`, `lines: []`).
  - `UploadInvoiceModal.tsx` then replaces those `null`s with `'Navigen Pharmaceuticals'`, `'Dr. Sarah Kim'`, `'INV-1051'`, and `2026-12-09` (`getSystemCurrentDate()`), and displays `0` line items.
  - Notably, even on an earlier upload that **did** extract `purchase_order_ref='14294'`, `seller_name='نافيحين فارم (تحصيل يوم ٢١)'`, `total_amount=8100.00`, and `1` line item (`DOC-20261209-7D66F896`), `UploadInvoiceModal.tsx` still hardcoded `supplierName: 'Navigen Pharmaceuticals'`, `customerName: '' -> 'Dr. Sarah Kim'`, and `invoiceNumber: '' -> 'INV-1051'`.

---

## 3. Independent Extraction Verification on Two Distinct Uploaded Images

To prove whether `OCREngine.extract_document()` reuses cached/sample data or runs fresh OCR per file, two distinct image files from `backend/uploads/invoices/20261209/` were processed in-memory (read-only, no DB writes):

1. `WhatsApp_Image_2026-11-09_at_10.20.16_PM__1_.jpeg` → `engine=easyocr`, `conf=63.32%`, `date=2026-11-04`, `raw_text` begins `'م 32:51 01  الاردء :٠ دسر ٦٠٠٦  بار عبد\n20642  طلب نراء رفم فتررة\n...'`
2. `WhatsApp_Image_2026-11-09_at_10.20.05_PM__1_.jpeg` → `engine=easyocr`, `conf=63.29%`, `date=2026-11-08`, `raw_text` begins `'الاندلس مخزن  طلب شراء\n14294  رقم الطلب\n...'`

**Confirmed:** Each image runs EasyOCR independently and produces distinct `raw_text` and distinct dates (`2026-11-04` vs `2026-11-08`). No backend caching or static sample reuse occurs.

---

## 4. Why Line Items (`lines`) Are Empty on Real Arabic Supply-Order Photos

In [`ocr_engine.py`](file:///d:/CRM-V3/backend/app/services/ocr_engine.py), `OCREngine._parse_table_lines()` fails to match rows like:
`8100.000 25.000^360.000  30  ٢٠ نرص سلاتر`
for three concrete reasons:
1. **RTL Column Order:** Egyptian Arabic supply orders print columns right-to-left (`الصنف | الكمية | الصلاحية | السعر | خصم | الإجمالي`), so EasyOCR's left-to-right row reconstruction produces `TOTAL  DISCOUNT  PRICE  QTY  DESCRIPTION`, whereas `pat_4`/`pat_5`/`pat_6` in [`ocr_engine.py#L676-L689`](file:///d:/CRM-V3/backend/app/services/ocr_engine.py#L676-L689) only match LTR `DESCRIPTION  QTY  PRICE  [DISCOUNT]  TOTAL`.
2. **3-Decimal Currency Format:** Values are printed with 3 decimals (`8100.000`, `25.000`, `360.000`), whereas `pat_4`/`pat_5`/`pat_6` only accept `(?:\.\d{1,2})?` (1–2 decimals).
3. **Adjacent Token Delimiter Noise:** EasyOCR inserted `^` between `25.000` and `360.000` (`25.000^360.000`), breaking whitespace-delimited numeric column matching.

Similarly, in `OCREngine._parse_invoice_text()`:
- **RTL Header Order:** `14294  رقم الطلب` and `8100  الطلب اجمالى` place the number **to the left of** the Arabic label (and use `اجمالى` with alef-maksura `ى` rather than `ي`), so `LABEL [:]-? VALUE` regexes miss both `purchase_order_ref` and `total_amount`.

---

## 5. Minimal Code Changes Required to Fix (Not Applied Yet)

1. **Fix `UploadInvoiceModal.tsx` ([`UploadInvoiceModal.tsx#L180-L236`](file:///d:/CRM-V3/src/ui/pages/invoices/components/UploadInvoiceModal.tsx#L180-L236)):**
   - Map `invoiceNumber` from `doc.extracted_invoice_number || doc.purchase_order_ref || ''` — do **not** fall back to `generateInvoiceNumber()` (`INV-1051`), leave blank/flag for review if undetected.
   - Map `supplierName` from `doc.seller_name || ''` — remove hardcoded `'Navigen Pharmaceuticals'`.
   - Map `customerName` from `doc.buyer_name || ''` and `selectedCustomerId` by matching `doc.buyer_name` (or `doc.distributor_id`) — do **not** auto-select `activeCustomers[0]` (`Dr. Sarah Kim`) when unmatched.
   - Map `currency: doc.currency || 'EGP'` and `paymentTerms: doc.payment_terms || ''`; do **not** fill missing `issueDate`/`dueDate` with `getSystemCurrentDate()`.
   - Surface `doc.validation_errors`, `doc.validation_warnings`, `doc.overall_confidence`, and `doc.raw_text` in the review UI, or route the global upload overlay to `OcrUploadModal` + `OcrDocumentReviewDrawer`.
2. **Enhance `OCREngine` RTL Header & Table Parsing ([`ocr_engine.py`](file:///d:/CRM-V3/backend/app/services/ocr_engine.py)):**
   - Support RTL `VALUE  LABEL` order and Arabic normalization (`ى` → `ي`, `ة` → `ه`) in `_parse_invoice_text()` for `رقم الطلب`, `الإجمالي` / `اجمالى الطلب`, `تاريخ التوريد`, etc.
   - Support 1–3 decimal places (`\.\d{1,3}`), strip stray OCR separator punctuation (`^`, `|`) between numbers, and add RTL line-item table matching (`TOTAL  [DISCOUNT]  PRICE  QTY  DESCRIPTION`) in `_parse_table_lines()`.
