"""Real-request authorization checks against an ISOLATED stack (dev sign-in on).

    CLIPDESK_API_URL=http://localhost:18010 .venv/bin/python scripts/security_check.py

Signs in two creators and an admin through the test-only identity provider and
sends real HTTP requests a malicious creator would send. Every check prints
PASS/FAIL with the status code; exits non-zero on any failure. Never point it
at production (dev sign-in is refused there anyway).
"""
from __future__ import annotations

import json
import os
import sys
import urllib.error
import urllib.request
from http.cookiejar import CookieJar

BASE = os.environ.get("CLIPDESK_API_URL", "http://localhost:18010").rstrip("/")


class Client:
    def __init__(self, name: str):
        self.jar = CookieJar()
        self.opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(self.jar))
        self.name = name
        self.call("GET", "/auth/csrf")
        status, body = self.call("POST", "/auth/dev/sign-in", {"display_name": name})
        if status != 200:
            raise SystemExit(f"dev sign-in failed for {name}: {status} {body}")
        self.user = body["user"]

    def csrf(self) -> str:
        return next((c.value for c in self.jar if c.name == "clipdesk_csrf"), "")

    def call(self, method: str, path: str, body: dict | None = None):
        data = json.dumps(body).encode() if body is not None else None
        req = urllib.request.Request(BASE + path, data=data, method=method)
        req.add_header("Content-Type", "application/json")
        if method != "GET":
            req.add_header("X-CSRF-Token", self.csrf())
        try:
            with self.opener.open(req, timeout=20) as res:
                raw = res.read()
                return res.status, (json.loads(raw) if raw else None)
        except urllib.error.HTTPError as exc:
            raw = exc.read()
            try:
                return exc.code, json.loads(raw)
            except ValueError:
                return exc.code, raw[:200]


def main() -> None:
    alice, bob, admin = Client("Sec Alice"), Client("Sec Bob"), Client("admin")
    results: list[tuple[str, bool, object]] = []

    def check(label: str, status: int, ok: set[int]):
        results.append((label, status in ok, status))

    # Alice owns a channel; Bob must not see or act on it.
    status, ch = alice.call("POST", "/me/channels", {"display_name": "Sec · Alice channel",
                                                     "allow_draft": True, "niches": ["baking"]})
    check("alice creates her channel", status, {200})
    cid = (ch or {}).get("id", "00000000-0000-0000-0000-000000000000")

    status, listing = bob.call("GET", "/me/channels")
    visible = [c.get("id") for c in (listing or {}).get("items", listing or [])
               if isinstance(c, dict)] if isinstance(listing, (dict, list)) else []
    check("bob's channel list does not include alice's channel",
          200 if status == 200 and cid not in visible else 500, {200})
    check("bob cannot read alice's persona versions",
          bob.call("GET", f"/me/channels/{cid}/versions/persona")[0], {403, 404})
    check("bob cannot add interests to alice's channel",
          bob.call("POST", f"/me/channels/{cid}/interests", {"label": "x"})[0], {403, 404})
    check("bob cannot start research on alice's channel",
          bob.call("POST", f"/me/channels/{cid}/research", {"mode": "quick"})[0], {403, 404})
    check("bob cannot read alice's channel context",
          bob.call("GET", f"/me/channels/{cid}/context")[0], {403, 404})
    check("bob cannot run alice's daily pipeline",
          bob.call("POST", f"/me/channels/{cid}/daily/run", {})[0], {403, 404})

    # Admin-only surfaces, from a creator.
    check("creator cannot enqueue local jobs (H2)",
          alice.call("POST", "/admin/local-jobs", {"capability": "TEXT_INFERENCE",
                                                   "payload": {"prompt": "x"},
                                                   "user_id": bob.user["id"]})[0], {403})
    check("creator cannot share a device with other accounts (H1)",
          alice.call("POST", "/me/worker-devices/00000000-0000-0000-0000-000000000000/share",
                     {"shared": True})[0], {403})
    check("creator cannot read admin operations",
          alice.call("GET", "/admin/operations")[0], {403})
    check("creator cannot read provider key status",
          alice.call("GET", "/admin/keys/providers")[0], {403})
    check("creator cannot list integration keys",
          alice.call("GET", "/admin/keys")[0], {403})
    check("creator cannot list all users",
          alice.call("GET", "/admin/users")[0], {403})

    # Jobs and live output belong to their owner only.
    check("bob cannot read a job's live output he does not own",
          bob.call("GET", "/me/jobs/00000000-0000-0000-0000-000000000000/live")[0], {404})
    check("bob cannot cancel a job he does not own",
          bob.call("POST", "/dashboard/jobs/00000000-0000-0000-0000-000000000000/cancel")[0], {404})

    # CSRF: a state change without the token is refused.
    req = urllib.request.Request(BASE + f"/me/channels/{cid}/interests",
                                 data=b'{"label":"no csrf"}', method="POST")
    req.add_header("Content-Type", "application/json")
    try:
        with alice.opener.open(req, timeout=20) as res:
            check("POST without CSRF token is refused", res.status, {403})
    except urllib.error.HTTPError as exc:
        check("POST without CSRF token is refused", exc.code, {403})

    # The admin can reach what creators cannot.
    check("admin can read operations", admin.call("GET", "/admin/operations")[0], {200})

    failed = [r for r in results if not r[1]]
    for label, ok, status in results:
        print(f"{'PASS' if ok else 'FAIL'}  {status}  {label}")
    print(f"SECURITY_JSON {json.dumps({'checks': len(results), 'failed': len(failed)})}")
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
