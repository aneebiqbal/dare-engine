"""Idea triage organizes without deleting or talking weak ideas up."""
from __future__ import annotations

import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "api"))
sys.path.insert(0, str(ROOT / "shared"))

from app import idea_triage  # noqa: E402


def test_a_repeated_title_is_needs_improvement_not_a_delete():
    titles = ["AI Can't Build an MMORTS Game", "AI Can't Build an MMORTS",
              "A totally different subject"]
    dupes = idea_triage.near_duplicates(titles)
    assert 1 in dupes and dupes[1] == "AI Can't Build an MMORTS Game"
    state, reasons = idea_triage.classify({"title": titles[1]}, dupes.get(1))
    assert state == idea_triage.NEEDS_IMPROVEMENT
    assert reasons and "near-duplicate" in reasons[0]
    # The first of the pair is not penalised for existing.
    assert idea_triage.classify({"title": titles[0]}, dupes.get(0))[0] == idea_triage.EXPLORED


def test_a_low_curiosity_score_is_flagged():
    idea = {"title": "Why Compiler Projects Feel Like a Maze",
            "editorial": {"quality_scores": {"curiosity": 1, "originality": 2}}}
    state, reasons = idea_triage.classify(idea)
    assert state == idea_triage.NEEDS_IMPROVEMENT
    assert any("curiosity" in r for r in reasons)


def test_a_title_asserting_an_unrun_outcome_is_flagged():
    idea = {"title": "This Tool Fixes Debugging in 90% of Cases"}
    state, reasons = idea_triage.classify(idea)
    assert state == idea_triage.NEEDS_IMPROVEMENT
    assert any("outcome" in r for r in reasons)


def test_a_strong_editorial_read_is_qualified():
    idea = {"title": "A Measurable Experiment With a Clear Payoff",
            "qualification": {"defects": []},
            "editorial": {"quality_scores": {"curiosity": 3, "originality": 3}}}
    state, _ = idea_triage.classify(idea)
    assert state == idea_triage.QUALIFIED


def test_a_weak_editorial_read_is_not_promoted():
    idea = {"title": "A Measurable Experiment With a Clear Payoff",
            "editorial": {"quality_scores": {"curiosity": 2, "originality": 1}}}
    assert idea_triage.classify(idea)[0] == idea_triage.EXPLORED


def test_an_ordinary_candidate_stays_exploratory():
    assert idea_triage.classify({"title": "A recovered concept", "qualification": {}})[0] \
        == idea_triage.EXPLORED


def test_a_blocking_defect_blocks_qualification():
    idea = {"title": "A Measurable Experiment",
            "qualification": {"defects": ["IMPLAUSIBLE_PRODUCTION"]},
            "editorial": {"quality_scores": {"curiosity": 4, "originality": 4}}}
    state, reasons = idea_triage.classify(idea)
    assert state == idea_triage.NEEDS_IMPROVEMENT
    assert any("IMPLAUSIBLE_PRODUCTION" in r for r in reasons)
