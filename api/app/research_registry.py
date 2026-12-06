"""Provider capability registry for the research gateway: free first, honest.

Every provider the gateway can route to is declared once with its category,
what it can answer (capabilities), what it needs (access), its terms and its
quota. ``route`` turns one capability into an ordered list of providers to
ask, LOCAL → KEYLESS → FREE_QUOTA → OPTIONAL_PAID → AUTHORIZATION_REQUIRED,
plus every provider it did not choose and why. Nothing is skipped silently:
a paid provider that was not enabled is reported as skipped, never hidden.

Categories:

* ``LOCAL``: our own evidence index and curated registries; no network.
* ``KEYLESS``: documented public feeds and open APIs, and our private SearXNG.
* ``FREE_QUOTA``: free tiers that need a key (YouTube Data API, Brave).
* ``OPTIONAL_PAID``: commercial search/extraction (Tavily, Exa, Firecrawl).
  Used only when the request opts in AND ``research_gateway_allow_paid`` is on.
* ``AUTHORIZATION_REQUIRED``: restricted platforms (Reddit OAuth). Used only
  when the request names the provider as authorized and credentials exist.
"""
from __future__ import annotations

import dataclasses
import time
from concurrent.futures import ThreadPoolExecutor
from enum import Enum
from typing import Callable

from . import connectors
from .config import settings


class Category(str, Enum):
    LOCAL = "LOCAL"
    KEYLESS = "KEYLESS"
    FREE_QUOTA = "FREE_QUOTA"
    OPTIONAL_PAID = "OPTIONAL_PAID"
    AUTHORIZATION_REQUIRED = "AUTHORIZATION_REQUIRED"


CATEGORY_ORDER = {
    Category.LOCAL: 0, Category.KEYLESS: 1, Category.FREE_QUOTA: 2,
    Category.OPTIONAL_PAID: 3, Category.AUTHORIZATION_REQUIRED: 4,
}

# Capabilities: what a provider can answer. Operations ask for exactly one.
CAPABILITIES = (
    "local.search", "web.search", "web.domain", "news.search", "feed.discover",
    "feed.read", "document.fetch", "document.extract", "questions.search",
    "repos.search", "releases.search", "trends.discover", "video.metadata",
    "comments.permitted", "source.verify",
)


@dataclasses.dataclass(frozen=True)
class ProviderSpec:
    id: str
    category: Category
    capabilities: frozenset[str]
    access: str            # what it needs: "none", "api key (youtube)", ...
    terms: str             # the rule we follow for this upstream
    quota: str             # its real limit, as we enforce it
    timeout: float         # seconds per request
    configured: Callable[[], bool] = lambda: True
    status_name: str | None = None   # connectors status/circuit key, if different

    def public(self) -> dict:
        return {
            "id": self.id, "category": self.category.value,
            "capabilities": sorted(self.capabilities), "access": self.access,
            "terms": self.terms, "quota": self.quota, "timeout_seconds": self.timeout,
        }


_KEY_NAMES = ("youtube", "brave", "tavily", "exa", "firecrawl",
              "reddit_client", "reddit_secret")
_KEY_CACHE_SECONDS = 20.0
_key_cache: dict = {}


def configured_keys() -> dict[str, bool]:
    """Which credentials exist: ONE bounded, briefly cached lookup for every
    keyed provider (environment first, then one database read), so routing
    never waits on a slow credential store. Never returns a key value."""
    cached = _key_cache.get("value")
    if cached is not None and time.monotonic() - _key_cache.get("at", 0.0) < _KEY_CACHE_SECONDS:
        return cached

    def check() -> dict[str, bool]:
        from .keys import configured_many

        return configured_many(_KEY_NAMES)

    pool = ThreadPoolExecutor(max_workers=1)
    try:
        value = pool.submit(check).result(timeout=2.0)
    except Exception:  # noqa: BLE001 - a slow or broken key store reads as "no key"
        value = {name: False for name in _KEY_NAMES}
    finally:
        pool.shutdown(wait=False, cancel_futures=True)
    _key_cache.update(value=value, at=time.monotonic())
    return value


def _key(name: str) -> Callable[[], bool]:
    return lambda: bool(configured_keys().get(name))


def _reddit_configured() -> bool:
    keys = configured_keys()
    return bool(keys.get("reddit_client") and keys.get("reddit_secret"))


def _searxng_configured() -> bool:
    from . import searxng

    return searxng.configured()


PROVIDERS: tuple[ProviderSpec, ...] = (
    ProviderSpec(
        "local_evidence", Category.LOCAL, frozenset({"local.search"}),
        "none", "evidence this account already collected; scoped to its own channels",
        "database only", 3.0),
    ProviderSpec(
        "curated_feeds", Category.LOCAL, frozenset({"feed.discover"}),
        "none", "the reviewed feed registry (docs/DATA_SOURCE_REGISTRY.md)",
        "no network", 1.0),
    ProviderSpec(
        "page_fetch", Category.KEYLESS,
        frozenset({"document.fetch", "document.extract", "feed.discover", "source.verify"}),
        "none", "public pages only (SSRF-pinned); URL must come from a prior result "
                "or from the owner; no CAPTCHA or paywall circumvention",
        "2 MB per response, 6 redirects", 10.0),
    ProviderSpec(
        "rss", Category.KEYLESS, frozenset({"feed.read", "trends.discover"}),
        "none", "publisher feeds are published for automated reading",
        "one fetch per feed per call", 8.0),
    ProviderSpec(
        "gdelt", Category.KEYLESS, frozenset({"news.search", "trends.discover"}),
        "none", "GDELT DOC API: at most one request every 5 seconds",
        f"{connectors.MAX_GDELT_QUERIES_PER_RUN} queries per run; shared cooldown", 8.0),
    ProviderSpec(
        "searxng", Category.KEYLESS,
        frozenset({"web.search", "web.domain", "questions.search", "repos.search"}),
        "self-hosted private instance (SEARXNG_URL)",
        "approved API-backed engines only; blocked engines are not retried",
        "per-engine circuit breakers; 15 min result cache", 8.0,
        configured=_searxng_configured),
    ProviderSpec(
        "stackexchange", Category.KEYLESS, frozenset({"questions.search"}),
        "none", "Stack Exchange API without a key; honours its backoff field",
        "about 300 requests/day per IP; 1.1 s spacing", 8.0),
    ProviderSpec(
        "github_issues", Category.KEYLESS, frozenset({"questions.search"}),
        "none", "GitHub search API, unauthenticated",
        "10 searches/minute (shared with repos)", 8.0),
    ProviderSpec(
        "github_repos", Category.KEYLESS, frozenset({"repos.search"}),
        "none", "GitHub search API, unauthenticated",
        "10 searches/minute (shared with issues)", 8.0, status_name="github_issues"),
    ProviderSpec(
        "hackernews", Category.KEYLESS,
        frozenset({"questions.search", "trends.discover"}),
        "none (Algolia HN Search API)", "community discussion, not facts",
        "10,000 requests/hour per IP; 1,000 hits per query", 8.0),
    ProviderSpec(
        "github_releases", Category.KEYLESS, frozenset({"releases.search"}),
        "none", "the project's own public releases.atom feed",
        "one feed per repository; cached", 8.0),
    ProviderSpec(
        "youtube_feeds", Category.KEYLESS, frozenset({"video.metadata"}),
        "none (needs a channel id)", "YouTube's public channel upload feed",
        "15 most recent uploads per channel", 8.0),
    ProviderSpec(
        "youtube", Category.FREE_QUOTA, frozenset({"video.metadata", "trends.discover"}),
        "api key (youtube)", "YouTube Data API terms; metadata only",
        "10,000 units/day; search costs 100", 10.0, configured=_key("youtube")),
    ProviderSpec(
        "youtube_comments", Category.FREE_QUOTA, frozenset({"comments.permitted"}),
        "api key (youtube)", "commentThreads.list; question text only, no author data",
        "1 unit per call", 10.0, configured=_key("youtube"), status_name="youtube"),
    ProviderSpec(
        "brave", Category.FREE_QUOTA, frozenset({"web.search", "web.domain"}),
        "api key (brave)", "Brave Search API terms", "plan quota", 10.0,
        configured=_key("brave")),
    ProviderSpec(
        "tavily", Category.OPTIONAL_PAID, frozenset({"web.search"}),
        "api key (tavily) + opt-in", "commercial; budgeted per run, per day and per user",
        "tavily_per_run / tavily_daily_credits", 10.0, configured=_key("tavily")),
    ProviderSpec(
        "exa", Category.OPTIONAL_PAID, frozenset({"web.search"}),
        "api key (exa) + opt-in", "commercial; budgeted per run, per day and per user",
        "exa_per_run / exa_daily_requests", 10.0, configured=_key("exa")),
    ProviderSpec(
        "firecrawl", Category.OPTIONAL_PAID, frozenset({"document.extract"}),
        "api key (firecrawl) + opt-in", "commercial; budgeted per run, per day and per user",
        "firecrawl_per_run / firecrawl_daily_credits", 15.0, configured=_key("firecrawl")),
    ProviderSpec(
        "reddit", Category.AUTHORIZATION_REQUIRED, frozenset({"questions.search"}),
        "OAuth app credentials + per-request authorization",
        "Reddit Data API terms; community observations, not facts",
        "OAuth rate limit", 10.0, configured=_reddit_configured),
)

BY_ID = {p.id: p for p in PROVIDERS}


@dataclasses.dataclass
class Policy:
    """What one request allows. Defaults are the safe ones."""
    allow_paid: bool = False
    authorized: frozenset[str] = frozenset()
    providers: tuple[str, ...] | None = None   # restrict to these ids, in this order


def availability(spec: ProviderSpec, policy: Policy) -> str | None:
    """Why ``spec`` must not be asked for this request, or None. No network."""
    if spec.category is Category.OPTIONAL_PAID:
        if not getattr(settings, "research_gateway_allow_paid", False):
            return ("paid provider; disabled for the research gateway "
                    "(RESEARCH_GATEWAY_ALLOW_PAID is off)")
        if not policy.allow_paid:
            return "paid provider; this request did not opt in (allow_paid)"
    if spec.category is Category.AUTHORIZATION_REQUIRED and spec.id not in policy.authorized:
        return "requires explicit authorization for this request"
    try:
        ready = spec.configured()
    except Exception:  # noqa: BLE001
        ready = False
    if not ready:
        return f"not configured: needs {spec.access}"
    if spec.category is not Category.LOCAL and spec.id != "page_fetch":
        info = connectors.unavailable(spec.status_name or spec.id)
        if info:
            return info["detail"]
    return None


def route(capability: str, policy: Policy | None = None) -> tuple[list[ProviderSpec], list[dict]]:
    """(providers to ask in order, skipped with reasons) for one capability."""
    policy = policy or Policy()
    candidates = [p for p in PROVIDERS if capability in p.capabilities]
    if policy.providers is not None:
        wanted = [p for p in policy.providers if p in BY_ID]
        order = {pid: i for i, pid in enumerate(wanted)}
        skipped_by_choice = [
            {"provider": p.id, "category": p.category.value,
             "reason": "not requested for this call"}
            for p in candidates if p.id not in order]
        candidates = sorted((p for p in candidates if p.id in order),
                            key=lambda p: order[p.id])
    else:
        skipped_by_choice = []
        candidates.sort(key=lambda p: CATEGORY_ORDER[p.category])
    use: list[ProviderSpec] = []
    skipped: list[dict] = list(skipped_by_choice)
    for spec in candidates:
        reason = availability(spec, policy)
        if reason:
            skipped.append({"provider": spec.id, "category": spec.category.value,
                            "reason": reason})
        else:
            use.append(spec)
    return use, skipped


def overview(policy: Policy | None = None) -> list[dict]:
    """Every provider with its availability for a default request. No secrets."""
    policy = policy or Policy()
    out = []
    for spec in PROVIDERS:
        reason = availability(spec, policy)
        out.append({**spec.public(), "available": reason is None, "reason": reason})
    return out
