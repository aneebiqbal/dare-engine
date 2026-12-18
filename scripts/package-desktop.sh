#!/usr/bin/env bash
# Build a self-contained Clipdesk desktop runtime.
#
#   scripts/package-desktop.sh
#
# Produces desktop/runtime-dist/{app,runtime,web-standalone}, adds the Tauri
# resource mapping, builds the .app/.dmg, and verifies each bundled runtime.
# No Docker, no repository-relative paths, no host interpreter required at run
# time. Outputs are gitignored; only the manifest is meant for review.
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
DIST="$ROOT/desktop/runtime-dist"
# Both supported Mac architectures. Homebrew no longer ships Intel macOS
# bottles, so the x86_64 runtime comes from universal/Intel builds instead.
ARCH="${CLIPDESK_PACKAGE_ARCH:-arm64}"
RUST_TARGET="aarch64-apple-darwin"
[ "$ARCH" = "x86_64" ] && RUST_TARGET="x86_64-apple-darwin"
TAG="${CLIPDESK_PACKAGE_TAG:-arm64_tahoe}"
WORK="${CLIPDESK_PACKAGE_WORK:-/private/var/folders/m_/fv6fjwk9751_3_tknv5ff7ww0000gn/T/opencode/c9package}"
NODE_VERSION="24.15.0"
PYTHON_VERSION="3.14.6"
NODE_ARCH="arm64"
[ "$ARCH" = "x86_64" ] && NODE_ARCH="x64"
POSTGRESAPP_DMG="Postgres-3.0-19.dmg"
POSTGRESAPP_URL="https://github.com/PostgresApp/PostgresApp/releases/download/v3.0/Postgres-3.0-19.dmg"
FFMPEG_INTEL_URL="https://www.osxexperts.net/ffmpeg80intel.zip"

log() { printf '\033[1m[package]\033[0m %s\n' "$*"; }

rm -rf "$DIST"
mkdir -p "$DIST/app" "$DIST/runtime" "$WORK"
export HOMEBREW_NO_AUTO_UPDATE=1 HOMEBREW_NO_INSTALL_CLEANUP=1

# --- 1. frontend ------------------------------------------------------------
log "building production frontend"
if [ "${CLIPDESK_PACKAGE_DEV_AUTH:-0}" = "1" ]; then
  (cd "$ROOT/web" && NEXT_PUBLIC_DEV_AUTH=1 npm run build >/dev/null)
else
  (cd "$ROOT/web" && NEXT_PUBLIC_DEV_AUTH=0 npm run build >/dev/null)
fi
bash "$ROOT/scripts/build-web-standalone.sh" >/dev/null
cp -R "$ROOT/web/.next/standalone" "$DIST/web-standalone"

# --- 2. application code ----------------------------------------------------
log "copying application code"
cp -R "$ROOT/api" "$ROOT/worker" "$ROOT/shared" "$ROOT/skills" "$ROOT/contracts" "$DIST/app/"
# A public binary ships no development fixtures, bytecode or sample data: they
# are dead weight, and a recorded LLM reply or sample research set is exactly
# the kind of file that must never reach a stranger's machine.
find "$DIST/app" -name "__pycache__" -type d -prune -exec rm -rf {} + 2>/dev/null || true
find "$DIST/app" -name "*.pyc" -delete 2>/dev/null || true
find "$DIST/app" -name ".DS_Store" -delete 2>/dev/null || true
rm -f "$DIST/app/api/app/llm_recorded.json" "$DIST/app/api/app/research_sample.json"
# Regression gate: a public binary must not carry a replayable fixture, and the
# code that could read one must be the explicit opt-in gate rather than an
# unguarded fallback. Fail the build here rather than ship a canned answer.
for fixture in llm_recorded.json research_sample.json; do
  if find "$DIST/app" -name "$fixture" -print -quit | grep -q .; then
    echo "packaged app still contains $fixture" >&2
    exit 1
  fi
done
grep -q "allow_sample_fixtures" "$DIST/app/api/app/config.py" || {
  echo "the sample-fixture gate is missing from the packaged app" >&2
  exit 1
}
grep -q "_sample_fallback" "$DIST/app/api/app/research.py" || {
  echo "research.py no longer gates the sample feed" >&2
  exit 1
}
mkdir -p "$DIST/app/.pm2/py"
for module in key_crypto platforms editorial platform_rules_seed; do
  [ -f "$ROOT/shared/$module.py" ] && cp "$ROOT/shared/$module.py" "$DIST/app/.pm2/py/"
done
# The images/PM2 shims import this module by its historical name.
[ -f "$ROOT/shared/llm.py" ] && cp "$ROOT/shared/llm.py" "$DIST/app/.pm2/py/llm_shared.py"

# --- 3. node ----------------------------------------------------------------
log "bundling node $NODE_VERSION"
mkdir -p "$DIST/runtime/node/bin"
if [ ! -x "$DIST/runtime/node/bin/node" ]; then
  curl -fsSL --retry 5 --retry-all-errors -m 600 -o "$WORK/node.tar.xz" \
    "https://nodejs.org/dist/v${NODE_VERSION}/node-v${NODE_VERSION}-darwin-${NODE_ARCH}.tar.xz"
  tar xJf "$WORK/node.tar.xz" -C "$WORK"
  cp "$WORK/node-v${NODE_VERSION}-darwin-${NODE_ARCH}/bin/node" "$DIST/runtime/node/bin/node"
fi
# Node's MIT licence text must ship with the binary.
if [ -f "$WORK/node-v${NODE_VERSION}-darwin-${NODE_ARCH}/LICENSE" ]; then
  cp -f "$WORK/node-v${NODE_VERSION}-darwin-${NODE_ARCH}/LICENSE" "$DIST/runtime/node/LICENSE"
fi
"$DIST/runtime/node/bin/node" -v

# --- 4. python --------------------------------------------------------------
log "bundling python $PYTHON_VERSION"
mkdir -p "$DIST/runtime/python"
if [ ! -x "$DIST/runtime/python/Python.framework/Versions/3.14/bin/python3" ]; then
  curl -fsSL --retry 5 --retry-all-errors -m 600 -o "$WORK/python.pkg" \
    "https://www.python.org/ftp/python/${PYTHON_VERSION}/python-${PYTHON_VERSION}-macos11.pkg"
  rm -rf "$WORK/pkgx" && mkdir -p "$WORK/pkgx"
  (cd "$WORK/pkgx" && xar -xf "$WORK/python.pkg")
  mkdir -p "$DIST/runtime/python/Python.framework"
  (cd "$DIST/runtime/python/Python.framework" && \
    gunzip -dc "$WORK/pkgx/Python_Framework.pkg/Payload" | cpio -idm 2>/dev/null)
fi
# The macOS .pkg carries no licence text. CPython ships one LICENSE file (the
# PSF grant and history); a runtime shipped without it is a distribution
# violation.
if [ ! -f "$DIST/runtime/python/LICENSE" ]; then
  curl -fsSL --retry 5 --retry-all-errors -m 120 \
    -o "$DIST/runtime/python/LICENSE" \
    "https://raw.githubusercontent.com/python/cpython/v${PYTHON_VERSION}/LICENSE" || true
fi
PY="$DIST/runtime/python/Python.framework/Versions/3.14/bin/python3"
python3 "$ROOT/scripts/bundle-macho-tree.py" "$DIST/runtime/python/Python.framework" --python-framework
# OpenSSL in the framework expects its sibling under lib/; normalise it.
V="$DIST/runtime/python/Python.framework/Versions/3.14"
for f in "$V"/lib/*.dylib; do
  [ -f "$f" ] || continue
  for pair in "@loader_path/lib/libcrypto.3.dylib:@loader_path/libcrypto.3.dylib" \
              "@loader_path/lib/libssl.3.dylib:@loader_path/libssl.3.dylib"; do
    old=${pair%%:*}; new=${pair##*:}
    otool -L "$f" | grep -q "$old" && install_name_tool -change "$old" "$new" "$f"
  done
done
find "$DIST/runtime/python/Python.framework" -type f -perm +111 | while read -r f; do
  case "$(file -b "$f")" in *Mach-O*) codesign --remove-signature "$f" 2>/dev/null || true; codesign -s - --force "$f" 2>/dev/null || true;; esac
done
mkdir -p "$DIST/runtime/python/bin"
ln -sf ../Python.framework/Versions/3.14/bin/python3 "$DIST/runtime/python/bin/python3"
"$PY" -m ensurepip --upgrade >/dev/null 2>&1 || true
"$PY" -c "import ssl; print('bundled python', __import__('sys').version.split()[0])"

# site-packages: prefer reproducible wheels; fall back to the verified repo venv
# (arm64 only — an Intel bundle must not ship arm64 extension modules).
log "installing python packages ($ARCH)"
mkdir -p "$DIST/runtime/pysite"
PYRUN="$PY"
[ "$ARCH" = "x86_64" ] && PYRUN="arch -x86_64 $PY"
REQ_WORKER="$ROOT/worker/requirements.txt"
if [ "$ARCH" = "x86_64" ]; then
  # faster-whisper needs onnxruntime, which ships no Intel macOS wheel. The
  # import is lazy, so the app runs without the CPU fallback; local Whisper on
  # Intel macOS is therefore unavailable (the MLX bridge is Apple Silicon only).
  REQ_WORKER="$WORK/worker-requirements-x86.txt"
  grep -v "^faster-whisper" "$ROOT/worker/requirements.txt" > "$REQ_WORKER"
fi
if $PYRUN -m pip install --quiet --target "$DIST/runtime/pysite" \
     -r "$ROOT/api/requirements.txt" -r "$REQ_WORKER" \
     >/dev/null 2>&1; then
  log "installed pinned requirements into pysite"
elif [ "$ARCH" = "arm64" ]; then
  log "wheel install unavailable; copying the verified repository virtualenv"
  cp -R "$ROOT/.venv/lib/python3.14/site-packages/." "$DIST/runtime/pysite/"
else
  echo "Intel wheel install failed and there is no arch-matched fallback" >&2
  exit 1
fi
PYTHONPATH="$DIST/runtime/pysite" $PYRUN -c \
  "import fastapi, uvicorn, psycopg, argon2, cryptography, av; print('python deps ok')"

# --- 5. postgresql ----------------------------------------------------------
log "bundling postgresql ($ARCH)"
mkdir -p "$DIST/runtime/postgres/bin" "$DIST/runtime/postgres/lib"
if [ ! -x "$DIST/runtime/postgres/bin/initdb" ]; then
  if [ "$ARCH" = "arm64" ]; then
    brew fetch --bottle-tag="$TAG" postgresql@17 >/dev/null 2>&1
    BOTTLE=$(ls -t "$HOME/Library/Caches/Homebrew/downloads/"*postgresql@17*"$TAG".bottle*.tar.gz 2>/dev/null | head -1)
    [ -n "$BOTTLE" ] || { echo "no postgresql bottle found" >&2; exit 1; }
    (cd "$DIST/runtime/postgres" && tar xzf "$BOTTLE" --strip-components=2)
  else
    # Homebrew has no Intel macOS bottles; PostgresApp ships a universal build.
    if [ ! -f "$WORK/$POSTGRESAPP_DMG" ]; then
      curl -fsSL --retry 5 --retry-all-errors -m 900 -o "$WORK/$POSTGRESAPP_DMG" "$POSTGRESAPP_URL"
    fi
    MOUNT=$(hdiutil attach -readonly -nobrowse "$WORK/$POSTGRESAPP_DMG" | awk 'END{print $NF}')
    V="$MOUNT/Postgres.app/Contents/Versions/19"
    for b in postgres initdb pg_ctl createdb createuser dropdb dropuser psql \
             pg_dump pg_restore pg_isready reindexdb vacuumdb; do
      cp "$V/bin/$b" "$DIST/runtime/postgres/bin/"
    done
    for l in libzstd.1.dylib liblz4.1.dylib libxml2.16.dylib libssl.3.dylib \
             libcrypto.3.dylib libicui18n.78.dylib libicuuc.78.dylib \
             libicudata.78.dylib libpq.5.dylib; do
      cp "$V/lib/$l" "$DIST/runtime/postgres/lib/"
    done
    # initdb needs share/postgresql/postgres.bki and friends; without it the
    # bundled local database cannot be created. Extension modules
    # (lib/postgresql/dict_snowball.dylib, plpgsql, ...) are required too.
    cp -R "$V/share" "$DIST/runtime/postgres/share"
    cp -R "$V/lib/postgresql" "$DIST/runtime/postgres/lib/postgresql"
    hdiutil detach "$MOUNT" >/dev/null 2>&1 || true
  fi
fi
python3 "$ROOT/scripts/bundle-macho-tree.py" "$DIST/runtime/postgres"
# Second pass: normalise ids of dependencies pulled in during the first.
python3 "$ROOT/scripts/bundle-macho-tree.py" "$DIST/runtime/postgres"
PG="$DIST/runtime/postgres/bin"
PGPORT="${CLIPDESK_PACKAGE_PG_PORT:-$((55000 + $$ % 1000))}"
rm -rf "$WORK/pgtest" "$WORK/runx"
mkdir -p "$WORK/runx"
"$PG/initdb" -D "$WORK/pgtest" --auth=trust -U clipdesk >/dev/null 2>&1
"$PG/pg_ctl" -D "$WORK/pgtest" -o "-p $PGPORT -k $WORK" -l "$WORK/pg.log" start >/dev/null 2>&1
sleep 2
"$PG/createdb" -h 127.0.0.1 -p "$PGPORT" -U clipdesk clipdesk
"$PG/psql" -h 127.0.0.1 -p "$PGPORT" -U clipdesk -d clipdesk -tAc "select 'postgres ok'" \
  | grep -q "postgres ok"
{ "$PG/pg_ctl" -D "$WORK/pgtest" -m fast stop || true; } >/dev/null 2>&1

# --- 6. ffmpeg --------------------------------------------------------------
log "bundling ffmpeg ($ARCH)"
mkdir -p "$DIST/runtime/ffmpeg/bin" "$DIST/runtime/ffmpeg/lib"
if [ "$ARCH" = "arm64" ]; then
  # Built from source with only the libraries Clipdesk uses. Homebrew's default
  # ffmpeg (9.x) omits libass/freetype (no captions or graphics), and the full
  # ffmpeg@7 dependency tree hangs dyld here. See scripts/build-ffmpeg-runtime.sh.
  bash "$ROOT/scripts/build-ffmpeg-runtime.sh" "$DIST" "$WORK" arm64
else
  # Intel ffmpeg build (x86_64, system-framework linked).
  if [ ! -x "$DIST/runtime/ffmpeg/bin/ffmpeg" ]; then
    if [ ! -f "$WORK/ffmpeg80intel.zip" ]; then
      curl -fsSL --retry 5 --retry-all-errors -m 300 -A "Mozilla/5.0" \
        -o "$WORK/ffmpeg80intel.zip" "$FFMPEG_INTEL_URL"
    fi
    rm -rf "$WORK/ffintel" && mkdir -p "$WORK/ffintel"
    unzip -o -q "$WORK/ffmpeg80intel.zip" -d "$WORK/ffintel"
    cp "$WORK/ffintel/ffmpeg" "$DIST/runtime/ffmpeg/bin/ffmpeg"
    # osxexperts ships no ffprobe; evermeet's Intel build provides it.
    if [ ! -f "$WORK/ffprobe-intel.zip" ]; then
      curl -fsSL --retry 5 --retry-all-errors -m 300 -o "$WORK/ffprobe-intel.zip" \
        "https://evermeet.cx/ffmpeg/ffprobe-7.1.1.zip"
    fi
    rm -rf "$WORK/ffprobeintel" && mkdir -p "$WORK/ffprobeintel"
    unzip -o -q "$WORK/ffprobe-intel.zip" -d "$WORK/ffprobeintel"
    cp "$WORK/ffprobeintel/ffprobe" "$DIST/runtime/ffmpeg/bin/ffprobe"
  fi
  # Fetch any dependency bottles referenced by the ffmpeg binaries.
  for round in 1 2 3; do
    PKGS=$(otool -L "$DIST/runtime/ffmpeg/bin/ffmpeg" "$DIST/runtime/ffmpeg"/lib/*.dylib 2>/dev/null \
          | grep -o "@@HOMEBREW_PREFIX@@/opt/[^/]*" | sed 's|.*/||' | sort -u || true)
    [ -z "$PKGS" ] && break
    for pkg in $PKGS; do
      brew fetch --bottle-tag="$TAG" "$pkg" >/dev/null 2>&1 || \
        brew fetch --bottle-tag="$TAG" "${pkg}-compat" >/dev/null 2>&1 || true
    done
    EXTRACT="$WORK/ffdeps"; rm -rf "$EXTRACT"; mkdir -p "$EXTRACT"
    for tgz in "$HOME/Library/Caches/Homebrew/downloads/"*"$TAG".bottle*.tar.gz; do
      [ -f "$tgz" ] || continue
      tar xzf "$tgz" -C "$EXTRACT" 2>/dev/null || true
    done
    python3 "$ROOT/scripts/bundle-macho-tree.py" "$DIST/runtime/ffmpeg" --dep-tree "$EXTRACT"
    python3 "$ROOT/scripts/bundle-macho-tree.py" "$DIST/runtime/ffmpeg" --dep-tree "$EXTRACT"
  done
  "$DIST/runtime/ffmpeg/bin/ffmpeg" -hide_banner -loglevel error -y \
    -f lavfi -i testsrc2=duration=1:size=320x240:rate=20 \
    -c:v libx264 -preset veryfast -f mp4 "$WORK/ffcheck.mp4"
  FILTERS="$("$DIST/runtime/ffmpeg/bin/ffmpeg" -hide_banner -filters 2>/dev/null)"
  for filter_name in drawtext subtitles ass; do
    if ! printf '%s' "$FILTERS" | grep -w "$filter_name" >/dev/null; then
      echo "Intel ffmpeg is missing the '$filter_name' filter" >&2
      exit 1
    fi
  done
fi

# --- 7. manifest + tauri resources -----------------------------------------
log "writing runtime manifest"
POSTGRES_VERSION="$("$DIST/runtime/postgres/bin/postgres" --version | awk '{print $3}')"
FFMPEG_VERSION="$("$DIST/runtime/ffmpeg/bin/ffmpeg" -version | head -1 | awk '{print $3}')"
NODE_VER="$("$DIST/runtime/node/bin/node" -v | sed 's/v//')"
PY_VER="$("$PY" -V | awk '{print $2}')"
FFMPEG_LICENSE="$(head -1 "$DIST/runtime/ffmpeg/LICENSE.md" 2>/dev/null || true)"
# Every bundled runtime must carry its own licence text. Fail here rather than
# ship a bundle whose notices the docs claim but the artefact lacks.
for notice in \
  "runtime/ffmpeg/LICENSE.md" "runtime/ffmpeg/COPYING.GPLv2" \
  "runtime/ffmpeg/COPYING.LGPLv2.1" "runtime/ffmpeg/SOURCE_OFFER.md" \
  "runtime/python/LICENSE" \
  "runtime/postgres/COPYRIGHT" "runtime/node/LICENSE"; do
  if [ ! -f "$DIST/$notice" ]; then
    echo "bundled runtime is missing its licence notice: $notice" >&2
    exit 1
  fi
done
cat > "$DIST/runtime-manifest.json" <<EOF
{
  "builtAt": "$(date -u +%Y-%m-%dT%H:%M:%SZ)",
  "arch": "$ARCH",
  "darwin": "$(uname -r)",
  "runtimes": {
    "node": {"version": "$NODE_VER", "source": "nodejs.org", "license": "MIT"},
    "python": {"version": "$PY_VER", "source": "python.org", "license": "PSF-2.0"},
    "postgresql": {"version": "$POSTGRES_VERSION", "source": "Homebrew bottle (PostgreSQL)", "license": "PostgreSQL"},
    "ffmpeg": {"version": "$FFMPEG_VERSION", "source": "$([ "$ARCH" = "arm64" ] && echo "source build (minimal: libass, freetype, x264, x265, vpx, opus, dav1d)" || echo "osxexperts / evermeet static build")", "license": "LGPL-2.1-or-later / GPL-2.0 components"}
  },
  "licenseNotices": {
    "ffmpeg": ["runtime/ffmpeg/LICENSE.md", "runtime/ffmpeg/COPYING.GPLv2", "runtime/ffmpeg/COPYING.GPLv3", "runtime/ffmpeg/COPYING.LGPLv2.1", "runtime/ffmpeg/COPYING.LGPLv3", "runtime/ffmpeg/SOURCE_OFFER.md"],
    "python": ["runtime/python/LICENSE"],
    "postgresql": ["runtime/postgres/COPYRIGHT", "runtime/postgres/HISTORY"],
    "node": ["runtime/node/LICENSE"]
  },
  "notes": "Binaries relinked to bundle-relative load paths and ad-hoc signed.",
  "limitations": "$([ "$ARCH" = "x86_64" ] && echo "Intel macOS: faster-whisper is unavailable (onnxruntime has no Intel macOS wheel); local transcription relies on the Apple Silicon MLX bridge, so it is not available on this build." || echo "")"
}
EOF
cp "$DIST/runtime-manifest.json" "$DIST/runtime/manifest.json"

# The Tauri directory walker cannot handle these large trees (dangling Tk
# symlinks, thousands of files); ship each runtime as one immutable tarball
# that the app extracts into its per-user data directory on first launch.
log "compressing runtime tarballs"
(cd "$DIST" && find runtime -xtype l -delete 2>/dev/null || true)
tar czf "$DIST/runtime-postgres.tar.gz" -C "$DIST/runtime" postgres
tar czf "$DIST/runtime-ffmpeg.tar.gz" -C "$DIST/runtime" ffmpeg
tar czf "$DIST/runtime-python.tar.gz" -C "$DIST/runtime" python pysite

python3 - "$ROOT/desktop/src-tauri/tauri.conf.json" <<'PY'
import json, sys, pathlib
path = pathlib.Path(sys.argv[1])
config = json.loads(path.read_text())
bundle = config.setdefault("bundle", {})
bundle["resources"] = {
    "../runtime-dist/app": "app",
    "../runtime-dist/web-standalone": "web-standalone",
    "../runtime-dist/runtime/node": "node",
    "../runtime-dist/runtime-postgres.tar.gz": "runtime-postgres.tar.gz",
    "../runtime-dist/runtime-python.tar.gz": "runtime-python.tar.gz",
    "../runtime-dist/runtime-ffmpeg.tar.gz": "runtime-ffmpeg.tar.gz",
}
path.write_text(json.dumps(config, indent=2) + "\n")
print("resource mapping added")
PY

# Remove dangling symlinks: python.org's framework ships Tk links whose targets
# are absent, and the Tauri resource walker refuses to bundle them.
find "$DIST" -xtype l -delete 2>/dev/null || true

log "building the desktop application bundle ($ARCH)"
# Build the `.app` only. Tauri's default `dmg` target removes the `.app` after
# it builds its own image, so a later seal step found nothing to sign and the
# published DMG carried an unsigned bundle (Mission 031.1 needed a manual
# extract-seal-rebuild). Building `app` leaves the bundle in place; the DMG is
# created below from the sealed copy, so the verified artifact is the published
# one and no manual repair is possible.
(cd "$ROOT/desktop" && npm run tauri build -- --target "$RUST_TARGET" --bundles app)

# --- 8. seal the bundle, then rebuild the DMG ------------------------------
# Tauri's DMG can ship a bundle that was never sealed: the executable carries a
# linker ad-hoc signature while Contents/_CodeSignature is absent, so
# `codesign --verify` and Gatekeeper reject a structurally valid app. Seal it
# explicitly (adhoc unless a Developer ID identity is supplied), verify the
# seal, and rebuild the DMG from the sealed bundle so the published artifact
# is the one that was verified.
APP=$(ls -d "$ROOT"/desktop/src-tauri/target/*/release/bundle/macos/*.app 2>/dev/null | head -1)
if [ -z "$APP" ]; then
  # Defensive: if a Tauri build ever leaves only its own DMG, recover the app
  # from it rather than failing or shipping an unsigned bundle.
  SRC_DMG=$(ls -t "$ROOT"/desktop/src-tauri/target/*/release/bundle/dmg/*.dmg 2>/dev/null | head -1)
  [ -n "$SRC_DMG" ] || { echo "no .app bundle was produced" >&2; exit 1; }
  RECOVER="$WORK/app-recover"
  rm -rf "$RECOVER" && mkdir -p "$RECOVER"
  hdiutil attach -nobrowse -readonly -mountpoint "$RECOVER" "$SRC_DMG" >/dev/null
  cp -Rc "$RECOVER/Clipdesk.app" "$WORK/Clipdesk.app"
  hdiutil detach "$RECOVER" >/dev/null
  APP="$WORK/Clipdesk.app"
fi
[ -d "$APP" ] || { echo "no .app bundle was produced" >&2; exit 1; }
IDENT="${CLIPDESK_SIGNING_IDENTITY:--}"
log "sealing the application bundle (identity '$IDENT')"
codesign --force --deep --sign "$IDENT" "$APP"
codesign --verify --deep --strict "$APP"
# Capture before grep: `grep -q` closes the pipe early and codesign can exit on
# EPIPE, which `pipefail` would report as a seal failure even when the seal is
# present (intermittent under load).
SEAL_INFO="$(codesign -dv "$APP" 2>&1 || true)"
printf '%s\n' "$SEAL_INFO" | grep -q "Sealed Resources" || {
  echo "the application bundle was not sealed" >&2
  exit 1
}
BUNDLE_VERSION="$(plutil -extract CFBundleShortVersionString raw "$APP/Contents/Info.plist")"
DMG_NAME="Clipdesk_${BUNDLE_VERSION}_${ARCH}.dmg"
DMG_DIR="$ROOT/desktop/src-tauri/target/$RUST_TARGET/release/bundle/dmg"
mkdir -p "$DMG_DIR"
rm -f "$DMG_DIR"/*.dmg
STAGE="$WORK/dmg-stage"
rm -rf "$STAGE" && mkdir -p "$STAGE"
cp -Rc "$APP" "$STAGE/Clipdesk.app"
ln -s /Applications "$STAGE/Applications"
hdiutil create -volname Clipdesk -srcfolder "$STAGE" -fs HFS+ -format UDZO \
  -o "$DMG_DIR/$DMG_NAME" >/dev/null
log "rebuilt $DMG_NAME from the sealed bundle"

log "verifying artifacts"
# `tauri build --target <triple>` puts the bundle under target/<triple>/release;
# a native build puts it under target/release. Accept either.
DMG=$(ls -t "$ROOT/desktop/src-tauri/target"/*/release/bundle/dmg/*.dmg 2>/dev/null | head -1)
[ -n "$DMG" ] || DMG=$(ls -t "$ROOT/desktop/src-tauri/target/release/bundle/dmg/"*.dmg 2>/dev/null | head -1)
if [ -z "$DMG" ]; then
  echo "no DMG was produced" >&2
  exit 1
fi
hdiutil verify "$DMG" >/dev/null
# Inspect the mounted artifact, not just the staging copy: the published image
# must contain the sealed, verifiable bundle.
MOUNT="$WORK/dmg-verify"
rm -rf "$MOUNT" && mkdir -p "$MOUNT"
hdiutil attach -nobrowse -readonly -mountpoint "$MOUNT" "$DMG" >/dev/null
MOUNTED_APP="$MOUNT/Clipdesk.app"
[ -d "$MOUNTED_APP" ] || { echo "the DMG does not contain Clipdesk.app" >&2; exit 1; }
MOUNTED_VERSION="$(plutil -extract CFBundleShortVersionString raw "$MOUNTED_APP/Contents/Info.plist")"
[ "$MOUNTED_VERSION" = "$BUNDLE_VERSION" ] || {
  echo "the DMG app version $MOUNTED_VERSION != $BUNDLE_VERSION" >&2
  exit 1
}
codesign --verify --deep --strict "$MOUNTED_APP"
MOUNTED_SEAL_INFO="$(codesign -dv "$MOUNTED_APP" 2>&1 || true)"
printf '%s\n' "$MOUNTED_SEAL_INFO" | grep -q "Sealed Resources" || {
  echo "the DMG's application bundle was not sealed" >&2
  exit 1
}
hdiutil detach "$MOUNT" >/dev/null
log "mounted artifact verified: $MOUNTED_VERSION, sealed"
ls -la "$DMG"
shasum -a 256 "$DMG"
echo "$DMG"
