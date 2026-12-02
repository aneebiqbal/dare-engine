"""SocialCrawl primary provider: routing, budgets, HN exclusion, multi mapping."""
from __future__ import annotations

import pathlib
import sys

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "api"))
sys.path.insert(0, str(ROOT / "shared"))

from app import socialcrawl as sc  # noqa: E402


def test_multi_platform_pricing_and_hn_exclusion():
    assert sc.estimate_multi_credits(["youtube", "reddit", "twitter"]) == 3
    assert sc.estimate_multi_credits(["youtube", "linkedin"]) == 6
    plats = sc.normalize_platforms(
        ["youtube", "hackernews", "reddit", "hn", "twitter", "youtube"],
        disabled=["hackernews"],
    )
    assert plats == ["youtube", "reddit", "twitter"]
    assert "hackernews" not in plats


def test_topic_routes_are_topic_specific():
    tech = sc.platforms_for_topic("Django learning opportunities", ["technology"])
    assert "youtube" in tech and "reddit" in tech
    assert "hackernews" not in tech
    creative = sc.platforms_for_topic("DaVinci Resolve color grading", ["creative", "video"])
    assert "tiktok" in creative or "instagram" in creative
    finance = sc.platforms_for_topic("Who controls the worldwide money?", ["finance"])
    assert set(finance) <= set(sc.MULTI_PLATFORMS)
    assert "hackernews" not in finance


def test_fingerprint_stable_for_duplicates():
    a = sc.fingerprint("Django tutorial", ["youtube", "reddit"], "research")
    b = sc.fingerprint("django tutorial", ["youtube", "reddit"], "research")
    c = sc.fingerprint("Django tutorial", ["reddit", "youtube"], "research")
    assert a == b
    assert a != c  # platform order is part of the logical request


def test_fingerprint_bucket_bounds_reuse_without_killing_idempotency():
    now = sc.fingerprint("Django", ["youtube"], "research", bucket=1)
    assert now == sc.fingerprint("Django", ["youtube"], "research", bucket=1)
    assert now != sc.fingerprint("Django", ["youtube"], "research", bucket=2)
    # The bare key is unchanged: exact duplicates and tests stay deterministic.
    assert sc.fingerprint("Django", ["youtube"], "research") == \
        sc.fingerprint("django", ["youtube"], "research")


def test_items_to_records_preserve_platform_provenance():
    result = {
        "request_id": "req-1",
        "credits_used": 2,
        "items": [
            {
                "platform": "youtube",
                "url": "https://www.youtube.com/watch?v=abc",
                "id": "abc",
                "title": "Django tutorial",
                "snippet": "audience question",
                "published_at": "2024-01-01T00:00:00Z",
            }
        ],
    }
    records = sc.items_to_records(result)
    assert len(records) == 1
    assert records[0]["provider"] == "socialcrawl"
    assert records[0]["original_platform"] == "youtube"
    assert records[0]["socialcrawl_request_id"] == "req-1"
    assert records[0]["socialcrawl_credits_used"] == 2
    assert "hackernews" not in records[0]["method"]
    assert records[0]["source_url"].startswith("https://www.youtube.com/")


def test_assert_budget_blocks_everywhere_default_overspend(monkeypatch):
    monkeypatch.setattr(sc, "get_settings", lambda: {
        "enabled": True, "daily_budget": 30, "per_run_budget": 12,
        "live_test_budget": 3, "disabled_platforms": ["hackernews"],
    })
    monkeypatch.setattr(sc, "credits_balance", lambda: {"balance": 100})
    monkeypatch.setattr(sc, "_today_used", lambda: 0)
    with pytest.raises(sc.SocialCrawlError) as exc:
        sc.assert_budget(sc.EVERYWHERE_CREDITS, purpose="research")
    assert exc.value.code == "PER_RUN_BUDGET"
