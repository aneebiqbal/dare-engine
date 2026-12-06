"""Creative identity is a proposal until the creator decides, then ideation can use it."""
import json
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "api"))
sys.path.insert(0, str(ROOT / "shared"))

from app import channel_profile, intelligence  # noqa: E402

SENTENCE = "Making technology unexpectedly entertaining."


def _brief(name, persona=None, strategy=None):
    return channel_profile.creative_brief_from(name, persona or {}, strategy or {})


def test_breakthrough_pulse_proposal_is_inferred_and_other_channels_get_none():
    brief = _brief("  Breakthrough   PULSE ")
    assert brief["identity"] == SENTENCE
    assert brief["provenance"]["identity"] == "inferred"
    assert brief["provenance"]["personality"] == "inferred"
    assert "playful" in brief["personality"]
    assert "intelligent but accessible" in brief["personality"]
    assert "Gaming technology and digital discoveries" in brief["interests"]
    assert len(brief["interests"]) == 4
    assert brief["humor_style"]
    assert brief["positioning"]
    assert "identity" not in _brief("Cooking Lab")
    assert _brief("Cooking Lab")["provenance"] == {}


def test_a_creator_identity_wins_and_rejection_hides_the_proposal():
    persona = {"identity": {"value": "I explain compilers.", "provenance": "USER_SUPPLIED"}}
    brief = _brief("Breakthrough Pulse", persona)
    assert brief["identity"] == "I explain compilers."
    assert brief["provenance"]["identity"] == "confirmed"

    rejected, _, touched = channel_profile.apply_decision(
        {}, {}, name="Breakthrough Pulse", field="identity", action="reject")
    assert touched["persona"] is True
    hidden = _brief("Breakthrough Pulse", rejected)
    assert "identity" not in hidden
    assert hidden["set_aside"][0]["field"] == "identity"
    assert hidden["set_aside"][0]["value"] == SENTENCE
    _, _, again = channel_profile.apply_decision(
        rejected, {}, name="Breakthrough Pulse", field="identity", action="reject")
    assert again == {"persona": False, "strategy": False}


def test_the_same_approval_does_not_write_twice_and_the_brief_stays_small():
    persona, _, first = channel_profile.apply_decision(
        {}, {}, name="Breakthrough Pulse", field="identity", action="approve")
    assert first["persona"] is True
    assert persona["identity"]["provenance"] == "approved"
    _, _, second = channel_profile.apply_decision(
        persona, {}, name="Breakthrough Pulse", field="identity", action="approve")
    assert second == {"persona": False, "strategy": False}
    try:
        channel_profile.apply_decision({}, {}, name="Cooking Lab", field="nope", action="approve")
    except ValueError:
        pass
    else:
        raise AssertionError("unknown field should be refused")

    fat = {
        field: ("alpha " * 80)
        for field in channel_profile.BRIEF_FIELDS
        if field not in ("positioning",)
    }
    brief = _brief("Somewhere", fat, {"positioning": "beta " * 80})
    assert len(json.dumps(brief, ensure_ascii=False, default=str).encode()) <= 2048


def test_stamp_fills_only_empty_fields_on_the_named_channel():
    stamped = channel_profile.stamp_proposal(
        {"persona": {"tone": "dry"}, "strategy": {}}, "Breakthrough Pulse")
    assert stamped["persona"]["identity"]["value"] == SENTENCE
    assert stamped["persona"]["identity"]["provenance"] == "inferred"
    assert stamped["persona"]["tone"] == "dry"
    kept = channel_profile.stamp_proposal(
        {"persona": {"identity": {"value": "Mine", "provenance": "USER_SUPPLIED"}}},
        "Breakthrough Pulse",
    )
    assert kept["persona"]["identity"]["value"] == "Mine"
    blocked = channel_profile.stamp_proposal(
        {"persona": {"identity": {"value": None, "provenance": "rejected"}}},
        "Breakthrough Pulse",
    )
    assert blocked["persona"]["identity"]["provenance"] == "rejected"
    assert "identity" not in channel_profile.stamp_proposal({"persona": {}}, "Cooking")["persona"]


def test_inferred_dna_is_a_proposal_in_the_ideation_brief():
    merged = channel_profile.attach_creative_dna(
        {"interests": [], "strategy": {}}, name="Breakthrough Pulse", persona={}, strategy={})
    text = intelligence.creator_brief(merged, {"name": "technology"})
    assert "Proposed, not confirmed:" in text
    assert SENTENCE in text
    assert "Creator interests: AI, editing" not in text
    assert text.count(SENTENCE) == 1


def test_approved_identity_is_sent_once_and_dislikes_filter():
    persona = {"identity": {"value": SENTENCE, "provenance": "approved"},
               "dislikes": {"value": ["hype without a demo"], "provenance": "confirmed"}}
    merged = channel_profile.attach_creative_dna(
        {"avoid_topics": ["crypto"]}, name="Breakthrough Pulse", persona=persona, strategy={})
    assert merged["point_of_view"] == SENTENCE
    assert "hype without a demo" in merged["avoid_topics"]
    text = intelligence.creator_brief(merged, {"name": "technology"})
    assert text.count(SENTENCE) == 1
    assert "Original point of view:" in text
    assert "Creative identity:" not in text
    assert "Topics to avoid:" in text and "hype without a demo" in text
    assert "Personality:" in text and "Proposed, not confirmed:" in text


def test_confirmed_interests_keep_the_proposal_as_open_topics():
    persona = {"interests": {"value": ["compilers"], "provenance": "USER_SELECTED"}}
    brief = _brief("Breakthrough Pulse", persona)
    assert brief["provenance"]["interests"] == "confirmed"
    assert "AI and unusual experiments" in brief["open_topics"]
    merged = channel_profile.attach_creative_dna(
        {"interests": ["compilers"]}, name="Breakthrough Pulse", persona=persona, strategy={})
    text = intelligence.creator_brief(merged, {"name": "technology"})
    assert "Creator interests: compilers" in text
    assert "Open topics:" in text
    assert "Creator interests: AI, editing" not in text


def test_inferred_formats_stay_proposals_and_approved_formats_fill_the_blank():
    hinted = channel_profile.attach_creative_dna(
        {}, name="Lab",
        persona={"formats": {"value": ["Short demos"], "provenance": "inferred"}},
        strategy={},
    )
    hint = intelligence.creator_brief(hinted, {"name": "x"})
    assert "Formats: Short demos" in hint
    assert "Equipment and format:" not in hint
    bound = channel_profile.attach_creative_dna(
        {}, name="Lab",
        persona={"formats": {"value": ["Short demos"], "provenance": "approved"}},
        strategy={},
    )
    assert bound["format"] == "Short demos"
    assert "Equipment and format: Short demos" in intelligence.creator_brief(bound, {"name": "x"})
