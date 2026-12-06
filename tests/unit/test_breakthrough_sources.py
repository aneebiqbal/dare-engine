"""The Breakthrough Pulse source collection (mandate §3).

These feeds were fetched from the research host on 2026-12-07 and answered with
items; candidates that refused or returned nothing were rejected. The test pins
that the chosen set is registered under the categories a topic actually earns.
"""
from __future__ import annotations

import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "api"))
sys.path.insert(0, str(ROOT / "shared"))

from app import connectors  # noqa: E402

# feed url -> category it must appear under
CHOSEN = {
    "https://techcrunch.com/category/artificial-intelligence/feed/": "technology",
    "https://feeds.arstechnica.com/arstechnica/index": "technology",
    "https://hackaday.com/feed/": "technology",
    "https://lobste.rs/rss": "programming",
    "https://www.premiumbeat.com/blog/feed/": "entertainment",
    "https://nofilmschool.com/feed": "entertainment",
}

REJECTED = (
    "https://www.theverge.com/ai-artificial-intelligence/rss/index.xml",   # 404
    "https://slashdot.org/feed.pl",                                        # 404
    "https://export.arxiv.org/rss/cs.AI",                                  # empty
)


def test_verified_feeds_are_registered_under_the_category_a_topic_earns():
    for url, category in CHOSEN.items():
        assert url in connectors.CURATED_FEEDS[category], (url, category)
    for url in REJECTED:
        assert all(url not in feeds for feeds in connectors.CURATED_FEEDS.values())


def test_an_ai_topic_reaches_the_breakthrough_feeds():
    categories = connectors.categories_for_text("unusual AI experiments at home")
    assert "technology" in categories
    urls = {u for _, u in connectors.curated_for(categories)}
    assert "https://techcrunch.com/category/artificial-intelligence/feed/" in urls


def test_a_filmmaking_topic_reaches_the_production_craft_feeds():
    categories = connectors.categories_for_text("filmmaking and creative engineering")
    assert "entertainment" in categories
    urls = {u for _, u in connectors.curated_for(categories)}
    assert "https://nofilmschool.com/feed" in urls


def test_the_collection_stays_bounded_per_run():
    pairs = connectors.curated_for(["technology", "programming", "entertainment"])
    assert 0 < len(pairs) <= connectors.MAX_FEEDS_PER_RUN
