"""Round 4 (agent H): idea card copy from the idea artifact, and the creator
journey derived from stored idea state. Pure functions, no database."""
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "api"))
sys.path.insert(0, str(ROOT / "shared"))

from app import ui_feeds  # noqa: E402


def _idea(iid, **kw):
    base = {"id": iid, "title": f"Idea {iid}", "status": "candidate", "script_state": "none",
            "production_status": "idea", "recommended": False, "score": 0}
    base.update(kw)
    return base


def test_card_copy_reads_the_artifact_first_and_never_invents():
    row = {"concept": {"premise_sentence": "  I let an AI   edit my vlog blind. ",
                       "premise": "older premise",
                       "production_effort": {"level": "easy", "why": "one take at a desk"},
                       "readiness": "concept_ready", "exploratory": True,
                       "mechanism": "constraint challenge",
                       "required_resources": ["laptop", "", "phone"]},
           "promise": "promise", "angle": "angle", "production_effort": "high"}
    out = ui_feeds.card_copy(row)
    assert out["premise"] == "I let an AI edit my vlog blind."
    assert out["effort"] == {"level": "easy", "why": "one take at a desk"}
    assert out["readiness"] == "concept_ready" and out["exploratory"] is True
    assert out["mechanism"] == "constraint challenge"
    assert out["required_resources"] == ["laptop", "phone"]


def test_card_copy_falls_back_to_legacy_fields_and_leaves_gaps_empty():
    out = ui_feeds.card_copy({"concept": {}, "promise": None, "angle": "An angle",
                              "production_effort": "low"})
    assert out == {"premise": "An angle", "production_effort": "low",
                   "effort": {"level": "easy", "why": None}}
    assert ui_feeds.card_copy({"concept": "{}", "promise": "", "angle": None}) == {}
    # Unknown readiness / non-bool exploratory are dropped, not coerced.
    out = ui_feeds.card_copy({"concept": {"readiness": "done", "exploratory": "yes"}})
    assert "readiness" not in out and "exploratory" not in out


def _steps(j):
    return [s["id"] for s in j["steps"] if s["done"]]


def test_journey_starts_at_choosing_a_topic():
    j = ui_feeds.journey([], 0, set())
    assert j["reached"] == 0 and j["stage"] == "topic" and j["focus"] is None
    assert j["next"]["view"] == "topics" and j["steps"][0]["current"]
    j = ui_feeds.journey([], 2, set())
    assert _steps(j) == ["topic"] and j["next"]["title"] == "Get today's ideas"


def test_journey_follows_the_favorite_through_production():
    ideas = [_idea("a", recommended=True, score=9), _idea("b")]
    j = ui_feeds.journey(ideas, 1, set())
    assert _steps(j) == ["topic", "ideas"] and j["next"]["view"] == "ideas"

    j = ui_feeds.journey(ideas, 1, {"b"})
    assert j["focus"]["id"] == "b" and j["focus"]["favorite"]
    assert j["stage"] == "script" and j["next"]["href"] == "/research/ideas/b"

    ideas[1]["script_state"] = "ready"
    assert ui_feeds.journey(ideas, 1, {"b"})["stage"] == "recording"
    ideas[1]["production_status"] = "ready_to_record"
    assert ui_feeds.journey(ideas, 1, {"b"})["stage"] == "footage"
    ideas[1]["has_recording"] = True
    assert ui_feeds.journey(ideas, 1, {"b"})["stage"] == "edit"
    ideas[1]["production_status"] = "review_required"
    assert ui_feeds.journey(ideas, 1, {"b"})["stage"] == "published"
    ideas[1]["production_status"] = "published"
    j = ui_feeds.journey(ideas, 1, {"b"})
    assert j["complete"] and all(s["done"] for s in j["steps"])
    assert j["next"]["title"] == "Start the next video"


def test_journey_ignores_archived_and_counts_approval_as_a_pick():
    ideas = [_idea("x", status="archived", production_status="published"),
             _idea("y", status="approved", script_state="ready")]
    j = ui_feeds.journey(ideas, 1, set())
    assert j["focus"]["id"] == "y" and j["stage"] == "recording"
