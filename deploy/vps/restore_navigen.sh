#!/usr/bin/env bash
# Companion restore script for Navigen CRM (PostgreSQL custom-format dump + uploads archive)
# Usage:
#   ./deploy/vps/restore_navigen.sh --dump /path/to/navigen_....dump --uploads /path/to/uploads_....tar.gz --confirm [--target-db-url postgresql://...] [--target-uploads-dir /path]
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "${SCRIPT_DIR}/../.." && pwd)"
ENV_FILE="${ENV_FILE:-${REPO_ROOT}/backend/.env}"

DUMP_FILE=""
UPLOADS_ARCHIVE=""
CONFIRMED="false"
TARGET_DB_URL="${TARGET_DB_URL:-}"
TARGET_UPLOADS_DIR="${TARGET_UPLOADS_DIR:-}"
PG_CONTAINER="${PG_CONTAINER:-}"

while [[ $# -gt 0 ]]; do
  case "$1" in
    --dump)
      DUMP_FILE="${2:-}"
      shift 2
      ;;
    --uploads)
      UPLOADS_ARCHIVE="${2:-}"
      shift 2
      ;;
    --target-db-url)
      TARGET_DB_URL="${2:-}"
      shift 2
      ;;
    --target-uploads-dir)
      TARGET_UPLOADS_DIR="${2:-}"
      shift 2
      ;;
    --confirm)
      CONFIRMED="true"
      shift
      ;;
    *)
      echo "Unknown option: $1" >&2
      exit 1
      ;;
  esac
done

if [[ "${CONFIRMED}" != "true" ]]; then
  echo "ERROR: Restore is destructive. Pass --confirm to proceed." >&2
  exit 1
fi

if [[ -z "${DUMP_FILE}" || ! -f "${DUMP_FILE}" ]]; then
  echo "ERROR: Valid --dump file is required." >&2
  exit 1
fi

if [[ -z "${UPLOADS_ARCHIVE}" || ! -f "${UPLOADS_ARCHIVE}" ]]; then
  echo "ERROR: Valid --uploads archive is required." >&2
  exit 1
fi

# Verify checksums if .sha256 sidecars exist
if [[ -f "${DUMP_FILE}.sha256" ]]; then
  (cd "$(dirname "${DUMP_FILE}")" && sha256sum -c "$(basename "${DUMP_FILE}").sha256")
fi
if [[ -f "${UPLOADS_ARCHIVE}.sha256" ]]; then
  (cd "$(dirname "${UPLOADS_ARCHIVE}")" && sha256sum -c "$(basename "${UPLOADS_ARCHIVE}").sha256")
fi

# Resolve target database URL from --target-db-url, env, or backend/.env
if [[ -z "${TARGET_DB_URL}" && -f "${ENV_FILE}" ]]; then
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
  TARGET_DB_URL="${DATABASE_URL:-}"
fi

if [[ -z "${TARGET_DB_URL}" ]]; then
  echo "ERROR: Target database URL not provided (--target-db-url or DATABASE_URL)." >&2
  exit 1
fi

PG_URL="${TARGET_DB_URL/postgresql+psycopg:\/\//postgresql:\/\/}"
PG_URL="${PG_URL/postgresql+psycopg2:\/\//postgresql:\/\/}"

if [[ -z "${TARGET_UPLOADS_DIR}" ]]; then
  if [[ -n "${UPLOAD_DIR:-}" ]]; then
    TARGET_UPLOADS_DIR="${UPLOAD_DIR}"
  elif [[ -n "${UPLOAD_ROOT_DIR:-}" ]]; then
    TARGET_UPLOADS_DIR="${UPLOAD_ROOT_DIR}"
  elif [[ -d "/var/lib/navigen/uploads" ]]; then
    TARGET_UPLOADS_DIR="/var/lib/navigen/uploads"
  else
    TARGET_UPLOADS_DIR="${REPO_ROOT}/backend/uploads/invoices"
  fi
fi

echo "Restoring PostgreSQL database..."
if [[ -n "${PG_CONTAINER}" ]] && command -v docker >/dev/null 2>&1 && docker inspect -f '{{.State.Running}}' "${PG_CONTAINER}" 2>/dev/null | grep -q true; then
  docker exec -i "${PG_CONTAINER}" pg_restore --clean --if-exists --no-owner --no-privileges -d "${PG_URL}" < "${DUMP_FILE}"
else
  pg_restore --clean --if-exists --no-owner --no-privileges -d "${PG_URL}" "${DUMP_FILE}"
fi

echo "Restoring uploads archive to ${TARGET_UPLOADS_DIR}..."
mkdir -p "${TARGET_UPLOADS_DIR}"
tar -xzf "${UPLOADS_ARCHIVE}" -C "${TARGET_UPLOADS_DIR}"

echo "Verifying row counts for main tables..."
ROW_COUNT_SQL="
SELECT 'users' AS table_name, COUNT(*) AS row_count FROM users
UNION ALL SELECT 'territories', COUNT(*) FROM territories
UNION ALL SELECT 'hcos', COUNT(*) FROM hcos
UNION ALL SELECT 'hcps', COUNT(*) FROM hcps
UNION ALL SELECT 'products', COUNT(*) FROM products
UNION ALL SELECT 'invoices', COUNT(*) FROM invoices
UNION ALL SELECT 'invoice_documents', COUNT(*) FROM invoice_documents
UNION ALL SELECT 'targets', COUNT(*) FROM targets
UNION ALL SELECT 'visits', COUNT(*) FROM visits
ORDER BY table_name;
"

if [[ -n "${PG_CONTAINER}" ]] && command -v docker >/dev/null 2>&1 && docker inspect -f '{{.State.Running}}' "${PG_CONTAINER}" 2>/dev/null | grep -q true; then
  printf "%s\n" "${ROW_COUNT_SQL}" | docker exec -i "${PG_CONTAINER}" psql "${PG_URL}" -v ON_ERROR_STOP=1
else
  printf "%s\n" "${ROW_COUNT_SQL}" | psql "${PG_URL}" -v ON_ERROR_STOP=1
fi

echo "Restore completed successfully."
