#!/usr/bin/env python3
"""Mission 015: real automatic-first-draft evidence.

For each of three differently-mechanised concepts this script:

  1. prepares the real, self-contained demonstration (invention_package.demo_html),
  2. records it in a real browser at 1080x1920 while driving the actual controls,
  3. builds the editing plan from the idea's stored script (draft.plan_from_idea),
  4. assembles a playable 9:16 draft with draft.assemble,
  5. probes the result and extracts frames.

This is engineering demonstration footage generated from repo-owned synthetic
demonstrations. It is NOT footage recorded by the channel owner, and the output
says so. It exists to prove the automatic draft pipeline works on real media.

    .venv/bin/python scripts/mission015_draft_demo.py \
        --out docs/mission-015/evidence/videos
"""
from __future__ import annotations

import argparse
import importlib.util as ilu
import json
import pathlib
import shutil
import subprocess
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parents[1]
API = str(ROOT / "api")
if API not in sys.path:
    sys.path.insert(0, API)
sys.path.insert(0, str(ROOT / "shared"))
for _src, _name in ((ROOT / "shared" / "llm.py", "llm_shared"),
                    (ROOT / "shared" / "key_crypto.py", "key_crypto")):
    if _name not in sys.modules:
        _spec = ilu.spec_from_file_location(_name, _src)
        _mod = ilu.module_from_spec(_spec)
        _spec.loader.exec_module(_mod)
        sys.modules[_name] = _mod

from app import draft, invention_package  # noqa: E402

WIDTH, HEIGHT = 1080, 1920

# Three different creative mechanisms, not three variations of one joke.
CONCEPTS = [
    {
        "key": "keyboard",
        "title": "The Keyboard That Types Too Hard",
        "premise": "I made a keyboard that throws every letter off the screen, so a simple sentence destroys itself.",
        "demonstration": "Type a sentence and press 'Throw the sentence'; every letter flies off with its own physics.",
        "visible_result": "The sentence scattered across the screen, unreadable but satisfying.",
        "mechanism": "build_ridiculous",
        "narration": [
            "I made a keyboard that attacks you while you type.",
            "Watch what happens when I try to type hello.",
            "The physics engine does not care about your spelling.",
            "And that is why you can never finish a sentence here.",
        ],
        "drive": "keyboard",
    },
    {
        "key": "compare",
        "title": "The Same List, Two Different Orders",
        "premise": "Sorting a list and then reversing it is not the same as reversing it and then sorting it.",
        "demonstration": "Type a few words and run both orders side by side.",
        "visible_result": "Two visibly different lists from the same input.",
        "mechanism": "compare_two",
        "narration": [
            "One list, two ways to put it in order.",
            "Way A sorts it, then reverses it.",
            "Way B reverses it, then sorts it.",
            "Same words, different result.",
        ],
        "drive": "compare",
    },
    {
        "key": "limit",
        "title": "The Button That Holds Until It Does Not",
        "premise": "A button that works every time — until the fourth press, where it simply stops.",
        "demonstration": "Press it repeatedly and keep the moment it stops on tape.",
        "visible_result": "The exact press where it gives up.",
        "mechanism": "capture_failure",
        "narration": [
            "This button has a limit, and I am going to find it.",
            "Press one. It held.",
            "Press four. It stopped.",
            "The limit is real, and now you have seen it.",
        ],
        "drive": "limit",
    },
]


def drive(page, kind: str) -> None:
    """Exercise the real controls so the recording shows the demo working."""
    if kind == "keyboard":
        field = page.query_selector("input")
        for phrase in ("Hello", "Hello there", "Hello there, friend"):
            if field:
                field.fill(phrase)
                page.wait_for_timeout(250)
            btn = page.query_selector("button")
            if btn:
                btn.click()
            page.wait_for_timeout(1400)
        reset = page.query_selector_all("button")
        if len(reset) > 1:
            reset[1].click()
        page.wait_for_timeout(600)
    elif kind == "compare":
        field = page.query_selector("input")
        if field:
            field.fill("banana, apple, cherry")
            page.wait_for_timeout(250)
        btn = page.query_selector("button")
        if btn:
            btn.click()
        page.wait_for_timeout(1200)
    elif kind == "limit":
        btn = page.query_selector("button")
        for _ in range(5):
            if btn:
                btn.click()
            page.wait_for_timeout(900)


def record(page_path: pathlib.Path, out_webm: pathlib.Path, seconds: float, kind: str) -> None:
    from playwright.sync_api import sync_playwright

    with sync_playwright() as p:
        browser = p.chromium.launch()
        context = browser.new_context(
            viewport={"width": WIDTH, "height": HEIGHT},
            device_scale_factor=1,
            record_video_dir=str(out_webm.parent),
            record_video_size={"width": WIDTH, "height": HEIGHT},
        )
        page = context.new_page()
        page.goto(page_path.as_uri(), wait_until="load")
        page.wait_for_timeout(700)
        drive(page, kind)
        page.wait_for_timeout(int(seconds * 1000))
        context.close()
        browser.close()
    produced = sorted(out_webm.parent.glob("*.webm"), key=lambda p: p.stat().st_mtime)
    if not produced:
        raise SystemExit(f"Playwright produced no video for {page_path.name}")
    shutil.move(str(produced[-1]), str(out_webm))


def to_mp4(webm: pathlib.Path, mp4: pathlib.Path) -> None:
    subprocess.run(
        ["ffmpeg", "-y", "-loglevel", "error", "-i", str(webm),
         "-f", "lavfi", "-i", "anullsrc=channel_layout=stereo:sample_rate=44100",
         "-vf", "fps=30,format=yuv420p", "-c:v", "libx264", "-preset", "veryfast",
         "-crf", "20", "-c:a", "aac", "-b:a", "128k", "-shortest", str(mp4)],
        check=True,
    )


def probe(path: pathlib.Path) -> dict:
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries",
         "format=duration:stream=codec_type,codec_name,width,height", "-of", "json",
         str(path)],
        check=True, capture_output=True, text=True).stdout
    return json.loads(out)


def frames(path: pathlib.Path, out_dir: pathlib.Path, count: int = 4) -> list[str]:
    duration = float(probe(path)["format"]["duration"])
    names = []
    for i in range(count):
        at = duration * (i + 0.5) / count
        name = f"frame-{i + 1}.jpg"
        subprocess.run(
            ["ffmpeg", "-y", "-loglevel", "error", "-ss", f"{at:.2f}", "-i", str(path),
             "-frames:v", "1", "-q:v", "3", str(out_dir / name)],
            check=True)
        names.append(name)
    return names


def build_idea(concept: dict, segment_seconds: float) -> dict:
    """A stored-idea shape whose script beats match the real recording.

    The take is one continuous performance, so the plan splits it into the
    concept's narration beats at the measured interval. ``recording_plan`` reads
    whole seconds, so the interval is rounded up to at least one second; the
    last beat is clamped to the real recording by the plan builder.
    """
    dur = max(1, int(round(segment_seconds)))
    beats = []
    for i, line in enumerate(concept["narration"], start=1):
        beats.append({
            "beat": f"Shot {i}", "role": "setup", "duration_seconds": dur,
            "narration": line, "visual": concept["demonstration"],
        })
    return {
        "id": f"mission-015-{concept['key']}",
        "title": concept["title"],
        "concept": {
            "premise": concept["premise"],
            "demonstration": concept["demonstration"],
            "visible_result": concept["visible_result"],
            "mechanism": concept["mechanism"],
            "experiment_status": "PROPOSED_EXPERIMENT",
        },
        "script": {"narrative": beats, "hook": concept["narration"][0],
                   "payoff": concept["visible_result"], "experiment_status": "PROPOSED_EXPERIMENT"},
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="docs/mission-015/evidence/videos")
    args = ap.parse_args()
    out_root = ROOT / args.out
    out_root.mkdir(parents=True, exist_ok=True)

    summary = []
    for concept in CONCEPTS:
        html = invention_package.demo_html(build_idea(concept, 1.0))
        if not html:
            raise SystemExit(f"{concept['key']}: no static demonstration")

        out_dir = out_root / concept["key"]
        out_dir.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(prefix=f"m015-{concept['key']}-") as tmp:
            tmpdir = pathlib.Path(tmp)
            (tmpdir / "demo.html").write_text(html, encoding="utf-8")
            webm = tmpdir / "take.webm"
            record(tmpdir / "demo.html", webm, 1.0, concept["drive"])
            source = tmpdir / "take.mp4"
            to_mp4(webm, source)

            duration = float(probe(source)["format"]["duration"])
            segment = duration / len(concept["narration"])
            stored = build_idea(concept, segment)
            stored["recording_id"] = "engineering-footage"
            plan = draft.plan_from_idea(
                stored,
                source={"recording_id": "engineering-footage",
                        "filename": f"{concept['key']}.mp4",
                        "duration_seconds": duration},
            )
            meta = draft.assemble(plan, str(source), str(out_dir))
            frames(out_dir / "draft.mp4", out_dir)

        probed = probe(out_dir / "draft.mp4")
        streams = probed["streams"]
        record_summary = {
            "key": concept["key"],
            "title": concept["title"],
            "mechanism": concept["mechanism"],
            "format": "A invention" if concept["key"] == "keyboard" else
                      "E comparison" if concept["key"] == "compare" else "G mini-story",
            "source_duration_seconds": round(duration, 2),
            "draft_duration_seconds": meta["duration_seconds"],
            "clips": meta["clips"],
            "captions": meta["caption_count"],
            "resolution": meta["resolution"],
            "video_codec": next((s.get("codec_name") for s in streams
                                 if s["codec_type"] == "video"), None),
            "audio_codec": next((s.get("codec_name") for s in streams
                                 if s["codec_type"] == "audio"), None),
            "owner_footage": False,
            "engineered": True,
            "plan_basis": plan["basis"],
        }
        (out_dir / "metadata.json").write_text(
            json.dumps({**record_summary, "plan": plan}, indent=2, ensure_ascii=False),
            encoding="utf-8")
        (out_dir / "README.md").write_text(
            f"# {concept['title']}\n\n"
            f"Mechanism: `{concept['mechanism']}` · format {record_summary['format']}.\n\n"
            "Automatic first draft assembled by `api/app/draft.py` from a real browser\n"
            "recording of the prepared demonstration. **Engineering demonstration\n"
            "footage — not recorded by the channel owner.**\n\n"
            f"- Draft: `draft.mp4` ({meta['duration_seconds']}s, {meta['resolution']})\n"
            f"- Clips: {meta['clips']} · captions: {meta['caption_count']}\n"
            f"- Plan: `metadata.json` (every source window and caption)\n",
            encoding="utf-8")
        summary.append(record_summary)
        print(json.dumps(record_summary, ensure_ascii=False))

    (out_root / "summary.json").write_text(
        json.dumps({"engineered": True, "owner_footage": False, "videos": summary},
                   indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps({"out": str(out_root), "videos": len(summary)}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
