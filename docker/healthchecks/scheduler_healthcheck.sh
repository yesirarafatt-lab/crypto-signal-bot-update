#!/usr/bin/env bash
# Docker HEALTHCHECK for the scheduler container. The scheduler process
# (src/main.py, --service scheduler) touches /tmp/scheduler_heartbeat
# periodically; if that file is missing or older than 60s, the process is
# considered stuck or dead and the container is reported unhealthy.
set -euo pipefail

HEARTBEAT_FILE="/tmp/scheduler_heartbeat"
MAX_AGE_SECONDS=60

if [ ! -f "${HEARTBEAT_FILE}" ]; then
    echo "Heartbeat file not found: ${HEARTBEAT_FILE}" >&2
    exit 1
fi

now_epoch=$(date +%s)
file_epoch=$(date -r "${HEARTBEAT_FILE}" +%s)
age=$((now_epoch - file_epoch))

if [ "${age}" -gt "${MAX_AGE_SECONDS}" ]; then
    echo "Heartbeat is stale (${age}s old, max ${MAX_AGE_SECONDS}s)." >&2
    exit 1
fi

exit 0
