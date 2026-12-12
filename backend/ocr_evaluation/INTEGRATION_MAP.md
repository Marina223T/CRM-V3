# OCR Integration Map (Phase 0 Discovery)

Generated before any code edits. Maps the full OCR ingestion, processing, persistence, validation, review, and draft-invoice lifecycle in `backend/`.

---

## 1. Callers of `OCREngine.extract_document`

The single production caller of `OCREngine.extract_document` is:
- `DocumentIntakeService.process_ocr_job(db, document_id)` in [document_intake_service.py](file:///d:/CRM-V3/backend/app/services/document_intake_service.py#L428-L432) (when `settings.OCR_ENGINE != "invoice_ocr"`).

Upstream entry points that trigger `process_ocr_job`:
1. **Web Upload** (`POST /api/v1/ocr/upload` in [ocr_documents.py](file:///d:/CRM-V3/backend/app/api/v1/ocr_documents.py#L84-L105)):
   - Calls `DocumentIntakeService.save_uploaded_document(..., auto_process=auto_process, background_tasks=background_tasks)`.
   - When `auto_process=True` and `background_tasks` is provided, schedules `DocumentIntakeService.process_ocr_job_background(doc.id)` via FastAPI `BackgroundTasks` (runs in Starlette's threadpool with an isolated `SessionLocal()`).
2. **Telegram Bot Webhook** (`POST /api/v1/ocr/telegram/webhook` in [ocr_documents.py](file:///d:/CRM-V3/backend/app/api/v1/ocr_documents.py#L457-L469)):
   - `async def telegram_webhook` awaits `TelegramService.process_telegram_update(db, update_payload)` ([telegram_service.py](file:///d:/CRM-V3/backend/app/services/telegram_service.py#L141-L271)).
   - Calls `DocumentIntakeService.save_uploaded_document(..., source="telegram", auto_process=True)` **without `background_tasks`**.
   - **Blocking issue:** Because `process_telegram_update` is `async def` and `save_uploaded_document` calls `cls.process_ocr_job(db, doc.id)` synchronously, `OCREngine.extract_document` currently runs **on the async event loop** for Telegram uploads.
3. **Manual Retry** (`POST /api/v1/ocr/documents/{document_id}/review` with `action="retry"` in [ocr_documents.py](file:///d:/CRM-V3/backend/app/api/v1/ocr_documents.py#L196-L218)):
   - Sync endpoint (`def review_invoice_document`, runs in FastAPI threadpool) -> `DocumentIntakeService.review_document(..., action="retry")` ([document_intake_service.py](file:///d:/CRM-V3/backend/app/services/document_intake_service.py#L637-L652)) -> calls `cls.process_ocr_job(db, doc.id)` synchronously.
4. **Evaluation / Benchmark Scripts** (non-production):
   - `backend/ocr_evaluation/experiments/region_ocr/ab_benchmark.py`
   - `backend/scripts/compare_ocr.py`, `backend/scripts/evaluate_ocr_accuracy.py`

---

## 2. Persistence (`InvoiceDocument`, `InvoiceDocumentLine`, `OCRProcessingJob`)

Handled in `DocumentIntakeService.process_ocr_job` ([document_intake_service.py](file:///d:/CRM-V3/backend/app/services/document_intake_service.py#L286-L544)):
- **`OCRProcessingJob`** ([ocr_document.py](file:///d:/CRM-V3/backend/app/models/ocr_document.py#L256-L285)):
  - Created with `job_status="running"`, `ocr_engine=settings.OCR_ENGINE`, `started_at=now(utc)`.
  - `attempt_number` defaults to `1` and is **not currently incremented** on retry.
  - On completion: `job_status="completed"`, `execution_time_ms=elapsed_ms`, `completed_at=now(utc)`, `ocr_engine=(extracted.engine_used or settings.OCR_ENGINE)[:50]`.
  - On exception: `job_status="failed"`, `error_message=str(e)`, `execution_time_ms=elapsed_ms`, `completed_at=now(utc)`.
- **`InvoiceDocument`** ([ocr_document.py](file:///d:/CRM-V3/backend/app/models/ocr_document.py#L39-L197)):
  - Header fields: `order_number`, `extracted_invoice_number`, `supplier_id` (`"NAVIGEN_PHARM"`), `supplier_name` (`"Navigen Pharm"`), `seller_name`, `supply_date`, `extracted_invoice_date`, `employee_name`, `whatsapp`, `customer_name`, `buyer_name`, `previous_account_balance`, `current_account_balance`, `seller_tax_id`, `buyer_tax_id`, `currency`, `payment_terms`, `purchase_order_ref`.
  - Totals: `subtotal`, `discount_total`, `taxable_amount`, `tax_amount`, `additional_charges`, `total_amount`, `amount_paid`, `remaining_balance`.
  - Confidence & diagnostics: `overall_confidence`, `field_confidences`, `extra_fields` (JSONB), `raw_text`, `page_count`, `validation_errors` (JSONB list), `validation_warnings` (JSONB list).
- **`InvoiceDocumentLine`** ([ocr_document.py](file:///d:/CRM-V3/backend/app/models/ocr_document.py#L199-L254)):
  - Existing lines for `doc.id` are deleted and replaced with extracted lines: `line_number`, `description`, `product_name`, `product_code`, `batch_number`, `expiry_date`, `location`, `quantity`, `unit_of_measure`, `unit_price`, `discount`, `discount_percent`, `discount_value`, `discount_type`, `tax_rate`, `tax_amount`, `line_subtotal`, `line_total`, `line_confidence`, `extra_fields`.
  - `DocumentValidationService.validate_and_match(db, doc, lines_to_add)` ([document_validation_service.py](file:///d:/CRM-V3/backend/app/services/document_validation_service.py#L33-L241)) additionally populates `matched_product_id`, `match_confidence`, `distributor_id`, `hco_id`, `distributor_warehouse_id`, `employee_id`, and returns `(errors, warnings)` stored on `doc.validation_errors` / `doc.validation_warnings`.

---

## 3. Status Lifecycle

`InvoiceDocument.status` values:
- `uploaded`: Created with `auto_process=False`.
- `queued`: Created with `auto_process=True` or reset by `action="retry"`.
- `processing`: Set at start of `process_ocr_job`.
- `needs_review`: Currently hardcoded at [document_intake_service.py#L516](file:///d:/CRM-V3/backend/app/services/document_intake_service.py#L516) after extraction completes.
- `extracted`: Referenced in `approve` status guard (`["needs_review", "extracted"]`), though not currently assigned by `process_ocr_job`.
- `failed`: Set when `process_ocr_job` raises an exception, or by `recover_interrupted_jobs` on startup for stale `pending`/`running` jobs.
- `approved`: Set by `review_document(..., action="approve")`.
- `rejected`: Set by `review_document(..., action="reject")`.

---

## 4. Review Endpoint & Draft Invoice Creation Flow

- **Review** (`POST /api/v1/ocr/documents/{document_id}/review` -> `DocumentIntakeService.review_document`):
  - Permitted roles: `admin`, `business_unit_manager`, `first_line_manager`, `bum`, `flm`.
  - `approve`: Requires `doc.status in ["needs_review", "extracted"]`, `doc.total_amount is not None`, `not doc.validation_errors`, all lines have `quantity`, `unit_price`, `line_total`, and `doc.distributor_id` is set. Transitions to `approved`, writes `InvoiceDocumentReviewLog`.
  - `reject`: Requires non-empty `rejection_reason`. Transitions to `rejected`, writes `InvoiceDocumentReviewLog`.
  - `correct`: Calls `_apply_corrections` — updates header/lines, sets `is_manually_corrected=True` on modified/added lines, logs each field change to `InvoiceDocumentReviewLog`, and calls `DocumentValidationService.validate_and_match`. Currently does **not** re-run `apply_validation` or recompute `line_subtotal` / `overall_confidence` / `extra_fields["needs_review" | "totals_reconciled" | "totals_recipe"]`.
  - `retry`: Rejects `queued`/`processing` with `409 Conflict`, sets `status="queued"`, logs `retried`, and calls `process_ocr_job`. Currently does **not** bypass an OCR cache or increment `attempt_number`.
- **Create Draft Invoice** (`POST /api/v1/ocr/documents/{document_id}/create-draft-invoice` -> `DocumentIntakeService.create_draft_invoice_from_document` at [document_intake_service.py#L925-L1082](file:///d:/CRM-V3/backend/app/services/document_intake_service.py#L925-L1082)):
  - Requires `doc.status == "approved"`, `not doc.created_draft_invoice_id`, resolved `distributor_id`, and no duplicate active `Invoice` for `order_num`.
  - Creates `Invoice(status="draft")` and `InvoiceLine` rows, sets `doc.created_draft_invoice_id = draft_invoice.id`, logs `draft_invoice_created`.
  - Currently does **not** block when `totals_reconciled` is false or when lines lack `quantity`/`unit_price`/`matched_product_id` (silently defaults missing qty to `1.0000` and price to `0.0000` at lines 1042-1043).

---

## 5. Execution Model, Concurrency & Warmup

- **Async / Threadpool**:
  - Web `/upload` uses FastAPI `BackgroundTasks` (sync function -> Starlette threadpool).
  - `/review` is a sync FastAPI route (FastAPI threadpool).
  - Telegram `/telegram/webhook` is `async def` and calls `process_ocr_job` synchronously -> **blocks the async event loop**.
- **Concurrency**:
  - `OCREngine._run_easyocr` acquires `_EASYOCR_INFERENCE_LOCK` (`threading.Lock()`), serializing EasyOCR `readtext` calls.
  - There is currently **no bounded queue / semaphore** around `extract_document`, so concurrent requests can pile up in preprocessing/PDF rendering or block waiting on the lock.
- **Warmup**:
  - Called in [main.py#L48-L51](file:///d:/CRM-V3/backend/app/main.py#L48-L51) inside `lifespan` on a daemon thread:
    `if settings.APP_ENV != "test" and settings.OCR_ENGINE in ("local", "easyocr"): threading.Thread(target=OCREngine.warmup, name="ocr-warmup", daemon=True).start()`

---

## 6. OCR Settings (`backend/app/core/config.py`)

From [config.py#L77-L92](file:///d:/CRM-V3/backend/app/core/config.py#L77-L92):
- `OCR_ENGINE`: `Literal["local", "easyocr", "tesseract", "invoice_ocr", "hybrid", "paddle"] = "paddle"`
- `OCR_LANGUAGES`: `str = "ar,en"`
- `OCR_PDF_MAX_PAGES`: `int = 20`
- `OCR_PDF_DPI`: `int = 220`
- `OCR_TIMEOUT_SECONDS`: `int = 45`
- `OCR_PRODUCT_MATCH_THRESHOLD`: `float = 75.0`

---

## 7. Mismatches Between Prompt and Real Code

1. **Schema path**: Prompt refers to `app/schemas/ocr_invoice.py`; actual file is `backend/app/schemas/ocr_document.py`.
2. **Evaluation directory**: Prompt refers to `ocr_evaluation/`; actual directory is `backend/ocr_evaluation/`.
3. **Phase 3 benchmark script**: Prompt refers to `ocr_evaluation/phase3_ab_experiment.py`; actual file is `backend/ocr_evaluation/experiments/region_ocr/ab_benchmark.py`.
4. **Default `OCR_ENGINE`**: `config.py` sets `OCR_ENGINE = "paddle"` by default (falling back to EasyOCR if Paddle fails), whereas `main.py` only runs `OCREngine.warmup()` when `OCR_ENGINE in ("local", "easyocr")`.
5. **Validation overlap**: `DocumentValidationService.validate_and_match` currently emits line math and grand-total discrepancies as `validation_warnings` (not `validation_errors`), whereas `invoice_validator.py` treats arithmetic failures as `errors` and sets `extra_fields["needs_review"]` / `totals_reconciled` / `totals_recipe`.
