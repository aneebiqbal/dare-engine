"""Production dossier + PDF: real rendering, Urdu RTL, version binding."""
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "api"))
sys.path.insert(0, str(ROOT / "shared"))

from app import dossier, pdf, production  # noqa: E402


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


def test_spoken_script_is_separate_from_recording_directions():
    idea = _idea()
    idea["script"]["narrative"][0]["on_screen"] = "migrate --fake"
    idea["script"]["recording_prep"] = ["Reset the database", "Open the terminal"]
    idea["script"]["publishing_description"] = (
        "Five migration failures, each fixed on camera in one pass."
    )
    idea["script"]["shorts"] = [{
        "title": "The one-command fix", "hook": "One command.",
        "from_beat": "The five failures",
        "script": "Here are the five failures I triggered.",
    }]
    idea["script"]["thumbnail_concepts"] = [{
        "title": idea["title"],
        "concept": "error beside the fix",
        "composition": "split frame",
        "focal_point": "the red traceback",
        "contrast": "red error, green command",
        "text": "5 breaks",
    }]
    idea["concept"]["why_keep_watching"] = "each failure is a different command"
    idea["claims"].append({
        "text": "an unresolved assertion", "status": "UNSUPPORTED",
        "reason": "no source", "source_ids": ["e2"],
    })
    doc = dossier.build(idea, channel={"display_name": "Pindi Coding Club"})
    line = doc["spoken_script"]["lines"][0]
    scene = doc["recording_directions"]["scenes"][0]
    assert set(line) == {"beat", "narration", "duration_seconds"}
    assert "narration" not in scene
    assert line["narration"].startswith("میں نے")
    assert scene["visual"] == "terminal showing the error"
    assert scene["on_screen"] == "migrate --fake"
    assert doc["preparation"]["recording_prep"] == ["Reset the database", "Open the terminal"]
    assert doc["preparation"]["setup_checklist"] == list(production.SETUP_ITEMS)
    assert doc["packaging"]["description_saved"] is True
    assert doc["packaging"]["description_draft"].startswith("Five migration")
    assert "Also in this video" not in doc["packaging"]["description_draft"]
    assert doc["packaging"]["shorts"][0]["script"] == "Here are the five failures I triggered."
    assert doc["packaging"]["thumbnails"][0]["focal_point"] == "the red traceback"
    assert doc["packaging"]["thumbnails"][0]["contrast"] == "red error, green command"
    assert doc["executive_brief"]["why_continue"] == "each failure is a different command"
    assert doc["executive_brief"]["why_click"] == idea["concept"]["premise"]
    assert doc["executive_brief"]["audience"] == "Urdu-speaking beginners"
    assert doc["fact_checking"]["unresolved_claims"][0]["source_ids"] == ["e2"]
    assert "visual" not in pdf.spoken_lines(doc)[0]
    assert "narration" not in pdf.direction_scenes(doc)[0]
    data = pdf.render(doc)
    assert data[:5] == b"%PDF-"
    assert len(re_pages(data)) >= 5


def re_pages(data: bytes) -> list:
    import re
    return re.findall(rb"/Type\s*/Page\b", data)


def test_missing_publishing_description_stays_labelled_as_a_draft():
    doc = dossier.build(_idea())
    assert doc["packaging"]["description_saved"] is False
    assert "Also in this video" in doc["packaging"]["description_draft"]
    assert doc["editing_instructions"]["shorts"] == "No Short is saved on this script version."


def test_old_dossier_is_split_without_rewriting_words():
    legacy = {"recording_script": {"beats": [{
        "beat": "Open", "narration": "Say this.", "visual": "Close-up of the error",
        "duration_seconds": 10, "on_screen": "ERROR",
    }], "hook": "Say this.", "payoff": "Done."}}
    assert pdf.spoken_lines(legacy) == [{
        "beat": "Open", "narration": "Say this.", "duration_seconds": 10,
    }]
    scene = pdf.direction_scenes(legacy)[0]
    assert scene["visual"] == "Close-up of the error"
    assert scene["on_screen"] == "ERROR"
    assert "narration" not in scene


def test_one_thumbnail_is_not_copied_onto_other_titles():
    rows = pdf._title_rows({
        "title": "Primary title here",
        "alternative_titles": ["Another title here", "A third title here"],
        "thumbnail_concept": "the error beside the fix",
        "thumbnails": [{"title": "Primary title here", "concept": "the error beside the fix"}],
    })
    assert [row[2] for row in rows] == ["the error beside the fix", "—", "—"]
    paired = pdf._title_rows({
        "title": "Primary title here",
        "alternative_titles": ["Another title here"],
        "thumbnail_concept": "ignored when each title has its own",
        "thumbnails": [
            {"title": "Primary title here", "concept": "red traceback",
             "composition": "split frame", "focal_point": "the command"},
            {"title": "Another title here", "concept": "green terminal"},
        ],
    })
    assert [row[2] for row in paired] == ["red traceback", "green terminal"]


def test_pdf_section_order_puts_speech_before_cameras():
    assert pdf.SECTIONS.index("Spoken script") < pdf.SECTIONS.index("Scene-by-scene recording")
    # round4/I: the production book's sections.
    for name in ("Creative direction", "Titles and thumbnails", "Equipment and preparation",
                 "Editing plan", "Potential Shorts", "Publishing", "Fact checking",
                 "Original sources"):
        assert name in pdf.SECTIONS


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
