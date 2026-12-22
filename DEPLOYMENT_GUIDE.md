# Navigen CRM — Deployment Guide (Vercel + Contabo VPS)

## 1. Contabo VPS Sizing Recommendation
Workload profile: 5–10 initial users (scaling to 25), ~500 invoices/month, ~10 GB initial file storage, FastAPI + PostgreSQL 16/18 + Caddy reverse proxy on the same VPS (OCR disabled).
- **Minimum Recommended:** 4 vCPU, 8 GB RAM, 80–100 GB NVMe SSD, Ubuntu 24.04 LTS. *(Verify current Contabo plan specs & availability before purchasing.)*
- **OS & Storage:** Ubuntu 24.04 LTS; `/var/lib/navigen/uploads` for persistent uploads (10 GB+ headroom) and `/var/backups/navigen` for local backup staging before offsite sync.

---

## 2. Contabo VPS Initial Setup & Hardening
```bash
# 1. Update packages & install base tools
sudo apt update && sudo apt upgrade -y
sudo apt install -y ufw fail2ban curl git postgresql postgresql-contrib docker.io docker-compose-v2 caddy

# 2. Firewall (SSH + HTTP/HTTPS only; PostgreSQL 5432 NEVER public)
sudo ufw default deny incoming
sudo ufw default allow outgoing
sudo ufw allow OpenSSH
sudo ufw allow 80/tcp
sudo ufw allow 443/tcp
sudo ufw enable

# 3. Persistent directories
sudo mkdir -p /var/lib/navigen/uploads/invoices /var/lib/navigen/logs /var/backups/navigen /var/log/caddy
sudo chown -R 1000:1000 /var/lib/navigen
```
- **SSH Hardening:** Disable root password login (`PermitRootLogin prohibit-password`, `PasswordAuthentication no` in `/etc/ssh/sshd_config`) and reload `ssh`.

---

## 3. PostgreSQL Setup (Localhost-Only)
1. Ensure `/etc/postgresql/*/main/postgresql.conf` has `listen_addresses = 'localhost'` (default).
2. Create a dedicated least-privilege database user and clean databases (separate staging and production):
```sql
CREATE USER navigen_app WITH PASSWORD 'STRONG_UNIQUE_PASSWORD';
CREATE DATABASE navigen_prod OWNER navigen_app ENCODING 'UTF8';
REVOKE ALL ON DATABASE navigen_prod FROM PUBLIC;
GRANT ALL PRIVILEGES ON DATABASE navigen_prod TO navigen_app;
```
*(For staging, create `navigen_staging` with its own user/password.)*

---

## 4. Backend Environment & Startup (Contabo VPS)
1. Clone/sync repo to `/opt/navigen`.
2. Copy `.env.production.example` values for the **Backend** section into `/opt/navigen/backend/.env` (`chmod 600`).
3. Generate secrets on the VPS:
   ```bash
   openssl rand -hex 32   # SECRET_KEY
   openssl rand -hex 32   # BOOTSTRAP_SECRET
   ```
4. Set `OCR_ENABLED=false`, `OCR_EXTERNAL_ENABLED=false`, `GEMINI_ENABLED=false`, `APP_ENV=production`.
5. Set `ADMIN_BOOTSTRAP_PASSWORD` for the first startup only (to create the initial Admin securely via `backend/scripts/bootstrap_admin.py`), then remove/clear `ADMIN_BOOTSTRAP_PASSWORD` after verification.
6. Start backend container:
   ```bash
   cd /opt/navigen/deploy/vps
   docker compose -f docker-compose.prod.yml up -d --build
   ```
   `backend/start.sh` automatically runs `alembic upgrade head`, `python scripts/bootstrap_admin.py`, and starts `uvicorn app.main:app --host 0.0.0.0 --port 8000 --proxy-headers --forwarded-allow-ips="*"`.

---

## 5. Reverse Proxy & TLS (Caddy)
1. Point DNS `A` record for `api.yourdomain.com` (and `staging-api.yourdomain.com` for staging) to the Contabo VPS public IP.
2. Copy `deploy/vps/Caddyfile` to `/etc/caddy/Caddyfile`, replace `api.yourdomain.com`, and reload:
   ```bash
   sudo systemctl enable caddy
   sudo systemctl reload caddy
   ```
3. Verify `https://api.yourdomain.com/api/v1/health` returns `200 OK` with `"status": "healthy"`.

---

## 6. Vercel Frontend Deployment
1. Connect the repository in Vercel (Next.js framework preset, build command `pnpm run build`, install command `pnpm install`).
2. Configure Vercel Environment Variables:
   - `NEXT_PUBLIC_API_URL=/api/v1`
   - `BACKEND_ORIGIN=https://api.yourdomain.com` *(used server-side by `next.config.mjs` `rewrites()` so `/api/*` proxies over HTTPS with same-origin cookies)*
3. Configure custom domain (`app.yourdomain.com`) in Vercel with automatic HTTPS.
4. Set `FRONTEND_URL=https://app.yourdomain.com` and `CORS_ORIGINS=["https://app.yourdomain.com"]` in the VPS `backend/.env` and restart the container:
   ```bash
   docker compose -f /opt/navigen/deploy/vps/docker-compose.prod.yml restart backend
   ```

---

## 7. Rollback Procedure
- **Frontend (Vercel):** Instant rollback to the previous deployment in Vercel Dashboard → Deployments → Promote to Production.
- **Backend (Contabo VPS):**
  1. Checkout previous verified Git tag/commit in `/opt/navigen`.
  2. If a migration must be reverted: `docker exec -it navigen-api alembic downgrade -1` (only if safe/additive) or restore pre-deploy PostgreSQL backup (see `BACKUP_AND_RECOVERY.md`).
  3. Rebuild/restart: `docker compose -f /opt/navigen/deploy/vps/docker-compose.prod.yml up -d --build`.

---

## 8. Automated Backups & Off-Site Copy
> **Warning:** A backup stored on the same disk as the database and uploads is **not** a backup. If the VPS disk fails, both live data and local backups are lost together. Always configure off-site replication.

- **Cron schedule (02:00 UTC daily):**
  ```cron
  0 2 * * * BACKUP_DIR=/var/backups/navigen RETENTION_COUNT=14 /opt/navigen/deploy/vps/backup_navigen.sh
  ```
- **Environment variables** (read from `backend/.env` or process env):
  - `DATABASE_URL`: PostgreSQL connection URL (SQLAlchemy `+psycopg` suffix is stripped automatically).
  - `BACKUP_DIR`: Local staging directory (default `/var/backups/navigen`).
  - `RETENTION_COUNT`: Number of recent backup sets to keep after checksum verification (default `14`).
  - `PG_CONTAINER`: Optional PostgreSQL container name for `docker exec` (falls back to host `pg_dump` / `pg_restore` / `psql` when unset or not running).
  - `UPLOAD_DIR` / `UPLOAD_ROOT_DIR`: Uploads path (defaults to `/var/lib/navigen/uploads` if present, else `backend/uploads/invoices`).
  - `OFFSITE_SYNC_ENABLED`: `false` by default. Set to `true` with `OFFSITE_REMOTE=remote:navigen-backups` (rclone / S3-compatible) to copy dumps, archives, and `.sha256` files off-site.
- **Restore:** See `BACKUP_AND_RECOVERY.md` for `deploy/vps/restore_navigen.sh --dump ... --uploads ... --confirm`.
