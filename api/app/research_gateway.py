"""The research gateway: one typed, bounded entry point to every research source.

Fifteen operations (``OPERATIONS``), each with a typed input model, the one
typed output (``GatewayResult``), the capability it needs, a timeout, a quota,
a retry rule, a cache rule, access requirements and a URL policy. Providers are
chosen by ``research_registry.route``: local and keyless first, free quotas
next, paid only on explicit opt-in, restricted platforms only when authorized.
Not every provider is asked: an operation stops once it has enough.

Safety rules enforced here:

* **No arbitrary model-generated network requests.** Operations that fetch a
  URL (read_feed, fetch_document, extract_document, verify_source and
  discover_feeds by URL) accept only a URL that an earlier gateway result
  returned in the same ``ResearchSession``, or one the signed-in owner typed
  (``origin="owner"``). Every fetch still passes the SSRF-pinned fetcher.
* **Partial results are explicit.** ``status`` is complete | partial | empty |
  unavailable | invalid, and every provider's outcome (ok, empty, failed with
  a classified ``error_kind``, or skipped with the reason) is returned.
* **Commercial search is optional.** With every paid integration disabled the
  keyless lanes still answer.

Skills call ``execute(name, payload, session=..., user=...)``; the HTTP API
(``/research/gateway/*``) calls the same function with ``origin="owner"``.
"""
from __future__ import annotations

import dataclasses
import datetime
import hashlib
import html
import json
import re
import threading
import time
import urllib.error
import urllib.parse
from concurrent.futures import ThreadPoolExecutor, wait
from typing import Any, Callable, Literal

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator

from . import connectors, research_registry as registry, searxng
from .config import settings
from .research_registry import Category, Policy, ProviderSpec

router = APIRouter(tags=["research-gateway"])

ERROR_KINDS = (
    "invalid_input", "policy_refused", "not_configured", "unavailable", "timeout",
    "rate_limited", "quota_exhausted", "budget_exhausted", "unauthorized", "not_found",
    "blocked_destination", "network", "invalid_response", "provider_error",
)

# --- typed inputs ----------------------------------------------------------------

_REPO = re.compile(r"^[A-Za-z0-9_.-]{1,100}/[A-Za-z0-9_.-]{1,100}$")
_CHANNEL = re.compile(r"^UC[0-9A-Za-z_-]{22}$")
_VIDEO = re.compile(r"^[A-Za-z0-9_-]{6,20}$")


class _In(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class _Query(_In):
    query: str = Field(min_length=2, max_length=300)


def _http_url(value: str | None) -> str | None:
    if value is None:
        return None
    parsed = urllib.parse.urlparse(value)
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        raise ValueError("must be an http(s) URL")
    if parsed.username or parsed.password:
        raise ValueError("embedded credentials are not allowed")
    return value


class SearchWebInput(_Query):
    language: str | None = Field(default=None, max_length=12)
    region: str | None = Field(default=None, pattern=r"^[A-Z]{2}$")
    time_range: Literal["day", "month", "year"] | None = None
    max_results: int = Field(default=8, ge=1, le=20)


class SearchDomainInput(SearchWebInput):
    domain: str = Field(min_length=3, max_length=253,
                        pattern=r"^(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}$")


class DiscoverFeedsInput(_In):
    url: str | None = Field(default=None, max_length=2000)
    topic: str | None = Field(default=None, min_length=2, max_length=200)

    @field_validator("url")
    @classmethod
    def check_url(cls, v):
        return _http_url(v)


class ReadFeedInput(_In):
    url: str = Field(max_length=2000)
    keywords: list[str] = Field(default_factory=list, max_length=10)
    max_items: int = Field(default=20, ge=1, le=60)

    @field_validator("url")
    @classmethod
    def check_url(cls, v):
        return _http_url(v)


class FetchDocumentInput(_In):
    url: str = Field(max_length=2000)
    max_chars: int = Field(default=20000, ge=500, le=200000)

    @field_validator("url")
    @classmethod
    def check_url(cls, v):
        return _http_url(v)


class ExtractDocumentInput(FetchDocumentInput):
    max_chars: int = Field(default=8000, ge=500, le=50000)


class SearchQuestionsInput(_Query):
    max_results: int = Field(default=10, ge=1, le=20)


class SearchRepositoriesInput(_Query):
    code_language: str | None = Field(default=None, pattern=r"^[A-Za-z0-9+#.\- ]{1,30}$")
    max_results: int = Field(default=8, ge=1, le=20)


class SearchReleasesInput(_In):
    repo: str | None = Field(default=None, pattern=_REPO.pattern)
    text: str | None = Field(default=None, min_length=2, max_length=200)
    max_items: int = Field(default=6, ge=1, le=20)


class DiscoverTrendsInput(_In):
    topic: str = Field(min_length=2, max_length=200)
    categories: list[str] = Field(default_factory=list, max_length=4)
    window_days: int = Field(default=7, ge=1, le=30)
    max_results: int = Field(default=20, ge=1, le=40)


class SearchVideoMetadataInput(_In):
    query: str | None = Field(default=None, min_length=2, max_length=200)
    channel_id: str | None = Field(default=None, pattern=_CHANNEL.pattern)
    published_within_days: int = Field(default=30, ge=1, le=365)
    max_results: int = Field(default=10, ge=1, le=25)


class RetrieveCommentsInput(_In):
    video_id: str = Field(pattern=_VIDEO.pattern)
    max_results: int = Field(default=50, ge=1, le=100)


class VerifySourceInput(_In):
    url: str = Field(max_length=2000)
    claim: str | None = Field(default=None, min_length=3, max_length=500)

    @field_validator("url")
    @classmethod
    def check_url(cls, v):
        return _http_url(v)


class ResearchQuestionInput(_In):
    question: str = Field(min_length=5, max_length=300)
    max_documents: int = Field(default=2, ge=0, le=5)
    time_range: Literal["day", "month", "year"] | None = None


class ResearchTopicInput(_In):
    name: str = Field(min_length=2, max_length=200)
    keywords: list[str] = Field(default_factory=list, max_length=12)
    categories: list[str] = Field(default_factory=list, max_length=4)
    region: str | None = Field(default=None, max_length=8)
    language: str | None = Field(default=None, max_length=12)


class PolicyInput(_In):
    allow_paid: bool = False
    authorized: list[str] = Field(default_factory=list, max_length=4)
    providers: list[str] | None = Field(default=None, max_length=10)


# --- typed output ----------------------------------------------------------------

class SourceItem(BaseModel):
    provider: str
    method: str | None = None
    url: str
    domain: str | None = None
    title: str
    summary: str | None = None
    published_at: str | None = None
    retrieved_at: str | None = None
    external_id: str | None = None
    fingerprint: str | None = None
    authority: str | None = None
    reused: bool = False
    extra: dict[str, Any] = Field(default_factory=dict)


class ProviderOutcome(BaseModel):
    provider: str
    category: str
    status: Literal["ok", "empty", "failed", "skipped"]
    count: int = 0
    error_kind: str | None = None
    detail: str | None = None
    elapsed_ms: int | None = None


class GatewayResult(BaseModel):
    operation: str
    status: Literal["complete", "partial", "empty", "unavailable", "invalid"]
    items: list[SourceItem] = Field(default_factory=list)
    document: dict[str, Any] | None = None
    providers: list[ProviderOutcome] = Field(default_factory=list)
    retrieved_at: str
    elapsed_ms: int = 0
    cached: bool = False
    warnings: list[str] = Field(default_factory=list)


# --- operation specs -------------------------------------------------------------

@dataclasses.dataclass(frozen=True)
class RetryPolicy:
    attempts: int = 1            # total tries per provider
    on: tuple[str, ...] = ()     # error kinds worth one more try
    backoff_seconds: float = 0.5


NO_RETRY = RetryPolicy()
NETWORK_RETRY = RetryPolicy(attempts=2, on=("network",))


@dataclasses.dataclass(frozen=True)
class OperationSpec:
    name: str
    summary: str
    input_model: type[_In]
    capability: str
    timeout: float                # wall clock for the whole operation
    max_providers: int            # quota: providers asked per call, at most
    enough: int                   # stop asking further providers at this many items
    retry: RetryPolicy
    cache_seconds: int
    quota: str
    access: str = "signed-in user"
    url_policy: Literal["none", "known_or_owner"] = "none"
    output: str = "GatewayResult.items"

    def public(self) -> dict:
        use, skipped = registry.route(self.capability)
        return {
            "name": self.name, "summary": self.summary, "capability": self.capability,
            "input_schema": self.input_model.model_json_schema(),
            "output": self.output, "timeout_seconds": self.timeout,
            "max_providers": self.max_providers, "enough": self.enough,
            "retry": {"attempts": self.retry.attempts, "on": list(self.retry.on)},
            "cache_seconds": self.cache_seconds, "quota": self.quota,
            "access": self.access, "url_policy": self.url_policy,
            "providers": [
                {"id": p.id, "category": p.category.value}
                for p in sorted((q for q in registry.PROVIDERS
                                 if self.capability in q.capabilities),
                                key=lambda q: registry.CATEGORY_ORDER[q.category])
            ],
            "available_now": [p.id for p in use],
        }


# --- session and URL provenance --------------------------------------------------

class ResearchSession:
    """One research conversation. Remembers every URL a result returned, so a
    follow-up fetch can only go where research already led (or where the owner
    explicitly pointed)."""

    def __init__(self, origin: Literal["owner", "skill"] = "skill",
                 user_id: str | None = None):
        self.origin = origin
        self.user_id = user_id
        self._known: set[str] = set()
        self._lock = threading.Lock()

    def remember(self, urls) -> None:
        with self._lock:
            for url in urls:
                if url:
                    self._known.add(searxng.normalize_url(url))

    def may_fetch(self, url: str) -> bool:
        if self.origin == "owner":
            return True
        with self._lock:
            return searxng.normalize_url(url) in self._known


# --- error classification --------------------------------------------------------

def classify(exc: BaseException) -> tuple[str, str]:
    """(error kind from ERROR_KINDS, one-line detail without secrets)."""
    text = " ".join(f"{type(exc).__name__}: {exc}".split())[:200]
    text = re.sub(r"[A-Za-z0-9._%+-]{2,}@[A-Za-z0-9.-]+\.[A-Za-z]{2,}", "[address removed]", text)
    if isinstance(exc, searxng.SearxngError):
        kind = {"unsafe_instance": "policy_refused", "misconfigured": "not_configured"}.get(
            exc.kind, exc.kind)
        return (kind if kind in ERROR_KINDS else "provider_error"), str(exc)[:200]
    if isinstance(exc, connectors.ProviderUnavailable):
        kind = exc.info.get("kind") or "unavailable"
        kind = kind if kind in ("rate_limited", "quota_exhausted") else "unavailable"
        return kind, str(exc.info.get("detail") or exc)[:200]
    if isinstance(exc, connectors.DeadlineExceeded) or isinstance(exc, TimeoutError):
        return "timeout", text
    if isinstance(exc, connectors.RateLimited):
        return "rate_limited", text
    if isinstance(exc, connectors.ConnectFailed):
        return "network", text
    if isinstance(exc, connectors.UnsafeDestination):
        if "could not connect" in str(exc) or "timed out" in str(exc):
            return "network", text
        return "blocked_destination", text
    if isinstance(exc, urllib.error.HTTPError):
        code = exc.code
        if code in (401, 403):
            return "unauthorized", f"HTTP {code}"
        if code == 404 or code == 410:
            return "not_found", f"HTTP {code}"
        if code == 429:
            return "rate_limited", "HTTP 429"
        return "provider_error", f"HTTP {code}"
    if type(exc).__name__ in ("ProviderRefused", "BudgetExhausted"):
        reason = getattr(exc, "reason", "") or ""
        if "budget" in reason or type(exc).__name__ == "BudgetExhausted":
            return "budget_exhausted", text
        if reason == "unauthorized":
            return "unauthorized", text
        return "provider_error", text
    if isinstance(exc, PolicyRefused):
        return "policy_refused", str(exc)[:200]
    if isinstance(exc, (urllib.error.URLError, OSError)):
        return "network", text
    if isinstance(exc, (ValueError, json.JSONDecodeError)):
        return "invalid_response", text
    return "provider_error", text


class PolicyRefused(RuntimeError):
    """The request is not allowed (URL provenance, unauthorized provider)."""


class GatewayError(RuntimeError):
    def __init__(self, message: str, kind: str = "invalid_input"):
        super().__init__(message)
        self.kind = kind


# --- helpers ---------------------------------------------------------------------

def _now() -> str:
    return datetime.datetime.now(datetime.timezone.utc).isoformat()


def _domain(url: str) -> str | None:
    host = (urllib.parse.urlparse(url or "").hostname or "").lower()
    return host[4:] if host.startswith("www.") else (host or None)


_ITEM_FIELDS = {"provider", "method", "source_url", "title", "summary", "published_at",
                "retrieved_at", "external_id", "fingerprint", "reused"}


def to_item(record: dict) -> SourceItem | None:
    url = str(record.get("source_url") or record.get("url") or "").strip()
    title = str(record.get("title") or "").strip()
    if not url.startswith(("http://", "https://")) or not title:
        return None
    extra = {k: v for k, v in record.items()
             if k not in _ITEM_FIELDS and k != "url"
             and isinstance(v, (str, int, float, bool, list, type(None)))}
    provider = str(record.get("provider") or "unknown")
    return SourceItem(
        provider=provider, method=record.get("method"), url=url, domain=_domain(url),
        title=title[:400], summary=record.get("summary"),
        published_at=record.get("published_at"), retrieved_at=record.get("retrieved_at"),
        external_id=record.get("external_id"), fingerprint=record.get("fingerprint"),
        authority=connectors.authority_class(provider, url),
        reused=bool(record.get("reused")), extra=extra,
    )


def _dedupe(items: list[SourceItem]) -> list[SourceItem]:
    seen: set[str] = set()
    out = []
    for item in items:
        key = searxng.normalize_url(item.url)
        if key in seen:
            continue
        seen.add(key)
        out.append(item)
    return out


def _fetch_raw(url: str, timeout: float) -> str:
    """One SSRF-pinned page fetch. Raises the connector's own exceptions."""
    with connectors.call_scope("page_fetch"):
        body = connectors._fetch(url, headers={"Accept": "text/html,application/xhtml+xml,"
                                                         "application/xml;q=0.9,*/*;q=0.5"},
                                 timeout=timeout)
    return body.decode("utf-8", "replace")


_TITLE = re.compile(r"<title[^>]*>(.*?)</title>", re.I | re.S)
_META = re.compile(r"<meta\s+[^>]*>", re.I)
_ATTR = re.compile(r'([a-zA-Z:_-]+)\s*=\s*("([^"]*)"|\'([^\']*)\')')
_LINK = re.compile(r"<link\s+[^>]*>", re.I)
_LANG = re.compile(r"<html[^>]*\slang\s*=\s*[\"']?([A-Za-z-]{2,12})", re.I)
_TIME = re.compile(r"<time[^>]*datetime\s*=\s*[\"']([^\"']{8,40})[\"']", re.I)
_JSONLD_DATE = re.compile(r'"datePublished"\s*:\s*"([^"]{8,40})"')


def _attrs(tag: str) -> dict[str, str]:
    return {m.group(1).lower(): html.unescape(m.group(3) if m.group(3) is not None else m.group(4))
            for m in _ATTR.finditer(tag)}


def page_metadata(markup: str, base_url: str) -> dict:
    """Title, canonical URL, language, publication time and feed links."""
    meta: dict[str, str] = {}
    for tag in _META.findall(markup[:200000]):
        attrs = _attrs(tag)
        key = (attrs.get("property") or attrs.get("name") or attrs.get("itemprop") or "").lower()
        if key and "content" in attrs and key not in meta:
            meta[key] = attrs["content"].strip()
    title = meta.get("og:title")
    if not title:
        found = _TITLE.search(markup[:200000])
        title = connectors.plain_text(found.group(1)) if found else None
    canonical, feeds = None, []
    for tag in _LINK.findall(markup[:200000]):
        attrs = _attrs(tag)
        rel = (attrs.get("rel") or "").lower().split()
        href = attrs.get("href")
        if not href:
            continue
        absolute = urllib.parse.urljoin(base_url, href)
        if "canonical" in rel and not canonical:
            canonical = absolute
        kind = (attrs.get("type") or "").lower()
        if "alternate" in rel and kind in ("application/rss+xml", "application/atom+xml",
                                           "application/feed+json"):
            feeds.append({"url": absolute, "title": attrs.get("title"), "type": kind})
    published = (meta.get("article:published_time") or meta.get("datepublished")
                 or meta.get("date") or meta.get("dc.date"))
    if not published:
        found = _JSONLD_DATE.search(markup[:400000]) or _TIME.search(markup[:200000])
        published = found.group(1) if found else None
    lang = _LANG.search(markup[:5000])
    return {
        "title": (title or "")[:400] or None, "canonical_url": canonical,
        "language": lang.group(1) if lang else None,
        "published_at": _iso(published), "description": meta.get("og:description")
        or meta.get("description"), "feeds": feeds[:10],
    }


def _iso(value) -> str | None:
    if not value:
        return None
    text = str(value).strip()
    try:
        dt = datetime.datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        try:
            dt = datetime.datetime.strptime(text[:10], "%Y-%m-%d")
        except ValueError:
            return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=datetime.timezone.utc)
    return dt.isoformat()


def _trafilatura_available() -> bool:
    try:
        import trafilatura  # noqa: F401
    except ImportError:
        return False
    return True


# --- provider adapters -----------------------------------------------------------
# An adapter answers one (operation, provider) pair: (inp, ctx) -> list[record]
# or a dict with "records" and "document". ``ctx`` carries the session, the
# deadline and the user.

@dataclasses.dataclass
class Ctx:
    session: ResearchSession
    deadline: float
    user: dict | None = None
    policy: Policy = dataclasses.field(default_factory=Policy)
    notes: list[str] = dataclasses.field(default_factory=list)
    # A composite's original question: follow-up queries widen recall but are
    # judged against these words, not their own shorter ones.
    relevance_terms: list[str] | None = None

    def left(self) -> float:
        return self.deadline - time.monotonic()

    def timeout(self, cap: float) -> float:
        left = self.left()
        if left < 0.5:
            raise connectors.DeadlineExceeded("the operation's deadline passed")
        return max(0.5, min(cap, left))


def _require_known(url: str, ctx: Ctx) -> None:
    if not ctx.session.may_fetch(url):
        raise PolicyRefused(
            "this URL did not come from an earlier research result or from the owner; "
            "the gateway does not fetch model-invented URLs")


def _language(inp) -> str | None:
    if getattr(inp, "language", None):
        return inp.language
    if getattr(inp, "region", None):
        return f"en-{inp.region}"
    return None


query_terms = searxng.query_terms
relevant_to = searxng.relevant_to


def _searx(inp, ctx: Ctx, *, engines=None, domain=None, query=None):
    text = query or inp.query
    rows = searxng.search(text, engines=engines, language=_language(inp),
                          time_range=getattr(inp, "time_range", None), domain=domain,
                          max_results=searxng.MAX_RESULTS,
                          timeout=ctx.timeout(8.0))["records"]
    terms = ctx.relevance_terms or query_terms(searxng.sanitize_query(text))
    kept = [r for r in rows if relevant_to(r, terms)]
    if rows and not kept:
        ctx.notes.append(f"searxng: {len(rows)} result(s) dropped as off-topic "
                         "(too few of the query's words)")
    elif len(kept) < len(rows):
        ctx.notes.append(f"searxng: {len(rows) - len(kept)} off-topic result(s) dropped")
    return kept[: getattr(inp, "max_results", 10)]


def _paid_budget(ctx: Ctx):
    from . import web_research

    return web_research.RunBudget(user_id=(ctx.user or {}).get("id"))


def _tavily(inp, ctx: Ctx):
    from . import web_research

    days = {"day": 1, "month": 31, "year": 365}.get(getattr(inp, "time_range", None) or "")
    return web_research.tavily_search(inp.query, max_results=min(inp.max_results, 10),
                                      timeout=ctx.timeout(10.0), days=days,
                                      budget=_paid_budget(ctx))


def _exa(inp, ctx: Ctx):
    from . import web_research

    return web_research.exa_search(inp.query, max_results=min(inp.max_results, 10),
                                   timeout=ctx.timeout(10.0), budget=_paid_budget(ctx))


def _brave_domain(inp, ctx: Ctx):
    rows = connectors.brave_search(inp.query, max_results=inp.max_results,
                                   timeout=int(ctx.timeout(10.0)), site=inp.domain)
    return [r for r in rows if searxng._host_in(r.get("source_url") or "", inp.domain)]


def _local_evidence(query: str, user: dict | None, limit: int) -> list[dict]:
    """Evidence this account already gathered, matching the query's words.

    Full-text first (PostgreSQL tsvector over title/summary/extracted body), so
    accumulated knowledge is found by meaning rather than a literal substring;
    an ILIKE pass keeps a result when the stems miss. Scoped to what belongs to
    the user's own channels: their researched topics, and anything saved
    directly against a channel (references, experiments, feedback).
    """
    if not user or not user.get("id"):
        return []
    words = " ".join(re.findall(r"[A-Za-z0-9][A-Za-z0-9+#.\-]{2,}", query or ""))[:200]
    if not words:
        return []
    from . import db

    columns = ("e.provider, e.method, e.source_url, e.title, e.summary, "
               "e.published_at, e.retrieved_at, e.external_id, e.fingerprint, "
               "e.kind, e.content IS NOT NULL AS has_content, "
               "left(e.content, 4000) AS body")
    scope = (
        "WHERE (e.clipdesk_channel_id IN ("
        "  SELECT ch.id FROM creator_channels ch "
        "  JOIN creator_profiles p ON p.id = ch.profile_id WHERE p.user_id = %s) "
        "  OR e.topic_id IN ("
        "  SELECT r.topic_id FROM research_runs r "
        "  JOIN creator_channels c ON c.id = r.channel_id "
        "  JOIN creator_profiles p ON p.id = c.profile_id "
        "  WHERE p.user_id = %s AND r.topic_id IS NOT NULL))"
    )
    params = [user["id"], user["id"]]
    with db.session() as conn:
        with conn.cursor() as cur:
            try:
                # Scope first, then the match: placeholder order must follow
                # the text exactly (this was mis-aligned once and silently
                # degraded every local search to the substring pass).
                cur.execute(
                    f"SELECT {columns} FROM evidence_items e {scope} "
                    "AND e.search_vector @@ plainto_tsquery('english', %s) "
                    "ORDER BY ts_rank(e.search_vector, "
                    "plainto_tsquery('english', %s)) DESC, "
                    "e.retrieved_at DESC LIMIT %s",
                    [*params, words, words, int(limit) * 3])
                rows = cur.fetchall()
            except Exception:  # noqa: BLE001 - column absent before migration 0102
                rows = []
                # A failed statement aborts the whole transaction, so the
                # substring pass needs a clean one; these are reads only.
                try:
                    conn.rollback()
                except Exception:  # noqa: BLE001
                    pass
            if not rows:
                like = f"%{words}%"
                cur.execute(
                    f"SELECT {columns}, 0 FROM evidence_items e {scope} "
                    "AND (e.title ILIKE %s OR e.summary ILIKE %s OR e.content ILIKE %s) "
                    "ORDER BY e.retrieved_at DESC LIMIT %s",
                    [*params, like, like, like, int(limit) * 3])
                rows = cur.fetchall()
    out = []
    for row in rows:
        out.append({
            "provider": row[0], "method": row[1], "source_url": row[2], "title": row[3],
            "summary": row[4],
            "published_at": row[5].isoformat() if row[5] else None,
            "retrieved_at": row[6].isoformat() if row[6] else None,
            "external_id": row[7], "fingerprint": connectors.logical_fingerprint(row[8]),
            "kind": row[9], "has_content": row[10],
            "text": f"{row[3] or ''} {row[4] or ''} {row[11] or ''}".strip(),
            "reused": True, "local": True,
        })
    # Hybrid: full-text finds candidates cheaply; the local 0.6B embedder (when
    # it is resident) reranks them by meaning, falling back to token overlap.
    # This is a re-rank of a bounded candidate set, not a scan of the corpus.
    try:
        from . import semantic

        # A short bound: the embedder is an enrichment, never a bottleneck.
        out = semantic.rerank(words, out, text_key="text", limit=int(limit),
                              timeout=8.0)
    except Exception:  # noqa: BLE001 - retrieval must work without embeddings
        out = out[:int(limit)]
    for record in out:
        record.pop("text", None)
    return connectors.annotate_freshness(out)


def _github_repos(query: str, *, code_language: str | None, max_results: int,
                  timeout: float) -> list[dict]:
    """Public repositories matching ``query``, most starred first. Keyless.
    Shares the connectors' GitHub pacing and cooldown with issue search."""
    terms = " ".join(re.findall(r"[A-Za-z0-9][A-Za-z0-9+#.\-]*", query or "")[:6])
    if not terms:
        return []
    q = terms + (f" language:{code_language.strip()}" if code_language else "")
    url = "https://api.github.com/search/repositories?" + urllib.parse.urlencode({
        "q": q, "sort": "stars", "order": "desc", "per_page": max(1, min(max_results, 20))})
    with connectors._github_lock:
        if time.monotonic() < connectors._github_blocked_until:
            raise connectors.RateLimited("GitHub search rate limit: cooling down")
        pause = connectors.GITHUB_MIN_INTERVAL - (time.monotonic() - connectors._github_last_call)
        if pause > 0:
            if pause > timeout:
                raise connectors.DeadlineExceeded("GitHub pacing exceeds the time left")
            time.sleep(pause)
        try:
            with connectors.call_scope("github_issues"):
                body = connectors._fetch(url, headers={
                    "Accept": "application/vnd.github+json",
                    "X-GitHub-Api-Version": "2022-11-28"}, timeout=timeout)
        except urllib.error.HTTPError as exc:
            connectors._github_last_call = time.monotonic()
            if exc.code in (403, 429):
                connectors._github_blocked_until = time.monotonic() + connectors.GITHUB_COOLDOWN
                raise connectors.RateLimited(f"GitHub search rate limit (HTTP {exc.code})") from None
            raise
        connectors._github_last_call = time.monotonic()
    data = json.loads(body)
    out = []
    for item in (data or {}).get("items") or []:
        link, name = item.get("html_url"), item.get("full_name")
        if not (link and name):
            continue
        record = connectors._record(
            "github_repos", "search.repositories", link, name,
            external_id=str(item.get("id")) if item.get("id") else None,
            summary=" ".join(str(item.get("description") or "").split())[:400] or None,
            published_at=item.get("pushed_at"))
        record.update({
            "stars": item.get("stargazers_count"), "language": item.get("language"),
            "license": (item.get("license") or {}).get("spdx_id"),
            "archived": bool(item.get("archived")),
            "open_issues": item.get("open_issues_count"),
        })
        out.append(record)
    return out


def _discover_feeds_from_page(url: str, ctx: Ctx) -> dict:
    markup = _fetch_raw(url, ctx.timeout(10.0))
    meta = page_metadata(markup, url)
    feeds = list(meta["feeds"])
    if not feeds:
        # A few conventional paths on the SAME host only; each must parse.
        parsed = urllib.parse.urlparse(url)
        root = f"{parsed.scheme}://{parsed.netloc}"
        for path in ("/feed", "/rss.xml", "/atom.xml"):
            if ctx.left() < 2:
                break
            candidate = root + path
            try:
                items = connectors.feed_items(candidate, max_items=1,
                                              timeout=int(ctx.timeout(6.0)))
            except Exception:  # noqa: BLE001 - a probe that fails is just not a feed
                continue
            if items:
                feeds.append({"url": candidate, "title": None, "type": "probed"})
                break
    records = [connectors._record("page_fetch", "feed.discover", f["url"],
                                  f.get("title") or f["url"]) | {"feed_type": f["type"]}
               for f in feeds]
    return {"records": records, "document": {"page_title": meta["title"],
                                             "feeds_found": len(records)}}


def _curated_feeds(topic: str) -> list[dict]:
    categories = connectors.categories_for_text(topic)
    out = []
    for category, url in connectors.curated_for(categories):
        record = connectors._record("curated_feeds", "registry", url, f"{category} feed: {_domain(url)}")
        record["category"] = category
        record["authority_class"] = connectors.authority_class("rss", url)
        out.append(record)
    return out


def _extract(inp: ExtractDocumentInput, ctx: Ctx) -> dict:
    markup = _fetch_raw(inp.url, ctx.timeout(10.0))
    meta = page_metadata(markup, inp.url)
    text = connectors.extract_text(markup, limit=inp.max_chars)
    words = len(text.split())
    record = connectors._record("page_fetch", "extract", inp.url,
                                meta["title"] or inp.url, summary=text[:800],
                                published_at=meta["published_at"])
    document = {
        "url": inp.url, "canonical_url": meta["canonical_url"], "title": meta["title"],
        "language": meta["language"], "published_at": meta["published_at"],
        "description": meta["description"], "text": text, "word_count": words,
        "truncated": len(text) >= inp.max_chars,
        "extractor": "trafilatura" if _trafilatura_available() else "markup-strip",
        "authority": connectors.authority_class("page_fetch", inp.url),
    }
    return {"records": [record], "document": document}


def _firecrawl_extract(inp: ExtractDocumentInput, ctx: Ctx) -> dict:
    from . import web_research

    rows = web_research.firecrawl_extract(inp.url, timeout=ctx.timeout(15.0),
                                          budget=_paid_budget(ctx))
    text = (rows[0].get("summary") if rows else "") or ""
    return {"records": rows, "document": {
        "url": inp.url, "title": rows[0].get("title") if rows else None,
        "text": text[: inp.max_chars], "word_count": len(text.split()),
        "extractor": "firecrawl", "published_at": rows[0].get("published_at") if rows else None}}


_CLAIM_STOP = {"that", "this", "with", "from", "have", "were", "will", "about", "there",
               "their", "which", "would", "could", "should", "than", "then", "into"}


def _verify(inp: VerifySourceInput, ctx: Ctx) -> dict:
    started = _now()
    markup = _fetch_raw(inp.url, ctx.timeout(10.0))
    meta = page_metadata(markup, inp.url)
    text = connectors.extract_text(markup, limit=60000).lower()
    published = meta["published_at"]
    age_days = None
    if published:
        try:
            age = datetime.datetime.now(datetime.timezone.utc) - datetime.datetime.fromisoformat(published)
            age_days = max(0, age.days)
        except ValueError:
            age_days = None
    document: dict[str, Any] = {
        "url": inp.url, "reachable": True, "checked_at": started,
        "https": inp.url.startswith("https://"), "domain": _domain(inp.url),
        "authority": connectors.authority_class("page_fetch", inp.url),
        "title": meta["title"], "published_at": published, "age_days": age_days,
        "canonical_url": meta["canonical_url"], "word_count": len(text.split()),
        "method": "lexical: claim words present on the page; not a fact-check",
    }
    if inp.claim:
        terms = sorted({w for w in re.findall(r"[a-z0-9][a-z0-9'-]{3,}", inp.claim.lower())
                        if w not in _CLAIM_STOP})
        found = [t for t in terms if t in text]
        ratio = (len(found) / len(terms)) if terms else 0.0
        document.update({
            "claim_terms_total": len(terms), "claim_terms_found": len(found),
            "claim_terms_missing": [t for t in terms if t not in found][:20],
            "claim_support": ("terms_present" if ratio >= 0.8 else
                              "partial" if ratio >= 0.4 else "absent"),
        })
    record = connectors._record("page_fetch", "verify", inp.url, meta["title"] or inp.url,
                                published_at=published)
    return {"records": [record], "document": document}


def _trend_clusters(records: list[dict], limit: int = 8) -> list[dict]:
    """Recurring subjects across recent items: intelligence.cluster_records'
    title-overlap heuristic, labelled as such. Singletons are not trends."""
    from . import intelligence

    try:
        clusters = intelligence.cluster_records(
            [dict(r) for r in records if r.get("title") and r.get("provider")])
    except Exception:  # noqa: BLE001 - clustering is a summary, never a failure
        return []
    out = []
    for cluster in clusters:
        if int(cluster.get("members") or 0) < 2:
            continue
        out.append({
            "label": cluster.get("title"), "size": cluster.get("members"),
            "providers": cluster.get("providers") or [],
            "latest": cluster.get("newest"), "age_days": cluster.get("age_days"),
            "corroboration": cluster.get("corroboration"),
            "freshness": cluster.get("freshness"), "score": cluster.get("score"),
            "method": "title-overlap clusters (heuristic, not a measured trend)",
        })
    return out[:limit]


def _recent(records: list[dict], days: int) -> list[dict]:
    cutoff = datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(days=days)
    out = []
    for record in records:
        published = _iso(record.get("published_at"))
        if published and datetime.datetime.fromisoformat(published) < cutoff:
            continue
        out.append(record)
    return out


def _trend_rss(inp: DiscoverTrendsInput, ctx: Ctx) -> list[dict]:
    categories = inp.categories or connectors.categories_for_text(inp.topic)
    feeds = connectors.curated_for(categories)[:8]
    words = [w for w in connectors.concept_terms(inp.topic) if w][:6] or [inp.topic]
    out: list[dict] = []
    pool = ThreadPoolExecutor(max_workers=min(4, max(1, len(feeds))))
    try:
        futures = [pool.submit(connectors.feed_items, url, words, 30,
                               int(ctx.timeout(8.0))) for _, url in feeds]
        done, _ = wait(futures, timeout=max(0.5, ctx.left() - 0.5))
        for future in done:
            try:
                out += future.result()
            except Exception:  # noqa: BLE001 - one dead feed is not the lane failing
                continue
    finally:
        pool.shutdown(wait=False, cancel_futures=True)
    return _recent(out, inp.window_days)


def _trend_gdelt(inp: DiscoverTrendsInput, ctx: Ctx) -> list[dict]:
    terms = connectors.concept_terms(inp.topic)[:3] or [inp.topic]
    query = connectors.gdelt_query(terms)
    if not query:
        return []
    return _recent(connectors.gdelt_articles(query, max_records=30,
                                             timeout=int(ctx.timeout(8.0))), inp.window_days)


def _trend_youtube(inp: DiscoverTrendsInput, ctx: Ctx) -> list[dict]:
    after = (datetime.datetime.now(datetime.timezone.utc)
             - datetime.timedelta(days=inp.window_days)).isoformat()
    return connectors.youtube_search(inp.topic, published_after=after, max_results=10,
                                     timeout=int(ctx.timeout(10.0)))


def _video_youtube(inp: SearchVideoMetadataInput, ctx: Ctx) -> list[dict]:
    if not inp.query:
        return []
    after = (datetime.datetime.now(datetime.timezone.utc)
             - datetime.timedelta(days=inp.published_within_days)).isoformat()
    return connectors.youtube_search(inp.query, published_after=after,
                                     max_results=inp.max_results, timeout=int(ctx.timeout(10.0)))


def _video_feed(inp: SearchVideoMetadataInput, ctx: Ctx) -> list[dict]:
    if not inp.channel_id:
        return []
    url = connectors.reference_feed_url(inp.channel_id)
    keywords = [inp.query] if inp.query else None
    rows = connectors.feed_items(url, keywords, inp.max_results, int(ctx.timeout(8.0)))
    for row in rows:
        row["provider"] = "youtube_feeds"
        row["channel_id"] = inp.channel_id
    return _recent(rows, inp.published_within_days)


def _releases(inp: SearchReleasesInput, ctx: Ctx) -> list[dict]:
    from . import topic_discovery

    repos = [inp.repo] if inp.repo else topic_discovery.repos_for_text(inp.text or "")
    if not repos:
        raise GatewayError("no public release feed is mapped for this text; "
                           "pass repo as owner/name", "not_found")
    out: list[dict] = []
    for repo in repos[:3]:
        if ctx.left() < 1:
            break
        out += topic_discovery.release_lane(repo)[: inp.max_items]
    return out


Adapter = Callable[[Any, Ctx], Any]

# operation -> provider id -> adapter. The registry decides the order and who
# may be asked; this table only says who CAN answer each operation.
ADAPTERS: dict[str, dict[str, Adapter]] = {
    "search_web": {
        "searxng": lambda inp, ctx: _searx(inp, ctx),
        "brave": lambda inp, ctx: connectors.brave_search(
            inp.query, max_results=inp.max_results, timeout=int(ctx.timeout(10.0))),
        "tavily": _tavily,
        "exa": _exa,
    },
    "search_domain": {
        "searxng": lambda inp, ctx: _searx(inp, ctx, domain=inp.domain),
        "brave": _brave_domain,
    },
    "discover_feeds": {
        "curated_feeds": lambda inp, ctx: _curated_feeds(inp.topic) if inp.topic else [],
        "page_fetch": lambda inp, ctx: (_discover_feeds_from_page(inp.url, ctx)
                                        if inp.url else []),
    },
    "read_feed": {
        "rss": lambda inp, ctx: connectors.feed_items(
            inp.url, inp.keywords or None, inp.max_items, int(ctx.timeout(8.0))),
    },
    "fetch_document": {
        "page_fetch": lambda inp, ctx: (lambda raw: {
            "records": [], "document": {
                "url": inp.url, "chars": len(raw), "truncated": len(raw) > inp.max_chars,
                "content": raw[: inp.max_chars]}})(_fetch_raw(inp.url, ctx.timeout(10.0))),
    },
    "extract_document": {"page_fetch": _extract, "firecrawl": _firecrawl_extract},
    "search_questions": {
        "stackexchange": lambda inp, ctx: connectors.stackexchange_search(
            inp.query, max_results=min(inp.max_results, 10), timeout=int(ctx.timeout(8.0))),
        "searxng": lambda inp, ctx: _searx(inp, ctx, engines=searxng.QUESTION_ENGINES),
        "github_issues": lambda inp, ctx: connectors.github_issues_search(
            inp.query, max_results=min(inp.max_results, 10), timeout=int(ctx.timeout(8.0))),
        "reddit": lambda inp, ctx: connectors.reddit_search(
            inp.query, max_results=inp.max_results, timeout=int(ctx.timeout(10.0))),
    },
    "search_repositories": {
        "github_repos": lambda inp, ctx: _github_repos(
            inp.query, code_language=inp.code_language, max_results=inp.max_results,
            timeout=ctx.timeout(8.0)),
        "searxng": lambda inp, ctx: _searx(inp, ctx, engines=searxng.CODE_ENGINES),
    },
    "search_releases": {"github_releases": _releases},
    "discover_trends": {"rss": _trend_rss, "gdelt": _trend_gdelt, "youtube": _trend_youtube},
    "search_video_metadata": {"youtube_feeds": _video_feed, "youtube": _video_youtube},
    "retrieve_permitted_comments": {
        "youtube_comments": lambda inp, ctx: connectors.youtube_comment_questions(
            inp.video_id, max_results=inp.max_results, timeout=int(ctx.timeout(10.0))),
    },
    "verify_source": {"page_fetch": _verify},
}


OPERATIONS: dict[str, OperationSpec] = {spec.name: spec for spec in (
    OperationSpec("search_web", "General web discovery, free first.", SearchWebInput,
                  "web.search", 20.0, 2, 8, NETWORK_RETRY, 900,
                  "one SearXNG request; paid search only on opt-in within its budgets"),
    OperationSpec("search_domain", "Search inside one domain; results are host-filtered.",
                  SearchDomainInput, "web.domain", 20.0, 2, 6, NETWORK_RETRY, 900,
                  "one request per provider"),
    OperationSpec("discover_feeds", "Find RSS/Atom feeds for a page, or curated feeds "
                  "for a topic.", DiscoverFeedsInput, "feed.discover", 20.0, 2, 1,
                  NO_RETRY, 3600, "one page + at most 3 same-host probes",
                  url_policy="known_or_owner"),
    OperationSpec("read_feed", "Read one RSS/Atom feed.", ReadFeedInput, "feed.read",
                  15.0, 1, 1, NETWORK_RETRY, 900, "one fetch", url_policy="known_or_owner"),
    OperationSpec("fetch_document", "Fetch one public page (raw, capped).",
                  FetchDocumentInput, "document.fetch", 15.0, 1, 1, NETWORK_RETRY, 600,
                  "one fetch, 2 MB cap", url_policy="known_or_owner",
                  output="GatewayResult.document"),
    OperationSpec("extract_document", "Readable text and metadata of one page.",
                  ExtractDocumentInput, "document.extract", 20.0, 2, 1, NETWORK_RETRY, 3600,
                  "one fetch; paid extraction only on opt-in", url_policy="known_or_owner",
                  output="GatewayResult.document"),
    OperationSpec("search_questions", "Real audience questions and problems.",
                  SearchQuestionsInput, "questions.search", 20.0, 3, 10, NO_RETRY, 900,
                  "Stack Exchange backoff and GitHub 10/min are honoured"),
    OperationSpec("search_repositories", "Public code repositories.",
                  SearchRepositoriesInput, "repos.search", 15.0, 2, 8, NO_RETRY, 3600,
                  "GitHub 10 searches/min shared with issue search"),
    OperationSpec("search_releases", "A project's own release notes.",
                  SearchReleasesInput, "releases.search", 15.0, 1, 1, NETWORK_RETRY, 1800,
                  "at most 3 release feeds"),
    OperationSpec("discover_trends", "Recurring subjects in recent news, feeds and "
                  "(with a key) uploads.", DiscoverTrendsInput, "trends.discover", 25.0, 3,
                  999, NO_RETRY, 1800, "8 feeds, 1 GDELT query, 1 YouTube search (100 units)",
                  output="GatewayResult.items + document.clusters"),
    OperationSpec("search_video_metadata", "Video titles, dates and channels.",
                  SearchVideoMetadataInput, "video.metadata", 15.0, 2, 10, NO_RETRY, 1800,
                  "YouTube search costs 100 units; channel feeds are keyless"),
    OperationSpec("retrieve_permitted_comments", "Question-shaped top-level comments "
                  "(no author data).", RetrieveCommentsInput, "comments.permitted", 15.0,
                  1, 1, NO_RETRY, 3600, "1 YouTube unit"),
    OperationSpec("verify_source", "Reachability, authority, date and claim-word "
                  "presence for one URL.", VerifySourceInput, "source.verify", 15.0, 1, 1,
                  NETWORK_RETRY, 600, "one fetch", url_policy="known_or_owner",
                  output="GatewayResult.document"),
    OperationSpec("research_question", "Local evidence, audience questions and the web "
                  "for one question, then read the strongest pages.",
                  ResearchQuestionInput, "local.search", 45.0, 6, 999, NO_RETRY, 900,
                  "bounded composition of the operations above",
                  output="GatewayResult.items + document.pages"),
    OperationSpec("research_topic", "The full topic sweep used by research runs "
                  "(intelligence.collect_evidence).", ResearchTopicInput, "local.search",
                  60.0, 99, 999, NO_RETRY, 0, "the sweep's own per-lane budgets",
                  output="GatewayResult.items + document.coverage"),
)}

assert set(ADAPTERS) | {"research_question", "research_topic"} == set(OPERATIONS)


# --- execution -------------------------------------------------------------------

_result_cache: dict[str, tuple[float, dict]] = {}
_cache_lock = threading.Lock()


def _cache_key(name: str, inp: _In, policy: Policy, user: dict | None) -> str:
    raw = json.dumps([name, inp.model_dump(), policy.allow_paid, sorted(policy.authorized),
                      policy.providers, (user or {}).get("id")], sort_keys=True, default=str)
    return hashlib.sha256(raw.encode()).hexdigest()


def reset_cache() -> None:
    with _cache_lock:
        _result_cache.clear()


def _call(adapter: Adapter, inp, ctx: Ctx, retry: RetryPolicy):
    attempt = 0
    while True:
        attempt += 1
        try:
            return adapter(inp, ctx)
        except Exception as exc:  # noqa: BLE001 - classified by the caller
            kind, _ = classify(exc)
            if attempt >= retry.attempts or kind not in retry.on or ctx.left() < 2:
                raise
            time.sleep(min(retry.backoff_seconds, max(0.0, ctx.left() - 1)))


def _run_providers(spec: OperationSpec, inp, ctx: Ctx) -> tuple[list[dict], dict | None,
                                                                 list[ProviderOutcome]]:
    use, skipped = registry.route(spec.capability, ctx.policy)
    adapters = ADAPTERS[spec.name]
    outcomes = [ProviderOutcome(provider=s["provider"], category=s["category"],
                                status="skipped", detail=s["reason"])
                for s in skipped if s["provider"] in adapters]
    records: list[dict] = []
    document: dict | None = None
    asked = 0
    for provider in use:
        adapter = adapters.get(provider.id)
        if adapter is None:
            continue
        if asked >= spec.max_providers or len(records) >= spec.enough:
            outcomes.append(ProviderOutcome(
                provider=provider.id, category=provider.category.value, status="skipped",
                detail="not needed: earlier providers already answered"))
            continue
        if ctx.left() < 1.0:
            outcomes.append(ProviderOutcome(
                provider=provider.id, category=provider.category.value, status="skipped",
                error_kind="timeout", detail="the operation's deadline was reached"))
            continue
        asked += 1
        started = time.monotonic()
        try:
            got = _call(adapter, inp, ctx, spec.retry)
        except Exception as exc:  # noqa: BLE001 - one provider failing is a partial result
            kind, detail = classify(exc)
            outcomes.append(ProviderOutcome(
                provider=provider.id, category=provider.category.value, status="failed",
                error_kind=kind, detail=detail,
                elapsed_ms=int((time.monotonic() - started) * 1000)))
            continue
        if isinstance(got, dict):
            rows = list(got.get("records") or [])
            document = document or got.get("document")
        else:
            rows = list(got or [])
        for row in rows:
            row.setdefault("provider", provider.id)
        records += rows
        outcomes.append(ProviderOutcome(
            provider=provider.id, category=provider.category.value,
            status="ok" if (rows or (isinstance(got, dict) and got.get("document"))) else "empty",
            count=len(rows), elapsed_ms=int((time.monotonic() - started) * 1000)))
    return records, document, outcomes


def _status_of(items: list, document: dict | None, outcomes: list[ProviderOutcome]) -> str:
    failed = any(o.status == "failed" for o in outcomes)
    answered = any(o.status in ("ok", "empty") for o in outcomes)
    if items or document:
        return "partial" if failed else "complete"
    if answered:
        return "empty"
    return "unavailable"


def _as_record(item: SourceItem) -> dict:
    return {**item.extra, **item.model_dump(exclude={"extra"}), "source_url": item.url}


def _research_question(inp: ResearchQuestionInput, ctx: Ctx) -> tuple[list[dict], dict, list]:
    """Local first, then audience questions and the web, then read the best
    pages. A deterministic, bounded loop (plan → search → gap check → read)."""
    outcomes: list[ProviderOutcome] = []
    records: list[dict] = []
    started = time.monotonic()
    try:
        local = _local_evidence(inp.question, ctx.user, 8)
        outcomes.append(ProviderOutcome(provider="local_evidence", category="LOCAL",
                                        status="ok" if local else "empty", count=len(local),
                                        elapsed_ms=int((time.monotonic() - started) * 1000)))
        records += local
    except Exception as exc:  # noqa: BLE001
        kind, detail = classify(exc)
        outcomes.append(ProviderOutcome(provider="local_evidence", category="LOCAL",
                                        status="failed", error_kind=kind, detail=detail))
    terms = query_terms(inp.question)
    ctx.relevance_terms = terms or None
    queries = [inp.question]
    if len(terms) >= 2:
        queries.append(" ".join(terms[:5]))
    sub_budget = max(5.0, ctx.left() / 3)
    for name, payload in (("search_questions", {"query": inp.question[:300], "max_results": 8}),
                          ("search_web", {"query": queries[-1][:300], "max_results": 8,
                                          "time_range": inp.time_range})):
        if ctx.left() < 3:
            break
        sub = _execute_inner(name, payload, ctx, timeout=min(sub_budget, ctx.left() - 1))
        records += [_as_record(i) for i in sub.items]
        outcomes += sub.providers
        ctx.notes += [w for w in sub.warnings if w not in ctx.notes]
    # Gap check: thin coverage gets one broader follow-up (the three most
    # distinctive words), never an unbounded loop.
    if len(records) < 4 and len(terms) > 3 and ctx.left() > 4:
        queries.append(" ".join(terms[:3]))
        sub = _execute_inner("search_web", {"query": queries[-1], "max_results": 8},
                             ctx, timeout=min(sub_budget, ctx.left() - 1))
        records += [_as_record(i) for i in sub.items]
        outcomes += sub.providers
        ctx.notes += [w for w in sub.warnings if w not in ctx.notes]
    pages: list[dict] = []
    if inp.max_documents:
        ranked = sorted(
            (r for r in records if not r.get("local")),
            key=lambda r: (connectors.is_authoritative({"provider": r.get("provider"),
                                                        "source_url": r.get("source_url")}),
                           bool(r.get("published_at"))), reverse=True)
        for record in ranked[: inp.max_documents]:
            if ctx.left() < 3:
                break
            sub = _execute_inner("extract_document",
                                 {"url": record["source_url"], "max_chars": 4000},
                                 ctx, timeout=min(12.0, ctx.left() - 1))
            outcomes += sub.providers
            if sub.document:
                pages.append({k: sub.document.get(k) for k in
                              ("url", "title", "published_at", "word_count", "text",
                               "authority", "extractor")})
    return records, {"queries": queries, "pages": pages}, outcomes


def _research_topic(inp: ResearchTopicInput, ctx: Ctx) -> tuple[list[dict], dict, list]:
    from . import intelligence

    topic = {"name": inp.name, "keywords": inp.keywords, "categories": inp.categories,
             "region": inp.region, "language": inp.language}
    plan = intelligence.source_plan(topic)
    if not ctx.policy.allow_paid or not getattr(settings, "research_gateway_allow_paid", False):
        paid = {p.id for p in registry.PROVIDERS if p.category is Category.OPTIONAL_PAID}
        paid.add("socialcrawl")
        dropped = [s for s in plan["sources"] if s["source"] in paid]
        plan = {**plan,
                "sources": [s for s in plan["sources"] if s["source"] not in paid],
                "skipped": plan["skipped"] + [
                    {"source": s["source"],
                     "reason": "paid provider; this gateway request did not opt in"}
                    for s in dropped]}
    records, counters = intelligence.collect_evidence(
        topic, plan, deadline=max(5.0, ctx.left() - 2), user_id=(ctx.user or {}).get("id"))
    outcomes = []
    failures = counters.get("failures") or {}
    for row in counters.get("sources_queried") or []:
        name = row.get("source")
        evidence = int(row.get("evidence") or 0)
        failure = failures.get(name) if isinstance(failures.get(name), dict) else None
        failed = int(row.get("failed") or 0) and not evidence
        outcomes.append(ProviderOutcome(
            provider=name, category=_category_of(name),
            status="failed" if failed else ("ok" if evidence else "empty"),
            count=evidence,
            error_kind=(failure or {}).get("reason") if failed else None,
            detail=(failure or {}).get("detail") if failed else None))
    for entry in plan["skipped"]:
        outcomes.append(ProviderOutcome(provider=entry["source"],
                                        category=_category_of(entry["source"]),
                                        status="skipped", detail=entry.get("reason")))
    coverage = {k: counters.get(k) for k in (
        "requests", "retrieved", "duplicates_removed", "evidence", "providers",
        "coverage", "unavailable", "fallback_used") if k in counters}
    return records, {"coverage": coverage, "plan": [s["source"] for s in plan["sources"]]}, outcomes


def _category_of(provider: str) -> str:
    spec = registry.BY_ID.get(provider)
    if spec:
        return spec.category.value
    if provider in ("socialcrawl",):
        return Category.OPTIONAL_PAID.value
    if provider in ("web_search", "quora"):
        return Category.FREE_QUOTA.value
    if provider in ("references",):
        return Category.KEYLESS.value
    return Category.KEYLESS.value if provider in connectors._KEYLESS else "UNKNOWN"


def _execute_inner(name: str, payload: dict, ctx: Ctx, *, timeout: float) -> GatewayResult:
    inner = Ctx(session=ctx.session, deadline=time.monotonic() + max(1.0, timeout),
                user=ctx.user, policy=ctx.policy, relevance_terms=ctx.relevance_terms)
    return execute(name, payload, session=ctx.session, user=ctx.user, policy=ctx.policy,
                   _ctx=inner)


def execute(name: str, payload: dict | None, *, session: ResearchSession | None = None,
            user: dict | None = None, policy: Policy | None = None,
            _ctx: Ctx | None = None) -> GatewayResult:
    """Run one operation. Never raises for a provider failure: the result says
    what happened. Raises ``GatewayError`` only for an unknown operation."""
    spec = OPERATIONS.get(name)
    if spec is None:
        raise GatewayError(f"unknown research operation: {name}", "invalid_input")
    started = time.monotonic()
    session = session or ResearchSession(origin="skill", user_id=(user or {}).get("id"))
    policy = policy or Policy()
    try:
        inp = spec.input_model.model_validate(payload or {})
    except ValidationError as exc:
        return GatewayResult(
            operation=name, status="invalid", retrieved_at=_now(),
            warnings=[f"{'.'.join(str(p) for p in e['loc'])}: {e['msg']}"
                      for e in exc.errors()][:10])
    if name == "discover_feeds" and not (inp.url or inp.topic):
        return GatewayResult(operation=name, status="invalid", retrieved_at=_now(),
                             warnings=["give url (a page) or topic"])
    if name == "search_video_metadata" and not (inp.query or inp.channel_id):
        return GatewayResult(operation=name, status="invalid", retrieved_at=_now(),
                             warnings=["give query or channel_id"])
    if spec.url_policy == "known_or_owner":
        url = getattr(inp, "url", None)
        if url and not session.may_fetch(url):
            return GatewayResult(
                operation=name, status="invalid", retrieved_at=_now(),
                providers=[ProviderOutcome(provider="page_fetch", category="KEYLESS",
                                           status="skipped", error_kind="policy_refused",
                                           detail="URL not from a prior result or the owner")],
                warnings=["the gateway only fetches URLs returned by earlier research "
                          "results or typed by the owner"])
    key = _cache_key(name, inp, policy, user) if spec.cache_seconds else None
    if key and _ctx is not None and _ctx.relevance_terms:
        # Filtered by a parent question's words: a different answer than the
        # same query on its own, so a different cache entry.
        key += ":" + ",".join(_ctx.relevance_terms)
    if key:
        with _cache_lock:
            hit = _result_cache.get(key)
        if hit and time.monotonic() - hit[0] < spec.cache_seconds:
            result = GatewayResult.model_validate(hit[1])
            result.cached = True
            session.remember(i.url for i in result.items)
            return result
    ctx = _ctx or Ctx(session=session, deadline=started + spec.timeout, user=user,
                      policy=policy)
    warnings: list[str] = []
    try:
        if name == "research_question":
            records, document, outcomes = _research_question(inp, ctx)
        elif name == "research_topic":
            records, document, outcomes = _research_topic(inp, ctx)
        else:
            records, document, outcomes = _run_providers(spec, inp, ctx)
    except GatewayError as exc:
        return GatewayResult(operation=name, status="empty" if exc.kind == "not_found"
                             else "invalid", retrieved_at=_now(), warnings=[str(exc)],
                             elapsed_ms=int((time.monotonic() - started) * 1000))
    items = _dedupe([i for i in (to_item(r) for r in records) if i is not None])
    if name == "discover_trends":
        document = {"clusters": _trend_clusters(records),
                    "window_days": inp.window_days}
        items = sorted(items, key=lambda i: i.published_at or "", reverse=True)
        items = items[: inp.max_results]
    elif hasattr(inp, "max_results") and name not in ("research_question",):
        items = items[: inp.max_results]
    warnings += [n for n in ctx.notes if n not in warnings]
    if not any(o.status in ("ok", "empty", "failed") for o in outcomes):
        warnings.append("no provider could answer: see providers[].detail for each reason")
    # A composite always carries a document (queries, clusters, coverage); it
    # is not an answer by itself. Only items count for those.
    composite = name in ("research_question", "research_topic", "discover_trends")
    status = _status_of(items, None if composite else document, outcomes)
    if status == "unavailable" and not outcomes:
        warnings.append("no provider offers this capability in this deployment")
    session.remember(i.url for i in items)
    if document and isinstance(document.get("pages"), list):
        session.remember(p.get("url") for p in document["pages"])
    result = GatewayResult(
        operation=name, status=status, items=items, document=document, providers=outcomes,
        retrieved_at=_now(), elapsed_ms=int((time.monotonic() - started) * 1000),
        warnings=warnings)
    if key and status in ("complete", "empty"):
        with _cache_lock:
            if len(_result_cache) > 500:
                _result_cache.clear()
            _result_cache[key] = (time.monotonic(), result.model_dump())
    return result


# --- HTTP ------------------------------------------------------------------------

def _policy_from(raw: dict | None) -> Policy:
    try:
        parsed = PolicyInput.model_validate(raw or {})
    except ValidationError as exc:
        raise HTTPException(422, "invalid policy: " + "; ".join(e["msg"] for e in exc.errors()))
    return Policy(allow_paid=parsed.allow_paid, authorized=frozenset(parsed.authorized),
                  providers=tuple(parsed.providers) if parsed.providers is not None else None)


@router.get("/research/gateway/operations")
def list_operations(request: Request):
    from .users import current_user

    current_user(request)
    return {"operations": [spec.public() for spec in OPERATIONS.values()],
            "error_kinds": list(ERROR_KINDS)}


@router.get("/research/gateway/providers")
def list_providers(request: Request):
    from .users import current_user

    current_user(request)
    return {"providers": registry.overview(),
            "paid_enabled": bool(getattr(settings, "research_gateway_allow_paid", False)),
            "categories": [c.value for c in Category]}


# Operations that do real research work count against the daily allowance.
_METERED = {"research_question", "research_topic", "discover_trends"}


@router.post("/research/gateway/{operation}")
def run_operation(operation: str, request: Request, payload: dict):
    from .users import current_user

    user = current_user(request)
    if operation not in OPERATIONS:
        raise HTTPException(404, f"unknown research operation: {operation}")
    body = dict(payload or {})
    policy = _policy_from(body.pop("policy", None))
    if operation in _METERED:
        from . import user_limits

        user_limits.enforce(user, "research")
    session = ResearchSession(origin="owner", user_id=user["id"])
    result = execute(operation, body, session=session, user=user, policy=policy)
    return result.model_dump()


@router.get("/admin/research/searxng")
def searxng_health(request: Request):
    from .users import require_admin

    require_admin(request)
    return searxng.health()
