"""Creative territory coverage: a saturated channel must be steered to new ground.

Hermetic: no database, no network, no model. The channel's history is the only
input. These tests pin the two behaviours the originality fix depends on:

* the coverage brief is a compact map of spent and untouched mechanisms, not a
  dump of old titles, and it is empty for a new channel;
* a retry names the territory a rejected candidate occupied, so the next pass
  changes the mechanism and subject rather than rewording one title.
"""
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "api"))
sys.path.insert(0, str(ROOT / "shared"))
sys.path.insert(0, str(ROOT / ".pm2" / "py"))

from app import creative, intelligence, playbook  # noqa: E402


def _idea(title, mechanism, archetype, premise):
    return {"title": title, "concept": {
        "mechanism": mechanism, "archetype": archetype, "premise": premise}}


SATURATED = [
    _idea("AI Directed A Movie With Two Words", "technology_behaving_unexpectedly",
          "USEFUL_EXPERIMENT", "An AI directs a movie from a two-word prompt."),
    _idea("AI Wrote A Script From One Photo", "technology_behaving_unexpectedly",
          "USEFUL_EXPERIMENT", "An AI writes a full script from a single photo."),
    _idea("The Code That Broke My Terminal", "personal_experience",
          "FAILURE_INVESTIGATION", "A terminal breaks under a strange command."),
    _idea("The Game That Only Exists In Text", "absurd_constraint",
          "UNANSWERED_QUESTION", "A game that can only be played as text."),
    _idea("I Made My Computer Fall In Love With Me", "personal_experience",
          "USEFUL_EXPERIMENT", "A computer is trained to act affectionate."),
    _idea("The AI That Invented A New Chemical Element",
          "technology_behaving_unexpectedly", "HIDDEN_DISCOVERY",
          "An AI proposes an element that cannot exist."),
]


def test_a_new_channel_gets_no_coverage_block():
    assert creative.coverage_brief([], "Anything") == ""
    assert creative.coverage_brief(None, "Anything") == ""


def test_coverage_names_spent_and_untouched_mechanisms():
    brief = creative.coverage_brief(SATURATED, "Forgotten technology")
    assert "technology_behaving_unexpectedly" in brief
    assert "already used" in brief
    unused = [m for m, *_ in playbook.CREATIVE_MECHANISMS
              if m not in {i["concept"]["mechanism"] for i in SATURATED}]
    assert unused, "fixture must leave some mechanisms untouched"
    for mechanism in unused[:3]:
        assert mechanism in brief


def test_coverage_is_compact_and_never_dumps_titles():
    brief = creative.coverage_brief(SATURATED * 10, "Forgotten technology")
    assert len(brief) < 900
    for idea in SATURATED:
        assert idea["title"] not in brief


def test_worn_subject_words_are_surfaced():
    repeated = [_idea(f"AI controls thing {n}", "personal_experience",
                      "USEFUL_EXPERIMENT", "An AI controls another object.")
                for n in range(5)]
    brief = creative.coverage_brief(repeated, "Forgotten technology")
    assert "worn" in brief
    assert "ai" in brief


def test_territory_of_reads_mechanism_and_subject():
    territory = creative.territory_of(SATURATED[0])
    assert territory.startswith("technology_behaving_unexpectedly on ")
    assert "movie" in territory or "direct" in territory


def test_retry_prompt_forces_a_different_territory():
    prompt = intelligence.steer_prompt({
        "retry": [{"title": "AI Directed A Movie With Two Words",
                   "territory": creative.territory_of(SATURATED[0])}],
    })
    assert "Territory already spent this run" in prompt
    assert "DIFFERENT territory" in prompt


def test_coverage_reaches_the_ideation_prompt():
    prompt = intelligence.steer_prompt({
        "coverage": creative.coverage_brief(SATURATED, "Forgotten technology"),
    })
    assert "Coverage:" in prompt
    assert "NEVER used" in prompt


def test_refine_prompt_names_the_titles_this_run_turned_down():
    prompt = intelligence._avoid_titles_prompt(["One rejected title", "Another"])
    assert "Do NOT resubmit or reword these titles" in prompt
    assert "One rejected title" in prompt
    assert intelligence._avoid_titles_prompt([]) == ""


def test_ideate_tells_refinement_which_titles_this_run_refused(monkeypatch):
    """A title refused for coverage must not come back out of the repair pass."""
    seen = {}

    def fake_refine(user, topic, candidates, records, **kwargs):
        seen.update(kwargs)
        return {"candidates": [], "stats": {"refined": 0}}

    def fake_generate(*_a, **_k):
        candidate = dict(SATURATED[0])
        candidate.update({
            "hook": "An AI takes a two-word instruction and directs a whole film.",
            "angle": "Give the model two words and watch it direct.",
            "sources": ["https://x.test/a"],
            "evidence_refs": [{"id": "e1", "url": "https://x.test/a",
                               "authority": "official"}],
        })
        return [candidate], False

    monkeypatch.setattr(intelligence, "generate_with_user", fake_generate)
    monkeypatch.setattr(intelligence, "refine_candidates", fake_refine)
    intelligence.ideate({"id": "u"}, {"name": "AI", "channel_id": "c", "id": "t"},
                        [{"provider": "rss", "source_url": "https://x.test/a",
                          "title": "A", "summary": "", "authority": "official",
                          "published_at": "2026-12-01T00:00:00+00:00"}],
                        prior=[], record_rules=False)
    assert SATURATED[0]["title"] in (seen.get("avoid_titles") or [])


