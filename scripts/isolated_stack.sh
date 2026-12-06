#!/usr/bin/env bash
# An isolated ClipDesk API for one engineer or agent: its own container, its
# own database inside the local test Postgres (clipdesk-test-db-1), the live
# api/app source mounted, dev sign-in on. Never touches the main stack
# (clipdesk-api-1) or the managed database.
#
#   scripts/isolated_stack.sh up   <name> <port>   # e.g. up a 18031 -> http://127.0.0.1:18031
#   scripts/isolated_stack.sh reset <name> <port>  # drop and recreate the database too
#   scripts/isolated_stack.sh down <name>
#
# The test stack must be running (make accept starts it, or
# `docker compose -p clipdesk-test -f docker-compose.yml -f docker-compose.test.yml up -d db`).
# Simulated device for model calls: scripts/qa_journeys.py fake-worker (labelled SIMULATED).
set -euo pipefail
cmd=${1:?up|reset|down}; name=${2:?name}; port=${3:-}
container="clipdesk-iso-$name"; db="clipdesk_iso_$name"
cd "$(dirname "$0")/.."

if [ "$cmd" = "down" ]; then
  docker rm -f "$container" >/dev/null 2>&1 || true
  echo "stopped $container (database $db kept)"; exit 0
fi
: "${port:?port required}"
docker rm -f "$container" >/dev/null 2>&1 || true
if [ "$cmd" = "reset" ] || ! docker exec clipdesk-test-db-1 psql -U clipdesk -d postgres -Atc \
    "SELECT 1 FROM pg_database WHERE datname = '$db'" | grep -q 1; then
  docker exec clipdesk-test-db-1 psql -U clipdesk -d postgres -q \
    -c "DROP DATABASE IF EXISTS $db WITH (FORCE)" -c "CREATE DATABASE $db"
fi
docker compose -p clipdesk-test -f docker-compose.yml -f docker-compose.test.yml run -d --no-deps \
  --name "$container" -p "$port:8000" \
  -e DEV_AUTH_ENABLED=true -e RESEARCH_ENABLED=true -e "DEPLOYMENT_ID=iso-$name" \
  -e INVITE_REQUIRED=false -e RATE_LIMIT_REQUESTS=600 -e RATE_LIMIT_AUTH=100 \
  -e "DATABASE_URL=postgresql://clipdesk:clipdesk@db:5432/$db" \
  -e "DATABASE_URL_DIRECT=postgresql://clipdesk:clipdesk@db:5432/$db" \
  -e "WEB_ORIGIN=http://localhost:$((port + 1000))" \
  -v "$PWD/api/app:/app/app" -v "$PWD/skills:/app/skills:ro" \
  -v "$PWD/worker/clip/fonts:/worker/clip/fonts:ro" api >/dev/null
for _ in $(seq 1 60); do
  curl -s "http://127.0.0.1:$port/healthz" | grep -q ok && { echo "$container up on http://127.0.0.1:$port (db $db)"; exit 0; }
  sleep 2
done
echo "$container did not become healthy"; docker logs "$container" 2>&1 | tail -20; exit 1
