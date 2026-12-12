# Navigen OCR — Performance, Empty Extraction & Review Modal UX Fix

**Project:** `D:\CRM-V3`  
**Database Isolation:** Read-only inspection only on `navigen_db`; all automated tests run against `navigen_test_db`.

---

## 1. Root Causes Identified

1. **Excessive OCR Delay & Apparent Timeout:**
   - First-request EasyOCR reader cold initialization (`20.69s` measured) ran lazily on the first upload/page inside a single request lifecycle, combined with quantized LSTM inference (`~50.2s` on a `2000x1500` JPEG -> total `> 70s`).
   - Meanwhile, the previous `UploadInvoiceModal.tsx` timed out after `60s` and ran fake progress timers.
   - Repeated/concurrent retries could also spawn duplicate `OCRProcessingJob` rows when a job was already `running`.
2. **Empty OCR Review Screen:**
   - When polling timed out or exited early, `UploadInvoiceModal.tsx` failed to gate on a terminal backend status (`needs_review`, `extracted`, `approved`, `rejected`, `failed`) and opened the review stage with empty/null fields.
3. **Accidental Modal Dismissal & Lost Edits:**
   - `StandardModal` (`src/ui/design-system/components/Modal.tsx`) defaulted both `closeOnBackdrop` and `closeOnEscape` to `true`, so clicking outside or pressing `Escape` immediately closed `UploadInvoiceModal` and `OcrDocumentReviewDrawer` and discarded edits.
   - `OcrDocumentReviewDrawer` polling while `queued`/`processing` also risked overwriting active edits if `isEditing` was not guarded.

---

## 2. Files Changed

- [`backend/app/services/ocr_engine.py`](file:///d:/CRM-V3/backend/app/services/ocr_engine.py) — Configured `quantize=False`, bounded `torch.set_num_threads(min(8, cpu_count))`, added `_EASYOCR_INFERENCE_LOCK` + `torch.inference_mode()` around `reader.readtext(..., batch_size=32, canvas_size=2000, mag_ratio=1.2)`, and added `OCREngine.warmup()`.
- [`backend/app/main.py`](file:///d:/CRM-V3/backend/app/main.py) — Launches non-blocking daemon `OCREngine.warmup()` in `lifespan` when `APP_ENV != "test"` and `OCR_ENGINE in ("local", "easyocr")`.
- [`backend/app/services/document_intake_service.py`](file:///d:/CRM-V3/backend/app/services/document_intake_service.py) — Prevents concurrent duplicate `OCRProcessingJob` runs while `job_status == "running"`, returns `409 Conflict` on `"retry"` while `queued`/`processing`, and enforces approval financial safety guards.
- [`src/ui/design-system/components/Modal.tsx`](file:///d:/CRM-V3/src/ui/design-system/components/Modal.tsx) — Added `closeOnBackdrop` and `closeOnEscape` props to `StandardModalProps`.
- [`src/ui/pages/invoices/components/UploadInvoiceModal.tsx`](file:///d:/CRM-V3/src/ui/pages/invoices/components/UploadInvoiceModal.tsx) — Asynchronous `pollUntilTerminal()` (2s interval, 240s budget, `Continue Waiting` / `Retry OCR`), strict terminal-status gate before entering `'review'`, `closeOnBackdrop={false}`, `closeOnEscape={false}`, `isDirty` tracking with in-modal `Keep Editing` / `Discard & Close` confirmation dialog, and Raw OCR Text toggle.
- [`src/ui/pages/invoices/components/OcrDocumentReviewDrawer.tsx`](file:///d:/CRM-V3/src/ui/pages/invoices/components/OcrDocumentReviewDrawer.tsx) — Enforced `closeOnBackdrop={false}`, `closeOnEscape={false}`, unsaved-edit confirmation guard, and `2500ms` polling while `queued`/`processing` that preserves `editedHeader`/`editedLines` when `isEditing` is active.
- [`backend/tests/test_ocr_performance_and_lifecycle.py`](file:///d:/CRM-V3/backend/tests/test_ocr_performance_and_lifecycle.py) & [`tests/ocr-modal-ux.test.ts`](file:///d:/CRM-V3/tests/ocr-modal-ux.test.ts) — Added regression tests for singleton reader reuse, non-blocking queued uploads, duplicate-job/409 prevention, actionable error states, and modal non-dismissal UX.

---

## 3. Measured Stage Timings (Real Image Benchmark)

Measured locally on CPU using `277da318-..._WhatsApp_Image_2026-11-09_at_10.20.16_PM__1_.jpeg`:

| Stage | Pre-Optimization | Post-Optimization (`quantize=False`, `batch_size=32`, `warmup`) | Notes |
|---|---|---|---|
| **EasyOCR Reader Init (cold)** | `20.69s` | `8.51s` (moved to non-blocking startup warmup -> `0.0s` on request path) | Singleton reused across uploads (`test_01`) |
| **Image Preprocessing** | `209–353ms` | `~210–350ms` | EXIF transpose, upscale/cap, denoise, deskew, CLAHE |
| **EasyOCR `readtext`** | `49.8–50.2s` | `38.81s` (at `batch_size=32`; `canvas_size=2000, mag_ratio=1.2` retained for decimal accuracy) | Note: reducing `canvas_size=1600, mag_ratio=1.15` caused `420.00 -> 42000.00` regression so full resolution was retained |
| **Header + Line Parsing** | `33.6ms` | `< 50ms` | Coordinate-based RTL/LTR + Decimal parsing |
| **`POST /upload?auto_process=true`** | Background task queued | Returns `201` with `status="queued"` promptly without blocking for OCR inference | Verified in `test_02_upload_returns_queued_promptly_without_blocking_on_ocr` |

---

## 4. Test & Build Verification

- **Backend Pytest (`navigen_test_db`):**
  - `test_ocr_performance_and_lifecycle.py` + `test_arabic_rtl_and_mapping.py` + `test_phase2k_ocr.py` + `test_invoice_ocr_pipeline.py`: **53 passed, 0 failed** (`112.51s`).
  - `test_ocr_local_accuracy.py -k "test_01 or test_04 or test_06"`: **3 passed, 4 deselected, 0 failed**.
- **Frontend Unit Tests:**
  - `ocr-modal-ux.test.ts`, `ocr-data-mapping.test.ts`, `ocr-review-ui.test.ts`, `ocr-inbox-polling.test.ts`: **16 passed, 0 failed**.
- **TypeScript & Build:**
  - `npx tsc --noEmit`: **exit code 0**.
  - `npm run build`: **exit code 0**.
- **Browser E2E Check Status:**
  - Interactive browser session on `http://localhost:3001` was **not completed** because the browser access prompt for `localhost:3001` was declined by the user (to keep the pre-existing `port 8000` / `navigen_db` processes untouched, tests ran on isolated `3001` -> `8001` pointed at `navigen_test_db`).

---

## 5. Remaining Limitations

1. CPU-only EasyOCR (`ar+en`) still requires `~38–55s` per high-resolution mobile photo at `canvas_size=2000, mag_ratio=1.2` — accuracy was prioritized over downscaling that dropped decimal points. Asynchronous upload + polling (`240s` max wait + `Continue Waiting`) handles this cleanly without freezing the API or opening empty forms.
2. Live browser verification remains pending user browser access authorization or manual walkthrough against the restarted application servers.
