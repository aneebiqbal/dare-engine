"""The Creative Director: one intelligent proposal from real context.

Mission 020. The Director already turns a natural-language request into
validated commands. This module is the layer above it that decides *what the
video should be* before editing it:

1. a **treatment** is chosen from the creator's real context (idea, transcript,
   recording, platform) — not from a fixed style;
2. **attention** finds the moments that matter, with the evidence for each;
3. **pacing** measures real silence and proposes reversible trims;
4. **graphics** are chosen from the content, never added because they exist;
5. a **story** is read from the actual footage, or reported as missing.

Everything is assembled into **one reversible transaction** over the canonical
``drafts.plan``. Every change carries a title, an expected effect, the affected
timeline range and the evidence behind it, so the creator approves a real
proposal rather than a black box. Nothing is applied until it is approved, and
an undo restores the previous plan version exactly.
"""
from __future__ import annotations

import pathlib

from . import attention, camera, editing, narration, pacing, storage, treatment

GRAPHITE = "#151515"
LIME = "#D4FF45"
PAPER = "#FBF9F4"

_RESULT_WORDS = ("result", "worked", "finished", "finally", "happened", "instead",
                 "turned out", "it did", "success")
_STEP_WORDS = ("step", "first", "next", "then", "click", "open", "select", "type",
               "choose", "go to")
_INTENSIFIERS = ("more", "most", "better", "faster", "harder", "actually",
                 "surprisingly", "unexpectedly")


class DirectorError(RuntimeError):
    """A creative proposal cannot be produced from the context given."""


# ---------------------------------------------------------------------------
# Context
# ---------------------------------------------------------------------------

def _recording_row(cur, idea: dict):
    rid = idea.get("recording_id")
    if rid:
        cur.execute(
            "SELECT id, user_id, filename, storage_key, duration_seconds, width, "
            "height, source_path, transcript, moments FROM studio_recordings "
            "WHERE id = %s", (rid,))
        row = cur.fetchone()
        if row:
            return row
    cur.execute(
        "SELECT recording_id FROM projects WHERE idea_id = %s "
        "ORDER BY created_at DESC LIMIT 1", (idea.get("id"),))
    row = cur.fetchone()
    if not row or not row[0]:
        return None
    cur.execute(
        "SELECT id, user_id, filename, storage_key, duration_seconds, width, "
        "height, source_path, transcript, moments FROM studio_recordings WHERE id = %s",
        (row[0],))
    return cur.fetchone()


def _marks_from_sidecar(source_path: str | None) -> list[dict]:
    """The native capture writes ``<recording>.marks.json`` next to the file.

    Read it only when the recording's own stored path points at a real file;
    otherwise there are no marks and the caller says so.
    """
    if not source_path:
        return []
    try:
        sidecar = pathlib.Path(str(source_path) + ".marks.json")
        if not sidecar.is_file():
            return []
        import json
        data = json.loads(sidecar.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    if not isinstance(data, list):
        return []
    out = []
    for mark in data:
        if not isinstance(mark, dict):
            continue
        try:
            out.append({"t": float(mark.get("t")), "kind": str(mark.get("kind") or "moment"),
                        "label": str(mark.get("label") or mark.get("kind") or "moment")})
        except (TypeError, ValueError):
            continue
    return out


def _segments_from_words(words: list) -> list[dict]:
    """Group a flat word list into spoken segments, unchanged.

    The same pause/punctuation rule ``recordings.grounded_lines`` uses, but the
    words are kept verbatim: the Director reasons about what was said, so it must
    never see a simplified line.
    """
    segments: list[dict] = []
    current: list[tuple[float, float, str]] = []
    last_end: float | None = None

    def flush() -> None:
        if not current:
            return
        segments.append({
            "start": round(min(w[0] for w in current), 3),
            "end": round(max(w[1] for w in current), 3),
            "text": " ".join(w[2] for w in current).strip(),
        })
        current.clear()

    for word in words if isinstance(words, list) else []:
        if not isinstance(word, dict):
            continue
        text = str(word.get("text") or "").strip()
        if not text:
            continue
        try:
            start = float(word.get("start") or 0)
            end = float(word.get("end") or start)
        except (TypeError, ValueError):
            continue
        if last_end is not None and start - last_end > 0.7:
            flush()
        current.append((start, end, text))
        last_end = end
        if text.endswith((".", "!", "?")):
            flush()
            last_end = None
    flush()
    return segments


def gather_context(user: dict, idea: dict, plan: dict | None = None) -> dict:
    """The Director's real context for one idea, from persisted rows only.

    Nothing is fabricated: a missing transcript stays missing, a recording with
    no cursor sidecar reports no cursor, and the returned ``notes`` say which
    evidence was absent.
    """
    from . import db

    notes: list[str] = []
    recording = None
    transcript = None
    moments = None
    cursor = None
    with db.session() as conn:
        with conn.cursor() as cur:
            row = _recording_row(cur, idea)
            if row:
                recording = {
                    "id": str(row[0]), "filename": row[2],
                    "duration_seconds": float(row[4] or 0),
                    "width": int(row[5] or 0), "height": int(row[6] or 0),
                }
                transcript = row[8] if isinstance(row[8], dict) else None
                # The recording stores a flat list of spoken words; the
                # Director's context contract is ``{"segments": [...]}``. Both
                # describe the same real words, so normalize once here instead
                # of every consumer re-deriving it.
                if isinstance(row[8], list):
                    transcript = {"segments": _segments_from_words(row[8])}
                moments = row[9] if isinstance(row[9], list) else None
                cur.execute(
                    "SELECT source_width, source_height, samples, clicks "
                    "FROM recording_cursor WHERE recording_id = %s", (row[0],))
                side = cur.fetchone()
                if side:
                    cursor = {"recording_id": str(row[0]),
                              "source_width": int(side[0] or 0),
                              "source_height": int(side[1] or 0),
                              "samples": side[2] or [], "clicks": side[3] or []}
    if not recording:
        notes.append("this idea has no recording yet, so the proposal is limited")
    if recording and not transcript:
        notes.append("the recording has no transcript yet")
    if recording and not cursor:
        notes.append("the recording has no cursor telemetry, so attention uses marks and speech only")

    marks = _marks_from_sidecar(row[7] if row else None)
    if plan and isinstance(plan.get("marks"), list):
        for mark in plan["marks"]:
            if isinstance(mark, dict):
                marks.append({"t": float(mark.get("t") or 0),
                              "kind": str(mark.get("label") or "moment"),
                              "label": str(mark.get("label") or "moment")})

    channel = idea.get("channel") if isinstance(idea.get("channel"), dict) else {}
    platform = str(channel.get("platform") or "")
    aspect = str((plan or {}).get("style", {}).get("aspect") or "")
    return {
        "idea": idea, "recording": recording, "transcript": transcript,
        "moments": moments, "cursor": cursor, "marks": marks,
        "platform": platform, "aspect": aspect, "notes": notes,
    }


def _telemetry(context: dict) -> dict:
    """Cursor evidence in the raw-telemetry shape the camera engine expects."""
    cursor = context.get("cursor") or {}
    if "samples" in cursor or "clicks" in cursor:
        return camera.telemetry_from_cursor(cursor)
    return cursor


def audio_path(context: dict) -> str | None:
    """A local path to the recording's audio, when the driver can provide one.

    Pacing is optional evidence: any failure to resolve the file (no recording,
    a driver that cannot serve it, an unreachable database) returns ``None`` so
    the proposal still works and simply reports that no audio was measured.
    """
    rec = context.get("recording") or {}
    if not rec.get("id"):
        return None
    try:
        from . import db
        with db.session() as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT storage_key FROM studio_recordings WHERE id = %s",
                            (rec["id"],))
                row = cur.fetchone()
        if not row or not row[0]:
            return None
        path = storage.local_path(row[0])
        return str(path) if path.is_file() else None
    except Exception:
        return None


# ---------------------------------------------------------------------------
# Story (grounded in the footage)
# ---------------------------------------------------------------------------

def story(context: dict) -> dict:
    """Read a story from the actual transcript and moments, or say it is missing.

    The roles are the ones a creator needs to see: what opens the video, what
    context is necessary, where the main interaction is, where it escalates and
    what the payoff is. Each role cites the segment that supports it. A role
    with no evidence is reported as missing rather than invented.
    """
    transcript = context.get("transcript") or {}
    segs = transcript.get("segments") if isinstance(transcript, dict) else None
    idea = context.get("idea") or {}
    title = str(idea.get("title") or "this idea")
    if not isinstance(segs, list) or not segs:
        return {
            "beats": [],
            "missing": [{"shot": f"a 5-second screen recording of {title}",
                         "why": "there is no transcript, so no story can be read from the footage"}],
            "note": "no transcript; story roles are unknown, not guessed",
        }
    cleaned = []
    for seg in segs:
        if not isinstance(seg, dict):
            continue
        text = str(seg.get("text") or "").strip()
        if not text:
            continue
        try:
            cleaned.append({"start": float(seg.get("start")),
                            "end": float(seg.get("end") or seg.get("start")),
                            "text": text})
        except (TypeError, ValueError):
            continue
    if not cleaned:
        return {"beats": [], "missing": [{"shot": "a short recording with speech",
                                          "why": "the transcript has no usable segments"}],
                "note": "empty transcript"}
    cleaned.sort(key=lambda s: s["start"])
    longest = max(cleaned, key=lambda s: len(s["text"].split()))
    result = next((s for s in cleaned if any(w in s["text"].lower() for w in _RESULT_WORDS)), None)
    escalate = next((s for s in cleaned if any(w in s["text"].lower() for w in _INTENSIFIERS)), None)
    opening = cleaned[0]
    ending = cleaned[-1]
    beats = [
        {"role": "opening", "at": opening["start"], "text": opening["text"]},
        {"role": "main interaction", "at": longest["start"], "text": longest["text"]},
    ]
    if escalate is not None and escalate is not longest:
        beats.append({"role": "escalation", "at": escalate["start"], "text": escalate["text"]})
    if result is not None:
        beats.append({"role": "result", "at": result["start"], "text": result["text"]})
    if ending is not result:
        beats.append({"role": "ending", "at": ending["start"], "text": ending["text"]})
    beats.sort(key=lambda b: b["at"])
    return {
        "beats": beats,
        "missing": [],
        "note": f"read from {len(cleaned)} spoken segments",
    }


# ---------------------------------------------------------------------------
# Graphics (chosen from content)
# ---------------------------------------------------------------------------

def _first_clip(plan: dict, predicate=None) -> dict | None:
    for item in (plan or {}).get("items") or []:
        if not isinstance(item, dict):
            continue
        if predicate is None or predicate(item):
            return item
    return None


def _segment_at(context: dict, t: float, window: float = 1.0) -> dict | None:
    segs = (context.get("transcript") or {}).get("segments") or []
    for seg in segs:
        if not isinstance(seg, dict):
            continue
        try:
            start = float(seg.get("start"))
            end = float(seg.get("end") or start)
        except (TypeError, ValueError):
            continue
        if start - window <= t <= end + window:
            return seg
    return None


# Candidate vertical centres for an automatic title, in preference order.
_TITLE_Y_CANDIDATES = (0.34, 0.16, 0.52, 0.78)


def _occupied_vertical_bands(regions: list[dict], vision: list[dict] | None,
                             start: float, end: float) -> list[float]:
    """Source-content vertical centres that are actually on screen in a window.

    Only real evidence counts: a camera region (pointer rest, click, creator
    mark, spoken cue or visual observation) and a visual observation with a
    region. Nothing is guessed from the title or the concept.
    """
    bands: list[float] = []
    for r in regions or []:
        if not isinstance(r, dict):
            continue
        try:
            r_start, r_end = float(r.get("start") or 0), float(r.get("end") or 0)
            y = float(r.get("focus_y", 0.5))
        except (TypeError, ValueError):
            continue
        if r_end >= start and r_start <= end:
            bands.append(min(1.0, max(0.0, y)))
    for obs in vision or []:
        if not isinstance(obs, dict):
            continue
        region = obs.get("region")
        if not isinstance(region, dict):
            continue
        try:
            o_start = float(obs.get("start") or 0)
            o_end = float(obs.get("end") or o_start + 1.5)
            y = float(region.get("focus_y", region.get("y", 0.5)))
        except (TypeError, ValueError):
            continue
        if o_end >= start and o_start <= end:
            bands.append(min(1.0, max(0.0, y)))
    return bands


def choose_title_y(regions: list[dict], vision: list[dict] | None,
                   start: float, end: float) -> tuple[float, list[float]]:
    """Pick a title centre that does not sit on the source's own content.

    The default is ``0.34``; when a real region or visual observation occupies
    that band during the title window, the farthest candidate wins. Returns the
    chosen ``y`` and the bands that were avoided, so the proposal can say why.
    """
    bands = _occupied_vertical_bands(regions, vision, start, end)
    if not bands:
        return _TITLE_Y_CANDIDATES[0], []
    # Prefer the default; otherwise the candidate farthest from every occupied
    # band. The first maximum wins, so ties keep the earlier (more neutral) pick.
    best_y, best_gap = _TITLE_Y_CANDIDATES[0], -1.0
    for y in _TITLE_Y_CANDIDATES:
        gap = min(abs(y - band) for band in bands)
        if gap > best_gap:
            best_y, best_gap = y, gap
    return best_y, bands


def graphics_commands(fmt: dict, plan: dict, context: dict,
                      regions: list[dict]) -> list[dict]:
    """Real overlay commands, chosen from the content and the treatment.

    A graphic is added only when the footage supports it: a timer only for a
    timed challenge, before/after labels only when the creator actually says
    those words, a counter only when a real number is spoken. The title is
    placed away from real on-screen content, never blindly at a fixed height.
    """
    duration = float((plan or {}).get("planned_duration_seconds") or 0)
    if duration <= 0:
        return []
    title = str((plan or {}).get("title") or "").strip()
    commands: list[dict] = []
    kinds = set(fmt.get("graphics") or [])
    first = _first_clip(plan)
    # The renderer sizes text as a fraction of the canvas *height*, so a
    # vertical canvas made the same title several times larger relative to its
    # width and it collided with the footage. Scale the title with the width.
    aspect = str(((plan or {}).get("style") or {}).get("aspect") or "16:9")
    try:
        aw, ah = (float(part) for part in aspect.split(":"))
        ratio = aw / ah if ah else 1.0
    except (ValueError, ZeroDivisionError):
        ratio = 16.0 / 9.0
    title_size = round(0.056 * ratio, 4)
    if "title" in kinds and title:
        t_start, t_end = 0.2, min(duration, 2.8)
        t_y, avoided = choose_title_y(regions, context.get("vision"),
                                      t_start, t_end)
        commands.append({"op": "add_graphic", "kind": "title",
                         "start": t_start, "end": t_end,
                         "x": 0.5, "y": t_y, "text": title,
                         "font_size": title_size,
                         "avoided_content": avoided})
    if "end_card" in kinds and title:
        commands.append({"op": "add_graphic", "kind": "end_card",
                         "start": max(0.0, duration - 2.0), "end": max(0.4, duration),
                         "x": 0.5, "y": 0.5, "text": title})

    text = " ".join(str(s.get("text") or "") for s in
                    (context.get("transcript") or {}).get("segments") or []).lower()
    if "timer" in kinds and first is not None and "challenge" in fmt.get("signals", {}).get("opportunity_types", []):
        commands.append({"op": "add_graphic", "kind": "timer",
                         "start": float(first["timeline_start"]),
                         "end": float(first["timeline_end"]),
                         "x": 0.85, "y": 0.1})

    if "label" in kinds and ("before" in text or "after" in text):
        if "before" in text:
            commands.append({"op": "add_graphic", "kind": "label",
                             "start": 0.2, "end": min(duration, 3.0),
                             "x": 0.5, "y": 0.28, "text": "Before"})
        if "after" in text:
            at = max(0.0, duration - 4.0)
            commands.append({"op": "add_graphic", "kind": "label",
                             "start": at, "end": max(at + 0.4, duration),
                             "x": 0.5, "y": 0.28, "text": "After"})

    if "highlight" in kinds and regions:
        best = max(regions, key=lambda r: float(r.get("confidence") or 0))
        commands.append({"op": "add_graphic", "kind": "highlight",
                         "start": float(best["start"]), "end": float(best["end"]),
                         "x": float(best["focus_x"]), "y": float(best["focus_y"]),
                         "width": 0.36, "height": 0.36})

    if "counter" in kinds:
        import re
        m = re.search(r"\b(\d+)\s*(%|times|x|seconds|s|ms|points?)\b", text)
        if m:
            commands.append({"op": "add_graphic", "kind": "counter",
                             "start": 0.2, "end": min(duration, 4.0),
                             "x": 0.15, "y": 0.1, "from": 0,
                             "to": int(m.group(1)), "suffix": m.group(2)})

    if "callout" in kinds:
        seg = next((s for s in (context.get("transcript") or {}).get("segments") or []
                    if isinstance(s, dict)
                    and any(w in str(s.get("text") or "").lower() for w in _STEP_WORDS)), None)
        if seg is not None:
            try:
                start = float(seg.get("start"))
            except (TypeError, ValueError):
                start = 0.0
            line = narration.shorter(str(seg.get("text") or ""))
            if line:
                commands.append({"op": "add_graphic", "kind": "callout",
                                 "start": max(0.0, start - 0.2),
                                 "end": min(duration, start + 3.0),
                                 "x": 0.5, "y": 0.28, "text": line})
    return commands


# ---------------------------------------------------------------------------
# The proposal
# ---------------------------------------------------------------------------

def _change(title: str, effect: str, range_: tuple[float, float],
            evidence: list[dict], commands: list[dict]) -> dict:
    return {"title": title, "effect": effect,
            "range": [round(range_[0], 3), round(range_[1], 3)],
            "evidence": evidence, "commands": commands}


def professional_proposal(plan: dict, context: dict, opts: dict | None = None) -> dict:
    """One reversible, evidence-carrying professional proposal.

    ``opts`` may carry ``treatment_id`` and ``camera_style``. The result has
    ``treatment``, ``story``, ``changes``, ``commands``, ``plan`` (the would-be
    plan), ``before``/``after`` durations and ``notes``. Nothing is persisted.
    """
    opts = opts or {}
    plan = dict(plan or {})
    idea = context.get("idea") or {}
    proposal = treatment.propose(context)
    format_id = str(opts.get("treatment_id") or proposal["format_id"])
    fmt = treatment.get(format_id)
    camera_style = str(opts.get("camera_style") or fmt["camera_style"])

    changes: list[dict] = []
    commands: list[dict] = []

    # 1. Treatment: the creative decision, applied as real style + camera.
    style = treatment.style_for(format_id)
    style_change = _change(
        f"Apply the “{fmt['label']}” treatment",
        f"{fmt['viewer_experience']}; {fmt['opening']}",
        (0.0, float(plan.get("planned_duration_seconds") or 0)),
        proposal["evidence"] or [{"source": "default", "matched": "no strong signal"}],
        [{"op": "set_treatment",
          "treatment": {"format": str(format_id), "label": fmt["label"]}},
         {"op": "set_style", "style": style}],
    )
    cam_cfg = camera.style_config(camera_style)
    cam_cmd: dict = {"op": "set_camera_settings"}
    if cam_cfg.get("enabled") is False:
        cam_cmd["enabled"] = False
    else:
        cam_cmd["transition"] = round(float(cam_cfg.get("transition", 0.8)), 3)
        cam_cmd["easing"] = "ease-in-out-cubic"
    style_change["commands"].append(cam_cmd)
    changes.append(style_change)
    commands.extend(style_change["commands"])

    # 2. Attention + click regions, sequenced. Manual regions are preserved.
    regions: list[dict] = []
    manual = [r for r in (plan.get("camera") or {}).get("regions") or []
              if isinstance(r, dict) and not (r.get("evidence") or {}).get("auto")]
    auto_existing = [r for r in (plan.get("camera") or {}).get("regions") or []
                     if isinstance(r, dict) and (r.get("evidence") or {}).get("auto")]
    if cam_cfg.get("enabled") is not False:
        telemetry = _telemetry(context)
        click_regions = camera.suggest_regions(telemetry, float(plan.get("planned_duration_seconds") or 0),
                                               style=camera_style)
        attention_regions = attention.build_regions(context, camera_style)
        merged = camera.sequence_regions(click_regions + attention_regions,
                                         float(plan.get("planned_duration_seconds") or 0),
                                         style=camera_style)
        if manual:
            kept = [r for r in merged
                    if not any(abs(float(r["start"]) - float(m["start"])) < 1.0 for m in manual)]
            add: list[dict] = []
            if kept:
                add = [{"op": "clear_zooms"}] + [
                    {"op": "add_zoom", "id": r["id"], "start": r["start"], "end": r["end"],
                     "focus_x": r["focus_x"], "focus_y": r["focus_y"], "zoom": r["zoom"],
                     "reason": r.get("reason")} for r in kept]
            changes.append(_change(
                "Move the camera to what matters",
                f"{len(kept)} evidence-grounded region(s); your {len(manual)} manual region(s) are preserved",
                (float(kept[0]["start"]), float(kept[-1]["end"])) if kept
                else (0.0, float(plan.get("planned_duration_seconds") or 0)),
                [r.get("evidence") or {"reason": r.get("reason")} for r in kept[:4]] or
                [{"source": "manual regions", "matched": f"{len(manual)} preserved"}],
                add,
            ))
            commands.extend(add)
        elif merged:
            changes.append(_change(
                "Move the camera to what matters",
                f"{len(merged)} region(s) from clicks, dwell, marks and speech",
                (float(merged[0]["start"]), float(merged[-1]["end"])),
                [r.get("evidence") or {"reason": r.get("reason")} for r in merged[:4]],
                [{"op": "clear_zooms"}] + [
                    {"op": "add_zoom", "id": r["id"], "start": r["start"], "end": r["end"],
                     "focus_x": r["focus_x"], "focus_y": r["focus_y"], "zoom": r["zoom"],
                     "reason": r.get("reason")} for r in merged],
            ))
            commands.append({"op": "clear_zooms"})
            commands.extend(changes[-1]["commands"][1:])
        elif auto_existing:
            changes.append(_change(
                "Keep the existing camera",
                "no new evidence, so the current regions are left alone",
                (0.0, float(plan.get("planned_duration_seconds") or 0)),
                [{"source": "attention", "matched": "no new region"}],
                [],
            ))
        regions = merged or manual

    # 3. Pacing, measured from the real audio.
    measured_audio = audio_path(context)
    pace = pacing.proposal(plan, {"audio_path": measured_audio,
                                  "transcript": context.get("transcript") or {}})
    for change in pace["changes"]:
        changes.append(change)
        commands.extend(change["commands"])

    # 4. Graphics, only when the content supports them.
    existing = [g for g in ((plan.get("graphics") or {}).get("items") or [])
                if isinstance(g, dict)]
    # Size overlays against the canvas the treatment will actually produce, not
    # the plan's previous aspect: a 9:16 treatment must not inherit a 16:9 title.
    graphics_plan = dict(plan)
    graphics_plan["style"] = style
    g_cmds = graphics_commands(fmt, graphics_plan, context, regions)
    if existing:
        changes.append(_change(
            "Keep your graphics",
            f"{len(existing)} overlay(s) already on the timeline are preserved",
            (0.0, float(plan.get("planned_duration_seconds") or 0)),
            [{"source": "plan", "matched": f"{len(existing)} existing overlays"}],
            [],
        ))
    elif g_cmds:
        g_evidence = [{"source": "treatment", "matched": fmt["label"]}]
        for cmd in g_cmds:
            if cmd.get("kind") == "title" and cmd.get("avoided_content"):
                g_evidence.append({
                    "source": "footage",
                    "matched": "title placed away from real on-screen content",
                    "avoided_bands": cmd["avoided_content"],
                })
        changes.append(_change(
            "Add graphics that earn their place",
            f"{len(g_cmds)} overlay(s) chosen from the treatment and the footage",
            (0.0, float(plan.get("planned_duration_seconds") or 0)),
            g_evidence,
            g_cmds,
        ))
        commands.extend(g_cmds)

    # 5. Captions, shortened from the creator's own words.
    narr = narration.proposal(plan, context)
    for change in narr["changes"]:
        changes.append(change)
        commands.extend(change["commands"])

    # Apply everything to a copy to compute the real resulting plan.
    before = float(plan.get("planned_duration_seconds") or 0)
    after_plan = dict(plan)
    if commands:
        ctx = {"ownership_ok": True, "idea_id": str(plan.get("idea_id") or idea.get("id") or ""),
               "revision": int(plan.get("revision") or 0),
               "source_duration": float((context.get("recording") or {}).get("duration_seconds") or 0)}
        after_plan = editing.apply_transaction(plan, commands, ctx)
    after = float(after_plan.get("planned_duration_seconds") or 0)

    return {
        "treatment": {
            "id": format_id, "label": fmt["label"],
            "rationale": proposal["rationale"],
            "evidence": proposal["evidence"],
            "confidence": proposal["confidence"],
            "alternatives": proposal["alternatives"],
            "camera_style": camera_style,
        },
        "story": story(context),
        "changes": changes,
        "commands": commands,
        "plan": after_plan,
        "before": round(before, 3),
        "after": round(after, 3),
        "delta_seconds": round(after - before, 3),
        "narration": narr["lines"],
        "notes": (context.get("notes") or []) + pace["notes"] + narr["notes"],
    }


# ---------------------------------------------------------------------------
# Named Director operations (each returns real, reversible commands)
# ---------------------------------------------------------------------------

def camera_style_commands(plan: dict, context: dict, style_id: str) -> tuple[list[dict], list[dict]]:
    """Rebuild the camera for a named style, preserving manual regions."""
    cfg = camera.style_config(style_id)
    changes: list[dict] = []
    commands: list[dict] = []
    if cfg.get("enabled") is False:
        changes.append(_change(
            "Switch to manual camera",
            "no automatic zooms will be generated; your regions stay exactly as they are",
            (0.0, float(plan.get("planned_duration_seconds") or 0)),
            [{"source": "camera style", "matched": "manual"}],
            [{"op": "set_camera_settings", "enabled": False}],
        ))
        return changes, changes[0]["commands"]

    duration = float(plan.get("planned_duration_seconds") or 0)
    telemetry = _telemetry(context)
    click_regions = camera.suggest_regions(telemetry, duration, style=style_id)
    attention_regions = attention.build_regions(context, style_id)
    merged = camera.sequence_regions(click_regions + attention_regions, duration, style=style_id)
    manual = [r for r in (plan.get("camera") or {}).get("regions") or []
              if isinstance(r, dict) and not (r.get("evidence") or {}).get("auto")]
    settings = {"op": "set_camera_settings",
                "transition": round(float(cfg.get("transition", 0.8)), 3),
                "easing": "ease-in-out-cubic"}
    commands.append(settings)
    if manual:
        kept = [r for r in merged
                if not any(abs(float(r["start"]) - float(m["start"])) < 1.0 for m in manual)]
        commands.append({"op": "clear_zooms"})
        commands += [{"op": "add_zoom", "id": r["id"], "start": r["start"], "end": r["end"],
                      "focus_x": r["focus_x"], "focus_y": r["focus_y"], "zoom": r["zoom"],
                      "reason": r.get("reason")} for r in kept]
        changes.append(_change(
            f"Use the {cfg['label']} camera",
            f"{len(kept)} new region(s); your {len(manual)} manual region(s) are preserved",
            (0.0, duration),
            [r.get("evidence") or {"reason": r.get("reason")} for r in kept[:4]] or
            [{"source": "camera style", "matched": cfg["label"]}],
            commands,
        ))
    elif merged:
        commands.append({"op": "clear_zooms"})
        commands += [{"op": "add_zoom", "id": r["id"], "start": r["start"], "end": r["end"],
                      "focus_x": r["focus_x"], "focus_y": r["focus_y"], "zoom": r["zoom"],
                      "reason": r.get("reason")} for r in merged]
        changes.append(_change(
            f"Use the {cfg['label']} camera",
            f"{len(merged)} region(s) regenerated for a {cfg['label'].lower()} feel",
            (float(merged[0]["start"]), float(merged[-1]["end"])),
            [r.get("evidence") or {"reason": r.get("reason")} for r in merged[:4]],
            commands,
        ))
    else:
        changes.append(_change(
            f"Use the {cfg['label']} camera",
            "the style is set; no region had enough evidence",
            (0.0, duration),
            [{"source": "camera style", "matched": cfg["label"]}],
            commands,
        ))
    return changes, commands


def subtle_graphics_commands(plan: dict) -> tuple[list[dict], list[dict]]:
    """Make every overlay quieter: smaller type, thinner rules, muted colour."""
    items = [g for g in ((plan.get("graphics") or {}).get("items") or [])
             if isinstance(g, dict)]
    if not items:
        return [], []
    commands = []
    for item in items:
        patch: dict = {"op": "modify_graphic", "id": item.get("id")}
        if item.get("font_size") is not None:
            patch["font_size"] = round(float(item["font_size"]) * 0.8, 4)
        if item.get("thickness") is not None:
            patch["thickness"] = round(float(item["thickness"]) * 0.6, 4)
        if item.get("title_size") is not None:
            patch["title_size"] = round(float(item["title_size"]) * 0.8, 4)
        if item.get("subtitle_size") is not None:
            patch["subtitle_size"] = round(float(item["subtitle_size"]) * 0.8, 4)
        if len(patch) > 2:
            commands.append(patch)
    change = _change(
        "Make the graphics more subtle",
        f"{len(commands)} overlay(s) quietened",
        (0.0, float(plan.get("planned_duration_seconds") or 0)),
        [{"source": "plan", "matched": f"{len(items)} overlays"}],
        commands,
    )
    return [change], commands


def opening_commands(plan: dict, context: dict) -> tuple[list[dict], list[dict]]:
    """Move the strongest real moment to the front, if it is not already.

    "Strongest" is measured from the transcript: a segment that contains a
    result or a surprise word is a better opening than a setup line. If the
    first clip is already the strongest, nothing is proposed — the module never
    reorders for its own sake.
    """
    items = [i for i in (plan or {}).get("items") or [] if isinstance(i, dict)]
    if len(items) < 2:
        return [], []
    segs = (context.get("transcript") or {}).get("segments") or []

    def score(item: dict) -> tuple[int, float]:
        try:
            t0 = float(item.get("timeline_start") or 0)
            t1 = float(item.get("timeline_end") or 0)
        except (TypeError, ValueError):
            return (0, 0.0)
        text = " ".join(str(s.get("text") or "") for s in segs
                        if isinstance(s, dict)
                        and float(s.get("start", -1)) >= t0 - 0.5
                        and float(s.get("start", -1)) < t1 + 0.5).lower()
        hits = sum(1 for w in _RESULT_WORDS if w in text)
        hits += sum(1 for w in _INTENSIFIERS if w in text) * 0.5
        return (hits, len(text.split()))

    ranked = sorted(items, key=lambda i: score(i), reverse=True)
    best = ranked[0]
    if int(best.get("index") or 0) == 1:
        return [], []
    if score(best)[0] <= score(items[0])[0]:
        return [], []
    order = [int(i["index"]) for i in items]
    order.remove(int(best["index"]))
    order.insert(0, int(best["index"]))
    commands = [{"op": "reorder_clips", "order": order}]
    change = _change(
        "Open on the strongest moment",
        f"clip {int(best.get('index'))} has the result; it moves to the front",
        (float(best.get("timeline_start") or 0), float(best.get("timeline_end") or 0)),
        [{"source": "transcript", "matched": "result/surprise words in this clip"}],
        commands,
    )
    return [change], commands


def webcam_away_commands(plan: dict, context: dict) -> tuple[list[dict], list[dict]]:
    """Move the webcam to the corner farthest from the most important region."""
    block = plan.get("webcam")
    if not isinstance(block, dict) or not block.get("visible", True):
        return [], []
    regions = camera.clamp_regions((plan.get("camera") or {}).get("regions") or [],
                                   float(plan.get("planned_duration_seconds") or 1e9))
    if not regions:
        return [], []
    best = max(regions, key=lambda r: float(r.get("confidence") or 0) * float(r.get("zoom") or 1))
    fx, fy = float(best["focus_x"]), float(best["focus_y"])
    x = 0.84 if fx <= 0.5 else 0.16
    y = 0.84 if fy <= 0.5 else 0.16
    commands = [{"op": "set_webcam", "webcam": {"x": x, "y": y}}]
    change = _change(
        "Move the webcam away from the important part",
        f"from ({fx:.2f}, {fy:.2f}) to the opposite corner",
        (float(best["start"]), float(best["end"])),
        [best.get("evidence") or {"reason": best.get("reason")}],
        commands,
    )
    return [change], commands
