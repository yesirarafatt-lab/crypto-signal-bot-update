#!/usr/bin/env bash
# Runs `alembic upgrade head` against the database configured by the
# environment (DATABASE_URL, read via src/config/settings.py through
# alembic/env.py). Safe to run repeatedly — Alembic no-ops if the schema is
# already at head.
#
# Usage:
#   ./scripts/run_migrations.sh
#
# Inside Docker, this happens automatically on every `api` container start
# (see docker/entrypoints/api-entrypoint.sh) — this script is for manual /
# CI / non-Docker use.
set -euo pipefail

cd "$(dirname "${BASH_SOURCE[0]}")/.."

echo "[run_migrations] Running 'alembic upgrade head' ..."
alembic upgrade head
echo "[run_migrations] Done."
