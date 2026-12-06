"""Production dossier PDF.

Rendered locally with an embedded font (Noto Naskh Arabic, which also carries
Latin). Every run of text goes through HarfBuzz (fpdf2 `set_text_shaping`), so
Arabic-script Urdu is joined and shaped, and fpdf2's Unicode bidi pass orders
mixed English + Urdu correctly. A paragraph whose first strong character is
Arabic-script is set right-aligned (a right-to-left paragraph); everything else
is left-aligned.

The PDF is bound to the exact script version and carries a DRAFT banner while
any claim is unresolved, so a draft can never masquerade as an approved script.
Rendering never calls a model: it prints the dossier it was given.

Layout: a cover page (title, status, key facts, contents), then the creative
brief, why this video (with a source table), the spoken script on its own,
scene-by-scene recording directions on their own, the shot list and preparation,
titles and publishing, fact checking, then editing and delivery. Spoken words
and recording instructions are never set in the same block. Major sections
start on a new page and a heading is never left alone at the bottom of a page.
"""
from __future__ import annotations

import contextlib
import datetime
import pathlib
import re
import unicodedata

from fpdf import FPDF
from fpdf.enums import (MethodReturnValue, TableBordersLayout, TableCellFillMode,
                        TextMode, XPos, YPos)
from fpdf.fonts import FontFace

_FONT_CANDIDATES = (
    pathlib.Path(__file__).resolve().parent / "NotoNaskhArabic-Regular.ttf",
    pathlib.Path(__file__).resolve().parents[2] / "worker/clip/fonts/NotoNaskhArabic-Regular.ttf",
)
FONT_PATH = next((p for p in _FONT_CANDIDATES if p.exists()), None)

INK = (28, 28, 28)
MUTED = (110, 110, 110)
FAINT = (150, 146, 140)
ACCENT = (176, 78, 58)      # burnt coral
PAPER = (253, 251, 247)     # warm cream
TINT = (246, 241, 233)      # note boxes
RULE = (226, 221, 213)
OK = (46, 125, 80)
WARN = (176, 120, 30)

_STATUS_TONE = {
    "SUPPORTED": OK,
    "PARTIALLY_SUPPORTED": WARN,
    "UNSUPPORTED": ACCENT,
    "DISPUTED": ACCENT,
}
_STATUS_LABEL = {
    "SUPPORTED": "Supported",
    "PARTIALLY_SUPPORTED": "Partly supported",
    "UNSUPPORTED": "Unsupported",
    "DISPUTED": "Disputed",
}

# The complete production book (kind="book"), in page order.
SECTIONS = (
    "Creative direction",
    "Why this video",
    "Titles and thumbnails",
    "Equipment and preparation",
    "Spoken script",
    "Scene-by-scene recording",
    "Shot list, visual and sound",
    "Editing plan",
    "Potential Shorts",
    "Publishing",
    "Fact checking",
    "Original sources",
)
KINDS = {
    "book": "Production book",
    "recording": "Recording script",
    "editing": "Editing handoff",
}


# ------------------------------------------------------------ text helpers

def _strong(text: str | None) -> tuple[str | None, int, int]:
    """(first strong direction, RTL strong count, LTR strong count)."""
    first, rtl, ltr = None, 0, 0
    for ch in text or "":
        kind = unicodedata.bidirectional(ch)
        if kind in ("R", "AL"):
            rtl += 1
            first = first or "R"
        elif kind == "L":
            ltr += 1
            first = first or "L"
    return first, rtl, ltr


def is_rtl(text: str | None) -> bool:
    """True for a right-to-left (Urdu/Arabic) paragraph: its first strong
    character is RTL, or — for an Urdu sentence that opens with an English
    term such as "AI کو ایک جملہ ملا" — most of its letters are RTL."""
    first, rtl, ltr = _strong(text)
    return first == "R" or rtl > ltr


def bidi_text(text: str) -> str:
    """Text whose bidi base direction matches `is_rtl`.

    The Unicode bidi pass takes a paragraph's direction from its first strong
    character, so a mostly-Urdu line that opens with "AI" would be laid out
    left-to-right with its words in the wrong order. A leading RIGHT-TO-LEFT
    MARK (invisible) fixes the base direction without changing the words.
    """
    first, _rtl, _ltr = _strong(text)
    if first == "L" and is_rtl(text):
        return "‏" + text
    return text


# Naskh letterforms sit small next to Latin at the same point size; an
# Urdu paragraph is set a little larger so both read at the same weight.
URDU_SCALE = 1.14


def _script_scale(text: str | None) -> float:
    return URDU_SCALE if is_rtl(text) and has_arabic_script(text) else 1.0


def has_arabic_script(text: str | None) -> bool:
    return bool(re.search(r"[؀-ۿݐ-ݿࢠ-ࣿﭐ-﷿ﹰ-﻿]",
                          text or ""))


def _clean(text) -> str:
    """Text safe to set: strings only, no control characters, trimmed."""
    if text is None:
        return ""
    if not isinstance(text, str):
        text = str(text)
    text = "".join(ch for ch in text if ch in "\n\t" or unicodedata.category(ch)[0] != "C"
                   or ch in "‌‍‎‏")
    return text.strip()


def _clip(text: str, n: int) -> str:
    text = _clean(text)
    return text if len(text) <= n else text[: n - 1].rstrip() + "…"


def timecode(seconds: int | float | None) -> str:
    s = max(0, int(seconds or 0))
    h, rem = divmod(s, 3600)
    m, sec = divmod(rem, 60)
    return f"{h}:{m:02d}:{sec:02d}" if h else f"{m}:{sec:02d}"


def _norm(text: str | None) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[^\w\s]", " ", (text or "").lower())).strip()


def spoken_lines(dossier: dict) -> list[dict]:
    """Lines to say. Recording notes are not copied onto them.

    A dossier that already split the script uses that split. An older dossier
    that only has beats is split here, so export still separates the two.
    """
    spoken = dossier.get("spoken_script")
    if isinstance(spoken, dict) and "lines" in spoken:
        return [ln for ln in spoken.get("lines") or [] if isinstance(ln, dict)]
    beats = (dossier.get("recording_script") or {}).get("beats") or []
    return [
        {"beat": b.get("beat"), "narration": b.get("narration"),
         "duration_seconds": b.get("duration_seconds")}
        for b in beats if isinstance(b, dict)
    ]


def direction_scenes(dossier: dict) -> list[dict]:
    """What to record. Spoken narration is not copied onto the scenes."""
    directions = dossier.get("recording_directions")
    if isinstance(directions, dict) and "scenes" in directions:
        return [s for s in directions.get("scenes") or [] if isinstance(s, dict)]
    beats = (dossier.get("recording_script") or {}).get("beats") or []
    return [
        {
            "beat": b.get("beat"),
            "visual": b.get("visual"),
            "duration_seconds": b.get("duration_seconds"),
            "on_screen": b.get("on_screen") or b.get("on_screen_text") or "",
        }
        for b in beats if isinstance(b, dict)
    ]


def match_shot_to_beat(shot: str, beats: list[dict]) -> int | None:
    """Index of the beat whose visual note is this shot, or None.

    Only an exact or containing match counts: a shot the script did not tie to
    a beat is shown as "any", never guessed into a scene.
    """
    s = _norm(shot)
    if not s:
        return None
    for i, beat in enumerate(beats):
        v = _norm(beat.get("visual"))
        if v and (v == s or (len(s) >= 12 and (s in v or v in s))):
            return i
    return None


# -------------------------------------------------------------- the document

class DossierPDF(FPDF):
    def __init__(self, title: str, version: int | None, kind_label: str = "Production book"):
        super().__init__(format="A4", unit="mm")
        self.clipdesk_title = _clean(title) or "Production dossier"
        self.clipdesk_version = version
        self.clipdesk_kind = kind_label
        self.set_margins(18, 16, 18)
        self.set_auto_page_break(auto=True, margin=20)
        self.set_text_shaping(True)
        self.alias_nb_pages()

    def header(self):
        if self.page_no() == 1:
            return
        self.set_font("noto", size=8)
        self.set_text_color(*MUTED)
        y = 8
        self.set_xy(self.l_margin, y)
        self.cell(60, 6, f"ClipDesk · {self.clipdesk_kind}", align="L")
        title = _clip(self.clipdesk_title, 70)
        self.set_xy(self.l_margin + 60, y)
        self.cell(self.epw - 60, 6, f"{title}  ·  v{self.clipdesk_version}", align="R")
        self.set_draw_color(*RULE)
        self.set_line_width(0.2)
        self.line(self.l_margin, y + 7, self.w - self.r_margin, y + 7)
        self.set_xy(self.l_margin, y + 10)

    def footer(self):
        if self.page_no() == 1:
            return
        self.set_y(-13)
        self.set_font("noto", size=8)
        self.set_text_color(*MUTED)
        self.cell(0, 6, f"Page {self.page_no()} of {{nb}}", align="C",
                  new_x=XPos.LMARGIN, new_y=YPos.NEXT)


def _setup(pdf: DossierPDF) -> None:
    pdf.add_font("noto", "", str(FONT_PATH))
    # Only a regular cut ships; "B" is registered so table headings work, and
    # visible weight comes from `_bold` (fill + thin stroke).
    pdf.add_font("noto", "B", str(FONT_PATH))


@contextlib.contextmanager
def _bold(pdf: FPDF, color=INK, size: float = 10.5):
    """Faux bold: fill + a hairline stroke in the text colour.

    Wrapped in a PDF graphics-state context (q/Q): fpdf2 writes the text
    render mode into the content stream without resetting it, so setting
    `text_mode` directly would leave every later line stroked.
    """
    with pdf.local_context(text_mode=TextMode.FILL_STROKE,
                           line_width=max(0.12, size * 0.017),
                           draw_color=color):
        yield


def _space_left(pdf: FPDF) -> float:
    return pdf.h - pdf.b_margin - pdf.get_y()


def _ensure(pdf: FPDF, needed: float) -> None:
    """Start a new page when fewer than `needed` mm remain (keeps a heading
    with the first lines that follow it)."""
    if _space_left(pdf) < needed:
        pdf.add_page()


def _mc(pdf: FPDF, text, size: float = 10.5, height: float = 5.6,
        bold: bool = False, color=INK, align: str | None = None,
        width: float = 0, x: float | None = None) -> None:
    """Multi-line text. Each paragraph gets its own direction: an Urdu line is
    right-aligned, an English line left-aligned, even inside one value."""
    text = _clean(text)
    if not text:
        return
    for para in text.split("\n"):
        para = para.strip()
        if not para:
            pdf.ln(height * 0.5)
            continue
        scale = _script_scale(para)
        pdf.set_font("noto", size=size * scale)
        pdf.set_text_color(*color)
        pdf.set_x(pdf.l_margin if x is None else x)
        chosen = align or ("R" if is_rtl(para) else "L")
        ctx = _bold(pdf, color, size) if bold else contextlib.nullcontext()
        with ctx:
            pdf.multi_cell(width, height * scale, bidi_text(para), align=chosen,
                           new_x=XPos.LMARGIN, new_y=YPos.NEXT)


def _height(pdf: FPDF, text, width: float, size: float, height: float) -> float:
    text = _clean(text)
    if not text:
        return 0.0
    scale = _script_scale(text)
    pdf.set_font("noto", size=size * scale)
    return float(pdf.multi_cell(width, height * scale, bidi_text(text), dry_run=True,
                                output=MethodReturnValue.HEIGHT))


def _section(pdf: FPDF, number: int, title: str, *, new_page: bool = False) -> None:
    if new_page and pdf.get_y() > pdf.t_margin + 14:
        pdf.add_page()
    else:
        _ensure(pdf, 40)
        pdf.ln(4)
    _mc(pdf, f"{number:02d}", size=9, height=5, color=ACCENT)
    _mc(pdf, title, size=16, height=8, bold=True)
    pdf.set_draw_color(*ACCENT)
    pdf.set_line_width(0.6)
    y = pdf.get_y() + 1
    pdf.line(pdf.l_margin, y, pdf.l_margin + 18, y)
    pdf.set_line_width(0.2)
    pdf.ln(4)


def _label(pdf: FPDF, text: str, *, rtl: bool = False) -> None:
    _mc(pdf, text.upper(), size=7.5, height=4.6, color=FAINT, align="R" if rtl else "L")


def _label_value(pdf: FPDF, label: str, value) -> None:
    value = _clean(value)
    _ensure(pdf, 16)
    # The label sits on the same side as the value it names.
    _label(pdf, label, rtl=is_rtl(value))
    _mc(pdf, value or "—", size=10.5, height=5.8, color=INK if value else FAINT)
    pdf.ln(2)


def _bullets(pdf: FPDF, items, size: float = 10.5, numbered: bool = False) -> None:
    n = 0
    for item in items or []:
        item = _clean(item)
        if not item:
            continue
        n += 1
        marker = f"{n}." if numbered else "•"
        _ensure(pdf, 8)
        y = pdf.get_y()
        rtl = is_rtl(item)
        pdf.set_font("noto", size=size)
        pdf.set_text_color(*ACCENT)
        if rtl:
            pdf.set_xy(pdf.w - pdf.r_margin - 5, y)
            pdf.cell(5, 5.8, marker, align="R")
            pdf.set_xy(pdf.l_margin, y)
            _mc(pdf, item, size=size, height=5.8, width=pdf.epw - 6.5, align="R")
        else:
            pdf.set_xy(pdf.l_margin, y)
            pdf.cell(6, 5.8, marker)
            _mc(pdf, item, size=size, height=5.8, x=pdf.l_margin + 7, width=pdf.epw - 7)
        pdf.ln(0.8)
    if n:
        pdf.ln(1.5)


def _note_box(pdf: FPDF, label: str, text, *, fill=TINT, bar=ACCENT) -> None:
    """A tinted box with a coloured left bar: visual notes, hooks, warnings."""
    text = _clean(text)
    if not text:
        return
    inner = pdf.epw - 10
    h = 4.6 + _height(pdf, text, inner, 10, 5.4) + 4
    _ensure(pdf, min(h, 60) + 2)
    x, y = pdf.l_margin, pdf.get_y()
    if h > _space_left(pdf):
        # Longer than what is left on the page: draw it unboxed rather than
        # a rectangle that runs off the page.
        _label(pdf, label)
        _mc(pdf, text, size=10, height=5.4, color=MUTED)
        pdf.ln(2)
        return
    rtl = is_rtl(text)
    pdf.set_fill_color(*fill)
    pdf.rect(x, y, pdf.epw, h, style="F")
    pdf.set_fill_color(*bar)
    pdf.rect(x + pdf.epw - 1.2 if rtl else x, y, 1.2, h, style="F")
    pdf.set_xy(x + 5, y + 2)
    _mc(pdf, label.upper(), size=7.5, height=4.6, color=FAINT, x=x + 5, width=inner,
        align="R" if rtl else "L")
    _mc(pdf, text, size=10, height=5.4, color=INK, x=x + 5, width=inner)
    pdf.set_y(y + h + 2.5)


def _chip(pdf: FPDF, text: str, color, *, x: float | None = None) -> float:
    """A small filled status label; returns its width."""
    pdf.set_font("noto", size=7.5)
    w = pdf.get_string_width(text) + 5
    x = pdf.l_margin if x is None else x
    y = pdf.get_y()
    pdf.set_fill_color(*color)
    pdf.rect(x, y + 0.6, w, 5, style="F")
    pdf.set_text_color(255, 255, 255)
    pdf.set_xy(x, y + 0.6)
    pdf.cell(w, 5, text, align="C")
    pdf.set_xy(pdf.l_margin, y)
    return w


# --------------------------------------------------------------- cover page

def _cover(pdf: DossierPDF, dossier: dict, draft: bool, beats: list[dict],
           claims: list[dict]) -> None:
    brief = dossier.get("executive_brief") or {}
    pdf.add_page()
    pdf.set_fill_color(*PAPER)
    pdf.rect(0, 0, pdf.w, pdf.h, style="F")
    pdf.set_fill_color(*ACCENT)
    pdf.rect(0, 0, 6, pdf.h, style="F")

    pdf.set_y(30)
    _mc(pdf, f"CLIPDESK  ·  {pdf.clipdesk_kind.upper()}", size=9, height=5, color=ACCENT,
        align="L")
    pdf.ln(5)
    title = brief.get("title") or "Untitled opportunity"
    _mc(pdf, title, size=24, height=11, bold=True)
    pdf.ln(2)
    who = []
    if brief.get("channel"):
        who.append(f"For {brief['channel']}")
    if brief.get("audience"):
        who.append(str(brief["audience"]))
    if who:
        _mc(pdf, "  ·  ".join(who), size=11, height=6, color=MUTED)
    pdf.ln(5)

    version = dossier.get("script_version")
    if draft:
        _chip(pdf, "  DRAFT — NEEDS FACT CHECK  ", ACCENT)
    else:
        _chip(pdf, f"  APPROVED SCRIPT · v{version}  ", OK)
    pdf.ln(9)
    if draft:
        _mc(pdf, "This document contains unresolved factual claims or the script is "
                 "not approved against the stored evidence. It is not an approved "
                 "script.", size=9.5, height=5, color=MUTED, align="L")
        pdf.ln(3)

    # Key facts, two columns.
    runtime = sum(int(b.get("duration_seconds") or 0) for b in beats)
    facts = [
        ("Format", brief.get("format") or "—"),
        ("Target length", f"{brief['target_duration']} min" if brief.get("target_duration") else "—"),
        ("Script version", f"v{version}" if version is not None else "—"),
        ("Readiness", (dossier.get("readiness") or "—").replace("_", " ")),
        ("Production effort", brief.get("production_effort") or "—"),
        ("Generated", datetime.date.today().isoformat()),
    ]
    col = (pdf.epw - 8) / 2
    top = pdf.get_y()
    for i, (label, value) in enumerate(facts):
        cx = pdf.l_margin + (i % 2) * (col + 8)
        cy = top + (i // 2) * 13
        pdf.set_xy(cx, cy)
        _mc(pdf, label.upper(), size=7.5, height=4.4, color=FAINT, x=cx, width=col, align="L")
        pdf.set_x(cx)
        _mc(pdf, str(value), size=11, height=6, x=cx, width=col)
    pdf.set_y(top + 3 * 13 + 3)

    # At a glance.
    supported = sum(1 for c in claims if c.get("status") in ("SUPPORTED", "PARTIALLY_SUPPORTED"))
    stats = [
        (str(len(beats)), "scenes"),
        (timecode(runtime) if runtime else "—", "planned runtime"),
        (str(len(dossier.get("shot_list") or [])), "shots"),
        (f"{supported}/{len(claims)}" if claims else "0", "claims supported"),
    ]
    w = (pdf.epw - 3 * 4) / 4
    y = pdf.get_y()
    for i, (value, label) in enumerate(stats):
        x = pdf.l_margin + i * (w + 4)
        pdf.set_fill_color(255, 255, 255)
        pdf.set_draw_color(*RULE)
        pdf.rect(x, y, w, 20, style="DF")
        pdf.set_xy(x, y + 3)
        pdf.set_font("noto", size=16)
        pdf.set_text_color(*INK)
        with _bold(pdf, INK, 16):
            pdf.cell(w, 8, value, align="C")
        pdf.set_xy(x, y + 12)
        pdf.set_font("noto", size=8)
        pdf.set_text_color(*MUTED)
        pdf.cell(w, 5, label, align="C")
    pdf.set_y(y + 26)

    objective = brief.get("objective")
    if objective:
        _note_box(pdf, "Objective", objective, fill=(255, 255, 255))

    # Contents. One line names the four jobs; the list is the page order.
    _ensure(pdf, 52)
    pdf.ln(1)
    _mc(pdf, "Prepare  ·  Say  ·  Record  ·  Edit", size=11, height=6, bold=True, align="L")
    pdf.ln(1)
    _label(pdf, "Contents")
    for i, name in enumerate(SECTIONS, start=1):
        _mc(pdf, f"{i:02d}   {name}", size=10.5, height=5.5, color=INK, align="L")

    pdf.set_auto_page_break(auto=False)
    pdf.set_y(pdf.h - 24)
    _mc(pdf, "Assembled by ClipDesk from the stored research, script version and "
             "claim validation for this idea. Nothing in it is invented.",
        size=8.5, height=4.6, color=FAINT, align="L")
    pdf.set_auto_page_break(auto=True, margin=20)


# ------------------------------------------------------------------ render

def _claims_for(dossier: dict, claims: list[dict] | None) -> list[dict]:
    if claims is not None:
        return [c for c in claims if isinstance(c, dict) and c.get("text")]
    fact = dossier.get("fact_checking") or {}
    return list(fact.get("verified_claims") or []) + list(fact.get("unresolved_claims") or [])


def _evidence_index(records: list[dict] | None) -> dict[str, dict]:
    """e-id → record, in the same order the claim validator labels them."""
    return {f"e{i + 1}": r for i, r in enumerate(records or [])}


def _is_draft(dossier: dict) -> bool:
    fact = dossier.get("fact_checking") or {}
    return (
        bool(fact.get("unresolved_claims"))
        or not dossier.get("approval_current")
        or bool(fact.get("outcome_pending"))
    )


_STOPS = re.compile(r"(?<=[.!?؟۔])\s+")


def scenes_of(dossier: dict) -> list[dict]:
    """The saved scenes the dossier carries (contract #5, or beats as scenes).

    An older dossier without ``scenes`` is read from its beats, so every
    export kind works on every stored version.
    """
    scenes = [s for s in dossier.get("scenes") or [] if isinstance(s, dict)]
    if scenes:
        return scenes
    directions = direction_scenes(dossier)
    out, start = [], 0
    for i, line in enumerate(spoken_lines(dossier), start=1):
        direction = directions[i - 1] if i <= len(directions) else {}
        dur = int(line.get("duration_seconds") or 0)
        say = [p.strip() for p in _STOPS.split(_clean(line.get("narration"))) if p.strip()]
        out.append({"n": i, "purpose": _clean(line.get("beat")) or f"Scene {i}",
                    "duration_s": dur, "start_s": start, "say": say,
                    "show": _clean(direction.get("visual")), "action": "", "camera": "",
                    "broll": [], "edit": "", "sound_cue": "", "humor_cue": "",
                    "transition": "", "on_screen": _clean(direction.get("on_screen")),
                    "depends_on_real_result": False, "result_placeholder": "", "shots": []})
        start += dur
    return out


def render(dossier: dict, *, records: list[dict] | None = None,
           claims: list[dict] | None = None, kind: str = "book") -> bytes:
    """Render a saved dossier to PDF bytes. Raises if the font is unavailable.

    ``kind``: ``book`` (the complete production book), ``recording`` (what to
    say and record, scene by scene) or ``editing`` (the editor's hand-off).
    ``records`` (the topic's evidence, newest first) lets each claim show the
    title and link of the evidence it cites; ``claims`` (the idea's claims)
    adds the cited ids of unresolved claims. Both are optional.

    Rendering prints what it is given. It never calls a model.
    """
    if FONT_PATH is None:
        raise RuntimeError("the Urdu-capable font is not installed")
    if kind not in KINDS:
        raise ValueError(f"unknown PDF kind {kind!r}")
    brief = dossier.get("executive_brief") or {}
    fact = dossier.get("fact_checking") or {}
    draft = _is_draft(dossier)
    all_claims = _claims_for(dossier, claims)
    scenes = scenes_of(dossier)

    pdf = DossierPDF(brief.get("title") or "Production dossier",
                     dossier.get("script_version"), KINDS[kind])
    pdf.set_title(_clean(brief.get("title")) or KINDS[kind])
    pdf.set_creator("ClipDesk")
    pdf.set_subject(f"{KINDS[kind]} · script v{dossier.get('script_version')}")
    _setup(pdf)
    if kind == "recording":
        _recording_doc(pdf, dossier, scenes, draft)
    elif kind == "editing":
        _editing_doc(pdf, dossier, scenes, draft, all_claims)
    else:
        _cover(pdf, dossier, draft,
               [{"duration_seconds": s.get("duration_s")} for s in scenes], all_claims)
        pdf.add_page()
        _creative(pdf, dossier)
        _why(pdf, dossier)
        _titles(pdf, dossier)
        _equipment(pdf, dossier)
        _spoken(pdf, dossier, scenes)
        _scene_cards(pdf, dossier, scenes)
        _visual_sound(pdf, dossier, scenes)
        _edit_plan(pdf, dossier, scenes)
        _shorts_section(pdf, dossier)
        _publishing(pdf, dossier, scenes)
        _fact_check(pdf, fact, all_claims, _evidence_index(records))
        _sources(pdf, dossier)
    return bytes(pdf.output())


def _source_line(title, url) -> str:
    import html as _html

    title = _html.unescape(_clean(title))
    url = _clean(url)
    if not title or title == url:
        return url or "untitled source"
    return f"{_clip(title, 120)} — {url}" if url else _clip(title, 120)


def _list(pdf: FPDF, label: str, items, *, size: float = 10.5, numbered: bool = False) -> None:
    """A labelled list; the label never sits alone at the bottom of a page."""
    items = [i for i in (_clean(x) for x in items or []) if i]
    if not items:
        return
    _ensure(pdf, 22)
    _label(pdf, label, rtl=is_rtl(items[0]))
    _bullets(pdf, items, size=size, numbered=numbered)


def _when(value) -> str:
    text = _clean(value)
    if len(text) >= 10 and text[4:5] == "-" and text[7:8] == "-":
        return text[:10]
    return _clip(text, 18) if text else "—"


def _why(pdf: DossierPDF, dossier: dict) -> None:
    _section(pdf, 2, SECTIONS[1])
    why = dossier.get("why_this_video") or {}
    brief = dossier.get("executive_brief") or {}
    _label_value(pdf, "Audience problem", why.get("audience_problem"))
    # The brief already prints the premise as the click reason when it was stored.
    if not _clean(brief.get("why_click")):
        _label_value(pdf, "Premise", why.get("premise"))
    _label_value(pdf, "Why now", why.get("why_now"))
    _label_value(pdf, "Original contribution", why.get("differentiation"))
    editorial = why.get("editorial") or {}

    def num(key):
        value = editorial.get(key)
        return "—" if value is None else value

    verdict = editorial.get("verdict")
    if any(editorial.get(k) is not None for k in ("score", "coverage", "uncertainty", "verdict")):
        _label_value(pdf, "Editorial evidence",
                     f"score {num('score')} · coverage {num('coverage')} · "
                     f"uncertainty {num('uncertainty')}"
                     + (f" · {verdict}" if verdict else ""))
    evidence = [e for e in why.get("evidence") or [] if isinstance(e, dict)]
    if evidence:
        _label(pdf, f"Research summary · {len(evidence)} source"
                    f"{'s' if len(evidence) != 1 else ''}")
        pdf.ln(1)
        _table(pdf, ("Source", "Date", "Link"), [
            (_clip(_clean(e.get("title")) or "untitled source", 90),
             _when(e.get("published_at") or e.get("retrieved_at")),
             _clip(e.get("url"), 80) or "—")
            for e in evidence
        ], (78, 24, 72))
    else:
        _mc(pdf, "No sources are stored for this version.", size=10.5, height=5.6,
            color=MUTED, align="L")
        pdf.ln(2)


def _title_rows(packaging: dict) -> list[tuple]:
    """Primary title first, then saved alternatives.

    A thumbnail is shown on a row only when that title saved one. A single
    concept string belongs to the primary title and is not copied onto the
    alternatives.
    """
    thumbs = [t for t in packaging.get("thumbnails") or [] if isinstance(t, dict)]
    primary = _clean(packaging.get("title"))
    alts = [_clean(t) for t in packaging.get("alternative_titles") or []]
    titles: list[str] = []
    for title in [primary, *alts]:
        if title and title not in titles:
            titles.append(title)
    by_title: dict[str, str] = {}
    for thumb in thumbs:
        name = _clean(thumb.get("title"))
        concept = _clean(thumb.get("concept"))
        if name and concept and name not in by_title:
            by_title[name] = concept
    single = _clean(packaging.get("thumbnail_concept"))
    if not single and len(thumbs) == 1:
        single = _clean(thumbs[0].get("concept"))
    rows = []
    for n, title in enumerate(titles, start=1):
        if title in by_title:
            shown = by_title[title]
        elif n == 1 and single:
            shown = single
        else:
            shown = "—"
        rows.append((str(n), title, shown))
    return rows


def _fact_check(pdf: DossierPDF, fact: dict, all_claims: list[dict],
                evidence: dict[str, dict]) -> None:
    _section(pdf, SECTIONS.index("Fact checking") + 1, "Fact checking", new_page=False)
    unresolved = [c for c in all_claims if c.get("status") in ("UNSUPPORTED", "DISPUTED")]
    supported = [c for c in all_claims if c.get("status") in ("SUPPORTED", "PARTIALLY_SUPPORTED")]
    other = [c for c in all_claims if c not in unresolved and c not in supported]
    _mc(pdf, f"{len(supported)} supported · {len(unresolved)} unresolved"
             + (f" · {len(other)} not yet validated" if other else ""),
        size=10.5, height=6, color=MUTED, align="L")
    pdf.ln(1)
    if fact.get("note"):
        _note_box(pdf, "Status", fact.get("note"),
                  bar=ACCENT if (unresolved or fact.get("outcome_pending")) else OK)
    if not all_claims:
        _mc(pdf, "This script makes no factual claims that need checking.", color=MUTED)
    for group, items, tone in (
        ("Unresolved — creator verification required", unresolved, ACCENT),
        ("Supported by stored evidence", supported, INK),
        ("Not yet validated", other, INK),
    ):
        if not items:
            continue
        _ensure(pdf, 30)
        pdf.ln(1)
        _mc(pdf, group, size=11.5, height=6.5, bold=True, color=tone, align="L")
        pdf.ln(1)
        for claim in items:
            _claim(pdf, claim, evidence)


def _claim(pdf: DossierPDF, claim: dict, evidence: dict[str, dict]) -> None:
    text = _clean(claim.get("text"))
    status = str(claim.get("status") or "UNVALIDATED")
    needed = _height(pdf, text, pdf.epw, 10.5, 5.8) + 14
    _ensure(pdf, min(needed, 50))
    _chip(pdf, _STATUS_LABEL.get(status, status.replace("_", " ").title()),
          _STATUS_TONE.get(status, MUTED))
    pdf.ln(7)
    _mc(pdf, text, size=10.5, height=5.8)
    reason = _clean(claim.get("reason"))
    if reason and status != "SUPPORTED":
        _mc(pdf, f"Why: {reason}", size=9, height=5, color=MUTED, align="L")
    ids = [str(s) for s in claim.get("source_ids") or []]
    if ids:
        lines = []
        for sid in ids:
            rec = evidence.get(sid)
            if rec:
                lines.append(f"{sid} — {_source_line(rec.get('title'), rec.get('source_url'))}")
            elif evidence:
                lines.append(f"{sid} — not in the stored evidence for this topic")
            else:
                lines.append(sid)
        _list(pdf, "Evidence cited", lines, size=8.5)
    elif not reason:
        _mc(pdf, "No evidence cited.", size=9, height=5, color=FAINT, align="L")
    pdf.set_draw_color(*RULE)
    pdf.line(pdf.l_margin, pdf.get_y() + 1, pdf.w - pdf.r_margin, pdf.get_y() + 1)
    pdf.ln(4)


def _table(pdf: DossierPDF, headings: tuple, rows: list[tuple], widths: tuple) -> None:
    """A ruled table; Urdu cells are right-aligned and shaped like body text."""
    pdf.set_font("noto", size=9.5)
    pdf.set_text_color(*INK)
    pdf.set_draw_color(*RULE)
    pdf.set_line_width(0.2)
    pdf.set_fill_color(255, 255, 255)
    heading_style = FontFace(color=MUTED, fill_color=TINT, size_pt=8.5)
    with pdf.table(
        col_widths=widths, width=pdf.epw, text_align="LEFT", line_height=5.4,
        headings_style=heading_style, borders_layout=TableBordersLayout.HORIZONTAL_LINES,
        padding=(1.6, 2, 1.6, 2), repeat_headings=1,
        cell_fill_mode=TableCellFillMode.NONE,
    ) as table:
        head = table.row()
        for h in headings:
            head.cell(h)
        for row in rows:
            r = table.row()
            for value in row:
                value = _clean(value)
                if _script_scale(value) != 1.0:
                    r.cell(bidi_text(value), align="RIGHT",
                           style=FontFace(size_pt=9.5 * URDU_SCALE))
                else:
                    r.cell(bidi_text(value), align="RIGHT" if is_rtl(value) else "LEFT")
    pdf.ln(4)


# ======================================================= round4/I: book sections

def _sec(pdf: DossierPDF, name: str, *, new_page: bool | str = False) -> None:
    """A numbered book section. ``new_page="auto"`` starts a fresh page only
    when less than about half a page is left."""
    if new_page == "auto":
        new_page = _space_left(pdf) < 150
    _section(pdf, SECTIONS.index(name) + 1, name, new_page=new_page)


def _span(scene: dict) -> str:
    start = int(scene.get("start_s") or 0)
    dur = int(scene.get("duration_s") or 0)
    return f"{timecode(start)}–{timecode(start + dur)}" if dur else timecode(start)


def _checklist(pdf: DossierPDF, label: str, items, *, note: str | None = None) -> None:
    """A labelled list of empty tick boxes to fill in by hand."""
    items = list(dict.fromkeys(i for i in (_clean(x) for x in items or []) if i))
    if not items:
        return
    # A short list stays on one page with its label.
    total = 6 + sum(_height(pdf, i, pdf.epw - 8, 10.5, 5.8) + 0.6 for i in items)
    _ensure(pdf, min(total, 70))
    _label(pdf, label, rtl=is_rtl(items[0]))
    if note:
        _mc(pdf, note, size=8.5, height=4.6, color=FAINT, align="L")
    for item in items:
        h = _height(pdf, item, pdf.epw - 8, 10.5, 5.8)
        _ensure(pdf, h + 2)
        y = pdf.get_y()
        rtl = is_rtl(item)
        pdf.set_draw_color(*MUTED)
        pdf.set_line_width(0.25)
        box_x = pdf.w - pdf.r_margin - 3.6 if rtl else pdf.l_margin
        pdf.rect(box_x, y + 1.3, 3.6, 3.6)
        pdf.set_line_width(0.2)
        _mc(pdf, item, size=10.5, height=5.8, x=pdf.l_margin + (0 if rtl else 7),
            width=pdf.epw - 7)
        pdf.ln(0.6)
    pdf.ln(2)


def _kv_rows(pdf: DossierPDF, rows: list[tuple[str, str]], *, label_w: float = 34) -> None:
    """Label / value pairs as a compact two-column block (skips blanks)."""
    rows = [(k, _clean(v)) for k, v in rows if _clean(v)]
    if not rows:
        return
    for key, value in rows:
        h = _height(pdf, value, pdf.epw - label_w, 10, 5.4)
        _ensure(pdf, h + 2)
        y = pdf.get_y()
        rtl = is_rtl(value)
        pdf.set_xy(pdf.l_margin, y)
        _mc(pdf, key.upper(), size=7.5, height=5.4, color=FAINT,
            x=pdf.w - pdf.r_margin - label_w if rtl else pdf.l_margin, width=label_w,
            align="R" if rtl else "L")
        pdf.set_y(y)
        _mc(pdf, value, size=10, height=5.4,
            x=pdf.l_margin if rtl else pdf.l_margin + label_w, width=pdf.epw - label_w)
        pdf.ln(1.2)
    pdf.ln(1)


def _creative(pdf: DossierPDF, dossier: dict) -> None:
    _sec(pdf, "Creative direction")
    brief = dossier.get("executive_brief") or {}
    why = dossier.get("why_this_video") or {}
    creative = dossier.get("creative_direction") or {}
    direction = dossier.get("concept_direction") or {}
    premise = direction.get("premise_sentence") or creative.get("premise") or why.get("premise")
    if direction.get("exploratory"):
        _note_box(pdf, "Exploratory", "The evidence behind this concept is thin. Treat it as an "
                  "experiment, not a validated idea.", bar=WARN)
    _note_box(pdf, "Premise", premise or "—", fill=(255, 255, 255))
    _label_value(pdf, "Viewer promise",
                 brief.get("viewer_promise") or brief.get("objective")
                 or why.get("expected_viewer_value"))
    _label_value(pdf, "Why viewers would click",
                 direction.get("reason_to_watch") or brief.get("why_click"))
    if _clean(brief.get("why_continue")):
        _label_value(pdf, "Why viewers would keep watching", brief.get("why_continue"))
    _label_value(pdf, "Audience", direction.get("target_audience") or brief.get("audience"))
    effort = direction.get("production_effort") or {}
    _ensure(pdf, 30)
    _label(pdf, "How it entertains")
    pdf.ln(1)
    rows = [(k, v) for k, v in (
        ("Mechanism", direction.get("mechanism")),
        ("Humour", direction.get("humor_mechanism")),
        ("Twist", direction.get("twist")),
        ("Visual direction", direction.get("visual_direction") or creative.get("visual_concept")),
        ("Viewer payoff", direction.get("viewer_payoff") or creative.get("viewer_payoff")),
        ("Effort", " — ".join(x for x in (_clean(effort.get("level")), _clean(effort.get("why"))) if x)
         or brief.get("production_effort")),
    ) if _clean(v)]
    if rows:
        _kv_rows(pdf, rows)
    else:
        _mc(pdf, "No creative mechanism is stored on this version.", size=10, color=MUTED, align="L")
        pdf.ln(2)
    _label_value(pdf, "Opening hook", brief.get("opening_hook") or creative.get("hook"))
    _list(pdf, "Alternative hooks", creative.get("alternative_hooks"), size=10)
    status = str(creative.get("experiment_status") or "PROPOSED_EXPERIMENT")
    if creative.get("outcome_pending"):
        _note_box(pdf, "Experiment", f"{status} — the outcome has not been recorded yet. Do not "
                  "present a proposed result as fact.", bar=WARN)


def _titles(pdf: DossierPDF, dossier: dict) -> None:
    _sec(pdf, "Titles and thumbnails")
    packaging = dossier.get("packaging") or {}
    alts = [a for a in packaging.get("alternatives") or [] if isinstance(a, dict)]
    if alts:
        _label(pdf, f"Packaging alternatives · {len(alts)}")
        pdf.ln(1)
        _table(pdf, ("#", "Title", "Thumbnail", "Text"), [
            (str(n), a.get("title"),
             " · ".join(x for x in (_clean(a.get("composition")),
                                    _clean(a.get("focal_point")) and f"focus: {_clean(a.get('focal_point'))}",
                                    _clean(a.get("contrast")) and f"contrast: {_clean(a.get('contrast'))}")
                        if x) or "—",
             _clean(a.get("text")) or "—")
            for n, a in enumerate(alts, start=1)
        ], (8, 62, 80, 24))
        curiosity = [(f"{n}", a.get("curiosity")) for n, a in enumerate(alts, start=1) if _clean(a.get("curiosity"))]
        if curiosity:
            _list(pdf, "Curiosity gap per thumbnail", [f"{n}. {c}" for n, c in curiosity], size=9.5)
        return
    rows = _title_rows(packaging)
    if rows:
        _label(pdf, "Title and thumbnail alternatives")
        pdf.ln(1)
        _table(pdf, ("#", "Title", "Thumbnail"), rows, (10, 72, 92))
    else:
        _label_value(pdf, "Title", None)
    for i, thumb in enumerate([t for t in packaging.get("thumbnails") or [] if isinstance(t, dict)], 1):
        present = [(k, thumb.get(f)) for k, f in (("Composition", "composition"),
                   ("Focal point", "focal_point"), ("Contrast", "contrast"), ("Short text", "text"))
                   if _clean(thumb.get(f))]
        if present:
            _ensure(pdf, 30)
            _label(pdf, f"Thumbnail {i}")
            _kv_rows(pdf, present)


def _equipment(pdf: DossierPDF, dossier: dict) -> None:
    _sec(pdf, "Equipment and preparation")
    equipment = dossier.get("equipment") or {}
    prep = dossier.get("preparation") or {}
    hardware = [h.get("item") if isinstance(h, dict) else h for h in equipment.get("hardware") or []]
    _checklist(pdf, "Equipment", hardware)
    software = equipment.get("software") or prep.get("software") or []
    _checklist(pdf, "Software", software or ["Your usual editor"],
               note=None if software else "No specific software is named in the script.")
    _checklist(pdf, "Resources this concept needs", equipment.get("resources"))
    _checklist(pdf, "Demo requirements", prep.get("demo_requirements"))
    _checklist(pdf, "Recording preparation", prep.get("recording_prep"))
    _checklist(pdf, "B-roll to capture", prep.get("broll_requirements"))
    _checklist(pdf, "Before you press record", prep.get("setup_checklist"))


def _say_block(pdf: DossierPDF, scene: dict, *, size: float = 12.5) -> None:
    """The lines to say for one scene, one short line per paragraph."""
    lines = [l for l in (_clean(x) for x in scene.get("say") or []) if l]
    if scene.get("depends_on_real_result"):
        placeholder = _clean(scene.get("result_placeholder")) or "[record the real result here]"
        lines = lines + [placeholder]
    if not lines:
        _mc(pdf, "No spoken lines in this scene.", size=10, color=FAINT, align="L")
        return
    height = size * 0.53
    for line in lines:
        h = _height(pdf, line, pdf.epw - 8, size, height)
        _ensure(pdf, h + 2)
        y = pdf.get_y()
        rtl = is_rtl(line)
        placeholder = scene.get("depends_on_real_result") and line == lines[-1]
        pdf.set_fill_color(*(WARN if placeholder else ACCENT))
        pdf.rect(pdf.w - pdf.r_margin - 1 if rtl else pdf.l_margin, y + 0.8, 1, h - 1.2, style="F")
        _mc(pdf, line, size=size, height=height, color=WARN if placeholder else INK,
            x=pdf.l_margin + (0 if rtl else 5), width=pdf.epw - 5)
        pdf.ln(1.4)


def _scene_head(pdf: DossierPDF, scene: dict, total: int, *, needed: float = 30) -> None:
    _ensure(pdf, needed)
    pdf.ln(2)
    y = pdf.get_y()
    pdf.set_fill_color(*TINT)
    pdf.rect(pdf.l_margin, y, pdf.epw, 7.5, style="F")
    pdf.set_font("noto", size=8)
    pdf.set_text_color(*ACCENT)
    pdf.set_xy(pdf.l_margin + 2, y + 1.2)
    pdf.cell(34, 5, f"SCENE {scene.get('n')} / {total}", align="L")
    pdf.set_text_color(*MUTED)
    dur = int(scene.get("duration_s") or 0)
    tail = f"{_span(scene)}  ·  {dur} s" if dur else _span(scene)
    pdf.set_xy(pdf.l_margin + 36, y + 1.2)
    pdf.cell(pdf.epw - 38, 5, tail, align="R")
    pdf.set_y(y + 9)
    _mc(pdf, scene.get("purpose") or f"Scene {scene.get('n')}", size=12.5, height=6.6, bold=True)
    pdf.ln(1.5)


def _spoken(pdf: DossierPDF, dossier: dict, scenes: list[dict]) -> None:
    _sec(pdf, "Spoken script", new_page=True)
    _mc(pdf, "The complete narration, scene by scene. Camera and edit notes are in the "
             "next sections.", size=10, height=5.2, color=MUTED, align="L")
    pdf.ln(1)
    spoken = dossier.get("spoken_script") or {}
    hook = spoken.get("hook") if isinstance(spoken, dict) else None
    first_say = " ".join(scenes[0].get("say") or []) if scenes else ""
    # The hook is printed on its own only when scene 1 does not already say it.
    if _clean(hook) and _norm(hook) not in _norm(first_say):
        _note_box(pdf, "Say — opening hook", hook, fill=(255, 255, 255))
    if not scenes:
        _mc(pdf, "No spoken lines are stored for this version.", color=MUTED)
    for scene in scenes:
        block = _scene_height(pdf, scene, say_size=12.5)
        _keep(pdf, block)
        _scene_head(pdf, scene, len(scenes), needed=0)
        _say_block(pdf, scene)
    payoff = spoken.get("payoff") if isinstance(spoken, dict) else None
    if _clean(payoff):
        pdf.ln(2)
        _note_box(pdf, "Say — close", payoff, bar=OK, fill=(255, 255, 255))


def scene_assets(scene: dict) -> list[str]:
    """B-roll plus matched shots, minus a shot that only repeats the scene's
    own "show" direction."""
    show = _norm(scene.get("show"))
    out: list[str] = []
    for item in list(scene.get("broll") or []) + list(scene.get("shots") or []):
        item = _clean(item)
        if item and _norm(item) != show and item not in out:
            out.append(item)
    return out


def _detail_rows(scene: dict) -> list[tuple[str, str]]:
    rows = [
        ("Show", scene.get("show")),
        ("Do", scene.get("action")),
        ("Camera", scene.get("camera")),
        ("On screen", scene.get("on_screen")),
        ("Assets", ", ".join(scene_assets(scene))),
    ]
    if scene.get("depends_on_real_result"):
        rows.insert(0, ("Real result", "Run it first and record what actually happens; "
                                       "the result is never scripted."))
    return [(k, _clean(v)) for k, v in rows if _clean(v)]


_DETAIL_LABEL_W = 26


def _scene_detail(pdf: DossierPDF, scene: dict) -> None:
    _kv_rows(pdf, _detail_rows(scene), label_w=_DETAIL_LABEL_W)


def _scene_height(pdf: DossierPDF, scene: dict, *, say_size: float | None = None,
                  detail: bool = False, ticks: bool = False) -> float:
    """Height of one scene block, so it can be kept on one page."""
    h = 11.5 + _height(pdf, scene.get("purpose") or "Scene", pdf.epw, 12.5, 6.6) + 1.5
    if say_size:
        lines = [l for l in (_clean(x) for x in scene.get("say") or []) if l]
        if scene.get("depends_on_real_result"):
            lines.append(_clean(scene.get("result_placeholder")) or "[result]")
        h += sum(_height(pdf, l, pdf.epw - 5, say_size, say_size * 0.53) + 1.4 for l in lines) + 1
    if detail:
        h += sum(max(_height(pdf, v, pdf.epw - _DETAIL_LABEL_W, 10, 5.4), 5.4) + 1.2
                 for _k, v in _detail_rows(scene)) + 1
    if ticks:
        h += 12
    return h


def _keep(pdf: DossierPDF, height: float) -> None:
    """Start a new page unless the block fits; a block taller than a page
    starts at the top of a fresh page and breaks naturally."""
    usable = pdf.h - pdf.t_margin - pdf.b_margin - 12
    _ensure(pdf, min(height, usable))


def _scene_cards(pdf: DossierPDF, dossier: dict, scenes: list[dict]) -> None:
    _sec(pdf, "Scene-by-scene recording", new_page="auto")
    _mc(pdf, "What to show, do and capture in each scene. The words are in the Spoken "
             "script section.", size=10, height=5.2, color=MUTED, align="L")
    pdf.ln(1)
    if not scenes:
        _mc(pdf, "No scenes are stored for this version.", color=MUTED)
        return
    for scene in scenes:
        _keep(pdf, _scene_height(pdf, scene, detail=True))
        _scene_head(pdf, scene, len(scenes), needed=0)
        _scene_detail(pdf, scene)


def _visual_sound(pdf: DossierPDF, dossier: dict, scenes: list[dict]) -> None:
    _sec(pdf, "Shot list, visual and sound")
    shots = [s for s in (_clean(x) for x in dossier.get("shot_list") or []) if s]
    if shots:
        _label(pdf, f"Shot list · {len(shots)} {'shot' if len(shots) == 1 else 'shots'}")
        pdf.ln(1)
        rows = []
        for n, shot in enumerate(shots, start=1):
            idx = match_shot_to_beat(shot, [{"visual": s.get("show")} for s in scenes])
            where = f"{scenes[idx]['n']}. {_clip(scenes[idx].get('purpose'), 40)}" if idx is not None else "any"
            rows.append((str(n), shot, where))
        _table(pdf, ("#", "Shot", "Scene"), rows, (10, 112, 52))
    else:
        _mc(pdf, "The script lists no separate shots. Follow the scene directions.",
            size=10, color=MUTED, align="L")
        pdf.ln(2)
    rows = [(str(s.get("n")), _clip(s.get("purpose"), 40), _clean(s.get("on_screen")) or "—",
             _clean(s.get("sound_cue")) or "—", _clean(s.get("humor_cue")) or "—",
             _clean(s.get("transition")) or "—") for s in scenes]
    _ensure(pdf, 30)
    _label(pdf, "Visual and sound directions")
    pdf.ln(1)
    if not _sparse_table(pdf, ("#", "Scene", "On screen", "Sound", "Humour", "Transition"),
                         rows, (8, 36, 34, 34, 34, 28), keep=2):
        _mc(pdf, "No sound cues, transitions or on-screen text are stored on this version.",
            size=10, color=MUTED, align="L")
        pdf.ln(2)


def _sparse_table(pdf: DossierPDF, headings: tuple, rows: list[tuple], widths: tuple,
                  *, keep: int = 1) -> bool:
    """A table without the columns (after the first ``keep``) that are empty
    in every row; widths are shared out again. False when nothing is left."""
    cols = [i for i in range(len(headings))
            if i < keep or any(_clean(r[i]) not in ("", "—") for r in rows)]
    if len(cols) <= keep:
        return False
    fixed = sum(widths[i] for i in cols if i < keep)
    flex = [widths[i] for i in cols if i >= keep]
    scale = (sum(widths) - fixed) / sum(flex)
    new_widths = tuple(widths[i] if i < keep else widths[i] * scale for i in cols)
    _table(pdf, tuple(headings[i] for i in cols), [tuple(r[i] for i in cols) for r in rows],
           new_widths)
    return True


def _edit_rows(scenes: list[dict]) -> list[tuple]:
    return [(str(s.get("n")), _span(s), _clip(s.get("purpose"), 40),
             _clean(s.get("edit")) or "—",
             ", ".join(_clean(b) for b in s.get("broll") or [] if _clean(b)) or "—")
            for s in scenes]


def _edit_plan(pdf: DossierPDF, dossier: dict, scenes: list[dict]) -> None:
    _sec(pdf, "Editing plan", new_page="auto")
    editing = dossier.get("editing_instructions") or {}
    if scenes:
        _label(pdf, "Cut order and timeline")
        pdf.ln(1)
        _table(pdf, ("#", "Time", "Scene", "Edit", "B-roll slot"), _edit_rows(scenes),
               (8, 24, 40, 56, 46))
    _label_value(pdf, "Visual rhythm", editing.get("visual_rhythm"))
    _label_value(pdf, "Captions", editing.get("captions"))
    _recording_status(pdf, dossier)
    _decisions(pdf, dossier)
    delivery = dossier.get("delivery_requirements") or {}
    _ensure(pdf, 30)
    _label(pdf, "Delivery")
    _kv_rows(pdf, [("Output", delivery.get("output_format")),
                   ("File name", delivery.get("file_naming")),
                   ("Submission", delivery.get("submission")),
                   ("Assignee", delivery.get("assignee")),
                   ("Due date", delivery.get("due_date"))])


def _recording_status(pdf: DossierPDF, dossier: dict) -> None:
    progress = [p for p in dossier.get("recording_progress") or [] if isinstance(p, dict)]
    if not progress:
        return
    _ensure(pdf, 30)
    _label(pdf, "Footage received")
    pdf.ln(1)
    rows = []
    for p in progress:
        takes = [t for t in p.get("takes") or [] if isinstance(t, dict)]
        names = "; ".join(
            f"{_clip(t.get('filename') or 'take', 34)}"
            + (f" ({float(t['duration_seconds']):.0f} s)" if t.get("duration_seconds") else "")
            + (" ★" if t.get("selected") else "")
            for t in takes) or "—"
        status = str(p.get("status") or "todo") + (" (script changed)" if p.get("stale") else "")
        rows.append((str(p.get("n")), _clip(p.get("purpose"), 36), status, names,
                     _clean(p.get("note")) or "—"))
    _table(pdf, ("#", "Scene", "Status", "Takes (★ chosen)", "Note"), rows, (8, 38, 26, 62, 40))


def _decisions(pdf: DossierPDF, dossier: dict) -> None:
    decisions = dossier.get("edit_decisions") or {}
    cuts = [c for c in decisions.get("cuts") or [] if isinstance(c, dict)]
    if not cuts:
        return
    _ensure(pdf, 30)
    _label(pdf, "Assembly decisions · from the editing pipeline")
    pdf.ln(1)
    _table(pdf, ("#", "Take", "In", "Out", "Timeline", "Match"), [
        (str(c.get("scene_n")), _clip(c.get("filename") or c.get("take_id"), 40),
         f"{float(c.get('in_s') or 0):.2f}", f"{float(c.get('out_s') or 0):.2f}",
         f"{timecode(c.get('timeline_start_s'))}–{timecode(c.get('timeline_end_s'))}",
         f"{float(c.get('alignment') or 0):.0%}")
        for c in cuts], (8, 62, 18, 18, 40, 28))


def _shorts_section(pdf: DossierPDF, dossier: dict) -> None:
    _sec(pdf, "Potential Shorts")
    shorts = [s for s in (dossier.get("packaging") or {}).get("shorts") or [] if isinstance(s, dict)]
    if not shorts:
        _mc(pdf, "No Short is saved on this script version.", size=10.5, color=MUTED, align="L")
        pdf.ln(2)
        return
    _table(pdf, ("#", "Title", "From scene", "Say"), [
        (str(n), _clean(s.get("title")) or "—", _clean(s.get("from_beat")) or "—",
         _clean(s.get("script") or s.get("hook")) or "—")
        for n, s in enumerate(shorts, start=1)
    ], (8, 44, 36, 86))


def _publishing(pdf: DossierPDF, dossier: dict, scenes: list[dict]) -> None:
    _sec(pdf, "Publishing", new_page="auto")
    packaging = dossier.get("packaging") or {}
    label = ("Publishing description" if packaging.get("description_saved")
             else "Description draft — not saved on the script")
    _note_box(pdf, label, packaging.get("description_draft") or "—",
              fill=(255, 255, 255), bar=RULE)
    if scenes:
        start, lines = 0, []
        for s in scenes:
            lines.append(f"{timecode(start)} {_clean(s.get('purpose'))}")
            start += int(s.get("duration_s") or 0)
        _ensure(pdf, 30)
        _label(pdf, "Chapters · planned timings, re-time against the final cut")
        for line in lines:
            _mc(pdf, line, size=10, height=5.4)
        pdf.ln(2)
    _list(pdf, "Alternative titles", packaging.get("alternative_titles"), size=10)
    _mc(pdf, "ClipDesk prepares this package; it does not post anywhere. Publish it yourself "
             "and record the link on the idea.", size=9, height=5, color=FAINT, align="L")


def _sources(pdf: DossierPDF, dossier: dict) -> None:
    _sec(pdf, "Original sources")
    evidence = [e for e in (dossier.get("why_this_video") or {}).get("evidence") or []
                if isinstance(e, dict)]
    if not evidence:
        _mc(pdf, "No sources are stored for this version.", size=10.5, color=MUTED, align="L")
        return
    for n, e in enumerate(evidence, start=1):
        url = _clean(e.get("url"))
        title = _clean(e.get("title"))
        if not title or title == url:
            title = "Untitled source"
        _ensure(pdf, 16)
        _mc(pdf, f"{n}. {_clip(title, 160)}", size=10.5, height=5.6)
        when = e.get("published_at") or e.get("retrieved_at")
        meta = " · ".join(x for x in (_when(when) if when else "", url) if x)
        _mc(pdf, meta, size=8.5, height=4.6, color=MUTED, align="L")
        pdf.ln(2)


# ============================================== round4/I: recording script

def _doc_head(pdf: DossierPDF, dossier: dict, draft: bool, subtitle: str) -> None:
    brief = dossier.get("executive_brief") or {}
    pdf.add_page()
    pdf.set_fill_color(*ACCENT)
    pdf.rect(0, 0, 4, pdf.h, style="F")
    _mc(pdf, f"CLIPDESK  ·  {pdf.clipdesk_kind.upper()}", size=8.5, height=5, color=ACCENT, align="L")
    pdf.ln(1)
    _mc(pdf, brief.get("title") or "Untitled", size=18, height=8.6, bold=True)
    pdf.ln(1)
    _mc(pdf, subtitle, size=10, height=5.4, color=MUTED, align="L")
    pdf.ln(2)
    version = dossier.get("script_version")
    if draft:
        _chip(pdf, f"  DRAFT · v{version} · NEEDS FACT CHECK  ", ACCENT)
    else:
        _chip(pdf, f"  APPROVED SCRIPT · v{version}  ", OK)
    pdf.ln(9)


def _recording_doc(pdf: DossierPDF, dossier: dict, scenes: list[dict], draft: bool) -> None:
    runtime = sum(int(s.get("duration_s") or 0) for s in scenes)
    _doc_head(pdf, dossier, draft,
              f"{len(scenes)} scenes · {timecode(runtime)} planned · say the lines, "
              "tick each scene when it is in the can")
    prep = dossier.get("preparation") or {}
    equipment = dossier.get("equipment") or {}
    _checklist(pdf, "Before you start",
               list(prep.get("recording_prep") or []) + list(prep.get("demo_requirements") or [])
               + list(equipment.get("resources") or []) + list(prep.get("setup_checklist") or []))
    hook = (dossier.get("spoken_script") or {}).get("hook")
    first_say = " ".join(scenes[0].get("say") or []) if scenes else ""
    if _clean(hook) and _norm(hook) not in _norm(first_say):
        _note_box(pdf, "Say — opening hook", hook, fill=(255, 255, 255))
    for scene in scenes:
        _keep(pdf, _scene_height(pdf, scene, say_size=14, detail=True, ticks=True))
        _scene_head(pdf, scene, len(scenes), needed=0)
        _say_block(pdf, scene, size=14)
        pdf.ln(1)
        _scene_detail(pdf, scene)
        _ensure(pdf, 9)
        y = pdf.get_y()
        pdf.set_draw_color(*MUTED)
        for i, label in enumerate(("Recorded", "Skipped", "Take no. ____")):
            x = pdf.l_margin + i * 34
            if i < 2:
                pdf.rect(x, y + 1.2, 3.4, 3.4)
            pdf.set_xy(x + (5 if i < 2 else 0), y)
            pdf.set_font("noto", size=9)
            pdf.set_text_color(*MUTED)
            pdf.cell(30, 6, label)
        pdf.set_xy(pdf.l_margin, y + 8)
        pdf.set_draw_color(*RULE)
        pdf.line(pdf.l_margin, pdf.get_y(), pdf.w - pdf.r_margin, pdf.get_y())
        pdf.ln(2)
    payoff = (dossier.get("spoken_script") or {}).get("payoff")
    if _clean(payoff):
        last_say = " ".join(scenes[-1].get("say") or []) if scenes else ""
        if _norm(payoff) not in _norm(last_say):
            _note_box(pdf, "Say — close", payoff, bar=OK, fill=(255, 255, 255))


# =============================================== round4/I: editing hand-off

def _editing_doc(pdf: DossierPDF, dossier: dict, scenes: list[dict], draft: bool,
                 claims: list[dict]) -> None:
    runtime = sum(int(s.get("duration_s") or 0) for s in scenes)
    _doc_head(pdf, dossier, draft,
              f"{len(scenes)} scenes · {timecode(runtime)} planned runtime · cut in this order")
    unresolved = [c for c in claims if c.get("status") in ("UNSUPPORTED", "DISPUTED")]
    fact = dossier.get("fact_checking") or {}
    if unresolved or fact.get("outcome_pending"):
        _note_box(pdf, "Fact check — before export",
                  "\n".join([f"Unresolved: {_clip(c.get('text'), 140)}" for c in unresolved]
                            + (["Experiment outcome not recorded yet: keep the real result, "
                                "never a scripted one."] if fact.get("outcome_pending") else [])),
                  bar=ACCENT)
    _recording_status(pdf, dossier)
    if scenes:
        _ensure(pdf, 30)
        _label(pdf, "Timeline")
        pdf.ln(1)
        _table(pdf, ("#", "Time", "Scene", "Edit", "B-roll slot"), _edit_rows(scenes),
               (8, 24, 40, 56, 46))
        rows = [(str(s.get("n")), _clean(s.get("on_screen")) or "—",
                 _clean(s.get("sound_cue")) or "—", _clean(s.get("humor_cue")) or "—",
                 _clean(s.get("transition")) or "—") for s in scenes]
        if any(r[1:] != ("—",) * 4 for r in rows):
            _ensure(pdf, 30)
            _label(pdf, "Graphics, sound and transitions")
            pdf.ln(1)
            _sparse_table(pdf, ("#", "On screen", "Sound cue", "Humour beat", "Transition"),
                          rows, (8, 44, 44, 44, 34), keep=1)
    real = [s for s in scenes if s.get("depends_on_real_result")]
    if real:
        _list(pdf, "Scenes that must show a real, recorded result",
              [f"Scene {s.get('n')}: {_clean(s.get('purpose'))}" for s in real])
    _decisions(pdf, dossier)
    editing = dossier.get("editing_instructions") or {}
    _label_value(pdf, "Captions", editing.get("captions"))
    _label_value(pdf, "Visual rhythm", editing.get("visual_rhythm"))
    shorts = [s for s in (dossier.get("packaging") or {}).get("shorts") or [] if isinstance(s, dict)]
    if shorts:
        _ensure(pdf, 28)
        _label(pdf, "Shorts to cut")
        pdf.ln(1)
        _table(pdf, ("#", "Title", "From scene", "Lines"), [
            (str(n), _clean(s.get("title")) or "—", _clean(s.get("from_beat")) or "—",
             _clean(s.get("script") or s.get("hook")) or "—")
            for n, s in enumerate(shorts, start=1)], (8, 44, 36, 86))
    delivery = dossier.get("delivery_requirements") or {}
    _ensure(pdf, 30)
    _label(pdf, "Delivery")
    _kv_rows(pdf, [("Output", delivery.get("output_format")),
                   ("File name", delivery.get("file_naming")),
                   ("Submission", delivery.get("submission"))])
