#!/usr/bin/env python3
"""Mission 025 — the desktop certification journey in the isolated Tauri app.

The app runs with a private HOME (its own data dir, PostgreSQL, ports and
runtime). This drives the real packaged API/worker and the real media pipeline,
then downloads the exported MP4 and probes it.

    CERT_API=http://127.0.0.1:3111 CERT_TOKEN=cert-session-token-025 \
    CERT_IDEA=8ba83771-e174-4f38-9a48-a2a16cea0cc5 \
        /Users/mac/Desktop/products/clipdesk/.venv/bin/python \
        scripts/mission025_desktop_journey.py
"""
from __future__ import annotations

import http.cookiejar
import json
import os
import pathlib
import subprocess
import time
import urllib.request

ROOT = pathlib.Path(__file__).resolve().parents[1]
OUT = ROOT / "docs/mission-025/evidence/desktop"
API = os.environ.get("CERT_API", "http://127.0.0.1:3111")
TOKEN = os.environ.get("CERT_TOKEN", "cert-session-token-025")
IDEA = os.environ.get("CERT_IDEA", "8ba83771-e174-4f38-9a48-a2a16cea0cc5")


class Client:
    def __init__(self):
        self.jar = http.cookiejar.CookieJar()
        self.jar.set_cookie(http.cookiejar.Cookie(
            0, "clipdesk_session", TOKEN, None, False, "127.0.0.1", False, False,
            "/", True, False, None, False, None, None, {}))
        self.opener = urllib.request.build_opener(
            urllib.request.HTTPCookieProcessor(self.jar))
        self.csrf = ""

    def _open(self, method, path, body=None, headers=None):
        headers = dict(headers or {})
        if method != "GET" and self.csrf:
            headers["x-csrf-token"] = self.csrf
        req = urllib.request.Request(f"{API}{path}", data=body, method=method,
                                     headers=headers)
        with self.opener.open(req, timeout=180) as res:
            raw = res.read()
            return json.loads(raw) if raw else {}

    def get(self, path):
        return self._open("GET", path)

    def post(self, path, payload=None):
        return self._open("POST", path, json.dumps(payload or {}).encode(),
                          {"content-type": "application/json"})


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    c = Client()
    c.csrf = c.get("/auth/csrf")["csrf"]
    steps = []

    def record(name, payload):
        steps.append({"step": name, "result": payload})
        print(f"[{name}] {json.dumps(payload)[:200]}", flush=True)

    t0 = time.perf_counter()
    created = c.post(f"/execution/ideas/{IDEA}/draft", {})
    record("draft.create", {"state": created["draft"]["state"],
                            "duration": created["metadata"]["duration_seconds"],
                            "clips": created["metadata"]["clips"],
                            "seconds": round(time.perf_counter() - t0, 2)})

    t0 = time.perf_counter()
    proposal = c.post(f"/execution/ideas/{IDEA}/professional", {"dry_run": True})
    record("director.proposal", {"treatment": (proposal.get("treatment") or {}).get("label"),
                                 "changes": len(proposal.get("changes") or []),
                                 "seconds": round(time.perf_counter() - t0, 2)})

    applied = c.post(f"/execution/ideas/{IDEA}/professional", {"dry_run": False})
    record("director.apply", {"applied": applied.get("applied"),
                              "before": applied.get("before"),
                              "after": applied.get("after")})
    c.post(f"/execution/ideas/{IDEA}/draft", {"plan": applied["plan"]})

    plan = (c.get(f"/execution/ideas/{IDEA}/draft").get("draft") or {}).get("plan") or {}
    items = plan.get("items") or []
    if items:
        first = items[0]
        trim = {"op": "trim_clip", "index": first["index"],
                "source_start": round(float(first["source_start"]) + 0.4, 3),
                "source_end": round(max(float(first["source_start"]) + 0.8,
                                        float(first["source_end"]) - 0.4), 3)}
        c.post(f"/execution/ideas/{IDEA}/edit",
               {"commands": [trim], "expected_revision": plan.get("revision") or 0})
        c.post(f"/execution/ideas/{IDEA}/draft",
               {"plan": (c.get(f"/execution/ideas/{IDEA}/draft").get("draft") or {})["plan"]})

    undone = c.post(f"/execution/ideas/{IDEA}/draft/undo", {})
    record("editor.undo", {"state": undone["draft"]["state"],
                           "duration": undone["metadata"]["duration_seconds"]})
    redone = c.post(f"/execution/ideas/{IDEA}/draft/redo", {})
    record("editor.redo", {"state": redone["draft"]["state"],
                           "duration": redone["metadata"]["duration_seconds"]})

    req = urllib.request.Request(f"{API}/execution/ideas/{IDEA}/draft/download")
    req.add_header("Cookie", f"clipdesk_session={TOKEN}")
    with urllib.request.urlopen(req, timeout=180) as res:
        body = res.read()
    path = OUT / "export.mp4"
    path.write_bytes(body)
    probe = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration,size",
         "-show_entries", "stream=codec_name,width,height", "-of", "json", str(path)],
        capture_output=True, text=True, check=True)
    meta = json.loads(probe.stdout)
    record("export", {"bytes": len(body),
                      "duration": meta["format"]["duration"],
                      "streams": [(s["codec_name"], s.get("width"), s.get("height"))
                                  for s in meta["streams"]]})

    final = c.get(f"/execution/ideas/{IDEA}/draft")
    record("reopen", {"state": final["draft"]["state"],
                      "duration": final["draft"]["duration_seconds"]})
    (OUT / "journey.json").write_text(json.dumps(steps, indent=2), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())