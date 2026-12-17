#!/usr/bin/env bash
# Native acceptance stack: throwaway Postgres in Docker, API and worker on the
# host from the repo virtualenv. Used when images cannot be rebuilt (registry
# unreachable) and as a fast local development path.
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"

export DATABASE_URL="${DATABASE_URL:-postgresql://clipdesk:clipdesk@localhost:15432/clipdesk_test}"
export DATABASE_URL_DIRECT="$DATABASE_URL"
export DEV_AUTH_ENABLED=true
export APP_ENV=development
export LLM_PROVIDER="${LLM_PROVIDER:-recorded}"
# Recorded responses live inside api/app; the container path is /app/app/...
export LLM_RECORDED_RESPONSE="$ROOT/api/app/llm_recorded.json"
# The recorded reply and sample research feed are test-only fixtures.
export CLIPDESK_ALLOW_SAMPLE_FIXTURES=true
export RATE_LIMIT_REQUESTS=100000
export RATE_LIMIT_AUTH=100000
export MLX_WHISPER_URL="${MLX_WHISPER_URL:-http://127.0.0.1:8798}"
# On the host, `host.docker.internal` does not resolve; point the native worker
# at the local bridges/Ollama explicitly. Containers keep their own defaults.
export MODEL_BRIDGE_URL="${MODEL_BRIDGE_URL:-http://127.0.0.1:8798}"
export OLLAMA_URL="${OLLAMA_URL:-http://127.0.0.1:11434}"
export RELAY_CONTROL_URL="${RELAY_CONTROL_URL:-http://127.0.0.1:19997}"
export RELAY_CONTROL_TOKEN="${RELAY_CONTROL_TOKEN:-clipdesk-native-control-token}"
export RELAY_RECORDINGS_DIR="${RELAY_RECORDINGS_DIR:-$ROOT/relay-recordings}"
mkdir -p "$RELAY_RECORDINGS_DIR"
LOG_DIR="${CLIPDESK_NATIVE_LOG:-/tmp/clipdesk-native}"
mkdir -p "$LOG_DIR"
export STORAGE_DRIVER=local
export STORAGE_LOCAL_DIR="$LOG_DIR/storage"
export UPLOAD_TMP_DIR="$LOG_DIR/uploads"
mkdir -p "$STORAGE_LOCAL_DIR" "$UPLOAD_TMP_DIR"

# The image copies shared/llm.py next to the app as `llm_shared.py`. Reproduce
# that name locally so the API imports exactly as it does in production.
SHIM="$LOG_DIR/shim"
mkdir -p "$SHIM"
ln -sf "$ROOT/shared/llm.py" "$SHIM/llm_shared.py"
export PYTHONPATH="api:worker:shared:$SHIM"

docker compose -p clipdesk-test -f docker-compose.yml -f docker-compose.test.yml up -d --wait db

pkill -f "uvicorn app.main:app.*--port 18000" 2>/dev/null || true
pkill -f "uvicorn worker_app.main:app.*--port 18001" 2>/dev/null || true
sleep 1

nohup .venv/bin/python -m uvicorn app.main:app --host 127.0.0.1 --port 18000 \
  >"$LOG_DIR/api.log" 2>&1 &
nohup .venv/bin/python -m uvicorn worker_app.main:app --host 127.0.0.1 --port 18001 \
  >"$LOG_DIR/worker.log" 2>&1 &

for _ in $(seq 1 90); do
  if curl -sf http://127.0.0.1:18000/healthz >/dev/null \
     && curl -sf http://127.0.0.1:18001/healthz >/dev/null; then
    echo "native stack ready (api 18000, worker 18001, db 15432)"
    exit 0
  fi
  sleep 1
done

echo "native stack failed to become ready" >&2
tail -20 "$LOG_DIR/api.log" "$LOG_DIR/worker.log" >&2 || true
exit 1
