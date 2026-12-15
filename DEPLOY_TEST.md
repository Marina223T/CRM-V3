# Navigen — Test Deployment Guide (Hugging Face Spaces + Neon + Vercel)

This guide covers deploying Navigen for **test/QA use only** on:
- **Database:** Neon PostgreSQL (free tier, no credit card)
- **Backend:** Hugging Face Spaces (Docker SDK, port `7860`, free tier, no credit card)
- **Frontend:** Vercel (Next.js, free tier)

---

## 1. Architecture & Same-Origin Cookie Proxy

- The backend enforces `HttpOnly` session cookies (`navigen_session`) and CSRF cookies (`navigen_csrf`).
- With `APP_ENV=production`, `config.py` sets `COOKIE_SECURE=True`, `CSRF_COOKIE_SECURE=True`, and `HSTS_ENABLED=True`.
- `uvicorn` runs with `--proxy-headers --forwarded-allow-ips="*"` so `X-Forwarded-Proto: https` and `X-Forwarded-For` are trusted behind Vercel and Hugging Face Spaces proxies.
- `vercel.json` proxies `/api/(.*)` to `https://<your-space-subdomain>.hf.space/api/$1` so the browser only talks to one origin (`https://<your-app>.vercel.app`), ensuring `Secure` + `SameSite=Lax` cookies work without third-party cookie blocking.
- Frontend API calls use `src/lib/api/base-url.ts`, which defaults to relative `/api/v1` when `NODE_ENV=production`.

---

## 2. Step-by-Step: Create Neon PostgreSQL Database

1. Sign up / sign in at [Neon](https://neon.tech/) (free tier, no credit card required).
2. Click **Create a project**:
   - Name: `navigen-test`
   - Postgres version: `16` (or latest)
   - Region: choose one close to you (e.g. EU Frankfurt)
3. In the Neon dashboard -> **Connection Details**:
   - Copy the **Pooled connection string** (contains `-pooler` and `?sslmode=require`), e.g.:
     `postgresql://neondb_owner:PASSWORD@ep-xxxx-pooler.eu-central-1.aws.neon.tech/neondb?sslmode=require`
   - Also copy the **Direct (non-pooled) connection string** (without `-pooler`), e.g.:
     `postgresql://neondb_owner:PASSWORD@ep-xxxx.eu-central-1.aws.neon.tech/neondb?sslmode=require`
   - *(Note: `config.py` automatically converts `postgres://` and `postgresql://` to `postgresql+psycopg://` while preserving `sslmode=require`. If you use a `-pooler` URL for `DATABASE_URL`, set `ALEMBIC_DATABASE_URL` to the **Direct** non-pooled URL so Alembic transactional DDL and advisory locks run directly against Postgres without PgBouncer pooling interference.)*

---

## 3. Step-by-Step: Create Hugging Face Space (Docker SDK)

1. Sign up / sign in at [Hugging Face](https://huggingface.co/).
2. Click **+ New** -> **Space**:
   - **Space name:** e.g. `navigen-test-api`
   - **License:** Private or MIT (note: free Spaces are **public** unless you have a Pro plan)
   - **Select the Space SDK:** **Docker** -> **Blank**
   - **Space hardware:** **CPU basic · 2 vCPU · 16 GB · Free**
3. Click **Create Space**. Note your Space URL:
   - Hub repo: `https://huggingface.co/spaces/<YOUR_HF_USERNAME>/<YOUR_SPACE_NAME>`
   - Public app subdomain: `https://<YOUR_HF_USERNAME>-<YOUR_SPACE_NAME>.hf.space`
4. Open Space **Settings** -> **Variables and secrets**, and add the following **Secrets** (never commit these values to git!):

| Name | Kind | Example / Placeholder |
| :--- | :--- | :--- |
| `DATABASE_URL` | Secret | `postgresql://USER:PASSWORD@ep-xxxx-pooler.region.aws.neon.tech/neondb?sslmode=require` |
| `ALEMBIC_DATABASE_URL` | Secret *(optional, recommended with Neon pooler)* | `postgresql://USER:PASSWORD@ep-xxxx.region.aws.neon.tech/neondb?sslmode=require` |
| `APP_ENV` | Variable | `production` |
| `SECRET_KEY` | Secret | Random string >= 32 characters (e.g. from `openssl rand -hex 32`) |
| `BOOTSTRAP_SECRET` | Secret | Different random string >= 32 characters |
| `FRONTEND_URL` | Variable | `https://REPLACE_WITH_YOUR_VERCEL_APP.vercel.app` |
| `CORS_ORIGINS` | Variable | `["https://REPLACE_WITH_YOUR_VERCEL_APP.vercel.app"]` |
| `OCR_ENABLED` | Variable | `false` |
| `EMAIL_REQUIRED` | Variable | `false` |
| `EMAIL_PROVIDER` | Variable | `smtp` |
| `EMAIL_FROM` | Variable | `noreply@navigenpharma.net` |
| `SMTP_HOST` | Variable | `smtp.gmail.com` *(or leave empty while `EMAIL_REQUIRED=false`)* |
| `SMTP_PORT` | Variable | `587` |
| `SMTP_USER` | Variable | `your-smtp-user@example.com` *(or empty)* |
| `SMTP_PASSWORD` | Secret | `REPLACE_WITH_APP_PASSWORD` *(or empty)* |
| `SMTP_TLS` | Variable | `true` |
| `ADMIN_BOOTSTRAP_PASSWORD` | Secret | Strong temporary password for `marinatarek560@gmail.com` |

---

## 4. Push ONLY `backend/` to the Hugging Face Space (Windows PowerShell)

Hugging Face Spaces expects `Dockerfile` and `README.md` (with `sdk: docker` and `app_port: 7860`) at the **root** of the Space repository. Because this monorepo keeps the backend in `backend/`, push only the `backend/` subtree using PowerShell:

1. Create a Hugging Face **Access Token** with **Write** permission at `https://huggingface.co/settings/tokens`.
2. From `D:\CRM-V3` in PowerShell, add the Space remote (once):
   ```powershell
   git remote add hf-space https://huggingface.co/spaces/<YOUR_HF_USERNAME>/<YOUR_SPACE_NAME>
   ```
3. Push only the `backend/` folder to the Space's `main` branch:
   ```powershell
   git subtree push --prefix backend hf-space main
   ```
   *(When Git prompts for username/password, enter your Hugging Face username and paste the Write Access Token as the password. If `hf-space` already has an initial commit from Hugging Face, use:)*
   ```powershell
   git subtree split --prefix=backend -b hf-backend
   git push --force hf-space hf-backend:main
   git branch -D hf-backend
   ```
4. Watch the **Logs** tab on your Hugging Face Space until it shows `Application startup complete` on port `7860` and `Running`.
5. Test `https://<YOUR_SPACE_SUBDOMAIN>.hf.space/health` in your browser -> should return `{"status":"ok"}`.

---

## 5. Step-by-Step: Deploy Frontend on Vercel

1. Edit `vercel.json` in the repo root and replace `REPLACE_WITH_YOUR_SPACE_SUBDOMAIN` with your actual Hugging Face Space subdomain:
   ```json
   {
     "$schema": "https://openapi.vercel.sh/vercel.json",
     "rewrites": [
       {
         "source": "/api/(.*)",
         "destination": "https://<YOUR_SPACE_SUBDOMAIN>.hf.space/api/$1"
       }
     ]
   }
   ```
2. Commit and push `vercel.json` to GitHub (`main`).
3. Sign in to [Vercel](https://vercel.com/) -> **Add New...** -> **Project** -> Import `Marina223T/CRM-V3` (`main` branch).
4. Framework Preset: **Next.js** (auto-detected). Root Directory: `.`.
5. Optional Environment Variable: `NEXT_PUBLIC_API_URL` = `/api/v1` (already default in `NODE_ENV=production`).
6. Click **Deploy** and copy your Vercel URL (e.g. `https://crm-v3-test.vercel.app`).
7. Go back to Hugging Face Space **Settings** -> **Variables and secrets**, and update `FRONTEND_URL` and `CORS_ORIGINS` with your exact Vercel URL (`https://crm-v3-test.vercel.app` and `["https://crm-v3-test.vercel.app"]`). The Space will restart automatically.

---

## 6. First Login & Smoke-Test Checklist

1. Open `https://<your-vercel-app>.vercel.app`.
2. Sign in with:
   - **Email:** `marinatarek560@gmail.com`
   - **Password:** the `ADMIN_BOOTSTRAP_PASSWORD` you set in Space Secrets.
3. Verify the smoke-test checklist:
   - [ ] **Login as `marina`** succeeds and lands on **Dashboard** with `0` KPIs and no errors.
   - [ ] **Create Territory** (Admin -> Territories) and confirm it appears in the list.
   - [ ] **Create Product** (Stock or Admin -> Products & Batches) and confirm it appears immediately without reload.
   - [ ] **Create HCP** (Clients -> Add doctor) and confirm it appears in the list.
   - [ ] **Create Visit Plan** (Visit Plan -> New Visit Plan -> Submit) and confirm it appears immediately with status **Pending**.
   - [ ] **Create Budget** (Budgets -> New Budget) and confirm it appears immediately.
   - [ ] **Dashboard** reloads cleanly and reflects live counts without `NaN` or console errors.

---

## 7. Known Free-Tier Limitations

- **Space sleeps:** Free Hugging Face Spaces sleep after ~48 hours of inactivity; the first request after sleep triggers a container wake-up (~15–45s).
- **Public Space visibility:** Free Spaces are publicly readable (`backend/` code, `README.md`, and runtime logs are visible; **Secrets** are hidden, so never print env vars or passwords in logs).
- **Ephemeral disk:** Files written under `/app/uploads/` are lost whenever the Space restarts or rebuilds.
- **Neon cold start & limits:** Neon free tier scales compute to zero after 5 minutes of inactivity (`start.sh` retries `alembic upgrade head` up to 5 times, and SQLAlchemy uses `pool_pre_ping=True` + `pool_recycle=300`).
- **OCR disabled:** With `OCR_ENABLED=false` (and `requirements-ocr.txt` excluded), OCR upload/reprocessing endpoints return HTTP `503: OCR is disabled in this environment`.
