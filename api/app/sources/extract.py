"""Local main-text extraction of a page we are permitted to fetch.

``trafilatura`` (Apache-2.0 since 1.8; 2.4.0 measured 2026-12-04: 6-18 ms per
page, clean article text without navigation) is used when installed; it is
pinned in api/requirements.txt but the code never requires it: without it,
``connectors.extract_text`` (script/style dropped, tags stripped) is used and
the result is labelled ``method: "plain"``.

Only pages whose robots.txt allows our agent are fetched (``feeds.robots_allows``),
through the SSRF-guarded connector transport, and nothing is extracted from
login-walled or paywalled pages (they are simply not requested).
"""
from __future__ import annotations

from .. import connectors
from . import feeds

connectors.PROVIDER_TIMEOUTS.setdefault("extract", (4.0, 8.0))


def available() -> bool:
    try:
        import trafilatura  # noqa: F401
    except ImportError:
        return False
    return True


def text_of(markup: str, limit: int = 4000) -> tuple[str, str]:
    """(text, method) for an HTML document already in hand."""
    if available():
        try:
            import trafilatura

            text = trafilatura.extract(markup, include_comments=False,
                                       include_tables=False) or ""
            if text.strip():
                return " ".join(text.split())[:limit], "trafilatura"
        except Exception:  # noqa: BLE001 - fall back to the plain extractor
            pass
    return connectors.extract_text(markup, limit=limit), "plain"


def main_text(url: str, *, timeout: float = 8.0, limit: int = 4000) -> dict | None:
    """{url, text, method} for one permitted page, or None (not permitted,
    unreachable or empty)."""
    with connectors.call_scope("extract"):
        if not feeds.robots_allows(url, timeout=timeout):
            return None
        markup = connectors.fetch_text(url, timeout=timeout, provider="extract")
    if not markup:
        return None
    text, method = text_of(markup, limit)
    return {"url": url, "text": text, "method": method} if text else None
