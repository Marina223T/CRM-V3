# Deployment & Rollback Runbook

## 1. Architecture & Worker Communication

- **API (`backend/`)**: FastAPI + Uvicorn (Python 3.13) serving `/api/v1/*`.
- **Web (`src/`)**: Next.js App Router frontend (`npm run build && npm run start`).
- **OCR Worker (`paddle_worker_adapter.py` -> `paddle_worker.py --serve`)**:
  - `PaddleWorkerAdapter` spawns a **persistent child subprocess** (`<PADDLE_PYTHON> <PADDLE_WORKER> --serve`) and communicates over **stdin/stdout JSON lines** (`{"cmd":"ping"}`, `{"cmd":"info"}`, `{"image_path","lang"}`) guarded by a single-worker thread lock (`_WORKER_LOCK`) and a sanitized environment (no DB credentials or secrets passed to the worker).
  - **Hardware & Timing**: `paddle_worker.py` instantiates `PaddleOCR(lang="ar"|"en", use_angle_cls=True)` with default CPU inference (no CUDA/GPU required). On CPU, model warmup takes ~5–15s on first start; a typical single-page invoice takes **~2–5s** on CPU (well within `OCR_TIMEOUT_SECONDS=45`).
  - **Recommended Resource Sizing**:
    - API + Co-located OCR Worker host: **4 vCPU, 8 GB RAM** (PaddleOCR Arabic + English models + PaddlePaddle hold ~1.5–2.5 GB RSS; PostgreSQL on a separate managed/dedicated host).
    - Web host (or co-located behind reverse proxy): **2 vCPU, 2 GB RAM**.

## 2. Deployment Topology & Worker Placement Decision

```
Internet (HTTPS :443)
   │
   ▼
[Reverse Proxy: Nginx / Caddy]
   ├── /*          ──▶ [Web: Next.js :3000]
   └── /api/*      ──▶ [API: FastAPI/Uvicorn :8000]
                          ├── stdin/stdout JSON-lines ──▶ [PaddleOCR Subprocess (Python 3.12)]
                          └── TCP :5432               ──▶ [PostgreSQL 16 (navigen_db)]
```

**Recommendation: Co-locate the OCR worker on the API host (1 Uvicorn worker + 1 persistent Paddle subprocess), not on a separate host.**
- **Tradeoff**:
  - *Co-located subprocess (Recommended now)*: `paddle_worker_adapter.py` already speaks local stdin/stdout JSON lines with zero queue/broker overhead, sub-millisecond IPC, and serialized single-worker locking (`_WORKER_LOCK`). Splitting to a separate host requires introducing Redis/Celery/HTTP worker transport and shared file storage for uploaded images.
  - *Separate worker host (Future scale)*: Only warranted if concurrent invoice uploads exceed ~10–15 invoices/minute or API request latency is impacted by CPU contention during OCR bursts.

## 3. Clean Deployment Procedure

> **Important**: Alembic migrations NEVER run automatically inside `app/main.py` on application boot. Migrations are always an explicit deploy step before starting the new API release.

1. **Pull code & verify configuration**:
   - Copy `backend/.env.production.example` to `backend/.env` (or inject via secrets manager) with `APP_ENV=production`, `EMAIL_REQUIRED=true`, and non-localhost `FRONTEND_URL` / `CORS_ORIGINS`.
   - Record current release commit SHA and Alembic revision (`alembic current`) before making changes.
2. **Take a pre-deploy database backup**:
   ```powershell
   pg_dump --format=custom --file="pre_deploy_backup.dump" "$env:DATABASE_URL"
   ```
3. **Install backend dependencies & run Alembic migrations explicitly**:
   ```powershell
   cd backend
   pip install -r requirements.txt
   alembic upgrade head
   ```
4. **Build frontend**:
   ```powershell
   cd ..
   pnpm install --frozen-lockfile
   pnpm build
   ```
5. **Start services & verify separate health checks**:
   - Start API (`uvicorn app.main:app --host 0.0.0.0 --port 8000`) and Web (`pnpm start -p 3000`) behind the reverse proxy.
   - Verify API + DB + Email health:
     ```powershell
     curl.exe -fsS http://127.0.0.1:8000/api/v1/health
     curl.exe -fsS http://127.0.0.1:8000/api/v1/health/email
     ```
   - Verify OCR worker health separately:
     ```powershell
     curl.exe -fsS http://127.0.0.1:8000/api/v1/health/worker
     ```

## 4. Rollback Procedures

### A. Rollback a Code Deploy (No destructive schema change)
1. Stop the new API and Web processes.
2. Check out the previous known-good release tag/commit (`git checkout <previous-sha>`).
3. Re-install locked dependencies if `requirements.txt` or `package.json` changed.
4. Start the previous API and Web processes and verify `/api/v1/health` and `/api/v1/health/worker` return `200 OK` / `"ok": true`.

### B. Rollback an Alembic Migration
1. **Stop the API process first** so no running code queries columns/tables being reverted.
2. Check current vs target revision:
   ```powershell
   cd backend
   alembic current
   alembic history -r -5:head
   ```
3. Downgrade cleanly by one revision (or to the pre-deploy revision recorded in Step 1):
   ```powershell
   alembic downgrade -1
   # or: alembic downgrade <pre_deploy_revision>
   ```
4. If the migration altered data destructively or downgrade fails, restore from the pre-deploy `pg_dump` backup taken in Step 2 using `backend/scripts/backup_restore_drill.ps1` / `pg_restore --clean --if-exists`.
5. Roll back the application code to `<previous-sha>` and restart services.
