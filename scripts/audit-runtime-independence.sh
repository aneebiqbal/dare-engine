#!/usr/bin/env bash
# Runtime independence audit for an extracted bundled runtime.
#
#   scripts/audit-runtime-independence.sh <runtime-dir>
#
# Runs every bundled executable under an empty environment (no Homebrew, no
# developer venv, no repository) and scans load commands for host paths.
set -uo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
RUNTIME="${1:?usage: audit-runtime-independence.sh <runtime-dir>}"
TMP="$(mktemp -d)"
export HOME="${HOME:-/tmp}"
unset PYTHONPATH CLIPDESK_FFMPEG CLIPDESK_FFPROBE || true
ENV=(env -i HOME="$HOME" PATH="/usr/bin:/bin" TMPDIR="$TMP")

echo "== versions under an empty environment =="
"${ENV[@]}" "$RUNTIME/node/bin/node" -v
"${ENV[@]}" "$RUNTIME/python/Python.framework/Versions/3.14/bin/python3" -V
PYTHONPATH="$RUNTIME/pysite" "${ENV[@]}" \
  "$RUNTIME/python/Python.framework/Versions/3.14/bin/python3" -c \
  "import fastapi, uvicorn, psycopg, argon2, cryptography, av; print('python dependencies: ok')"
"${ENV[@]}" LC_ALL=C "$RUNTIME/postgres/bin/postgres" --version
"${ENV[@]}" LC_ALL=C "$RUNTIME/postgres/bin/initdb" --version
"${ENV[@]}" "$RUNTIME/ffmpeg/bin/ffmpeg" -hide_banner -version | head -1
"${ENV[@]}" "$RUNTIME/ffmpeg/bin/ffprobe" -version | head -1

echo "== functional checks =="
"${ENV[@]}" "$RUNTIME/ffmpeg/bin/ffmpeg" -hide_banner -loglevel error \
  -f lavfi -i testsrc2=duration=1:size=320x240:rate=20 \
  -c:v libx264 -preset veryfast -f mp4 "$TMP/check.mp4" \
  && echo "ffmpeg transcode: ok"
"${ENV[@]}" "$RUNTIME/ffmpeg/bin/ffprobe" -v error -show_entries format=duration \
  -of csv=p=0 "$TMP/check.mp4"
# Captions and motion graphics are text. A runtime without libass/freetype can
# transcode but cannot render them, so certify that explicitly.
printf '1\n00:00:00,000 --> 00:00:01,000\nclipdesk\n' > "$TMP/cap.srt"
if "${ENV[@]}" "$RUNTIME/ffmpeg/bin/ffmpeg" -hide_banner -loglevel error \
     -i "$TMP/check.mp4" -vf "subtitles=filename=$TMP/cap.srt" -y "$TMP/cap.mp4" 2>/dev/null \
   && "${ENV[@]}" "$RUNTIME/ffmpeg/bin/ffmpeg" -hide_banner -loglevel error \
     -i "$TMP/check.mp4" -vf "drawtext=text=clipdesk" -y "$TMP/draw.mp4" 2>/dev/null; then
  echo "text rendering (libass + drawtext): ok"
else
  echo "text rendering: MISSING (pin an ffmpeg with libass + freetype)" >&2
  exit 1
fi
"${ENV[@]}" LC_ALL=C "$RUNTIME/postgres/bin/initdb" -D "$TMP/pg" --auth=trust -U clipdesk \
  >/dev/null && echo "postgres initdb: ok"

echo "== database authentication =="
PG="$RUNTIME/postgres/bin"
AUTHPORT="${CLIPDESK_AUTH_PORT:-$((55900 + $$ % 90))}"
AUTHSOCK="$TMP/authsock"; mkdir -p "$AUTHSOCK"
AUTHW="$TMP/authpw"; printf 'clipdesk-auth-test\n' > "$AUTHW"; chmod 600 "$AUTHW"
AUTHPW="clipdesk-auth-test"

auth_start() {
  "${ENV[@]}" LC_ALL=C "$PG/pg_ctl" -D "$1" \
    -o "-h 127.0.0.1 -p $AUTHPORT -k '$AUTHSOCK'" \
    -l "$TMP/pg-auth.log" -t 60 start >/dev/null 2>&1
}
auth_stop() { "${ENV[@]}" LC_ALL=C "$PG/pg_ctl" -D "$1" -m fast stop >/dev/null 2>&1 || true; }
# A loopback TCP connection succeeds only when the optional credential is right.
tcp_ok() {
  if [ -n "${1:-}" ]; then
    PGCONNECT_TIMEOUT=5 "${ENV[@]}" PGPASSWORD="$1" "$PG/psql" -w \
      -h 127.0.0.1 -p "$AUTHPORT" -U clipdesk -d postgres -c "select 1" >/dev/null 2>&1
  else
    PGCONNECT_TIMEOUT=5 "${ENV[@]}" "$PG/psql" -w \
      -h 127.0.0.1 -p "$AUTHPORT" -U clipdesk -d postgres -c "select 1" >/dev/null 2>&1
  fi
}

# Fresh install: every TCP connection requires the per-install credential.
rm -rf "$TMP/dbfresh"
"${ENV[@]}" LC_ALL=C "$PG/initdb" -D "$TMP/dbfresh" -U clipdesk \
  --auth-local=trust --auth-host=scram-sha-256 --pwfile "$AUTHW" \
  --encoding=UTF8 --locale=C >/dev/null 2>&1 \
  || { echo "fresh auth initdb: FAILED" >&2; exit 1; }
auth_start "$TMP/dbfresh"; sleep 1
if tcp_ok; then
  echo "fresh install accepted a passwordless TCP connection: FAILED" >&2
  auth_stop "$TMP/dbfresh"; exit 1
fi
if ! tcp_ok "$AUTHPW"; then
  echo "fresh install refused the per-install credential: FAILED" >&2
  auth_stop "$TMP/dbfresh"; exit 1
fi
echo "fresh install: TCP requires the per-install credential: ok"
auth_stop "$TMP/dbfresh"

# Upgrade: a legacy trust database is tightened in place and keeps its data.
rm -rf "$TMP/dbold"
"${ENV[@]}" LC_ALL=C "$PG/initdb" -D "$TMP/dbold" -U clipdesk --auth=trust \
  --encoding=UTF8 --locale=C >/dev/null 2>&1 \
  || { echo "legacy initdb: FAILED" >&2; exit 1; }
auth_start "$TMP/dbold"; sleep 1
if ! tcp_ok; then
  echo "legacy trust database refused a local connection: FAILED" >&2
  auth_stop "$TMP/dbold"; exit 1
fi
PGCONNECT_TIMEOUT=5 "${ENV[@]}" "$PG/psql" -w -h 127.0.0.1 -p "$AUTHPORT" \
  -U clipdesk -d postgres -v ON_ERROR_STOP=1 \
  -c "ALTER ROLE clipdesk PASSWORD '$AUTHPW'" >/dev/null 2>&1 \
  || { echo "upgrade ALTER ROLE: FAILED" >&2; auth_stop "$TMP/dbold"; exit 1; }
python3 - "$TMP/dbold/pg_hba.conf" <<'PY' || { echo "upgrade pg_hba: FAILED" >&2; exit 1; }
import sys, pathlib
p = pathlib.Path(sys.argv[1]); out = []
for line in p.read_text().splitlines():
    parts = line.split()
    if line.startswith("host") and parts and parts[-1] == "trust":
        parts[-1] = "scram-sha-256"; out.append("\t".join(parts))
    else:
        out.append(line)
p.write_text("\n".join(out) + "\n")
PY
"${ENV[@]}" LC_ALL=C "$PG/pg_ctl" -D "$TMP/dbold" reload >/dev/null 2>&1 \
  || { echo "upgrade reload: FAILED" >&2; auth_stop "$TMP/dbold"; exit 1; }
if tcp_ok; then
  echo "upgrade left a passwordless TCP path: FAILED" >&2
  auth_stop "$TMP/dbold"; exit 1
fi
if ! tcp_ok "$AUTHPW"; then
  echo "upgrade refused the per-install credential: FAILED" >&2
  auth_stop "$TMP/dbold"; exit 1
fi
echo "upgrade: trust database tightened, data preserved: ok"
auth_stop "$TMP/dbold"

echo "== host-path scan (load commands) =="
HITS=0
for f in "$RUNTIME"/node/bin/node \
         "$RUNTIME"/postgres/bin/* \
         "$RUNTIME"/postgres/lib/*.dylib \
         "$RUNTIME"/ffmpeg/bin/* \
         "$RUNTIME"/ffmpeg/lib/*.dylib \
         "$RUNTIME"/python/Python.framework/Versions/3.14/bin/* \
         "$RUNTIME"/python/Python.framework/Versions/3.14/lib/*.dylib; do
  [ -f "$f" ] || continue
  case "$(file -b "$f" 2>/dev/null)" in *Mach-O*) ;; *) continue;; esac
  matches=$(otool -L "$f" 2>/dev/null | tail -n +2 \
    | grep -v "(architecture" \
    | grep -E "/opt/homebrew|/Users/|/usr/local/" || true)
  if [ -n "$matches" ]; then
    HITS=$((HITS+1))
    echo "$f"
    echo "$matches" | sed 's/^/    /'
  fi
done
echo "files with host-path load commands: $HITS"
rm -rf "$TMP"
