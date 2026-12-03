"""Polling load test against an ISOLATED ClipDesk stack.

N simulated creators, each polling exactly like the open app does:

  * /api/dashboard/activity      every 4 s   (the Activity rail)
  * /api/me/jobs/{id}/live       every 1.5 s (live model output)
  * /api/ideas/{id}/studio       every 2 s   (Script Studio)
  * a page load (/ then /channels/{id}) every 20 s

All requests go through the web server (same-origin /api proxy), as a
browser's do. Each user may send its own X-Forwarded-For (``--per-user-ip``) so
the API's per-IP limits see distinct clients, as in production behind a trusted
proxy; without it every user shares one address (one NAT, or a proxy the API
does not trust).

Fixtures (isolated QA database only): one dev-sign-in user per simulated
creator, one planned channel, one queued inference job (an onboarding AI
request, so no external provider is called), and one idea cloned from an
existing idea row so the Studio poll reads a real record.

    CLIPDESK_WEB_URL=http://127.0.0.1:3220 .venv/bin/python scripts/qa_load.py \
        --users 10 25 50 --seconds 120 --per-user-ip

Prints one LOAD_JSON line per run and writes docs/screens/qa/journey-load.json.
"""
from __future__ import annotations

import argparse
import json
import os
import pathlib
import random
import re
import statistics
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
import uuid
from http.cookiejar import CookieJar

ROOT = pathlib.Path(__file__).resolve().parents[1]
WEB = os.environ.get("CLIPDESK_WEB_URL", "http://127.0.0.1:3220").rstrip("/")
DB_CONTAINER = os.environ.get("CLIPDESK_QA_DB_CONTAINER", "clipdesk-test-db-1")
DB_NAME = os.environ.get("CLIPDESK_QA_DB", "clipdesk_qa_f")
API_CONTAINER = os.environ.get("CLIPDESK_QA_API_CONTAINER", "clipdesk-qa-f")
OUT = ROOT / "docs" / "screens" / "qa" / "journey-load.json"

if ":3100" in WEB or DB_NAME == "clipdesk":
    raise SystemExit("refusing to run against what looks like the shared stack")


def psql(sql: str) -> str:
    out = subprocess.run(["docker", "exec", DB_CONTAINER, "psql", "-U", "clipdesk", "-d", DB_NAME,
                          "-Atc", sql], capture_output=True, text=True, timeout=60)
    return (out.stdout or out.stderr).strip()


class User:
    def __init__(self, n: int, per_user_ip: bool):
        self.jar = CookieJar()
        self.opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(self.jar))
        self.ip = f"10.{(n >> 8) & 255}.{n & 255}.{random.randint(2, 250)}" if per_user_ip else None
        self.name = f"QA Load {n} {uuid.uuid4().hex[:4]}"
        self.user_id = self.channel_id = self.job_id = self.idea_id = None

    def call(self, method: str, path: str, body=None, timeout: float = 30):
        data = json.dumps(body).encode() if body is not None else None
        req = urllib.request.Request(WEB + path, data=data, method=method)
        req.add_header("Content-Type", "application/json")
        if self.ip:
            req.add_header("X-Forwarded-For", self.ip)
        if method != "GET":
            req.add_header("X-CSRF-Token", next((c.value for c in self.jar if c.name == "clipdesk_csrf"), ""))
        t = time.monotonic()
        try:
            with self.opener.open(req, timeout=timeout) as res:
                raw = res.read()
                status = res.status
        except urllib.error.HTTPError as exc:
            raw, status = exc.read(), exc.code
        except Exception:  # noqa: BLE001 - timeouts and resets are errors
            raw, status = b"", 0
        ms = (time.monotonic() - t) * 1000
        try:
            parsed = json.loads(raw) if raw and raw[:1] in b"{[" else None
        except ValueError:
            parsed = None
        return status, parsed, ms

    def setup(self) -> bool:
        self.call("GET", "/api/auth/csrf")
        st, body, _ = self.call("POST", "/api/auth/dev/sign-in", {"display_name": self.name})
        if st != 200:
            print(f"sign-in {st} {body}", file=sys.stderr)
            return False
        self.user_id = body["user"]["id"]
        st, ch, _ = self.call("POST", "/api/me/channels", {
            "display_name": f"Load channel {self.name}", "allow_draft": True, "category": "Food",
            "niches": ["home cooking"], "persona": {"niche": "Home cooking", "audience": "students"}})
        self.channel_id = (ch or {}).get("id")
        st, q, _ = self.call("POST", "/api/onboarding/questions", {
            "category": "food", "niches": ["budget-meals"], "answers": {}, "ai": True})
        self.job_id = (q or {}).get("job_id") or ((q or {}).get("ai") or {}).get("job_id")
        return bool(self.channel_id)


def make_jobs(users: list[User]) -> int:
    """A 'running' inference job per user with live text, as a device writing
    would leave it (fixture rows; no device, no lease, never claimed)."""
    made = 0
    for u in users:
        if u.job_id:
            continue
        live = json.dumps({"live": {"text": "SIMULATED live output " * 40, "chars": 920, "tokens": 200,
                                    "phase": "generating", "model": "simulated:qa", "at": time.time()}})
        out = psql("INSERT INTO jobs (kind, capability, payload, user_id, state, result, stage) VALUES "
                   "('TEXT_INFERENCE', 'TEXT_INFERENCE', '{\"kind\": \"qa_load_fixture\"}', "
                   f"'{u.user_id}', 'running', '{live}', 'writing') RETURNING id")
        m = re.search(r"[0-9a-f-]{36}", out)
        if m:
            u.job_id = m.group(0)
            made += 1
    return made


def clone_ideas(users: list[User]) -> int:
    """Give every load user an idea of their own (fixture rows, QA DB only)."""
    cols = psql("SELECT string_agg(column_name, ',' ORDER BY ordinal_position) FROM information_schema.columns "
                "WHERE table_name = 'video_ideas' AND column_name NOT IN ('id', 'channel_id', 'owner_id')").strip()
    template = psql("SELECT id FROM video_ideas WHERE jsonb_typeof(script->'narrative') = 'array' "
                    "ORDER BY created_at LIMIT 1")
    if not template:
        return 0
    have_owner = psql("SELECT count(*) FROM information_schema.columns WHERE table_name = 'video_ideas' "
                      "AND column_name = 'owner_id'") == "1"
    made = 0
    for u in users:
        new_id = str(uuid.uuid4())
        extra_cols = ",channel_id" + (",owner_id" if have_owner else "")
        extra_vals = f",'{u.channel_id}'" + (f",'{u.user_id}'" if have_owner else "")
        sel = ",".join(f"md5(fingerprint || '{new_id}')" if c == "fingerprint" else c for c in cols.split(","))
        out = psql(f"INSERT INTO video_ideas (id,{cols}{extra_cols}) SELECT '{new_id}',{sel}{extra_vals} "
                   f"FROM video_ideas WHERE id = '{template}' RETURNING id")
        if new_id not in out and made == 0:
            print(f"clone failed: {out[-300:]}", file=sys.stderr)
        if new_id in out:
            u.idea_id = new_id
            made += 1
    return made


class Stats:
    def __init__(self):
        self.lock = threading.Lock()
        self.rows: dict[str, list[tuple[int, float]]] = {}

    def add(self, name: str, status: int, ms: float):
        with self.lock:
            self.rows.setdefault(name, []).append((status, ms))

    def summary(self) -> dict:
        out = {}
        everything = []
        for name, rows in sorted(self.rows.items()):
            everything += rows
            out[name] = self._one(rows)
        out["ALL"] = self._one(everything)
        return out

    @staticmethod
    def _one(rows):
        lat = sorted(ms for _, ms in rows)
        n = len(rows)
        if not n:
            return {"n": 0}
        q = statistics.quantiles(lat, n=100) if n >= 2 else [lat[0]] * 99
        codes: dict[str, int] = {}
        for s, _ in rows:
            codes[str(s)] = codes.get(str(s), 0) + 1
        errors = sum(1 for s, _ in rows if s == 0 or s >= 500)
        limited = sum(1 for s, _ in rows if s == 429)
        return {"n": n, "p50_ms": round(q[49], 1), "p95_ms": round(q[94], 1), "max_ms": round(lat[-1], 1),
                "error_rate": round(errors / n, 4), "rate_429": round(limited / n, 4), "codes": codes}


def poller(user: User, stats: Stats, name: str, path: str, every: float, stop: threading.Event):
    time.sleep(random.random() * every)
    while not stop.is_set():
        t = time.monotonic()
        st, _, ms = user.call("GET", path)
        stats.add(name, st, ms)
        stop.wait(max(0.0, every - (time.monotonic() - t)))


def page_loader(user: User, stats: Stats, every: float, stop: threading.Event):
    time.sleep(random.random() * every)
    while not stop.is_set():
        for name, path in (("page /", "/"), ("page /channels/{id}", f"/channels/{user.channel_id}")):
            st, _, ms = user.call("GET", path, timeout=60)
            stats.add(name, st, ms)
        stop.wait(every)


def pool_signals(since: str) -> dict:
    logs = subprocess.run(["docker", "logs", "--since", since, API_CONTAINER], capture_output=True,
                          text=True, timeout=60)
    text = logs.stdout + logs.stderr
    return {
        "pool_timeouts": len(re.findall(r"PoolTimeout|couldn't get a connection|pool.*timeout", text, re.I)),
        "pool_warnings": len(re.findall(r"pool", text, re.I)),
        "tracebacks": text.count("Traceback"),
        "lines_500": len(re.findall(r'" 5\d\d ', text)),
        "lines_429": len(re.findall(r'" 429 ', text)),
    }


def db_connections() -> str:
    return psql(f"SELECT count(*) FILTER (WHERE state = 'active') || ' active / ' || count(*) || ' total' "
                f"FROM pg_stat_activity WHERE datname = '{DB_NAME}'")


def run(n: int, seconds: int, per_user_ip: bool, pool: list[User]) -> dict:
    users = pool[:n]
    stats = Stats()
    stop = threading.Event()
    threads = []
    for u in users:
        specs = [("dashboard/activity (4 s)", "/api/dashboard/activity", 4.0)]
        if u.job_id:
            specs.append(("me/jobs/{id}/live (1.5 s)", f"/api/me/jobs/{u.job_id}/live", 1.5))
        if u.idea_id:
            specs.append(("ideas/{id}/studio (2 s)", f"/api/ideas/{u.idea_id}/studio", 2.0))
        for name, path, every in specs:
            threads.append(threading.Thread(target=poller, args=(u, stats, name, path, every, stop), daemon=True))
        threads.append(threading.Thread(target=page_loader, args=(u, stats, 20.0, stop), daemon=True))
    since = time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime())
    samples = []
    t0 = time.monotonic()
    for t in threads:
        t.start()
    while time.monotonic() - t0 < seconds:
        time.sleep(10)
        samples.append(db_connections())
    stop.set()
    for t in threads:
        t.join(timeout=70)
    out = {"users": n, "seconds": seconds, "per_user_ip": per_user_ip,
           "requests_per_second": round(sum(len(v) for v in stats.rows.values()) / seconds, 1),
           "endpoints": stats.summary(), "api_log": pool_signals(since), "db_connections_samples": samples}
    print("LOAD_JSON " + json.dumps(out), flush=True)
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--users", type=int, nargs="+", default=[10, 25, 50])
    ap.add_argument("--seconds", type=int, default=120)
    ap.add_argument("--per-user-ip", action="store_true")
    ap.add_argument("--label", default="")
    args = ap.parse_args()
    need = max(args.users)
    pool = [User(i + 1, args.per_user_ip) for i in range(need)]
    t = time.monotonic()
    ok = 0
    for u in pool:
        ok += u.setup()
        if not u.ip:
            time.sleep(0.7)  # dev sign-in shares the auth budget on one address
    cloned = clone_ideas(pool)
    make_jobs(pool)
    print(f"setup: {ok}/{need} users, {sum(1 for u in pool if u.job_id)} jobs, {cloned} ideas in "
          f"{time.monotonic() - t:.0f}s", flush=True)
    results = [run(n, args.seconds, args.per_user_ip, pool) for n in args.users]
    try:
        current = json.loads(OUT.read_text())
    except (OSError, ValueError):
        current = {}
    current[args.label or ("per_user_ip" if args.per_user_ip else "single_ip")] = results
    OUT.write_text(json.dumps(current, indent=1))


if __name__ == "__main__":
    main()
