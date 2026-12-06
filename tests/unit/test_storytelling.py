"""Story treatment and production book: schema, separation, flags, real PDFs."""
import contextlib
import pathlib
import re
import sys

import jsonschema
import pytest

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "api"))
sys.path.insert(0, str(ROOT / "shared"))

from app import ideas, production_book, storytelling  # noqa: E402

IDEA_ID = "11111111-1111-4111-8111-111111111111"
USER_ID = "22222222-2222-4222-8222-222222222222"


def _idea(status: str = "PROPOSED_EXPERIMENT", narration: str | None = None) -> dict:
    hook = "Here is the exact migration error and the one command that fixes it."
    beats = [
        {"beat": "Cold open", "point": "the exact error", "visual": "terminal showing the error",
         "narration": narration or hook, "duration_seconds": 20},
        {"beat": "The five failures", "point": "five distinct failures",
         "visual": "five terminal windows", "duration_seconds": 240},
        {"beat": "The fixes", "point": "each fix mapped to its error",
         "visual": "a five-row table", "duration_seconds": 180},
        {"beat": "The close", "point": "match the error to the fix",
         "visual": "the command and the table", "duration_seconds": 40},
    ]
    return {
        "id": IDEA_ID, "topic_id": "33333333-3333-4333-8333-333333333333",
        "title": "I broke Django migrations 5 ways and fixed each one",
        "angle": "deliberately trigger five failures and fix each",
        "audience": "Urdu-speaking beginners",
        "why_now": "the error is repeating across beginner projects",
        "hook": hook, "promise": "match any migration error to a fix",
        "platform": "youtube_long", "language": "en",
        "sources": ["https://example.test/a"],
        "concept": {
            "audience_problem": "beginners hit the same migration error repeatedly",
            "premise": "tutorials only show a clean migration",
            "demonstration": "trigger five failures and fix each on camera",
            "visible_result": "a five-row table of error, cause and fix",
            "viewer_transformation": "the viewer can read any migration error",
            "unique_contribution": "breaks a working project five times, in Urdu",
            "why_keep_watching": "each failure is a different command",
            "experiment_status": status,
        },
        "script": {
            "hook": hook, "estimated_minutes": 8, "production_effort": "medium",
            "narrative": beats, "payoff": "Match the error to the fix.",
            "recording_prep": ["Reset the database", "Open the terminal"],
            "thumbnail_concept": "the error and the fix command side by side",
            "alternative_titles": ["I broke Django migrations 5 ways"],
        },
        "claims": [{
            "text": "Django migrations can fail in five distinct ways",
            "status": "SUPPORTED", "source_ids": ["e1"],
        }],
        "current_version": 3, "approved_version": None,
        "approval_fingerprint": None, "status": "candidate",
    }


def _model_payload(narration: str | None = None) -> dict:
    def scene(n, purpose, dur, show, camera, broll, editing, sound, transition):
        return {
            "number": n, "purpose": purpose, "duration_seconds": dur,
            "narration": narration or f"Scene {n} spoken line, short and sayable.",
            "show": show, "camera": camera, "broll": broll, "editing": editing,
            "sound": sound, "transition": transition,
        }
    return {
        "creative_direction": "A warm, practical walk through one broken project.",
        "premise": "Tutorials show a clean migration; this breaks one on purpose.",
        "viewer_promise": "The viewer can match any migration error to a fix.",
        "tone": "warm and practical",
        "title_options": [
            {"title": "I broke Django migrations 5 ways",
             "thumbnail": "the red traceback beside the fix command",
             "composition": "split frame", "focal_point": "the traceback",
             "contrast": "red error, green command", "text": "5 breaks",
             "curiosity": "which break is the one you are hitting?"},
            {"title": "The one command that fixes the migration error",
             "thumbnail": "the terminal with the fix command",
             "composition": "centred terminal", "focal_point": "the command",
             "contrast": "dark terminal, bright command",
             "curiosity": "why one command is enough"},
            {"title": "Five migration failures, each fixed on camera",
             "thumbnail": "a five-row table of error and fix",
             "composition": "table filling the frame", "focal_point": "the fifth row",
             "contrast": "red and green rows",
             "curiosity": "what the fifth failure teaches"},
        ],
        "humor_beats": ["the deliberate break is played straight"],
        "twist_beat": "the error the creator expected is not the one that fires.",
        "scenes": [
            scene(1, "Hook the viewer on the exact error", 20,
                  "the terminal showing the error", "close-up of the traceback",
                  "none", "cut on the first line", "keyboard", "match cut to the fix"),
            scene(2, "Show the five failures", 240, "five terminal windows",
                  "wide then five close-ups", "none", "one cut per failure",
                  "a beat between failures", "jump cut to the table"),
            scene(3, "Map each fix", 180, "a five-row table", "slow pan down the table",
                  "the commands", "hold on the fifth row", "quiet", "fade to the close"),
            scene(4, "Land the payoff", 40, "the command and the table",
                  "static wide", "none", "end on the table", "resolve", "end card"),
        ],
        "publishing_description": "Five migration failures, each fixed on camera in one pass.",
        "shorts": [{"title": "The one-command fix", "hook": "One command.",
                    "script": "Here is the exact migration error and the one command that fixes it."}],
        "production": {
            "equipment": ["a terminal"], "software": ["django"],
            "preparation": ["reset the database"],
            "editing_plan": ["cut on the demonstration"],
            "shot_list": ["terminal close-up"],
        },
    }


def _treatment_row(payload: dict, version: int = 3) -> dict:
    return {"id": "99999999-9999-4999-8999-999999999999", "version": version,
            "payload": payload, "fallback": False, "source": "model",
            "model_error": None}


def _pages(data: bytes) -> list:
    return re.findall(rb"/Type\s*/Page\b", data)


# ------------------------------------------------------------------- schema

def test_treatment_schema_is_strict_and_assembled_payload_validates():
    idea = _idea()
    payload = storytelling.assemble_treatment(_model_payload(), idea, [])
    jsonschema.validate(payload, storytelling.TREATMENT_SCHEMA)
    assert len(payload["title_options"]) == 3
    assert len(payload["scenes"]) == 4
    # Strict: an unknown key is rejected rather than silently carried.
    with pytest.raises(jsonschema.ValidationError):
        jsonschema.validate({**payload, "mood": "dark"}, storytelling.TREATMENT_SCHEMA)


def test_derived_treatment_carries_the_same_structure():
    payload = storytelling.derived_treatment(_idea())
    assert payload["fallback"] is True
    assert payload["source"] == "derived_structure"
    assert len(payload["scenes"]) >= 4
    assert set(payload) >= set(storytelling.TREATMENT_SCHEMA["properties"]) | {
        "source", "fallback", "model_error"}
    # It copies the stored spoken lines instead of inventing new ones.
    assert payload["scenes"][0]["narration"] == _idea()["script"]["narrative"][0]["narration"]


# ------------------------------------------------------- narration vs production

def test_narration_and_production_instructions_are_separate():
    idea = _idea()
    payload = storytelling.assemble_treatment(_model_payload(), idea, [])
    for scene in payload["scenes"]:
        # The spoken body is short; production notes are their own fields.
        assert len(scene["narration"].split()) <= 40
        assert scene["camera"] and scene["editing"] and scene["sound"]
        assert scene["narration"] not in scene["camera"] + scene["editing"]
    book = production_book.build_book(idea, _treatment_row(payload))
    spoken = book["narration"]["scenes"][0]
    assert set(spoken) == {"number", "narration", "duration_seconds"}
    recorded = book["scenes"][0]
    assert "narration" not in recorded
    assert set(recorded) == {
        "number", "purpose", "duration_seconds", "show", "camera", "broll",
        "editing", "sound", "transition", "depends_on_result"}
    # The PDF keeps the two apart: narration is printed before the directions.
    assert production_book.BOOK_SECTIONS.index("Narration") < \
        production_book.BOOK_SECTIONS.index("Scene-by-scene recording")


# ------------------------------------------------------------ narration reuse

def test_treatment_reuses_the_script_narration_instead_of_rewriting_it():
    """The spoken lines already exist in the script.

    Asking the treatment model to write them again made the call ~99 s p50 for
    text the script writer had already produced.
    """
    idea = _idea(narration="The script's own spoken line, already recorded.")
    payload = storytelling.assemble_treatment(
        _model_payload("a completely different rewrite of the same beat"), idea, [])
    assert payload["scenes"][0]["narration"].startswith("The script's own spoken line")
    scene_schema = storytelling.TREATMENT_SCHEMA["properties"]["scenes"]["items"]
    assert "narration" not in scene_schema["required"]


# ------------------------------------------------------------ invented results

def test_invented_results_are_flagged_and_marked():
    spoken = "I broke five migrations and three of them failed."
    idea = _idea(narration=spoken)
    payload = storytelling.assemble_treatment(_model_payload(spoken), idea, [])
    assert payload["scenes"][0]["depends_on_result"] is True
    assert payload["invented_result_flags"], "an unrun result must be flagged"
    assert payload["depends_on_result"]
    reasons = " ".join(f["reason"] for f in payload["invented_result_flags"])
    assert "result" in reasons or "experience" in reasons


def test_supported_outcome_is_not_flagged_as_invented():
    spoken = "I broke five migrations and three of them failed."
    idea = _idea(status="VERIFIED_COMPLETED_EXPERIMENT", narration=spoken)
    assert storytelling.result_flags(spoken, idea, []) == []
    payload = storytelling.assemble_treatment(_model_payload(spoken), idea, [])
    assert payload["invented_result_flags"] == []
    assert all(not s["depends_on_result"] for s in payload["scenes"])


# --------------------------------------------------------------- model failure

def test_model_failure_surfaces_a_fallback(monkeypatch):
    idea = _idea()
    monkeypatch.setattr(storytelling, "run_ai", lambda *a, **k: (None, True))
    payload, meta = storytelling.generate_treatment({"id": USER_ID}, idea, [])
    assert meta["fallback"] is True and meta["source"] == "derived_structure"
    assert meta["model_error"]
    assert payload["fallback"] is True
    assert payload["scenes"], "the fallback still carries a structural scene plan"


def test_invalid_model_reply_is_not_labelled_a_treatment(monkeypatch):
    idea = _idea()
    monkeypatch.setattr(storytelling, "run_ai",
                        lambda *a, **k: ({"creative_direction": "thin"}, False))
    payload, meta = storytelling.generate_treatment({"id": USER_ID}, idea, [])
    assert meta["fallback"] is True
    assert "did not match the contract" in meta["model_error"]


# ------------------------------------------------------------------------ PDF

def test_pdf_renders_for_a_synthetic_idea():
    idea = _idea()
    payload = storytelling.assemble_treatment(_model_payload(), idea, [])
    book = production_book.build_book(idea, _treatment_row(payload))
    for mode in ("book", "script", "handoff"):
        data = production_book.render_book(book, mode)
        assert data[:5] == b"%PDF-"
        assert b"NotoNaskhArabic" in data
        assert len(_pages(data)) > 0
        assert len(data) > 3000


def test_urdu_narration_is_shaped_and_renders():
    idea = _idea()
    payload = storytelling.assemble_treatment(_model_payload(), idea, [])
    payload["scenes"][1]["narration"] = "میں نے ایک درست پروجیکٹ کو پانچ بار توڑا۔"
    book = production_book.build_book(idea, _treatment_row(payload))
    data = production_book.render_book(book, "book")
    assert data[:5] == b"%PDF-"
    assert len(_pages(data)) > 0


def test_book_binds_the_exact_version_and_marks_draft():
    idea = _idea()
    payload = storytelling.assemble_treatment(_model_payload(), idea, [])
    book = production_book.build_book(idea, _treatment_row(payload, version=3))
    assert book["version"] == 3
    assert book["treatment_id"] == "99999999-9999-4999-8999-999999999999"
    assert book["draft"] is True and book["approved"] is False
    # An approved idea with a non-fallback treatment is not a draft.
    approved = _idea()
    approved["approved_version"] = 3
    approved["approval_fingerprint"] = ideas.script_fingerprint(approved["script"])
    ok = production_book.build_book(approved, _treatment_row(payload, version=3))
    assert ok["approved"] is True and ok["draft"] is False


def test_book_without_a_treatment_is_marked_derived():
    book = production_book.build_book(_idea(), None)
    assert book["derived"] is True and book["draft"] is True
    assert book["version"] is None
    data = production_book.render_book(book, "book")
    assert data[:5] == b"%PDF-"


# -------------------------------------------------------------------- endpoint

class _Request:
    pass


def test_endpoint_persists_a_new_version(monkeypatch):
    idea = _idea()
    user = {"id": USER_ID, "role": "creator"}
    monkeypatch.setattr(storytelling.ideas, "load_for_viewer",
                        lambda request, idea_id: (user, idea))
    monkeypatch.setattr(storytelling.ideas, "_production_context",
                        lambda user, idea: (None, None, []))
    monkeypatch.setattr(storytelling, "run_ai",
                        lambda *a, **k: (_model_payload(), False))
    monkeypatch.setattr(storytelling, "audit", lambda *a, **k: None)
    saved = {}

    class _Cur:
        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

        def execute(self, sql, params):
            saved["sql"] = sql
            saved["params"] = params

        def fetchone(self):
            return ("tid-1", 2)

    class _Conn:
        def cursor(self):
            return _Cur()

    @contextlib.contextmanager
    def _session(*args, **kwargs):
        yield _Conn()

    monkeypatch.setattr(storytelling.db, "session", _session)
    out = storytelling.story_treatment(_Request(), {"idea_id": IDEA_ID})
    assert out["version"] == 2 and out["fallback"] is False
    assert out["treatment_id"] == "tid-1"
    assert "INSERT INTO story_treatments" in saved["sql"]
