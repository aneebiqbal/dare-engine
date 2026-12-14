"""Intelligent pacing (Mission 020).

Pacing is decided from the media, not from a rule of thumb. The module measures
real silence with FFmpeg's ``silencedetect`` and real speech gaps from the
transcript, then proposes *reversible* trims through the validated editing
layer.

It is deliberately conservative:

* only silence at the start or end of a clip (≥ 1.2 s) is trimmed, and only an
  interior silence of ≥ 2.0 s is removed — a natural pause inside a sentence is
  kept, because removing every silence makes a video feel machine-cut;
* nothing is removed when there is no audio to measure. A silent recording
  yields no pacing proposal rather than a fabricated one;
* every proposal carries the measured window as evidence and the expected
  duration change, and every change is an ordinary plan command, so undo
  restores it exactly.
"""
from __future__ import annotations

import re
import subprocess

from . import media

SILENCE_NOISE_DB = -45
MIN_EDGE_SILENCE = 1.2
MIN_INTERIOR_SILENCE = 2.0
MIN_CLIP_SECONDS = 0.4
MIN_SPEED_UP_WORDS_PER_SECOND = 1.2


class PacingError(RuntimeError):
    """A pacing decision cannot be produced from the media given."""


def _ffmpeg() -> str:
    media.ensure_tools()
    return "ffmpeg"


def silence_windows(path: str, *, noise_db: int = SILENCE_NOISE_DB,
                    min_silence: float = 0.5) -> list[tuple[float, float]]:
    """Real silence intervals in a media file, measured by FFmpeg.

    Returns ``(start, end)`` pairs in seconds. An unreadable file returns an
    empty list — the caller reports "no audio evidence" rather than guessing.
    """
    try:
        proc = subprocess.run(
            [_ffmpeg(), "-hide_banner", "-i", path,
             "-af", f"silencedetect=noise={noise_db}dB:d={min_silence}",
             "-f", "null", "-"],
            capture_output=True, text=True, timeout=180,
        )
    except (subprocess.TimeoutExpired, OSError):
        return []
    text = proc.stderr or ""
    starts = [float(m) for m in re.findall(r"silence_start:\s*(-?[\d.]+)", text)]
    ends = [float(m) for m in re.findall(r"silence_end:\s*(-?[\d.]+)", text)]
    out: list[tuple[float, float]] = []
    for i, start in enumerate(starts):
        end = ends[i] if i < len(ends) else None
        if end is None:
            # Silence runs to the end of the media; ffprobe the duration.
            end = _duration(path)
        if end is not None and end > start:
            out.append((round(start, 3), round(end, 3)))
    return out


def _duration(path: str) -> float | None:
    try:
        out = subprocess.run(
            ["ffprobe", "-v", "error", "-show_entries", "format=duration",
             "-of", "default=nw=1:nk=1", path],
            capture_output=True, text=True, timeout=60,
        )
        return round(float(out.stdout.strip()), 3)
    except (subprocess.TimeoutExpired, OSError, ValueError):
        return None


def transcript_gaps(transcript: dict | None, min_gap: float = 1.5) -> list[tuple[float, float]]:
    """Real gaps between spoken segments, from the transcript."""
    segs = (transcript or {}).get("segments")
    if not isinstance(segs, list):
        return []
    ordered: list[tuple[float, float]] = []
    for seg in segs:
        if not isinstance(seg, dict):
            continue
        try:
            start = float(seg.get("start"))
            end = float(seg.get("end") or start)
        except (TypeError, ValueError):
            continue
        ordered.append((start, end))
    ordered.sort()
    out = []
    for (s1, e1), (s2, e2) in zip(ordered, ordered[1:]):
        if s2 - e1 >= min_gap:
            out.append((round(e1, 3), round(s2, 3)))
    return out


def _change(title: str, effect: str, range_: tuple[float, float],
            evidence: list[dict], commands: list[dict]) -> dict:
    return {
        "title": title,
        "effect": effect,
        "range": [round(range_[0], 3), round(range_[1], 3)],
        "evidence": evidence,
        "commands": commands,
    }


def _words_per_second(transcript: dict | None, start: float, end: float) -> float | None:
    segs = (transcript or {}).get("segments")
    if not isinstance(segs, list):
        return None
    words = 0
    spoken = 0.0
    for seg in segs:
        if not isinstance(seg, dict):
            continue
        try:
            s = float(seg.get("start"))
            e = float(seg.get("end") or s)
        except (TypeError, ValueError):
            continue
        lo, hi = max(s, start), min(e, end)
        if hi <= lo:
            continue
        text = str(seg.get("text") or "").strip()
        if not text:
            continue
        words += len(text.split())
        spoken += hi - lo
    if spoken <= 0:
        return None
    return round(words / spoken, 3)


def proposal(plan: dict, context: dict) -> dict:
    """Reversible pacing changes grounded in measured audio and transcript.

    Returns ``{changes, notes}``. ``changes`` is empty when there is no audio
    evidence — that is an honest answer, not a failure.
    """
    changes: list[dict] = []
    notes: list[str] = []
    items = [i for i in (plan or {}).get("items") or [] if isinstance(i, dict)]
    audio_path = context.get("audio_path")
    silences = silence_windows(audio_path) if audio_path else []
    if audio_path and not silences:
        notes.append("the recording has no measurable silence to remove")
    if not audio_path:
        notes.append("no audio was available, so no silence could be measured")

    transcript = context.get("transcript") or {}
    for item in items:
        try:
            index = int(item["index"])
            start = float(item["source_start"])
            end = float(item["source_end"])
        except (KeyError, TypeError, ValueError):
            continue
        if end - start < 2.0:
            continue
        inside = [(max(a, start), min(b, end)) for a, b in silences
                  if min(b, end) - max(a, start) > 0.05]

        # Leading silence: the clip waits before anything is said.
        lead = next((w for w in inside if abs(w[0] - start) < 0.1
                     and w[1] - w[0] >= MIN_EDGE_SILENCE), None)
        if lead:
            new_start = round(lead[1], 3)
            if end - new_start >= MIN_CLIP_SECONDS:
                changes.append(_change(
                    f"Cut the waiting at the start of clip {index}",
                    f"opens {lead[1] - lead[0]:.1f}s sooner",
                    (start, lead[1]),
                    [{"source": "silencedetect", "silence": [lead[0], lead[1]]}],
                    [{"op": "trim_clip", "index": index, "source_start": new_start}],
                ))
                continue

        # Trailing silence: the clip keeps rolling after the thought ends.
        tail = next((w for w in inside if abs(w[1] - end) < 0.1
                     and w[1] - w[0] >= MIN_EDGE_SILENCE), None)
        if tail:
            new_end = round(tail[0], 3)
            if new_end - start >= MIN_CLIP_SECONDS:
                changes.append(_change(
                    f"Cut the silence at the end of clip {index}",
                    f"shortens by {end - tail[0]:.1f}s",
                    (tail[0], end),
                    [{"source": "silencedetect", "silence": [tail[0], tail[1]]}],
                    [{"op": "trim_clip", "index": index, "source_end": new_end}],
                ))
                continue

        # One long interior silence: split around it and drop the gap.
        interior = next((w for w in inside
                         if w[0] - start >= 0.4 and end - w[1] >= 0.4
                         and w[1] - w[0] >= MIN_INTERIOR_SILENCE), None)
        if interior:
            a, b = round(interior[0], 3), round(interior[1], 3)
            changes.append(_change(
                f"Remove a {b - a:.1f}s pause in the middle of clip {index}",
                "keeps the sentence, drops the gap",
                (a, b),
                [{"source": "silencedetect", "silence": [a, b]}],
                [{"op": "split_clip", "index": index, "at": a},
                 {"op": "trim_clip", "index": index + 1, "source_start": b}],
            ))
            continue

        # Redundant explanation: a long clip where very little is said.
        wps = _words_per_second(transcript, start, end)
        if (wps is not None and wps < MIN_SPEED_UP_WORDS_PER_SECOND
                and end - start >= 8.0):
            changes.append(_change(
                f"Speed up clip {index} slightly",
                f"{wps:g} words/s is slow for {end - start:.0f}s; 1.25× keeps the words",
                (start, end),
                [{"source": "transcript", "words_per_second": wps,
                  "duration": round(end - start, 3)}],
                [{"op": "set_speed", "index": index, "speed": 1.25}],
            ))

    gaps = transcript_gaps(transcript)
    if gaps and not silences:
        notes.append("the transcript has gaps but the audio could not be measured")
    return {"changes": changes, "notes": notes}
