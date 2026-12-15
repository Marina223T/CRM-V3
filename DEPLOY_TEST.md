# Navigen — Test Deployment Guide (Render + Vercel)

This guide covers deploying Navigen for **test/QA use only** on **Render** (FastAPI backend + PostgreSQL) and **Vercel** (Next.js frontend).

---

## 1. Architecture & Same-Origin Cookie Proxy

- The backend enforces `HttpOnly` session cookies (`navigen_session`) and CSRF cookies (`navigen_csrf`).
- In production (`APP_ENV=production`), `config.py` automatically sets `COOKIE_SECURE=True`, `CSRF_COOKIE_SECURE=True`, and `HSTS_ENABLED=True`.
- `vercel.json` proxies `/api/(.*)` to your Render backend URL so the browser only talks to one origin (`https://<your-app>.vercel.app`), ensuring session and CSRF cookies work seamlessly without third-party cookie blocking.
- Frontend API requests use `src/lib/api/base-url.ts`, which defaults to relative `/api/v1` when `NODE_ENV=production`. No `VITE_*` variables are used (this frontend is Next.js; optional `NEXT_PUBLIC_API_URL=/api/v1` can be set explicitly).

---

## 2. Step-by-Step: Deploy Backend & Database on Render (Blueprint)

1. Sign in to [Render](https://dashboard.render.com/) and click **New +** -> **Blueprint**.
2. Connect your GitHub repository (`Marina223T/CRM-V3`) and select branch `main`.
3. Render will detect `render.yaml` in the repository root, which provisions:
   - **PostgreSQL (`navigen-test-db`)**: Frankfurt region, Free plan, database `navigen_test`.
   - **Web Service (`navigen-test-api`)**: Docker runtime (`backend/Dockerfile`), Frankfurt region, Free plan, health check `/health`.
4. When Render prompts for `sync: false` environment variables, fill in:
   - `ADMIN_BOOTSTRAP_PASSWORD`: Choose a strong temporary password for `marinatarek560@gmail.com` (minimum 8 characters with letters + numbers/symbols).
   - `SMTP_PASSWORD`: Leave blank if `EMAIL_REQUIRED=false`, or paste your SMTP/App Password if testing email delivery.
5. Click **Apply** and wait for the database + Docker build + deploy to complete.
   - `backend/start.sh` automatically runs `alembic upgrade head`, runs `scripts/bootstrap_admin.py` (creating `marinatarek560@gmail.com` if not present), and starts `uvicorn` with `--proxy-headers --forwarded-allow-ips="*"`.
6. Copy your Render service URL (for example: `https://navigen-test-api.onrender.com`).

---

## 3. Step-by-Step: Deploy Frontend on Vercel

1. In your repository, edit `vercel.json` and replace `REPLACE_WITH_YOUR_RENDER_BACKEND_URL` with your Render backend hostname (without trailing slash):
   ```json
   {
     "$schema": "https://openapi.vercel.sh/vercel.json",
     "rewrites": [
       {
         "source": "/api/(.*)",
         "destination": "https://navigen-test-api.onrender.com/api/$1"
       }
     ]
   }
   ```
   *(Note: Because this is a Next.js App Router application, Next.js handles `/` and `/ocr-invoices/[id]` routing natively; a catch-all `/index.html` rewrite is omitted because Next.js does not serve `/index.html`.)*
2. Commit and push `vercel.json` to GitHub.
3. Sign in to [Vercel](https://vercel.com/) -> **Add New...** -> **Project** -> Import `Marina223T/CRM-V3` (`main` branch).
4. Framework Preset: **Next.js** (auto-detected). Root Directory: `.` (repository root).
5. Environment Variables (optional):
   - `NEXT_PUBLIC_API_URL` = `/api/v1` (already the default in `NODE_ENV=production`).
6. Click **Deploy** and copy your Vercel URL (e.g. `https://crm-v3-test.vercel.app`).

---

## 4. Connect Render CORS & `FRONTEND_URL`

1. Go back to Render -> `navigen-test-api` -> **Environment**.
2. Update the two placeholder variables with your exact Vercel URL:
   - `FRONTEND_URL` = `https://crm-v3-test.vercel.app`
   - `CORS_ORIGINS` = `["https://crm-v3-test.vercel.app"]`
3. (Optional, for email testing) Fill in `SMTP_HOST`, `SMTP_PORT` (`587`), `SMTP_USER`, `SMTP_PASSWORD`, `SMTP_TLS` (`true`), `EMAIL_FROM`, and set `EMAIL_REQUIRED` = `true`.
4. Save changes (Render will redeploy automatically).

---

## 5. `APP_ENV` and Security Summary

- **Use `APP_ENV=production`** on Render so HTTPS cookies (`COOKIE_SECURE=True`, `CSRF_COOKIE_SECURE=True`), `HSTS_ENABLED=True`, strong generated `SECRET_KEY` / `BOOTSTRAP_SECRET`, and disabled public Swagger docs (`/docs`, `/redoc`, `/openapi.json`) remain enforced.
- **Settings relaxed for the free-tier test deployment:**
  - `EMAIL_REQUIRED=false` (allows boot without SMTP credentials until you configure them)
  - `OCR_ENABLED=false` (skips heavy PaddleOCR/EasyOCR/OpenCV/PyMuPDF packages so the Docker image fits cleanly on Render's 512 MB free tier; OCR endpoints return `503 OCR is disabled in this environment`)

---

## 6. First Login & Smoke-Test Checklist

1. Open `https://<your-vercel-app>.vercel.app`.
2. Sign in with:
   - **Email:** `marinatarek560@gmail.com`
   - **Password:** the `ADMIN_BOOTSTRAP_PASSWORD` you set in Render.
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

- **Cold start sleep:** Render free Web Services spin down after 15 minutes of inactivity; the first request after sleep takes ~30–60 seconds.
- **Database expiry:** Render free PostgreSQL instances expire after **30 days** unless upgraded or backed up.
- **Ephemeral filesystem:** Files written under `backend/uploads/` are lost on container restart or redeploy.
- **OCR disabled:** With `OCR_ENABLED=false` (and `requirements-ocr.txt` excluded from the base image), OCR upload/reprocessing endpoints return HTTP `503: OCR is disabled in this environment`.
