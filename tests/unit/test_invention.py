"""Creative Invention Lab: deterministic gates, diversity and ranking.

Every test here runs without a model: the lab's gates are pure functions over
synthetic candidates, so a regression in dedupe, breadth rejection, mechanism
diversity or selection ranking is caught without a single inference call.
"""
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "api"))
sys.path.insert(0, str(ROOT / "shared"))

from app import invention  # noqa: E402

RECORDS = [{
    "id": "e1", "title": "Shot timer review", "url": "https://example.com/timer",
    "source_url": "https://example.com/timer", "provider": "news",
    "authority": "news", "summary": "a review of shot timers and scales",
}]


def _candidate(title, premise=None, mechanism="unexpected_combination", **overrides):
    candidate = {
        "title": title,
        "premise": premise or (
            f"A specific, filmable premise for {title} that a stranger "
            "understands in one sentence"),
        "audience": "home baristas who dial in espresso",
        "reason_to_watch": "a visible before and after in one sitting",
        "audience_problem": "the grinder scales lie and the shot timer drifts",
        "originality_note": "the only video that converts the timer into a clock",
        "humor_mechanism": "the timer judges the barista",
        "twist": "the cheapest timer wins",
        "visual_direction": "split-screen timer against a stopwatch",
        "viewer_payoff": "a one-page timing chart",
        "effort": "quick",
        "resources": ["espresso machine", "timer"],
        "mechanism": mechanism,
        "specialist_notes": {"critic": "specific and filmable"},
        "promise": "a visible before and after in one sitting",
        "angle": mechanism,
        "source_ids": ["e1"],
        "sources": ["https://example.com/timer"],
        "evidence_refs": [{
            "id": "e1", "title": "Shot timer review",
            "url": "https://example.com/timer", "provider": "news",
            "authority": "news", "summary": "a review of shot timers",
        }],
    }
    candidate["concept"] = invention._concept_view(candidate)
    candidate.update(overrides)
    return candidate


# --- breadth rejection ---------------------------------------------------------

def test_broad_subjects_and_generic_packaging_are_rejected():
    kept, rejected = invention.reject_broad([
        _candidate("Converting a Nespresso timer into a pocket shot clock"),
        _candidate("Python Interview Questions and Answers for Beginners"),
        _candidate("Cook a dish"),
        _candidate("Testing a Pixel camera against a DSLR in low light",
                   premise="too short"),
        _candidate("Swapping a Tesla key card for a wristband for a week"),
        _candidate("Converting a Nespresso timer: the complete guide"),
    ])
    assert [c["title"] for c in kept] == [
        "Converting a Nespresso timer into a pocket shot clock",
        "Swapping a Tesla key card for a wristband for a week",
    ]
    gates = {r["title"]: r["reasons"] for r in rejected}
    assert "broad_subject" in gates["Python Interview Questions and Answers for Beginners"]
    assert "too_short" in gates["Cook a dish"]
    assert "thin_premise" in gates["Testing a Pixel camera against a DSLR in low light"]
    assert "generic_packaging" in gates["Converting a Nespresso timer: the complete guide"]


def test_a_candidate_with_no_mechanism_is_incomplete():
    _kept, rejected = invention.reject_broad([
        _candidate("Breaking a Roomba on purpose to map its escape route",
                   mechanism=""),
    ])
    assert rejected[0]["reasons"] == ["missing_mechanism"]


# --- dedupe --------------------------------------------------------------------

def test_reworded_titles_in_one_pool_collapse_to_the_first():
    first = _candidate("Breaking a Roomba on purpose to map its escape route")
    clone = _candidate("Breaking a Roomba on purpose to map its escape route")
    different = _candidate("Swapping a Tesla key card for a wristband for a week")
    kept, rejected = invention.dedupe_pool([first, clone, different], [])
    assert [c["title"] for c in kept] == [first["title"], different["title"]]
    assert rejected[0]["stage"] == "dedupe"
    assert rejected[0]["reasons"] == ["near_duplicate"]


def test_a_candidate_repeating_a_stored_channel_idea_is_already_covered():
    candidate = _candidate("Converting a Nespresso timer into a pocket shot clock")
    prior = [{
        "title": "An older video with a different headline",
        "angle": "everyday_frustration",
        # the same video: same premise, demonstration, payoff and problem
        "concept": dict(candidate["concept"]),
    }]
    kept, rejected = invention.dedupe_pool([candidate], prior)
    assert kept == []
    assert rejected[0]["reasons"] == ["already_covered"]


# --- mechanism diversity and selection ranking ---------------------------------

def _scored(index, mechanism, total):
    return {"index": index, "mechanism": mechanism, "scores": {"total": total},
            "candidate": _candidate(f"Converting test subject {index} into a clock")}


def test_selection_takes_the_strongest_first():
    scored = [_scored(0, "role_reversal", 12), _scored(1, "absurd_constraint", 30),
              _scored(2, "hidden_discovery", 20)]
    selected, rejected = invention.select_concepts(scored, limit=2)
    assert [e["index"] for e in selected] == [1, 2]
    assert [e["index"] for e in rejected] == [0]
    assert rejected[0]["reason"] == "lower_ranked"


def test_selection_does_not_repeat_a_mechanism_while_others_remain():
    scored = [
        _scored(0, "role_reversal", 40),
        _scored(1, "role_reversal", 39),
        _scored(2, "role_reversal", 38),
        _scored(3, "absurd_constraint", 30),
        _scored(4, "hidden_discovery", 20),
        _scored(5, "simple_invention", 10),
    ]
    selected, rejected = invention.select_concepts(scored, limit=5)
    assert len(selected) == 5
    # the first four are one per mechanism; the fifth is the strongest repeat
    assert [e["mechanism"] for e in selected[:4]] == [
        "role_reversal", "absurd_constraint", "hidden_discovery", "simple_invention"]
    assert len(rejected) == 1
    assert rejected[0]["index"] == 2
    assert rejected[0]["reason"] == "repeated_mechanism"


def test_selection_fills_from_repeats_when_mechanisms_run_out():
    scored = [
        _scored(0, "role_reversal", 40),
        _scored(1, "role_reversal", 30),
        _scored(2, "absurd_constraint", 20),
    ]
    selected, rejected = invention.select_concepts(scored, limit=5)
    assert len(selected) == 3
    assert rejected == []


# --- evidence and the critic ---------------------------------------------------

def test_uncited_candidates_are_dropped_before_they_can_be_shown():
    labelled = [{"id": "e1", "title": "Shot timer review", "url": "https://example.com/timer",
                 "provider": "news", "authority": "news", "summary": "a review"}]
    shaped = invention.shape_lab_candidates([
        {"title": "Converting a Nespresso timer into a pocket shot clock",
         "premise": "a specific filmable premise", "source_ids": ["e1"],
         "mechanism": "simple_invention"},
        {"title": "Swapping a Tesla key card for a wristband for a week",
         "premise": "another specific filmable premise", "source_ids": ["e9"],
         "mechanism": "absurd_constraint"},
    ], labelled)
    assert len(shaped) == 1
    assert shaped[0]["source_ids"] == ["e1"]


def test_a_blocking_criticism_rejects_with_a_written_reason():
    candidate = _candidate("Converting a Nespresso timer into a pocket shot clock")
    kept, rejected = invention.apply_critic([candidate], [
        {"index": 0, "defect": "GENERIC_TOPIC", "reason": "it names a broad subject"},
    ])
    assert kept == []
    assert rejected[0]["stage"] == "critic"
    assert rejected[0]["reasons"] == ["it names a broad subject"]


def test_a_non_blocking_criticism_is_recorded_but_kept():
    candidate = _candidate("Converting a Nespresso timer into a pocket shot clock")
    kept, rejected = invention.apply_critic([candidate], [
        {"index": 0, "defect": "NEWS_AS_TITLE", "reason": "the title is a news item"},
    ])
    assert rejected == []
    assert kept[0]["critic"][0]["reason"] == "the title is a news item"


# --- scoring -------------------------------------------------------------------

def test_score_concept_reports_ten_criteria_and_a_total():
    scores = invention.score_concept(
        _candidate("Converting a Nespresso timer into a pocket shot clock"),
        RECORDS, {"niche": "espresso", "audience": "home baristas"}, [])
    assert set(scores) == {
        "originality", "audience_appeal", "clarity", "humor_potential",
        "curiosity", "visual_potential", "payoff", "ease_of_production",
        "channel_alignment", "evidence_quality", "total",
    }
    assert scores["total"] == sum(v for k, v in scores.items() if k != "total")


def test_research_again_steer_names_prior_titles_and_mechanisms():
    text = invention._avoid_text({
        "titles": ["Converting a Nespresso timer into a pocket shot clock"],
        "mechanisms": ["simple_invention"],
        "research_again": True,
    })
    assert "Do NOT repeat" in text
    assert "Converting a Nespresso timer" in text
    assert "simple_invention" in text
    assert "research again" in text


def test_a_tutorial_is_rejected_and_an_entertaining_premise_is_kept():
    tutorial = _candidate(
        "How PostgreSQL WAL replay works under the hood",
        premise="A technical explanation of how write-ahead log replay works.",
    )
    fun = _candidate(
        "The autocomplete that finishes your insults",
        premise="The phone has been taking the other side of every argument.",
        mechanism="funny_misunderstanding",
        humor_mechanism="the phone thinks it is in the argument",
    )
    kept, rejected = invention.reject_broad([tutorial, fun])
    assert [c["title"] for c in kept] == [fun["title"]]
    assert "technical_explanation" in rejected[0]["reasons"]


def test_a_joke_without_a_mechanism_is_rejected():
    _kept, rejected = invention.reject_broad([
        _candidate("Converting a Nespresso timer into a pocket shot clock",
                   humor_mechanism="random jokes"),
    ])
    assert rejected and "empty_humor" in rejected[0]["reasons"]


def test_pool_size_follows_the_run_budget():
    """A tighter budget buys fewer candidates: one candidate costs ~500 output
    tokens, and an oversized pool is what made live runs blow their deadline."""
    assert invention._pool_size("quick") == (4, 6)
    assert invention._pool_size("daily") == (invention.MIN_POOL, invention.MAX_POOL)
    assert invention._pool_size("deep") == (10, 16)


def test_schema_bounds_match_the_mode(monkeypatch):
    seen = {}

    def fake_run_ai(user, page, kind, system, prompt, schema=None, model=None,
                    durable=False, **kwargs):
        seen["schema"] = schema
        seen["prompt"] = prompt
        return {"candidates": []}, True

    monkeypatch.setattr(invention, "run_ai", fake_run_ai)
    monkeypatch.setattr(invention.intelligence, "ideation_evidence",
                        lambda records, limit=None: [])
    invention.generate_pool({"id": "u"}, {"name": "video editing"}, RECORDS,
                            None, {}, mode="quick")
    items = seen["schema"]["properties"]["candidates"]
    assert (items["minItems"], items["maxItems"]) == (4, 6)
    assert "4–6 candidate premises" in seen["prompt"]
