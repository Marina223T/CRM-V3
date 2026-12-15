#!/bin/sh
set -e

echo "Running Alembic migrations..."
alembic upgrade head

echo "Running idempotent admin bootstrap..."
python scripts/bootstrap_admin.py

echo "Starting FastAPI server on port ${PORT:-8000}..."
exec uvicorn app.main:app \
  --host 0.0.0.0 \
  --port "${PORT:-8000}" \
  --proxy-headers \
  --forwarded-allow-ips="*"
