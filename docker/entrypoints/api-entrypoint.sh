#!/usr/bin/env bash
# Waits for PostgreSQL and Redis to accept connections, runs Alembic
# migrations to bring the schema to head, then starts Gunicorn serving the
# FastAPI app with Uvicorn workers.
set -euo pipefail

DB_HOST="${DATABASE_HOST:-postgres}"
DB_PORT="${DATABASE_PORT:-5432}"
REDIS_HOST_ONLY="${REDIS_HOST:-redis}"
REDIS_PORT_ONLY="${REDIS_PORT:-6379}"

wait_for_tcp() {
    local host="$1"
    local port="$2"
    local label="$3"
    local attempt=1
    local max_attempts=60

    echo "[api-entrypoint] Waiting for ${label} at ${host}:${port} ..."
    until nc -z "${host}" "${port}" >/dev/null 2>&1; do
        if [ "${attempt}" -ge "${max_attempts}" ]; then
            echo "[api-entrypoint] ERROR: ${label} at ${host}:${port} did not become reachable after ${max_attempts} attempts." >&2
            exit 1
        fi
        echo "[api-entrypoint] ${label} not ready yet (attempt ${attempt}/${max_attempts}); retrying in 2s ..."
        attempt=$((attempt + 1))
        sleep 2
    done
    echo "[api-entrypoint] ${label} is reachable."
}

wait_for_tcp "${DB_HOST}" "${DB_PORT}" "PostgreSQL"
wait_for_tcp "${REDIS_HOST_ONLY}" "${REDIS_PORT_ONLY}" "Redis"

# First-boot bootstrap: on a brand-new checkout, alembic/versions/ has no
# revision files yet, so `alembic upgrade head` alone would connect
# successfully but create zero tables. If no revision exists, generate the
# initial one now by diffing the live (empty) database against
# Base.metadata (every model, via alembic/env.py) — this is what actually
# creates the schema. alembic/versions is bind-mounted from the host (see
# docker-compose.yml), so the generated file lands in your working tree,
# not just inside the ephemeral container: commit it like any other
# migration afterward. On every later boot this block is skipped and only
# a normal `alembic upgrade head` runs.
if ! find alembic/versions -maxdepth 1 -name '*.py' -print -quit | grep -q .; then
    echo "[api-entrypoint] No Alembic revisions found; generating the initial schema migration ..."
    alembic revision --autogenerate -m "initial_schema"
fi

echo "[api-entrypoint] Running Alembic migrations (upgrade head) ..."
alembic upgrade head

echo "[api-entrypoint] Starting Gunicorn (Uvicorn workers) on 0.0.0.0:8000 ..."
exec gunicorn "src.api.app:create_app" \
    --factory \
    --worker-class uvicorn.workers.UvicornWorker \
    --bind 0.0.0.0:8000 \
    --workers "${GUNICORN_WORKERS:-2}" \
    --timeout 60 \
    --access-logfile - \
    --error-logfile -
