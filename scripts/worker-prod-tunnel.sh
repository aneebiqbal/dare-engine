#!/usr/bin/env bash
# Run the Mac worker against production via SSH tunnel.
#
# Why: https://clipdesk.bpulse.dev/api accepts /worker/connect but returns 401
# on /worker/heartbeat and /worker/jobs/claim (Authorization bearer rejected at
# the Cloudflare edge). Direct VPS :8000 accepts the same token.
#
# Usage:
#   1. Create a connect code in the prod app (Settings → Devices).
#   2. ./scripts/worker-prod-tunnel.sh connect 'YOUR_CODE'
#   3. Leave this running, or: ./scripts/worker-prod-tunnel.sh run
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
KEY="${CLIPDESK_VPS_KEY:-$HOME/.ssh/relay_vps}"
HOST="${CLIPDESK_VPS_HOST:-deploy@162.35.45.37}"
LOCAL_PORT="${CLIPDESK_TUNNEL_PORT:-18000}"
API="http://127.0.0.1:${LOCAL_PORT}"
PUBLIC_API="https://clipdesk.bpulse.dev/api"

ensure_tunnel() {
  if curl -fsS "$API/healthz/version" 2>/dev/null | grep -q '0100\|974dda4f\|creative_candidates'; then
    return 0
  fi
  echo "starting SSH tunnel ${LOCAL_PORT} → VPS :8000"
  ssh -i "$KEY" -f -N -L "${LOCAL_PORT}:127.0.0.1:8000" -o ExitOnForwardFailure=yes "$HOST"
  sleep 1
  curl -fsS "$API/healthz/version" >/dev/null
}

cmd="${1:-run}"
ensure_tunnel

case "$cmd" in
  connect)
    code="${2:-}"
    if [[ -z "$code" ]]; then
      echo "usage: $0 connect '<code-from-prod-devices>'" >&2
      exit 2
    fi
    # Redeem against the tunnel (same DB as prod). Do not use localhost:8000 —
    # on this Mac that port is a stale non-prod forward.
    exec python3 "$ROOT/local/worker_client.py" connect --api "$API" --code "$code"
    ;;
  run)
    exec python3 "$ROOT/local/worker_client.py" run --api "$API" --loop
    ;;
  status)
    curl -sS "$API/healthz/version"; echo
    echo "public API (broken for worker auth): $PUBLIC_API"
    echo "use tunnel API: $API"
    ;;
  *)
    echo "usage: $0 {connect <code>|run|status}" >&2
    exit 2
    ;;
esac
