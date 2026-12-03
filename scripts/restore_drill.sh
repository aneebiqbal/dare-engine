#!/usr/bin/env bash
# Restore drill: prove a backup restores, without touching any real database.
#
# The ONLY target is a brand-new, uniquely named database inside the isolated
# test Postgres container (default clipdesk-test-db-1, started by
# `docker compose -p clipdesk-test -f docker-compose.yml -f docker-compose.test.yml up db`).
# The script never reads DATABASE_URL, never connects to a URL, and refuses a
# container whose name does not contain "test".
#
#   scripts/restore_drill.sh [backup-file]     (default: newest in $BACKUP_DIR)
#
# Steps: verify the .sha256 checksum -> decrypt (.age / .gpg) -> gunzip ->
# psql -v ON_ERROR_STOP=1 into clipdesk_restore_drill_<stamp> -> sanity checks
# (schema_migrations, core tables, row counts) -> timing -> drop the drill
# database (KEEP_DRILL_DB=1 keeps it). Appends one line to
# $BACKUP_DIR/restore-drill.log. Exit 0 only when every check passed.
#
# Decryption keys: age uses AGE_IDENTITY (a key file); gpg uses the caller's
# keyring (GNUPGHOME).
set -euo pipefail
umask 077

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"
BACKUP_DIR="${BACKUP_DIR:-backups}"
CONTAINER="${RESTORE_CONTAINER:-clipdesk-test-db-1}"
DB_USER="${RESTORE_DB_USER:-clipdesk}"

case "$CONTAINER" in
  *test*) ;;
  *) echo "refusing: restore drills run only in an isolated test container (got '$CONTAINER')" >&2; exit 2 ;;
esac
if ! docker inspect -f '{{.State.Running}}' "$CONTAINER" 2>/dev/null | grep -q true; then
  echo "the isolated test Postgres ($CONTAINER) is not running" >&2
  exit 2
fi

FILE="${1:-}"
if [ -z "$FILE" ]; then
  FILE="$(ls -1t "$BACKUP_DIR"/clipdesk-*.sql.gz* 2>/dev/null | grep -v '\.sha256$' | head -1 || true)"
fi
[ -n "$FILE" ] && [ -f "$FILE" ] || { echo "no backup file found" >&2; exit 1; }

STAMP="$(date -u +%Y%m%dT%H%M%SZ)"
DRILL_DB="clipdesk_restore_drill_$(date -u +%Y%m%d%H%M%S)_$$"
LOG="$BACKUP_DIR/restore-drill.log"
mkdir -p "$BACKUP_DIR"
START=$(date +%s)

psql_c() { docker exec -i "$CONTAINER" psql -U "$DB_USER" -v ON_ERROR_STOP=1 "$@"; }

cleanup() {
  if [ "${KEEP_DRILL_DB:-0}" != "1" ]; then
    psql_c -d postgres -qc "DROP DATABASE IF EXISTS $DRILL_DB WITH (FORCE)" >/dev/null 2>&1 || true
  fi
}
trap cleanup EXIT

# 1. checksum
if [ -f "$FILE.sha256" ]; then
  if command -v shasum >/dev/null 2>&1; then
    (cd "$(dirname "$FILE")" && shasum -a 256 -c "$(basename "$FILE").sha256" >/dev/null)
  else
    (cd "$(dirname "$FILE")" && sha256sum -c "$(basename "$FILE").sha256" >/dev/null)
  fi
  CHECKSUM="ok"
else
  CHECKSUM="missing"
  echo "warning: no checksum file next to $FILE" >&2
fi

# 2. decrypt + decompress as a stream
decrypt() {
  case "$FILE" in
    *.age) age -d ${AGE_IDENTITY:+-i "$AGE_IDENTITY"} "$FILE" ;;
    *.gpg) gpg --batch --quiet --decrypt "$FILE" ;;
    *) cat "$FILE" ;;
  esac
}

# 3. restore into a fresh database in the isolated container
psql_c -d postgres -qc "CREATE DATABASE $DRILL_DB" >/dev/null
# pg_dump 17+ writes `SET transaction_timeout`, which a 16 server rejects;
# the setting only matters during the restore itself, so drop that one line.
decrypt | gunzip | sed '/^SET transaction_timeout = /d' | psql_c -q -d "$DRILL_DB" >/dev/null

# 4. sanity checks
read_one() { psql_c -d "$DRILL_DB" -Atc "$1"; }
MIGRATIONS="$(read_one "SELECT count(*) || ' (latest ' || max(name) || ')' FROM schema_migrations")"
TABLES="$(read_one "SELECT count(*) FROM information_schema.tables WHERE table_schema = 'public'")"
USERS="$(read_one "SELECT count(*) FROM users")"
MISSING="$(read_one "SELECT string_agg(t, ',') FROM unnest(ARRAY['users','sessions','jobs','audit_log','schema_migrations']) t WHERE to_regclass('public.' || t) IS NULL")"
ORGS="$(read_one "SELECT CASE WHEN to_regclass('public.organizations') IS NULL THEN 'n/a' ELSE (SELECT count(*)::text FROM organizations) END")"
ELAPSED=$(( $(date +%s) - START ))

STATUS="pass"
[ -z "$MISSING" ] || STATUS="fail: missing tables $MISSING"
[ "$TABLES" -gt 10 ] || STATUS="fail: only $TABLES tables restored"

LINE="$STAMP file=$(basename "$FILE") checksum=$CHECKSUM migrations=$MIGRATIONS tables=$TABLES users=$USERS organizations=$ORGS seconds=$ELAPSED result=$STATUS"
echo "$LINE" | tee -a "$LOG"
[ "$STATUS" = "pass" ]
