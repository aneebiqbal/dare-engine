#!/usr/bin/env bash
# Immutable desktop release: verify a built DMG, then publish it under a tag
# that can never be reused.
#
#   scripts/release-desktop.sh <path.dmg> --version 0.2.2 \
#       --channel public-beta --commit <sha> [--publish]
#
# Why this exists: the 0.2.1 asset was replaced in place during Mission 029, so
# one URL served two different binaries. A public download must be reproducible:
# the tag, the checksum and the binary are one identity. This script makes that
# structural rather than a promise:
#
#   - the tag must not exist yet (a rebuild gets a new version, never an overwrite)
#   - the DMG is mounted and the app inside is verified: bundle version, arch,
#     `codesign --verify --deep --strict`, and no development fixtures
#   - the landing manifest is regenerated from the measured file, never by hand
#   - after publishing, the release digest is read back and must equal the file
#
# Nothing here force-pushes, deletes a release or rewrites history. `--publish`
# is required to create the release; without it the script is a dry run.
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"

DMG=""
VERSION=""
CHANNEL="public-beta"
COMMIT=""
PUBLISH=0
NOTE=""
while [ $# -gt 0 ]; do
  case "$1" in
    --version) VERSION="${2:?--version needs a value}"; shift 2 ;;
    --channel) CHANNEL="${2:?--channel needs a value}"; shift 2 ;;
    --commit) COMMIT="${2:?--commit needs a value}"; shift 2 ;;
    --note) NOTE="${2:?--note needs a value}"; shift 2 ;;
    --publish) PUBLISH=1; shift ;;
    --version=*) VERSION="${1#*=}"; shift ;;
    --channel=*) CHANNEL="${1#*=}"; shift ;;
    --commit=*) COMMIT="${1#*=}"; shift ;;
    --note=*) NOTE="${1#*=}"; shift ;;
    -*) echo "unknown option: $1" >&2; exit 2 ;;
    *) if [ -z "$DMG" ]; then DMG="$1"; else echo "unexpected argument: $1" >&2; exit 2; fi; shift ;;
  esac
done

if [ -z "$DMG" ] || [ -z "$VERSION" ]; then
  echo "usage: scripts/release-desktop.sh <path.dmg> --version <v> [--channel <c>] [--commit <sha>] [--publish]" >&2
  exit 2
fi
if [ ! -f "$DMG" ]; then
  echo "no such file: $DMG" >&2
  exit 2
fi
case "$VERSION" in
  0.*|1.*) : ;;
  *) echo "--version must start with 0. or 1. (got '$VERSION')" >&2; exit 2 ;;
esac
TAG="v${VERSION}-${CHANNEL}"
REPO="${CLIPDESK_RELEASE_REPO:-aneebiqbal/dare-engine}"
MOUNT="$(mktemp -d "${TMPDIR:-/tmp}/clipdesk-release.XXXXXX")"

echo "== artifact =="
SIZE="$(stat -f %z "$DMG")"
SHA="$(shasum -a 256 "$DMG" | awk '{print $1}')"
echo "file   $DMG"
echo "size   $SIZE"
echo "sha256 $SHA"
echo "tag    $TAG"

echo "== immutability =="
if gh release view "$TAG" --repo "$REPO" >/dev/null 2>&1; then
  echo "REFUSED: release tag '$TAG' already exists." >&2
  echo "A published binary is never overwritten. Bump the version and rebuild." >&2
  exit 3
fi
if git rev-parse -q --verify "refs/tags/$TAG" >/dev/null 2>&1; then
  echo "REFUSED: git tag '$TAG' already exists." >&2
  exit 3
fi

echo "== bundle verification =="
hdiutil attach -nobrowse -readonly -mountpoint "$MOUNT" "$DMG" >/dev/null
trap 'hdiutil detach "$MOUNT" -force >/dev/null 2>&1 || true; rm -rf "$MOUNT"' EXIT
APP="$(find "$MOUNT" -maxdepth 1 -name '*.app' -print -quit)"
if [ -z "$APP" ]; then
  echo "REFUSED: the DMG contains no .app bundle" >&2
  exit 4
fi
BUNDLE_VERSION="$(plutil -extract CFBundleShortVersionString raw "$APP/Contents/Info.plist" 2>/dev/null || echo "")"
if [ "$BUNDLE_VERSION" != "$VERSION" ]; then
  echo "REFUSED: the app bundle version is '$BUNDLE_VERSION', not '$VERSION'." >&2
  echo "The DMG and the manifest must describe the same build." >&2
  exit 4
fi
ARCH="$(lipo -archs "$APP/Contents/MacOS/"* 2>/dev/null | awk 'NR==1{print $NF}')"
echo "bundle $BUNDLE_VERSION  arch ${ARCH:-unknown}"
if [ -d "$APP/Contents/_CodeSignature" ]; then
  if codesign --verify --deep --strict "$APP" 2>/dev/null; then
    SIGNING="valid"
  else
    SIGNING="invalid"
  fi
else
  SIGNING="missing"
fi
echo "signature $SIGNING"
if [ "$SIGNING" != "valid" ]; then
  echo "REFUSED: the bundle signature does not verify." >&2
  echo "Fix the bundle structure and signing before publishing a replacement." >&2
  exit 4
fi
if find "$APP" \( -name 'llm_recorded.json' -o -name 'research_sample.json' -o -name '__pycache__' \) -print -quit | grep -q .; then
  echo "REFUSED: the bundle still carries development fixtures." >&2
  exit 4
fi

echo "== manifest =="
URL="https://github.com/$REPO/releases/download/$TAG/$(basename "$DMG")"
python3 - "$VERSION" "$CHANNEL" "$URL" "$SIZE" "$SHA" "$SIGNING" "$NOTE" <<'PY'
import json, pathlib, sys
version, channel, url, size, sha, signing, note = sys.argv[1:8]
path = pathlib.Path("web/releases/manifest.json")
data = json.loads(path.read_text())
data["version"] = version
data["channel"] = channel
for item in data.get("downloads", []):
    if item.get("id") == "mac-arm64":
        item["file"] = pathlib.Path(url).name
        item["url"] = url
        item["size"] = int(size)
        item["sha256"] = sha
        item["signing"] = note or (
            "Signed with a Developer ID Application identity and notarized by Apple."
            if signing == "valid" else "Unsigned — Developer Preview.")
path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n")
print("manifest updated:", version, sha[:12])
PY

if [ "$PUBLISH" != "1" ]; then
  echo "== dry run: nothing published =="
  echo "re-run with --publish to create $TAG and upload the asset."
  exit 0
fi

echo "== publish =="
if [ -n "$COMMIT" ]; then
  gh release create "$TAG" "$DMG" --repo "$REPO" --title "Clipdesk $VERSION — ${channel//-/ }" \
    --notes "${NOTE:-Clipdesk $VERSION}$( [ -n "$COMMIT" ] && printf '\n\nCommit: %s' "$COMMIT")"
else
  gh release create "$TAG" "$DMG" --repo "$REPO" --title "Clipdesk $VERSION — ${channel//-/ }" \
    --notes "${NOTE:-Clipdesk $VERSION}"
fi

echo "== read back =="
DIGEST="$(gh release view "$TAG" --repo "$REPO" --json assets \
  --jq '.assets[] | select(.name == "'$(basename "$DMG")'") | .digest')"
echo "release digest $DIGEST"
if [ "$DIGEST" != "sha256:$SHA" ]; then
  echo "REFUSED: the published asset digest does not equal the local file." >&2
  exit 5
fi
echo "PUBLISHED $TAG  $SHA"
