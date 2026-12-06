"""Creative memory (contract #2): explicit signals only, bounded weights,
relevant bounded retrieval, and the learned preference reaching ideation."""
import datetime
import pathlib
import sys

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "api"))
sys.path.insert(0, str(ROOT / "shared"))

from app import creative_memory as cm  # noqa: E402

IDEA = {"id": "11111111-2222-3333-4444-555555555555", "title": "Can Magic Mask track a cat?",
        "channel_id": None,
        "concept": {"archetype": "torture_test", "effort": "heavy",
                    "humor_mechanism": "absurd escalation", "mechanism": "stress test"},
        "production_effort": {"level": "hard", "why": "needs a moving cat on cue"}}


def test_contract_signal_vocabulary():
    assert set(cm.SIGNALS) == {
        "more_like_this", "less_technical", "funnier", "more_surprising", "easier_to_record",
        "too_generic", "too_difficult", "different_direction", "not_my_audience", "liked",
        "rejected", "archived", "selected_title", "selected_thumbnail", "script_edited",
        "recorded", "published"}
    assert set(cm.CONTRACT_KINDS) == {"liked_pattern", "rejected_pattern", "preference",
                                      "audience_question", "production_note", "open_opportunity"}
    assert {s for s, _ in cm.FEEDBACK_ACTIONS} <= set(cm.SIGNALS)


def test_features_capture_why():
    f = cm.features(IDEA)
    assert f["mechanism"] == "stress test" and f["format"] == "torture_test"
    assert f["humor"] == "absurd escalation" and f["effort"] == "hard"
    assert f["effort_why"] == "needs a moving cat on cue"


def test_each_signal_learns_its_reason():
    plan = cm.plan_learning("funnier", IDEA)
    assert plan["deltas"]["tone:humor"] > 0 and plan["deltas"]["humor:absurd_escalation"] > 0
    assert plan["items"][0]["kind"] == "preference"
    plan = cm.plan_learning("too_difficult", IDEA, "I don't own a cat")
    assert plan["deltas"]["effort:hard"] < 0
    assert "needs a moving cat on cue" in plan["items"][0]["text"]
    assert "I don't own a cat" in plan["items"][0]["text"]
    plan = cm.plan_learning("more_like_this", IDEA)
    assert plan["deltas"]["format:torture_test"] > 0
    assert "torture test" in plan["items"][0]["text"]


def test_no_learning_without_something_to_learn():
    assert cm.plan_learning("script_edited", IDEA)["learned"] is False
    assert cm.plan_learning("selected_thumbnail", IDEA)["learned"] is False
    assert cm.plan_learning("script_edited", IDEA, "shorter intro")["learned"] is True
    with pytest.raises(ValueError):
        cm.plan_learning("ignored_for_a_week", IDEA)


def test_archive_is_remembered_but_not_a_dislike():
    plan = cm.plan_learning("archived", IDEA)
    assert plan["deltas"] == {} and plan["items"][0]["kind"] == "rejected_pattern"


def test_weights_are_clamped_capped_and_decay():
    w = {}
    for _ in range(20):
        w = cm.apply_deltas(w, {"tone:humor": 0.3})
    assert w["tone:humor"] == 1.0
    many = cm.apply_deltas({}, {f"topic:{i}": 0.1 + i / 1000 for i in range(100)})
    assert len(many) == cm.MAX_WEIGHTS
    past = datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(days=cm.HALF_LIFE_DAYS)
    assert cm.decay({"tone:humor": 0.8}, past)["tone:humor"] == pytest.approx(0.4, abs=0.01)


def _item(kind, text, weight=0.7, topic=None, days=0):
    at = datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(days=days)
    return {"kind": kind, "text": text, "weight": weight, "topic": topic,
            "source": "signal:x", "updated_at": at.isoformat()}


def test_retrieval_is_bounded_and_relevant():
    items = [_item("liked_pattern", f"Liked idea {i} about gardening", topic="gardening")
             for i in range(30)]
    items.append(_item("rejected_pattern", "Too generic: “AI video editing explained”",
                       topic="video editing"))
    items.append(_item("production_note", "Easier to record: one sitting", weight=0.9))
    out = cm.rank(items, {"tone:humor": 0.6}, "ideation", "video editing", 8)
    assert len(out) == 8
    texts = [i["text"] for i in out]
    assert texts[0].startswith("Too generic") or "funny" in texts[0].lower()
    assert any("funny" in t.lower() for t in texts), "learned weight becomes a preference"
    assert all(set(i) == {"kind", "text", "weight", "source"} for i in out)
    assert len(cm.rank(items, {}, "ideation", None, 50)) <= 50
    # research purpose does not get production notes or weights
    research = cm.rank(items, {"tone:humor": 0.6}, "research", None, 12)
    assert all(i["kind"] != "production_note" for i in research)
    assert all(i["source"] != "learned_weights" for i in research)


def test_retrieve_never_raises_and_needs_an_owner(monkeypatch):
    assert cm.retrieve(None, "ideation") == []

    class Boom:
        def read(self, *a, **k):
            raise RuntimeError("no table")

    monkeypatch.setattr(cm, "_db", lambda: Boom())
    assert cm.retrieve("11111111-2222-3333-4444-555555555555", "ideation") == []


def test_retrieve_respects_learning_off(monkeypatch):
    class Fake:
        def read(self, sql, params=None):
            if "creative_memory_items" in sql:
                return []
            return [({"tone:humor": 0.9}, datetime.datetime.now(datetime.timezone.utc), False)]

    monkeypatch.setattr(cm, "_db", lambda: Fake())
    assert cm.retrieve("11111111-2222-3333-4444-555555555555", "ideation") == []


def test_learned_preference_reaches_the_ideation_prompt():
    from app import intelligence

    memory = cm.rank([], {"tone:humor": 0.6, "tone:technical": -0.4}, "ideation", None, 8)
    steer = intelligence.build_steer([], [], None, topic_name="Video editing")
    steer["memory"] = memory
    prompt = intelligence.steer_prompt(steer)
    assert "What this creator taught us" in prompt
    assert "Make it funny" in prompt and "non-technical" in prompt
    # Without memory, nothing is added.
    steer["memory"] = []
    assert "What this creator taught us" not in intelligence.steer_prompt(steer)


def test_capture_patch_turns_explicit_edits_into_signals(monkeypatch):
    seen = []
    monkeypatch.setattr(cm, "record_signal",
                        lambda uid, ch, iid, sig, note=None, idea=None: seen.append((sig, note)))
    before = {**IDEA, "alternative_titles": ["Magic Mask vs my cat"]}
    done = cm.capture_patch({"id": "u"}, before,
                            {"status": "archived", "title": "Magic Mask vs my cat",
                             "script": {"x": 1}},
                            ["status", "title", "script"])
    assert done == ["archived", "selected_title", "script_edited"]
    assert ("selected_title", "Magic Mask vs my cat") in seen
    # A title typed by hand is not a "selection".
    seen.clear()
    cm.capture_patch({"id": "u"}, before, {"title": "Something new"}, ["title"])
    assert seen == []


def test_legacy_reasons_map_to_signals():
    from app import personalization

    for reason, signal in cm.REASON_TO_SIGNAL.items():
        assert reason in personalization.REASONS and signal in cm.SIGNALS
