#!/usr/bin/env bash
# Prepare a production release: copy the installers into the web app's public
# downloads folder and write the manifest the landing page reads.
#
#   scripts/prepare-release.sh <version> <mac-arm64.dmg> <mac-x86_64.dmg> [windows.exe] [demo.mp4]
#
# Windows is optional (it is built on a Windows machine). Binaries stay
# gitignored; only releases/manifest.json is committed.
set -euo pipefail

if [ "$#" -lt 3 ]; then
  echo "usage: $0 <version> <mac-arm64.dmg> <mac-x86_64.dmg> [windows.exe] [demo.mp4]" >&2
  exit 2
fi

VERSION="$1"
MAC_ARM="$2"
MAC_X86="$3"
WIN="${4:-}"
DEMO="${5:-}"
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
DIR="$ROOT/web/public/downloads"
mkdir -p "$DIR"

[ -f "$MAC_ARM" ] || { echo "not found: $MAC_ARM" >&2; exit 1; }
[ -f "$MAC_X86" ] || { echo "not found: $MAC_X86" >&2; exit 1; }

A="Clipdesk_${VERSION}_aarch64.dmg"
X="Clipdesk_${VERSION}_x86_64.dmg"
cp -f "$MAC_ARM" "$DIR/$A"
cp -f "$MAC_X86" "$DIR/$X"
if [ -n "$WIN" ]; then
  [ -f "$WIN" ] || { echo "not found: $WIN" >&2; exit 1; }
  cp -f "$WIN" "$DIR/Clipdesk_${VERSION}_x64.exe"
fi
[ -n "$DEMO" ] && cp -f "$DEMO" "$DIR/demo.mp4"

export ROOT
python3 - "$VERSION" "$DIR" "$A" "$X" "$WIN" "$DEMO" <<'PY'
import hashlib, json, os, sys

version, directory, arm_name, x86_name, win, demo = sys.argv[1:7]

def entry(eid, title, body, requirements, name):
    path = os.path.join(directory, name)
    data = open(path, "rb").read()
    return {
        "id": eid, "title": title, "body": body, "requirements": requirements,
        "file": name, "url": "", "size": len(data),
        "sha256": hashlib.sha256(data).hexdigest(),
    }

downloads = [
    entry("mac-arm64", "macOS (Apple Silicon)",
          "The admin's local engine: capture, SSD import, MLX Whisper, models and rendering. Nothing heavy leaves the Mac.",
          "macOS 13+, Apple Silicon (M1 and later)", arm_name),
    entry("mac-x86_64", "macOS (Intel)",
          "The same shell on an Intel Mac. Local MLX Whisper is Apple Silicon only, so transcription on this build is unavailable.",
          "macOS 13+, Intel", x86_name),
]
if win:
    downloads.append(entry(
        "windows", "Windows",
        "The same shell on Windows, with the bundled FFmpeg recorder. See docs/desktop-app.md for the build and signing steps.",
        "Windows 10+, 64-bit", f"Clipdesk_{version}_x64.exe"))
demo_file = "demo.mp4" if demo and os.path.exists(os.path.join(directory, "demo.mp4")) else ""
manifest = {
    "version": version,
    "web_portal_url": "",
    "demo_clip": {"file": demo_file, "url": ""},
    "downloads": downloads,
}
with open(os.path.join(os.environ["ROOT"], "web", "releases", "manifest.json"), "w") as fh:
    json.dump(manifest, fh, indent=2)
    fh.write("\n")
print(json.dumps(manifest, indent=2))
PY
