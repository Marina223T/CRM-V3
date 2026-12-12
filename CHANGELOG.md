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
