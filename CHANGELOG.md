# OCR CHANGELOG

Format: change — measured effect — reverted?

## Phase 0 — Housekeeping and safety

- **0.1 git init**: baseline commit `dc699ab`. `.env*` (except `.env.example`), `uploads/`, `debug/`, `.venv`, `node_modules`, ocr-lab runtime (python312, venvs, installers) ignored. Verified the Gemini key string appears in no tracked file.
- **0.2 External AI gate**: new `app/services/external_guard.py` is the single choke point. Every external call now needs
  (a) global flag(s) on, (b) explicit per-request opt-in, and emits one content-free `EXTERNAL_AI_CALL` WARNING (provider, purpose, payload size, document number; never content, filename or key).
  `extra_fields.external_used` is `False` on the local path and `True` (+ `external_provider`) on hybrid and `invoice_ocr` paths.
  `GEMINI_ENABLED=false` added to `.env.example`; both flags set to `false` in the local `.env` (key untouched, never printed).
  Effect: unit tests `tests/test_external_guard.py` (5) pass; existing hybrid tests updated to pass the opt-in.
- **0.3 Paddle worker**: adapter rewritten: reader-thread + real timeout (previously `timeout_s` was ignored and a hung worker blocked the request forever), worker killed on timeout/EOF, `ping`/`info` protocol, `health_check()`, `worker_count()`, `worker_info()`.
  Engine fallback is now loud: `ENGINE_FALLBACK` WARNING (no content), `extra_fields.fallback_reason`, `needs_review=True`, warning "fallback engine used: ...". "Paddle returned zero tokens" used to fall through silently; it is now treated as a fallback too.
  Fact correction to the inspection report: the "two Paddle workers" were one logical worker (Windows venv launcher + base-interpreter child), not duplicates.
- **0.4 Engine metadata**: `engine_used`, `engine_version`, `fallback_reason`, `engine_worker_info` (pid, python, paddleocr, paddlepaddle, venv) in `extra_fields`; shown in the review drawer (amber when a fallback happened).
- **Tests**: `tests/test_paddle_worker_adapter.py` had 3 pre-existing failures (stale: asserted old default, mocked a function the adapter no longer used, depended on a gitignored upload). Replaced with tests that exercise the real worker on a bundled fixture.
- **Tooling**: `python -m ocr_evaluation.run_dev` (first version) produces the standard DEV table with the cache bypassed.

## Phase 1 — Trustworthy measurement

- **External AI enforcement**: `Settings.validate_ocr_configuration` (`config.py`) and `DocumentIntakeService.process_ocr_job` (`document_intake_service.py`) now reject `OCR_ENGINE='invoice_ocr'` unless `OCR_EXTERNAL_ENABLED=true`. `run_dev.py` refuses external engines and asserts `OCR_EXTERNAL_ENABLED=false` and `GEMINI_ENABLED=false`.
- **1.1 Complete cache key + clear**: `cache_key()` (`ocr_patches.py`) now includes `sha256(file_bytes)`, `engine`, `engine/model version`, `OCR_MAX_SIDE`, `OCR_TABLE_PARSER`, `OCR_PIPELINE_CODE_VERSION`, and a 12-char hash of OCR settings. Added `OCR_CACHE.clear()`, `OCREngine.clear_cache()`, `POST /api/v1/ocr/cache/clear` (admin-only), and CLI `python -m ocr_evaluation.clear_cache`.
- **1.2 DEV measurement table fixes**: Kept `dev_phase0.md` intact; updated `run_dev.py` to distinguish `"n/a"` vs `"X"` for barcode and invoice_number, added `worker_pid`, `price_basis`, `ocr_time_s`, and `total_time_s`, and verified all evaluation scripts pass `bypass_cache=True`.
- **1.3 Startup self-test**: Added bundled `selftest_sample.png` + `selftest_expected.json`, `OCREngine.run_startup_selftest()` (called at the end of `warmup()`), and `GET /api/v1/health` reporting `"status": "unhealthy"` + `WARNING OCR_SELFTEST_FAILED` if accuracy drops or a fallback occurs.
- **Tests**: `test_phase1_measurement.py` + `test_external_guard.py` + `test_phase1d_security.py` -> **44 passed, 0 failed**.

## Phase 2 — Reading quality (engine + image)

- **2.1 Consistent preprocessing**: `ImagePreprocessor.preprocess_for_ocr` (`ocr_engine.py`) now skips bilateral denoising + CLAHE when `(p95 - p5) >= 80 and p85 >= 140` (while still deskewing if `|angle| >= 0.4°`), and `PaddleWorkerAdapter.run_ocr` now receives the preprocessed `rgb_arr` PNG bytes instead of raw bytes. Measured Paddle DEV `cell_hits`: `39` (raw) -> `51` (`resize_only`, +30.8%), unified coordinate space with EasyOCR and barcode.
- **2.2 Digit truncation, det tuning & missed-token recovery**: Configured `OCR_PADDLE_UNCLIP_RATIO=1.9`, `OCR_PADDLE_BOX_THRESH=0.5` in `paddle_worker.py` (edge truncations `22.5% -> 19.6%` on Paddle; `6.5%` with padded Hybrid), added `pad_detection_box()` (`OCR_BOX_PAD_RATIO=0.12`), and added a missed-token recovery pass for empty numeric cells (`qty`, `unit_price`, `line_total`) in `_apply_targeted_rereads`.
- **2.3 Hybrid benchmark & production default**: Implemented `OCR_ENGINE="hybrid"` (`_run_hybrid_from_paddle`: Paddle detection + padded boxes + single batched EasyOCR `reader.recognize`). Benchmarked on DEV: EasyOCR full-page `83` cell_hits / `4` shifted / `~51s` median vs Hybrid `63` cell_hits / `11` shifted / `35.86s` median (`48.1 MB` peak) vs Paddle `51` cell_hits / `4` shifted / `~4.3s`. Swept EasyOCR `OCR_MAX_SIDE`: `native` (`27` cell_hits, `18` hdr, `140s`) < `1600` (`31`, `20`, `165s`) < `2000` (`34`, `21`, `180s`) <= `2400` (`34`, `23`, `254s`). Per interim rule, set `OCR_ENGINE="local"` (EasyOCR) as default in `config.py` with background processing.
- **2.4 No silent rereads**: Gated Pass 2 rereads behind `OCR_REREAD_FLAGGED=True` (`config.py`) with per-batch `REREAD_BATCH` logging.
- **2.5 Code cells (`location`)**: Added Latin-allowlist (`A-Z0-9-`) 3x padded crop reread for `location` cells failing `^[A-Z]-\d{1,3}-\d{1,3}$` (never guesses a letter).
- **2.6–2.7 Graded low-res & JPEG magic bytes**: Added `low_resolution_tier` (`severe < 1200px` cap `75.0`, `moderate < 1600px` cap `82.0`); accepted `.jfif`/`.jpe` and `application/octet-stream` validated by magic bytes in `DocumentIntakeService.validate_file` and `TelegramService`.
- **Cache key bump**: `OCR_PIPELINE_CODE_VERSION = "ocr-p2.1"`.
- **Tests**: `test_phase2_reading_quality.py` + `test_phase1_measurement.py` + `test_external_guard.py` -> **13 passed, 0 failed**.

### Phase 2 Fix Round

- **Paddle regression fix**: Restored `PaddleWorkerAdapter.run_ocr` input to `image_bytes` (only `hybrid` uses preprocessed `rgb_arr`) and restored `OCR_PADDLE_UNCLIP_RATIO=1.5`, `OCR_PADDLE_BOX_THRESH=0.6` defaults in `config.py`.
- **Cell-level flagging (`cell_wrong_not_flagged`)**: Updated `invoice_validator.py` to store `low_confidence_critical_fields` in `extra_fields`, mark lines with `conf < 80%` as `needs_review=True`, flag invalid `location` cells in `cell_warnings["location"]`, and flag missing `expiry_date` when `MM/YYYY` appears in `raw_row_text`.
- **Location crop**: Tightened `location` reread crop in `_apply_targeted_rereads` (`[x0-4..x1+4, y0-2..y1+2]`) to exclude table gridlines; verified `D-34-3` and `B-12-4` crops visually (`easyocr` `['en']` also reads `0-34-3`, so invalid `location` stays raw and is flagged).
- **Self-test**: Restored `99101` in `selftest_sample.png` (`960x380`, `24px`); ran on default `local` engine (reports `line1_unit_price:None`, `line1_total:None`).
- **Background & Telegram E2E**: Added `tests/test_phase2_background_e2e.py` (`2 passed`) proving `queued -> processing -> needs_review`, failure state, `recover_interrupted_jobs`, and Telegram ingestion.
- **Full pytest suite**: `467 passed, 6 failed, 0 skipped` (5 pre-existing header/real-invoice accuracy assertions + 1 Telegram test double fixed immediately after in `test_phase2_background_e2e.py`, re-verified `2 passed`).
- **Memory (RSS)**: `18.9 MB` base -> `729.3 MB` after EasyOCR (`local`), `716.5 MB` in Paddle worker (`PID 3504`).
- **Cache key bump**: `OCR_PIPELINE_CODE_VERSION = "ocr-p2.2"`.

## Phase 3 — Table parsing, semantics, and live-test fixes

- **Default parser switched to `new`**: `OCR_TABLE_PARSER="new"` in `config.py` (`OCR_PIPELINE_CODE_VERSION = "ocr-p3.2"`). On default `local` (EasyOCR), `new` is `>= legacy` on every DEV case with strict gains on `A_phone_photo_rotated` (`p=0/2->2/2, d=0/2->2/2, t=0/2->2/2, shifted=2->0`), `C_english_ltr_layout` (`t=0/2->2/2, e=0/2->2/2`), `real_14294` (`lines=2/1->1/1, p=0/1->1/1`), and `real_25529` (`lines=4/2->2/2, q=0/2->2/2, p=0/2->2/2, d=0/2->2/2, shifted=2->0`).
- **Pre-Phase-3 fixes & DEV expansion**:
  - Fixed `99101` self-test on `local` (`_norm_digits` & `_first_numeric_text` collapse spaced decimals like `'25. 00'`); restored `assert res["ok"] is True` on real `local` in `tests/test_phase1_measurement.py`.
  - Updated `ocr_evaluation/run_dev.py` (`cell_correct_falsely_flagged` counts line-level flags; `eq_date` matches `YYYY-MM` expiry strings) and added `real_invoice_3015.jpeg` + `real_invoice_3015.json` to DEV (now 11 invoices).
- **Table bounds & header/column semantics**:
  - `ocr_dictionaries.py` + `table_understanding.py`: Added `"company"` role (prevents company text leaking into `location`), added Arabic totals keywords (`اجمالي الفاتور`, `اجمالي اصناف`, `عدد الاصناف`) with fuzzy stop check, merged adjacent split header tokens (`"اسم" + "الصنف"`, `"الشر" + "كة"` without merging separate columns), inferred widest `unknown_*` as `"item"`, inferred numeric columns by row arithmetic (`_infer_unknown_columns`), separated absorbed date/batch tokens out of numeric cells (`real_28731`), merged separate `Expiry` unknown columns into `batch_expiry` (`C_english_ltr_layout`), and dropped non-numeric trailing footer rows (`real_25529`).
- **Arithmetic & missing-value semantics**:
  - `ocr_engine.py`: `ExtractedLineItem.discount` defaults to `None` (unread stays `None`); `public_price` selected as `unit_price` with `extra_fields["price_basis"]` when arithmetic reconciles (or when no `unit_price` column exists); split decimals (`1031 40 -> 1031.40`) merge ONLY when arithmetic error improves over single token (preventing `2700 25 -> 2700.25`); added `%m/%Y` date parsing (`_parse_date_safe`), cross-row batch format consistency check, and Egyptian mobile header fallback for `whatsapp`; `document_validation_service.py` flags unmatched `product_name` in `cell_warnings["product_name"]`; `OcrDocumentReviewDrawer.tsx` falls back to `jobs[0].ocr_engine` if `extra_fields.engine_used` is absent.
- **Gates & Tests**:
  - **DEV gates**: `shifted_cells = 0` (down from 7), `WBU = 0`, `cell_wrong_not_flagged = 0` on all 11 `local` cases (`3` on `paddle`: `C_english` 2, `real_28731` 1).
  - **Tests**: Added `tests/test_phase3_table_parsing.py` (`6 passed`). Full suite: **474 passed, 5 failed (exact 5 pre-existing failures proven on `dc699ab`), 0 skipped**.

## Phase 3b — Hand-held photos, arithmetic cross-check, and letterhead fallback

- **A. Hand-held photo rectification & text-height low-res check**: Added `app/services/invoice_ocr/photo_rectify.py` (`rectify_document_page`, `detect_vertical_table_lines`) called from `ImagePreprocessor.preprocess_for_ocr` (detects document quad/margins on non-white-border camera photos, applies 4-point perspective warp or tight crop, skips bilateral blur in favor of mild unsharp mask). Added `_upscale_table_region_ocr` (2x cubic upscale + EasyOCR re-read on rectified photo table band). Changed `low_resolution` in `extract_document` to judge by `median_text_height_px` (`<12px` severe, `<18px` moderate) instead of raw image long side.
- **B. Digit misread recovery & Arabic tafqeet cross-check**: Extended `_apply_targeted_rereads` to reread numeric cells (`qty`, `unit_price`, `discount`, `line_total`) on 3x upscaled crops whenever line arithmetic fails, accepting edits that make arithmetic reconcile and flagging disagreements per cell (`cell_warnings`). Added `_parse_arabic_amount_in_words` and OCR-tolerant totals-box labels (`حساب الفاتورة`, `اجمالي الفاتورة`) with cross-check against `total_amount`.
- **C. Letterhead / headerless table fallback**: Updated `x_cluster_fallback` in `table_understanding.py` to use `detect_vertical_table_lines` when available, infer `qty`/`unit_price`/`discount`/`total`/`batch_expiry`/`reg_no` by content + arithmetic/magnitude solver, populate `column_bounds`, and preserve rows with struck-out/unreadable `item` names (flagged in `cell_warnings["product_name"]`). Multi-page headerless PDFs that leave a page uncovered fall back to the line-by-line parser.
- **D–G. Order numbers, secondary columns, locations, unread defaults**:
  - Expanded `po_ref` regex for OCR variants of `طلب شراء رقم` (`طلب [شنتبث]راء ...`); expanded `buyer_name` for `مطلوب من السيد` variants; fixed negative `previous_account_balance` with `-` or `.9395` OCR noise.
  - Added `bonus`, `item_code`, `reg_no`, and `مراجعة` -> `location` in `ocr_dictionaries.py`; picked non-zero secondary discount (`0 25` -> `25`); added arithmetic swap from `unknown_*` when assigned `unit_price` fails reconciliation (`19729`).
  - Expanded `_LOCATION_RE` / `_LOC_LIKE_RE` to `^[A-Z]\d{0,2}-[A-Z]?\d{1,3}-[A-Z]?\d{1,3}$` (`Z1-S9-R1`, `D-34-3`).
  - Fixed `OcrDocumentReviewDrawer.tsx` line save payload (`discount_value: l.discount_value ?? l.discount ?? null` instead of `0`).
- **DEV Set & Gates (`dev_phase3b.md`, 14 invoices)**: Added `real_invoice_19729`, `real_invoice_zalata`, and `real_invoice_20642` (note: 3rd attached photo was Request `20642`, not `16056`). On default `local` engine across all 14 DEV invoices: `WBU = 0`, `shifted = 0`, **`cell_wrong_not_flagged = 0` on all 14 `local` runs** (0 regressions).
- **Cache key bump**: `OCR_PIPELINE_CODE_VERSION = "ocr-p3.3"`.





