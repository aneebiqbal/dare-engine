#!/usr/bin/env bash
# One isolated acceptance session: its own Compose project, database, host
# ports, deployment identity and temp directory.
#
#   scripts/accept_isolated.sh myname                 # api :20024, web :20025 ...
#   scripts/accept_isolated.sh myname --keep          # leave containers/db for debugging
#   scripts/accept_isolated.sh myname -k lifecycle    # extra pytest args
#
# Two names never share a project, so two engineers or agents can run this
# concurrently without claiming each other's jobs or truncating each other's
# rows. Build layers are Docker-cached, so an unchanged tree rebuilds nothing.
set -euo pipefail

NAME="${1:?usage: accept_isolated.sh <name> [--keep] [pytest args...]}"
shift || true
KEEP=0
EXTRA=()
for arg in "$@"; do
  case "$arg" in
    --keep) KEEP=1 ;;
    *) EXTRA+=("$arg") ;;
  esac
done

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"

# Deterministic, non-overlapping port block per name.
HASH="$(printf '%s' "$NAME" | shasum | cut -c1-8)"
BASE=$(( 20000 + (16#$HASH % 375) * 4 ))   # 20000..34996, 4 apart
API_PORT="$BASE"
WEB_PORT="$((BASE + 1))"
WORKER_PORT="$((BASE + 2))"
DB_PORT="$((BASE + 3))"
# The relay's RTMP/RTSP/control ports are name-derived too: 1935 is Colima's on
# this machine, so a fixed host port made the isolated harness unable to start.
RELAY_RTMP_PORT="$((BASE + 4))"
RELAY_RTSP_PORT="$((BASE + 5))"
RELAY_CONTROL_PORT="$((BASE + 6))"

PROJECT="clipdesk-iso-$NAME"
DB="clipdesk_iso_$NAME"
DEPLOYMENT_ID="iso-$NAME"
TMP="/tmp/clipdesk-accept-$NAME"
mkdir -p "$TMP"

port_busy() {
  python3 - "$1" <<'PY'
import socket, sys
s = socket.socket()
s.settimeout(0.4)
raise SystemExit(0 if s.connect_ex(("127.0.0.1", int(sys.argv[1]))) == 0 else 1)
PY
}
for p in "$API_PORT" "$WEB_PORT" "$WORKER_PORT" "$DB_PORT" \
         "$RELAY_RTMP_PORT" "$RELAY_RTSP_PORT" "$RELAY_CONTROL_PORT"; do
  if port_busy "$p"; then
    echo "port $p is already in use; pick another ACCEPT name" >&2
    exit 4
  fi
done

export ACCEPT_DB="$DB" ACCEPT_DB_PORT="$DB_PORT"
export ACCEPT_API_PORT="$API_PORT" ACCEPT_WEB_PORT="$WEB_PORT"
export ACCEPT_WORKER_PORT="$WORKER_PORT"
export RELAY_RTMP_PORT="$RELAY_RTMP_PORT" RELAY_RTSP_PORT="$RELAY_RTSP_PORT"
export RELAY_CONTROL_PORT="$RELAY_CONTROL_PORT"
export ACCEPT_DEPLOYMENT_ID="$DEPLOYMENT_ID"
# The acceptance tests call plain `docker compose ps`/`exec`; without the project
# name they would inspect the developer's ambient stack instead of this one.
export COMPOSE_PROJECT_NAME="$PROJECT"

COMPOSE=(docker compose -p "$PROJECT" -f docker-compose.yml -f docker-compose.test.yml)

echo "acceptance '$NAME': project=$PROJECT db=$DB ports api=$API_PORT web=$WEB_PORT worker=$WORKER_PORT db=$DB_PORT"

# The relay is in the `manual` profile so a local stack's RTMP/RTSP ports do
# not collide; the acceptance suites exercise it, so enable the profile.
"${COMPOSE[@]}" --profile manual up -d --build api worker web relay 2>&1 | tail -5

trap 'echo; echo "api log tail:"; '"${COMPOSE[*]}"' logs --tail 15 api 2>/dev/null | tail -15' ERR

for _ in $(seq 1 60); do
  curl -fsS "http://localhost:$API_PORT/healthz/ready" >/dev/null 2>&1 && break
  sleep 2
done
curl -fsS "http://localhost:$API_PORT/healthz/ready" >/dev/null || {
  echo "API never became ready on :$API_PORT" >&2
  "${COMPOSE[@]}" logs --tail 40 api || true
  exit 6
}

# Host-side helpers talk to the published database and API directly.
export DATABASE_URL_DIRECT="postgresql://clipdesk:clipdesk@localhost:$DB_PORT/$DB"
export DATABASE_URL="$DATABASE_URL_DIRECT"
export CLIPDESK_API_URL="http://localhost:$API_PORT"
# The browser tests must target this session's web port, not the developer's
# :3100; without this they time out on a page that is not the test build.
export CLIPDESK_WEB_URL="http://localhost:$WEB_PORT"

status=0
# -u streams progress instead of buffering it; -rf names every failure.
"${PYTHON:-.venv/bin/python}" -u -m pytest tests/acceptance --ignore=tests/acceptance/test_web_pages.py \
  --tb=short -rf -q "${EXTRA[@]}" 2>&1 | tee "$TMP/pytest.log" || status=$?

if [ "$status" -ne 0 ]; then
  echo "acceptance failed; api log tail ($TMP/api.log):" >&2
  "${COMPOSE[@]}" logs --tail 40 api > "$TMP/api.log" 2>&1 || true
  tail -25 "$TMP/api.log" >&2 || true
fi

if [ "$KEEP" -eq 0 ]; then
  "${COMPOSE[@]}" down -v >/dev/null 2>&1 || true
  echo "tore down $PROJECT (database $DB removed)"
else
  echo "kept $PROJECT running on api :$API_PORT (db $DB_PORT/$DB)"
fi
exit "$status"
