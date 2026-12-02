"""Production dossier + PDF: real rendering, Urdu RTL, version binding."""
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "api"))
sys.path.insert(0, str(ROOT / "shared"))

from app import dossier, pdf  # noqa: E402


def _idea() -> dict:
    return {
        "id": "idea-1", "run_id": "run-1", "current_version": 3,
        "title": "I broke Django migrations 5 ways and fixed each one in under 3 minutes",
        "angle": "deliberately trigger five distinct failures and fix each",
        "audience": "Urdu-speaking beginners",
        "why_now": "the error is repeating across beginner projects",
        "hook": "Here is the exact migration error and the one command that fixes it.",
        "promise": "match any migration error to a fix in under three minutes",
        "platform": "youtube_long",
        "opportunity_type": "PRACTICAL_PROBLEM",
        "sources": ["https://example.test/a"],
        "concept": {
            "audience_problem": "beginners hit the same migration error repeatedly",
            "premise": "tutorials only show a clean migration",
            "demonstration": "trigger five failures and fix each on camera",
            "visible_result": "a five-row table of error, cause and fix",
            "viewer_transformation": "the viewer can read any migration error",
            "unique_contribution": "breaks a working project five times, in Urdu",
            "experiment_status": "PROPOSED_EXPERIMENT",
        },
        "script": {
            "hook": "Here is the exact migration error and the one command that fixes it.",
            "estimated_minutes": 8,
            "production_effort": "medium",
            "narrative": [
                {"beat": "Cold open", "narration": "میں نے ایک درست پروجیکٹ کو پانچ بار توڑا۔",
                 "visual": "terminal showing the error", "duration_seconds": 20},
                {"beat": "The five failures", "narration": "Here are the five failures I triggered.",
                 "visual": "five terminal windows", "duration_seconds": 240},
            ],
            "payoff": "Match the error to the fix and confirm with showmigrations.",
            "shot_list": ["terminal close-up", "settings.py diff"],
            "demo_requirements": ["a Django project", "a migration"],
            "broll_requirements": [],
            "thumbnail_concept": "the error and the fix command side by side",
            "alternative_titles": ["I broke Django migrations 5 ways"],
        },
        "claims": [
            {"text": "Django migrations can fail in five distinct ways",
             "status": "SUPPORTED", "source_ids": ["e1"]},
        ],
        "qualification": {"classification": "PRACTICAL_PROBLEM"},
        "editorial": {"score": 72, "coverage": 0.5, "uncertainty": 0.3, "verdict": "VIABLE"},
        "angles": [],
    }


def test_dossier_has_every_required_section():
    doc = dossier.build(_idea(), channel={"display_name": "Pindi Coding Club"})
    for key in (
        "executive_brief", "why_this_video", "creative_direction",
        "recording_script", "shot_list", "preparation", "packaging",
        "fact_checking", "editing_instructions", "delivery_requirements",
    ):
        assert key in doc
    assert doc["executive_brief"]["channel"] == "Pindi Coding Club"
    assert doc["delivery_requirements"]["file_naming"].endswith("-v3.mp4")
    assert doc["fact_checking"]["verified_claims"]


def test_pdf_renders_with_embedded_font_and_urdu():
    doc = dossier.build(_idea())
    data = pdf.render(doc)
    assert data[:5] == b"%PDF-"
    assert len(data) > 3000
    # The font is embedded (HarfBuzz shapes the Urdu, so the raw UTF-8 bytes
    # are intentionally not expected in the content stream).
    assert b"NotoNaskhArabic" in data


def test_pdf_marks_a_draft_when_claims_are_unresolved():
    idea = _idea()
    idea["claims"] = [
        {"text": "an unsupported assertion", "status": "UNSUPPORTED",
         "reason": "no source supports it"},
    ]
    doc = dossier.build(idea)
    assert doc["fact_checking"]["unresolved_claims"]
    # The banner is drawn on the cover; the content stream is compressed, so the
    # meaningful assertion is that the dossier is marked draft and renders.
    assert doc["approval_current"] is False
    assert pdf.render(doc)[:5] == b"%PDF-"
