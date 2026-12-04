#!/usr/bin/env bash
# Install the Clipdesk local worker as a user LaunchAgent (macOS).
#
# Pair first (Settings → This computer), then:
#   make worker-install
#   CLIPDESK_WORKER_API=https://api.example.com make worker-install
#
# Env:
#   CLIPDESK_WORKER_API   default http://127.0.0.1:8000
#   CLIPDESK_PYTHON       default <repo>/.venv/bin/python
#   CLIPDESK_WORKER_MODEL default qwen2.5-coder:14b
#   CLIPDESK_LOG_DIR      default ~/Library/Logs/Clipdesk
#
# Writes ~/Library/LaunchAgents/com.clipdesk.worker.plist. Loads it only when a
# worker token exists for the target API (never starts a remote worker unpaired).
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

if [[ "$(uname -s)" != "Darwin" ]]; then
  echo "LaunchAgents are macOS-only." >&2
  exit 1
fi

API="${CLIPDESK_WORKER_API:-http://127.0.0.1:8000}"
API="${API%/}"
PYTHON="${CLIPDESK_PYTHON:-$ROOT/.venv/bin/python}"
MODEL="${CLIPDESK_WORKER_MODEL:-qwen2.5-coder:14b}"
LOG_DIR="${CLIPDESK_LOG_DIR:-$HOME/Library/Logs/Clipdesk}"
STDOUT_LOG="$LOG_DIR/worker.log"
STDERR_LOG="$LOG_DIR/worker.err.log"
PLIST="$HOME/Library/LaunchAgents/com.clipdesk.worker.plist"
LABEL="com.clipdesk.worker"
DOMAIN="gui/$(id -u)"

if [[ ! -x "$PYTHON" ]]; then
  echo "Python not found at $PYTHON (run: python3 -m venv .venv)" >&2
  exit 1
fi

mkdir -p "$LOG_DIR" "$HOME/Library/LaunchAgents"
chmod 700 "$LOG_DIR" 2>/dev/null || true

is_local_api() {
  local host
  host="$(PYTHONPATH="$ROOT/local" "$PYTHON" -c "
from urllib.parse import urlparse
u = urlparse('${API}')
h = (u.hostname or '').lower()
print(h)
")"
  [[ "$host" == "127.0.0.1" || "$host" == "localhost" || "$host" == "::1" ]]
}

has_token() {
  PYTHONPATH="$ROOT/local" "$PYTHON" -c "
import sys
import worker_client
sys.exit(0 if worker_client.load_token(None, '${API}') else 1)
" 2>/dev/null
}

TOKEN_OK=0
if has_token; then
  TOKEN_OK=1
elif ! is_local_api; then
  echo "No worker token for ${API}." >&2
  echo "Pair this Mac under Settings → This computer before installing a production worker." >&2
  exit 1
fi

WORKER_PY="$ROOT/local/worker_client.py"
if [[ ! -f "$WORKER_PY" ]]; then
  echo "Missing $WORKER_PY" >&2
  exit 1
fi

# Plist: RunAtLoad + KeepAlive ≈ login-item auto-start; logs under Clipdesk/.
cat >"$PLIST" <<EOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>Label</key>
  <string>${LABEL}</string>
  <key>WorkingDirectory</key>
  <string>${ROOT}</string>
  <key>ProgramArguments</key>
  <array>
    <string>${PYTHON}</string>
    <string>${WORKER_PY}</string>
    <string>run</string>
    <string>--api</string>
    <string>${API}</string>
    <string>--model</string>
    <string>${MODEL}</string>
    <string>--loop</string>
    <string>--interval</string>
    <string>3</string>
  </array>
  <key>RunAtLoad</key>
  <true/>
  <key>KeepAlive</key>
  <dict>
    <key>SuccessfulExit</key>
    <false/>
  </dict>
  <key>ThrottleInterval</key>
  <integer>30</integer>
  <key>StandardOutPath</key>
  <string>${STDOUT_LOG}</string>
  <key>StandardErrorPath</key>
  <string>${STDERR_LOG}</string>
  <key>EnvironmentVariables</key>
  <dict>
    <key>PATH</key>
    <string>/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin</string>
  </dict>
</dict>
</plist>
EOF
chmod 644 "$PLIST"

echo "Wrote ${PLIST}"
echo "Logs: ${STDOUT_LOG}"

if [[ "$TOKEN_OK" -ne 1 ]]; then
  echo "No worker token for ${API} yet — plist installed but not loaded."
  echo "Pair: python local/worker_client.py connect --api ${API} --code <code>"
  exit 0
fi

launchctl bootout "$DOMAIN/$LABEL" 2>/dev/null || true
launchctl bootstrap "$DOMAIN" "$PLIST"
launchctl enable "$DOMAIN/$LABEL" 2>/dev/null || true
echo "Worker LaunchAgent loaded for ${API}."