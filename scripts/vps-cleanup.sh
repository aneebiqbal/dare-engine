#!/usr/bin/env bash
# Reclaim disk on the PM2 host by removing what the cloud half never runs.
#
#   ssh <host> 'bash -s' < scripts/vps-cleanup.sh            # safe defaults
#   ssh <host> 'bash -s' -- --drop-git < scripts/vps-cleanup.sh
#
# The deployment uploads only api/, shared/, skills/, contracts/, scripts/,
# web/ and worker/clip/templates.json (see scripts/deploy-pm2.sh), so anything
# else on the server is either a leftover from an older broad sync or a build
# artifact. Nothing here deletes .env, node_modules, .venv, pm2 processes,
# databases or backups.
set -uo pipefail

DROP_GIT=0
[ "${1:-}" = "--drop-git" ] && DROP_GIT=1
DIR="${VPS_DIR:-$HOME/apps/dare-engine}"

free_kb() { df -k ~ | awk 'NR==2 {print $4}'; }
human() { numfmt --to=iec-i --suffix=B "$1"; }

before=$(free_kb)
echo "== before: $(human $((before * 1024))) free on / =="

# Release installers: 283 MB+ of DMGs the website's download buttons point at.
# Without them the landing page says "Not uploaded yet" instead of a dead link.
if [ -d "$DIR/web/public/downloads" ]; then
  du -sh "$DIR/web/public/downloads" 2>/dev/null
  rm -rf "$DIR/web/public/downloads"
fi

# Left overs from the old broad rsync: nothing here is imported at runtime.
for p in docs fixtures tests benchmarks releases desktop relay m1-render-* backup*; do
  [ -e "$DIR/$p" ] && { du -sh "$DIR/$p" 2>/dev/null; rm -rf "$DIR/$p"; }
done

# Build caches: the next deploy rebuilds the bundle anyway.
rm -rf "$DIR/web/.next/cache" 2>/dev/null || true

# Old tree backups: the deploy script already keeps three in ~/deploy-backups.
find "$HOME" -maxdepth 1 -name 'backup-dare-engine-*.tgz' -mtime +2 -print -delete 2>/dev/null | head -5

# Only with --drop-git: this host is a deploy target, not a repository. The
# deploy uploads files; nothing on the server reads git. Skipping this keeps
# `git log` available there.
if [ "$DROP_GIT" = "1" ] && [ -d "$DIR/.git" ]; then
  echo "dropping $DIR/.git"
  rm -rf "$DIR/.git"
fi

after=$(free_kb)
reclaimed=$(( after - before ))
echo "== after: $(human $((after * 1024))) free on / (reclaimed $(human $((reclaimed * 1024)))) =="
du -sh "$DIR" 2>/dev/null
