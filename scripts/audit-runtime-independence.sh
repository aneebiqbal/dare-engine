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
