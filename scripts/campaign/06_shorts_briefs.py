"""Derive caption groups and short-form editing briefs from saved Shorts.

Reads each flagship's saved ``script.shorts`` and writes a human-authored
production section into ``production_notes``. Nothing generated is changed.
Caption timing assumes ~150 spoken words per minute and is a planning aid;
final captions come from the real take.

Dry run by default; --apply writes.
"""
from __future__ import annotations

import argparse
import json
import re

from app import db

EMAIL = "aneeb@bpulse.dev"
CHANNEL_ID = "f1977dbc-67cc-4dca-8a55-9af3fd5cb583"
WPM = 150.0
WORD_SECONDS = 60.0 / WPM

IDEAS = [
    ("39c3bef4-2e44-4bda-a6c3-e30fdb7511f4", "I Let an AI Decide My Next Video"),
    ("c8b65bce-2bed-4d89-add2-a40c9e159725", "I Made an AI Watch My Most Boring Gameplay Ever"),
    ("c11ea35b-e59c-4800-87b7-17ad8a655bf3", "I Replaced My Entire Creator Tool Stack With One Open-Source AI"),
]


def _sentences(text: str) -> list[str]:
    parts = re.split(r"(?<=[.!?])\s+", (text or "").strip())
    return [p.strip() for p in parts if p.strip()]


def caption_groups(text: str, max_words: int = 5, min_words: int = 2) -> list[dict]:
    """Plan caption groups over one spoken line: 2-5 words, timed."""
    words: list[tuple[str, float]] = []
    total = sum(len(s.split()) for s in _sentences(text))
    seconds = max(1.0, total * WORD_SECONDS)
    cursor = 0.0
    for sentence in _sentences(text):
        sw = sentence.split()
        step = (len(sw) * WORD_SECONDS) / max(1, len(sw))
        for w in sw:
            words.append((w, cursor))
            cursor += step
    groups: list[dict] = []
    i = 0
    while i < len(words):
        n = min(max_words, len(words) - i)
        chunk = words[i:i + n]
        # Move a trailing small fragment into the previous group when possible.
        if len(words) - (i + n) == 1 and groups:
            chunk = words[i:i + n + 1]
            n += 1
        text_out = " ".join(w for w, _ in chunk)
        start = round(chunk[0][1] + 0.4, 2)
        end = round(chunk[-1][1] + step, 2)
        emphasis = ""
        for w, _ in chunk:
            clean = re.sub(r"[^A-Za-z0-9']", "", w)
            if len(clean) >= 6 or any(c.isdigit() for c in w):
                emphasis = clean
                break
        if not emphasis:
            for w, _ in chunk:
                if w[:1].isupper():
                    emphasis = re.sub(r"[^A-Za-z0-9']", "", w)
                    break
        groups.append({"start": start, "end": end, "text": text_out,
                       "emphasis": emphasis})
        i += n
    return groups


def brief(video_title: str, index: int, short: dict) -> str:
    groups = caption_groups(short.get("script") or "")
    lines = [
        f"### Short {index}: {short.get('title') or 'Untitled'}",
        f"- Spoken hook: {short.get('hook') or ''}",
        f"- From beat: {short.get('from_beat') or 'opening'}",
        "- Visual: cold open on the hook object/screen, creator in frame for the reaction; cut on the demonstration; keep the reveal for the last 2 seconds.",
        "- Edit rhythm: cut every 1.5-3s; pattern interrupt at ~3s and again at ~15s (camera push, sound hit or a hard cut to screen capture).",
        "- Captions (planned groups):",
    ]
    for g in groups:
        mark = f"  [emphasise: {g['emphasis']}]" if g["emphasis"] else ""
        lines.append(f"  - {g['start']:5.1f}-{g['end']:5.1f}s  {g['text']}{mark}")
    lines += [
        "- CTA: natural GitHub line only if the short's own story earns it; otherwise end on the reveal and let the long-form carry the CTA.",
        "",
    ]
    return "\n".join(lines)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true")
    args = ap.parse_args()

    rows = db.read("SELECT id::text FROM users WHERE email = %s", (EMAIL,))
    owner_id = rows[0][0]
    out = []
    for idea_id, title in IDEAS:
        row = db.read(
            "SELECT script::text, production_notes FROM video_ideas "
            "WHERE id = %s AND channel_id = %s", (idea_id, CHANNEL_ID))
        if not row:
            out.append({"id": idea_id, "error": "missing"})
            continue
        script = json.loads(row[0][0]) if row[0][0] else {}
        shorts = [s for s in script.get("shorts") or [] if isinstance(s, dict)]
        out.append({"id": idea_id, "title": title,
                    "shorts": len(shorts),
                    "titles": [s.get("title") for s in shorts],
                    "words": [len((s.get('script') or '').split()) for s in shorts]})
        if not shorts:
            continue
        section = ["", "SHORT-FORM GROWTH CAMPAIGN (caption + edit briefs)", ""]
        section.append(
            "Every Short opens on a visual hook in the first two seconds, keeps "
            "spoken narration intact, cuts every 1.5-3s, uses one pattern "
            "interrupt, and ends on the reveal. Captions stay 2-5 words per "
            "group, inside the central safe area, emphasis words on lime.")
        section.append("")
        for i, short in enumerate(shorts, start=1):
            section.append(brief(title, i, short))
        block = "\n".join(section)
        if args.apply:
            notes = (row[0][1] or "")
            # Replace an earlier generated block if this runs twice.
            marker = "SHORT-FORM GROWTH CAMPAIGN (caption + edit briefs)"
            if marker in notes:
                notes = notes.split("\n\n" + marker)[0]
            notes = notes.rstrip() + "\n" + block
            with db.session() as conn:
                with conn.cursor() as cur:
                    cur.execute(
                        "UPDATE video_ideas SET production_notes = %s, "
                        "updated_at=now() WHERE id = %s", (notes, idea_id))
        out[-1]["brief_chars"] = len(block)
    print(json.dumps(out, indent=2))
    if not args.apply:
        print("DRY RUN: nothing changed.")


if __name__ == "__main__":
    main()
