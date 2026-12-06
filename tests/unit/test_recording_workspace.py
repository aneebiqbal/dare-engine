"""Recording workspace (round 4 contract #6), production PDFs and the
publishing package. Agent I.

Every export is built from the saved script version: the tests patch every
model entry point to raise and assert that rendering never reaches one.
"""
import copy
import json
import pathlib
import re
import sys

import pytest
from fastapi import HTTPException

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "api"))
sys.path.insert(0, str(ROOT / "tests" / "unit"))

from app import dossier, ideas, pdf, production, recording  # noqa: E402
from r4i_fixtures import idea_from_fixture, urdu_idea  # noqa: E402


def _pages(data: bytes) -> int:
    return len(re.findall(rb"/Type\s*/Page\b", data))


# ------------------------------------------------------------- scenes

def test_contract5_scenes_are_read_verbatim_from_the_saved_script():
    idea = idea_from_fixture()
    source, scenes = recording.normalize_scenes(idea["script"])
    assert source == "scenes"
    assert [s["n"] for s in scenes] == [1, 2, 3, 4, 5]
    first = scenes[0]
    assert first["say"] == idea["script"]["scenes"][0]["say"]
    assert first["camera"] == "Medium close-up, eye level"
    assert first["sound_cue"] == "record-scratch on the last word"
    assert [s["start_s"] for s in scenes] == [0, 12, 32, 62, 107]
    assert scenes[4]["depends_on_real_result"] is True
    assert "do not script it" in scenes[4]["result_placeholder"]


def test_older_script_falls_back_to_narrative_beats():
    script = copy.deepcopy(idea_from_fixture()["script"])
    script.pop("scenes")
    source, scenes = recording.normalize_scenes(script)
    assert source == "narrative"
    assert scenes[0]["purpose"] == "Cold open"
    assert scenes[0]["say"] == ["I gave an AI editor my raw footage and exactly one rule.", "Make it funny."]
    assert scenes[0]["show"] == "Talking head, raw timeline visible behind"
    assert scenes[0]["camera"] == "" and scenes[0]["edit"] == ""


def test_missing_duration_is_estimated_and_labelled():
    script = {"scenes": [{"say": ["one two three four five six seven eight nine ten"]}]}
    _src, scenes = recording.normalize_scenes(script)
    assert scenes[0]["duration_estimated"] is True
    assert scenes[0]["duration_s"] == 4


def test_urdu_sentences_split_on_the_urdu_full_stop():
    assert recording.sentences("پہلا جملہ۔ دوسرا جملہ۔") == ["پہلا جملہ۔", "دوسرا جملہ۔"]


def test_scene_brief_never_guesses_prep_onto_a_scene():
    _src, scenes = recording.normalize_scenes(idea_from_fixture()["script"])
    brief = recording.scene_brief(scenes[0])
    assert brief["prepare"] == ["Capture B-roll: sticky note close-up"]
    # The matched shot equals the scene's own "show" note, so it is not an extra asset.
    assert brief["assets"] == ["sticky note close-up"]
    assert "Sound: record-scratch on the last word" in brief["editing"]
    verdict = recording.scene_brief(scenes[4])
    assert verdict["prepare"][0].startswith("Run it for real first")


# ---------------------------------------------------------- progress

def test_workspace_counts_genuine_progress_and_marks_changed_scenes_stale():
    idea = idea_from_fixture()
    _src, scenes = recording.normalize_scenes(idea["script"])
    states = {
        1: {"status": "recorded", "scene_fingerprint": scenes[0]["fingerprint"], "script_version": 2},
        2: {"status": "skipped", "scene_fingerprint": scenes[1]["fingerprint"], "script_version": 2},
        3: {"status": "recorded", "scene_fingerprint": "an-older-version", "script_version": 1},
    }
    takes = [{"id": "t1", "scene_n": 1, "scene_fingerprint": scenes[0]["fingerprint"], "script_version": 2},
             {"id": "t2", "scene_n": 3, "scene_fingerprint": "an-older-version", "script_version": 1}]
    ws = recording.workspace(idea, states, takes)
    assert ws["source"] == "scenes" and ws["script_version"] == 2
    p = ws["progress"]
    assert (p["recorded"], p["skipped"], p["todo"], p["stale"], p["total"]) == (1, 1, 3, 1, 5)
    assert p["percent"] == 40 and p["takes"] == 2
    assert p["recorded_seconds"] == 12
    s3 = ws["scenes"][2]["progress"]
    assert s3["status"] == "todo" and s3["stale"] is True and s3["stored_status"] == "recorded"
    assert s3["takes"][0]["stale"] is True
    assert ws["current_scene"] == 3


def test_a_scene_edit_note_change_does_not_invalidate_a_recorded_take():
    a = recording.normalize_scenes(idea_from_fixture()["script"])[1][0]
    script = copy.deepcopy(idea_from_fixture()["script"])
    script["scenes"][0]["edit"] = "a different edit note"
    script["scenes"][0]["sound_cue"] = "a different sound"
    b = recording.normalize_scenes(script)[1][0]
    assert a["fingerprint"] == b["fingerprint"]
    script["scenes"][0]["say"][0] = "I handed an AI editor my raw footage."
    c = recording.normalize_scenes(script)[1][0]
    assert c["fingerprint"] != a["fingerprint"]


def test_validate_action():
    _src, scenes = recording.normalize_scenes(idea_from_fixture()["script"])
    assert recording.validate_action({"scene": 2, "action": "mark_recorded"}, scenes, set()) == {
        "action": "mark_recorded", "scene": 2}
    assert recording.validate_action({"scene": "1", "action": "note", "note": "  x "}, scenes, set())["note"] == "x"
    for bad in ({"scene": 9, "action": "skip"}, {"scene": 1, "action": "delete"},
                {"scene": "x", "action": "skip"}, {"scene": 1, "action": "note", "note": 5},
                {"scene": 1, "action": "select_take", "take_id": "not-mine"}):
        with pytest.raises(ValueError):
            recording.validate_action(bad, scenes, {"t1"})


class _Cur:
    def __init__(self, log):
        self.log = log

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def execute(self, sql, params=None):
        self.log.append((sql, params))


class _Conn(_Cur):
    def cursor(self):
        return _Cur(self.log)


class _Req:
    app = type("A", (), {"routes": []})()


def test_mark_recorded_persists_the_scene_fingerprint_and_ticks_the_board(monkeypatch):
    idea = idea_from_fixture()
    log = []
    monkeypatch.setattr(recording, "_load", lambda r, i, v=None: ({"id": "u1"}, idea))
    monkeypatch.setattr(recording, "_takes", lambda i: [])
    monkeypatch.setattr(recording, "_states", lambda i: {})
    monkeypatch.setattr(recording.db, "session", lambda: _Conn(log))
    monkeypatch.setattr(recording, "audit", lambda *a, **k: None)
    monkeypatch.setattr(ideas, "_invalidate_dashboard", lambda *a: None)
    monkeypatch.setattr(ideas, "get_idea", lambda i: idea)
    recording.post_recording(idea["id"], _Req(), {"scene": 2, "action": "mark_recorded"})
    upsert, params = log[0]
    assert "INSERT INTO recording_scene_state" in upsert and "ON CONFLICT" in upsert
    scene2 = recording.normalize_scenes(idea["script"])[1][1]
    assert params[2] == "recorded" and scene2["fingerprint"] in params
    tick_sql, tick_params = log[1]
    assert "checklist = coalesce(checklist" in tick_sql
    key = production.scene_key(2, idea["script"]["narrative"][1])
    assert json.loads(tick_params[0]) == {key: True}
    with pytest.raises(HTTPException) as exc:
        recording.post_recording(idea["id"], _Req(), {"scene": 99, "action": "skip"})
    assert exc.value.status_code == 422


def test_scene_rewrite_capability_follows_the_registered_routes():
    class Route:
        def __init__(self, path, methods):
            self.path, self.methods = path, methods

    class R:
        app = type("A", (), {"routes": [Route("/me/scripts/{script_id}/scenes/{n}/rewrite", {"POST"})]})()

    assert recording.capabilities(R()) == {"rewrite": True, "simplify": False}
    assert recording.capabilities(_Req()) == {"rewrite": False, "simplify": False}


# ------------------------------------------------------------- PDFs

@pytest.fixture
def no_models(monkeypatch):
    """Every model entry point raises: an export that called one would fail."""
    from app import ai, scripts, script_studio

    def boom(*a, **k):
        raise AssertionError("a model was called during export")

    monkeypatch.setattr(ai, "run_ai", boom)
    for name in ("generate_script", "generate_full_script", "generate_package", "fill_package"):
        monkeypatch.setattr(scripts, name, boom)
    for name in ("rewrite_beat", "improve_hook"):
        if hasattr(script_studio, name):
            monkeypatch.setattr(script_studio, name, boom)
    return boom


@pytest.mark.parametrize("make", [idea_from_fixture, urdu_idea])
@pytest.mark.parametrize("kind", ["book", "recording", "editing"])
def test_every_pdf_kind_renders_without_any_model_call(no_models, make, kind):
    idea = make()
    before = json.dumps(idea, sort_keys=True, ensure_ascii=False)
    doc = dossier.build(idea, channel={"display_name": "Breakthrough Pulse"})
    data = pdf.render(doc, kind=kind)
    assert data[:5] == b"%PDF-"
    assert b"NotoNaskhArabic" in data
    assert _pages(data) >= (5 if kind == "book" else 1)
    # The saved script is printed, never mutated.
    assert json.dumps(idea, sort_keys=True, ensure_ascii=False) == before


def test_pdf_route_exports_the_exact_saved_version_without_models(monkeypatch, no_models):
    idea = idea_from_fixture()
    seen = {}
    monkeypatch.setattr(recording, "_load", lambda r, i, v=None: ({"id": "u1"}, idea))
    monkeypatch.setattr(ideas, "_production_context", lambda u, i: (None, None, []))
    monkeypatch.setattr(recording, "_states", lambda i: {})
    monkeypatch.setattr(recording, "_takes", lambda i: [])
    monkeypatch.setattr(recording, "_latest_assembly", lambda i: None)
    monkeypatch.setattr(recording, "audit", lambda *a, **k: None)
    real = pdf.render

    def spy(doc, **kw):
        seen["doc"], seen["kw"] = doc, kw
        return real(doc, **kw)

    monkeypatch.setattr(pdf, "render", spy)
    for kind in ("book", "recording", "editing"):
        res = recording.script_pdf(idea["id"], _Req(), kind=kind)
        assert res.media_type == "application/pdf"
        assert res.headers["X-Clipdesk-Script-Version"] == "2"
        assert f"-v2.pdf" in res.headers["Content-Disposition"]
        assert seen["kw"]["kind"] == kind
        assert seen["doc"]["scenes"][0]["say"] == idea["script"]["scenes"][0]["say"]
    with pytest.raises(HTTPException) as exc:
        recording.script_pdf(idea["id"], _Req(), kind="poster")
    assert exc.value.status_code == 422


def test_an_older_saved_version_is_exported_from_its_own_row(monkeypatch):
    idea = idea_from_fixture()
    v1 = copy.deepcopy(idea["script"])
    v1.pop("scenes")
    v1["hook"] = "The version-one hook."

    class Req:
        pass

    monkeypatch.setattr(ideas, "load_for_viewer", lambda r, i: ({"id": "u1"}, copy.deepcopy(idea)))
    monkeypatch.setattr(recording.db, "read", lambda sql, params: [(v1, [])])
    _user, loaded = recording._load(Req(), idea["id"], 1)
    assert loaded["current_version"] == 1
    assert loaded["script"]["hook"] == "The version-one hook."
    assert recording.normalize_scenes(loaded["script"])[0] == "narrative"


def test_bidi_base_direction_for_urdu_lines_that_open_in_english():
    line = "AI کو ایک جملہ ملا، مجھے ایک شام۔"
    assert pdf.is_rtl(line)
    assert pdf.bidi_text(line).startswith("‏")
    assert pdf.bidi_text("Same ten minutes of footage.") == "Same ten minutes of footage."
    assert pdf.is_rtl("میں نے Django") and not pdf.is_rtl("Django میں")


def test_dossier_carries_scenes_creative_fields_and_packaging_alternatives():
    doc = dossier.build(idea_from_fixture())
    assert doc["scene_source"] == "scenes" and len(doc["scenes"]) == 5
    assert doc["concept_direction"]["mechanism"] == "head-to-head challenge"
    assert doc["concept_direction"]["production_effort"]["level"] == "easy"
    assert [a["title"] for a in doc["packaging"]["alternatives"]][0].startswith("I gave an AI")
    assert doc["packaging"]["alternatives"][0]["text"] == "WHO'S FUNNIER?"
    assert doc["equipment"]["resources"] == ["an AI video editor with a free tier",
                                            "10 minutes of your own raw footage"]


# --------------------------------------------------------- publishing

def test_publishing_package_comes_from_the_saved_script_and_never_posts():
    idea = idea_from_fixture()
    doc = dossier.build(idea)
    pkg = recording.publishing_package(idea, doc)
    assert pkg["title"] == idea["title"]
    assert pkg["description"] == idea["script"]["publishing_description"]
    assert pkg["description_saved"] is True
    assert pkg["chapters"]["valid"] is True
    assert pkg["chapters"]["text"].splitlines()[0] == "0:00 Cold open — the rule"
    assert "Chapters\n0:00 Cold open" in pkg["description_with_chapters"]
    assert "https://example.test/ai-editor-release-notes" in pkg["description_with_chapters"]
    assert len(pkg["packaging_alternatives"]) == 3
    assert "not performed" in pkg["posting"]
    text = recording.publishing_text(pkg)
    assert text.startswith("TITLE\n" + idea["title"])
    assert "FACT CHECK\nready" in text


# ---------------------------------------------------------- assembly

def test_assembly_plan_snapshots_scenes_takes_and_choices(monkeypatch):
    idea = idea_from_fixture()
    monkeypatch.setattr(recording.db, "read", lambda sql, params: [("r1", "recordings/u/take-r1.mp4")])
    plan = recording.assembly_plan(
        idea, {1: {"status": "recorded", "selected_take_id": "t1"}, 4: {"status": "skipped"}},
        [{"id": "t1", "scene_n": 1, "recording_id": "r1", "filename": "a.mp4"},
         {"id": "t2", "scene_n": 2, "recording_id": None}])
    assert plan["script_version"] == 2 and plan["source"] == "scenes"
    assert plan["takes"] == [{"id": "t1", "scene_n": 1, "filename": "a.mp4",
                              "storage_key": "recordings/u/take-r1.mp4", "duration_seconds": None,
                              "scene_fingerprint": None}]
    assert plan["selected"] == {"1": "t1"} and plan["skipped"] == [4]
    assert plan["scenes"][2]["aliases"] == ["Watching the AI work"]
    with pytest.raises(ValueError):
        recording.assembly_plan(idea, {}, [])
