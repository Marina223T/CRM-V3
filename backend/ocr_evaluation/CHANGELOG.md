# OCR Engine & Pipeline Changelog

## Phase 1 — Engine-Level Fixes (`ocr_engine.py`, `invoice_validator.py`, `ocr_patches.py`, `config.py`)

1. **Invoice-level arithmetic validation & weakest-link confidence (`apply_validation`)**
   - Replaced mean-based `overall_confidence` at the end of `_parse_invoice_text` with `apply_validation(result)`.
   - Validates per-line math (`qty * unit_price - discount + tax == line_total`), tries grand-total recipes (`sum_lines [+tax] [-discount] [+charges]`), sets `overall_confidence` from the weakest critical field, and populates `validation_errors`, `validation_warnings`, and `extra_fields["needs_review" | "totals_reconciled" | "totals_recipe"]`.
   - **Measured effect (synthetic 6-invoice set):** Wrong-invoice flagging rose from **16.7% (1/6)** to **66.7% (4/6)**; the 2 unflagged invoices had 100% correct numeric totals/lines and differed only by minor OCR character noise in product descriptions (`0` vs `O`).

2. **Single-pass resize + EasyOCR `mag_ratio=1.0` (`resize_to_long_side`, `OCR_MAX_SIDE`)**
   - Replaced the 3-step resize in `ImagePreprocessor.preprocess_for_ocr` with `resize_to_long_side(..., settings.OCR_MAX_SIDE)` and set `canvas_size=settings.OCR_MAX_SIDE, mag_ratio=1.0` in `_run_easyocr`.
   - **Adjustment / Revert note:** `OCR_MAX_SIDE=2000` initially caused 4/7 failures in `tests/test_ocr_local_accuracy.py` (`PO-8821` -> `P0-8821`, missed small-font lines). Raised default `OCR_MAX_SIDE` to `2400` in `config.py`, which restored accuracy across all 7 real-OCR tests.

3. **Fast downscaled skew estimation (`estimate_skew_fast`)**
   - Replaced `_estimate_skew_angle` body with `estimate_skew_fast(gray, cv2_mod)` operating on a 900px-wide copy.
   - **Bug fixed during verification:** `cv2.HoughLinesP` returned `(N, 4)` rather than `(N, 1, 4)` in this OpenCV build, causing `TypeError` on `l[0]` and silently returning `0.0` skew (failing `test_02_rotated_noisy_jpeg_scan_real_ocr`). Fixed with `lines.reshape(-1, 4)`.

4. **Digit-only numeric re-recognition (`refine_numeric_results`)**
   - Added `refine_numeric_results(reader, rgb_arr, results)` right after `reader.readtext` with exception fallback to original results.
   - **Measured effect (synthetic 6-invoice set):** Numeric CER dropped from **46.02% -> 30.97%** (-15.05 percentage points), grand-total accuracy rose from **66.7% -> 100.0%**, and header `order_number` exact match rose from **33.3% -> 66.7%**.
   - **Speed trade-off:** Combined with `OCR_MAX_SIDE=2400`, uncached per-invoice median wall-clock time increased from **32.59s -> 48.02s** (p95: **33.87s -> 50.42s**), while cached retries/re-uploads return immediately.

5. **In-memory LRU OCR cache (`OCR_CACHE`)**
   - Added SHA-256 + engine cache in `OCREngine.extract_document` returning `copy.deepcopy(hit)`, with `bypass_cache: bool = False`.

6. **Whole-word Arabic label normalizer & EGP currency regex (`build_label_replacer`, `EGP_EVIDENCE`)**
   - Compiled `_LABEL_REPLACER` once at module level using `build_label_replacer` (removing duplicate/identity keys) so `"السر"` -> `"السعر"` never corrupts words like `"السرطان"`.
   - Replaced `ج\.?م` with `EGP_EVIDENCE` so `"جمعية"` and `"المجموع"` do not trigger false EGP matches.

---

## Phase 2 — System Integration (`document_intake_service.py`, `telegram_service.py`, `ocr_engine.py`, `config.py`)

1. **Persistence & status routing:** Merged `ExtractedInvoiceData.validation_errors` / `validation_warnings` with `DocumentValidationService.validate_and_match` (instead of overwriting), and enforced `needs_review` routing when `needs_review=True`, `validation_errors` is non-empty, or `overall_confidence < OCR_REVIEW_CONFIDENCE_THRESHOLD` (70.0). Never auto-approves.
2. **Review loop (`correct` / `retry`):**
   - `correct` now recomputes `line_subtotal` (and missing `line_total`), clears stale `missing_fields` on complete manually corrected lines, and re-runs `apply_validation` via `_revalidate_after_corrections`.
   - `retry` now passes `bypass_cache=True` and increments `attempt_number` on the new `OCRProcessingJob`.
3. **Draft invoice safety guard:** `create_draft_invoice_from_document` now returns HTTP 400 if `totals_reconciled` is False (unless all lines are `is_manually_corrected`), or any line lacks valid `quantity`/`unit_price` or `matched_product_id` (unless that line is `is_manually_corrected`).
4. **Telegram async non-blocking & review notice:** `TelegramService.process_telegram_update` now runs `DocumentIntakeService.save_uploaded_document` via `starlette.concurrency.run_in_threadpool` (never blocking the async event loop) and notifies the user when `needs_review` is set without exposing sensitive content.
5. **Bounded concurrency & timings:** Added `_OCR_CONCURRENCY_SEM = threading.BoundedSemaphore(value=2)` in `OCREngine.extract_document` and recorded `timings_ms` (`ocr`, `parse_validate`, `total`) in `extra_fields`.

---

## Kept Unchanged (and Why)
- **Database schema & migrations:** No new columns added; all validation/reconciliation/timing fields use existing `InvoiceDocument` / `InvoiceDocumentLine` / `OCRProcessingJob` columns and `extra_fields` JSONB.
- **PyMuPDF text-layer path:** Preserved untouched for selectable-text PDFs (highest accuracy and lowest latency).
- **Coordinate-based table parser + regex fallback:** Preserved intact.
