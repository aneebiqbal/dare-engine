"""Editing assembly: recorded takes + the saved script -> a first cut.

Round 4 (agent I). The input is a snapshot of the saved script's scenes and the
takes the creator attached to them (``edit_assemblies.plan``). Every step is
deterministic and local:

1. analyse   ffprobe each take (duration, video/audio streams).
2. transcribe the existing word-level transcription (clip.transcribe).
3. align     score each take's transcript against every scene's spoken lines;
             a take attached to scene 2 that actually says scene 3's lines is
             reported, not silently used.
4. choose    one take per scene: the creator's chosen take, else the best
             aligned one (latest wins a tie). Skipped scenes are left out.
5. decide    cut in/out points trimmed to the speech, B-roll slots, sound cues
             and transitions placed on the timeline from the saved scene fields.
6. captions  the timeline's words -> SRT (clip.caption.write_srt).
7. shorts    the script's saved Shorts mapped onto the real timeline, plus
             sentence-aligned windows from the clip selector (clip.select),
             ordered by its cheap prior. No model call.
8. render    a 1080p master (export) and a small preview with burned captions.

No step writes or rewrites words: captions are what was actually said, and the
script is only read.
"""
from __future__ import annotations

import dataclasses
import difflib
import json
import re
import subprocess

from .transcribe import Word

FFMPEG = "ffmpeg"
FFPROBE = "ffprobe"
PAD_IN = 0.15
PAD_OUT = 0.35
MISMATCH_MARGIN = 0.15
LOW_ALIGNMENT = 0.35


# ------------------------------------------------------------------ analysis

def probe(path: str) -> dict:
    out = subprocess.run(
        [FFPROBE, "-v", "error", "-show_entries", "format=duration",
         "-show_entries", "stream=codec_type,width,height", "-of", "json", path],
        capture_output=True, text=True, check=True, timeout=60,
    ).stdout
    data = json.loads(out)
    streams = data.get("streams") or []
    video = next((s for s in streams if s.get("codec_type") == "video"), None)
    return {
        "duration": float((data.get("format") or {}).get("duration") or 0.0),
        "has_video": video is not None,
        "has_audio": any(s.get("codec_type") == "audio" for s in streams),
        "width": int((video or {}).get("width") or 0),
        "height": int((video or {}).get("height") or 0),
    }


# ----------------------------------------------------------------- alignment

_WORD = re.compile(r"[^\W_]+", re.UNICODE)


def tokens(text: str) -> list[str]:
    return [t.lower() for t in _WORD.findall(text or "")]


def alignment_score(spoken: str, say_lines: list[str]) -> float:
    """0..1: how much of the scene's lines the take actually says, in order.

    Blend of ordered similarity (difflib over word tokens) and recall of the
    scene's words, so a take with extra chatter around the lines still scores
    well while a take of a different scene does not.
    """
    want = tokens(" ".join(say_lines or []))
    got = tokens(spoken)
    if not want or not got:
        return 0.0
    matcher = difflib.SequenceMatcher(a=want, b=got, autojunk=False)
    matched = sum(block.size for block in matcher.get_matching_blocks())
    recall = matched / len(want)
    ratio = matcher.ratio()
    return round(0.7 * recall + 0.3 * ratio, 3)


def align_takes(scenes: list[dict], takes: list[dict], transcripts: dict[str, list[Word]]) -> list[dict]:
    """Per take: declared scene, best-matching scene and both scores."""
    out = []
    for take in takes:
        words = transcripts.get(take["id"]) or []
        spoken = " ".join(w.text for w in words)
        scores = {s["n"]: alignment_score(spoken, s.get("say") or []) for s in scenes}
        declared = int(take["scene_n"])
        best = max(scores, key=lambda n: (scores[n], n == declared)) if scores else declared
        declared_score = scores.get(declared, 0.0)
        out.append({
            "take_id": take["id"],
            "filename": take.get("filename"),
            "scene_n": declared,
            "score": declared_score,
            "best_scene": best,
            "best_score": scores.get(best, 0.0),
            "mismatch": best != declared and scores.get(best, 0.0) - declared_score > MISMATCH_MARGIN,
            "low": declared_score < LOW_ALIGNMENT,
            "words": len(words),
        })
    return out


def choose_takes(scenes: list[dict], alignment: list[dict], selected: dict, skipped: list[int],
                 order: dict[str, int]) -> dict[int, dict]:
    """scene n -> alignment row of the take to use."""
    chosen: dict[int, dict] = {}
    for scene in scenes:
        n = scene["n"]
        if n in skipped:
            continue
        rows = [a for a in alignment if a["scene_n"] == n]
        if not rows:
            continue
        pick = next((a for a in rows if a["take_id"] == selected.get(str(n))), None)
        if pick is None:
            pick = max(rows, key=lambda a: (a["score"], order.get(a["take_id"], 0)))
        chosen[n] = pick
    return chosen


# ------------------------------------------------------------------ decisions

def speech_window(words: list[Word], duration: float) -> tuple[float, float]:
    """In/out points trimmed to the speech, with a little air either side."""
    if not words:
        return 0.0, round(duration, 3)
    start = max(0.0, words[0].start - PAD_IN)
    end = min(duration, words[-1].end + PAD_OUT) if duration else words[-1].end + PAD_OUT
    if end - start < 0.5:
        return 0.0, round(duration, 3)
    return round(start, 3), round(end, 3)


def decide(scenes: list[dict], chosen: dict[int, dict], transcripts: dict[str, list[Word]],
           probes: dict[str, dict]) -> dict:
    """Cut list + timeline placements from the saved scene fields."""
    cuts, broll, sounds, transitions, overlays, missing = [], [], [], [], [], []
    t = 0.0
    for scene in scenes:
        n = scene["n"]
        pick = chosen.get(n)
        if pick is None:
            missing.append(n)
            continue
        words = transcripts.get(pick["take_id"]) or []
        dur = probes.get(pick["take_id"], {}).get("duration", 0.0)
        cut_in, cut_out = speech_window(words, dur)
        length = round(cut_out - cut_in, 3)
        cuts.append({
            "scene_n": n, "purpose": scene.get("purpose"), "take_id": pick["take_id"],
            "filename": pick.get("filename"), "in_s": cut_in, "out_s": cut_out,
            "timeline_start_s": round(t, 3), "timeline_end_s": round(t + length, 3),
            "alignment": pick["score"], "planned_s": scene.get("duration_s"),
        })
        for i, item in enumerate(scene.get("broll") or []):
            # B-roll slots share the scene's length; the editor drops the clip in.
            share = length / max(1, len(scene.get("broll") or []))
            broll.append({"scene_n": n, "item": item, "at_s": round(t + i * share, 3),
                          "until_s": round(t + (i + 1) * share, 3)})
        if scene.get("sound_cue"):
            sounds.append({"scene_n": n, "cue": scene["sound_cue"], "at_s": round(t, 3)})
        if scene.get("on_screen"):
            overlays.append({"scene_n": n, "text": scene["on_screen"], "at_s": round(t, 3),
                             "until_s": round(t + length, 3)})
        if scene.get("transition"):
            transitions.append({"after_scene": n, "kind": scene["transition"],
                                "at_s": round(t + length, 3)})
        t += length
    return {"cuts": cuts, "broll_slots": broll, "sound_cues": sounds,
            "transitions": transitions, "overlays": overlays,
            "missing_scenes": missing, "runtime_s": round(t, 3)}


def timeline_words(cuts: list[dict], transcripts: dict[str, list[Word]]) -> list[Word]:
    """The words that survive the cut, shifted onto the assembled timeline."""
    out: list[Word] = []
    for cut in cuts:
        shift = cut["timeline_start_s"] - cut["in_s"]
        for w in transcripts.get(cut["take_id"]) or []:
            if w.start >= cut["in_s"] and w.end <= cut["out_s"] + 0.05:
                out.append(Word(round(w.start + shift, 3), round(w.end + shift, 3), w.text))
    return out


_ENDS = re.compile(r"[.!?؟۔]$")


def caption_blocks(cuts: list[dict], transcripts: dict[str, list[Word]],
                   max_words: int = 6) -> list[Word]:
    """Caption lines on the timeline: short phrases that never span a cut,
    a sentence end or a pause."""
    blocks: list[Word] = []
    for cut in cuts:
        words = timeline_words([cut], transcripts)
        current: list[Word] = []
        for w in words:
            if current and (len(current) >= max_words or w.start - current[-1].end > 0.8
                            or _ENDS.search(current[-1].text)):
                blocks.append(Word(current[0].start, current[-1].end,
                                   " ".join(c.text for c in current)))
                current = []
            current.append(w)
        if current:
            blocks.append(Word(current[0].start, current[-1].end, " ".join(c.text for c in current)))
    return blocks


def write_srt(path: str, blocks: list[Word]) -> None:
    def ts(seconds: float) -> str:
        ms = int(round(max(0.0, seconds) * 1000))
        h, ms = divmod(ms, 3_600_000)
        m, ms = divmod(ms, 60_000)
        s, ms = divmod(ms, 1000)
        return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"

    with open(path, "w", encoding="utf-8") as fh:
        fh.write("\n".join(f"{i}\n{ts(b.start)} --> {ts(b.end)}\n{b.text}\n"
                           for i, b in enumerate(blocks, start=1)))


def shorts(cuts: list[dict], words: list[Word], script_shorts: list[dict],
           scenes: list[dict], limit: int = 5) -> list[dict]:
    """Saved Shorts placed on the real timeline, then clip-selector windows."""
    from .select import grow_windows, non_max_suppress, segment_sentences

    out = []
    def key(text) -> str:
        return re.sub(r"\s+", " ", (text or "").strip().lower())

    by_purpose = {}
    for s in scenes:
        for name in [s.get("purpose"), *(s.get("aliases") or [])]:
            if key(name):
                by_purpose.setdefault(key(name), s["n"])
    for short in script_shorts or []:
        n = by_purpose.get(key(short.get("from_beat")))
        cut = next((c for c in cuts if c["scene_n"] == n), None)
        out.append({
            "source": "script", "title": short.get("title"), "from_scene": n,
            "start_s": cut["timeline_start_s"] if cut else None,
            "end_s": cut["timeline_end_s"] if cut else None,
            "placed": cut is not None,
            "note": None if cut else "its scene has no usable take yet",
        })
    sentences = segment_sentences(words)
    windows = non_max_suppress(grow_windows(sentences, min_seconds=8.0, max_seconds=60.0), limit=limit)
    for w in sorted(windows, key=lambda w: w.prior, reverse=True)[:limit]:
        out.append({"source": "selector", "title": None, "start_s": round(w.start, 3),
                    "end_s": round(w.end, 3), "text": w.text[:240], "prior": round(w.prior, 3),
                    "placed": True})
    return out


# -------------------------------------------------------------------- render

def _run(cmd: list[str]) -> None:
    proc = subprocess.run(cmd, capture_output=True, text=True)
    if proc.returncode != 0:
        raise RuntimeError(f"ffmpeg failed: {proc.stderr[-1500:]}")


def render_segment(src: str, info: dict, cut: dict, out: str, *, width: int, height: int,
                   encode: list[str]) -> None:
    """One cut, normalised to the master size, 30 fps, stereo AAC."""
    length = max(0.1, cut["out_s"] - cut["in_s"])
    vf = (f"scale={width}:{height}:force_original_aspect_ratio=decrease,"
          f"pad={width}:{height}:(ow-iw)/2:(oh-ih)/2,setsar=1,fps=30,format=yuv420p")
    cmd = [FFMPEG, "-y", "-ss", f"{cut['in_s']:.3f}", "-t", f"{length:.3f}", "-i", src]
    inputs = 1
    if info.get("has_video"):
        vmap = "0:v:0"
    else:
        cmd += ["-f", "lavfi", "-t", f"{length:.3f}", "-i", f"color=c=black:s={width}x{height}:r=30"]
        vmap = f"{inputs}:v:0"
        inputs += 1
    if info.get("has_audio"):
        amap = "0:a:0"
    else:
        cmd += ["-f", "lavfi", "-t", f"{length:.3f}", "-i", "anullsrc=r=48000:cl=stereo"]
        amap = f"{inputs}:a:0"
    cmd += ["-map", vmap, "-map", amap, "-vf", vf, *encode,
            "-c:a", "aac", "-b:a", "160k", "-ar", "48000", "-ac", "2",
            "-shortest", out]
    _run(cmd)


def concat(segments: list[str], out: str, listfile: str) -> None:
    with open(listfile, "w") as fh:
        for seg in segments:
            fh.write(f"file '{seg}'\n")
    _run([FFMPEG, "-y", "-f", "concat", "-safe", "0", "-i", listfile, "-c", "copy",
          "-movflags", "+faststart", out])


def preview(master: str, out: str, srt: str | None, fonts_dir: str | None) -> bool:
    """A small preview; captions burned in when libass can render them.

    Returns whether captions were burned in.
    """
    base = ["-vf", "scale=640:-2"]
    tail = ["-c:v", "libx264", "-preset", "veryfast", "-crf", "30",
            "-c:a", "aac", "-b:a", "96k", "-movflags", "+faststart", out]
    if srt:
        style = "FontName=Noto Naskh Arabic,FontSize=18,Outline=1,MarginV=18"
        sub = f"subtitles={srt}:force_style='{style}'"
        if fonts_dir:
            sub = f"subtitles={srt}:fontsdir={fonts_dir}:force_style='{style}'"
        try:
            _run([FFMPEG, "-y", "-i", master, "-vf", f"scale=640:-2,{sub}", *tail])
            return True
        except RuntimeError:
            pass
    _run([FFMPEG, "-y", "-i", master, *base, *tail])
    return False


@dataclasses.dataclass
class Assembly:
    decisions: dict
    alignment: list[dict]
    shorts: list[dict]
    captions: list[Word]
    probes: dict


def plan_edit(plan: dict, transcripts: dict[str, list[Word]], probes: dict[str, dict]) -> Assembly:
    """Everything up to (not including) rendering. Pure given its inputs."""
    scenes = plan.get("scenes") or []
    takes = [t for t in plan.get("takes") or [] if t.get("id") in probes]
    order = {t["id"]: i for i, t in enumerate(takes)}
    alignment = align_takes(scenes, takes, transcripts)
    chosen = choose_takes(scenes, alignment, plan.get("selected") or {},
                          [int(n) for n in plan.get("skipped") or []], order)
    decisions = decide(scenes, chosen, transcripts, probes)
    words = timeline_words(decisions["cuts"], transcripts)
    return Assembly(decisions=decisions, alignment=alignment,
                    shorts=shorts(decisions["cuts"], words, plan.get("shorts") or [], scenes),
                    captions=caption_blocks(decisions["cuts"], transcripts), probes=probes)
