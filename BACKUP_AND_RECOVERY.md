# Navigen CRM — Backup & Recovery Plan

## 1. Backup Scope & Schedule
- **PostgreSQL Database (`navigen_prod`):** Daily automated custom-format `pg_dump` (`-F c -b`) at `02:00` server time via `deploy/vps/backup_navigen.sh`.
- **Persistent File Storage (`/var/lib/navigen/uploads`):** Daily compressed `.tar.gz` archive via `deploy/vps/backup_navigen.sh`.
- **Retention Policy:** 14 days local retention (`/var/backups/navigen`), plus encrypted offsite copy (`rclone` / S3-compatible bucket or Backblaze B2) stored outside the Contabo VPS.
- **Security:** `chmod 700 /var/backups/navigen`, `chmod 600` on backup files, and symmetric AES-256 `gpg` encryption before offsite upload.

---

## 2. Recovery Objectives (Planning Assumptions)
- **RPO (Recovery Point Objective):** Up to **24 hours** (daily `02:00` backup; can be reduced to 6h/1h cron if needed).
- **RTO (Recovery Time Objective):** **< 30 minutes** for database + uploads restore on the VPS.

---

## 3. Restore Procedure (PostgreSQL + Uploads)
1. Stop backend API writes before restoring:
   ```bash
   docker compose -f /opt/navigen/deploy/vps/docker-compose.prod.yml stop backend
   ```
2. Restore PostgreSQL backup into target database:
   ```bash
   pg_restore -h 127.0.0.1 -U navigen_app -d navigen_prod --clean --if-exists /var/backups/navigen/db/navigen_prod_YYYYMMDD_HHMMSS.dump
   ```
3. Restore persistent uploads if needed:
   ```bash
   tar -xzf /var/backups/navigen/uploads/uploads_YYYYMMDD_HHMMSS.tar.gz -C /var/lib/navigen/
   chown -R 1000:1000 /var/lib/navigen/uploads
   ```
4. Start backend and verify `/api/v1/health` + row counts:
   ```bash
   docker compose -f /opt/navigen/deploy/vps/docker-compose.prod.yml start backend
   curl -fsS https://api.yourdomain.com/api/v1/health
   ```

---

## 4. Isolated Restore Drill Evidence
- Local repeatable drill script exists at `backend/scripts/backup_restore_drill.ps1` (performs `pg_dump`, restores to temporary `navigen_restore_drill_db`, damages tables, restores again, and verifies row counts + MD5 checksums across 8 critical tables).
- **Staging/Production Gate:** Before final production approval, run an isolated restore test on the provisioned staging VPS using `backup_navigen.sh` and record the actual RTO and checksum/row-count verification here.
