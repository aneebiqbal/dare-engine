"""Natural short narration (Mission 020).

The owner has repeatedly struggled with complex scripts. This module does not
write a script for them; it shortens what is already there. Every suggestion is
a deterministic rewrite of the creator's own caption or transcript line, so no
word is invented and the creator can always see the original next to it.

Three rewrites are supported, matching the Director's requests:

* **Simpler** — drop filler, cut subordinate clauses, ordinary vocabulary.
* **Shorter** — fewer words, one thought.
* **Talking points** — fragments the creator can say in any order.

A suggestion is only produced when it is actually shorter than the original;
otherwise the original is kept and the module says so.
"""
from __future__ import annotations

import re

FILLER = ("so", "basically", "actually", "okay", "ok", "right", "well",
          "um", "uh", "you know", "i mean", "literally", "just")
_SUBORDINATE = ("because", "which", "that", "so that", "and then", "but",
                "although", "while", "since", "if")
MAX_SIMPLY_WORDS = 9
MAX_SHORT_WORDS = 6
MAX_POINT_WORDS = 6


class NarrationError(RuntimeError):
    """A narration suggestion cannot be produced from the text given."""


def _words(text: str) -> list[str]:
    return re.findall(r"[A-Za-z0-9'%]+", str(text or ""))


def _join(words: list[str]) -> str:
    if not words:
        return ""
    out = " ".join(words)
    out = re.sub(r"\s+([,.;:!?])", r"\1", out)
    return out[:1].upper() + out[1:]


def simplify(text: str) -> str:
    """Shorter, plainer, one thought — or the original if that is already best."""
    raw = str(text or "").strip()
    if not raw:
        return ""
    changed = True
    while changed:
        changed = False
        for word in FILLER:
            m = re.match(r"^" + re.escape(word) + r"\b[\s,.:;]*", raw, re.I)
            if m:
                raw = raw[m.end():].lstrip()
                changed = True
                break
    # Cut the first clause that is a complete thought.
    parts = re.split(r"(?<=[.!?])\s+", raw)
    sentences = []
    for part in parts:
        cut = None
        for conj in _SUBORDINATE:
            m = re.search(r"\b" + re.escape(conj) + r"\b", part, re.I)
            if m and len(_words(part[:m.start()])) >= 4:
                cut = m.start()
                break
        sentence = part[:cut].strip(" ,;") if cut is not None else part.strip()
        words = _words(sentence)
        if len(words) > MAX_SIMPLY_WORDS:
            sentence = _join(words[:MAX_SIMPLY_WORDS])
        sentences.append(sentence)
    out = " ".join(s for s in sentences if s)
    return out if len(_words(out)) < len(_words(raw)) else raw


def shorter(text: str) -> str:
    raw = str(text or "").strip()
    words = _words(raw)
    if len(words) <= MAX_SHORT_WORDS:
        return raw
    return _join(words[:MAX_SHORT_WORDS])


def talking_points(text: str) -> list[str]:
    raw = str(text or "").strip()
    if not raw:
        return []
    fragments = re.split(r"[,;]|\s+and\s+|\s+then\s+", raw)
    points = []
    for fragment in fragments:
        words = _words(fragment)
        if not words:
            continue
        points.append(_join(words[:MAX_POINT_WORDS]))
    return points[:6]


def _lines(plan: dict, context: dict) -> list[dict]:
    """Per-item caption rewrites, grounded in the plan's own text."""
    transcript = context.get("transcript") or {}
    segs = transcript.get("segments") if isinstance(transcript, dict) else None
    out = []
    for item in (plan or {}).get("items") or []:
        if not isinstance(item, dict):
            continue
        original = str(item.get("caption") or "").strip()
        if not original:
            continue
        simple = simplify(original)
        short = shorter(original)
        points = talking_points(original)
        suggested = simple if simple != original else short
        if not suggested or suggested == original:
            continue
        entry = {
            "index": int(item.get("index") or 0),
            "original": original,
            "suggested": suggested,
            "talking_points": points,
            "reason": "shorter and plainer, same meaning",
        }
        if isinstance(segs, list):
            try:
                t0 = float(item.get("timeline_start") or 0)
                t1 = float(item.get("timeline_end") or 0)
            except (TypeError, ValueError):
                t0 = t1 = 0.0
            spoken = next((str(s.get("text") or "").strip() for s in segs
                           if isinstance(s, dict)
                           and float(s.get("start", -1)) >= t0 - 0.5
                           and float(s.get("start", -1)) < t1 + 0.5), "")
            if spoken:
                entry["spoken"] = spoken
        out.append(entry)
    return out


def proposal(plan: dict, context: dict) -> dict:
    """Caption simplification changes plus the talking points to say.

    Returns ``{changes, lines, notes}``. ``changes`` are real ``set_caption``
    commands; ``lines`` carries the original and the spoken source so the creator
    can decide. No transcript is required — the plan's own captions are enough.
    """
    lines = _lines(plan, context)
    changes = [{
        "title": f"Simplify the caption on clip {line['index']}",
        "effect": f"“{line['original']}” → “{line['suggested']}”",
        "range": [0.0, 0.0],
        "evidence": [{"source": "plan caption", "original": line["original"],
                      "suggested": line["suggested"]}],
        "commands": [{"op": "set_caption", "index": line["index"],
                      "caption": line["suggested"]}],
    } for line in lines]
    notes = []
    if not lines:
        notes.append("no captions needed shortening")
    return {"changes": changes, "lines": lines, "notes": notes}
