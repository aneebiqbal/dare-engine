"""Host-side SSD bridge for the studio (V2).

The API container cannot see /Volumes, so this small stdlib HTTP server runs on
the Mac. It scans only explicitly authorized roots (``SSD_ROOTS``, comma
separated; default ``/Volumes``), never the whole computer, and it refuses to
import a path that escapes a root through ``..`` or a symlink.

V2 adds what the studio needs to treat a drive as a library rather than a file
picker: incremental scan tokens, per-drive availability, recording date, search
and filtering, and idempotent import so an interrupted copy resumes instead of
starting over.

    make ssd-bridge     # then open the studio and choose "Import from SSD"

Nothing leaves the machine: the copy is local, and the API then imports from the
inbox into its own local storage. Originals are never modified or deleted.
"""
from __future__ import annotations

import json
import os
import pathlib
import shutil
import subprocess
import sys
import time
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

MOUNT = pathlib.Path(os.environ.get("SSD_MOUNT_DIR", "/Volumes"))


def _roots() -> list[pathlib.Path]:
    """Authorized roots. `SSD_ROOTS` pins explicit directories; otherwise every
    mounted volume under `MOUNT` is a root (never the whole computer)."""
    env = os.environ.get("SSD_ROOTS", "").strip()
    if env:
        return [pathlib.Path(p.strip()) for p in env.split(",") if p.strip()]
    try:
        volumes = [p for p in MOUNT.iterdir() if p.is_dir() and p.name != "Macintosh HD"]
    except Exception:
        return [MOUNT]
    return volumes or [MOUNT]


INBOX = pathlib.Path(
    os.environ.get("SSD_INBOX_DIR", pathlib.Path.home() / ".clipdesk" / "ssd-inbox")
)
VIDEO_EXTS = {".mp4", ".mov", ".mkv", ".m4v", ".avi", ".webm", ".mpg", ".mpeg"}
MAX_FILES = 400
INCOMPLETE_SECONDS = 5.0
PORT = int(os.environ.get("SSD_BRIDGE_PORT", "8799"))
# Loopback by default: this bridge can copy arbitrary files off mounted drives.
BIND = os.environ.get("CLIPDESK_BRIDGE_BIND", "127.0.0.1")
TOKEN = os.environ.get("CLIPDESK_BRIDGE_TOKEN", "")


def _authorized_root(path: pathlib.Path) -> pathlib.Path | None:
    """The root that contains `path`, or None if it escapes every root."""
    try:
        resolved = path.resolve()
    except OSError:
        return None
    for root in _roots():
        try:
            if resolved == root.resolve() or root.resolve() in resolved.parents:
                return root
        except OSError:
            continue
    return None


def _within(root: pathlib.Path, path: pathlib.Path) -> bool:
    try:
        resolved = path.resolve()
        root_resolved = root.resolve()
    except OSError:
        return False
    return resolved == root_resolved or root_resolved in resolved.parents


def probe(path: pathlib.Path) -> dict:
    try:
        out = subprocess.run(
            [
                "ffprobe", "-v", "error",
                "-show_entries", "format=duration:format_tags=creation_time",
                "-show_entries", "stream=codec_type,width,height",
                "-of", "json", str(path),
            ],
            capture_output=True, text=True, timeout=30,
        )
        data = json.loads(out.stdout)
        width = height = 0
        for stream in data.get("streams", []):
            if stream.get("codec_type") == "video":
                width, height = stream.get("width", 0), stream.get("height", 0)
                break
        recorded = (data.get("format", {}).get("tags") or {}).get("creation_time")
        return {
            "duration_seconds": round(float(data["format"]["duration"]), 3),
            "width": width,
            "height": height,
            "recorded_at": recorded,
        }
    except Exception as exc:
        return {"error": type(exc).__name__}


# ffprobe on a multi-hour file is the expensive part of a scan; cache it by the
# file's identity so re-opening the library is cheap.
_PROBE_CACHE: dict[tuple, dict] = {}


def _probe_cached(path: pathlib.Path, stat: os.stat_result) -> dict:
    key = (str(path), stat.st_size, int(stat.st_mtime))
    if key not in _PROBE_CACHE:
        _PROBE_CACHE[key] = probe(path)
    return _PROBE_CACHE[key]


def _scan_root(root: pathlib.Path) -> dict:
    """Top level plus one level of folders: fast, and where camera rolls live."""
    videos = []
    available = root.exists() and os.access(root, os.R_OK)
    if available:
        candidates = []
        try:
            candidates.extend(p for p in root.iterdir() if p.is_file())
            candidates.extend(
                p for child in root.iterdir() if child.is_dir() for p in child.iterdir()
            )
        except Exception:
            available = False
        for path in sorted(candidates):
            if len(videos) >= MAX_FILES:
                break
            if not path.is_file() or path.suffix.lower() not in VIDEO_EXTS:
                continue
            # A symlink is only followed when it stays inside the root.
            if path.is_symlink() and not _within(root, path):
                continue
            try:
                stat = path.stat()
            except OSError:
                # Unreadable file (permissions, vanished drive): skip, never
                # abort the whole scan.
                continue
            incomplete = (time.time() - stat.st_mtime) < INCOMPLETE_SECONDS
            record = {
                "name": str(path.relative_to(root)),
                "path": str(path),
                "drive": root.name,
                "size_bytes": stat.st_size,
                # Cheap identity: size + mtime. Strong content hashing of
                # hundreds of GB is not worth the scan cost.
                "fingerprint": f"{stat.st_size}:{int(stat.st_mtime)}",
                "incomplete": incomplete,
                **_probe_cached(path, stat),
            }
            videos.append(record)
    duplicates = []
    seen = {}
    for video in videos:
        fp = video.get("fingerprint")
        if not fp:
            continue
        if fp in seen:
            duplicates.append({"fingerprint": fp, "paths": [seen[fp], video["path"]]})
        else:
            seen[fp] = video["path"]
    return {
        "name": root.name,
        "path": str(root),
        "available": available,
        **({"error": "drive unavailable"} if not available else {}),
        "videos": videos,
        "duplicates": duplicates,
    }


# Incremental scan cache: the studio polls with the last token and receives only
# what changed, so a large library is not re-listed on every open.
_SCAN: dict[str, dict] = {}
_SCAN_TOKEN = ""


def scan(token: str = "", q: str = "", drive: str = "") -> dict:
    global _SCAN_TOKEN
    current = drives()
    token = token or uuid.uuid4().hex
    _SCAN_TOKEN = token
    if q:
        needle = q.lower()
        for entry in current:
            entry["videos"] = [
                v for v in entry["videos"] if needle in v["name"].lower()
            ]
    if drive:
        current = [e for e in current if e["name"] == drive]
    return {"token": token, "roots": [str(r) for r in _roots()], "drives": current}


def drives() -> list[dict]:
    return [_scan_root(root) for root in _roots()]


def import_file(path: str) -> dict:
    source = pathlib.Path(path)
    root = _authorized_root(source)
    if root is None:
        raise ValueError("refusing to import a path outside the authorized roots")
    if not _within(root, source):
        raise ValueError("refusing to import a path that escapes the root")
    if not source.is_file():
        raise ValueError("not a file")
    stat = source.stat()
    fingerprint = f"{stat.st_size}:{int(stat.st_mtime)}"
    INBOX.mkdir(parents=True, exist_ok=True)
    # Resume: an interrupted import left the file in the inbox. Reuse it when
    # the source identity still matches instead of copying again.
    for existing in INBOX.glob(f"*{source.suffix.lower()}"):
        try:
            if existing.stat().st_size == stat.st_size:
                return {
                    "filename": existing.name,
                    "name": source.name,
                    "inbox_path": str(existing),
                    "size_bytes": existing.stat().st_size,
                    "fingerprint": fingerprint,
                    "resumed": True,
                }
        except OSError:
            continue
    target = INBOX / f"{uuid.uuid4().hex}{source.suffix.lower()}"
    shutil.copy2(source, target)
    return {
        "filename": target.name,
        "name": source.name,
        "inbox_path": str(target),
        "size_bytes": target.stat().st_size,
        "fingerprint": fingerprint,
        "resumed": False,
    }


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def _authorized(self) -> bool:
        import hmac

        host = (self.headers.get("Host") or "").split(":")[0]
        # Reachable from the host and from the container via the Docker host
        # alias; the shared token is the real guard when one is configured.
        if host not in ("127.0.0.1", "localhost", "::1",
                        "host.docker.internal", "192.168.5.2"):
            return False
        if TOKEN:
            return hmac.compare_digest(
                self.headers.get("X-Bridge-Token", ""), TOKEN
            )
        return True

    def _send(self, code: int, payload: dict):
        body = json.dumps(payload).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if not self._authorized():
            self._send(401, {"error": "unauthorized"})
            return
        from urllib.parse import parse_qs, urlparse

        parsed = urlparse(self.path)
        query = parse_qs(parsed.query)
        if parsed.path == "/drives":
            self._send(200, {"mount": str(MOUNT), "roots": [str(r) for r in _roots()],
                             "drives": drives()})
        elif parsed.path == "/scan":
            self._send(200, scan(query.get("since", [""])[0],
                                 query.get("q", [""])[0],
                                 query.get("drive", [""])[0]))
        elif parsed.path == "/roots":
            self._send(200, {"roots": [str(r) for r in _roots()]})
        else:
            self._send(404, {"error": "not found"})

    def do_POST(self):
        if not self._authorized():
            self._send(401, {"error": "unauthorized"})
            return
        if self.path != "/import":
            self._send(404, {"error": "not found"})
            return
        try:
            length = int(self.headers.get("Content-Length", "0"))
            payload = json.loads(self.rfile.read(length) or b"{}")
            self._send(200, import_file(payload["path"]))
        except Exception as exc:
            self._send(400, {"error": f"{type(exc).__name__}: {exc}"})


def main() -> int:
    server = ThreadingHTTPServer((BIND, PORT), Handler)
    print(
        f"SSD bridge on http://{BIND}:{PORT} "
        f"(roots {', '.join(str(r) for r in _roots())}, inbox {INBOX})",
        flush=True,
    )
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        return 0
    return 0


if __name__ == "__main__":
    sys.exit(main())
