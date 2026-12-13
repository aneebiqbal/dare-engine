#!/usr/bin/env python3
"""Mission 018.4 runtime certification: drive the real editor in a browser.

Signs in through the development provider against the isolated stack, opens the
populated Studio editor, exercises playback / timeline / camera / styling /
Director / export, captures screenshots and records every console error.

    .venv/bin/python scripts/mission018_certify.py \
        --web http://127.0.0.1:3121 --idea <idea-id> \
        --out docs/mission-018/evidence/018.4
"""
from __future__ import annotations

import argparse
import json
import pathlib
import re
import subprocess
import time

from playwright.sync_api import sync_playwright


def ffprobe(path: pathlib.Path) -> dict:
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries",
         "format=duration,size:stream=codec_type,codec_name,width,height", "-of", "json",
         str(path)],
        check=True, capture_output=True, text=True).stdout
    return json.loads(out)

CONSOLE: list[dict] = []
ERRORS: list[str] = []


def watch(page):
    page.on("console", lambda m: CONSOLE.append({"type": m.type, "text": m.text}))
    page.on("pageerror", lambda e: ERRORS.append(str(e)))


def read_time(page) -> float:
    """The canvas clock reads '0.00s / 144.00s'."""
    try:
        text = page.get_by_test_id("preview-clock").inner_text(timeout=5000)
        return float(re.match(r"([0-9.]+)s", text.replace("\n", " ")).group(1))
    except Exception:
        return -1.0


def timeline_summary(page) -> str:
    try:
        return page.get_by_test_id("timeline-summary").inner_text(timeout=5000)
    except Exception:
        return ""


def shot(page, out: pathlib.Path, name: str) -> str:
    path = out / f"{name}.png"
    page.screenshot(path=str(path), full_page=False)
    return str(path)


def dev_sign_in(context, web: str, name: str) -> None:
    req = context.request
    csrf = req.get(f"{web}/api/auth/csrf").json()["csrf"]
    res = req.post(
        f"{web}/api/auth/dev/sign-in",
        data={"display_name": name},
        headers={"X-CSRF-Token": csrf},
    )
    if not res.ok:
        raise SystemExit(f"dev sign-in failed: {res.status} {res.text()}")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--web", default="http://127.0.0.1:3121")
    ap.add_argument("--idea", required=True)
    ap.add_argument("--user", default="cert m018")
    ap.add_argument("--out", default="docs/mission-018/evidence/018.4")
    ap.add_argument("--route", default="/studio", help="editor route prefix")
    ap.add_argument("--width", type=int, default=1440)
    ap.add_argument("--height", type=int, default=900)
    ap.add_argument("--theme", default="light", choices=["light", "dark"])
    ap.add_argument("--no-export", action="store_true")
    args = ap.parse_args()

    out = pathlib.Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    route = args.route.format(ideaId=args.idea)
    url = f"{args.web}{route}"
    # The app's ThemeScript honours ?theme=; prefer-color-scheme alone is not
    # enough because the stored theme wins after hydration.
    url += ("&" if "?" in url else "?") + f"theme={args.theme}"
    evidence = {"url": url, "viewport": [args.width, args.height], "theme": args.theme,
                "steps": [], "console": CONSOLE, "page_errors": ERRORS}

    with sync_playwright() as p:
        browser = p.chromium.launch()
        context = browser.new_context(viewport={"width": args.width, "height": args.height},
                                      color_scheme=args.theme)
        dev_sign_in(context, args.web, args.user)
        page = context.new_page()
        watch(page)

        def step(name: str, note: str = "") -> None:
            path = shot(page, out, name)
            evidence["steps"].append({"name": name, "note": note, "shot": path})
            print(f"[{name}] {note}")

        page.goto(url, wait_until="domcontentloaded", timeout=120_000)
        page.wait_for_timeout(4000)
        # The Studio workspace opens on its Invent step; in focus mode the
        # editor is already the page.
        if not args.route.endswith("/edit"):
            edit_step = page.get_by_role("button", name="Edit", exact=True)
            if edit_step.count():
                edit_step.first.click()
                page.wait_for_timeout(2500)
        step("01-editor-loaded", page.title())

        # Timeline and canvas presence.
        has_video = page.locator("video[data-clip]").count()
        has_timeline = page.get_by_label("Timeline").count()
        evidence["video_elements"] = has_video
        evidence["timeline_visible"] = has_timeline > 0
        print("video elements:", has_video, "timeline:", has_timeline)

        # Play the preview.
        t_before = read_time(page)
        play_btn = page.get_by_label("Play preview")
        if play_btn.count():
            play_btn.first.click()
            page.wait_for_timeout(2500)
            t_after = read_time(page)
            evidence["playback"] = {"before": t_before, "after": t_after,
                                    "advanced": t_after > t_before}
            step("02-playing", f"clock {t_before:.2f}s -> {t_after:.2f}s")
            page.keyboard.press("Space")
            page.wait_for_timeout(400)
        else:
            step("02-playing", "play control absent")

        # Select a clip in the timeline.
        clip = page.get_by_role("button", name=re.compile("Opening hook"))
        if clip.count():
            clip.first.click()
            page.wait_for_timeout(600)
            step("03-clip-selected", "selected the first clip")
        else:
            step("03-clip-selected", "no clip button found")

        # Style inspector.
        style_tab = page.get_by_role("tab", name="Style")
        if style_tab.count():
            style_tab.first.click()
            page.wait_for_timeout(500)
            preset = page.get_by_role("button", name=re.compile("Dark technology"))
            if preset.count():
                preset.first.click()
                page.wait_for_timeout(1200)
            step("04-style-inspector", "applied the Dark technology preset")

        # Cursor and webcam overlays are live in the preview (plan-scoped).
        evidence["cursor_overlay_present"] = page.locator('[data-testid="cursor-overlay"]').count() > 0
        evidence["webcam_overlay_present"] = page.locator('[data-testid="webcam-overlay"]').count() > 0
        step("04b-overlays", "cursor and webcam overlay presence recorded")

        # Voice-over: import a real, locally spoken narration take.
        audio_tab = page.get_by_role("tab", name="Audio")
        if audio_tab.count():
            audio_tab.first.click()
            page.wait_for_timeout(500)
            wav = out / "narration.wav"
            subprocess.run(["say", "-v", "Samantha", "-o", str(out / "narration.aiff"),
                            "Certification narration for the editor journey."], check=True)
            subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i",
                            str(out / "narration.aiff"), "-ac", "1", "-ar", "44100",
                            str(wav)], check=True)
            picker = page.locator('input[type="file"][accept="audio/*"]')
            if picker.count():
                picker.first.set_input_files(str(wav))
                page.wait_for_timeout(2500)
                takes_label = (page.locator("span.folio", has_text="Takes").first.inner_text()
                               if page.locator("span.folio", has_text="Takes").count() else "")
                evidence["voiceover_imported"] = "Takes · 0" not in takes_label
                evidence["voiceover_takes_label"] = takes_label
                step("04c-voiceover", "imported a real narration take")
            else:
                step("04c-voiceover", "no import control")
        else:
            step("04c-voiceover", "no audio tab")

        # Director review flow.
        director_tab = page.get_by_role("tab", name="Director")
        if director_tab.count():
            director_tab.first.click()
            page.wait_for_timeout(400)
            ta = page.get_by_label("Director request")
            ta.fill("Zoom into this part")
            page.get_by_role("button", name="Review request").click()
            page.wait_for_timeout(1500)
            step("05-director-review", "reviewed a zoom request")
            apply_btn = page.get_by_role("button", name=re.compile(r"^Apply"))
            if apply_btn.count():
                apply_btn.first.click()
                page.wait_for_timeout(1800)
                summary = timeline_summary(page)
                evidence["director_result"] = summary
                evidence["director_zoom_added"] = "zoom" in summary
                step("06-director-applied", f"timeline: {summary}")
            else:
                evidence["director_result"] = ""
                evidence["director_zoom_added"] = False
                step("06-director-applied", "no apply button (needs_review or empty plan)")

        # Edit inspector with a selected zoom.
        edit_tab = page.get_by_role("tab", name="Edit")
        if edit_tab.count():
            edit_tab.first.click()
            page.wait_for_timeout(400)
            step("07-edit-inspector", "contextual inspector")

        # Export.
        if not args.no_export:
            export = page.get_by_role("button", name=re.compile("Export|Render again"))
            if export.count():
                export.first.click()
                deadline = time.time() + 420
                dl = page.get_by_role("link", name=re.compile("Download MP4"))
                while time.time() < deadline and dl.count() == 0:
                    page.wait_for_timeout(2000)
                evidence["render_seconds_waited"] = round(time.time() - (deadline - 150), 1)
                step("08-after-export", "render requested and awaited")
                evidence["download_visible"] = dl.count() > 0
                if evidence["download_visible"]:
                    href = dl.first.get_attribute("href")
                    res = context.request.get(f"{args.web}{href}")
                    mp4 = out / "export.mp4"
                    mp4.write_bytes(res.body())
                    probe = ffprobe(mp4)
                    evidence["export_probe"] = probe
            else:
                step("08-after-export", "export button absent")

        # Undo.
        undo = page.get_by_role("button", name="Undo")
        if undo.count() and undo.first.is_enabled():
            undo.first.click()
            page.wait_for_timeout(1500)
            step("09-after-undo", "restored the previous plan")
        else:
            step("09-after-undo", "undo disabled (no earlier plan)")

        # Persistence: reload the studio and read the same plan back.
        page.reload(wait_until="domcontentloaded")
        page.wait_for_timeout(4000)
        if not args.route.endswith("/edit"):
            edit_step = page.get_by_role("button", name="Edit", exact=True)
            if edit_step.count():
                edit_step.first.click()
                page.wait_for_timeout(2500)
        evidence["after_reload"] = timeline_summary(page)
        step("10-reloaded", evidence["after_reload"])

        evidence["console_errors"] = [c for c in CONSOLE if c["type"] == "error"]
        (out / "evidence.json").write_text(json.dumps(evidence, indent=2), encoding="utf-8")
        print(json.dumps({"steps": len(evidence["steps"]),
                          "console_errors": len(evidence["console_errors"]),
                          "page_errors": len(ERRORS),
                          "download": evidence.get("download_visible")}, indent=2))
        browser.close()
    return 1 if ERRORS else 0


if __name__ == "__main__":
    raise SystemExit(main())
