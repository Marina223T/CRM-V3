#!/usr/bin/env bash
# Daily backup script for Navigen PostgreSQL + Persistent Uploads (Contabo VPS)
# Schedule via cron: 0 2 * * * /opt/navigen/deploy/vps/backup_navigen.sh >> /var/log/navigen-backup.log 2>&1
set -euo pipefail

DB_NAME="${DB_NAME:-navigen_prod}"
DB_USER="${DB_USER:-navigen_app}"
UPLOAD_DIR="${UPLOAD_DIR:-/var/lib/navigen/uploads}"
BACKUP_ROOT="${BACKUP_ROOT:-/var/backups/navigen}"
RETENTION_DAYS="${RETENTION_DAYS:-14}"
TIMESTAMP="$(date +%Y%m%d_%H%M%S)"

mkdir -p "${BACKUP_ROOT}/db" "${BACKUP_ROOT}/uploads"
chmod 700 "${BACKUP_ROOT}"

DB_BACKUP="${BACKUP_ROOT}/db/${DB_NAME}_${TIMESTAMP}.dump"
UPLOADS_BACKUP="${BACKUP_ROOT}/uploads/uploads_${TIMESTAMP}.tar.gz"

echo "[$(date -Iseconds)] Starting PostgreSQL backup for ${DB_NAME}..."
pg_dump -h 127.0.0.1 -U "${DB_USER}" -F c -b -f "${DB_BACKUP}" "${DB_NAME}"
chmod 600 "${DB_BACKUP}"

if [ -d "${UPLOAD_DIR}" ]; then
  echo "[$(date -Iseconds)] Archiving persistent uploads from ${UPLOAD_DIR}..."
  tar -czf "${UPLOADS_BACKUP}" -C "$(dirname "${UPLOAD_DIR}")" "$(basename "${UPLOAD_DIR}")"
  chmod 600 "${UPLOADS_BACKUP}"
fi

# Optional offsite encryption & sync (uncomment once offsite bucket/remote is configured)
# gpg --batch --yes --symmetric --cipher-algo AES256 --passphrase-file /etc/navigen/backup.key "${DB_BACKUP}"
# rclone copy "${BACKUP_ROOT}" remote:navigen-backups --min-age 0s

echo "[$(date -Iseconds)] Pruning backups older than ${RETENTION_DAYS} days..."
find "${BACKUP_ROOT}/db" -type f -name "*.dump*" -mtime +"${RETENTION_DAYS}" -delete
find "${BACKUP_ROOT}/uploads" -type f -name "*.tar.gz*" -mtime +"${RETENTION_DAYS}" -delete

echo "[$(date -Iseconds)] Backup completed successfully."
