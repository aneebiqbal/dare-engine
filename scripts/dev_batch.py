#!/usr/bin/env python3
"""A multi-topic research batch against a running dev stack.

Creates (or reuses) one channel, adds every topic as an interest, starts one
research run each, waits a bounded time, then reports what actually happened:
evidence, video references, the brief, and the exact reason a run stopped. A run
that stops early keeps whatever it stored — the script never discards partial
results, and it never presents a stopped run as a success.

    scripts/dev_batch.py --ref @handle --topic "video editing" \
        --topic "AI editing" --wait 180
"""
from __future__ import annotations

import argparse
import http.cookiejar
import json
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

API = "http://127.0.0.1:8010"


class Client:
    def __init__(self, base: str) -> None:
        self.base = base.rstrip("/")
        self.jar = http.cookiejar.CookieJar()
        self.opener = urllib.request.build_opener(
            urllib.request.HTTPCookieProcessor(self.jar))

    def _csrf(self) -> str:
        with self.opener.open(f"{self.base}/auth/csrf", timeout=10) as r:
            return json.load(r)["csrf"]

    def post(self, path: str, payload: dict | None = None) -> tuple[int, dict]:
        body = json.dumps(payload or {}).encode()
        req = urllib.request.Request(
            f"{self.base}{path}", data=body, method="POST",
            headers={"Content-Type": "application/json",
                     "X-CSRF-Token": self._csrf()})
        try:
            with self.opener.open(req, timeout=120) as r:
                return r.status, json.load(r)
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read() or b"{}")

    def get(self, path: str) -> tuple[int, dict]:
        try:
            with self.opener.open(f"{self.base}{path}", timeout=60) as r:
                return r.status, json.load(r)
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read() or b"{}")

    def sign_in(self, name: str) -> dict:
        status, body = self.post("/auth/dev/sign-in", {"display_name": name})
        if status != 200:
            raise SystemExit(f"sign-in failed: {status} {body}")
        return body["user"]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--api", default=API)
    ap.add_argument("--user", default="Creator")
    ap.add_argument("--ref", required=True)
    ap.add_argument("--name", default="")
    ap.add_argument("--topic", action="append", required=True)
    ap.add_argument("--mode", default="quick")
    ap.add_argument("--wait", type=float, default=180.0)
    ap.add_argument("--force", action="store_true",
                    help="start a new run per interest even when one already exists")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()

    c = Client(args.api)
    user = c.sign_in(args.user)
    print(f"signed in {user['display_name']} ({user['id']})")

    _, channels = c.get("/me/channels")
    channel = next((x for x in channels.get("items", [])
                    if x.get("handle") == args.ref), None)
    if channel is None:
        status, channel = c.post("/me/channels", {
            "ref": args.ref, "display_name": args.name or args.ref,
            "platform": "youtube", "allow_draft": True})
        if status != 200:
            raise SystemExit(f"could not attach channel: {status} {channel}")
        print(f"attached channel {channel['id']}")
    else:
        print(f"reusing channel {channel['id']}")
    cid = channel["id"]

    _, before = c.get(f"/me/channels/{cid}/interests")
    known = {i["label"].lower() for i in before.get("items", [])}
    new = [t for t in args.topic if t.lower() not in known]
    if new:
        status, body = c.post(f"/me/channels/{cid}/interests",
                              {"items": [{"label": t, "source": "user"} for t in new]})
        if status != 200:
            raise SystemExit(f"could not add interests: {status} {body}")
        print(f"added {len(new)} interest(s)")
    _, interests = c.get(f"/me/channels/{cid}/interests")
    by_label = {i["label"].lower(): i for i in interests.get("items", [])}

    status, started = c.post(f"/me/channels/{cid}/research",
                             {"mode": args.mode, "more": bool(args.force)})
    if status != 200:
        raise SystemExit(f"research did not start: {status} {started}")
    run_ids = [r["run_id"] for r in started.get("runs", []) if r.get("run_id")]
    print(f"started {len(started.get('runs', []))} run(s): {run_ids}")

    deadline = time.monotonic() + max(5.0, args.wait)
    last = None
    while time.monotonic() < deadline:
        _, runs = c.get(f"/me/channels/{cid}/research?limit=20")
        current = [r for r in runs.get("runs", [])
                   if r["id"] in {x for x in run_ids if x}]
        if not current:
            current = runs.get("runs", [])[:len(args.topic)]
        snapshot = [(r["id"], r.get("status"), r.get("stage")) for r in current]
        if snapshot != last:
            print("  ", snapshot)
            last = snapshot
        if current and all(r.get("status") in ("done", "failed", "partially_completed",
                                                "cancelled") for r in current):
            break
        time.sleep(5)

    _, runs = c.get(f"/me/channels/{cid}/research?limit=20")
    _, disc = c.get(f"/me/channels/{cid}/discovery?limit=200")
    report = {"channel": cid, "quota": disc.get("quota"), "runs": [],
              "videos": disc.get("count"), "briefs": len(disc.get("briefs") or [])}
    for r in runs.get("runs", []):
        counters = r.get("counters") or {}
        report["runs"].append({
            "id": r["id"], "status": r.get("status"), "stage": r.get("stage"),
            "detail": r.get("detail"),
            "evidence": counters.get("evidence"),
            "videos_discovered": counters.get("videos_discovered"),
            "providers": counters.get("providers"),
            "failures": counters.get("failures"),
            "brief": bool(counters.get("brief")),
            "queries": (counters.get("video_counts") or {}).get("queries"),
            "units": (counters.get("video_counts") or {}).get("units"),
            "per_query": (counters.get("video_counts") or {}).get("per_query"),
        })
    if args.json:
        print(json.dumps(report, indent=2))
    else:
        print(json.dumps(report, indent=2))
    # A run that stopped early is a finding, not a failure of the batch: exit 0
    # so callers can read the report; the statuses carry the truth.
    return 0


if __name__ == "__main__":
    sys.exit(main())
