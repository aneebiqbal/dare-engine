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
if BASE.rstrip("/").endswith(":8000") and os.environ.get("SECURITY_CHECK_ALLOW_MAIN") != "1":
    # The main stack's API may point at a shared database; the checks create
    # users, channels and research runs there. Opt in explicitly.
    raise SystemExit("refusing :8000 (main stack) unless SECURITY_CHECK_ALLOW_MAIN=1")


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


DENY = {403, 404}


def _alice_fixtures(alice: Client, cid: str) -> dict:
    """Real objects owned by Alice: an interest, a research run with an idea and
    jobs (via a SIMULATED device from scripts/qa_journeys.py when available),
    a daily report and a paired device. ISOLATED stacks only."""
    import time

    fx: dict = {"cid": cid}
    alice.call("POST", f"/me/channels/{cid}/interests", {"label": "Air fryer meal prep", "source": "user"})
    status, its = alice.call("GET", f"/me/channels/{cid}/interests")
    fx["interest"] = ((its or {}).get("items") or [{}])[0].get("id", ZERO)
    device = None
    try:
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        from qa_journeys import FakeDevice, psql  # noqa: WPS433 - optional helper

        device = FakeDevice(alice, name="SIMULATED security device").start()
        fx["device"] = device.device_id
    except Exception as exc:  # noqa: BLE001 - checks still run with synthetic ids
        print(f"note: no simulated device ({exc}); idea-level checks use random ids")
        psql = None
    status, started = alice.call("POST", f"/me/channels/{cid}/research", {"interest_id": fx["interest"]})
    run = ((started or {}).get("runs") or [{}])[0]
    fx["run"] = run.get("run_id") or ZERO
    fx["idea"] = ZERO
    fx["job"] = ZERO
    if psql:
        end = time.monotonic() + 180
        while time.monotonic() < end:
            st = psql(f"SELECT status FROM research_runs WHERE id = '{fx['run']}'")
            if st in ("done", "partially_completed", "failed", "cancelled", "budget_exhausted"):
                break
            time.sleep(3)
        fx["idea"] = psql(f"SELECT id FROM video_ideas WHERE channel_id = '{cid}' LIMIT 1") or ZERO
        fx["job"] = psql(f"SELECT id FROM jobs WHERE user_id = '{alice.user['id']}' "
                         "AND capability LIKE '%INFERENCE' LIMIT 1") or ZERO
        if fx["idea"] == ZERO:
            print("note: Alice's run produced no idea; idea-level checks use a random id")
    if device:
        device.stop()
    status, daily = alice.call("POST", f"/me/channels/{cid}/daily/run", {})
    fx["report"] = ((daily or {}).get("report") or {}).get("id") or ZERO
    status, ref = alice.call("POST", f"/me/channels/{cid}/references",
                             {"ref": "@veritasium", "label": "QA reference"})
    fx["reference"] = (ref or {}).get("id") or ZERO
    return fx


ZERO = "00000000-0000-0000-0000-000000000000"


def extended_checks(alice: Client, bob: Client, cid: str, check) -> None:
    """Cross-account checks on production, Script Studio, daily, memory,
    export, ideas, runs, jobs and devices, with REAL ids Alice owns."""
    fx = _alice_fixtures(alice, cid)
    idea, run, job, rep, iid = fx["idea"], fx["run"], fx["job"], fx["report"], fx["interest"]
    real = idea != ZERO
    print(f"fixtures: idea={'real' if real else 'synthetic'} run={'real' if run != ZERO else 'synthetic'} "
          f"job={'real' if job != ZERO else 'synthetic'} report={'real' if rep != ZERO else 'synthetic'}")

    def deny(label, method, path, body=None, ok=DENY):
        check(label, bob.call(method, path, body)[0], ok)

    # Ideas and dossier/PDF.
    for method, path, body in (
        ("GET", f"/ideas/{idea}", None), ("PATCH", f"/ideas/{idea}", {"status": "approved"}),
        ("GET", f"/ideas/{idea}/versions", None), ("GET", f"/ideas/{idea}/dossier", None),
        ("GET", f"/ideas/{idea}/pdf", None), ("GET", f"/ideas/{idea}/publishing", None),
        ("POST", f"/ideas/{idea}/publishing/record", {"platform": "youtube_long"}),
        ("POST", f"/ideas/{idea}/feedback", {"code": "too_generic"}),
        ("POST", f"/ideas/{idea}/review", {}), ("POST", f"/ideas/{idea}/regenerate", {}),
        ("POST", f"/ideas/{idea}/deepen", {}), ("GET", f"/ideas/{idea}/deepen", None),
        ("POST", f"/ideas/{idea}/assign", {"user_id": bob.user["id"]}),
        ("POST", f"/ideas/{idea}/production-review", {"decision": "approve"}),
        ("GET", f"/ideas/{idea}/repair-hints", None),
    ):
        deny(f"bob cannot {method} {path.replace(idea, '{alice idea}')}", method, path, body)
    # "seen" silently ignores ideas the caller cannot view (200, no row).
    check("bob marking alice's idea seen is a no-op", bob.call("POST", f"/ideas/{idea}/seen", {})[0],
          DENY | {200})
    # Script Studio.
    for method, path, body in (
        ("GET", f"/ideas/{idea}/studio", None), ("POST", f"/ideas/{idea}/studio/improve-hook", {}),
        ("POST", f"/ideas/{idea}/studio/rewrite-beat", {"beat_index": 0}),
        ("POST", f"/ideas/{idea}/studio/verify-claims", {}),
        ("POST", f"/ideas/{idea}/studio/apply-hook", {"hook": "x"}),
    ):
        deny(f"bob cannot {method} {path.replace(idea, '{alice idea}')} (studio)", method, path, body)
    # Production.
    for method, path, body in (
        ("GET", f"/production/ideas/{idea}/plan", None), ("GET", f"/production/ideas/{idea}/package", None),
        ("POST", f"/production/ideas/{idea}/checklist", {"item": "script", "done": True}),
        ("POST", f"/production/ideas/{idea}/outcome", {"views": 1}),
        ("POST", "/production/move", {"idea_id": idea, "to_lane": "editing"}),
        ("POST", "/projects/from-idea", {"idea_id": idea}),
    ):
        deny(f"bob cannot {method} {path.replace(idea, '{alice idea}')} (production)", method, path, body)
    status, bulk = bob.call("POST", "/production/bulk", {"action": "start_production", "idea_ids": [idea]})
    leaked = status == 200 and any(r.get("ok") for r in (bulk or {}).get("results", []))
    check("bob's production bulk action skips alice's idea", 403 if not leaked else 200, DENY | {422})
    status, board = bob.call("GET", "/production/board")
    check("bob's production board does not show alice's idea",
          404 if idea not in str(board) else 200, DENY)
    status, fb = bob.call("GET", f"/production/feedback?channel_id={cid}")
    check("bob's production feedback does not include alice's channel",
          404 if (status != 200 or idea not in str(fb)) else 200, DENY)
    # Daily intelligence and memory.
    for method, path, body in (
        ("GET", f"/me/channels/{cid}/daily", None),
        ("PUT", f"/me/channels/{cid}/daily/settings", {"enabled": True}),
        ("GET", f"/me/channels/{cid}/daily/reports/{rep}", None),
        ("POST", f"/me/channels/{cid}/daily/reports/{rep}/cancel", {}),
        ("GET", f"/me/channels/{cid}/memory", None),
    ):
        deny(f"bob cannot {method} {path.replace(cid, '{alice ch}').replace(rep, '{report}')}", method, path, body)
    # Channel management.
    for method, path, body in (
        ("GET", f"/me/channels/{cid}/automation", None),
        ("PUT", f"/me/channels/{cid}/automation", {"enabled": True}),
        ("GET", f"/me/channels/{cid}/connect-url", None),
        ("POST", f"/me/channels/{cid}/context/refresh", {}), ("POST", f"/me/channels/{cid}/context/cancel", {}),
        ("PUT", f"/me/channels/{cid}/context", {"fields": {}}),
        ("POST", f"/me/channels/{cid}/refresh", {}), ("GET", f"/me/channels/{cid}/references", None),
        ("POST", f"/me/channels/{cid}/references", {"ref": "@x"}),
        ("GET", f"/me/channels/{cid}/research", None),
        ("POST", f"/me/channels/{cid}/research/batch", {"interest_ids": [iid]}),
        ("GET", f"/me/channels/{cid}/interests", None),
        ("PATCH", f"/me/channels/{cid}/interests/{iid}", {"label": "pwned"}),
        ("DELETE", f"/me/channels/{cid}/interests/{iid}", None),
        ("POST", f"/me/channels/{cid}/interests/suggest", {}),
        ("POST", f"/me/channels/{cid}/disconnect", {}),
        ("DELETE", f"/me/channels/{cid}", None),
    ):
        deny(f"bob cannot {method} {path.replace(cid, '{alice ch}')}", method, path, body)
    # Validation runs before the ownership check on these two: a 422 is still
    # a refusal (nothing changes), reported separately so it stays visible.
    for method, path, body in (("PUT", f"/me/channels/{cid}", {"display_name": "pwned"}),
                               ("PATCH", f"/me/channels/{cid}/references/{fx['reference']}", {"label": "x"})):
        deny(f"bob cannot {method} {path.replace(cid, '{alice ch}')} (422 = refused before ownership)",
             method, path, body, ok=DENY | {422})
    # Research runs, jobs, devices.
    for method, path, body in (
        ("GET", f"/me/research-runs/{run}/events", None),
        ("POST", f"/me/research-runs/{run}/pause", {}), ("POST", f"/me/research-runs/{run}/resume", {}),
        ("POST", f"/me/research-runs/{run}/instructions", {"text": "pwned"}),
        ("POST", f"/me/research-runs/{run}/cancel", {}),
        ("GET", f"/me/jobs/{job}/live", None), ("POST", f"/dashboard/jobs/{job}/cancel", {}),
        ("POST", f"/me/worker-devices/{fx.get('device', ZERO)}/revoke", {}),
        ("POST", f"/me/worker-devices/{fx.get('device', ZERO)}/share", {"shared": False}),
    ):
        deny(f"bob cannot {method} {path.replace(run, '{run}').replace(job, '{job}')}", method, path, body)
    # Lists and the account export never contain Alice's objects.
    for path in ("/ideas", f"/ideas?channel_id={cid}", "/ideas/feed", "/dashboard", "/dashboard/activity",
                 "/history", "/me/worker-devices"):
        status, body = bob.call("GET", path)
        leaked = any(x in json.dumps(body) for x in (cid, idea if real else "~~", run if run != ZERO else "~~"))
        check(f"bob's {path} does not leak alice's ids", 200 if not leaked else 500, {200})
    status, export = bob.call("GET", "/account/export")
    # Bob's own audit log names the ids he tried (e.g. production.bulk); that is
    # his own action record, not Alice's data.
    scan = {k: v for k, v in (export or {}).items() if k != "audit_log"} if isinstance(export, dict) else export
    leaked = any(x in json.dumps(scan) for x in (cid, idea if real else "~~"))
    check("bob's account export contains none of alice's data", 200 if status == 200 and not leaked else 500, {200})
    # Alice still has everything.
    check("alice still owns her channel after bob's attempts",
          alice.call("GET", f"/me/channels/{cid}/context")[0], {200})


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
                     {"shared": True})[0], {403, 404})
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

    extended_checks(alice, bob, cid, check)

    failed = [r for r in results if not r[1]]
    for label, ok, status in results:
        print(f"{'PASS' if ok else 'FAIL'}  {status}  {label}")
    print(f"SECURITY_JSON {json.dumps({'checks': len(results), 'failed': len(failed)})}")
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
