#!/bin/sh
set -e

echo "Running Alembic migrations (with retry for Neon scale-to-zero wakeup)..."
attempt=1
max_attempts=5
until alembic upgrade head; do
  if [ "$attempt" -ge "$max_attempts" ]; then
    echo "Alembic migrations failed after $attempt attempts."
    exit 1
  fi
  echo "Database unavailable or waking up (attempt $attempt/$max_attempts); retrying in 3s..."
  attempt=$((attempt + 1))
  sleep 3
done

echo "Running idempotent admin bootstrap..."
python scripts/bootstrap_admin.py

HOST_TO_BIND="${HOST:-0.0.0.0}"
PORT_TO_BIND="${PORT:-7860}"
echo "Starting FastAPI server on ${HOST_TO_BIND}:${PORT_TO_BIND}..."
exec uvicorn app.main:app \
  --host "${HOST_TO_BIND}" \
  --port "${PORT_TO_BIND}" \
  --proxy-headers \
  --forwarded-allow-ips="*"
