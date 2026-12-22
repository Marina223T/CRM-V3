#!/usr/bin/env bash
# Automated backup script for Navigen CRM (PostgreSQL custom-format dump + persistent uploads)
# Cron example (02:00 UTC daily):
#   0 2 * * * /opt/navigen/deploy/vps/backup_navigen.sh
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "${SCRIPT_DIR}/../.." && pwd)"
ENV_FILE="${ENV_FILE:-${REPO_ROOT}/backend/.env}"

# Load DATABASE_URL and UPLOAD_ROOT_DIR from backend/.env if not already set in environment
if [[ -f "${ENV_FILE}" ]]; then
  while IFS= read -r line || [[ -n "${line}" ]]; do
    [[ -z "${line}" || "${line}" =~ ^[[:space:]]*# ]] && continue
    if [[ "${line}" =~ ^([A-Za-z_][A-Za-z0-9_]*)=(.*)$ ]]; then
      key="${BASH_REMATCH[1]}"
      val="${BASH_REMATCH[2]}"
      val="${val%\"}"
      val="${val#\"}"
      val="${val%\'}"
      val="${val#\'}"
      if [[ -z "${!key:-}" ]]; then
        export "${key}=${val}"
      fi
    fi
  done < "${ENV_FILE}"
fi

if [[ -z "${DATABASE_URL:-}" ]]; then
  echo "ERROR: DATABASE_URL is not set (checked environment and ${ENV_FILE})." >&2
  exit 1
fi

# Strip SQLAlchemy driver suffix (e.g. postgresql+psycopg:// -> postgresql://) for pg_dump
PG_URL="${DATABASE_URL/postgresql+psycopg:\/\//postgresql:\/\/}"
PG_URL="${PG_URL/postgresql+psycopg2:\/\//postgresql:\/\/}"

BACKUP_DIR="${BACKUP_DIR:-/var/backups/navigen}"
RETENTION_COUNT="${RETENTION_COUNT:-14}"
PG_CONTAINER="${PG_CONTAINER:-}"
BACKUP_LOG="${BACKUP_LOG:-${BACKUP_DIR}/backup.log}"
OFFSITE_SYNC_ENABLED="${OFFSITE_SYNC_ENABLED:-false}"
OFFSITE_REMOTE="${OFFSITE_REMOTE:-}"

if [[ -n "${UPLOAD_DIR:-}" ]]; then
  EFFECTIVE_UPLOAD_DIR="${UPLOAD_DIR}"
elif [[ -n "${UPLOAD_ROOT_DIR:-}" ]]; then
  EFFECTIVE_UPLOAD_DIR="${UPLOAD_ROOT_DIR}"
elif [[ -d "/var/lib/navigen/uploads" ]]; then
  EFFECTIVE_UPLOAD_DIR="/var/lib/navigen/uploads"
else
  EFFECTIVE_UPLOAD_DIR="${REPO_ROOT}/backend/uploads/invoices"
fi

UTC_TS="$(date -u +%Y%m%dT%H%M%SZ)"
mkdir -p "${BACKUP_DIR}/db" "${BACKUP_DIR}/uploads"
chmod 700 "${BACKUP_DIR}" 2>/dev/null || true

DB_BACKUP="${BACKUP_DIR}/db/navigen_${UTC_TS}.dump"
UPLOADS_BACKUP="${BACKUP_DIR}/uploads/uploads_${UTC_TS}.tar.gz"

log_run() {
  local status="$1"
  local db_size="$2"
  local up_size="$3"
  local msg="${4:-}"
  local line="[$(date -u +%Y-%m-%dT%H:%M:%SZ)] status=${status} db_file=$(basename "${DB_BACKUP}") db_bytes=${db_size} uploads_file=$(basename "${UPLOADS_BACKUP}") uploads_bytes=${up_size}"
  if [[ -n "${msg}" ]]; then
    line="${line} note=\"${msg}\""
  fi
  echo "${line}"
  echo "${line}" >> "${BACKUP_LOG}"
}

on_error() {
  local exit_code=$?
  log_run "FAILED" "0" "0" "exit_code=${exit_code}" || true
  exit "${exit_code}"
}
trap on_error ERR

# 1. PostgreSQL custom-format dump (-Fc), via docker exec if PG_CONTAINER is running, else host pg_dump
if [[ -n "${PG_CONTAINER}" ]] && command -v docker >/dev/null 2>&1 && docker inspect -f '{{.State.Running}}' "${PG_CONTAINER}" 2>/dev/null | grep -q true; then
  docker exec -i "${PG_CONTAINER}" pg_dump -Fc -b "${PG_URL}" > "${DB_BACKUP}"
else
  pg_dump -Fc -b -f "${DB_BACKUP}" "${PG_URL}"
fi
chmod 600 "${DB_BACKUP}" 2>/dev/null || true

# 2. Persistent uploads archive
if [[ -d "${EFFECTIVE_UPLOAD_DIR}" ]]; then
  tar -czf "${UPLOADS_BACKUP}" -C "$(dirname "${EFFECTIVE_UPLOAD_DIR}")" "$(basename "${EFFECTIVE_UPLOAD_DIR}")"
else
  # Create an empty tar.gz if the uploads directory has not been created yet
  tar -czf "${UPLOADS_BACKUP}" -T /dev/null
fi
chmod 600 "${UPLOADS_BACKUP}" 2>/dev/null || true

# 3. Write .sha256 files next to each artifact
(cd "${BACKUP_DIR}/db" && sha256sum "$(basename "${DB_BACKUP}")" > "$(basename "${DB_BACKUP}").sha256")
(cd "${BACKUP_DIR}/uploads" && sha256sum "$(basename "${UPLOADS_BACKUP}")" > "$(basename "${UPLOADS_BACKUP}").sha256")

# 4. Verify both files exist and their checksums pass BEFORE any pruning
[[ -s "${DB_BACKUP}" ]]
[[ -f "${UPLOADS_BACKUP}" ]]
(cd "${BACKUP_DIR}/db" && sha256sum -c "$(basename "${DB_BACKUP}").sha256" >/dev/null)
(cd "${BACKUP_DIR}/uploads" && sha256sum -c "$(basename "${UPLOADS_BACKUP}").sha256" >/dev/null)

DB_BYTES="$(wc -c < "${DB_BACKUP}" | tr -d ' ')"
UPLOADS_BYTES="$(wc -c < "${UPLOADS_BACKUP}" | tr -d ' ')"

# 5. Optional off-site copy (off by default)
if [[ "${OFFSITE_SYNC_ENABLED}" == "true" ]]; then
  if [[ -z "${OFFSITE_REMOTE}" ]]; then
    echo "ERROR: OFFSITE_SYNC_ENABLED=true but OFFSITE_REMOTE is empty." >&2
    exit 1
  fi
  rclone copy "${DB_BACKUP}" "${OFFSITE_REMOTE}/db/"
  rclone copy "${DB_BACKUP}.sha256" "${OFFSITE_REMOTE}/db/"
  rclone copy "${UPLOADS_BACKUP}" "${OFFSITE_REMOTE}/uploads/"
  rclone copy "${UPLOADS_BACKUP}.sha256" "${OFFSITE_REMOTE}/uploads/"
fi

# 6. Retention: keep only the last N backups (after verification succeeded)
if [[ "${RETENTION_COUNT}" =~ ^[0-9]+$ ]] && [[ "${RETENTION_COUNT}" -gt 0 ]]; then
  mapfile -t old_dumps < <(ls -1t "${BACKUP_DIR}/db"/navigen_*.dump 2>/dev/null | tail -n +"$((RETENTION_COUNT + 1))" || true)
  for old in "${old_dumps[@]:-}"; do
    [[ -n "${old}" ]] && rm -f "${old}" "${old}.sha256"
  done
  mapfile -t old_uploads < <(ls -1t "${BACKUP_DIR}/uploads"/uploads_*.tar.gz 2>/dev/null | tail -n +"$((RETENTION_COUNT + 1))" || true)
  for old in "${old_uploads[@]:-}"; do
    [[ -n "${old}" ]] && rm -f "${old}" "${old}.sha256"
  done
fi

trap - ERR
log_run "SUCCESS" "${DB_BYTES}" "${UPLOADS_BYTES}"
