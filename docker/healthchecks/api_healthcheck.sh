#!/usr/bin/env bash
# Docker HEALTHCHECK for the api container: hits the liveness endpoint,
# which deliberately does not touch Postgres/Redis (see health_router.py),
# so container health reflects "process is up", matching /health/ready
# being available separately for deeper dependency checks.
set -euo pipefail

curl --fail --silent --max-time 3 "http://localhost:8000/health" > /dev/null
