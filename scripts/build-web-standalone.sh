#!/usr/bin/env bash
# Build the web app for PM2/standalone serving and place static assets where
# .next/standalone/server.js expects them.
#
#   scripts/build-web-standalone.sh
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT/web"

if [ ! -d node_modules ]; then
  npm ci
else
  npm install --no-audit --no-fund
fi

# A stale `.next` (types, manifests) from a removed or renamed page fails the
# build with "File ... not found" long after the page is gone. Clear it all.
rm -rf .next
NEXT_PUBLIC_DEV_AUTH="${NEXT_PUBLIC_DEV_AUTH:-0}" npm run build

cp -R .next/static .next/standalone/.next/static
rm -rf .next/standalone/public
cp -R public .next/standalone/public
# The release manifest is read at request time from <cwd>/releases, and the
# standalone server's cwd is .next/standalone. Without this the download
# section renders the previous deploy's manifest (or nothing), because the
# download URL and checksum live only in this file.
rm -rf .next/standalone/releases
cp -R releases .next/standalone/releases

echo "standalone build ready: web/.next/standalone"
