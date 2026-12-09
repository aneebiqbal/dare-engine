#!/usr/bin/env python3
"""Export the Mission 006 Breakthrough Pulse production package.

Signs in through the development identity provider, reads the stored idea, its
production package and its recording plan through the real API, and writes a
creator-facing deliverable plus the raw JSON evidence.

    CLIPDESK_WEB_URL=http://127.0.0.1:3120 .venv/bin/python \
        scripts/mission006_export_bp.py --out docs/mission-006/breakthrough-pulse
"""
from __future__ import annotations

import argparse
import json
import os
import pathlib
import urllib.request

ROOT = pathlib.Path(__file__).resolve().parents[1]
IDEA = "8ac9ee25-66b4-4c9d-a9bc-22173f2622c0"


def _request(base: str, path: str, method: str = "GET", body: dict | None = None,
             cookies: dict | None = None, csrf: str | None = None):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(base + path, data=data, method=method)
    req.add_header("Content-Type", "application/json")
    if csrf:
        req.add_header("x-csrf-token", csrf)
    if cookies:
        req.add_header("Cookie", "; ".join(f"{k}={v}" for k, v in cookies.items()))
    with urllib.request.urlopen(req, timeout=30) as resp:
        set_cookie = resp.headers.get("Set-Cookie", "")
        return json.loads(resp.read().decode()), set_cookie


def _cookies_from(set_cookie: str) -> dict:
    out = {}
    for part in set_cookie.split(","):
        seg = part.split(";")[0].strip()
        if "=" in seg:
            k, v = seg.split("=", 1)
            out[k] = v
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default=os.environ.get("CLIPDESK_WEB_URL", "http://127.0.0.1:3120"))
    ap.add_argument("--out", default="docs/mission-006/breakthrough-pulse")
    args = ap.parse_args()
    base = args.base.rstrip("/")
    out = ROOT / args.out
    out.mkdir(parents=True, exist_ok=True)

    cookies: dict = {}
    payload, sc = _request(base, "/api/auth/csrf")
    cookies.update(_cookies_from(sc))
    _, sc = _request(base, "/api/auth/dev/sign-in", "POST",
                     {"display_name": "Admin"}, cookies, payload["csrf"])
    cookies.update(_cookies_from(sc))
    csrf = cookies.get("clipdesk_csrf", "")

    detail, _ = _request(base, f"/api/ideas/{IDEA}", cookies=cookies)
    package, _ = _request(base, f"/api/production/ideas/{IDEA}/package", cookies=cookies)
    plan, _ = _request(base, f"/api/production/ideas/{IDEA}/plan", cookies=cookies)

    (out / "idea-detail.json").write_text(json.dumps(detail, indent=2))
    (out / "package.json").write_text(json.dumps(package, indent=2))
    (out / "plan.json").write_text(json.dumps(plan, indent=2))

    script = detail.get("script") or {}
    narrative = script.get("narrative") or []
    lines = [f"# {detail.get('title')}", ""]
    meta = {
        "Channel": (detail.get("channel_name") or ""),
        "Tier": detail.get("tier_label"),
        "Readiness": detail.get("readiness"),
        "Narration": (detail.get("delivery") or {}).get("narration"),
        "Package": (detail.get("delivery") or {}).get("package"),
        "Recordable": (detail.get("delivery") or {}).get("recordable"),
        "Scenes": len(narrative),
        "Spoken words": sum(len((b.get("narration") or "").split()) for b in narrative),
        "Estimated minutes": script.get("estimated_minutes"),
        "Production effort": script.get("production_effort"),
    }
    lines += ["| Field | Value |", "| --- | --- |"]
    lines += [f"| {k} | {v} |" for k, v in meta.items()]
    lines += ["", f"**Angle:** {detail.get('angle')}", ""]
    lines += ["## Hook", "", f"> {script.get('hook')}", ""]
    lines += ["## Scene-by-scene", ""]
    for b in narrative:
        lines.append(f"### {b.get('beat')}")
        lines.append("")
        lines.append(str(b.get("narration") or "").replace("\n", "\n\n"))
        lines.append("")
        if b.get("show"):
            lines.append(f"*Show:* {b['show']}")
        if b.get("camera"):
            lines.append(f"*Camera:* {b['camera']}")
        if b.get("broll"):
            lines.append(f"*B-roll:* {b['broll']}")
        lines.append("")
    lines += ["## Preparation", ""]
    for item in (package.get("preparation") or []):
        if isinstance(item, dict):
            lines.append(f"- {item.get('text') or item}")
        else:
            lines.append(f"- {item}")
    lines += ["", "## Publishing", ""]
    pub = package.get("publication") or {}
    for t in (pub.get("title_options") or []):
        lines.append(f"- {t}")
    lines += ["", "## Fact-check", "", f"Readiness: {detail.get('readiness')}"]
    (out / "deliverable.md").write_text("\n".join(lines))
    print(f"wrote {out} ({len(narrative)} scenes)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
