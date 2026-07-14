#!/usr/bin/env bash
# Docker HEALTHCHECK for the bot container. The bot process (src/main.py,
# --service bot) touches /tmp/bot_heartbeat on every polling cycle; if that
# file is missing or older than 60s, the event loop is considered stuck or
# dead and the container is reported unhealthy so Docker can restart it.
set -euo pipefail

HEARTBEAT_FILE="/tmp/bot_heartbeat"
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
