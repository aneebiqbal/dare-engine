"""Channel isolation: a run is grounded in the selected channel's persona.

A technology channel must not receive gaming material because a legacy fixture
exists, and a gaming channel must get gaming sources rather than a generic
technology defaults. This pins the routing that ``intelligence.source_plan``
does from the channel persona, across three differentiated configurations.
"""
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "api"))
sys.path.insert(0, str(ROOT / "shared"))

from app import connectors, intelligence  # noqa: E402

CHANNELS = {
    "tech": {
        "persona": {"category": "technology", "niche": "software development and AI tools"},
        "topic": {"name": "local AI coding agents", "keywords": ["llm", "developer"],
                  "categories": []},
    },
    "gaming": {
        "persona": {"category": "gaming", "niche": "PC gaming and esports"},
        "topic": {"name": "best open world games", "keywords": ["pc", "esports"],
                  "categories": []},
    },
    "food": {
        "persona": {"category": "food", "niche": "home cooking and recipes"},
        "topic": {"name": "weeknight dinners", "keywords": ["recipe", "kitchen"],
                  "categories": []},
    },
}


def _plan(key):
    return intelligence.source_plan(CHANNELS[key]["topic"], CHANNELS[key]["persona"])


def _feed_urls(plan):
    return {url for _, url in plan["feeds"]}


def test_each_channel_is_routed_to_its_own_category():
    plans = {key: _plan(key) for key in CHANNELS}
    assert "technology" in plans["tech"]["categories"] or \
        "programming" in plans["tech"]["categories"]
    assert "gaming" in plans["gaming"]["categories"]
    assert "food" in plans["food"]["categories"]


def test_a_channel_never_receives_another_channels_feeds():
    plans = {key: _plan(key) for key in CHANNELS}
    urls = {key: _feed_urls(plan) for key, plan in plans.items()}
    assert urls["tech"] - urls["gaming"], "the technology plan must have its own feeds"
    assert urls["gaming"] - urls["tech"], "the gaming plan must have its own feeds"
    assert not (urls["tech"] & urls["gaming"]), "technology and gaming feeds must not mix"
    assert not (urls["gaming"] & urls["food"]), "gaming and food feeds must not mix"


def test_the_legacy_gaming_fixture_is_not_the_technology_channels_source():
    """The saved sample feed is a gaming fixture; a technology channel must not
    silently fall back to it."""
    plan = _plan("tech")
    sample_urls = {source["url"] for source in
                   __import__("app.research", fromlist=["sample_feed"]).sample_feed()}
    assert not (_feed_urls(plan) & sample_urls)
    source = pathlib.Path(intelligence.__file__).read_text()
    assert "sample_feed" not in source


def test_an_unrelated_topic_falls_back_to_the_channel_persona():
    topic = {"name": "untitled", "keywords": [], "categories": []}
    plan = intelligence.source_plan(topic, CHANNELS["gaming"]["persona"])
    assert plan["categories"] == ["gaming"]


def test_categories_are_derived_from_the_channel_text():
    assert connectors.categories_for_text("software developer", "open source") == [
        "programming", "technology",
    ]
