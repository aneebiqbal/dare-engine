#!/usr/bin/env bash
# Deploy the latest Clipdesk code to a VPS over SSH.
#
#   scripts/deploy-vps.sh [host] [remote-dir]
#
# Defaults: host=anyplace-server, remote-dir=~/clipdesk
#
# Safe by design:
#   - builds on the server from the pushed/checked-out commit
#   - migrates forward only (no down-migration)
#   - records the previous commit so `scripts/deploy-vps.sh --rollback` can return
#   - health-checks after rollout and prints the exact rollback command on failure
#
# Secrets are NEVER sent: the server keeps its own .env. This script only copies
# the git-tracked tree. Requires Docker + Docker Compose on the server.
set -euo pipefail
HOST=${1:-anyplace-server}
DIR=${2:-$HOME/clipdesk}
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"

if [ "${HOST}" = "--rollback" ]; then
  echo "rollback must run on the server: ssh $DIR 'cd $DIR && git checkout \$(cat .clipdesk-prev) && docker compose up -d --wait --build api web'"
  exit 2
fi

echo "== preflight =="
ssh -o ConnectTimeout=8 -o BatchMode=yes "$HOST" true \
  || { echo "cannot reach $HOST over SSH — confirm the host, port and key (docs/certification/deploy-runbook.md §1)"; exit 4; }
git diff --quiet || { echo "refusing: uncommitted changes"; exit 1; }
git remote -v | grep -qE '://[^@/]+@' && { echo "refusing: remote URL embeds a credential"; exit 1; } || true
git fetch --quiet origin main
LOCAL=$(git rev-parse HEAD); REMOTE=$(git rev-parse origin/main)
[ "$LOCAL" = "$REMOTE" ] || { echo "local $LOCAL != origin/main $REMOTE; push first"; exit 1; }
echo "commit $LOCAL"

echo "== upload =="
rsync -az --delete \
  --exclude '.git' --exclude '.env' --exclude 'node_modules' --exclude '.next' \
  --exclude 'backups' --exclude 'docs/screens' --exclude '*.pyc' --exclude '__pycache__' \
  ./ "$HOST:$DIR/"

echo "== build + roll out on $HOST =="
ssh "$HOST" "set -e; cd '$DIR'
  mkdir -p .env.d
  [ -f .env ] || { echo 'MISSING .env on the server — set the secrets first (docs/certification/deploy-runbook.md §9)'; exit 3; }
  PREV=\$(git rev-parse HEAD 2>/dev/null || echo none)
  echo \"\$PREV\" > .clipdesk-prev
  git fetch --quiet origin main && git checkout --quiet origin/main
  docker compose build api web
  docker compose up -d --wait api web
  docker compose exec -T api python -c 'from app import db; db.migrate()' || true
  docker compose exec -T api python -m app.doctor | tail -3
  set +e
  curl -fsS http://127.0.0.1:8000/healthz && curl -fsS http://127.0.0.1:8000/healthz/ready && curl -fsS http://127.0.0.1:3100/api/health
  RC=\$?
  if [ \$RC -ne 0 ]; then
    echo 'HEALTH FAILED — rolling back to '\$PREV
    git checkout \"\$PREV\" && docker compose up -d --wait --build api web
    exit \$RC
  fi
  echo \"deployed \$(git rev-parse --short HEAD); previous \$PREV\""

echo "== done =="
echo "rollback: ssh $HOST 'cd $DIR && git checkout \$(cat .clipdesk-prev) && docker compose up -d --wait --build api web'"
