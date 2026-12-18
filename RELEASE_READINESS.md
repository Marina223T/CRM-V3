# Navigen CRM — Release Readiness Report

**Date:** 2026-12-17  
**Project Root:** `D:\CRM-V3`  
**Target Architecture:** Vercel (Next.js) → HTTPS API → Contabo VPS (FastAPI + Local PostgreSQL + Persistent Storage)  
**Database Head:** `w2f3a4b5c6d7`  

---

## Final Release Classification

> **APPROVED FOR STAGING** *(Conditional on provisioning Contabo VPS, Vercel project, and domain/TLS)*  
> **NOT YET APPROVED FOR PRODUCTION** *(Requires staging deployment, staging smoke tests, isolated backup/restore drill on staging, and explicit production approval)*

---

## Production Readiness Audit Summary

| Area | Status | Evidence & File Paths | Notes / Action Required |
|---|---|---|---|
| **Frontend Build & TypeScript** | **PASS** | `npx tsc --noEmit` (0), `pnpm run lint` (0 regressions), `pnpm test` (29/29), `pnpm run build` | Verified cleanly after config updates. |
| **Vercel Routing & API URL** | **PASS (Fixed)** | `src/lib/api/base-url.ts`, `vercel.json`, `next.config.mjs` | **Fixed P0:** Removed placeholder HuggingFace URL from `vercel.json`; added `BACKEND_ORIGIN` rewrite support in `next.config.mjs` so `/api/:path*` proxies cleanly with same-origin cookies (`NEXT_PUBLIC_API_URL=/api/v1`). |
| **Backend Production Config** | **PASS** | `backend/app/core/config.py`, `backend/app/main.py`, `backend/start.sh` | Enforces `SECRET_KEY >= 32`, `BOOTSTRAP_SECRET >= 32`, non-localhost `FRONTEND_URL`, `COOKIE_SECURE=True`, `CSRF_COOKIE_SECURE=True`, `HSTS_ENABLED=True`, and disables `/docs`, `/redoc`, `/openapi.json` in `production`. |
| **Docker Healthcheck** | **PASS (Fixed)** | `backend/Dockerfile`, `backend/app/api/v1/health.py` | **Fixed P1:** Updated `HEALTHCHECK` from `/health` (404) to `/api/v1/health` (200). |
| **Auth, CSRF & RBAC** | **PASS** | `backend/app/core/middleware.py`, `backend/app/core/security.py`, `backend/scripts/bootstrap_admin.py` | Argon2id hashing, HttpOnly session cookie, double-submit CSRF, rate limiting, no hardcoded Admin password (`ADMIN_BOOTSTRAP_PASSWORD` env var). |
| **PostgreSQL Readiness** | **PASS** | `backend/app/db/session.py`, Alembic head `w2f3a4b5c6d7` | `pool_pre_ping=True`, `pool_recycle=300`, `connect_timeout=15`. Must bind PostgreSQL to `127.0.0.1:5432` only on VPS with dedicated least-privilege `navigen_app` user. |
| **Persistent File Storage** | **PASS (Config Ready)** | `backend/app/services/document_intake_service.py`, `deploy/vps/docker-compose.prod.yml` | Uploads stored in `backend/uploads/invoices/<YYYY-MM-DD>/` outside public web root, served only via authenticated `/api/v1/ocr/documents/{id}/file`. VPS bind mount `/var/lib/navigen/uploads:/app/uploads` configured. |
| **SMTP / Email** | **BLOCKED (Optional/Config)** | `backend/app/core/config.py` (`EMAIL_REQUIRED`, `SMTP_*`) | `EMAIL_REQUIRED=false` by default. Production SMTP credentials must be supplied if email verification/password reset emails are required at launch. |
| **VPS & Domain Provisioning** | **BLOCKED (Awaiting Hosting)** | `deploy/vps/docker-compose.prod.yml`, `deploy/vps/Caddyfile`, `.env.production.example` | Contabo VPS, domain/DNS, and Vercel project must be provisioned/authorized before staging deployment. |
| **Deferred / Removed Integrations** | **OCR DEFERRED / TELEGRAM REMOVED** | `OCR_ENABLED=false`, `OCR_EXTERNAL_ENABLED=false`, `GEMINI_ENABLED=false` | OCR Engine remains deferred; Telegram Bot integration and routes have been completely removed. |

---

## Remaining Open Risks / Limitations (P1 / P2)
1. **[P1 — FIXED IN CODE]** `CORS_ORIGINS` in `backend/app/core/config.py` (lines 186-196) now automatically locks down `DEFAULT_DEV_CORS_ORIGINS` to `[FRONTEND_URL]` when `APP_ENV="production"`, and rejects any explicit `localhost` / `127.0.0.1` origin with `ValueError`.
2. **[P1 — FIXED IN CODE]** `deploy/vps/docker-compose.prod.yml` + `backend/start.sh` now pass `HOST=127.0.0.1` so FastAPI binds strictly to `127.0.0.1:8000` behind Caddy.
3. **[P1 — Infrastructure Gate]** Contabo VPS, Vercel project, domain/DNS, TLS, staging smoke tests (`STAGING_SMOKE_TESTS.md`), and an isolated staging backup/restore drill (`BACKUP_AND_RECOVERY.md`) must be completed before production approval.
4. **[P2 — FIXED IN CODE]** Removed `typescript: { ignoreBuildErrors: true }` from `next.config.mjs` (`npx tsc --noEmit` passes with `0` errors).
5. **[P2 — Rate Limiter Scaling]** With `RATE_LIMIT_STORAGE=memory`, run 1 Uvicorn worker (`backend/start.sh` default). Switch to `redis` if scaling to multiple workers.
6. **[P2 — Multi-Role Browser Coverage & SMTP]** `navigen_db` has only 1 active `admin` user (`marina`); multi-role RBAC is verified via `navigen_test_db` suites. `EMAIL_REQUIRED=false` until production SMTP credentials are configured.
