"""Platform-rule seed integrity and version semantics."""
import datetime
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "api"))
sys.path.insert(0, str(ROOT / "shared"))

from app import platform_rules  # noqa: E402
from platform_rules_seed import RULES  # noqa: E402


def test_seed_covers_five_platform_profiles():
    pairs = {(r["platform"], r["format"]) for r in RULES}
    assert ("youtube", "long_form") in pairs
    assert ("youtube", "shorts") in pairs
    assert ("youtube", "live") in pairs
    assert ("tiktok", "short_video") in pairs
    assert ("instagram", "reels") in pairs


def test_seed_statements_are_grounded_and_reviewable():
    for rule in RULES:
        assert rule["statement"].strip()
        assert rule["enforcement_type"] in platform_rules.ENFORCEMENT
        assert rule["evidence_level"] in {"A", "B", "C", "D", "E"}
        assert rule["default_weight"] >= 0
        assert rule["source_urls"] == [] or all(
            url.startswith("https://") for url in rule["source_urls"]
        )


def test_mandatory_gates_exist_and_carry_policy_sources():
    gates = [r for r in RULES if r["enforcement_type"] == "POLICY_GATE"]
    assert gates, "compliance gates must be seeded"
    assert all(r["source_urls"] for r in gates), "a gate needs an official source"


def test_version_select_matches_the_row_reader():
    assert len(platform_rules.VERSION_SELECT.split(",")) == 21


def test_published_rule_past_review_date_is_flagged():
    today = datetime.date.today()
    past = today - datetime.timedelta(days=1)
    row = (
        "v1", "r1", "slug", "youtube", "shorts", "payoff", 1, "statement",
        "A", ["https://support.google.com/youtube/answer/1"], today, past, {},
        1.0, 1.0, "EDITORIAL_GUIDELINE", None, "published", "note", None, None,
    )
    assert platform_rules._version_row(row)["status"] == "review_required"


def test_current_rule_stays_published():
    today = datetime.date.today()
    future = today + datetime.timedelta(days=30)
    row = (
        "v1", "r1", "slug", "youtube", "shorts", "payoff", 1, "statement",
        "A", [], today, future, {}, 1.0, 1.0, "EDITORIAL_GUIDELINE", None,
        "published", "note", None, None,
    )
    assert platform_rules._version_row(row)["status"] == "published"
