"""Production dossier PDF.

Rendered locally with an embedded font. Arabic-script Urdu is shaped and set
right-to-left by HarfBuzz; English and Roman Urdu use the same font. The PDF is
bound to the exact script version and carries a DRAFT banner while any claim is
unresolved, so a draft can never masquerade as an approved script.
"""
from __future__ import annotations

import datetime
import pathlib

from fpdf import FPDF
from fpdf.enums import Align, XPos, YPos

_FONT_CANDIDATES = (
    pathlib.Path(__file__).resolve().parent / "NotoNaskhArabic-Regular.ttf",
    pathlib.Path(__file__).resolve().parents[2] / "worker/clip/fonts/NotoNaskhArabic-Regular.ttf",
)
FONT_PATH = next((p for p in _FONT_CANDIDATES if p.exists()), None)

INK = (28, 28, 28)
MUTED = (110, 110, 110)
ACCENT = (176, 78, 58)      # burnt coral
PAPER = (253, 251, 247)     # warm cream


class DossierPDF(FPDF):
    def __init__(self, title: str, version: int | None):
        super().__init__(format="A4", unit="mm")
        self.clipdesk_title = title or "Production dossier"
        self.clipdesk_version = version
        self.set_auto_page_break(auto=True, margin=18)
        self.set_text_shaping(True)

    def header(self):
        if self.page_no() == 1:
            return
        self.set_font("noto", size=8)
        self.set_text_color(*MUTED)
        self.cell(0, 6, f"{self.clipdesk_title}  ·  v{self.clipdesk_version}", align="R",
                  new_x=XPos.LMARGIN, new_y=YPos.NEXT)
        self.set_draw_color(230, 226, 220)
        self.line(self.l_margin, self.get_y(), self.w - self.r_margin, self.get_y())
        self.ln(2)

    def footer(self):
        self.set_y(-14)
        self.set_font("noto", size=8)
        self.set_text_color(*MUTED)
        self.cell(0, 6, f"Clipdesk  ·  page {self.page_no()}", align="C",
                  new_x=XPos.LMARGIN, new_y=YPos.NEXT)


def _setup(pdf: DossierPDF) -> None:
    pdf.add_font("noto", "", str(FONT_PATH))
    pdf.add_font("noto", "B", str(FONT_PATH))


def _mc(pdf: DossierPDF, text: str, size: float = 10.5, height: float = 5.6,
        bold: bool = False, color=INK, fill=None) -> None:
    pdf.set_font("noto", "B" if bold else "", size=size)
    pdf.set_text_color(*color)
    pdf.multi_cell(0, height, text, align=Align.L, fill=bool(fill),
                   new_x=XPos.LMARGIN, new_y=YPos.NEXT)


def _heading(pdf: DossierPDF, text: str) -> None:
    pdf.ln(3)
    _mc(pdf, text, size=13, height=7, bold=True, color=ACCENT)
    pdf.set_draw_color(*ACCENT)
    pdf.line(pdf.l_margin, pdf.get_y(), pdf.l_margin + 24, pdf.get_y())
    pdf.ln(2)


def _label_value(pdf: DossierPDF, label: str, value: str) -> None:
    pdf.set_font("noto", "B", size=10)
    pdf.set_text_color(*MUTED)
    pdf.multi_cell(0, 6, label, new_x=XPos.LMARGIN, new_y=YPos.NEXT)
    _mc(pdf, (value or "").strip() or "—", size=10.5, height=6)


def _bullets(pdf: DossierPDF, items: list[str], size: float = 10.5) -> None:
    for item in items:
        if item:
            _mc(pdf, f"•  {item}", size=size, height=5.6)
    pdf.ln(1)


def render(dossier: dict) -> bytes:
    """Render the dossier to PDF bytes. Raises if the font is unavailable."""
    if FONT_PATH is None:
        raise RuntimeError("the Urdu-capable font is not installed")
    pdf = DossierPDF(
        (dossier.get("executive_brief") or {}).get("title") or "Production dossier",
        dossier.get("script_version"),
    )
    _setup(pdf)
    pdf.add_page()
    pdf.set_fill_color(*PAPER)
    pdf.rect(0, 0, pdf.w, 42, style="F")

    brief = dossier.get("executive_brief") or {}
    fact = dossier.get("fact_checking") or {}
    draft = (
        bool(fact.get("unresolved_claims"))
        or not dossier.get("approval_current")
        or bool(fact.get("outcome_pending"))
    )

    pdf.set_xy(pdf.l_margin, 12)
    _mc(pdf, "CLIPDESK  ·  PRODUCTION DOSSIER", size=9, height=5, color=ACCENT)
    pdf.ln(2)
    _mc(pdf, brief.get("title") or "Untitled opportunity", size=20, height=9,
        bold=True)
    pdf.ln(1)
    meta = []
    if brief.get("channel"):
        meta.append(f"Channel: {brief['channel']}")
    meta.append(f"Format: {brief.get('format') or '—'}")
    if brief.get("target_duration"):
        meta.append(f"Target: {brief['target_duration']} min")
    meta.append(f"Script version: v{dossier.get('script_version')}")
    meta.append(f"Generated: {datetime.date.today().isoformat()}")
    _mc(pdf, "   ·   ".join(meta), size=10, height=5.5, color=MUTED)
    pdf.ln(2)
    _label_value(pdf, "Objective", brief.get("objective") or "")

    if draft:
        pdf.ln(3)
        pdf.set_font("noto", "B", size=11)
        pdf.set_text_color(*ACCENT)
        pdf.multi_cell(0, 7, "  DRAFT — NEEDS FACT CHECK", fill=True,
                       new_x=XPos.LMARGIN, new_y=YPos.NEXT)
        _mc(pdf, "This dossier contains unresolved factual claims or the script is "
                 "not approved against the stored evidence. It is not an approved "
                 "script.", size=9.5, height=5, color=MUTED)

    _heading(pdf, "1. Why this video")
    why = dossier.get("why_this_video") or {}
    _label_value(pdf, "Audience problem", why.get("audience_problem") or "")
    _label_value(pdf, "Premise", why.get("premise") or "")
    _label_value(pdf, "Why now", why.get("why_now") or "")
    _label_value(pdf, "Differentiation", why.get("differentiation") or "")
    _label_value(pdf, "Viewer value", why.get("expected_viewer_value") or "")
    editorial = why.get("editorial") or {}
    _label_value(
        pdf, "Evidence",
        f"score {editorial.get('score') or '—'} · coverage {editorial.get('coverage') or '—'}"
        f" · uncertainty {editorial.get('uncertainty') or '—'}",
    )
    if why.get("evidence"):
        pdf.ln(1)
        _bullets(pdf, [f"{e['title']} — {e['url']}" for e in why["evidence"]], size=9)

    _heading(pdf, "2. Creative direction")
    creative = dossier.get("creative_direction") or {}
    _label_value(
        pdf, "Experiment status",
        f"{creative.get('experiment_status')} — outcome pending"
        if creative.get("outcome_pending")
        else str(creative.get("experiment_status") or "PROPOSED_EXPERIMENT"),
    )
    _label_value(pdf, "Hook", creative.get("hook") or "")
    _label_value(pdf, "Visual concept", creative.get("visual_concept") or "")
    _label_value(pdf, "Viewer payoff", creative.get("viewer_payoff") or "")

    _heading(pdf, "3. Recording script")
    script = dossier.get("recording_script") or {}
    _label_value(pdf, "Opening hook", script.get("hook") or "")
    pdf.ln(1)
    for beat in script.get("beats") or []:
        _mc(pdf, f"{beat.get('beat','')}  ({beat.get('duration_seconds','')}s)",
            size=10.5, height=6, bold=True)
        _mc(pdf, beat.get("narration") or "", size=10.5, height=5.6)
        _mc(pdf, f"Visual: {beat.get('visual','')}", size=9.5, height=5.2,
            color=MUTED)
        pdf.ln(1.5)
    _label_value(pdf, "Payoff", script.get("payoff") or "")
    _label_value(pdf, "Delivery", script.get("delivery_notes") or "")

    _heading(pdf, "4. Shot list")
    _bullets(pdf, dossier.get("shot_list") or [])

    _heading(pdf, "5. Preparation")
    prep = dossier.get("preparation") or {}
    _label_value(pdf, "Software", ", ".join(prep.get("software") or []) or "—")
    _label_value(pdf, "Hardware", prep.get("hardware") or "—")
    _bullets(pdf, prep.get("demo_requirements") or [])
    _bullets(pdf, prep.get("broll_requirements") or [])
    _bullets(pdf, prep.get("setup_checklist") or [])

    _heading(pdf, "6. Packaging")
    packaging = dossier.get("packaging") or {}
    _label_value(pdf, "Title", packaging.get("title") or "")
    _bullets(pdf, packaging.get("alternative_titles") or [])
    _label_value(pdf, "Thumbnail", packaging.get("thumbnail_concept") or "")
    _mc(pdf, packaging.get("description_draft") or "", size=10.5, height=5.6)

    _heading(pdf, "7. Fact checking")
    _bullets(pdf, [
        f"[{c.get('status')}] {c.get('text')}"
        for c in fact.get("verified_claims") or []
    ])
    if fact.get("unresolved_claims"):
        pdf.ln(1)
        _mc(pdf, "Unresolved — creator verification required", size=10.5,
            height=6, bold=True, color=ACCENT)
        _bullets(pdf, [
            f"[{c.get('status')}] {c.get('text')} — {c.get('reason','')}"
            for c in fact.get("unresolved_claims") or []
        ])
    _mc(pdf, fact.get("note") or "", size=10.5, height=5.6)

    _heading(pdf, "8. Editing instructions")
    editing = dossier.get("editing_instructions") or {}
    _mc(pdf, editing.get("visual_rhythm") or "", size=10.5, height=5.6)
    _mc(pdf, editing.get("captions") or "", size=10.5, height=5.6)
    _mc(pdf, editing.get("shorts") or "", size=10.5, height=5.6)

    _heading(pdf, "9. Delivery requirements")
    delivery = dossier.get("delivery_requirements") or {}
    _label_value(pdf, "Output", delivery.get("output_format") or "")
    _label_value(pdf, "File name", delivery.get("file_naming") or "")
    _label_value(pdf, "Submission", delivery.get("submission") or "")
    _label_value(pdf, "Assignee", delivery.get("assignee") or "—")
    _label_value(pdf, "Due date", delivery.get("due_date") or "—")

    return bytes(pdf.output())
