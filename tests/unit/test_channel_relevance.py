"""Channel relevance: a candidate belongs to the channel's stored persona.

The persona's own answers are the only source. An unset field never gates, so a
channel that has not said what it is about is not guessed at.
"""
from __future__ import annotations

import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "api"))
sys.path.insert(0, str(ROOT / "shared"))

from app import creative, qualification  # noqa: E402

BREAKTHROUGH = {
    "interests": [
        "AI and unusual experiments",
        "Forgotten technology and internet curiosities",
        "Gaming technology and digital discoveries",
        "Software, filmmaking and creative engineering",
    ],
    "identity": "A curious solo creator who tests technology in ways nobody asked for.",
    "audience_segments": ["Curious non-engineers who enjoy technology"],
    "dislikes": ["generic tutorials", "AI news summaries"],
}
CLIPDESK = {
    "interests": [
        "Unexpected AI experiments that change how people make videos",
        "Turning long ordinary footage into Shorts and viral moments",
        "Open-source tools versus expensive creator software and AI subscriptions",
        "Building an ambitious AI creative operating system in public",
    ],
    "identity": "Clipdesk is an open-source, local-first creative intelligence.",
    "audience_segments": ["Aspiring YouTubers", "Video editors"],
}
HASNIFX = {
    "interests": ["trading crypto and forex"],
    "formats": ["Concept explainers with charts", "To-camera explanations"],
}


def _candidate(title, premise, demonstration=""):
    return {
        "title": title, "angle": title, "promise": "see it on screen",
        "hook": "A hook", "why_now": "this week",
        "concept": {"premise": premise, "demonstration": demonstration,
                    "archetype": "USEFUL_EXPERIMENT"},
    }


def test_an_off_channel_subject_is_a_hard_gate():
    forex = _candidate(
        "Why Smart People Lose Money Trading",
        "Does trading psychology explain why most traders lose money?",
        "Chart one trade and count the exits.")
    fit = qualification.channel_fit(forex, BREAKTHROUGH)
    assert fit["gates"] == ["off_channel_subject"]
    # Editorial fit, not integrity: it is repaired or shown as exploratory,
    # never a hard refuse (a literal token match cannot know that a PCB
    # concept belongs to an electronics channel).
    assert "off_channel_subject" not in qualification.hard_gates(forex, BREAKTHROUGH, [])
    from app import calibration

    assert calibration.gate_class("off_channel_subject") == calibration.REPAIRABLE


def test_a_short_subject_term_like_ai_still_matches():
    """The subject tokenizer kept only 3+ character words, so "ai" vanished
    from both sides and every AI concept was judged off-channel on a channel
    that had literally declared "ai" as a niche."""
    persona = {"interests": ["technology", "ai"]}
    ai = _candidate(
        "Can You Spot The AI Disclaimer?",
        "Viewers cannot tell which clips are generated.",
        "Show two clips and guess which one is synthetic.")
    fit = qualification.channel_fit(ai, persona)
    assert fit["gates"] == [] and "ai" in fit["matched"]


def test_the_same_subject_is_on_channel_where_it_belongs():
    forex = _candidate(
        "Why Smart People Lose Money Trading",
        "Does trading psychology explain why most traders lose money?",
        "Chart one trade and count the exits.")
    assert qualification.channel_fit(forex, HASNIFX)["gates"] == []


def test_a_gaming_experiment_belongs_on_the_tech_channel():
    gaming = _candidate(
        "I Made an AI Watch My Most Boring Gameplay Ever",
        "An AI watches a long gameplay recording and proposes Shorts.",
        "Upload a recording and compare the picks.")
    fit = qualification.channel_fit(gaming, BREAKTHROUGH)
    assert fit["gates"] == [] and "game" in fit["matched"]


def test_the_shorts_experiment_belongs_on_the_creator_channel():
    shorts = _candidate(
        "I Made an AI Watch My Most Boring Gameplay Ever",
        "An AI watches long footage and proposes Shorts.",
        "Upload a recording and compare the picks.")
    assert qualification.channel_fit(shorts, CLIPDESK)["gates"] == []


def test_an_absent_persona_never_gates():
    """Nothing is invented for a channel that has not declared its interests."""
    forex = _candidate("Why Smart People Lose Money Trading", "Does psychology explain losses?")
    assert qualification.channel_fit(forex, None)["gates"] == []
    assert qualification.channel_fit(forex, {})["gates"] == []


def test_the_tournament_sinks_an_off_channel_premise():
    on_channel = _candidate(
        "I Replaced My Creator Tool Stack With One Open-Source App",
        "Can one open-source tool replace a paid creator stack?",
        "Rebuild the same edit in the open tool.")
    off_channel = _candidate(
        "Bank of England Just Changed How Collateral Works",
        "Does one vote set the price of every loan?",
        "Read the statement on screen.")
    ranked = creative.rank_premises(
        [off_channel, on_channel], [], [], "creator tools", creator=CLIPDESK)
    assert ranked[0]["title"] == on_channel["title"]
    assert off_channel["title"] in [r["title"] for r in ranked if r["verdict"] == "REJECT"]


def test_a_declared_dislike_is_still_a_hard_gate():
    candidate = _candidate(
        "AI News Summary: Five Announcements This Week",
        "A roundup of the week's AI announcements.",
        "Read the headlines on screen.")
    assert "incompatible_creator_preferences" in qualification.hard_gates(
        candidate, BREAKTHROUGH, [])
