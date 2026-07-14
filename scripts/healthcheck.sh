#!/usr/bin/env bash
# Generic local healthcheck: verifies the API's /health/ready endpoint
# reports both PostgreSQL and Redis as reachable. Useful after
# `docker compose up -d` or a manual local run, to confirm the whole stack
# is actually wired correctly rather than just "containers started".
#
# Usage:
#   ./scripts/healthcheck.sh [base_url]
#   ./scripts/healthcheck.sh http://localhost:8000
set -euo pipefail

BASE_URL="${1:-http://localhost:8000}"

echo "[healthcheck] GET ${BASE_URL}/health/ready"
response="$(curl --fail --silent --show-error "${BASE_URL}/health/ready")"
echo "${response}"

if echo "${response}" | grep -q '"status":"ok"'; then
    echo "[healthcheck] OK — API, PostgreSQL, and Redis are all reachable."
    exit 0
else
    echo "[healthcheck] DEGRADED — see checks above for which dependency failed." >&2
    exit 1
fi
