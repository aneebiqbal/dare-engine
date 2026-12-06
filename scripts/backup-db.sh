#!/usr/bin/env bash
# Nightly backup of the production Clipdesk database, run on the VPS by cron:
#
#   23 3 * * * $HOME/apps/dare-engine/scripts/backup-db.sh >> $HOME/apps/dare-engine/backups/nightly/backup.log 2>&1
#
# Until 2026-12-06 the only scheduled dump on the host was another
# application's database (~/pgbackups, relay_local); creator content had no
# recurring backup. Each dump is checked readable with pg_restore --list and
# gets a SHA-256 next to it. Dumps older than KEEP_DAYS are removed.
set -euo pipefail
APP_DIR="${APP_DIR:-$HOME/apps/dare-engine}"
OUT="${BACKUP_DIR:-$APP_DIR/backups/nightly}"
KEEP_DAYS="${KEEP_DAYS:-14}"
PG_BIN="${PG_BIN:-/usr/lib/postgresql/16/bin}"

cd "$APP_DIR"
set -a
# shellcheck disable=SC1091
. ./.env
set +a
URL="${DATABASE_URL_DIRECT:-${DATABASE_URL:?DATABASE_URL is not set in .env}}"
# psycopg-style URLs ("postgresql+psycopg://") are not libpq URLs.
URL="${URL/postgresql+psycopg:/postgresql:}"

mkdir -p "$OUT"
stamp="$(date -u +%Y%m%dT%H%M%SZ)"
file="$OUT/clipdesk-$stamp.dump"
"$PG_BIN/pg_dump" -Fc --no-owner "$URL" > "$file.partial"
"$PG_BIN/pg_restore" --list "$file.partial" > /dev/null
mv "$file.partial" "$file"
sha256sum "$file" > "$file.sha256"
find "$OUT" -name 'clipdesk-*.dump*' -mtime +"$KEEP_DAYS" -delete
echo "$(date -u +%FT%TZ) ok $(du -h "$file" | cut -f1) $file"
