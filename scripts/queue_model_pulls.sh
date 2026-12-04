#!/usr/bin/env bash
# Sequential model pulls after the current large download finishes.
# Preserves installed qwen3.8:27b-mlx. Does not stop unrelated apps.
set -euo pipefail
LOG_DIR="${CLIPDESK_PULL_LOG_DIR:-/tmp}"
QUEUE=(
  "qwen3.6:35b-mlx"          # already in progress; skipped if present
  "muse-glimmer:30b-mlx"
  "qwen3-embedding:0.6b"     # preferred small embedder when published
  "qwen3-embedding:4b"       # fallback if 0.6b tag missing
)

have() { ollama show "$1" >/dev/null 2>&1; }

pull_one() {
  local tag="$1"
  local log="$LOG_DIR/pull_${tag//[:\/]/_}.log"
  if have "$tag"; then
    echo "skip (installed): $tag"
    return 0
  fi
  echo "pulling $tag → $log"
  # shellcheck disable=SC2094
  if ! ollama pull "$tag" >"$log" 2>&1; then
    echo "failed: $tag (see $log)"
    return 1
  fi
  echo "done: $tag"
}

# Wait for any existing ollama pull of 35b to finish before starting others.
while pgrep -f 'ollama pull qwen3.6:35b' >/dev/null 2>&1; do
  echo "waiting for in-flight qwen3.6:35b pull…"
  sleep 30
done

failed=0
for tag in "${QUEUE[@]}"; do
  if [[ "$tag" == qwen3-embedding:4b ]] && have qwen3-embedding:0.6b; then
    echo "skip 4b embedder; 0.6b present"
    continue
  fi
  pull_one "$tag" || failed=1
done
exit "$failed"
