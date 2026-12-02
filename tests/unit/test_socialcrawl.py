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


# --- atomic reservation -----------------------------------------------------

class _Cur:
    def __init__(self, responses):
        self.responses = list(responses)
        self.calls = []

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def execute(self, sql, params=()):
        self.calls.append((sql, params))

    def fetchone(self):
        return self.responses.pop(0) if self.responses else None


class _Session:
    def __init__(self, cur):
        self.cur = cur

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def cursor(self):
        return self.cur


def _with_cursor(monkeypatch, cur):
    monkeypatch.setattr(sc.db, "session", lambda *a, **k: _Session(cur))


def test_reserve_takes_the_advisory_lock_and_checks_budget_inside_it(monkeypatch):
    # no existing request, then a day already at 25 credits
    cur = _Cur([None, (25,)])
    _with_cursor(monkeypatch, cur)
    with pytest.raises(sc.SocialCrawlError) as exc:
        sc._reserve("research", "/search/multi", "q", ["youtube"], 10,
                    channel_id="c", run_id="r", idempotency_key="k",
                    daily_budget=30)
    assert exc.value.code == "DAILY_BUDGET"
    assert "pg_advisory_xact_lock" in cur.calls[0][0]


def test_reserve_reuses_a_paid_request_without_spending_budget(monkeypatch):
    cur = _Cur([("req-1",)])  # existing idempotency row
    _with_cursor(monkeypatch, cur)
    out = sc._reserve("research", "/search/multi", "q", ["youtube"], 10,
                      channel_id="c", run_id="r", idempotency_key="k",
                      daily_budget=10)
    assert out == "req-1"
    assert not [c for c in cur.calls if "socialcrawl_daily" in c[0]], \
        "a reusable duplicate must not be blocked by the budget"


def test_reserve_inserts_a_new_reservation_when_under_budget(monkeypatch):
    cur = _Cur([None, None, ("req-2",)])  # no existing, no usage, insert
    _with_cursor(monkeypatch, cur)
    out = sc._reserve("research", "/search/multi", "q", ["youtube"], 10,
                      channel_id="c", run_id="r", idempotency_key="k",
                      daily_budget=30)
    assert out == "req-2"
    assert "INSERT INTO socialcrawl_requests" in cur.calls[-1][0]


def test_finish_counts_a_charge_only_once(monkeypatch):
    added = []
    monkeypatch.setattr(sc, "_add_daily", lambda c: added.append(c))
    # First finish: the row was in flight, so it is finalized and counted.
    _with_cursor(monkeypatch, _Cur([("req-1",)]))
    sc._finish("req-1", status="ok", credits_used=3, credits_remaining=7,
               remote_request_id=None, remote_run_id=None, http_status=200,
               error=None, summary={})
    # Second (concurrent duplicate) finish: already finalized, not counted again.
    _with_cursor(monkeypatch, _Cur([None]))
    sc._finish("req-1", status="ok", credits_used=3, credits_remaining=7,
               remote_request_id=None, remote_run_id=None, http_status=200,
               error=None, summary={})
    assert added == [3]
