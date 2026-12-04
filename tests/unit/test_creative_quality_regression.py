"""Permanent creative-quality regression suite.

Catches generic packaging, listicles, near-duplicates and thin entertainment
angles that must never ship as qualified Breakthrough Pulse ideas. Hermetic:
no network, no model.
"""
from __future__ import annotations

import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "api"))
sys.path.insert(0, str(ROOT / "shared"))

from app import creative, qualification  # noqa: E402


def _cand(**kw):
    base = {
        "title": "I replaced every paid Mac app with open source for a week",
        "angle": "Run a real week on only free tools and film what breaks",
        "audience": "Mac power users tired of subscriptions",
        "promise": "See which paid apps you can actually drop without losing work",
        "premise": "A one-week open-source-only challenge with visible failures",
        "why_now": "Subscription fatigue shows up repeatedly in creator forums",
        "sources": ["https://example.com/evidence"],
        "hook": "Day one: my calendar sync died before breakfast",
        "demonstration": "I timed every workflow and filmed the failures",
        "visible_result": "Three apps survived; four were replaced",
    }
    base.update(kw)
    return base


def test_rejects_generic_ai_news_packaging():
    bad = _cand(
        title="What's New in AI This Week",
        angle="A recap of recent AI announcements",
        promise="You'll learn the latest AI news",
        premise="Summary of industry headlines",
        demonstration="Talk through a list of releases",
        visible_result="A list of updates",
        hook="AI moved fast again this week",
        why_now="Industry coverage keeps stacking up",
    )
    codes = {f["code"] for f in creative.quality_findings(bad)}
    codes |= set(creative.entertainment_block_codes(bad))
    # At least one packaging defect must fire (news, list, tutorial, or restate).
    assert codes & {
        "NEWS_AS_TITLE", "LISTICLE", "GENERIC_TUTORIAL", "GENERIC_TITLE",
        "RESTATED_SOURCE",
    }


def test_rejects_listicle_without_per_item_test():
    bad = _cand(
        title="Top 10 VS Code Extensions for Developers",
        angle="List the best extensions",
        promise="You'll discover useful extensions",
        demonstration="Name each extension and what it does",
        visible_result="A ranked list",
        why_now="Extensions are popular topics",
    )
    findings = {f["code"] for f in creative.quality_findings(bad)}
    assert "LISTICLE" in findings or "GENERIC_TUTORIAL" in findings


def test_rejects_near_duplicate_of_existing_idea():
    existing = [{
        "title": "I replaced every paid Mac app with open source for a week",
        "angle": "Open-source-only Mac week challenge",
        "premise": "One week free tools only",
        "demonstration": "I timed every workflow and filmed the failures",
        "promise": "See which paid apps you can actually drop without losing work",
    }]
    twin = _cand(
        title="I swapped all my paid Mac apps for open source software for 7 days",
        angle="Open-source-only Mac week challenge",
        premise="One week free tools only",
        demonstration="I timed every workflow and filmed the failures",
        promise="See which paid apps you can actually drop without losing work",
    )
    creator = {"existing_ideas": existing}
    gates = qualification.hard_gates(twin, creator, [])
    assert "near_duplicate_existing_idea" in gates


def test_accepts_filmable_experiment_with_audience_and_sources():
    good = _cand()
    gates = qualification.hard_gates(good, {"audience": "Mac users"}, [])
    assert "missing_audience" not in gates
    assert "fabricated_evidence" not in gates
    assert "near_duplicate_existing_idea" not in gates
    assert qualification._distinctiveness(good, ["Unrelated cooking video"]) >= 3


def test_distinctiveness_uses_semantic_overlap():
    title = "Cheap mic vs expensive mic blind test on the same script"
    score = qualification._distinctiveness(
        {"title": title, "angle": title, "premise": title},
        [{"title": title, "angle": title, "premise": title}],
    )
    assert score == 0
