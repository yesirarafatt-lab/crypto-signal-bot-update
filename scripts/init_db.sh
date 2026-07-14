#!/usr/bin/env bash
# Database bootstrap: waits for PostgreSQL to accept connections, then runs
# migrations to bring the schema to head. Combines wait_for_tcp-style
# polling with run_migrations.sh, for a single command that gets a fresh
# environment's database ready.
#
# Usage:
#   ./scripts/init_db.sh
#
# Reads DB_HOST/DB_PORT from the environment (defaults match the Docker
# Compose service name/port); for a non-Docker local run against
# `docker compose up -d postgres`, override them:
#   DB_HOST=localhost DB_PORT=5432 ./scripts/init_db.sh
set -euo pipefail

cd "$(dirname "${BASH_SOURCE[0]}")/.."

DB_HOST="${DB_HOST:-localhost}"
DB_PORT="${DB_PORT:-5432}"
MAX_ATTEMPTS=30

echo "[init_db] Waiting for PostgreSQL at ${DB_HOST}:${DB_PORT} ..."
attempt=1
until (exec 3<>"/dev/tcp/${DB_HOST}/${DB_PORT}") 2>/dev/null; do
    if [ "${attempt}" -ge "${MAX_ATTEMPTS}" ]; then
        echo "[init_db] ERROR: PostgreSQL at ${DB_HOST}:${DB_PORT} was not reachable after ${MAX_ATTEMPTS} attempts." >&2
        exit 1
    fi
    echo "[init_db] Not ready yet (attempt ${attempt}/${MAX_ATTEMPTS}); retrying in 2s ..."
    attempt=$((attempt + 1))
    sleep 2
done
echo "[init_db] PostgreSQL is reachable."

"$(dirname "${BASH_SOURCE[0]}")/run_migrations.sh"
