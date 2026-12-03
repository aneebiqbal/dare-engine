"""Live source certification.

Runs the real connectors and prints what they actually retrieved. Exits non-zero
if a configured provider fails, so CI can gate on it. No fabricated results: an
unreachable provider is reported as such.

    PYTHONPATH=api:shared .venv/bin/python -m app.certify
"""
from __future__ import annotations

import json
import sys
import time

from . import connectors, socialcrawl, web_research
from .keys import resolve

# Hacker News is not probed: it is a disabled provider (owner decision) and no
# research path may call it, so certifying it would only invite its reuse.
QUERIES = {
    "gdelt": lambda: connectors.gdelt_articles("artificial intelligence", max_records=5),
    "rss": lambda: connectors.feed_items(
        "https://feeds.bbci.co.uk/news/technology/rss.xml", keywords=["AI"], max_items=3
    ),
    "youtube": lambda: connectors.youtube_search(
        "AI agents", published_after="2026-11-01T00:00:00+00:00", max_results=5
    ),
    "tavily": lambda: web_research.tavily_search("AI agents", max_results=3),
    "exa": lambda: web_research.exa_search("AI agents", max_results=3),
    "firecrawl": lambda: web_research.firecrawl_extract("https://example.com"),
    "socialcrawl": lambda: socialcrawl.items_to_records(socialcrawl.search_multi(
        "AI agents", ["youtube", "reddit"], purpose="research", timeout=30)),
}
# Providers that need a key: skip with an honest "no key" instead of a fake
# failure when the deployment has not configured them.
NEEDS_KEY = {"youtube": "youtube", "tavily": "tavily", "exa": "exa",
             "firecrawl": "firecrawl", "socialcrawl": "socialcrawl"}


def main() -> int:
    results = {}
    failed = False
    for name, run in QUERIES.items():
        key_name = NEEDS_KEY.get(name)
        if key_name and not resolve(key_name):
            results[name] = {"records": 0, "status": "no key configured"}
            failed = True
            continue
        started = time.monotonic()
        try:
            records = run() or []
            error = None
        except Exception as exc:  # a connector bug must fail certification
            records = []
            error = f"{type(exc).__name__}: {exc}"
        elapsed = round(time.monotonic() - started, 2)
        status = "ok" if records else (error or "unavailable")
        if not records:
            failed = True
        results[name] = {
            "records": len(records),
            "seconds": elapsed,
            "status": status,
            "sample": [
                {
                    "title": r["title"][:120],
                    "published_at": r.get("published_at"),
                    "url": r["source_url"],
                }
                for r in records[:3]
            ],
            "provider_status": connectors.LAST_STATUS.get(name),
        }
    print(json.dumps(results, indent=2, ensure_ascii=False))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
