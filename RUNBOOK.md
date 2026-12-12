# OCR RUNBOOK (grows each phase)

## Which engine/worker is serving
- Effective engine: `OCR_ENGINE` (config default `paddle`; override in `backend/.env`).
- Paddle worker (single): `D:\CRM-V3\ocr-lab\experiments\paddle_candidate_01\.venv\Scripts\python.exe D:\CRM-V3\ocr-lab\phase-6-system-integration\paddle_worker.py --serve`
  Started lazily by `PaddleWorkerAdapter` (and by startup warmup). On Windows this appears as two OS processes (venv launcher -> base interpreter); that is ONE worker.
- Health check: `python -c "from app.services.invoice_ocr.paddle_worker_adapter import health_check; print(health_check())"` (run in `backend/`, backend venv). Returns `ok`, worker pid/versions, machine-wide `worker_count`.
- Every processed document records `extra_fields.engine_used / engine_version / fallback_reason / engine_worker_info / external_used`.
- Seeing `fallback_reason` set means the configured engine failed and EasyOCR produced the text; the document is forced to review. Check the WARNING `ENGINE_FALLBACK` in the API log.
- Extra workers (e.g. left by an evaluation script): list with
  `Get-CimInstance Win32_Process | ? { $_.CommandLine -match 'paddle_worker' } | select ProcessId,ParentProcessId`
  and stop only worker pairs whose parent is not the live API (`taskkill /PID <id> /T /F`).

## External AI
Off by default (`OCR_EXTERNAL_ENABLED=false`, `GEMINI_ENABLED=false`). Any call needs the flags AND per-request opt-in and logs `EXTERNAL_AI_CALL`.

## DEV set
`cd backend; .venv\Scripts\python -m ocr_evaluation.run_dev --engines paddle,local --label <name>` (cache bypassed; output in `ocr_evaluation/benchmark_results/dev_<name>.md|json`).
