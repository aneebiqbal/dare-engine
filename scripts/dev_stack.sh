#!/usr/bin/env bash
# Isolated development stack: one API and one web server against a LOCAL
# database, started and stopped by this script alone.
#
# Why this exists: an agent (or an engineer) needs the app up for browser
# certification without touching the main `clipdesk-api-1` / `clipdesk-web-1`
# containers, the managed database, or another worktree's ports. Everything the
# run needs — module shims, storage, logs, pid files — lives in one gitignored
# directory, and the script refuses to start against a non-local database.
#
#   scripts/dev_stack.sh up                 # api 8010, web 3110, db clipdesk_dev
#   scripts/dev_stack.sh up -d mydb -p 8011 -w 3111
#   scripts/dev_stack.sh restart
#   scripts/dev_stack.sh status
#   scripts/dev_stack.sh health             # exit 0 only when both answer
#   scripts/dev_stack.sh logs api|web
#   scripts/dev_stack.sh down
#   scripts/dev_stack.sh searxng up|down|status
#
# Profiles: DEV_LLM=recorded (default) | DEV_LLM=ollama (real local model,
# DEV_LLM_MODEL defaults to qwen3.6:35b-mlx). DEV_KEYLESS=1 drops the YouTube
# key so the keyless lanes must carry the research.
#
# Secrets: the API still reads the repository .env for provider keys, exactly as
# it does in production. This script never prints it and never writes it.
# shortcuts: assumes bash 4+ (macOS ships 3.2; use the Homebrew bash or zsh).
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"

# The last database an `up` used, so a bare `restart` targets the same stack
# instead of silently switching back to the default.
CURRENT_DB_FILE="$ROOT/.dev-current-db"
if [ -n "${DEV_DB:-}" ]; then
  DB_NAME="$DEV_DB"
elif [ -f "$CURRENT_DB_FILE" ]; then
  DB_NAME="$(cat "$CURRENT_DB_FILE")"
else
  DB_NAME="clipdesk_dev"
fi
API_PORT="${DEV_API_PORT:-8010}"
WEB_PORT="${DEV_WEB_PORT:-3110}"
# Each database gets its own runtime directory, so a second stack (a keyless
# run, a different port set) can never stop or overwrite the first one's pids.
# DEV_DIR is derived from DB_NAME *after* the command-line flags are parsed, so
# `-d <name>` governs the storage/log directory too (not just the database).
DB_HOST="${DEV_DB_HOST:-127.0.0.1}"
DB_PORT="${DEV_DB_PORT:-5432}"
DB_USER="${DEV_DB_USER:-mac}"
DEV_SEARXNG_PORT="${DEV_SEARXNG_PORT:-8888}"

usage() {
  grep '^#' "$0" | sed 's/^# \{0,1\}//' | head -n 20
  exit 2
}

# --- safety: never point this stack at a production database -----------------
refuse_remote_db() {
  local url="$1"
  local host
  host="$(printf '%s' "$url" | sed -nE 's#^[a-z+]+://[^@]*@([^/:]+).*#\1#p')"
  if [ -z "$host" ]; then
    host="$(printf '%s' "$url" | sed -nE 's#^[a-z+]+://([^/:]+).*#\1#p')"
  fi
  case "$host" in
    ""|localhost|127.0.0.1|::1|host.docker.internal|db) return 0 ;;
  esac
  echo "refusing to start: DATABASE_URL host '$host' is not local." >&2
  echo "this stack is for local development only; set DEV_DB_HOST/DEV_DB_PORT." >&2
  exit 3
}

args() {
  while [ $# -gt 0 ]; do
    case "$1" in
      -p) API_PORT="$2"; shift 2 ;;
      -w) WEB_PORT="$2"; shift 2 ;;
      -d) DB_NAME="$2"; shift 2 ;;
      -h|--help) usage ;;
      *) echo "unknown argument: $1" >&2; usage ;;
    esac
  done
}

alive() {
  local pid=""
  [ -f "$1" ] && pid="$(cat "$1" 2>/dev/null || true)"
  [ -n "$pid" ] && kill -0 "$pid" 2>/dev/null
}

port_busy() {
  # Refuse to start over whoever holds the port; never kill a stranger.
  python3 - "$1" <<'PY'
import socket, sys
s = socket.socket()
s.settimeout(0.4)
raise SystemExit(0 if s.connect_ex(("127.0.0.1", int(sys.argv[1]))) == 0 else 1)
PY
}

prepare() {
  mkdir -p "$DEV_DIR/shim" "$DEV_DIR/storage" "$DEV_DIR/uploads" "$DEV_DIR/logs"
  # The image copies shared/llm.py and shared/key_crypto.py next to the app
  # under these names; reproduce that so the host imports match production.
  ln -sf "$ROOT/shared/llm.py" "$DEV_DIR/shim/llm_shared.py"
  ln -sf "$ROOT/shared/key_crypto.py" "$DEV_DIR/shim/key_crypto.py"
  ln -sf "$ROOT/shared/platforms.py" "$DEV_DIR/shim/platforms.py"
  [ -d "$ROOT/web/node_modules" ] || {
    echo "web/node_modules is missing; run 'cd web && npm install' first." >&2
    exit 4
  }
  [ -x "$ROOT/.venv/bin/python" ] || {
    echo ".venv is missing; run 'make venv' (or python -m venv .venv)." >&2
    exit 4
  }
  # The API reads the repository .env for provider keys. If that file points at
  # a remote database, say so: this script overrides DATABASE_URL, but a future
  # bare `uvicorn` in the same directory would not.
  if [ -f "$ROOT/.env" ]; then
    env_url="$(sed -n 's/^DATABASE_URL=//p' "$ROOT/.env" | head -1 | tr -d '"')"
    env_host="$(printf '%s' "$env_url" | sed -nE 's#^[a-z+]+://[^@]*@([^/:]+).*#\1#p')"
    case "$env_host" in
      ""|localhost|127.0.0.1|::1|host.docker.internal|db) ;;
      *) echo "warning: .env DATABASE_URL host '$env_host' is not local;" >&2
         echo "        this script overrides DATABASE_URL for its own run." >&2 ;;
    esac
  fi
}

db_url() { printf 'postgresql://%s@%s:%s/%s' "$DB_USER" "$DB_HOST" "$DB_PORT" "$DB_NAME"; }

ensure_db() {
  local url
  url="$(db_url)"
  refuse_remote_db "$url"
  if ! psql "$url" -Atc 'SELECT 1' >/dev/null 2>&1; then
    createdb -h "$DB_HOST" -p "$DB_PORT" -U "$DB_USER" "$DB_NAME" 2>/dev/null || {
      echo "could not create database $DB_NAME on $DB_HOST:$DB_PORT" >&2
      exit 5
    }
    echo "created database $DB_NAME"
  fi
  DATABASE_URL="$url" DATABASE_URL_DIRECT="$url" \
  PYTHONPATH="$ROOT/api:$ROOT/shared:$DEV_DIR/shim" \
  .venv/bin/python -c 'import sys; sys.path.insert(0,"api"); sys.path.insert(0,"shared"); sys.path.insert(0,".dev/shim"); from app import db; db.migrate()' \
    >>"$DEV_DIR/logs/migrate.log" 2>&1 || {
      echo "migration failed; see $DEV_DIR/logs/migrate.log" >&2
      tail -5 "$DEV_DIR/logs/migrate.log" >&2
      exit 5
    }
  # Two live runtimes on one database contend for a single queue: the claim SQL
  # fences by deployment id, and two stacks can resolve to the same one.
  DATABASE_URL="$url" DATABASE_URL_DIRECT="$url" \
  .venv/bin/python "$ROOT/scripts/runtime_preflight.py" >/dev/null || {
    echo "refusing to start: another live deployment holds $DB_NAME." >&2
    echo "  give this stack its own DEPLOYMENT_ID or database," >&2
    echo "  or set CLIPDESK_ALLOW_SHARED_DB=1 to accept the contention." >&2
    exit 5
  }
}

common_env() {
  export DATABASE_URL="$(db_url)"
  export DATABASE_URL_DIRECT="$DATABASE_URL"
  export DEV_AUTH_ENABLED=true
  export APP_ENV="${DEV_APP_ENV:-development}"
  # Environment-scoped scheduler identity: without an explicit id every runtime
  # derives one from host+database, so two stacks on one database would share a
  # queue. This stack names itself after its database.
  export DEPLOYMENT_ID="${DEPLOYMENT_ID:-dev-$DB_NAME}"
  export INVITE_REQUIRED=false
  export SESSION_SECRET="${DEV_SESSION_SECRET:-dev-session-secret-change-me}"
  export WEB_ORIGIN="http://127.0.0.1:$WEB_PORT"
  # Inference profile: `recorded` (deterministic, no model) or `ollama` (a real
  # local model through the OpenAI-compatible endpoint). A live profile needs
  # Ollama running and the model pulled; the URL and model are configurable.
  case "${DEV_LLM:-recorded}" in
    recorded)
      export LLM_PROVIDER=recorded
      export LLM_RECORDED_RESPONSE="$ROOT/api/app/llm_recorded.json"
      export CLIPDESK_ALLOW_SAMPLE_FIXTURES=true
      ;;
    ollama)
      export LLM_PROVIDER=openai
      export LLM_BASE_URL="${DEV_OLLAMA_URL:-http://127.0.0.1:11434/v1}"
      export LLM_API_KEY="${DEV_OLLAMA_KEY:-ollama}"
      export LLM_MODEL="${DEV_LLM_MODEL:-qwen3.6:35b-mlx}"
      export CREATIVE_MODEL="${DEV_CREATIVE_MODEL:-$LLM_MODEL}"
      export SCRIPT_MODEL="${DEV_SCRIPT_MODEL:-$LLM_MODEL}"
      export LLM_TIMEOUT="${DEV_LLM_TIMEOUT:-600}"
      ;;
    *) echo "unknown DEV_LLM profile '$DEV_LLM' (recorded|ollama)" >&2; exit 7 ;;
  esac
  # This process runs the model itself. REMOTE_WORKER would enqueue every
  # inference job for a paired device and leave a dev stack stuck on `queued`.
  export EXECUTION_MODE="${DEV_EXECUTION_MODE:-LOCAL_DIRECT}"
  # Environment identity. Two stacks on one database must not share a job
  # namespace: the stale-worktree API on :8010 claimed and executed the jobs
  # the :8012 stack enqueued because both derived the same database-derived id.
  # An explicit id per stack makes them distinct; production derives it from
  # the database and needs no value here.
  export DEPLOYMENT_ID="${DEV_DEPLOYMENT_ID:-dev-${DEV_API_PORT:-api}-${DB_NAME}}"
  # macOS swap is sticky historical paging. On a 36 GB Mac that has loaded a
  # 23 GB model the swap ratio sits near 0.92 with most memory free, and the
  # conservative defaults stall every heavy claim. A dev stack is not the
  # place to reproduce that thrash; production keeps its defaults.
  export CLIPDESK_SWAP_EMERGENCY_RATIO="${CLIPDESK_SWAP_EMERGENCY_RATIO:-0.99}"
  export CLIPDESK_SWAP_SATURATED_RATIO="${CLIPDESK_SWAP_SATURATED_RATIO:-0.99}"
  export STORAGE_DRIVER=local
  export STORAGE_LOCAL_DIR="$DEV_DIR/storage"
  export UPLOAD_TMP_DIR="$DEV_DIR/uploads"
  export RATE_LIMIT_REQUESTS=100000
  export RATE_LIMIT_AUTH=100000
  # Keyless web discovery: when `dev_stack.sh searxng up` has written its token,
  # the API can plan the SearXNG lane. Without it the lane is skipped with the
  # honest reason, and YouTube is never a mandatory onboarding requirement.
  if [ -f "$ROOT/.dev-searxng/searxng.env" ]; then
    set -a
    . "$ROOT/.dev-searxng/searxng.env"
    set +a
  fi
  # Keyless run: drop the YouTube key so the pipeline must plan the SearXNG /
  # feed / news lanes instead. Used to prove onboarding never needs the key.
  if [ "${DEV_KEYLESS:-}" = "1" ]; then
    export YOUTUBE_API_KEY=""
  fi
  export PYTHONPATH="$ROOT/api:$ROOT/shared:$DEV_DIR/shim"
}

wait_health() {
  local url="$1" name="$2"
  for _ in $(seq 1 90); do
    if curl -sf "$url" >/dev/null 2>&1; then echo "$name healthy at $url"; return 0; fi
    sleep 1
  done
  echo "$name did not become healthy; last log lines:" >&2
  tail -15 "$DEV_DIR/logs/$name.log" >&2 2>/dev/null
  return 1
}

start_api() {
  port_busy "$API_PORT" && { echo "port $API_PORT is already in use; not killing it." >&2; return 6; }
  common_env
  nohup .venv/bin/python -m uvicorn app.main:app --host 127.0.0.1 --port "$API_PORT" \
    >"$API_LOG" 2>&1 &
  echo $! >"$PID_API"
  wait_health "http://127.0.0.1:$API_PORT/healthz" api
}

start_web() {
  port_busy "$WEB_PORT" && { echo "port $WEB_PORT is already in use; not killing it." >&2; return 6; }
  # `next build` and `next dev` do not share .next: a dev server started on a
  # production build dies with MODULE_NOT_FOUND. This is a dev stack, so clear it.
  rm -rf "$ROOT/web/.next"
  (
    cd "$ROOT/web"
    API_URL="http://127.0.0.1:$API_PORT" \
    NEXT_PUBLIC_API_URL="http://127.0.0.1:$API_PORT" \
    NEXT_PUBLIC_DEV_AUTH=1 \
    exec npm run dev -- -p "$WEB_PORT"
  ) >"$WEB_LOG" 2>&1 &
  echo $! >"$PID_WEB"
  wait_health "http://127.0.0.1:$WEB_PORT/signin" web
}

stop_one() {
  local pidfile="$1" name="$2"
  if [ -f "$pidfile" ]; then
    local pid
    pid="$(cat "$pidfile")"
    if kill -0 "$pid" 2>/dev/null; then
      kill "$pid" 2>/dev/null || true
      for _ in $(seq 1 20); do kill -0 "$pid" 2>/dev/null || break; sleep 0.5; done
      kill -9 "$pid" 2>/dev/null || true
    fi
    rm -f "$pidfile"
    echo "stopped $name (pid $pid)"
  fi
}

status() {
  for pair in "api:$API_PORT:$PID_API" "web:$WEB_PORT:$PID_WEB"; do
    IFS=: read -r name port pidfile <<<"$pair"
    local pid state
    pid="$([ -f "$pidfile" ] && cat "$pidfile" || echo '')"
    if [ -n "$pid" ] && kill -0 "$pid" 2>/dev/null; then state="running pid $pid"; else state="stopped"; fi
    local health
    health="$(curl -s -o /dev/null -w '%{http_code}' "http://127.0.0.1:$port/healthz" 2>/dev/null || true)"
    [ "$name" = "web" ] && health="$(curl -s -o /dev/null -w '%{http_code}' "http://127.0.0.1:$port/signin" 2>/dev/null || true)"
    printf '%-5s %-8s port %-5s http %s\n' "$name" "$state" "$port" "${health:-—}"
  done
  echo "db $DB_NAME on $DB_HOST:$DB_PORT (url not printed)"
}

searxng_up() {
  mkdir -p "$ROOT/.dev-searxng"
  # One SearXNG instance serves every dev database, so its token lives in one
  # place rather than being copied per stack.
  local envfile="$ROOT/.dev-searxng/searxng.env"
  if [ ! -f "$envfile" ]; then
    printf 'SEARXNG_SECRET=%s\nSEARXNG_TOKEN=%s\nSEARXNG_URL=http://127.0.0.1:%s\nSEARXNG_CONTACT_URL=%s\n' \
      "$(openssl rand -hex 32)" "$(openssl rand -hex 32)" "$DEV_SEARXNG_PORT" \
      "${SEARXNG_CONTACT_URL:-mailto:clipdesk-research@localhost}" >"$envfile"
    echo "wrote $envfile (untracked)"
  fi
  . "$envfile"
  export SEARXNG_SECRET SEARXNG_TOKEN SEARXNG_URL
  docker compose -p clipdesk-dev \
    -f docker-compose.yml -f docker-compose.searxng.yml -f docker-compose.dev.yml \
    up -d --wait searxng searxng-gateway
  for _ in $(seq 1 60); do
    if curl -sf -H "Authorization: Bearer $SEARXNG_TOKEN" \
        "$SEARXNG_URL/healthz" >/dev/null 2>&1; then
      echo "searxng healthy at $SEARXNG_URL (token in $envfile)"
      return 0
    fi
    sleep 1
  done
  echo "searxng did not become healthy" >&2
  docker compose -p clipdesk-dev \
    -f docker-compose.yml -f docker-compose.searxng.yml -f docker-compose.dev.yml \
    logs --tail 20 searxng-gateway >&2
  return 1
}

searxng_down() {
  docker compose -p clipdesk-dev \
    -f docker-compose.yml -f docker-compose.searxng.yml -f docker-compose.dev.yml \
    rm -f searxng searxng-gateway
}

cmd="${1:-}"; shift || true
# `searxng` takes its own subcommand, not the port/db flags.
if [ "$cmd" != "searxng" ]; then args "$@"; fi
DEV_DIR="${DEV_DIR:-$ROOT/.dev-$DB_NAME}"
API_LOG="$DEV_DIR/logs/api.log"
WEB_LOG="$DEV_DIR/logs/web.log"
PID_API="$DEV_DIR/api.pid"
PID_WEB="$DEV_DIR/web.pid"

case "$cmd" in
  searxng)
    case "${1:-}" in
      up) searxng_up ;;
      down) searxng_down ;;
      status)
        docker compose -p clipdesk-dev \
          -f docker-compose.yml -f docker-compose.searxng.yml -f docker-compose.dev.yml \
          ps searxng searxng-gateway
        ;;
      *) echo "usage: dev_stack.sh searxng up|down|status" >&2; exit 2 ;;
    esac
    ;;

  up)
    prepare
    ensure_db
    echo "$DB_NAME" >"$CURRENT_DB_FILE"
    start_api
    start_web
    status
    echo "dev stack ready: http://127.0.0.1:$WEB_PORT  (api $API_PORT, db $DB_NAME)"
    ;;
  down)
    stop_one "$PID_WEB" web
    stop_one "$PID_API" api
    echo "dev stack stopped (database $DB_NAME kept)"
    ;;
  restart)
    stop_one "$PID_WEB" web
    stop_one "$PID_API" api
    sleep 1
    prepare
    start_api
    start_web
    status
    ;;
  start)
    # Start only what is not alive; safe to call after a partial `up` failure
    # or after the operator killed one half by hand.
    if ! alive "$PID_API"; then prepare; common_env; start_api; fi
    if ! alive "$PID_WEB"; then prepare; common_env; start_web; fi
    status
    ;;
  stop)
    stop_one "$PID_WEB" web
    stop_one "$PID_API" api
    ;;
  status) status ;;
  health)
    curl -sf "http://127.0.0.1:$API_PORT/healthz" >/dev/null \
      && curl -sf "http://127.0.0.1:$WEB_PORT/signin" >/dev/null
    ;;
  logs)
    tail -"${LINES:-40}" "$DEV_DIR/logs/${1:-api}.log"
    ;;
  *) usage ;;
esac
