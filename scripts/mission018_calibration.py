#!/usr/bin/env python3
"""Deterministic camera calibration for Mission 018.6.

Three subcommands, run in order against the isolated dev stack:

    python scripts/mission018_calibration.py generate
    python scripts/mission018_calibration.py seed
    python scripts/mission018_calibration.py probe

``generate`` writes ``fixtures/original/calibration.mp4``: a 1280x720 30 fps
clip with a 10% coordinate grid, corner markers, a centre marker and a burned-in
frame number / timestamp, so a captured frame describes its own geometry.

``seed`` creates one certification idea owned by the certification creator, with
a single off-centre camera region (focus 0.35,0.40, zoom 2.0, smoother easing,
1.5 s transition) and renders the export with the real FFmpeg path.

``probe`` opens the focus editor in Chromium, seeks to exact times, reads the
live composition geometry (frame rect, transform, transform-origin, video
clock) and compares the browser crop with the exporter's modelled crop and with
the exported pixels.

The numbers are printed as JSON; the screenshots and frames are written under
``docs/mission-018/evidence/018.6/``.
"""
from __future__ import annotations

import argparse
import json
import math
import pathlib
import subprocess
import sys
import uuid

ROOT = pathlib.Path(__file__).resolve().parents[1]
for path in (str(ROOT / "api"), str(ROOT / "shared")):
    if path not in sys.path:
        sys.path.insert(0, path)

FIXTURE = ROOT / "fixtures" / "original" / "calibration.mp4"
EVIDENCE = ROOT / "docs" / "mission-018" / "evidence" / "018.6"
SUBJECT = "dev:cert-m018"
DISPLAY = "M018 Certification"
CHANNEL_REF = "m018-calibration"

# The region under test. Off-centre on purpose: a centred region hides the
# cover-crop offset that a 16:9 source inside a padded 16:9 canvas produces.
REGION = {
    "id": "zoom-1",
    "start": 0.0,
    "end": 4.0,
    "focus_x": 0.35,
    "focus_y": 0.40,
    "zoom": 2.0,
    "entry": "smooth-step-in",
    "exit": "smooth-step-out",
    "reason": "calibration off-centre",
    "confidence": 1.0,
    "evidence": {},
}
CAMERA = {"enabled": True, "transition": 1.5, "easing": "smoother", "regions": [REGION]}
STYLE = {"aspect": "16:9", "padding": 0.08, "cornerRadius": 14,
         "background": {"kind": "solid", "color": "#151515"}}
FPS = 30


# ---------------------------------------------------------------------------
# Fixture
# ---------------------------------------------------------------------------

def generate(seconds: int = 6) -> pathlib.Path:
    FIXTURE.parent.mkdir(parents=True, exist_ok=True)
    # 10% grid, bright corner/centre markers, and a burned-in frame number and
    # timestamp so a captured frame is self-describing.
    vf = ",".join([
        "drawgrid=width=128:height=72:thickness=1:color=white@0.45",
        "drawbox=x=8:y=8:w=28:h=28:color=red@1:t=fill",
        "drawbox=x=1244:y=684:w=28:h=28:color=lime@1:t=fill",
        "drawbox=x=616:y=336:w=48:h=48:color=yellow@1:t=fill",
        "drawbox=x=420:y=252:w=24:h=24:color=white@1:t=fill",
        "drawtext=fontfile=/System/Library/Fonts/Monaco.ttf:"
        "text='frame %{n}  t %{pts\\:hms}':fontcolor=white:fontsize=28:"
        "x=w-tw-16:y=h-th-16:box=1:boxcolor=black@0.6",
    ])
    subprocess.run(
        ["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i",
         f"color=c=0x101820:s=1280x720:r={FPS}:d={seconds}",
         "-vf", vf, "-c:v", "libx264", "-preset", "medium", "-crf", "16",
         "-pix_fmt", "yuv420p", str(FIXTURE)],
        check=True)
    print(json.dumps({"fixture": str(FIXTURE), "seconds": seconds,
                      "size": [1280, 720], "fps": FPS}))
    return FIXTURE


# ---------------------------------------------------------------------------
# Seed
# ---------------------------------------------------------------------------

def _probe(path: pathlib.Path) -> dict:
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries",
         "format=duration:stream=codec_type,width,height", "-of", "json", str(path)],
        check=True, capture_output=True, text=True).stdout
    data = json.loads(out)
    video = next(s for s in data["streams"] if s.get("codec_type") == "video")
    return {"duration": round(float(data["format"]["duration"]), 3),
            "width": int(video["width"]), "height": int(video["height"])}


def seed() -> dict:
    from app import db, draft, orgs, storage

    facts = _probe(FIXTURE)
    key = f"certifications/m018/{uuid.uuid4().hex[:8]}.mp4"
    storage.put_file(key, str(FIXTURE))

    with db.session() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "INSERT INTO users (google_subject, display_name, role) "
                "VALUES (%s,%s,'creator') ON CONFLICT (google_subject) "
                "DO UPDATE SET display_name=EXCLUDED.display_name RETURNING id",
                (SUBJECT, DISPLAY))
            user_id = str(cur.fetchone()[0])
            orgs.create_personal(cur, user_id, DISPLAY, None)
            cur.execute("SELECT id FROM creator_profiles WHERE user_id=%s", (user_id,))
            row = cur.fetchone()
            profile_id = str(row[0]) if row else str(uuid.uuid4())
            if not row:
                cur.execute("INSERT INTO creator_profiles (id,user_id,display_name) "
                            "VALUES (%s,%s,%s)", (profile_id, user_id, DISPLAY))
            cur.execute("SELECT id FROM creator_channels WHERE profile_id=%s "
                        "AND channel_ref=%s", (profile_id, CHANNEL_REF))
            row = cur.fetchone()
            channel_id = str(row[0]) if row else str(uuid.uuid4())
            if not row:
                cur.execute(
                    "INSERT INTO creator_channels (id,profile_id,platform,channel_ref,"
                    "display_name,resolved_handle) VALUES (%s,%s,'youtube',%s,%s,%s)",
                    (channel_id, profile_id, CHANNEL_REF, "M018 Calibration",
                     "@m018cal"))

            idea_id = str(uuid.uuid4())
            script = {"narrative": [
                {"beat": "Calibration", "role": "setup",
                 "duration_seconds": facts["duration"],
                 "narration": "Calibration.", "visual": "grid"}],
                "hook": "Calibration", "payoff": "Calibration",
                "experiment_status": "PROPOSED_EXPERIMENT"}
            cur.execute(
                "INSERT INTO video_ideas (id,fingerprint,title,angle,audience,why_now,"
                "hook,promise,script,status,production_status,channel_id,owner_id) "
                "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,'approved','recorded',%s,%s)",
                (idea_id, f"m018-cal-{uuid.uuid4().hex[:12]}",
                 "Certification: camera calibration grid", "engineering_demonstration",
                 "builders", "the camera model needs a deterministic check",
                 "Calibration", "Calibration", json.dumps(script), channel_id, user_id))
            recording_id = str(uuid.uuid4())
            cur.execute(
                "INSERT INTO studio_recordings (id,user_id,filename,storage_key,"
                "duration_seconds,width,height,encoder) VALUES (%s,%s,%s,%s,%s,%s,%s,%s)",
                (recording_id, user_id, FIXTURE.name, key, facts["duration"],
                 facts["width"], facts["height"], "calibration"))
            cur.execute("UPDATE video_ideas SET recording_id=%s WHERE id=%s",
                        (recording_id, idea_id))
            cur.execute("INSERT INTO idea_recordings (idea_id,recording_id,user_id,kind) "
                        "VALUES (%s,%s,%s,'import') ON CONFLICT DO NOTHING",
                        (idea_id, recording_id, user_id))

            plan = {
                "idea_id": idea_id,
                "title": "Certification: camera calibration grid",
                "language": "en",
                "source": {"recording_id": recording_id},
                "items": [{
                    "index": 1, "scene": "Calibration", "source_start": 0.0,
                    "source_end": facts["duration"], "timeline_start": 0.0,
                    "timeline_end": facts["duration"], "caption": "",
                    "narration": "", "source_id": recording_id,
                    "speed": 1.0, "clamped": False,
                }],
                "camera": CAMERA,
                "style": STYLE,
                "cursor": None,
                "marks": [],
                "missing": [],
                "planned_duration_seconds": facts["duration"],
                "captions": False,
                "basis": "creator-edited plan",
            }
            draft_id = draft._store_plan(cur, idea_id, user_id, plan)

    # Render with the real exporter.
    out_dir = EVIDENCE
    out_dir.mkdir(parents=True, exist_ok=True)
    with db.session() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT storage_key FROM studio_recordings WHERE id=%s",
                        (recording_id,))
            storage_key = str(cur.fetchone()[0])
    src = EVIDENCE / "calibration-source.mp4"
    storage.get_file(storage_key, str(src))
    meta = draft.assemble(plan, str(src), str(out_dir))
    export = out_dir / "draft.mp4"
    final = out_dir / "calibration-export.mp4"
    if export.exists():
        export.replace(final)
    print(json.dumps({"idea_id": idea_id, "recording_id": recording_id,
                      "draft_id": draft_id, "duration": facts["duration"],
                      "export": str(final), "meta": meta}, indent=2))
    return {"idea_id": idea_id, "export": str(final)}


# ---------------------------------------------------------------------------
# Model
# ---------------------------------------------------------------------------

def _ease(name: str, t: float) -> float:
    t = min(1.0, max(0.0, t))
    if name == "linear":
        return t
    if name == "ease-in-out-cubic":
        return 4 * t ** 3 if t < 0.5 else 1 - (-2 * t + 2) ** 3 / 2
    if name == "ease-in-out-quint":
        return 16 * t ** 5 if t < 0.5 else 1 - (-2 * t + 2) ** 5 / 2
    if name == "ease-out-cubic":
        return 1 - (1 - t) ** 3
    if name == "smoother":
        return t * t * t * (t * (t * 6 - 15) + 10)
    return t


def model_crop(t: float, src_w: float = 1280.0, src_h: float = 720.0) -> dict:
    """The exporter's crop in source-normalised coordinates.

    Mirrors ``camera.zoom_filtergraph`` exactly: the pan follows the eased
    progress, the zoom follows the eased envelope, and the region focus is
    mapped through the content crop the same way ``regions_for_content`` does.
    """
    from app import camera, styling

    out_w, out_h = styling.content_size(str(STYLE.get("aspect") or "16:9"),
                                        float(STYLE.get("padding") or 0.08))
    regions = camera.clamp_regions([REGION], 1e9)
    mapped = camera.regions_for_content(regions, src_w, src_h, out_w, out_h)
    origin = camera.regions_for_content(
        [{"focus_x": 0.5, "focus_y": 0.5, "zoom": 1.0}], src_w, src_h, out_w, out_h)[0]
    n = int(round(t * FPS))
    fade = max(1, int(round(CAMERA["transition"] * FPS)))
    z, cx, cy = 1.0, origin["focus_x"], origin["focus_y"]
    for r in reversed(mapped):
        s = int(round(r["start"] * FPS))
        e = int(round(r["end"] * FPS))
        half = max(1, (e - s) // 2)
        fi, fo = min(fade, half), min(fade, half)
        u_in = min(1.0, max(0.0, (n - s) / fi)) if fi else 1.0
        u_out = min(1.0, max(0.0, (n - (e - fo)) / fo)) if fo else 1.0
        if n < s + fi:
            prog = _ease(CAMERA["easing"], u_in)
            inner = 1 + (r["zoom"] - 1) * _ease(CAMERA["easing"], u_in)
        elif n < e - fo:
            prog, inner = 1.0, r["zoom"]
        else:
            prog = 1.0 - _ease(CAMERA["easing"], u_out)
            inner = 1 + (1 - r["zoom"]) * _ease(CAMERA["easing"], u_out)
        if s <= n <= e:
            z = max(z, inner)
            cx = origin["focus_x"] + (r["focus_x"] - origin["focus_x"]) * prog
            cy = origin["focus_y"] + (r["focus_y"] - origin["focus_y"]) * prog
    # content-normalised -> source-normalised through the centred cover crop.
    scale = max(out_w / src_w, out_h / src_h)
    rw, rh = src_w * scale, src_h * scale
    win_x = [max(0.0, (rw - out_w) / 2 / rw), min(1.0, (rw + out_w) / 2 / rw)]
    win_y = [max(0.0, (rh - out_h) / 2 / rh), min(1.0, (rh + out_h) / 2 / rh)]
    sx = win_x[0] + cx * (win_x[1] - win_x[0])
    sy = win_y[0] + cy * (win_y[1] - win_y[0])
    w_src = (1.0 / z) * (win_x[1] - win_x[0])
    h_src = (1.0 / z) * (win_y[1] - win_y[0])
    return {"t": t, "frame": n, "zoom": round(z, 4),
            "centre": [round(sx, 4), round(sy, 4)],
            "size": [round(w_src, 4), round(h_src, 4)],
            "content_centre": [round(cx, 4), round(cy, 4)]}


def browser_crop(geo: dict) -> dict:
    """The crop implied by the live CSS geometry, in source-normalised units.

    The frame element sits at ``(-ox, -oy)`` with ``transform-origin: 0 0``, so
    ``p_content = (-ox + tx + z*p, -oy + ty + z*p)`` and the visible window is
    the content box mapped back through that chain.
    """
    z = geo["zoom"]
    rw, rh = geo["frame_size"][0] / z, geo["frame_size"][1] / z
    cw, ch = geo["content_size"]
    ox, oy = (rw - cw) / 2.0, (rh - ch) / 2.0
    tx, ty = geo["translate"]
    p0x, p1x = (ox - tx) / z, (cw + ox - tx) / z
    p0y, p1y = (oy - ty) / z, (ch + oy - ty) / z
    return {"centre": [round((p0x + p1x) / 2 / rw, 4), round((p0y + p1y) / 2 / rh, 4)],
            "size": [round((p1x - p0x) / rw, 4), round((p1y - p0y) / rh, 4)],
            "window": [round(p0x / rw, 4), round(p0y / rh, 4),
                       round(p1x / rw, 4), round(p1y / rh, 4)]}


# ---------------------------------------------------------------------------
# Probe
# ---------------------------------------------------------------------------

def probe(idea: str, export: pathlib.Path, times: list[float]) -> dict:
    from PIL import Image
    from playwright.sync_api import sync_playwright

    EVIDENCE.mkdir(parents=True, exist_ok=True)
    results = []
    with sync_playwright() as p:
        browser = p.chromium.launch()
        ctx = browser.new_context(viewport={"width": 1440, "height": 900})
        req = ctx.request
        csrf = req.get("http://127.0.0.1:3121/api/auth/csrf").json()["csrf"]
        req.post("http://127.0.0.1:3121/api/auth/dev/sign-in",
                 data={"display_name": "cert m018"}, headers={"X-CSRF-Token": csrf})
        page = ctx.new_page()
        page.goto(f"http://127.0.0.1:3121/studio/{idea}/edit?theme=dark",
                  wait_until="domcontentloaded")
        page.wait_for_timeout(4500)
        track = page.locator('[aria-label="Timeline"]')
        tb = track.bounding_box()
        duration = float(page.get_by_test_id("timeline-summary").inner_text()
                         .split("s")[0])
        px_per_sec = tb["width"] and (duration and (tb["width"] / duration))
        # The track's inner width is the real px-per-second basis.
        inner = page.evaluate(
            """() => { const el=document.querySelector('[aria-label="Timeline"]');
                 return el.firstElementChild ? el.firstElementChild.scrollWidth : el.scrollWidth; }""")
        px_per_sec = inner / duration if duration else 80.0

        for t in times:
            page.mouse.click(tb["x"] + t * px_per_sec, tb["y"] + 10)
            try:
                page.wait_for_function(
                    """() => { const v=[...document.querySelectorAll('video[data-clip]')]
                         .find(e=>e.style.display!=='none');
                       return v && !v.seeking && v.readyState>=2; }""", timeout=15000)
            except Exception:
                pass
            try:
                page.evaluate("""() => new Promise(res => {
                     const v=[...document.querySelectorAll('video[data-clip]')]
                       .find(e=>e.style.display!=='none');
                     if(!v) return res();
                     const fb=setTimeout(res,1200);
                     if(v.requestVideoFrameCallback) v.requestVideoFrameCallback(()=>{clearTimeout(fb);res();});
                   });""")
            except Exception:
                pass
            page.wait_for_timeout(250)
            geo = page.evaluate("""() => {
                 const canvas=document.querySelector('[data-testid="preview-canvas"]');
                 const content=document.querySelector('[role="img"][aria-label="Composed video preview"]');
                 const frame=document.querySelector('[data-testid="camera-frame"]');
                 const v=[...document.querySelectorAll('video[data-clip]')]
                   .find(e=>e.style.display!=='none')||document.querySelector('video[data-clip]');
                 const m=new DOMMatrix(getComputedStyle(frame).transform);
                 const r=frame.getBoundingClientRect(), c=content.getBoundingClientRect(),
                       o=canvas.getBoundingClientRect();
                 return {zoom:+m.a.toFixed(5), translate:[+m.e.toFixed(3),+m.f.toFixed(3)],
                   origin:getComputedStyle(frame).transformOrigin,
                   frame_size:[+r.width.toFixed(2),+r.height.toFixed(2)],
                   frame_pos:[+(r.x-c.x).toFixed(2),+(r.y-c.y).toFixed(2)],
                   content_size:[+c.width.toFixed(2),+c.height.toFixed(2)],
                   content_pos:[+(c.x-o.x).toFixed(2),+(c.y-o.y).toFixed(2)],
                   canvas_size:[+o.width.toFixed(2),+o.height.toFixed(2)],
                   video:{ct:+v.currentTime.toFixed(4),w:v.videoWidth,h:v.videoHeight},
                   clock:(document.querySelector('[data-testid="preview-clock"]')||{}).innerText||null};
               }""")
            shot = EVIDENCE / f"cal-preview-{t:.1f}s.png"
            page.get_by_test_id("preview-canvas").screenshot(path=str(shot))
            ct = geo["video"]["ct"]
            exp = EVIDENCE / f"cal-export-{t:.1f}s.png"
            subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-ss", f"{ct:.4f}",
                            "-i", str(export), "-frames:v", "1", str(exp)], check=True)
            model = model_crop(ct)
            live = browser_crop(geo)
            mae = _mae(shot, exp, geo)
            results.append({"requested": t, "video_time": ct, "clock": geo["clock"],
                            "geometry": geo, "model": model, "browser_crop": live,
                            "centre_delta": [round(live["centre"][0]-model["centre"][0], 4),
                                            round(live["centre"][1]-model["centre"][1], 4)],
                            "zoom_delta": round(live["size"][0] and (model["size"][0]/live["size"][0]), 4),
                            "mae": mae})
            print(json.dumps(results[-1]))
        browser.close()
    (EVIDENCE / "calibration.json").write_text(json.dumps(results, indent=2))
    return {"results": results}


def _mae(shot: pathlib.Path, exp: pathlib.Path, geo: dict) -> float:
    from PIL import Image

    def content(img: Image.Image, box) -> Image.Image:
        x, y, w, h = box
        return img.crop((int(x), int(y), int(x + w), int(y + h)))

    prev = Image.open(shot).convert("L")
    exported = Image.open(exp).convert("L")
    pw, ph = prev.size
    ew, eh = exported.size
    # preview content box in canvas coordinates
    cx, cy = geo["content_pos"][0], geo["content_pos"][1]
    cw, ch = geo["content_size"][0], geo["content_size"][1]
    a = content(prev, (cx, cy, cw, ch)).resize((320, 180))
    # export content box: padding is 8% of the canvas min dimension
    pad = 0.08 * min(ew, eh)
    b = content(exported, (pad, pad, ew - 2 * pad, eh - 2 * pad)).resize((320, 180))
    pa, pb = list(a.getdata()), list(b.getdata())
    return round(sum(abs(x - y) for x, y in zip(pa, pb)) / len(pa), 3)


def set_config(focus_x: float = 0.35, focus_y: float = 0.40, zoom: float = 2.0,
               easing: str = "smoother", transition: float = 1.5,
               aspect: str = "16:9") -> dict:
    """Set the region under test (single process, so module state is enough)."""
    global REGION, CAMERA, STYLE
    REGION = {
        "id": "zoom-1", "start": 0.0, "end": 4.0, "focus_x": focus_x,
        "focus_y": focus_y, "zoom": zoom, "entry": "smooth-step-in",
        "exit": "smooth-step-out", "reason": "calibration", "confidence": 1.0,
        "evidence": {},
    }
    CAMERA = {"enabled": True, "transition": transition, "easing": easing,
              "regions": [REGION]}
    STYLE = {"aspect": aspect, "padding": 0.08, "cornerRadius": 14,
             "background": {"kind": "solid", "color": "#151515"}}
    return {"focus": [focus_x, focus_y], "zoom": zoom, "easing": easing,
            "transition": transition, "aspect": aspect}


def matrix() -> dict:
    """Seed and probe a spread of supported camera configurations."""
    cases = [
        {"focus_x": 0.5, "focus_y": 0.5, "zoom": 2.0, "easing": "ease-in-out-cubic"},
        {"focus_x": 0.35, "focus_y": 0.40, "zoom": 2.0, "easing": "smoother"},
        {"focus_x": 0.62, "focus_y": 0.31, "zoom": 1.6, "easing": "ease-out-cubic"},
        {"focus_x": 0.44, "focus_y": 0.68, "zoom": 2.4, "easing": "linear"},
        {"focus_x": 0.35, "focus_y": 0.40, "zoom": 2.0, "easing": "smoother",
         "aspect": "9:16"},
        {"focus_x": 0.35, "focus_y": 0.40, "zoom": 2.0, "easing": "smoother",
         "aspect": "1:1"},
    ]
    times = [0.0, 0.6, 1.5, 2.0, 2.5, 3.0, 3.5, 4.0]
    out = []
    for case in cases:
        cfg = set_config(**case)
        info = seed()
        res = probe(info["idea_id"], pathlib.Path(info["export"]), times)
        deltas = [abs(d) for r in res["results"] for d in r["centre_delta"]]
        maes = [r["mae"] for r in res["results"]]
        out.append({"config": cfg, "idea_id": info["idea_id"],
                    "max_centre_delta": round(max(deltas), 4),
                    "max_mae": max(maes),
                    "within_tolerance": max(deltas) <= 0.01 and max(maes) <= 18.0})
        print(json.dumps(out[-1], indent=2))
    (EVIDENCE / "camera-matrix.json").write_text(json.dumps(out, indent=2))
    return {"cases": out}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("command", choices=["generate", "seed", "probe", "matrix"])
    ap.add_argument("--seconds", type=int, default=6)
    ap.add_argument("--idea")
    ap.add_argument("--export", default=str(EVIDENCE / "calibration-export.mp4"))
    ap.add_argument("--times", default="0.0,0.3,0.6,1.0,1.5,2.0,3.0,4.0")
    args = ap.parse_args()
    if args.command == "generate":
        generate(args.seconds)
    elif args.command == "seed":
        seed()
    elif args.command == "matrix":
        matrix()
    else:
        if not args.idea:
            raise SystemExit("probe needs --idea")
        probe(args.idea, pathlib.Path(args.export),
              [float(x) for x in args.times.split(",")])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
