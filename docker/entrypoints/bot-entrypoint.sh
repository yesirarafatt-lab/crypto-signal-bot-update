#!/usr/bin/env bash
# Waits for PostgreSQL and Redis to accept connections, then starts the
# Telegram bot (long polling by default; webhook mode if configured).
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

    echo "[bot-entrypoint] Waiting for ${label} at ${host}:${port} ..."
    until nc -z "${host}" "${port}" >/dev/null 2>&1; do
        if [ "${attempt}" -ge "${max_attempts}" ]; then
            echo "[bot-entrypoint] ERROR: ${label} at ${host}:${port} did not become reachable after ${max_attempts} attempts." >&2
            exit 1
        fi
        echo "[bot-entrypoint] ${label} not ready yet (attempt ${attempt}/${max_attempts}); retrying in 2s ..."
        attempt=$((attempt + 1))
        sleep 2
    done
    echo "[bot-entrypoint] ${label} is reachable."
}

wait_for_tcp "${DB_HOST}" "${DB_PORT}" "PostgreSQL"
wait_for_tcp "${REDIS_HOST_ONLY}" "${REDIS_PORT_ONLY}" "Redis"

echo "[bot-entrypoint] Starting Telegram bot ..."
exec python -m src.main --service bot
