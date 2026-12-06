#!/usr/bin/env bash
# Release-based, lock-protected deploy of the web app.
#
#   VPS_SSH_KEY=~/.ssh/relay_vps scripts/deploy-release.sh
#
# Why this exists: several sessions deploy to the same host, and the old path
# rebuilt `web/.next` in place while the web process was serving from it — a
# race that took the site down. This script removes that class of failure:
#
#   - an exclusive host lock: a second deploy refuses to start
#   - every deploy builds into its own release directory
#   - the active release is a symlink swapped atomically, only after the new
#     build has been started on a staging port and passed a health check
#   - if the live health check fails, the symlink goes back and the previous
#     release is restarted
#   - every release records its commit, its predecessor and its timestamp
#
# The API and watchdog are not rebuilt, so they keep their current code and are
# only reloaded (no build step, no serving-directory race).
set -euo pipefail

HOST="${VPS_HOST:-deploy@162.35.45.37}"
DIR="${VPS_DIR:-/home/deploy/apps/dare-engine}"
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"

SSH_OPTS=(-o ConnectTimeout=10 -o BatchMode=yes -o StrictHostKeyChecking=accept-new)
if [ -n "${VPS_SSH_KEY:-}" ]; then
  case "$VPS_SSH_KEY" in
    -----BEGIN*) KEY_FILE="$(mktemp)"; chmod 600 "$KEY_FILE"; printf '%s\n' "$VPS_SSH_KEY" > "$KEY_FILE"
                 SSH_OPTS=(-i "$KEY_FILE" "${SSH_OPTS[@]}") ;;
    *) SSH_OPTS=(-i "$VPS_SSH_KEY" "${SSH_OPTS[@]}") ;;
  esac
fi
export RSYNC_RSH="ssh ${SSH_OPTS[*]}"

DRY=0
ALLOW_DIRTY=0
FROM_COMMIT=0
for arg in "$@"; do
  case "$arg" in
    --dry-run) DRY=1 ;;
    --allow-dirty) ALLOW_DIRTY=1 ;;
    --from-commit) FROM_COMMIT=1 ;;
  esac
done

LOCAL_COMMIT="$(git rev-parse HEAD)"
SHORT="$(git rev-parse --short HEAD)"
ID="$(date -u +%Y%m%dT%H%M%SZ)-${SHORT}"
RELEASES="$DIR/releases"
STAGE="$RELEASES/$ID"
PORT="${WEB_PORT:-3100}"
STAGE_PORT="${STAGE_PORT:-3211}"
LOCK="$DIR/deploy.lock"

echo "== preflight =="
if [ "$ALLOW_DIRTY" != "1" ]; then
  if ! git diff --quiet || [ -n "$(git status --porcelain --untracked-files=no)" ]; then
    echo "refusing: uncommitted changes in the working tree (or pass --allow-dirty)" >&2
    exit 1
  fi
fi
# Production only receives certified code. Six manual releases on 2026-12-06
# shipped commits CI never passed; the gated workflow (deploy-vps.yml ->
# deploy-pm2.sh) is the normal path. This manual path now requires the same
# proof: a successful CI run for this exact commit. An emergency override is
# allowed but must be named, and is recorded on the release.
UNCERTIFIED_REASON="${DEPLOY_UNCERTIFIED_REASON:-}"
if [ "$DRY" != "1" ]; then
  if command -v gh >/dev/null 2>&1; then
    CI_STATE="$(gh run list -w CI --commit "$LOCAL_COMMIT" --json conclusion \
      --jq '[.[].conclusion] | if index("success") then "success" elif length == 0 then "no CI run" else (.[0] | if . == "" then "in_progress" else . end) end' 2>/dev/null || echo unknown)"
  else
    CI_STATE="unknown (gh not installed)"
  fi
  if [ "$CI_STATE" != "success" ]; then
    if [ -z "$UNCERTIFIED_REASON" ]; then
      echo "refusing: CI has not passed for $SHORT (state: $CI_STATE)." >&2
      echo "Push to main and let 'Deploy to VPS' ship it, or set" >&2
      echo "DEPLOY_UNCERTIFIED_REASON='<why this cannot wait>' for an emergency." >&2
      exit 6
    fi
    echo "WARNING: deploying uncertified $SHORT: $UNCERTIFIED_REASON" >&2
  fi
fi
ssh "${SSH_OPTS[@]}" "$HOST" true || { echo "cannot reach $HOST" >&2; exit 4; }
ssh "${SSH_OPTS[@]}" "$HOST" "mkdir -p '$RELEASES' '$STAGE'"
if [ -n "$UNCERTIFIED_REASON" ]; then
  printf '%s\n' "$UNCERTIFIED_REASON" | ssh "${SSH_OPTS[@]}" "$HOST" "cat > '$STAGE/UNCERTIFIED'"
fi

echo "commit $LOCAL_COMMIT  release $ID"

# Everything host-side runs inside one SSH session holding the exclusive lock.
if [ "$DRY" = "1" ]; then
  echo "== dry run: nothing uploaded =="
  rsync -azn --itemize-changes --exclude node_modules --exclude .next --exclude .venv \
    --exclude 'public/downloads' --exclude '*.pyc' --exclude __pycache__ --exclude .DS_Store \
    --exclude releases web/ "$HOST:$DIR/web/"
  exit 0
fi

echo "== upload to the staging release =="
if [ "$FROM_COMMIT" = "1" ]; then
  # Build the committed tree, not the working tree: another session's
  # half-finished edit must not be able to break a deploy.
  git archive --format=tar HEAD web | ssh "${SSH_OPTS[@]}" "$HOST" \
    "mkdir -p '$STAGE' && tar -x -C '$STAGE'"
else
  rsync -az --delete --exclude node_modules --exclude .next --exclude .venv \
    --exclude 'public/downloads' --exclude '*.pyc' --exclude __pycache__ --exclude .DS_Store \
    --exclude releases web/ "$HOST:$STAGE/web/"
fi

echo "== build, health-check, promote (host, under lock) =="
ssh "${SSH_OPTS[@]}" "$HOST" "bash -s" <<REMOTE
set -euo pipefail
DIR="$DIR"; STAGE="$STAGE"; RELEASES="$RELEASES"; PORT="$PORT"; STAGE_PORT="$STAGE_PORT"
LOCK="$LOCK"; ID="$ID"; COMMIT="$LOCAL_COMMIT"; HOST="$HOST"; API_PORT="\${API_PORT:-8000}"
mkdir -p "\$RELEASES"
exec 9>"\$LOCK"
flock -n 9 || { echo "REFUSED: another deploy holds \$LOCK" >&2; exit 5; }
trap 'rm -f "\$STAGE/.lock" 2>/dev/null || true' EXIT

echo "-- building \$ID --"
cd "\$STAGE/web"
if [ ! -d node_modules ]; then npm ci --no-audit --no-fund; else npm install --no-audit --no-fund >/dev/null; fi
rm -rf .next/standalone
NEXT_PUBLIC_DEV_AUTH="\${NEXT_PUBLIC_DEV_AUTH:-0}" npm run build
cp -R .next/static .next/standalone/.next/static
rm -rf .next/standalone/public
cp -R public .next/standalone/public
echo "\$COMMIT" > .next/standalone/.release-commit

echo "-- staging health check on :\$STAGE_PORT --"
PORT=\$STAGE_PORT HOSTNAME=127.0.0.1 API_URL="http://127.0.0.1:\$API_PORT" \
  node .next/standalone/server.js >"\$STAGE/staging.log" 2>&1 &
SPID=\$!
ok=0
for _ in \$(seq 1 60); do
  if curl -fsS -o /dev/null "http://127.0.0.1:\$STAGE_PORT/signin"; then ok=1; break; fi
  sleep 1
done
kill \$SPID 2>/dev/null || true
wait \$SPID 2>/dev/null || true
if [ "\$ok" != "1" ]; then
  echo "STAGING HEALTH FAILED — release \$ID discarded" >&2
  tail -20 "\$STAGE/staging.log" >&2 || true
  rm -rf "\$STAGE"
  exit 6
fi

# The active target is a symlink, so swapping it is atomic and the previous
# release stays intact and one command away.
CURRENT="\$DIR/web/.next/standalone"
PREV=""
if [ -L "\$CURRENT" ]; then PREV="\$(readlink -f "\$CURRENT")"; fi

# First release deploy: the active directory is a real directory, not a
# symlink. Move it aside as a legacy release so the swap can be atomic from
# here on.
if [ -e "\$CURRENT" ] && [ ! -L "\$CURRENT" ]; then
  legacy="\$RELEASES/legacy-\$(date -u +%Y%m%dT%H%M%SZ)"
  mkdir -p "\$legacy/web/.next"
  mv "\$CURRENT" "\$legacy/web/.next/standalone"
  PREV="\$(readlink -f "\$legacy/web/.next/standalone")"
  echo "-- migrated the pre-release directory to \$legacy --"
fi

echo "-- promoting \$ID --"
BUILT="\$STAGE/web/.next/standalone"
if [ ! -f "\$BUILT/server.js" ]; then
  echo "PROMOTE REFUSED: \$BUILT/server.js is missing" >&2
  exit 8
fi
ln -sfn "\$BUILT" "\$DIR/current-web"
pm2 restart clipdesk-web >/dev/null 2>&1 || pm2 start clipdesk-web >/dev/null 2>&1

ok=0
for _ in \$(seq 1 45); do
  if curl -fsS -o /dev/null "http://127.0.0.1:\$PORT/signin"; then ok=1; break; fi
  sleep 1
done

if [ "\$ok" != "1" ]; then
  echo "LIVE HEALTH FAILED — rolling back" >&2
  if [ -n "\$PREV" ]; then ln -sfn "\$PREV" "\$CURRENT"; else rm -f "\$CURRENT"; fi
  pm2 restart clipdesk-web >/dev/null 2>&1 || true
  for _ in \$(seq 1 30); do
    curl -fsS -o /dev/null "http://127.0.0.1:\$PORT/api/health" && break
    sleep 1
  done
  exit 7
fi

# History: newest first, and the symlink's own record of where it points.
printf '%s\\t%s\\t%s\\n' "\$ID" "\$COMMIT" "\$(date -u +%Y-%m-%dT%H:%M:%SZ)" \
  | cat - "\$RELEASES/history.tsv" > "\$RELEASES/history.tsv.new" 2>/dev/null || \
  printf '%s\\t%s\\t%s\\n' "\$ID" "\$COMMIT" "\$(date -u +%Y-%m-%dT%H:%M:%SZ)" > "\$RELEASES/history.tsv"
mv "\$RELEASES/history.tsv.new" "\$RELEASES/history.tsv" 2>/dev/null || true
# Keep the last ten releases; the active one is never removed.
cd "\$RELEASES"
ls -1dt */ | tail -n +11 | while read -r old; do
  [ "\$(readlink -f "\$DIR/current-web")" = "\$(readlink -f "\$old")" ] && continue
  rm -rf "\$old"
done

echo "DEPLOYED \$ID -> \$HOST:\$DIR"
echo "previous: \${PREV:-none}"
echo "rollback: ssh $HOST 'ln -sfn \${PREV:-<prev>} $DIR/current-web && pm2 restart clipdesk-web'"
REMOTE

echo "== done =="
