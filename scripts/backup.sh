#!/usr/bin/env bash
# Back up the database to a timestamped, gzip-compressed (optionally
# encrypted) file with a SHA-256 checksum.
#
# The connection string never appears on a command line (where `ps` shows it):
# the URL is read from the environment or .env by a short Python helper, which
# writes the password into a private PGPASSFILE (mode 600, removed on exit) and
# hands pg_dump only the non-secret libpq variables (PGHOST, PGUSER, ...).
#
# Where the database is (first match):
#   PGSERVICE                    use a pg_service.conf entry as-is
#   BACKUP_DATABASE_URL          explicit URL (environment only)
#   DATABASE_URL_DIRECT / DATABASE_URL   environment, then .env
#   otherwise                    `docker compose exec db pg_dump` (local stack)
#
# Encryption (first available):
#   BACKUP_AGE_RECIPIENT + `age`         -> .sql.gz.age
#   BACKUP_GPG_RECIPIENT + `gpg`         -> .sql.gz.gpg
#   BACKUP_REQUIRE_ENCRYPTION=1 and neither -> refuse (exit 3)
#   otherwise plain .sql.gz, with a warning
#
# Other knobs: BACKUP_DIR (default ./backups), BACKUP_KEEP=N (prune older).
# Restore drill: scripts/restore_drill.sh (isolated test Postgres only).
set -euo pipefail
umask 077

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"
OUT_DIR="${BACKUP_DIR:-backups}"
mkdir -p "$OUT_DIR"
chmod 700 "$OUT_DIR" 2>/dev/null || true

WORK="$(mktemp -d)"
cleanup() { rm -rf "$WORK"; }
trap cleanup EXIT INT TERM

STAMP="$(date -u +%Y%m%dT%H%M%SZ)"
BASE="$OUT_DIR/clipdesk-${STAMP}.sql.gz"

# --- pick the encryption step ---------------------------------------------
ENCRYPT="none"
if [ -n "${BACKUP_AGE_RECIPIENT:-}" ] && command -v age >/dev/null 2>&1; then
  ENCRYPT="age"; OUT="$BASE.age"
elif [ -n "${BACKUP_GPG_RECIPIENT:-}" ] && command -v gpg >/dev/null 2>&1; then
  ENCRYPT="gpg"; OUT="$BASE.gpg"
else
  OUT="$BASE"
  if [ "${BACKUP_REQUIRE_ENCRYPTION:-0}" = "1" ]; then
    echo "BACKUP_REQUIRE_ENCRYPTION=1 but no usable BACKUP_AGE_RECIPIENT/age or BACKUP_GPG_RECIPIENT/gpg." >&2
    exit 3
  fi
  echo "warning: writing an UNENCRYPTED backup; set BACKUP_AGE_RECIPIENT or BACKUP_GPG_RECIPIENT." >&2
fi

encrypt() {
  case "$ENCRYPT" in
    age) age -r "$BACKUP_AGE_RECIPIENT" ;;
    gpg) gpg --batch --yes --trust-model always --encrypt --recipient "$BACKUP_GPG_RECIPIENT" ;;
    *) cat ;;
  esac
}

# --- resolve the connection without exposing it ----------------------------
dump_cmd=""
if [ -n "${PGSERVICE:-}" ] && command -v pg_dump >/dev/null 2>&1; then
  dump_cmd="libpq"
else
  URL="${BACKUP_DATABASE_URL:-${DATABASE_URL_DIRECT:-${DATABASE_URL:-}}}"
  if [ -z "$URL" ] && [ -f .env ]; then
    URL="$(grep -E '^DATABASE_URL_DIRECT=' .env | tail -1 | cut -d= -f2- || true)"
    [ -n "$URL" ] || URL="$(grep -E '^DATABASE_URL=' .env | tail -1 | cut -d= -f2- || true)"
  fi
  if [ -n "$URL" ] && command -v pg_dump >/dev/null 2>&1; then
    # The URL travels through the environment of one python3 process (not its
    # argv). It prints shell assignments for the non-secret parts and writes
    # the password to a private passfile.
    ENV_FILE="$WORK/libpq.env"
    BACKUP_URL_IN="$URL" PASSFILE_OUT="$WORK/pgpass" python3 - > "$ENV_FILE" <<'PY'
import os, shlex, urllib.parse
u = urllib.parse.urlsplit(os.environ["BACKUP_URL_IN"])
if u.scheme not in ("postgres", "postgresql"):
    raise SystemExit("unsupported database URL scheme")
q = dict(urllib.parse.parse_qsl(u.query))
host = u.hostname or "localhost"
port = str(u.port or 5432)
user = urllib.parse.unquote(u.username or "")
db = urllib.parse.unquote(u.path.lstrip("/")) or user
pw = urllib.parse.unquote(u.password or "")
def esc(v):  # .pgpass escaping
    return v.replace("\\", "\\\\").replace(":", "\\:")
path = os.environ["PASSFILE_OUT"]
fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
with os.fdopen(fd, "w") as fh:
    fh.write(f"{esc(host)}:{port}:{esc(db)}:{esc(user)}:{esc(pw)}\n")
out = {"PGHOST": host, "PGPORT": port, "PGUSER": user, "PGDATABASE": db,
       "PGPASSFILE": path}
for key, var in (("sslmode", "PGSSLMODE"), ("sslrootcert", "PGSSLROOTCERT"),
                 ("channel_binding", "PGCHANNELBINDING"), ("options", "PGOPTIONS")):
    if q.get(key):
        out[var] = q[key]
for k, v in out.items():
    print(f"export {k}={shlex.quote(v)}")
PY
    unset URL
    # shellcheck disable=SC1090
    . "$ENV_FILE"
    dump_cmd="libpq"
  elif docker compose ps db --format '{{.State}}' 2>/dev/null | grep -q running; then
    dump_cmd="compose"
  else
    echo "No database connection found (PGSERVICE, BACKUP_DATABASE_URL, DATABASE_URL_DIRECT) and no running db container." >&2
    exit 1
  fi
fi

# --- dump -> gzip -> (encrypt) -> file ---------------------------------------
TMP_OUT="$WORK/out"
if [ "$dump_cmd" = "libpq" ]; then
  pg_dump --no-owner --no-privileges | gzip | encrypt > "$TMP_OUT"
else
  docker compose exec -T db sh -c \
    'pg_dump --no-owner --no-privileges -U "$POSTGRES_USER" "$POSTGRES_DB"' | gzip | encrypt > "$TMP_OUT"
fi
mv "$TMP_OUT" "$OUT"
chmod 600 "$OUT"

if command -v shasum >/dev/null 2>&1; then
  (cd "$(dirname "$OUT")" && shasum -a 256 "$(basename "$OUT")") > "$OUT.sha256"
else
  (cd "$(dirname "$OUT")" && sha256sum "$(basename "$OUT")") > "$OUT.sha256"
fi
chmod 600 "$OUT.sha256"

echo "wrote $OUT ($(du -h "$OUT" | cut -f1), encryption: $ENCRYPT)"

if [ -n "${BACKUP_KEEP:-}" ]; then
  # Keep the newest N backups (and their checksums).
  ls -1t "$OUT_DIR"/clipdesk-*.sql.gz* 2>/dev/null | grep -v '\.sha256$' \
    | tail -n +"$((BACKUP_KEEP + 1))" | while read -r old; do
      rm -f -- "$old" "$old.sha256"
    done
fi
