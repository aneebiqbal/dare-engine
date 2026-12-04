"""The production book: a real, version-bound PDF built on the dossier renderer.

The book prints one saved story-treatment version. Spoken narration and recording
instructions are separate sections, so a creator never reads a camera note as a
line to say. Every page footer carries the treatment version id, and a version
whose idea is not approved against the stored evidence carries a DRAFT banner.

Nothing here calls a model: the book prints the treatment it was given, and when
no treatment exists it prints the deterministic structural outline, marked as
derived and draft.
"""
from __future__ import annotations

import datetime
import html

from fpdf.enums import XPos, YPos
from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import Response

from . import creative, ideas, production, storytelling
from .pdf import (
    ACCENT, FAINT, INK, MUTED, OK, PAPER, RULE, WARN, DossierPDF,
    _bullets, _chip, _clean, _clip, _ensure, _label, _label_value, _list,
    _mc, _note_box, _section, _setup, _table, _when, timecode,
)
from .users import audit

router = APIRouter(tags=["production-book"])

BOOK_SECTIONS = (
    "Creative direction",
    "Title and thumbnail alternatives",
    "Equipment and software",
    "Preparation",
    "Narration",
    "Scene-by-scene recording",
    "Shot list",
    "Visual and sound direction",
    "Editing plan",
    "Humor and reveal",
    "Potential Shorts",
    "Production checklist",
    "Publishing description",
    "Fact-check status",
    "Original sources",
)

_MODE_TITLE = {
    "book": "PRODUCTION BOOK",
    "script": "RECORDING SCRIPT",
    "handoff": "EDITING HANDOFF",
}


class ProductionBookPDF(DossierPDF):
    """The dossier renderer with the treatment version bound into the footer."""

    def __init__(self, title: str, version: int | None, treatment_id: str | None = None,
                 draft: bool = False):
        super().__init__(title, version)
        self.treatment_id = treatment_id
        self.draft = draft

    def footer(self):
        if self.page_no() == 1:
            return
        self.set_y(-13)
        self.set_font("noto", size=8)
        self.set_text_color(*MUTED)
        tag = f"treatment v{self.clipdesk_version}"
        if self.treatment_id:
            tag += f" · {self.treatment_id[:8]}"
        if self.draft:
            tag += " · DRAFT"
        self.cell(0, 6, f"ClipDesk production book · {tag} · page {self.page_no()} of {{nb}}",
                  align="C", new_x=XPos.LMARGIN, new_y=YPos.NEXT)


# --------------------------------------------------------------- the payload

def _software(text: str) -> list[str]:
    """The tools a demonstration names, derived from the book's own text."""
    found = []
    for tool in ("django", "python", "docker", "postgres", "sqlite", "git",
                 "node", "react", "ffmpeg", "obs", "basedpyright", "gunicorn",
                 "premiere", "davinci", "capcut", "canva"):
        if tool in text.lower() and tool not in found:
            found.append(tool)
    return found


def _equipment_items(book_payload: dict, creator: dict | None) -> list[str]:
    items = list(book_payload.get("equipment") or [])
    resources = (creator or {}).get("production_resources") or {}
    if isinstance(resources, dict):
        for value in resources.values():
            if isinstance(value, str) and value.strip():
                items.append(value.strip())
            elif isinstance(value, list):
                items.extend(str(x).strip() for x in value if str(x).strip())
    hardware = (creator or {}).get("equipment")
    if isinstance(hardware, str) and hardware.strip():
        items.append(hardware.strip())
    return list(dict.fromkeys(i for i in items if i))[:10]


def _source_rows(idea: dict, records: list[dict]) -> list[dict]:
    by_url = {r.get("source_url"): r for r in records or []}
    out = []
    for url in idea.get("sources") or []:
        record = by_url.get(url) or {}
        title = html.unescape(record.get("title") or "") or url
        out.append({
            "title": title, "url": url,
            "published_at": record.get("published_at"),
            "retrieved_at": record.get("retrieved_at"),
        })
    return out


def build_book(idea: dict, treatment_row: dict | None = None, *,
               channel: dict | None = None, creator: dict | None = None,
               records: list[dict] | None = None) -> dict:
    """The book for one idea and one saved treatment version.

    ``treatment_row`` is the exact stored version (``storytelling.treatment_version``).
    With no treatment the book is the deterministic structural outline, marked
    ``derived`` and draft; it is never presented as a generated treatment.
    """
    records = records or []
    concept = idea.get("concept") or {}
    script = idea.get("script") or {}
    claims = idea.get("claims") or []
    derived = treatment_row is None
    payload = dict((treatment_row or {}).get("payload") or {})
    if derived:
        payload = storytelling.derived_treatment(idea)
    fallback = True if derived else bool(treatment_row.get("fallback"))
    approved = (not fallback) and ideas.approval_is_current(idea)

    scenes = [s for s in payload.get("scenes") or [] if isinstance(s, dict)]
    prod = payload.get("production") or {}
    narration = {
        "hook": script.get("hook") or idea.get("hook") or "",
        "scenes": [
            {"number": s.get("number"), "narration": s.get("narration"),
             "duration_seconds": s.get("duration_seconds")}
            for s in scenes
        ],
        "payoff": script.get("payoff") or concept.get("viewer_transformation")
        or idea.get("promise") or "",
    }
    verified = [c for c in claims if c.get("status") in ("SUPPORTED", "PARTIALLY_SUPPORTED")]
    unresolved = [c for c in claims if c.get("status") in ("UNSUPPORTED", "DISPUTED")]
    text_for_tools = " ".join(
        [concept.get("demonstration") or ""]
        + [s.get("show") or "" for s in scenes]
        + [s.get("camera") or "" for s in scenes]
    )
    preparation = list(prod.get("preparation") or [])
    if not preparation:
        preparation = [str(x).strip() for x in script.get("recording_prep") or []
                       if str(x).strip()]
    visual = list(dict.fromkeys(
        [s.get("show") for s in scenes if s.get("show")]
        + [s.get("broll") for s in scenes if s.get("broll")]
    ))
    sound = list(dict.fromkeys(
        [s.get("sound") for s in scenes if s.get("sound")]))
    return {
        "title": idea.get("title") or "Untitled production",
        "idea_id": idea.get("id"),
        "treatment_id": (treatment_row or {}).get("id"),
        "version": (treatment_row or {}).get("version"),
        "derived": derived,
        "fallback": fallback,
        "draft": not approved,
        "approved": approved,
        "channel": (channel or {}).get("display_name"),
        "format": idea.get("platform"),
        "effort": script.get("production_effort") or "medium",
        "creative_direction": {
            "premise": payload.get("premise") or concept.get("premise"),
            "viewer_promise": payload.get("viewer_promise")
            or concept.get("viewer_transformation") or idea.get("promise"),
            "tone": payload.get("tone"),
            "hook": script.get("hook") or idea.get("hook"),
            "visual_concept": concept.get("demonstration"),
            "unique_contribution": concept.get("unique_contribution"),
            "experiment_status": concept.get("experiment_status") or "PROPOSED_EXPERIMENT",
            "outcome_pending": creative.outcome_pending(idea),
            "humor_beats": payload.get("humor_beats") or [],
            "twist_beat": payload.get("twist_beat") or "",
        },
        "title_options": payload.get("title_options") or [],
        "equipment": _equipment_items(prod, creator),
        "software": list(prod.get("software") or []) or _software(text_for_tools),
        "preparation": preparation,
        "narration": narration,
        # Recording instructions only: the spoken words live in `narration`, so
        # a camera note can never be read as a line to say.
        "scenes": [
            {k: s.get(k) for k in (
                "number", "purpose", "duration_seconds", "show", "camera", "broll",
                "editing", "sound", "transition", "depends_on_result")}
            for s in scenes
        ],
        "shot_list": list(prod.get("shot_list") or []),
        "visual_direction": visual,
        "sound_direction": sound,
        "editing_plan": list(prod.get("editing_plan") or []),
        "shorts": payload.get("shorts") or [],
        "publishing_description": payload.get("publishing_description")
        or script.get("publishing_description") or "",
        "fact_check": {
            "status": ideas.readiness(idea),
            "verified": [
                {"text": c.get("text"), "status": c.get("status"),
                 "source_ids": c.get("source_ids") or [], "reason": c.get("reason")}
                for c in verified
            ],
            "unresolved": [
                {"text": c.get("text"), "status": c.get("status"),
                 "reason": c.get("reason"), "source_ids": c.get("source_ids") or []}
                for c in unresolved
            ],
            "experiment_status": concept.get("experiment_status") or "PROPOSED_EXPERIMENT",
            "outcome_pending": creative.outcome_pending(idea),
            "depends_on_result": payload.get("depends_on_result") or [],
            "invented_result_flags": payload.get("invented_result_flags") or [],
        },
        "sources": _source_rows(idea, records),
    }


# ------------------------------------------------------------------ drawing

def _cover(pdf: ProductionBookPDF, book: dict, mode: str) -> None:
    pdf.add_page()
    pdf.set_fill_color(*PAPER)
    pdf.rect(0, 0, pdf.w, pdf.h, style="F")
    pdf.set_fill_color(*ACCENT)
    pdf.rect(0, 0, 6, pdf.h, style="F")

    pdf.set_y(28)
    _mc(pdf, f"CLIPDESK  ·  {_MODE_TITLE.get(mode, 'PRODUCTION BOOK')}",
        size=9, height=5, color=ACCENT)
    pdf.ln(5)
    _mc(pdf, book["title"], size=22, height=10, bold=True)
    pdf.ln(2)
    who = [x for x in (book.get("channel"), book.get("format")) if x]
    if who:
        _mc(pdf, "  ·  ".join(str(x) for x in who), size=11, height=6, color=MUTED)
    pdf.ln(5)

    if book.get("draft"):
        _chip(pdf, "  DRAFT — NOT APPROVED  ", ACCENT)
    else:
        _chip(pdf, f"  APPROVED · v{book.get('version')}  ", OK)
    pdf.ln(8)
    if book.get("draft"):
        _mc(pdf, "This book is a draft: the treatment is a structural outline or "
                 "the idea is not approved against the stored evidence. It is not "
                 "an approved production document.", size=9.5, height=5, color=MUTED)
        pdf.ln(3)
    if book.get("derived"):
        _mc(pdf, "No model treatment is saved for this idea; this book prints the "
                 "deterministic outline derived from the stored script.",
             size=9.5, height=5, color=MUTED)
        pdf.ln(3)

    runtime = sum(int(s.get("duration_seconds") or 0) for s in book.get("scenes") or [])
    facts = [
        ("Format", book.get("format") or "—"),
        ("Planned runtime", timecode(runtime) if runtime else "—"),
        ("Treatment", f"v{book.get('version')}" if book.get("version") is not None else "—"),
        ("Production effort", book.get("effort") or "—"),
        ("Scenes", str(len(book.get("scenes") or []))),
        ("Generated", datetime.date.today().isoformat()),
    ]
    col = (pdf.epw - 8) / 2
    top = pdf.get_y()
    for i, (label, value) in enumerate(facts):
        cx = pdf.l_margin + (i % 2) * (col + 8)
        cy = top + (i // 2) * 13
        pdf.set_xy(cx, cy)
        _mc(pdf, label.upper(), size=7.5, height=4.4, color=FAINT, x=cx, width=col)
        pdf.set_x(cx)
        _mc(pdf, str(value), size=11, height=6, x=cx, width=col)
    pdf.set_y(top + 3 * 13 + 3)

    objective = (book.get("creative_direction") or {}).get("viewer_promise")
    if objective:
        _note_box(pdf, "Viewer promise", objective, fill=(255, 255, 255))

    _ensure(pdf, 46)
    pdf.ln(1)
    _label(pdf, "Contents")
    for i, name in enumerate(BOOK_SECTIONS, start=1):
        if mode == "script" and name not in ("Narration", "Scene-by-scene recording"):
            continue
        if mode == "handoff" and name not in (
            "Shot list", "Visual and sound direction", "Editing plan",
            "Potential Shorts", "Publishing description", "Fact-check status",
            "Original sources",
        ):
            continue
        _mc(pdf, f"{i:02d}   {name}", size=10, height=5.2, color=INK)

    pdf.set_auto_page_break(auto=False)
    pdf.set_y(pdf.h - 22)
    _mc(pdf, "Assembled by ClipDesk from the stored research and the exact saved "
             "treatment version. Nothing in it is invented.",
        size=8.5, height=4.6, color=FAINT)
    pdf.set_auto_page_break(auto=True, margin=20)


def _creative(pdf: ProductionBookPDF, book: dict, n: int) -> None:
    _section(pdf, n, "Creative direction", new_page=True)
    direction = book.get("creative_direction") or {}
    _label_value(pdf, "Premise", direction.get("premise"))
    _label_value(pdf, "Viewer promise", direction.get("viewer_promise"))
    _label_value(pdf, "Tone", direction.get("tone"))
    _label_value(pdf, "Opening hook", direction.get("hook"))
    _label_value(pdf, "On-screen demonstration", direction.get("visual_concept"))
    _label_value(pdf, "Unique contribution", direction.get("unique_contribution"))
    status = str(direction.get("experiment_status") or "PROPOSED_EXPERIMENT")
    _label_value(pdf, "Experiment status",
                 f"{status} — outcome pending" if direction.get("outcome_pending") else status)
    if direction.get("humor_beats"):
        _list(pdf, "Humor beats", direction.get("humor_beats"))
    if direction.get("twist_beat"):
        _note_box(pdf, "Twist", direction.get("twist_beat"), fill=(255, 255, 255))


def _titles(pdf: ProductionBookPDF, book: dict, n: int) -> None:
    _section(pdf, n, "Title and thumbnail alternatives")
    options = book.get("title_options") or []
    if not options:
        _mc(pdf, "No title directions are stored on this version.", color=MUTED)
        return
    _label(pdf, f"Alternatives · {len(options)}")
    pdf.ln(1)
    _table(pdf, ("#", "Title", "Thumbnail", "Curiosity"), [
        (str(i), _clean(o.get("title")) or "—",
         _clean(o.get("thumbnail")) or "—",
         _clean(o.get("curiosity")) or "—")
        for i, o in enumerate(options, start=1)
    ], (8, 56, 56, 54))
    for i, option in enumerate(options, start=1):
        extra = [
            ("Composition", option.get("composition")),
            ("Focal point", option.get("focal_point")),
            ("Contrast", option.get("contrast")),
            ("Short text", option.get("text")),
        ]
        present = [(label, value) for label, value in extra if _clean(value)]
        if not present:
            continue
        _ensure(pdf, 30)
        _label(pdf, f"Option {i} · {_clip(_clean(option.get('title')) or '', 40)}")
        for label, value in present:
            _label_value(pdf, label, value)


def _equipment(pdf: ProductionBookPDF, book: dict, n: int) -> None:
    _section(pdf, n, "Equipment and software", new_page=True)
    _label(pdf, "Equipment")
    pdf.ln(1)
    items = book.get("equipment") or []
    if items:
        _bullets(pdf, items)
    else:
        _mc(pdf, "No equipment is stored; use what the demonstration needs.",
            size=10, color=MUTED)
        pdf.ln(2)
    _label(pdf, "Software")
    pdf.ln(1)
    software = book.get("software") or []
    if software:
        _bullets(pdf, software)
    else:
        _mc(pdf, "No software is named in the treatment.", size=10, color=MUTED)
        pdf.ln(2)


def _preparation(pdf: ProductionBookPDF, book: dict, n: int) -> None:
    _section(pdf, n, "Preparation")
    prep = book.get("preparation") or []
    if prep:
        _list(pdf, "Before you record", prep, numbered=True)
    else:
        _mc(pdf, "No preparation is stored on this version.", color=MUTED)
        pdf.ln(2)
    _label(pdf, "Standard checks")
    pdf.ln(1)
    for item in production.SETUP_ITEMS:
        _ensure(pdf, 8)
        y = pdf.get_y()
        pdf.set_draw_color(*MUTED)
        pdf.rect(pdf.l_margin, y + 1.4, 3.4, 3.4)
        _mc(pdf, item, size=10.5, height=6, x=pdf.l_margin + 6, width=pdf.epw - 6)
    pdf.ln(2)


def _narration(pdf: ProductionBookPDF, book: dict, n: int) -> None:
    _section(pdf, n, "Narration", new_page=True)
    _mc(pdf, "Words to say, in order. Camera and edit notes are in the recording "
             "section; a spoken line is never a paragraph.",
        size=10, height=5.2, color=MUTED)
    pdf.ln(1)
    narration = book.get("narration") or {}
    hook = _clean(narration.get("hook"))
    if hook:
        _note_box(pdf, "Say — opening", hook, fill=(255, 255, 255))
    for scene in narration.get("scenes") or []:
        words = _clean(scene.get("narration"))
        if not words:
            continue
        dur = int(scene.get("duration_seconds") or 0)
        _ensure(pdf, 20)
        pdf.ln(1)
        _note_box(pdf, f"Say — scene {scene.get('number')} · {dur}s", words,
                  fill=(255, 255, 255))
    payoff = _clean(narration.get("payoff"))
    if payoff:
        _ensure(pdf, 20)
        pdf.ln(1)
        _note_box(pdf, "Say — close", payoff, bar=OK, fill=(255, 255, 255))


def _scenes(pdf: ProductionBookPDF, book: dict, n: int) -> None:
    _section(pdf, n, "Scene-by-scene recording", new_page=True)
    _mc(pdf, "What to record and put on screen. The words to say are not repeated here.",
        size=10, height=5.2, color=MUTED)
    pdf.ln(2)
    scenes = book.get("scenes") or []
    if not scenes:
        _mc(pdf, "No scene directions are stored on this version.", color=MUTED)
        return
    rows = []
    start = 0
    for scene in scenes:
        dur = int(scene.get("duration_seconds") or 0)
        span = f"{timecode(start)}–{timecode(start + dur)}" if dur else timecode(start)
        start += dur
        rows.append((
            str(scene.get("number")), span,
            _clip(_clean(scene.get("purpose")) or "—", 44),
            _clean(scene.get("show")) or "—",
            _clean(scene.get("camera")) or "—",
        ))
    _label(pdf, f"Scenes · {len(rows)}")
    pdf.ln(1)
    _table(pdf, ("#", "Time", "Purpose", "Show / action", "Camera / screen"),
           rows, (8, 24, 42, 50, 50))
    for scene in scenes:
        _ensure(pdf, 48)
        pdf.ln(2)
        _mc(pdf, f"Scene {scene.get('number')} — record", size=11.5, height=6.5, bold=True)
        _label_value(pdf, "B-roll", scene.get("broll"))
        _label_value(pdf, "Editing", scene.get("editing"))
        _label_value(pdf, "Sound / humour", scene.get("sound"))
        _label_value(pdf, "Transition to next", scene.get("transition"))
        if scene.get("depends_on_result"):
            _note_box(pdf, "Depends on the real result",
                      "This scene states an outcome the experiment has not "
                      "produced. Record the actual result before publishing.",
                      fill=(255, 255, 255), bar=WARN)


def _shots(pdf: ProductionBookPDF, book: dict, n: int) -> None:
    _section(pdf, n, "Shot list", new_page=True)
    shots = book.get("shot_list") or []
    if shots:
        _label(pdf, f"Shot list · {len(shots)}")
        pdf.ln(1)
        _table(pdf, ("#", "Shot"), [(str(i), s) for i, s in enumerate(shots, start=1)],
               (10, 164))
    else:
        _mc(pdf, "No separate shots are stored. Follow the scene directions.",
            color=MUTED)
        pdf.ln(2)


def _visual_sound(pdf: ProductionBookPDF, book: dict, n: int) -> None:
    _section(pdf, n, "Visual and sound direction")
    visual = book.get("visual_direction") or []
    if visual:
        _list(pdf, "Visual direction", visual)
    else:
        _mc(pdf, "No visual direction is stored.", color=MUTED)
        pdf.ln(2)
    sound = book.get("sound_direction") or []
    if sound:
        _list(pdf, "Sound direction", sound)
    else:
        _mc(pdf, "No sound direction is stored.", color=MUTED)
        pdf.ln(2)


def _editing(pdf: ProductionBookPDF, book: dict, n: int) -> None:
    _section(pdf, n, "Editing plan")
    plan = book.get("editing_plan") or []
    if plan:
        _list(pdf, "Cut in this order", plan, numbered=True)
    else:
        _mc(pdf, "No editing plan is stored on this version.", color=MUTED)
        pdf.ln(2)


def _humor_reveal(pdf: ProductionBookPDF, book: dict, n: int) -> None:
    _section(pdf, n, "Humor and reveal")
    direction = book.get("creative_direction") or {}
    narration = book.get("narration") or {}
    if direction.get("humor_beats"):
        _list(pdf, "Humor opportunities", direction.get("humor_beats"))
    else:
        _mc(pdf, "No humor beats are stored; keep the comic logic visible on camera.",
            color=MUTED)
        pdf.ln(2)
    reveal = (direction.get("twist_beat") or narration.get("payoff")
              or book.get("final_reveal"))
    if reveal:
        _note_box(pdf, "Final reveal / viewer payoff", reveal,
                  bar=OK, fill=(255, 255, 255))
    else:
        _mc(pdf, "No final reveal is stored on this version.", color=MUTED)
        pdf.ln(2)


def _checklist(pdf: ProductionBookPDF, book: dict, n: int) -> None:
    _section(pdf, n, "Production checklist")
    items = list(book.get("production_checklist") or [])
    if not items:
        items = [
            "Confirm spoken narration is separate from camera notes",
            "Prep demonstrations and any props before recording",
            "Capture B-roll called out in the scene list",
            "Record the reveal / payoff cleanly",
            "Mark Shorts-worthy moments while reviewing the take",
            "Fact-check unresolved claims before publish",
        ]
    _list(pdf, "Before you call it done", items, numbered=True)


def _shorts(pdf: ProductionBookPDF, book: dict, n: int) -> None:
    _section(pdf, n, "Potential Shorts")
    shorts = [s for s in book.get("shorts") or [] if isinstance(s, dict)]
    if not shorts:
        _mc(pdf, "No Short is stored on this version.", color=MUTED)
        pdf.ln(2)
        return
    _table(pdf, ("#", "Title", "Hook", "Say"), [
        (str(i), _clean(s.get("title")) or "—", _clean(s.get("hook")) or "—",
         _clean(s.get("script")) or "—")
        for i, s in enumerate(shorts, start=1)
    ], (8, 44, 56, 66))


def _publishing(pdf: ProductionBookPDF, book: dict, n: int) -> None:
    _section(pdf, n, "Publishing description")
    description = _clean(book.get("publishing_description"))
    if description:
        _note_box(pdf, "Publishing description", description,
                  fill=(255, 255, 255), bar=RULE)
    else:
        _mc(pdf, "No publishing description is stored on this version.",
            color=MUTED)
        pdf.ln(2)


def _fact_check(pdf: ProductionBookPDF, book: dict, n: int) -> None:
    _section(pdf, n, "Fact-check status", new_page=True)
    fact = book.get("fact_check") or {}
    _mc(pdf, f"Status: {fact.get('status') or 'UNKNOWN'}", size=11, height=6, bold=True,
        color=ACCENT if book.get("draft") else OK)
    pdf.ln(1)
    _label_value(pdf, "Experiment status", fact.get("experiment_status"))
    if fact.get("outcome_pending"):
        _note_box(pdf, "Outcome pending",
                  "This concept asserts a result that has not been run and "
                  "confirmed. Record the actual outcome before publishing.",
                  bar=WARN, fill=(255, 255, 255))
    depends = fact.get("depends_on_result") or []
    if depends:
        _list(pdf, "Parts that depend on the real result", depends)
    flags = fact.get("invented_result_flags") or []
    if flags:
        _ensure(pdf, 24)
        _label(pdf, "Deterministic flags")
        pdf.ln(1)
        _table(pdf, ("Scene", "Text", "Why it is flagged"), [
            (str(f.get("scene")), _clip(_clean(f.get("text")) or "—", 90),
             _clip(_clean(f.get("reason")) or "—", 56))
            for f in flags
        ], (12, 92, 70))
    for group, items, tone in (
        ("Unresolved claims", fact.get("unresolved") or [], ACCENT),
        ("Supported claims", fact.get("verified") or [], INK),
    ):
        if not items:
            continue
        _ensure(pdf, 30)
        pdf.ln(1)
        _mc(pdf, group, size=11.5, height=6.5, bold=True, color=tone)
        pdf.ln(1)
        for claim in items:
            _mc(pdf, _clean(claim.get("text")) or "—", size=10.5, height=5.8)
            reason = _clean(claim.get("reason"))
            if reason:
                _mc(pdf, f"Why: {reason}", size=9, height=5, color=MUTED)
            ids = [str(s) for s in claim.get("source_ids") or []]
            if ids:
                _mc(pdf, f"Evidence: {', '.join(ids)}", size=9, height=5, color=FAINT)
            pdf.ln(2)


def _sources(pdf: ProductionBookPDF, book: dict, n: int) -> None:
    _section(pdf, n, "Original sources", new_page=True)
    rows = book.get("sources") or []
    if not rows:
        _mc(pdf, "No sources are stored for this idea.", color=MUTED)
        pdf.ln(2)
        return
    _label(pdf, f"Original sources · {len(rows)}")
    pdf.ln(1)
    _table(pdf, ("Source", "Date", "Link"), [
        (_clip(_clean(s.get("title")) or "untitled source", 90),
         _when(s.get("published_at") or s.get("retrieved_at")),
         _clip(s.get("url"), 80) or "—")
        for s in rows
    ], (78, 24, 72))


def render_book(book: dict, mode: str = "book") -> bytes:
    """Render the book to PDF bytes. Raises if the Urdu font is unavailable."""
    from . import pdf as pdf_store

    if pdf_store.FONT_PATH is None:
        raise RuntimeError("the Urdu-capable font is not installed")
    pdf = ProductionBookPDF(
        book["title"], book.get("version"),
        treatment_id=book.get("treatment_id"), draft=book.get("draft", True),
    )
    _setup(pdf)
    _cover(pdf, book, mode)
    pdf.add_page()
    if mode == "script":
        _narration(pdf, book, 1)
        _scenes(pdf, book, 2)
    elif mode == "handoff":
        _shots(pdf, book, 1)
        _visual_sound(pdf, book, 2)
        _editing(pdf, book, 3)
        _shorts(pdf, book, 4)
        _publishing(pdf, book, 5)
        _fact_check(pdf, book, 6)
        _sources(pdf, book, 7)
    else:
        _creative(pdf, book, 1)
        _titles(pdf, book, 2)
        _equipment(pdf, book, 3)
        _preparation(pdf, book, 4)
        _narration(pdf, book, 5)
        _scenes(pdf, book, 6)
        _shots(pdf, book, 7)
        _visual_sound(pdf, book, 8)
        _editing(pdf, book, 9)
        _humor_reveal(pdf, book, 10)
        _shorts(pdf, book, 11)
        _checklist(pdf, book, 12)
        _publishing(pdf, book, 13)
        _fact_check(pdf, book, 14)
        _sources(pdf, book, 15)
    return bytes(pdf.output())


# ------------------------------------------------------------------- API

def _book_for(request: Request, idea_id: str,
              version: int | None = None) -> tuple[dict, dict, dict]:
    user, idea = ideas.load_for_viewer(request, idea_id)
    row = storytelling.treatment_version(idea_id, version)
    channel, creator, records = ideas._production_context(user, idea)
    book = build_book(idea, row, channel=channel, creator=creator, records=records)
    return book, idea, user


def _slug(text: str) -> str:
    return "".join(c if c.isalnum() else "-" for c in (text or "")
                   ).strip("-")[:60]


def _response(data: bytes, idea: dict, version: int | None, kind: str) -> Response:
    slug = _slug(idea.get("title")) or kind
    return Response(
        content=data,
        media_type="application/pdf",
        headers={
            "Content-Disposition": f'attachment; filename="{slug}-v{version or 0}.pdf"',
            "X-Clipdesk-Treatment-Version": str(version or 0),
        },
    )


@router.get("/production/book/{idea_id}")
def production_book(idea_id: str, request: Request, version: int | None = None):
    """The complete production book for the saved treatment version."""
    book, idea, user = _book_for(request, idea_id, version)
    try:
        data = render_book(book, "book")
    except RuntimeError as exc:
        raise HTTPException(503, str(exc))
    audit(user["id"], "production.book", "video_idea", idea_id,
          {"version": book.get("version"), "draft": book.get("draft")})
    return _response(data, idea, book.get("version"), "book")


@router.get("/production/book/{idea_id}/script")
def production_script(idea_id: str, request: Request):
    """The recording script: the spoken lines and the scene instructions."""
    book, idea, _user = _book_for(request, idea_id)
    try:
        data = render_book(book, "script")
    except RuntimeError as exc:
        raise HTTPException(503, str(exc))
    return _response(data, idea, book.get("version"), "script")


@router.get("/production/book/{idea_id}/handoff")
def production_handoff(idea_id: str, request: Request):
    """The editing handoff: shots, visual and sound, edit plan, Shorts, status."""
    book, idea, _user = _book_for(request, idea_id)
    try:
        data = render_book(book, "handoff")
    except RuntimeError as exc:
        raise HTTPException(503, str(exc))
    return _response(data, idea, book.get("version"), "handoff")
