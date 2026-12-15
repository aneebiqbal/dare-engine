#!/usr/bin/env bash
# Build the bundled FFmpeg from source with only the libraries Clipdesk uses.
#
# Why source, not a bottle: Homebrew's default ffmpeg (9.x) is built without
# libass and freetype, so it cannot burn captions or motion graphics, and the
# full ffmpeg@7 dependency tree (X11, GLib, gnutls, tesseract, …) hangs dyld on
# this machine. A minimal build keeps the text filters and a small, auditable
# dependency closure.
#
#   scripts/build-ffmpeg-runtime.sh DIST WORK ARCH
#
# DIST is desktop/runtime-dist (the script writes DIST/runtime/ffmpeg). The
# source tarball is pinned by version and SHA-256.
set -euo pipefail

DIST="${1:?dist directory}"
WORK="${2:?work directory}"
ARCH="${3:-arm64}"
VERSION="7.1.1"
SHA256="733984395e0dbbe5c046abda2dc49a5544e7e0e1e2366bba849222ae9e3a03b1"
SRC="ffmpeg-${VERSION}"
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
PKG_CONFIG_PATH="/opt/homebrew/lib/pkgconfig:/opt/homebrew/share/pkgconfig"

log() { printf '\033[1m[ffmpeg]\033[0m %s\n' "$*"; }

mkdir -p "$WORK/ffsrc" "$DIST/runtime/ffmpeg"
if [ ! -x "$DIST/runtime/ffmpeg/bin/ffmpeg" ]; then
  cd "$WORK/ffsrc"
  if [ ! -f "${SRC}.tar.xz" ]; then
    log "downloading ffmpeg ${VERSION}"
    curl -fsSL --retry 5 --retry-all-errors -m 900 \
      -o "${SRC}.tar.xz" "https://ffmpeg.org/releases/${SRC}.tar.xz"
  fi
  echo "$SHA256  ${SRC}.tar.xz" | shasum -a 256 -c -
  rm -rf "$SRC" && tar xf "${SRC}.tar.xz"
  cd "$SRC"
  log "configuring (minimal: x264, x265, vpx, opus, dav1d, libass, freetype)"
  PKG_CONFIG_PATH="$PKG_CONFIG_PATH" ./configure \
    --prefix="$DIST/runtime/ffmpeg" \
    --enable-gpl --enable-version3 --enable-pthreads \
    --enable-shared --disable-static \
    --enable-libx264 --enable-libx265 --enable-libvpx --enable-libopus \
    --enable-libdav1d \
    --enable-libass --enable-libfreetype --enable-fontconfig \
    --enable-libharfbuzz --enable-libfribidi \
    --enable-videotoolbox --enable-audiotoolbox \
    --disable-libxcb --disable-xlib --disable-frei0r --disable-sdl2 \
    --disable-libbluray --disable-gnutls --disable-libssh --disable-librist \
    --disable-libwebp --disable-libtesseract --disable-libaribb24 \
    --disable-libjxl --disable-libzmq --disable-libzimg --disable-libvmaf \
    --disable-libtheora --disable-libvorbis --disable-libvidstab \
    --disable-librubberband --disable-libsnappy --disable-libsrt \
    --disable-libxvid --disable-libaom --disable-libopencore-amrnb \
    --disable-libopencore-amrwb --disable-libopenjpeg --disable-libspeex \
    --disable-libsoxr --disable-librav1e --disable-libxml2 --disable-libmp3lame \
    --disable-ffplay --disable-debug --disable-doc
  log "building"
  make -j"$(sysctl -n hw.ncpu)"
  make install
fi

log "rebasing the mach-o tree"
python3 "$ROOT/scripts/bundle-macho-tree.py" "$DIST/runtime/ffmpeg"

log "verifying the bundled binary"
"$DIST/runtime/ffmpeg/bin/ffmpeg" -hide_banner -loglevel error -y \
  -f lavfi -i testsrc2=duration=1:size=320x240:rate=20 \
  -c:v libx264 -preset veryfast -f mp4 "$WORK/ffcheck.mp4"
"$DIST/runtime/ffmpeg/bin/ffprobe" -v error -show_entries format=duration \
  -of csv=p=0 "$WORK/ffcheck.mp4" | grep -q .
# Captions and motion graphics are text. Fail here rather than ship a package
# whose exports silently lose every caption.
# Captured once: `grep -q` on a pipe would exit early, SIGPIPE ffmpeg, and
# `pipefail` would turn a present filter into a false "missing".
FILTERS="$("$DIST/runtime/ffmpeg/bin/ffmpeg" -hide_banner -filters 2>/dev/null)"
for filter_name in drawtext subtitles ass overlay drawbox; do
  if ! printf '%s' "$FILTERS" | grep -w "$filter_name" >/dev/null; then
    echo "bundled ffmpeg is missing the '$filter_name' filter" >&2
    exit 1
  fi
done
FFMPEG_VERSION="$("$DIST/runtime/ffmpeg/bin/ffmpeg" -version | head -1 | awk '{print $3}')"
log "ffmpeg $FFMPEG_VERSION ok"

# --- licence distribution --------------------------------------------------
# FFmpeg is LGPL-2.1-or-later with GPL-2.0 components (libx264 and libx265 are
# GPL). Shipping the binaries without the licence texts and a source offer is a
# distribution violation, and the docs claimed both were in the bundle when
# neither was. The texts come from the same pinned tarball as the binary.
SRC_DIR="$WORK/ffsrc/$SRC"
if [ ! -f "$SRC_DIR/LICENSE.md" ]; then
  log "fetching the pinned source tarball for the licence texts"
  mkdir -p "$WORK/ffsrc"
  cd "$WORK/ffsrc"
  if [ ! -f "${SRC}.tar.xz" ]; then
    curl -fsSL --retry 5 --retry-all-errors -m 900 \
      -o "${SRC}.tar.xz" "https://ffmpeg.org/releases/${SRC}.tar.xz"
  fi
  echo "$SHA256  ${SRC}.tar.xz" | shasum -a 256 -c -
  rm -rf "$SRC"
  tar xf "${SRC}.tar.xz" --wildcards "${SRC}/LICENSE.md" "${SRC}/COPYING.*" 2>/dev/null \
    || tar xf "${SRC}.tar.xz"
  cd "$ROOT"
fi
for licence in LICENSE.md COPYING.GPLv2 COPYING.GPLv3 COPYING.LGPLv2.1 COPYING.LGPLv3; do
  if [ -f "$SRC_DIR/$licence" ]; then
    cp -f "$SRC_DIR/$licence" "$DIST/runtime/ffmpeg/$licence"
  fi
done
cat > "$DIST/runtime/ffmpeg/SOURCE_OFFER.md" <<EOF
# FFmpeg source offer

This bundle contains FFmpeg ${VERSION}, built from source with GPL-2.0
components (libx264, libx265). The corresponding source code is available at
https://ffmpeg.org/releases/${SRC}.tar.xz (SHA-256 ${SHA256}) and on request
from the distributor. The GPL and LGPL licence texts are the COPYING.* files
next to this note.
EOF
for required in LICENSE.md COPYING.GPLv2 COPYING.LGPLv2.1 SOURCE_OFFER.md; do
  if [ ! -f "$DIST/runtime/ffmpeg/$required" ]; then
    echo "bundled ffmpeg is missing its licence text: $required" >&2
    exit 1
  fi
done
log "ffmpeg licence texts and source offer recorded"

# Portability gate: the bundle must run on a machine without Homebrew. An
# absolute /opt/homebrew or /usr/local reference means a dependency closure was
# copied without its own dependencies (libfreetype -> libbrotlidec ->
# libbrotlicommon), so the app only starts where Homebrew happens to be
# installed.
if [ -z "${CLIPDESK_ALLOW_HOMEBREW_REFS:-}" ]; then
  leaked=0
  for f in "$DIST/runtime/ffmpeg/bin/"* "$DIST/runtime/ffmpeg/lib/"*.dylib; do
    if otool -L "$f" 2>/dev/null | grep -qE '/opt/homebrew|/usr/local/Cellar'; then
      echo "bundled ffmpeg still references the build prefix: $f" >&2
      leaked=1
    fi
  done
  if [ "$leaked" -ne 0 ]; then
    echo "bundled ffmpeg is not portable; refusing to ship it" >&2
    exit 1
  fi
fi
log "bundled ffmpeg is portable (no build-prefix references)"
