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

SECTIONS = (
    "Creative brief",
    "Why this video",
    "Spoken script",
    "Scene-by-scene recording",
    "Shot list and preparation",
    "Titles, thumbnails and publishing",
    "Fact checking",
    "Editing and delivery",
)


# ------------------------------------------------------------ text helpers

def is_rtl(text: str | None) -> bool:
    """True when the first strong character is right-to-left (Urdu/Arabic)."""
    for ch in text or "":
        kind = unicodedata.bidirectional(ch)
        if kind in ("R", "AL"):
            return True
        if kind == "L":
            return False
    return False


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
    def __init__(self, title: str, version: int | None):
        super().__init__(format="A4", unit="mm")
        self.clipdesk_title = _clean(title) or "Production dossier"
        self.clipdesk_version = version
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
        self.cell(60, 6, "ClipDesk · Production dossier", align="L")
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
        pdf.set_font("noto", size=size)
        pdf.set_text_color(*color)
        pdf.set_x(pdf.l_margin if x is None else x)
        chosen = align or ("R" if is_rtl(para) else "L")
        ctx = _bold(pdf, color, size) if bold else contextlib.nullcontext()
        with ctx:
            pdf.multi_cell(width, height, para, align=chosen,
                           new_x=XPos.LMARGIN, new_y=YPos.NEXT)


def _height(pdf: FPDF, text, width: float, size: float, height: float) -> float:
    text = _clean(text)
    if not text:
        return 0.0
    pdf.set_font("noto", size=size)
    return float(pdf.multi_cell(width, height, text, dry_run=True,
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
    _mc(pdf, "CLIPDESK  ·  PRODUCTION DOSSIER", size=9, height=5, color=ACCENT,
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
        _mc(pdf, "This dossier contains unresolved factual claims or the script is "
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
        (str(len(beats)), "beats"),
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


def render(dossier: dict, *, records: list[dict] | None = None,
           claims: list[dict] | None = None) -> bytes:
    """Render the dossier to PDF bytes. Raises if the font is unavailable.

    ``records`` (the topic's evidence, newest first) lets each claim show the
    title and link of the evidence it cites; ``claims`` (the idea's claims)
    adds the cited ids of unresolved claims. Both are optional.
    """
    if FONT_PATH is None:
        raise RuntimeError("the Urdu-capable font is not installed")
    brief = dossier.get("executive_brief") or {}
    fact = dossier.get("fact_checking") or {}
    from . import scripts

    script = dossier.get("recording_script") or {}
    # A body that is not a recordable script is a partial draft, whatever the
    # claim state says: without this a placeholder exported as a clean package.
    draft = (
        not scripts.completeness(script.get("body") or {})[0]
        or bool(fact.get("unresolved_claims"))
        or not dossier.get("approval_current")
        or bool(fact.get("outcome_pending"))
    )
    beats = [b for b in script.get("beats") or [] if isinstance(b, dict)]
    all_claims = _claims_for(dossier, claims)

    pdf = DossierPDF(brief.get("title") or "Production dossier",
                     dossier.get("script_version"))
    _setup(pdf)
    _cover(pdf, dossier, draft, beats, all_claims)
    pdf.add_page()
    _brief(pdf, dossier)
    _why(pdf, dossier)
    _script(pdf, dossier)
    _directions(pdf, dossier)
    _shots(pdf, dossier, beats)
    _packaging(pdf, dossier)
    _fact_check(pdf, fact, all_claims, _evidence_index(records))
    _editing(pdf, dossier)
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


def _brief(pdf: DossierPDF, dossier: dict) -> None:
    _section(pdf, 1, SECTIONS[0])
    brief = dossier.get("executive_brief") or {}
    why = dossier.get("why_this_video") or {}
    creative = dossier.get("creative_direction") or {}
    _label_value(pdf, "Audience", brief.get("audience"))
    _label_value(pdf, "Why viewers would click",
                 brief.get("why_click") or why.get("premise"))
    _label_value(pdf, "Why viewers would continue", brief.get("why_continue"))
    _label_value(pdf, "Viewer promise",
                 brief.get("viewer_promise") or brief.get("objective")
                 or why.get("expected_viewer_value"))
    _label_value(pdf, "Opening hook", brief.get("opening_hook") or creative.get("hook"))
    _label_value(pdf, "On-screen demonstration", creative.get("visual_concept"))
    status = str(creative.get("experiment_status") or "PROPOSED_EXPERIMENT")
    _label_value(pdf, "Experiment status",
                 f"{status} — outcome pending" if creative.get("outcome_pending") else status)
    _list(pdf, "Alternative hooks", creative.get("alternative_hooks"), size=10)
    if _clean(why.get("creator_fit")):
        _label_value(pdf, "Creator fit", why.get("creator_fit"))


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


def _spoken_beat(pdf: DossierPDF, i: int, line: dict, start: int) -> int:
    """One spoken beat. The visual note is intentionally not read."""
    dur = int(line.get("duration_seconds") or 0)
    narration = _clean(line.get("narration"))
    first_lines = min(_height(pdf, narration, pdf.epw - 10, 12, 6.6), 3 * 6.6)
    _ensure(pdf, 20 + first_lines)
    pdf.ln(2)
    y = pdf.get_y()
    pdf.set_font("noto", size=8)
    pdf.set_text_color(*ACCENT)
    pdf.set_xy(pdf.l_margin, y)
    pdf.cell(30, 5, f"BEAT {i}", align="L")
    pdf.set_text_color(*MUTED)
    span = f"{timecode(start)}–{timecode(start + dur)}  ·  {dur} s" if dur else timecode(start)
    pdf.set_xy(pdf.l_margin + 30, y)
    pdf.cell(pdf.epw - 30, 5, span, align="R")
    pdf.set_xy(pdf.l_margin, y + 5)
    _mc(pdf, line.get("beat") or f"Beat {i}", size=13, height=7, bold=True)
    pdf.set_draw_color(*RULE)
    pdf.line(pdf.l_margin, pdf.get_y() + 0.5, pdf.w - pdf.r_margin, pdf.get_y() + 0.5)
    pdf.ln(2.5)
    _note_box(pdf, "Say", narration or "—", fill=(255, 255, 255))
    return start + dur


def _experiment_banner(pdf: DossierPDF, dossier: dict) -> None:
    """Label a proposed test so a spoken line is not read as a measured result."""
    spoken = dossier.get("spoken_script")
    creative = dossier.get("creative_direction") or {}
    directions = dossier.get("recording_directions") or {}
    status = ""
    if isinstance(spoken, dict):
        status = _clean(spoken.get("experiment_status"))
    if not status and isinstance(directions, dict):
        status = _clean(directions.get("experiment_status"))
    if not status:
        status = _clean(creative.get("experiment_status"))
    if status != "PROPOSED_EXPERIMENT":
        return
    _note_box(
        pdf, "PROPOSED_EXPERIMENT",
        "This test has not been run. Say what you will do. Do not state a measured result.",
        fill=(255, 255, 255), bar=WARN,
    )


def _script(pdf: DossierPDF, dossier: dict) -> None:
    _section(pdf, 3, SECTIONS[2], new_page=True)
    _mc(pdf, "Words to say. Camera and edit notes are in the next section.",
        size=10, height=5.2, color=MUTED, align="L")
    pdf.ln(1)
    _experiment_banner(pdf, dossier)
    spoken = dossier.get("spoken_script")
    script = dossier.get("recording_script") or {}
    hook = spoken.get("hook") if isinstance(spoken, dict) else None
    if hook is None:
        hook = script.get("hook")
    if _clean(hook):
        _note_box(pdf, "Say — opening", hook, fill=(255, 255, 255))
    lines = spoken_lines(dossier)
    if not lines:
        _mc(pdf, "No spoken beats are stored for this version.", color=MUTED)
    start = 0
    for i, line in enumerate(lines, start=1):
        start = _spoken_beat(pdf, i, line, start)
    if isinstance(spoken, dict):
        payoff = spoken.get("payoff")
    else:
        payoff = script.get("payoff")
    if _clean(payoff):
        _note_box(pdf, "Say — close", payoff, bar=OK, fill=(255, 255, 255))


def _direction_details(pdf: DossierPDF, scene: dict, index: int) -> None:
    """Production fields for one scene. Spoken narration is not printed."""
    rows = [
        ("Purpose", scene.get("purpose")),
        ("Action", scene.get("action")),
        ("Camera", scene.get("camera")),
        ("B-roll", scene.get("broll")),
        ("Editing", scene.get("editing")),
        ("Sound / humor", scene.get("sound")),
        ("Transition", scene.get("transition")),
    ]
    present = [(label, value) for label, value in rows if _clean(value)]
    if not present:
        return
    _ensure(pdf, 28)
    pdf.ln(1.5)
    _mc(pdf, f"Scene {index}", size=11, height=6, bold=True)
    for label, value in present:
        _label_value(pdf, label, value)


def _directions(pdf: DossierPDF, dossier: dict) -> None:
    _section(pdf, 4, SECTIONS[3], new_page=True)
    _mc(pdf, "What to record and put on screen. The words to say are not repeated here.",
        size=10, height=5.2, color=MUTED, align="L")
    pdf.ln(1)
    _experiment_banner(pdf, dossier)
    pdf.ln(1)
    scenes = direction_scenes(dossier)
    if not scenes:
        _mc(pdf, "No scene directions are stored for this version.", color=MUTED)
        pdf.ln(2)
        return
    rows = []
    start = 0
    for i, scene in enumerate(scenes, start=1):
        dur = int(scene.get("duration_seconds") or 0)
        span = (f"{timecode(start)}–{timecode(start + dur)}" if dur else timecode(start))
        start += dur
        rows.append((
            str(i),
            span,
            _clip(_clean(scene.get("beat")) or f"Scene {i}", 60),
            _clean(scene.get("visual")) or "—",
            _clean(scene.get("on_screen")) or "—",
        ))
    _label(pdf, f"Scenes · {len(rows)}")
    pdf.ln(1)
    _table(pdf, ("#", "Time", "Scene", "Record", "On screen"),
           rows, (8, 24, 36, 70, 36))
    for i, scene in enumerate(scenes, start=1):
        _direction_details(pdf, scene, i)


def _scene_name(shot: str, beats: list[dict]) -> str:
    idx = match_shot_to_beat(shot, beats)
    return "any" if idx is None else f"{idx + 1}. {_clean(beats[idx].get('beat'))}"


def _shots(pdf: DossierPDF, dossier: dict, beats: list[dict]) -> None:
    _section(pdf, 5, SECTIONS[4], new_page=True)
    shots = [s for s in (_clean(x) for x in dossier.get("shot_list") or []) if s]
    if shots:
        noun = "shot" if len(shots) == 1 else "shots"
        _label(pdf, f"Shot list · {len(shots)} {noun}")
        pdf.ln(1)
        _table(pdf, ("#", "Shot", "Scene"),
               [(str(n), shot, _scene_name(shot, beats)) for n, shot in enumerate(shots, start=1)],
               (10, 120, 44))
    else:
        _mc(pdf, "The script lists no separate shots. Follow the scene directions.",
            color=MUTED)
        pdf.ln(2)
    prep = dossier.get("preparation") or {}
    broll = [b for b in (_clean(x) for x in prep.get("broll_requirements") or []) if b]
    if broll:
        _ensure(pdf, 30)
        noun = "item" if len(broll) == 1 else "items"
        _label(pdf, f"B-roll · {len(broll)} {noun}")
        pdf.ln(1)
        _table(pdf, ("#", "B-roll to capture"),
               [(str(n), b) for n, b in enumerate(broll, start=1)], (10, 164))
    _list(pdf, "Demo requirements", prep.get("demo_requirements"))
    _list(pdf, "Recording preparation", prep.get("recording_prep"))
    _ensure(pdf, 28)
    _label(pdf, "Equipment and software")
    pdf.ln(1)
    _table(pdf, ("Item", "Needed"), [
        ("Software", ", ".join(prep.get("software") or []) or "—"),
        ("Hardware", _clean(prep.get("hardware")) or "—"),
    ], (36, 138))
    items = [i for i in (_clean(x) for x in prep.get("setup_checklist") or []) if i]
    if items:
        _ensure(pdf, 24)
        _label(pdf, "Before you press record")
        for item in items:
            _ensure(pdf, 8)
            y = pdf.get_y()
            pdf.set_draw_color(*MUTED)
            pdf.rect(pdf.l_margin, y + 1.4, 3.4, 3.4)
            _mc(pdf, item, size=10.5, height=6, x=pdf.l_margin + 6, width=pdf.epw - 6)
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


def _packaging(pdf: DossierPDF, dossier: dict) -> None:
    _section(pdf, 6, SECTIONS[5])
    packaging = dossier.get("packaging") or {}
    rows = _title_rows(packaging)
    if rows:
        _label(pdf, "Title and thumbnail alternatives")
        pdf.ln(1)
        _table(pdf, ("#", "Title", "Thumbnail"), rows, (10, 72, 92))
    else:
        _label_value(pdf, "Title", None)
    thumbs = [t for t in packaging.get("thumbnails") or [] if isinstance(t, dict)]
    detailed = False
    for i, thumb in enumerate(thumbs, start=1):
        extra = [
            ("Composition", thumb.get("composition")),
            ("Focal point", thumb.get("focal_point")),
            ("Contrast", thumb.get("contrast")),
            ("Short text", thumb.get("text")),
        ]
        present = [(label, value) for label, value in extra if _clean(value)]
        if not present:
            continue
        detailed = True
        _ensure(pdf, 40)
        _label(pdf, f"Thumbnail {i}")
        if _clean(thumb.get("concept")):
            _label_value(pdf, "On screen", thumb.get("concept"))
        for label, value in present:
            _label_value(pdf, label, value)
    if thumbs and not detailed:
        _mc(pdf, "Composition, focal point, contrast and short on-thumbnail text "
                 "are not stored on this version.",
            size=9.5, height=5, color=MUTED, align="L")
        pdf.ln(2)
    if packaging.get("description_draft"):
        label = ("Publishing description" if packaging.get("description_saved")
                 else "Description draft")
        _note_box(pdf, label, packaging.get("description_draft"),
                  fill=(255, 255, 255), bar=RULE)
    shorts = [s for s in packaging.get("shorts") or [] if isinstance(s, dict)]
    if shorts:
        _ensure(pdf, 28)
        _label(pdf, "Potential Shorts — spoken cuts")
        pdf.ln(1)
        _table(pdf, ("#", "Title", "From", "Say"), [
            (str(n),
             _clean(s.get("title")) or "—",
             _clean(s.get("from_beat")) or "—",
             _clean(s.get("script") or s.get("hook")) or "—")
            for n, s in enumerate(shorts, start=1)
        ], (10, 42, 32, 90))
    else:
        _mc(pdf, "No Short is saved on this script version.", size=10.5, height=5.6,
            color=MUTED, align="L")
        pdf.ln(2)


def _fact_check(pdf: DossierPDF, fact: dict, all_claims: list[dict],
                evidence: dict[str, dict]) -> None:
    _section(pdf, 7, SECTIONS[6], new_page=True)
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


def _editing(pdf: DossierPDF, dossier: dict) -> None:
    _section(pdf, 8, SECTIONS[7])
    editing = dossier.get("editing_instructions") or {}
    _list(pdf, "Cut in this order", editing.get("narrative_structure"), numbered=True)
    _label_value(pdf, "Visual rhythm", editing.get("visual_rhythm"))
    _label_value(pdf, "Captions", editing.get("captions"))
    _label_value(pdf, "Shorts", editing.get("shorts"))
    pdf.ln(1)
    _ensure(pdf, 24)
    _mc(pdf, "Delivery", size=13, height=7, bold=True, align="L")
    pdf.set_draw_color(*ACCENT)
    pdf.set_line_width(0.4)
    y = pdf.get_y() + 0.5
    pdf.line(pdf.l_margin, y, pdf.l_margin + 14, y)
    pdf.set_line_width(0.2)
    pdf.ln(3)
    delivery = dossier.get("delivery_requirements") or {}
    _label_value(pdf, "Output", delivery.get("output_format"))
    _label_value(pdf, "File name", delivery.get("file_naming"))
    _label_value(pdf, "Submission", delivery.get("submission"))
    _label_value(pdf, "Assignee", delivery.get("assignee") or "—")
    _label_value(pdf, "Due date", delivery.get("due_date") or "—")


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
                r.cell(value, align="RIGHT" if is_rtl(value) else "LEFT")
    pdf.ln(4)
