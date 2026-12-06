"""Optional SearXNG adapter (DISABLED by default).

SearXNG (https://github.com/searxng/searxng) is a self-hosted metasearch
engine, AGPL-3.0. ClipDesk does not ship, deploy or bundle it: this adapter
only talks to an instance the OWNER runs, at the URL the owner sets in
``SEARXNG_URL`` (e.g. ``https://search.example.org``). Unset = disabled; no
request is ever made. Public instances are not used: their operators forbid
automated use, and the upstream engines' own terms still apply to every
query an instance forwards (see docs/research-sources-evaluation.md).

The instance must enable the JSON output format (``search.formats: [html,
json]`` in its settings.yml). Results are discovery leads (title, URL,
snippet), labelled ``searxng`` and social/news by domain — never facts on
their own. A private-network instance is refused unless the owner also sets
``SEARXNG_ALLOW_PRIVATE=1`` (the URL then still must be exactly the configured
one; no redirect is followed).
"""
from __future__ import annotations

import json
import os
import urllib.parse
import urllib.request

from .. import connectors
from . import http

PROVIDER = "searxng"
connectors.PROVIDER_TIMEOUTS.setdefault(PROVIDER, (4.0, 10.0))


def instance_url() -> str | None:
    value = (os.environ.get("SEARXNG_URL") or "").strip().rstrip("/")
    if not value.startswith(("http://", "https://")):
        return None
    return value


def enabled() -> bool:
    return instance_url() is not None


def records_from(data: dict, limit: int = 10) -> list[dict]:
    out = []
    for item in (data or {}).get("results") or []:
        if not isinstance(item, dict):
            continue
        url, title = item.get("url"), " ".join(str(item.get("title") or "").split())
        if not (isinstance(url, str) and url.startswith(("http://", "https://")) and title):
            continue
        record = connectors._record(
            PROVIDER, "search.json", url, title,
            summary=" ".join(str(item.get("content") or "").split())[:800] or None,
            published_at=item.get("publishedDate") or None)
        record["engines"] = [e for e in (item.get("engines") or []) if isinstance(e, str)][:5]
        out.append(record)
        if len(out) >= limit:
            break
    return out


def search(query: str, *, limit: int = 10, timeout: float = 10.0) -> list[dict]:
    """Search the owner's instance. Returns [] when the adapter is disabled."""
    base = instance_url()
    if not base or not (query or "").strip():
        return []
    url = f"{base}/search?" + urllib.parse.urlencode(
        {"q": query.strip()[:200], "format": "json", "safesearch": 1})
    try:
        connectors.validate_destination(url)
        public = True
    except connectors.UnsafeDestination:
        public = False
    with connectors.call_scope(PROVIDER):
        if public:
            data = http.get(url, timeout=timeout, provider=PROVIDER).json()
        elif os.environ.get("SEARXNG_ALLOW_PRIVATE") == "1":
            # The owner's own LAN instance: the configured host only, no redirects.
            class _NoRedirect(urllib.request.HTTPRedirectHandler):
                def redirect_request(self, *args, **kwargs):  # noqa: D401
                    return None

            opener = urllib.request.build_opener(_NoRedirect)
            request = urllib.request.Request(url, headers={"User-Agent": connectors.USER_AGENT})
            with opener.open(request, timeout=timeout) as response:
                data = json.loads(response.read(connectors.MAX_BYTES))
        else:
            raise connectors.UnsafeDestination(
                "SearXNG instance is on a private network; set SEARXNG_ALLOW_PRIVATE=1")
    records = records_from(data, limit)
    connectors._status(PROVIDER, True, f"{len(records)} result(s)")
    return records
