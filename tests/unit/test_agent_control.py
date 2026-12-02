"""Agent-control primitives added for the Creator Intelligence Engine V3
build: pause/cancel checkpoint gating, the curiosity gate, and the
freshness-check skill. Pure functions only here — DB-touching behaviour
(``_check_control``, ``add_run_instruction``, the pause/resume routes) is
exercised through the existing monkeypatched-``db`` convention in
``test_channel_research.py`` / ``test_intelligence.py``, not duplicated here.
"""
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "api"))
sys.path.insert(0, str(ROOT / "shared"))

from app import intelligence  # noqa: E402


# --- classify_freshness ----------------------------------------------------

def test_freshness_insufficient_evidence_with_no_versions():
    records = [{"title": "DaVinci Resolve plugins", "summary": "free tools"}]
    out = intelligence.classify_freshness(records)
    assert out["label"] == "INSUFFICIENT_EVIDENCE"
    assert out["current_version"] is None


def test_freshness_flags_older_versioned_records():
    records = [
        {"title": "Django 3 tutorial", "summary": "covers v3.2 basics"},
        {"title": "Django 5 release notes", "summary": "what changed in v5.0"},
        {"title": "Django 5 deployment guide", "summary": "deploying version 5.0"},
    ]
    out = intelligence.classify_freshness(records)
    assert out["current_version"] == "5.0"
    assert out["outdated_records"] == 1
    assert records[0]["freshness"] == "OUTDATED_IN_PART"
    assert records[1]["freshness"] == "STILL_VALID"
    assert out["label"] in ("OUTDATED_IN_PART", "OUTDATED_IN_CRITICAL_SECTIONS")


def test_freshness_label_still_valid_when_all_current():
    records = [
        {"title": "Tool v2.0 guide", "summary": "using version 2.0"},
        {"title": "Tool version 2.0 tips", "summary": "more on v2.0"},
    ]
    out = intelligence.classify_freshness(records)
    assert out["label"] == "STILL_VALID"
    assert out["outdated_records"] == 0


def test_freshness_note_is_silent_when_still_valid_or_insufficient():
    assert intelligence.freshness_note({"label": "STILL_VALID"}) is None
    assert intelligence.freshness_note({"label": "INSUFFICIENT_EVIDENCE"}) is None
    assert intelligence.freshness_note({}) is None


def test_freshness_note_names_the_actual_numbers():
    note = intelligence.freshness_note({
        "label": "OUTDATED_IN_PART", "current_version": "5.0",
        "outdated_records": 1, "versioned_records": 3,
    })
    assert note is not None
    assert "5.0" in note and "1 of" in note


# --- curiosity_gate ---------------------------------------------------------

def test_curiosity_gate_rejects_sensational_opener_with_no_substance():
    candidates = [
        {"title": "You won't believe this editing trick", "angle": "wow"},
    ]
    kept, rejected = intelligence.curiosity_gate(candidates)
    assert kept == []
    assert len(rejected) == 1
    assert rejected[0]["rejection_reason"] == "sensational_without_substance"


def test_curiosity_gate_keeps_sensational_opener_with_a_real_question():
    candidates = [
        {"title": "I tried migrating 12 Django 3 apps to Django 5 in a weekend",
         "angle": "what actually broke"},
    ]
    kept, rejected = intelligence.curiosity_gate(candidates)
    assert rejected == []
    assert len(kept) == 1


def test_curiosity_gate_keeps_ordinary_specific_titles_untouched():
    candidates = [
        {"title": "Why DaVinci Resolve 19 dropped three free plugins", "angle": ""},
        {"title": "AI", "angle": "productivity"},  # generic, but no sensational opener
    ]
    kept, rejected = intelligence.curiosity_gate(candidates)
    # The gate only rejects sensational-phrasing-without-substance; a merely
    # generic title with no sensational opener is someone else's gate
    # (explain_quality's GENERIC_TOPIC) to catch, not this one's job.
    assert rejected == []
    assert len(kept) == 2


# --- build_steer / steer_prompt: freshness + live instructions -------------

def test_steer_prompt_includes_freshness_note_and_live_instructions():
    steer = intelligence.build_steer(
        existing_titles=[], rejected=[], feedback=None,
        freshness_note="Evidence freshness (OUTDATED_IN_PART): 1 of 3 ...",
        live_instructions=["Exclude paid plugins"],
    )
    prompt = intelligence.steer_prompt(steer)
    assert "Exclude paid plugins" in prompt
    assert "OUTDATED_IN_PART" in prompt
    assert "a preference to apply going forward, not an override" in prompt


def test_steer_prompt_omits_sections_with_nothing_to_say():
    steer = intelligence.build_steer([], [], None)
    prompt = intelligence.steer_prompt(steer)
    assert "freshness" not in prompt.lower()
    assert "instructions added" not in prompt.lower()
