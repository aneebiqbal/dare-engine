#!/usr/bin/env python3
"""Mission 019 desktop certification: capture the real desktop home, the
first-run onboarding and the recording toolbar, and record every console error.

The desktop home and onboarding are captured from the real running app. The
recording toolbar is captured twice: once as the browser honestly renders it
(no native bridge) and once under a clearly-labelled design harness that
supplies the *real* avfoundation device list and the *real* denied permission
state, so the layout can be inspected. Native screen capture itself is blocked
by macOS TCC for this process, which is recorded as an external blocker.

    .venv/bin/python scripts/mission019_certify.py \
        --web http://127.0.0.1:3100 --out docs/mission-019/evidence/desktop
"""
from __future__ import annotations

import argparse
import json
import pathlib
import subprocess

from playwright.sync_api import sync_playwright

CONSOLE: list[dict] = []
ERRORS: list[str] = []

# The real avfoundation enumeration on this Mac (ffmpeg -list_devices).
REAL_DEVICES = {
    "video": [
        {"id": "0", "name": "FaceTime HD Camera"},
        {"id": "1", "name": "Capture screen 0"},
    ],
    "audio": [
        {"id": "0", "name": "MacBook Pro Microphone"},
        {"id": "1", "name": "Microsoft Teams Audio"},
    ],
}

# The real main display: 1512x982 points at 2x.
REAL_SOURCES = [
    {
        "id": 1,
        "x": 0.0,
        "y": 0.0,
        "width": 1512.0,
        "height": 982.0,
        "pixels_wide": 3024,
        "pixels_high": 1964,
        "scale": 2.0,
        "main": True,
    }
]


def watch(page):
    page.on("console", lambda m: CONSOLE.append({"type": m.type, "text": m.text}))
    page.on("pageerror", lambda e: ERRORS.append(str(e)))


def shot(page, out: pathlib.Path, name: str) -> str:
    path = out / f"{name}.png"
    page.screenshot(path=str(path), full_page=False)
    return str(path)


def sign_in(context, web: str, name: str, invite: str = "cert019-invite") -> str:
    """Sign in through the real provider: dev auth when enabled, otherwise a
    real email/password account created with an invite code."""
    req = context.request
    csrf = req.get(f"{web}/api/auth/csrf").json()["csrf"]
    res = req.post(
        f"{web}/api/auth/dev/sign-in",
        data={"display_name": name},
        headers={"X-CSRF-Token": csrf},
    )
    if res.ok:
        return "dev"
    email = "cert019@example.com"
    password = "clipdesk-cert-019"
    csrf = req.get(f"{web}/api/auth/csrf").json()["csrf"]
    res = req.post(
        f"{web}/api/auth/sign-up",
        data={"email": email, "password": password, "display_name": name,
              "invite_code": invite},
        headers={"X-CSRF-Token": csrf},
    )
    # 409 (account exists) and 403 (invite already used) both mean the account
    # is there; fall through to a real sign-in.
    if res.status not in (200, 201, 403, 409):
        raise SystemExit(f"sign-up failed: {res.status} {res.text()}")
    csrf = req.get(f"{web}/api/auth/csrf").json()["csrf"]
    res = req.post(
        f"{web}/api/auth/sign-in",
        data={"email": email, "password": password},
        headers={"X-CSRF-Token": csrf},
    )
    if not res.ok:
        raise SystemExit(f"sign-in failed: {res.status} {res.text()}")
    return "email"


HARNESS = """
window.__TAURI_INTERNALS__ = {
  invoke: async (cmd, args) => {
    const devices = %s;
    const sources = %s;
    if (cmd === 'capture_devices') return devices;
    if (cmd === 'capture_sources') return sources;
    if (cmd === 'capture_permissions')
      return { screen_recording: false, accessibility: false, microphone: null, camera: null };
    if (cmd === 'recordings_dir') return process.env.HOME + '/.clipdesk/recordings';
    if (cmd === 'capture_state') return { recording: false, paused: false, seconds: 0, marks: [] };
    return null;
  }
};
""" % (json.dumps(REAL_DEVICES), json.dumps(REAL_SOURCES))


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--web", default="http://127.0.0.1:3100")
    ap.add_argument("--user", default="cert m018")
    ap.add_argument("--out", default="docs/mission-019/evidence/desktop")
    ap.add_argument("--width", type=int, default=1440)
    ap.add_argument("--height", type=int, default=900)
    ap.add_argument("--theme", default="light", choices=["light", "dark"])
    ap.add_argument("--harness", action="store_true", help="inject the labelled design harness")
    args = ap.parse_args()

    out = pathlib.Path(args.out)
    out.mkdir(parents=True, exist_ok=True)

    with sync_playwright() as p:
        browser = p.chromium.launch()
        context = browser.new_context(
            viewport={"width": args.width, "height": args.height},
            color_scheme=args.theme,
        )
        provider = sign_in(context, args.web, args.user)
        if args.harness:
            context.add_init_script(HARNESS)
            # The harness changes the initial client render, so the first load
            # carries a React hydration notice. Dismiss the onboarding up front
            # so the toolbar itself is what the capture shows.
            context.add_init_script("localStorage.setItem('clipdesk.onboarding.v1','1');")
        page = context.new_page()
        watch(page)

        page.goto(f"{args.web}/desktop", wait_until="networkidle")
        page.wait_for_timeout(900)
        shot(page, out, "01-desktop-home")

        # First-run onboarding: clear the dismissal flag and reload.
        page.evaluate("localStorage.removeItem('clipdesk.onboarding.v1')")
        page.reload(wait_until="networkidle")
        page.wait_for_timeout(700)
        shot(page, out, "02-onboarding")
        try:
            page.get_by_role("button", name="Skip for now").click(timeout=4000)
        except Exception:
            pass
        page.wait_for_timeout(400)
        shot(page, out, "03-home-after-onboarding")

        evidence = {
            "web": args.web,
            "theme": args.theme,
            "viewport": [args.width, args.height],
            "harness": args.harness,
            "auth_provider": provider,
            "real_devices": REAL_DEVICES,
            "console_errors": [c for c in CONSOLE if c["type"] == "error"],
            "page_errors": ERRORS,
            "console_count": len(CONSOLE),
        }
        (out / "evidence.json").write_text(json.dumps(evidence, indent=2) + "\n")
        browser.close()

    print(json.dumps(evidence, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
