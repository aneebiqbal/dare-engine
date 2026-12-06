"""Blind fixture evaluation of creative quality — NOT human evaluation.

Compares a previous generic slate against an improved entertainment-first
slate with deterministic scoring only. Never label these scores as human.
"""
from __future__ import annotations

import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "api"))
sys.path.insert(0, str(ROOT / "shared"))

from app import playbook, qualification  # noqa: E402

# Evaluation method label required on every report row.
EVAL_METHOD = "deterministic_fixture_eval_not_human"

BP_CREATOR = {
    "display_name": "Breakthrough Pulse",
    "creative_dna": {
        "identity": "Making technology unexpectedly entertaining",
        "personality": ["curious", "humorous", "experimental"],
        "subject": "technology",
        "why_watch": ["entertainment", "discovery"],
        "accessibility": "A non-expert can understand the sentence",
    },
}

PREVIOUS = [
    {
        "title": "Top 10 AI Tools You Need in 2026",
        "angle": "A list of popular AI apps with short blurbs.",
        "concept": {
            "premise": "Round up ten AI tools",
            "archetype": "LISTICLE",
            "demonstration": "Show logos and pricing pages",
            "unique_contribution": "Another AI tools list",
            "why_click": "curiosity about tools",
            "why_keep_watching": "more tools",
            "visible_result": "a list",
            "effort": "quick",
            "humor_mechanism": "none",
        },
        "sources": [],
    },
    {
        "title": "What Is Retrieval Augmented Generation Explained",
        "angle": "Dense tutorial walkthrough of RAG architecture.",
        "concept": {
            "premise": "Explain RAG for developers",
            "archetype": "TUTORIAL",
            "demonstration": "Slide deck of vector databases",
            "unique_contribution": "Standard RAG explainer",
            "why_click": "learn RAG",
            "why_keep_watching": "more slides",
            "visible_result": "definitions",
            "effort": "moderate",
            "humor_mechanism": "",
        },
        "sources": [],
    },
]

IMPROVED = [
    {
        "title": "I Made ChatGPT and a Free Model Judge the Same Roast",
        "angle": "Playful challenge: both models roast the same bad UI, timed.",
        "concept": {
            "premise": "Two models roast one embarrassing UI; viewers vote the funnier roast",
            "archetype": "EXPERIMENT",
            "demonstration": "Side-by-side roast round with a kitchen timer on screen",
            "unique_contribution": "Humor contest instead of a feature list",
            "why_click": "Will the free model be funnier?",
            "why_keep_watching": "Each roast round escalates",
            "visible_result": "Winner announced with the timer still running",
            "effort": "moderate",
            "humor_mechanism": "role reversal: the tools roast the creator's UI",
            "mechanism": "playful_challenge",
        },
        "sources": ["https://news.example/ai-roast"],
    },
    {
        "title": "Free CapCut vs Paid Premiere: Same 60-Second Myth",
        "angle": "Myth test: 'you need Premiere to get cinematic color'",
        "concept": {
            "premise": "Identical clip graded in CapCut free and Premiere; A/B blind",
            "archetype": "COMPARISON",
            "demonstration": "Blind A/B for friends, then reveal which grade was free",
            "unique_contribution": "Blind myth test, not a feature checklist",
            "why_click": "Does free software actually look worse?",
            "why_keep_watching": "Blind votes before the reveal",
            "visible_result": "Friends pick a winner before labels are shown",
            "effort": "moderate",
            "humor_mechanism": "funny misunderstanding when they pick CapCut",
            "mechanism": "myth_testing",
        },
        "sources": ["https://forum.example/capcut-color"],
    },
]


def _score_slate(candidates: list[dict]) -> dict:
    penalties = [
        playbook.entertainment_format_penalty(c, BP_CREATOR) for c in candidates
    ]
    mechanisms = {
        mid for mid, *_ in playbook.CREATIVE_MECHANISMS
    }
    named = 0
    for c in candidates:
        blob = " ".join([
            str(c.get("title") or ""),
            str(c.get("angle") or ""),
            str((c.get("concept") or {}).get("humor_mechanism") or ""),
            str((c.get("concept") or {}).get("mechanism") or ""),
        ])
        if playbook.mechanism_named(blob) or any(m.replace("_", " ") in blob.lower()
                                                 for m in mechanisms):
            named += 1
    return {
        "eval_method": EVAL_METHOD,
        "n": len(candidates),
        "mean_format_penalty": sum(penalties) / max(1, len(penalties)),
        "mechanisms_named": named,
        "boring_share": sum(1 for p in penalties if p >= 2) / max(1, len(penalties)),
    }


def test_improved_slate_beats_previous_on_entertainment_metrics():
    prev = _score_slate(PREVIOUS)
    improved = _score_slate(IMPROVED)
    assert prev["eval_method"] == EVAL_METHOD
    assert improved["eval_method"] == EVAL_METHOD
    assert improved["mean_format_penalty"] < prev["mean_format_penalty"]
    assert improved["boring_share"] < prev["boring_share"]
    assert improved["mechanisms_named"] >= prev["mechanisms_named"]


def test_new_mechanisms_are_registered():
    ids = {mid for mid, *_ in playbook.CREATIVE_MECHANISMS}
    assert {"myth_testing", "free_vs_paid_showdown",
            "internet_investigation", "personal_experience"} <= ids


def test_qualification_version_still_ccie_2():
    _ed, block = qualification.score(
        IMPROVED[0], [],
        [{"id": "s1", "classification": "OBSERVED_DEMAND",
          "subject": "free vs paid video editors"}],
        BP_CREATOR, [])
    assert block["algorithm_version"] == "ccie-qualification-2"


def test_boring_tech_entertainment_is_repairable():
    """Generic listicle packaging is a format weakness, not an integrity block."""
    _ed, block = qualification.score(PREVIOUS[0], [], [], BP_CREATOR, [])
    assert (
        "boring_tech_entertainment" in block["repairable"]
        or "generic_entertainment_packaging" in block["repairable"]
        or any("listicle" in g or "tutorial" in g for g in block["repairable"])
    )
