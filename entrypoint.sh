#!/bin/sh
# One container runs the whole stack: migrations → background worker → API.
set -e

PORT="${PORT:-7860}"

echo "==> applying database migrations"
python -m alembic upgrade head

echo "==> starting ARQ worker"
python -m arq app.worker.WorkerSettings &

echo "==> starting API on 0.0.0.0:${PORT}"
exec uvicorn app.main:app --host 0.0.0.0 --port "${PORT}" --proxy-headers
