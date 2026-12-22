# Navigen CRM — Backup & Recovery Plan

## 1. Backup Scope & Schedule
> **Warning:** A backup on the same disk is **not** a backup. Local disk snapshots under `BACKUP_DIR` only protect against accidental deletes or bad migrations; a dead disk will wipe both live data and local backups unless off-site sync is enabled.

- **PostgreSQL Database:** Daily custom-format `pg_dump -Fc` with UTC timestamp (`navigen_YYYYMMDDTHHMMSSZ.dump` + `.sha256`) via `deploy/vps/backup_navigen.sh`, reading `DATABASE_URL` from `backend/.env` (stripping `+psycopg` automatically). Uses `docker exec` against `PG_CONTAINER` when set/running, or falls back to host `pg_dump`.
- **Persistent File Storage:** Daily compressed `.tar.gz` archive (`uploads_YYYYMMDDTHHMMSSZ.tar.gz` + `.sha256`) of `UPLOAD_DIR` / `UPLOAD_ROOT_DIR` (VPS `/var/lib/navigen/uploads`, local default `backend/uploads/invoices`).
- **Retention Policy:** Keeps the last `RETENTION_COUNT` (default `14`) backup sets. Old backups are pruned **only after** both the new dump and uploads archive exist and their `.sha256` checksums verify.
- **Cron Schedule (02:00 UTC daily):**
  ```cron
  0 2 * * * BACKUP_DIR=/var/backups/navigen RETENTION_COUNT=14 /opt/navigen/deploy/vps/backup_navigen.sh
  ```
- **Environment Variables:** `DATABASE_URL`, `BACKUP_DIR` (default `/var/backups/navigen`), `RETENTION_COUNT` (default `14`), `PG_CONTAINER` (optional), `UPLOAD_DIR` / `UPLOAD_ROOT_DIR`, `ENV_FILE` (default `backend/.env`), `OFFSITE_SYNC_ENABLED` (default `false`), `OFFSITE_REMOTE` (e.g. `rclone` S3-compatible remote `s3:navigen-backups`).

---

## 2. Recovery Objectives (Planning Assumptions)
- **RPO (Recovery Point Objective):** Up to **24 hours** (daily `02:00` UTC backup; can be reduced to 6h/1h cron if needed).
- **RTO (Recovery Time Objective):** **< 30 minutes** for database + uploads restore on the VPS.

---

## 3. Restore Procedure (PostgreSQL + Uploads)
1. Stop backend API writes before restoring:
   ```bash
   docker compose -f /opt/navigen/deploy/vps/docker-compose.prod.yml stop backend
   ```
2. Run the companion restore script (requires explicit `--confirm`, verifies `.sha256` sidecars, restores DB + uploads, and prints main table row counts):
   ```bash
   /opt/navigen/deploy/vps/restore_navigen.sh \
     --dump /var/backups/navigen/db/navigen_YYYYMMDDTHHMMSSZ.dump \
     --uploads /var/backups/navigen/uploads/uploads_YYYYMMDDTHHMMSSZ.tar.gz \
     --confirm
   ```
3. Start backend and verify `/api/v1/health`:
   ```bash
   docker compose -f /opt/navigen/deploy/vps/docker-compose.prod.yml start backend
   curl -fsS https://api.yourdomain.com/api/v1/health
   ```

---

## 4. Isolated Restore Drill Evidence
- Local repeatable drill script exists at `backend/scripts/backup_restore_drill.ps1` (performs `pg_dump`, restores to temporary `navigen_restore_drill_db`, damages tables, restores again, and verifies row counts + MD5 checksums across 8 critical tables).
- **Staging/Production Gate:** Before final production approval, run an isolated restore test on the provisioned staging VPS using `backup_navigen.sh` and record the actual RTO and checksum/row-count verification here.
