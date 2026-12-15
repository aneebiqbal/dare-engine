#!/usr/bin/env python3
"""Mission 023 — the authenticated isolated audit, driven through the real API.

Signs in a test creator in the isolated stack, seeds one real project, uploads a
real take, asks the Brain to do the next automatic step, waits for the durable
worker to claim and finish it, reads the real moments, proposes and chooses an
opening, then captures the populated surfaces.

    API=http://localhost:22376 WEB=http://localhost:22377 \
    DATABASE_URL=postgresql://clipdesk:clipdesk@localhost:22379/clipdesk_iso_m023 \
        /Users/mac/Desktop/products/clipdesk/.venv/bin/python \
        scripts/mission023_audit_isolated.py

Nothing here touches the owner's database.
"""
from __future__ import annotations

import json
import os
import pathlib
import subprocess
import sys
import time

import http.cookiejar
import urllib.error
import urllib.request

ROOT = pathlib.Path(__file__).resolve().parents[1]
OUT = ROOT / "docs/mission-023/evidence/ux"
API = os.environ.get("API", "http://localhost:22376")
WEB = os.environ.get("WEB", "http://localhost:22377")
TAKE = ROOT / "docs/mission-023/evidence/test-take.mp4"


class Client:
    """A tiny cookie-carrying client: no extra dependency for one audit."""

    def __init__(self):
        self.jar = http.cookiejar.CookieJar()
        self.opener = urllib.request.build_opener(
            urllib.request.HTTPCookieProcessor(self.jar))
        self.token = ""
        self.csrf = ""

    def _open(self, method, path, body=None, headers=None):
        headers = dict(headers or {})
        if method != "GET" and self.csrf:
            headers["x-csrf-token"] = self.csrf
        req = urllib.request.Request(f"{API}{path}", data=body, method=method,
                                     headers=headers)
        with self.opener.open(req, timeout=120) as res:
            raw = res.read()
            return json.loads(raw) if raw else {}

    def get(self, path):
        return self._open("GET", path)

    def post(self, path, payload=None):
        body = json.dumps(payload or {}).encode()
        return self._open("POST", path, body, {"content-type": "application/json"})

    def upload(self, path, filename, content):
        boundary = "----clipdesk-audit"
        body = (f"--{boundary}\r\nContent-Disposition: form-data; name=\"file\"; "
                f"filename=\"{filename}\"\r\nContent-Type: video/mp4\r\n\r\n"
                ).encode() + content + f"\r\n--{boundary}--\r\n".encode()
        return self._open("POST", path, body,
                          {"content-type": f"multipart/form-data; boundary={boundary}"})


def sign_in() -> Client:
    c = Client()
    c.csrf = c.get("/auth/csrf")["csrf"]
    out = c.post("/auth/dev/sign-in", {"display_name": "Alice"})
    c.token = out["token"]
    # The sign-in response rotates the CSRF cookie; use the value it just set.
    c.csrf = next((ck.value for ck in c.jar if ck.name == "clipdesk_csrf"), c.csrf)
    return c


def seed() -> dict:
    env = dict(os.environ)
    out = subprocess.run(
        [sys.executable, str(ROOT / "scripts/mission023_seed_isolated.py")],
        capture_output=True, text=True, env=env, check=True)
    return json.loads(out.stdout.strip().splitlines()[-1])


def upload(s: Client, idea_id: str) -> dict:
    return s.upload(f"/execution/ideas/{idea_id}/recordings?kind=capture",
                    "test-take.mp4", TAKE.read_bytes())


def wait_for(fn, timeout: int = 240, every: float = 2.0):
    deadline = time.time() + timeout
    last = None
    while time.time() < deadline:
        last = fn()
        if last:
            return last
        time.sleep(every)
    return last


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    subprocess.run([sys.executable, str(ROOT / "scripts/mission023_test_take.py"), str(TAKE)],
                   check=True)
    session = sign_in()
    token = session.token
    seeded = seed()
    idea_id = seeded["idea_id"]
    recording = upload(session, idea_id)
    recording_id = recording["id"]

    activity = session.get("/execution/brain/activity")
    next_action = (activity.get("state") or {}).get("next_action") or {}
    action = session.post(f"/execution/ideas/{idea_id}/brain/next", {})

    def action_done():
        items = session.get(f"/execution/ideas/{idea_id}/actions")["items"]
        row = next((a for a in items if a["id"] == action["id"]), None)
        return row if row and row["state"] in ("done", "blocked", "failed", "cancelled") else None

    finished = wait_for(action_done, timeout=300)

    def moments_ready():
        data = session.get(f"/studio/recordings/{recording_id}/moments")
        return data if data.get("moments") else None

    moments = wait_for(moments_ready, timeout=300)
    openings = session.post(f"/studio/ideas/{idea_id}/openings", {})
    chosen = None
    if openings.get("items"):
        chosen = session.post(
            f"/studio/openings/{openings['items'][0]['id']}/choose", {})

    # Screenshots in the real application, signed in as the test creator.
    from playwright.sync_api import sync_playwright

    shots = {}
    with sync_playwright() as p:
        browser = p.chromium.launch()
        context = browser.new_context(viewport={"width": 1440, "height": 1000})
        context.add_cookies([{"name": "clipdesk_session", "value": token,
                              "domain": "localhost", "path": "/"}])
        page = context.new_page()

        def shot(name: str, url: str, wait: int = 2500):
            page.goto(url)
            page.wait_for_timeout(wait)
            # The first-run tour is not part of the populated state we are
            # certifying; dismiss it if this session has not seen it.
            try:
                page.get_by_role("button", name="Skip tour").click(timeout=1500)
                page.wait_for_timeout(400)
            except Exception:  # noqa: BLE001
                pass
            path = OUT / f"{name}.jpeg"
            page.screenshot(path=str(path), full_page=False)
            shots[name] = str(path.relative_to(ROOT))

        shot("today", f"{WEB}/")
        shot("brain", f"{WEB}/brain", 3500)
        page.goto(f"{WEB}/studio/{idea_id}")
        page.wait_for_timeout(2500)
        # The Moments step is a client-side tab in the Studio workspace.
        try:
            page.get_by_role("button", name="Moments", exact=True).click(timeout=5000)
            page.wait_for_timeout(3000)
        except Exception:  # noqa: BLE001 - the screenshot still records the surface
            pass
        page.screenshot(path=str(OUT / "moments.jpeg"), full_page=False)
        shots["moments"] = "docs/mission-023/evidence/ux/moments.jpeg"
        browser.close()

    report = {
        "idea_id": idea_id, "recording_id": recording_id,
        "recording_seconds": recording.get("duration_seconds"),
        "brain_next": next_action,
        "queued_action": {k: action.get(k) for k in ("id", "action", "state", "job_id")},
        "finished_action": finished,
        "moments": [{"start": m["start"], "end": m["end"], "score": m["score"],
                     "reasons": m["reasons"]} for m in (moments or {}).get("moments", [])],
        "openings": openings.get("items", []),
        "chosen": chosen,
        "screenshots": shots,
    }
    (OUT / "audit.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps({k: report[k] for k in
                      ("idea_id", "recording_seconds", "brain_next", "finished_action")},
                     indent=2)[:1200])
    print(json.dumps({"moments": len(report["moments"]),
                      "openings": len(report["openings"])}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())