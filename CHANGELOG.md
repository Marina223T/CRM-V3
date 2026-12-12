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

