"""A malformed publisher feed still yields its items (mandate §2)."""
from __future__ import annotations

import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "api"))
sys.path.insert(0, str(ROOT / "shared"))

from app import connectors  # noqa: E402

# Bare ampersand: ElementTree refuses this, feedparser repairs it.
BROKEN = """<?xml version="1.0"?>
<rss version="2.0"><channel>
<item><title>Forgotten protocol & the modern web</title>
<link>https://example.test/a</link>
<description>Why it still runs.</description>
<pubDate>Mon, 07 Dec 2026 10:00:00 GMT</pubDate></item>
<item><title>Unrelated cooking story</title>
<link>https://example.test/b</link><description>Recipes.</description></item>
</channel></rss>"""


def test_elementtree_rejects_it_but_feedparser_repairs_the_items():
    import xml.etree.ElementTree as ET

    try:
        ET.fromstring(BROKEN)
        raised = False
    except ET.ParseError:
        raised = True
    assert raised, "fixture must be malformed XML"

    rows = connectors._feed_records_feedparser(BROKEN, [], 10)
    assert len(rows) == 2
    assert rows[0]["title"].startswith("Forgotten protocol")
    assert rows[0]["published_at"].startswith("2026-12-07")


def test_keywords_still_filter_the_repaired_items():
    rows = connectors._feed_records_feedparser(BROKEN, ["protocol"], 10)
    assert len(rows) == 1 and "protocol" in rows[0]["title"].lower()
