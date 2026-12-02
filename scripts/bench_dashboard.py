#!/usr/bin/env python3
"""Time the dashboard endpoints against a running API.

    CLIPDESK_SESSION=<cookie value> python scripts/bench_dashboard.py \
        [--base http://localhost:8000] [-n 20] [--cookie-name clipdesk_session]
        [--idea <idea id>]

The session cookie is read from the environment and is never printed. Reports
cold (first request) and warm P50/P95 over N requests, plus the response size,
for the new endpoints and the two overviews they replace.

`/dashboard` is cached per user for a few seconds, so its warm numbers are
reported twice: as served (cache hits included) and spaced past the TTL
(every request rebuilds from the database).
"""
from __future__ import annotations

import argparse
import os
import statistics
import sys
import time
import urllib.error
import urllib.request

ENDPOINTS = (
    ("/dashboard", "new"),
    ("/dashboard/activity", "new"),
    ("/ideas/feed?limit=20", "new"),
    ("/creator/overview", "old"),
    ("/admin/overview", "old"),
)
# Slightly above the longest server TTL (the old overviews cache for 10 s).
UNCACHED_GAP = {"/dashboard": 3.2, "/creator/overview": 10.2, "/admin/overview": 10.2}


def fetch(base: str, path: str, cookie: str) -> tuple[float, int, int]:
    request = urllib.request.Request(base + path, headers={"Cookie": cookie})
    started = time.perf_counter()
    try:
        with urllib.request.urlopen(request, timeout=60) as response:
            body = response.read()
            status = response.status
    except urllib.error.HTTPError as exc:
        body, status = exc.read(), exc.code
    return (time.perf_counter() - started) * 1000, status, len(body)


def pct(values: list[float], q: float) -> float:
    ordered = sorted(values)
    return ordered[min(len(ordered) - 1, round(q * (len(ordered) - 1)))]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--base", default=os.environ.get("CLIPDESK_API", "http://localhost:8000"))
    parser.add_argument("-n", type=int, default=20)
    parser.add_argument("--uncached", type=int, default=5,
                        help="requests spaced past the server cache TTL (0 to skip)")
    parser.add_argument("--cookie-name",
                        default=os.environ.get("CLIPDESK_SESSION_COOKIE", "clipdesk_session"))
    parser.add_argument("--idea", default="",
                        help="an idea id: time the idea-detail endpoints instead")
    args = parser.parse_args()
    value = os.environ.get("CLIPDESK_SESSION")
    if not value:
        print("set CLIPDESK_SESSION to a signed-in session cookie value", file=sys.stderr)
        return 2
    cookie = f"{args.cookie_name}={value}"
    base = args.base.rstrip("/")

    header = (f"{'endpoint':<24}{'':<5}{'status':>6}{'bytes':>8}{'cold':>8}"
              f"{'p50':>8}{'p95':>8}{'uncached p50':>14}")
    print(f"base={base} n={args.n}")
    print(header)
    endpoints = ENDPOINTS
    if args.idea:
        # What the idea page can request: the detail (on open) and the panels
        # that load only when their section is opened.
        endpoints = (
            (f"/ideas/{args.idea}", "open"),
            ("/me", "open"),
            (f"/ideas/{args.idea}/versions", "lazy"),
            (f"/ideas/{args.idea}/dossier", "lazy"),
            (f"/ideas/{args.idea}/publishing", "lazy"),
            (f"/ideas/{args.idea}/deepen", "lazy"),
            ("/director/team", "lazy"),
        )
    for path, generation in endpoints:
        path_label = path.replace(args.idea, "{id}") if args.idea else path
        if path in UNCACHED_GAP:
            time.sleep(UNCACHED_GAP[path])  # make the cold request a real miss
        cold, status, size = fetch(base, path, cookie)
        if status != 200:
            print(f"{path_label:<24}{generation:<5}{status:>6}{size:>8}{cold:>7.0f}ms"
                  f"{'-':>8}{'-':>8}{'-':>14}")
            continue
        warm = [fetch(base, path, cookie)[0] for _ in range(args.n)]
        uncached = "-"
        if path in UNCACHED_GAP and args.uncached:
            samples = []
            for _ in range(args.uncached):
                time.sleep(UNCACHED_GAP[path])
                samples.append(fetch(base, path, cookie)[0])
            uncached = f"{statistics.median(samples):.0f}ms"
        elif path not in UNCACHED_GAP:
            uncached = "(no cache)"
        print(f"{path_label:<24}{generation:<5}{status:>6}{size:>8}{cold:>7.0f}ms"
              f"{pct(warm, 0.5):>7.0f}ms{pct(warm, 0.95):>7.0f}ms{uncached:>14}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
