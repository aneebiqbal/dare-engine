#!/usr/bin/env bash
# Quick health check for the local Clipdesk worker (macOS). Never prints secrets.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
API="${CLIPDESK_WORKER_API:-http://127.0.0.1:8000}"
API="${API%/}"
PYTHON="${CLIPDESK_PYTHON:-$ROOT/.venv/bin/python}"
LOG_DIR="${CLIPDESK_LOG_DIR:-$HOME/Library/Logs/Clipdesk}"
LABEL="com.clipdesk.worker"
DOMAIN="gui/$(id -u)"

ollama_up() {
  if curl -sf -m 2 "${OLLAMA_URL:-http://127.0.0.1:11434}/api/tags" >/dev/null 2>&1; then
    echo "yes"
  else
    echo "no"
  fi
}

token_present() {
  if [[ ! -x "$PYTHON" ]]; then
    echo "unknown (no python)"
    return
  fi
  if PYTHONPATH="$ROOT/local" "$PYTHON" -c "
import worker_client
import sys
sys.exit(0 if worker_client.load_token(None, '${API}') else 1)
" 2>/dev/null; then
    echo "yes"
  else
    echo "no"
  fi
}

worker_running() {
  if pgrep -fl "[w]orker_client.py" >/dev/null 2>&1; then
    echo "yes"
  elif launchctl print "$DOMAIN/$LABEL" 2>/dev/null | grep -q 'state = running'; then
    echo "yes (launchd)"
  else
    echo "no"
  fi
}

tail_log() {
  local path="$1"
  if [[ -f "$path" ]]; then
    echo "--- last lines: $path ---"
    tail -n 8 "$path" 2>/dev/null || true
  fi
}

echo "Clipdesk worker status"
echo "  API:              ${API}"
echo "  Ollama up:        $(ollama_up)"
echo "  Worker token:     $(token_present)"
echo "  Process running:  $(worker_running)"
echo "  LaunchAgent:      ${HOME}/Library/LaunchAgents/${LABEL}.plist"
echo "  Log directory:    ${LOG_DIR}"

for f in "$LOG_DIR/worker.log" "$LOG_DIR/worker.err.log" \
         "$HOME/Library/Logs/clipdesk-worker.log" "$HOME/Library/Logs/clipdesk-worker.err.log"; do
  tail_log "$f"
done