#!/bin/sh
# Start BeachOps app containers left in status "created".
# A manually stopped container stays stopped: restart policy already covers exits.
set -eu
for name in tg-cursor-bot-api-1 tg-cursor-bot-bot-1 tg-cursor-bot-worker-1; do
    status="$(docker inspect -f '{{.State.Status}}' "$name" 2>/dev/null || echo missing)"
    if [ "$status" = "created" ]; then
        docker start "$name"
    fi
done
