#!/usr/bin/env bash
# Deploy the cloud half to the PM2 host (no Docker required).
#
#   VPS_HOST=deploy@162.35.45.37 VPS_DIR=~/apps/dare-engine scripts/deploy-pm2.sh
#
# The same script runs from GitHub Actions on every merge to main and by hand,
# so the automated path is never a second, drift-prone procedure.
#
# Safe by design:
#   - refuses a dirty tree, and refuses when local main is behind origin/main
#     (a merge that is not fully pushed never deploys)
#   - backs up the current tree on the server before touching it, keeps three,
#     and restores automatically if the health check fails
#   - uploads only the cloud paths, so docs, screenshots, tests, benchmarks,
#     desktop shell, release binaries and the 569 MB downloads folder never
#     reach the VPS
#   - rebuilds the web bundle on the server and reloads PM2 (zero-downtime)
set -euo pipefail

# Absolute path: it is passed to rsync and tar on the server, where a bare "~"
# would not expand inside quotes. Override for another host with VPS_DIR.
HOST="${VPS_HOST:-deploy@162.35.45.37}"
DIR="${VPS_DIR:-/home/deploy/apps/dare-engine}"
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"

DRY_RUN=0
[ "${1:-}" = "--dry-run" ] && DRY_RUN=1

SSH_OPTS=(-o ConnectTimeout=10 -o BatchMode=yes -o StrictHostKeyChecking=accept-new)
if [ -n "${VPS_SSH_KEY:-}" ]; then
  # Accept either a path to a private key (local runs) or the key material
  # itself (CI passes the repository secret straight through).
  case "$VPS_SSH_KEY" in
    -----BEGIN*)
      KEY_FILE="$(mktemp)"
      chmod 600 "$KEY_FILE"
      printf '%s\n' "$VPS_SSH_KEY" > "$KEY_FILE"
      SSH_OPTS=(-i "$KEY_FILE" "${SSH_OPTS[@]}")
      ;;
    *)
      SSH_OPTS=(-i "$VPS_SSH_KEY" "${SSH_OPTS[@]}")
      ;;
  esac
fi
export RSYNC_RSH="ssh ${SSH_OPTS[*]}"

# What the cloud half actually needs. Everything else stays off the VPS.
DIRS=(api shared skills contracts scripts web)
FILES=(worker/clip/templates.json ecosystem.config.cjs)
EXCLUDES=(--exclude 'node_modules' --exclude '.next' --exclude '.venv'
          --exclude 'public/downloads' --exclude '*.pyc' --exclude '__pycache__'
          --exclude '.DS_Store')
# `web/releases/manifest.json` is NOT excluded: it holds the public download
# URL and checksum the landing page renders, and it is the only copy of them.
# (Each item is rsync'd with a trailing slash, so the transfer root is the item
# itself; an unanchored 'releases' here would drop web/releases and the landing
# page would keep showing a previous deploy's manifest.)

echo "== preflight =="
if ! git diff --quiet || [ -n "$(git status --porcelain --untracked-files=no)" ]; then
  echo "refusing: uncommitted changes in the working tree" >&2
  exit 1
fi
if ! git diff --quiet --cached; then
  echo "refusing: staged but uncommitted changes" >&2
  exit 1
fi
git fetch --quiet origin main 2>/dev/null || true
LOCAL="$(git rev-parse HEAD)"
REMOTE="$(git rev-parse origin/main 2>/dev/null || echo "")"
# CI deploys the commit it certified, which may be one or two commits behind a
# busy main; it must still be on main, and the workflow refuses to move the
# host backwards (.github/workflows/deploy-vps.yml).
if [ -n "${CLIPDESK_CERTIFIED_SHA:-}" ]; then
  if [ "$LOCAL" != "$(git rev-parse "$CLIPDESK_CERTIFIED_SHA")" ] \
     || ! git merge-base --is-ancestor "$LOCAL" "$REMOTE"; then
    echo "refusing: $LOCAL is not the certified commit on origin/main" >&2
    exit 1
  fi
  REMOTE="$LOCAL"
fi
if [ -n "$REMOTE" ] && [ "$LOCAL" != "$REMOTE" ]; then
  # Opt-in only: the owner may authorize a deploy while GitHub credentials are
  # unavailable. CI never sets this, so the automated path stays gated on a push.
  if [ "${CLIPDESK_ALLOW_UNPUSHED:-0}" = "1" ]; then
    echo "WARNING: deploying $LOCAL which is NOT origin/main ($REMOTE)." >&2
    echo "         GitHub CI has not seen this commit; the automated deploy" >&2
    echo "         cannot be used to verify it." >&2
  else
    echo "refusing: local $LOCAL is not origin/main ($REMOTE); push first" >&2
    exit 1
  fi
fi
# Same proof as deploy-release.sh. Inside the gated workflow the CI run that
# triggered it is the proof (CLIPDESK_CERTIFIED_SHA); by hand, a successful CI
# run for this exact commit is required, or a named emergency reason that is
# recorded on the release. On 2026-12-06 this script shipped an uncertified
# main head by hand because only deploy-release.sh carried the check.
UNCERTIFIED_REASON="${DEPLOY_UNCERTIFIED_REASON:-}"
if [ -z "${CLIPDESK_CERTIFIED_SHA:-}" ] && [ "$DRY_RUN" != "1" ]; then
  if command -v gh >/dev/null 2>&1; then
    CI_STATE="$(gh run list -w CI --commit "$LOCAL" --json conclusion \
      --jq '[.[].conclusion] | if index("success") then "success" elif length == 0 then "no CI run" else (.[0] | if . == "" then "in_progress" else . end) end' 2>/dev/null || echo unknown)"
  else
    CI_STATE="unknown (gh not installed)"
  fi
  if [ "$CI_STATE" != "success" ]; then
    if [ -z "$UNCERTIFIED_REASON" ]; then
      echo "refusing: CI has not passed for $LOCAL (state: $CI_STATE)." >&2
      echo "Push to main and let 'Deploy to VPS' ship it, or set" >&2
      echo "DEPLOY_UNCERTIFIED_REASON='<why this cannot wait>' for an emergency." >&2
      exit 6
    fi
    echo "WARNING: deploying uncertified $LOCAL: $UNCERTIFIED_REASON" >&2
  fi
fi
# Quoted into the remote shell below: no quotes, backslashes or expansions.
SAFE_REASON="$(printf %s "$UNCERTIFIED_REASON" | tr -d "'\"\\\\\$\`")"
ssh "${SSH_OPTS[@]}" "$HOST" true || { echo "cannot reach $HOST" >&2; exit 4; }
echo "commit $LOCAL -> $HOST:$DIR"

upload() {
  local item="$1"
  if [ -d "$item" ]; then
    # Trailing slash: contents land inside the existing directory, and
    # --delete keeps each synced subtree exact without touching anything else.
    rsync -az --delete "${EXCLUDES[@]}" "$item/" "$HOST:$DIR/$item/"
  else
    rsync -az "${EXCLUDES[@]}" "$item" "$HOST:$DIR/$item"
  fi
}

if [ "$DRY_RUN" = "1" ]; then
  echo "== dry run: nothing uploaded =="
  local_slash=()
  for d in "${DIRS[@]}"; do local_slash+=("$d/"); done
  rsync -azn --itemize-changes "${EXCLUDES[@]}" "${local_slash[@]}" "$HOST:$DIR/" | head -40
  rsync -azn --itemize-changes "${EXCLUDES[@]}" "${FILES[@]}" "$HOST:$DIR/" | head -20
  exit 0
fi

echo "== backup (server) =="
ssh "${SSH_OPTS[@]}" "$HOST" "set -e; mkdir -p ~/deploy-backups; \
  ts=\$(date -u +%Y%m%dT%H%M%SZ); \
  tar czf \"\$HOME/deploy-backups/tree-\$ts.tgz\" -C \"$(dirname "$DIR")\" \
    --exclude node_modules --exclude .next --exclude .venv --exclude public/downloads \
    --exclude .git --warning=no-file-changed \
    \"$(basename "$DIR")\"; \
  ls -t \$HOME/deploy-backups/*.tgz | tail -n +4 | xargs -r rm -f; \
  ls -t \$HOME/deploy-backups/*.tgz | head -1"

echo "== upload =="
for d in "${DIRS[@]}"; do upload "$d"; done
for f in "${FILES[@]}"; do upload "$f"; done
# The API reports this as its commit (/healthz/runtime, api/app/build_info.py).
ssh "${SSH_OPTS[@]}" "$HOST" "printf '%s\\n' '$LOCAL' > '$DIR/api/RELEASE'"

echo "== build + roll out =="
# PM2 serves `current-web` (a release symlink), not `web/.next/standalone`.
# Building in place and reloading without swapping that symlink leaves the
# previous release live — that is what kept Dec-5 pages up after a main deploy.
COMMIT="$(git rev-parse --short HEAD)"
ssh "${SSH_OPTS[@]}" "$HOST" "set -e; cd '$DIR'
  scripts/setup-pm2.sh | tail -1
  scripts/build-web-standalone.sh | tail -1
  BUILT=\"\$PWD/web/.next/standalone\"
  test -f \"\$BUILT/server.js\"
  printf '%s\\n' '$COMMIT' > \"\$BUILT/.release-commit\"
  ID=\"\$(date -u +%Y%m%dT%H%M%SZ)-$COMMIT\"
  STAGE=\"\$PWD/releases/\$ID\"
  mkdir -p \"\$STAGE/web/.next\"
  rm -rf \"\$STAGE/web/.next/standalone\"
  cp -a \"\$BUILT\" \"\$STAGE/web/.next/standalone\"
  if [ -n '$SAFE_REASON' ]; then printf '%s\\n' '$SAFE_REASON' > \"\$STAGE/UNCERTIFIED\"; fi
  PREV=\$(readlink -f current-web || true)
  ln -sfn \"\$STAGE/web/.next/standalone\" current-web
  pm2 restart clipdesk-web >/dev/null
  pm2 reload ecosystem.config.cjs | tail -2
  sleep 8
  if ! curl -fsS -o /dev/null http://127.0.0.1:3100/signin; then
    echo \"WEB HEALTH FAILED — restoring previous current-web\" >&2
    if [ -n \"\$PREV\" ]; then ln -sfn \"\$PREV\" current-web; pm2 restart clipdesk-web >/dev/null; fi
    exit 7
  fi
  curl -fsS http://127.0.0.1:8000/healthz >/dev/null
  curl -fsS http://127.0.0.1:8000/healthz/ready >/dev/null
  curl -fsS -o /dev/null http://127.0.0.1:3100/api/health
  echo \"current-web -> \$(readlink -f current-web) BUILD_ID=\$(cat current-web/.next/BUILD_ID)\""
RC=$?

if [ "$RC" -ne 0 ]; then
  echo "HEALTH FAILED — restoring the previous tree" >&2
  ssh "${SSH_OPTS[@]}" "$HOST" "set -e; latest=\$(ls -t \$HOME/deploy-backups/*.tgz | head -1); \
    tar xzf \"\$latest\" -C '$(dirname "$DIR")'; cd '$DIR'; pm2 reload ecosystem.config.cjs | tail -2"
  exit "$RC"
fi

echo "== space =="
ssh "${SSH_OPTS[@]}" "$HOST" "df -h ~ | tail -1; du -sh '$DIR' 2>/dev/null | cut -f1"
echo "== deployed $(git rev-parse --short HEAD) to $HOST:$DIR =="
