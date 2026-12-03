"""Daily topic discovery: what happened TODAY that this channel should cover.

Trending used to mine recurring phrases out of YouTube titles. That produced
junk ("Edit Gta", "Kaise Banaye"), spent a shared quota, and timed out when
YouTube and GDELT were down. Discovery instead reads dated, authorized and free
sources first, for the channel's own subjects, on the channel's local day:

1. GitHub release feeds of projects that belong to the channel's niches
   (``github.com/<repo>/releases.atom``: public Atom, no API quota);
2. official release notes, changelogs and project blogs (RSS/Atom);
3. GDELT news (one query, skipped instantly while its circuit is open);
4. GitHub issues created today in the same projects (one search);
5. YouTube only when its quota and the caller's trending allowance allow;
   SocialCrawl only when its daily budget allows (never otherwise).

Every lane runs under its provider's timeouts and one hard scan deadline
(``connectors.call_scope``), at most ``WORKERS`` at once. A provider that is
unavailable is skipped without a request and reported with its reset time.

Each suggestion is specific (a named project, release, event or problem) and
carries why it matters today, why it fits the channel, the audience need, its
dated sources, 2-3 angles, a freshness label and its uncertainty. Vague
candidates are rejected with the reason. No model call: a scan is seconds.
"""
from __future__ import annotations

import datetime
import hashlib
import json
import re
import threading
import time
import urllib.parse
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait

from . import connectors

WORKERS = 6
SCAN_DEADLINE = 25.0          # hard deadline for one scan, seconds
MAX_SCAN_DEADLINE = 30.0
WINDOW_HOURS = 72             # "today", "yesterday" and the day before
MAX_SUGGESTIONS = 10
MAX_RELEASE_FEEDS = 12
MAX_CHANGELOG_FEEDS = 6
FRESH_SECONDS = 2 * 3600      # a stored scan is served as fresh this long
FEED_CACHE_SECONDS = 20 * 60  # one feed is fetched at most this often per process

# --- source catalog ---------------------------------------------------------------
# Tags a channel can map to, the words that select them, and their sources.
# Every feed below answered with dated entries when it was added (2026-12-03).

TAGS: dict[str, dict] = {
    "open_source": {
        "label": "open-source software",
        "match": ("open source", "open-source", "oss", "foss", "linux", "github",
                  "free software", "maintainer"),
        "repos": ("ollama/ollama", "ggml-org/llama.cpp", "home-assistant/core",
                  "immich-app/immich", "nextcloud/server", "jellyfin/jellyfin",
                  "neovim/neovim", "astral-sh/uv", "zed-industries/zed",
                  "n8n-io/n8n", "open-webui/open-webui", "coollabsio/coolify"),
        "feeds": ("https://lwn.net/headlines/rss", "https://www.kernel.org/feeds/kdist.xml",
                  "https://blog.github.com/changelog/feed/"),
    },
    "ai_agents": {
        "label": "AI agents and automation",
        "match": ("ai agent", "agents", "automation", "llm", "machine learning",
                  "artificial intelligence", "ai ", "genai", "chatbot", "local ai"),
        "repos": ("ollama/ollama", "ggml-org/llama.cpp", "vllm-project/vllm",
                  "langchain-ai/langchain", "crewAIInc/crewAI", "microsoft/autogen",
                  "openai/codex", "anthropics/claude-code", "n8n-io/n8n",
                  "open-webui/open-webui", "huggingface/transformers"),
        "feeds": ("https://huggingface.co/blog/feed.xml",),
    },
    "self_hosting": {
        "label": "home lab and self-hosting",
        "match": ("self-host", "self host", "selfhost", "home lab", "homelab",
                  "home server", "nas", "raspberry pi", "home assistant"),
        "repos": ("immich-app/immich", "jellyfin/jellyfin", "nextcloud/server",
                  "home-assistant/core", "coollabsio/coolify", "traefik/traefik",
                  "tailscale/tailscale", "louislam/uptime-kuma",
                  "paperless-ngx/paperless-ngx", "syncthing/syncthing",
                  "AdguardTeam/AdGuardHome", "portainer/portainer"),
        "feeds": ("https://www.home-assistant.io/atom.xml",),
    },
    "dev_productivity": {
        "label": "developer productivity",
        "match": ("developer", "productivity", "programming", "coding", "devops",
                  "software engineer", "dev tools", "developer tools", "editor", "ide"),
        "repos": ("microsoft/vscode", "neovim/neovim", "zed-industries/zed",
                  "astral-sh/uv", "cli/cli", "oven-sh/bun", "denoland/deno",
                  "nodejs/node", "rust-lang/rust", "docker/compose"),
        "feeds": ("https://code.visualstudio.com/feed.xml",
                  "https://blog.github.com/changelog/feed/",
                  "https://blog.rust-lang.org/feed.xml",
                  "https://nodejs.org/en/feed/blog.xml",
                  "https://blog.python.org/feeds/posts/default"),
    },
    "cloud_native": {
        "label": "containers and cloud-native",
        "match": ("kubernetes", "k8s", "docker", "container", "cloud native", "devops"),
        "repos": ("kubernetes/kubernetes", "docker/compose", "traefik/traefik",
                  "portainer/portainer"),
        "feeds": ("https://kubernetes.io/feed.xml",),
    },
    "tech_news": {
        "label": "technology news",
        "match": ("tech news", "technology", "tech ", "gadgets", "startups"),
        "repos": (),
        "feeds": tuple(connectors.CURATED_FEEDS.get("technology", ())),
    },
}

# Project display names (repo -> name), when the repo name is not the brand.
PROJECT_NAMES = {
    "ggml-org/llama.cpp": "llama.cpp", "home-assistant/core": "Home Assistant",
    "immich-app/immich": "Immich", "nextcloud/server": "Nextcloud",
    "astral-sh/uv": "uv", "zed-industries/zed": "Zed", "n8n-io/n8n": "n8n",
    "open-webui/open-webui": "Open WebUI", "coollabsio/coolify": "Coolify",
    "vllm-project/vllm": "vLLM", "langchain-ai/langchain": "LangChain",
    "crewAIInc/crewAI": "CrewAI", "microsoft/autogen": "AutoGen",
    "openai/codex": "OpenAI Codex CLI", "anthropics/claude-code": "Claude Code",
    "huggingface/transformers": "Transformers", "louislam/uptime-kuma": "Uptime Kuma",
    "paperless-ngx/paperless-ngx": "Paperless-ngx", "AdguardTeam/AdGuardHome": "AdGuard Home",
    "microsoft/vscode": "VS Code", "cli/cli": "GitHub CLI", "oven-sh/bun": "Bun",
    "denoland/deno": "Deno", "nodejs/node": "Node.js", "rust-lang/rust": "Rust",
    "docker/compose": "Docker Compose", "kubernetes/kubernetes": "Kubernetes",
    "traefik/traefik": "Traefik", "tailscale/tailscale": "Tailscale",
    "syncthing/syncthing": "Syncthing", "portainer/portainer": "Portainer",
    "ollama/ollama": "Ollama", "jellyfin/jellyfin": "Jellyfin", "neovim/neovim": "Neovim",
}
PUBLISHERS = {
    "lwn.net": "LWN.net", "www.kernel.org": "kernel.org", "github.blog": "GitHub Changelog",
    "blog.github.com": "GitHub Changelog",
    "huggingface.co": "Hugging Face", "www.home-assistant.io": "Home Assistant blog",
    "code.visualstudio.com": "VS Code updates", "blog.rust-lang.org": "Rust blog",
    "nodejs.org": "Node.js blog", "blog.python.org": "Python Insider",
    "kubernetes.io": "Kubernetes blog", "feeds.bbci.co.uk": "BBC Technology",
    "www.theguardian.com": "The Guardian",
}
OFFICIAL_HOSTS = ("lwn.net", "www.kernel.org", "github.blog", "blog.github.com", "huggingface.co",
                  "www.home-assistant.io", "code.visualstudio.com", "blog.rust-lang.org",
                  "nodejs.org", "blog.python.org", "kubernetes.io", "github.com")

# --- the quality gate --------------------------------------------------------------

_STOP = frozenset("""
a an the of to in on for and or is are was were be been it its this that these those
with from by at as how what why when where which who you your my our we i me us
new now today latest update updates news video videos part episode full official
""".split())
# Words that are only an action with no subject ("Edit Gta", "Kaise Banaye").
BARE_VERBS = frozenset("""
edit edits editing make making made build create download install watch play live stream
use using try trying get getting learn see check fix how kaise banaye banaen banao banana
bnaye kare karo karen karna dekho
""".split())
_TRANSLIT_FILLER = frozenset("""
kaise kese kaisa kaisi banaye banaen banate banana banao bnaye banta bane kare karo karen
karna karte kya kyu kyun kyon hai hain ho tha thi ka ki ke ko se mein mai aur ek bhi wala
wali wale waala sabse naya nayi apna apne apni
""".split())
_GENRE = re.compile(r"\b(slowed|reverb|sped up|nightcore|phonk|fyp|foryou|status video|"
                    r"whatsapp status|lyrics?|remix)\b", re.I)
_VERSION = re.compile(r"\bv?\d+(?:\.\d+)+(?:[-.]?(?:rc|beta|alpha|preview|pre)\.?\d*)?\b", re.I)
_PRERELEASE = re.compile(r"(?:rc|beta|alpha|preview|nightly|canary|pre)\.?\d*\b", re.I)
# Automated tags that are not a release a viewer can act on: per-commit build
# numbers (llama.cpp "b12966"), nightlies, development builds, branch tags.
_BUILD_TAG = re.compile(r"^(?:b\d{3,}|nightly|latest|stable|beta|edge|dev|main|master|"
                        r"[\w-]*staging[\w-]*)$|\bnightly\b|development \(prerelease\) build", re.I)
_WORD = re.compile(r"[A-Za-z0-9][A-Za-z0-9+#.\-']*")
_SITE_SUFFIX = re.compile(r"\s+[|\-–—]\s+[^|\-–—]{2,40}$")
# Recurring digests: real, but a list of many things, not one topic.
_ROUNDUP = re.compile(r"^(security updates for \w+|.*weekly edition\b.*|this week in\b.*|"
                      r"weekly (?:news|roundup|digest)\b.*|.*\bnewsletter\b.*|"
                      r"latest linux kernel versions|next-\d{8}\b.*)$", re.I)


def _words(text: str) -> list[str]:
    return _WORD.findall(text or "")


def content_words(text: str) -> list[str]:
    return [w for w in _words(text) if len(w) >= 3 and w.lower() not in _STOP]


def vague_reason(text: str) -> str | None:
    """Why ``text`` is not an actionable topic, or None when it is specific.

    Rejected: bare verbs and fragments, transliterated how-to filler with no
    subject ("Kaise Banaye" = "how to make"), music/edit genre tags, and
    anything shorter than two meaningful words without a version number."""
    raw = " ".join((text or "").split())
    if not raw:
        return "empty"
    words = _words(raw)
    lowered = [w.lower() for w in words]
    filler = [w for w in lowered if w in _TRANSLIT_FILLER]
    subject = [w for w in lowered if w not in _TRANSLIT_FILLER and w not in BARE_VERBS
               and w not in _STOP and len(w) >= 3]
    if filler and len(subject) < 2:
        return ("transliterated how-to filler with no subject "
                "(e.g. 'kaise banaye' = 'how to make')")
    if _GENRE.search(raw):
        return "music or fan-edit genre tag, not a subject"
    if lowered and lowered[0] in BARE_VERBS and len(words) <= 3 and not _VERSION.search(raw):
        return "a bare verb and a name: no question, event or problem to research"
    if len(subject) < 2 and not _VERSION.search(raw):
        return "a fragment: fewer than two meaningful words"
    if all(w in BARE_VERBS or w in _STOP for w in lowered):
        return "only verbs and filler words"
    return None


# --- channel context ----------------------------------------------------------------

def _value(field):
    """Persona/strategy fields may carry provenance: {"value": ..., "provenance": ...}."""
    if isinstance(field, dict) and "value" in field:
        return field.get("value")
    return field


def _strings(field) -> list[str]:
    value = _value(field)
    if isinstance(value, str):
        return [value] if value.strip() else []
    if isinstance(value, list):
        out = []
        for item in value:
            item = _value(item)
            if isinstance(item, dict):
                item = item.get("label") or item.get("name")
            if isinstance(item, str) and item.strip():
                out.append(item.strip())
        return out
    return []


def channel_context(brief: dict, interests: list[str]) -> dict:
    """Weighted subjects of a channel: primary niche (3), supporting niches and
    pillars (2), interests (1), plus formats and audience for angles."""
    persona = brief.get("persona") or {}
    strategy = brief.get("strategy") or {}
    weighted: list[tuple[str, int]] = []
    for text in (_strings(strategy.get("primary_niche")) + _strings(persona.get("niche"))
                 + [n for n in brief.get("niches") or [] if isinstance(n, str)]):
        weighted.append((text, 3))
    for text in (_strings(strategy.get("supporting_niches"))
                 + _strings(strategy.get("pillars")) + _strings(persona.get("content_pillars"))):
        weighted.append((text, 2))
    for text in interests + _strings(persona.get("interests")):
        weighted.append((text, 1))
    if brief.get("category"):
        weighted.append((str(brief["category"]), 1))
    seen: dict[str, int] = {}
    for text, weight in weighted:
        key = " ".join(text.lower().split())
        if key and weight > seen.get(key, 0):
            seen[key] = weight
    subjects = sorted(seen.items(), key=lambda kv: -kv[1])
    primary = next((t for t, w in subjects if w == 3), subjects[0][0] if subjects else "")
    return {
        "subjects": subjects,
        "primary": primary,
        "formats": _strings(strategy.get("formats")) or _strings(persona.get("format")),
        "audience": (_strings(persona.get("audience")) or [""])[0],
        "timezone": (_strings(persona.get("timezone")) or _strings(strategy.get("timezone"))
                     or [None])[0],
    }


def tags_for(context: dict) -> list[tuple[str, int, str]]:
    """(tag, weight, matched subject) for the channel, strongest first."""
    found: dict[str, tuple[int, str]] = {}
    for subject, weight in context["subjects"]:
        hay = f" {subject} "
        for tag, spec in TAGS.items():
            if any(m in hay for m in spec["match"]):
                if weight > found.get(tag, (0, ""))[0]:
                    found[tag] = (weight, subject)
    return sorted(((t, w, s) for t, (w, s) in found.items()), key=lambda x: -x[1])


# Research asks for a few release feeds, not every repo in a broad niche.
MAX_RESEARCH_RELEASES = 4


def repos_for_text(*texts: str, limit: int = MAX_RESEARCH_RELEASES) -> list[str]:
    """GitHub repos whose public release feed matches this text.

    Direct hits only: a project name, an ``owner/repo``, or a distinctive
    repo slug. A broad tag (every AI-agent repo for the word "LLM") is left
    to topic discovery, so a research run does not fetch a niche's whole list.
    """
    raw = " ".join(t for t in texts if t).lower()
    hay = f" {raw} "
    compact = re.sub(r"[^a-z0-9]+", "", raw)
    catalog: list[str] = []
    seen: set[str] = set()
    for spec in TAGS.values():
        for repo in spec["repos"]:
            if repo not in seen:
                seen.add(repo)
                catalog.append(repo)
    hits: list[str] = []

    def take(repo: str) -> None:
        if repo and repo not in hits and re.fullmatch(r"[\w.\-]+/[\w.\-]+", repo):
            hits.append(repo)

    for repo in catalog:
        name = (PROJECT_NAMES.get(repo) or "").lower()
        slug = repo.split("/")[-1].lower()
        if name and len(name) >= 4 and name in hay:
            take(repo)
            continue
        if name and len(name) >= 3 and re.search(rf"\b{re.escape(name)}\b", hay):
            take(repo)
            continue
        if f" {repo.lower()} " in hay:
            take(repo)
            continue
        if len(slug) >= 5 and re.search(rf"\b{re.escape(slug)}\b", hay):
            take(repo)
            continue
        name_compact = re.sub(r"[^a-z0-9]+", "", name)
        slug_compact = re.sub(r"[^a-z0-9]+", "", slug)
        if name_compact and len(name_compact) >= 4 and name_compact in compact:
            take(repo)
            continue
        if len(slug_compact) >= 5 and slug_compact in compact:
            take(repo)
    for match in re.findall(r"\b([a-z0-9][\w.\-]*/[a-z0-9][\w.\-]*)\b", hay):
        take(match)
    return hits[: max(0, int(limit))]


def _subject_stems(context: dict) -> dict[str, int]:
    out: dict[str, int] = {}
    for subject, weight in context["subjects"]:
        for word in content_words(subject):
            stem = word.lower().rstrip("s")
            out[stem] = max(out.get(stem, 0), weight)
    return out


# --- time -----------------------------------------------------------------------------

def resolve_timezone(name: str | None):
    """A ZoneInfo for ``name``, or UTC when absent or unknown."""
    try:
        from zoneinfo import ZoneInfo

        if name:
            return ZoneInfo(str(name))
    except Exception:  # noqa: BLE001 - unknown zone: UTC
        pass
    return datetime.timezone.utc


def _tz_name(tz) -> str:
    return getattr(tz, "key", None) or "UTC"


def _parse(value) -> datetime.datetime | None:
    if not value:
        return None
    try:
        dt = datetime.datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None
    return dt if dt.tzinfo else dt.replace(tzinfo=datetime.timezone.utc)


def freshness(published: datetime.datetime | None, now: datetime.datetime, tz) -> dict:
    """{"label", "age_hours", "local_date"} on the channel's local calendar."""
    if not published:
        return {"label": "undated", "age_hours": None, "local_date": None}
    local_pub = published.astimezone(tz).date()
    local_now = now.astimezone(tz).date()
    days = (local_now - local_pub).days
    label = {0: "today", 1: "yesterday"}.get(days, f"{days} days ago" if days > 1 else "today")
    return {"label": label, "age_hours": round((now - published).total_seconds() / 3600, 1),
            "local_date": local_pub.isoformat()}


# --- fetching (each lane returns raw items) -------------------------------------------

_feed_cache: dict[str, tuple[float, list[dict]]] = {}
_feed_lock = threading.Lock()


def _cached_feed(url: str, provider: str, max_items: int = 15) -> list[dict]:
    """Feed entries, fetched at most once per FEED_CACHE_SECONDS per process."""
    now = time.monotonic()
    with _feed_lock:
        hit = _feed_cache.get(url)
    if hit and now - hit[0] < FEED_CACHE_SECONDS:
        return connectors.copy_records(hit[1], reused=True)
    with connectors.call_scope(provider):
        items = connectors.feed_items(url, max_items=max_items)
    with _feed_lock:
        if len(_feed_cache) > 300:
            _feed_cache.clear()
        _feed_cache[url] = (time.monotonic(), items)
    return connectors.copy_records(items)


def release_lane(repo: str) -> list[dict]:
    url = f"https://github.com/{repo}/releases.atom"
    out = []
    for item in _cached_feed(url, "github_releases", max_items=6):
        item = dict(item)
        item.update(kind="release", repo=repo, provider="github_releases",
                    project=PROJECT_NAMES.get(repo) or repo.split("/")[-1].title())
        out.append(item)
    return out


def changelog_lane(url: str) -> list[dict]:
    host = urllib.parse.urlparse(url).hostname or ""
    out = []
    for item in _cached_feed(url, "changelog", max_items=20):
        item = dict(item)
        item.update(kind="changelog" if host in OFFICIAL_HOSTS else "news",
                    publisher=PUBLISHERS.get(host, host), provider="rss")
        if host == "www.kernel.org":
            # kernel.org lists releases ("7.3.7: stable"): one release line.
            item.update(kind="release", repo="kernel.org/linux", project="Linux kernel")
        out.append(item)
    return out


def gdelt_lane(terms: list[str]) -> list[dict]:
    query = connectors.gdelt_query(terms)
    if not query:
        return []
    records = connectors.gdelt_articles(query, max_records=40, timeout=8, timespan="1d")
    for record in records:
        record.update(kind="news", publisher=record.get("external_id") or "news")
    return records


def issues_lane(repos: list[str], since: datetime.date) -> list[dict]:
    records = connectors.github_issues_search(
        "", max_results=10, timeout=8, since_days=None, repos=repos[:5],
        created_since=since.isoformat())
    for record in records:
        repo = record.get("repository") or ""
        record.update(kind="issue", repo=repo,
                      project=PROJECT_NAMES.get(repo) or repo.split("/")[-1].title())
    return records


def youtube_lane(seed: str, since: datetime.datetime, user_id: str | None) -> list[dict]:
    """One YouTube search, only inside the caller's trending allowance."""
    from . import trending

    if not user_id:
        raise connectors.ProviderUnavailable({
            "provider": "youtube", "kind": "budget_exhausted",
            "reason": "no signed-in user to charge the trending allowance to",
            "resets_at": None, "detail": "unavailable: no trending allowance"})
    day, refusal = trending.reserve_user_searches(user_id, 1)
    if refusal:
        resets = connectors.next_pacific_midnight()
        raise connectors.ProviderUnavailable({
            "provider": "youtube", "kind": "budget_exhausted", "reason": refusal,
            "resets_at": resets.isoformat(),
            "detail": f"unavailable: {refusal}, resets {resets.strftime('%Y-%m-%d %H:%M UTC')}"})
    sink: dict = {}
    try:
        with connectors.call_scope("youtube", sink=sink):
            videos = trending._youtube_window(seed, since.strftime("%Y-%m-%dT%H:%M:%SZ"))
    except Exception:
        trending.release_user_searches(user_id, 1, day)
        raise
    seen = sink.get("youtube") or {}
    if not videos and seen.get("ok") is False:
        # Refused (rate limit, quota): not billed, so the allowance is returned.
        trending.release_user_searches(user_id, 1, day)
        raise RuntimeError(seen.get("reason") or seen.get("detail") or "YouTube refused the search")
    return [{"title": v["title"], "source_url": v["url"], "published_at": v.get("published_at"),
             "provider": "youtube", "kind": "video", "publisher": v.get("channel") or "YouTube",
             "retrieved_at": datetime.datetime.now(datetime.timezone.utc).isoformat()}
            for v in videos]


def socialcrawl_lane(seed: str) -> list[dict]:
    from . import socialcrawl as sc

    settings = sc.get_settings()
    platforms = sc.normalize_platforms(["reddit", "twitter"],
                                       disabled=settings.get("disabled_platforms"))
    since = datetime.datetime.now(datetime.timezone.utc).date().isoformat()
    result = sc.search_multi(seed, platforms, purpose="trending", since=since, timeout=20)
    out = []
    for record in sc.items_to_records(result):
        record.update(kind="discussion", publisher=record.get("original_platform") or "social")
        out.append(record)
    return out


# --- planning ---------------------------------------------------------------------------

def plan(context: dict, *, user_id: str | None = None, now: datetime.datetime,
         tz) -> tuple[list[tuple[str, str, object]], list[dict]]:
    """(lanes, skipped). A lane is (key, provider, callable)."""
    tags = tags_for(context)
    if not tags:
        # Not a mapped subject: the curated feeds of its broad category.
        cats = connectors.categories_for_text(*[s for s, _ in context["subjects"]])
        tags = [("tech_news", 1, context["primary"])] if not cats else []
        feeds = [u for c in cats for u in connectors.CURATED_FEEDS.get(c, [])][:MAX_CHANGELOG_FEEDS]
    else:
        feeds = []
    repos: list[str] = []
    for tag, _, _ in tags:
        for repo in TAGS[tag]["repos"]:
            if repo not in repos:
                repos.append(repo)
        for url in TAGS[tag]["feeds"]:
            if url not in feeds:
                feeds.append(url)
    repos, feeds = repos[:MAX_RELEASE_FEEDS], feeds[:MAX_CHANGELOG_FEEDS]
    lanes: list[tuple[str, str, object]] = []
    lanes += [(f"release:{r}", "github_releases", (lambda r=r: release_lane(r))) for r in repos]
    lanes += [(f"feed:{u}", "changelog", (lambda u=u: changelog_lane(u))) for u in feeds]
    skipped: list[dict] = []
    subjects = [s for s, w in context["subjects"] if w >= 2][:3] or [context["primary"]]
    lanes.append(("gdelt", "gdelt", lambda: gdelt_lane(subjects)))
    if repos:
        since = (now.astimezone(tz) - datetime.timedelta(days=1)).date()
        lanes.append(("github_issues", "github_issues", lambda: issues_lane(repos, since)))
    if connectors.resolve("youtube"):
        since = now - datetime.timedelta(hours=WINDOW_HOURS)
        lanes.append(("youtube", "youtube",
                      lambda: youtube_lane(context["primary"], since, user_id)))
    else:
        skipped.append({"source": "youtube", "outcome": "absent",
                        "detail": "no YouTube Data API key configured"})
    try:
        from . import socialcrawl as sc

        if sc.configured() and sc.get_settings().get("enabled"):
            lanes.append(("socialcrawl", "socialcrawl",
                          lambda: socialcrawl_lane(context["primary"])))
        else:
            skipped.append({"source": "socialcrawl", "outcome": "absent",
                            "detail": "SocialCrawl has no key or is disabled"})
    except Exception:  # noqa: BLE001 - settings unreadable: not planned
        pass
    return lanes, skipped


def _unavailable(provider: str) -> dict | None:
    if provider in ("github_releases", "changelog"):
        return None
    if provider == "socialcrawl":
        from . import socialcrawl as sc

        return sc.unavailable(2)
    return connectors.unavailable(provider)


def collect(lanes: list[tuple[str, str, object]], *, deadline: float = SCAN_DEADLINE
            ) -> tuple[list[dict], list[dict]]:
    """Run lanes concurrently (at most WORKERS) under one hard deadline.

    Returns (items, coverage). Coverage has one row per provider: requests,
    items, outcome (ok | empty | failed | unavailable | deadline) and detail.
    Unavailable providers are never asked."""
    deadline = max(1.0, min(float(deadline), MAX_SCAN_DEADLINE))
    deadline_at = time.monotonic() + deadline
    coverage: dict[str, dict] = {}

    def row(provider: str) -> dict:
        return coverage.setdefault(provider, {"source": provider, "requests": 0,
                                              "items": 0, "failed": 0, "outcome": "empty",
                                              "detail": None, "resets_at": None})

    runnable = []
    blocked: dict[str, dict | None] = {}
    for key, provider, fn in lanes:
        if provider not in blocked:
            try:
                blocked[provider] = _unavailable(provider)
            except Exception:  # noqa: BLE001 - availability is advisory
                blocked[provider] = None
        info = blocked[provider]
        if info:
            r = row(provider)
            r.update(outcome="unavailable", detail=info["detail"],
                     resets_at=info.get("resets_at"))
            continue
        runnable.append((key, provider, fn))

    def scoped(provider, fn):
        def run():
            with connectors.call_scope(provider, deadline=deadline_at):
                return fn()
        return run

    items: list[dict] = []
    pool = ThreadPoolExecutor(max_workers=WORKERS)
    try:
        futures = {}
        for key, provider, fn in runnable:
            row(provider)["requests"] += 1
            futures[pool.submit(scoped(provider, fn))] = (key, provider)
        pending = set(futures)
        while pending:
            left = deadline_at - time.monotonic()
            if left <= 0:
                break
            done, pending = wait(pending, timeout=left, return_when=FIRST_COMPLETED)
            for future in done:
                key, provider = futures[future]
                r = row(provider)
                try:
                    got = list(future.result() or [])
                except connectors.ProviderUnavailable as exc:
                    r.update(outcome="unavailable", detail=exc.info.get("detail"),
                             resets_at=exc.info.get("resets_at"))
                    continue
                except Exception as exc:  # noqa: BLE001 - reported, never fatal
                    r["failed"] += 1
                    if r["outcome"] != "ok":
                        r["outcome"] = "failed"
                    r["detail"] = f"{type(exc).__name__}: {str(exc)[:140]}"
                    continue
                r["items"] += len(got)
                r["outcome"] = "ok" if (got or r["outcome"] == "ok") else (
                    "empty" if r["outcome"] != "failed" else "failed")
                items.extend(got)
        for future in pending:
            future.cancel()
            key, provider = futures[future]
            r = row(provider)
            r["failed"] += 1
            if r["outcome"] not in ("ok",):
                r["outcome"] = "deadline"
            r["detail"] = r["detail"] or f"no answer within {deadline:.0f}s"
    finally:
        pool.shutdown(wait=False, cancel_futures=True)
    return items, list(coverage.values())


# --- turning items into suggestions -------------------------------------------------------

def _clean_title(title: str) -> str:
    title = " ".join((title or "").split())
    title = re.sub(r"^\[\$\]\s*", "", title)  # LWN subscriber marker
    return _SITE_SUFFIX.sub("", title).strip(" -|:")


def _key(item: dict) -> str:
    if item.get("kind") == "release":
        return f"release:{item.get('repo')}:{_release_version(item)}".lower()
    words = sorted({w.lower() for w in content_words(_clean_title(item.get("title") or ""))})
    return "news:" + hashlib.sha1(" ".join(words).encode()).hexdigest()[:16]


def _version_tuple(version: str) -> tuple[int, ...]:
    return tuple(int(n) for n in re.findall(r"\d+", version.split("-")[0])[:4]) or (0,)


def _release_version(item: dict) -> str:
    if item.get("_version"):
        return item["_version"]
    match = _VERSION.search(item.get("title") or "")
    return match.group(0) if match else (item.get("title") or "").strip()[:40]


def _source(item: dict) -> dict:
    return {
        "title": _clean_title(item.get("title") or "")[:200],
        "url": item.get("source_url"),
        "provider": item.get("provider"),
        "publisher": item.get("publisher") or item.get("project")
        or connectors._host(item.get("source_url") or ""),
        "published_at": item.get("published_at"),
        "retrieved_at": item.get("retrieved_at"),
        "reused": bool(item.get("reused")),
        "kind": item.get("kind"),
    }


_SECURITY = re.compile(r"\b(cve-\d{4}-\d+|security|vulnerab\w*|exploit\w*|patch(es|ed)?|"
                       r"advisory|zero-day|0-day)\b", re.I)
_BREAKING = re.compile(r"\b(breaking|deprecat\w*|end of life|eol|removed|migration|"
                       r"sunset\w*)\b", re.I)
_LAUNCH = re.compile(r"\b(launch\w*|announc\w*|introduc\w*|released?|available|ga|"
                     r"general availability|now in|preview)\b", re.I)


def _fit(text: str, stems: dict[str, int], tag_hits: list[tuple[str, int, str]],
         item: dict) -> tuple[int, str | None]:
    """(score, plain reason) of how ``text`` fits the channel."""
    words = {w.lower().rstrip("s") for w in content_words(text)}
    hits = sorted(((w, stems[w]) for w in words if w in stems), key=lambda x: -x[1])
    if item.get("kind") in ("release", "issue") and item.get("_tag"):
        tag, weight, subject = item["_tag"]
        return 2 + weight, (f"{item.get('project')} is a {TAGS[tag]['label']} project: "
                            f"your subject “{subject}”")
    if item.get("_tag"):
        tag, weight, subject = item["_tag"]
        score = 1 + weight + sum(w for _, w in hits[:2])
        return score, (f"from a {TAGS[tag]['label']} source you cover "
                       f"(“{subject}”)")
    if hits:
        return sum(w for _, w in hits[:3]), (
            "mentions your subjects: " + ", ".join(h for h, _ in hits[:3]))
    return 0, None


def _audience_need(item: dict, topic: str, context: dict) -> str:
    text = f"{item.get('title') or ''} {item.get('summary') or ''}"
    who = (f"viewers who follow {context['primary']}" if context.get("primary")
           else "your viewers")
    if item.get("kind") == "release":
        project = item.get("project")
        if _SECURITY.search(text):
            return f"People running {project} need to know whether they are exposed and how to patch."
        return (f"People who use {project} want to know what changed, what might break "
                "and whether to upgrade now.")
    if item.get("kind") == "issue":
        return (f"Users of {item.get('project')} hitting this problem want a cause and a "
                "workaround before an official fix ships.")
    if _SECURITY.search(text):
        return f"{who[:1].upper() + who[1:]} need to know if they are affected and what to do."
    if _BREAKING.search(text):
        return f"{who[:1].upper() + who[1:]} need to plan for what is changing or going away."
    if _LAUNCH.search(text):
        return (f"{who[:1].upper() + who[1:]} want to know what it does, who it is for and "
                "whether it is worth trying.")
    return f"{who[:1].upper() + who[1:]} want a clear explanation of what happened and why it matters."


def _angles(item: dict, topic: str, context: dict) -> list[str]:
    formats = " ".join(context.get("formats") or []).lower()
    project = item.get("project") or ""
    text = f"{item.get('title') or ''} {item.get('summary') or ''}"
    if item.get("kind") == "release":
        out = [f"What changed in {topic} and should you upgrade? (release analysis)"]
        out.append(f"Hands-on: trying the headline change in {topic}"
                   if "review" in formats or "tool" in formats
                   else f"{topic} explained: the one change that matters")
        if _SECURITY.search(text):
            out.append(f"Are you affected? Checking and patching {project}")
        elif "self" in " ".join(s for s, _ in context["subjects"]):
            out.append(f"{topic} for self-hosters: migration notes and gotchas")
        else:
            out.append(f"Where {project} is heading after {topic}")
        return out[:3]
    if item.get("kind") == "issue":
        return [f"Why {project} users are hitting “{_clean_title(item.get('title'))[:60]}”",
                f"Workaround walkthrough for the {project} issue",
                f"What this issue says about {project}'s roadmap"]
    out = [f"What happened: {topic} in 60 seconds",
           f"Why {topic} matters for {context.get('primary') or 'your audience'}"]
    if "explainer" in formats or "concept" in formats:
        out.append(f"Concept explainer: the technology behind {topic}")
    elif _SECURITY.search(text):
        out.append("How to check whether you are affected, step by step")
    else:
        out.append(f"Open questions: what to watch next on {topic}")
    return out


def _topic(item: dict, group: list[dict]) -> str:
    if item.get("kind") == "release":
        return f"{item.get('project')} {_release_version(item)}"
    if item.get("kind") == "issue":
        return f"{item.get('project')}: {_clean_title(item.get('title'))[:90]}"
    return _clean_title(item.get("title"))[:120]


def repeats_known(topic: str, existing: set[str] | None) -> bool:
    """Whether ``topic`` restates a title the channel already has.

    Exact match, or most of the meaningful words of a longer title. The
    caller's set includes archived idea titles so a hidden concept is not
    suggested again under a reworded headline.
    """
    key = " ".join((topic or "").lower().split())
    if not key or not existing:
        return False
    if key in existing:
        return True
    tokens = {w.lower() for w in content_words(topic)}
    if len(tokens) < 4:
        return False
    for other in existing:
        other_tokens = {w.lower() for w in content_words(other)}
        if len(other_tokens) < 4:
            continue
        if len(tokens & other_tokens) / max(len(tokens), 1) >= 0.7:
            return True
    return False


def build_suggestions(items: list[dict], context: dict, *, now: datetime.datetime, tz,
                      limit: int = MAX_SUGGESTIONS, existing: set[str] | None = None,
                      dismissed: set[str] | None = None) -> tuple[list[dict], list[dict]]:
    """(suggestions, rejected). Deterministic: same items, same answer."""
    existing = {e.lower() for e in existing or set()}
    dismissed = dismissed or set()
    stems = _subject_stems(context)
    tags = {t: (t, w, s) for t, w, s in tags_for(context)}
    repo_tag: dict[str, tuple] = {}
    feed_tag: dict[str, tuple] = {}
    for tag, spec in TAGS.items():
        if tag not in tags:
            continue
        for repo in spec["repos"]:
            repo_tag.setdefault(repo, tags[tag])
        for url in spec["feeds"]:
            feed_tag.setdefault(connectors._host(url), tags[tag])
    cutoff = now - datetime.timedelta(hours=WINDOW_HOURS)
    rejected: list[dict] = []
    groups: dict[str, list[dict]] = {}
    stale = 0
    for item in items:
        published = _parse(item.get("published_at"))
        if not published or published < cutoff or published > now + datetime.timedelta(hours=1):
            stale += 1
            continue
        item = dict(item)
        if item.get("repo") in repo_tag:
            item["_tag"] = repo_tag[item["repo"]]
        elif connectors._host(item.get("source_url") or "") in feed_tag and item.get("kind") != "news":
            item["_tag"] = feed_tag[connectors._host(item["source_url"])]
        title = _clean_title(item.get("title") or "")
        if _ROUNDUP.match(title):
            rejected.append({"topic": title[:120], "reason":
                             "a recurring digest of many items, not one topic",
                             "source": item.get("source_url")})
            continue
        if item.get("kind") != "release":
            reason = vague_reason(title)
            if reason:
                rejected.append({"topic": title[:120], "reason": reason,
                                 "source": item.get("source_url")})
                continue
        if item.get("kind") == "release":
            tag = (item.get("source_url") or "").rsplit("/tag/", 1)[-1]
            tag = urllib.parse.unquote(tag) if "/tag/" in (item.get("source_url") or "") else ""
            if (_BUILD_TAG.search(title) or _BUILD_TAG.search(tag.split("@")[-1])
                    or not _VERSION.search(title + " " + tag)):
                rejected.append({"topic": f"{item.get('project')} {title}"[:120], "reason":
                                 "an automated build or branch tag, not a versioned release",
                                 "source": item.get("source_url")})
                continue
            tag_version = _VERSION.search(tag.split("@")[-1]) if tag else None
            if tag_version and _PRERELEASE.search(tag_version.group(0)):
                # The tag is authoritative ("v1.32.0-pre" titled "v1.32.0").
                item["_version"] = tag_version.group(0)
        groups.setdefault(_key(item), []).append(item)
    # One release line per project: the newest version leads; others are noted.
    by_project: dict[str, list[str]] = {}
    for key, group in groups.items():
        if group[0].get("kind") == "release":
            by_project.setdefault(group[0].get("repo") or "", []).append(key)
    for repo, keys in by_project.items():
        keys.sort(key=lambda k: max(str(i.get("published_at") or "") for i in groups[k]),
                  reverse=True)
        stable = [k for k in keys if not _PRERELEASE.search(_release_version(groups[k][0]))]
        # The highest stable version leads (kernel.org lists several lines).
        stable.sort(key=lambda k: _version_tuple(_release_version(groups[k][0])), reverse=True)
        lead = stable[0] if stable else keys[0]
        for k in keys:
            if k != lead:
                groups[lead][0].setdefault("_others", []).append(_release_version(groups[k][0]))
                del groups[k]
    suggestions = []
    for key, group in groups.items():
        lead = max(group, key=lambda i: str(i.get("published_at") or ""))
        topic = _topic(lead, group)
        if key in dismissed:
            continue
        if repeats_known(topic, existing):
            rejected.append({"topic": topic, "reason": "the channel already has this topic",
                             "source": lead.get("source_url")})
            continue
        fit, why_fits = _fit(f"{topic} {lead.get('summary') or ''}", stems, [], lead)
        if fit <= 0:
            rejected.append({"topic": topic[:120], "reason": "not about this channel's subjects",
                             "source": lead.get("source_url")})
            continue
        published = _parse(lead.get("published_at"))
        fresh = freshness(published, now, tz)
        version = _release_version(lead) if lead.get("kind") == "release" else ""
        prerelease = bool(version and _PRERELEASE.search(version))
        when = published.astimezone(tz).strftime("%Y-%m-%d %H:%M") if published else "undated"
        if lead.get("kind") == "release":
            why_today = (f"{lead.get('project')} published {version} {fresh['label']} "
                         f"({when} {_tz_name(tz)}).")
            others = lead.get("_others") or []
            if others:
                why_today += f" Also released in the window: {', '.join(others[:3])}."
        elif lead.get("kind") == "issue":
            why_today = f"Opened {fresh['label']} ({when} {_tz_name(tz)}) in {lead.get('repo')}."
        else:
            why_today = (f"{lead.get('publisher') or 'Published'} reported it {fresh['label']} "
                         f"({when} {_tz_name(tz)}).")
        sources = [_source(i) for i in sorted(group, key=lambda i: str(i.get("published_at") or ""),
                                              reverse=True)][:4]
        publishers = {s["publisher"] for s in sources}
        uncertainty = []
        if len(publishers) < 2:
            uncertainty.append("single source; not yet corroborated elsewhere")
        if lead.get("kind") == "release":
            uncertainty.append("release notes are the maintainers' own description; "
                               "test before repeating performance claims")
        if prerelease:
            uncertainty.append("pre-release: details may change before the stable version")
        if lead.get("kind") in ("news", "discussion", "video"):
            uncertainty.append("early report: details may change within hours")
        if any(s["reused"] for s in sources):
            uncertainty.append("some sources were read earlier today (cached)")
        score = (fit + {"today": 4, "yesterday": 2}.get(fresh["label"], 1)
                 + 2 * (len(publishers) - 1)
                 + (2 if _SECURITY.search(f"{topic} {lead.get('summary') or ''}") else 0)
                 + (1 if lead.get("kind") == "release" and not prerelease else 0)
                 # An issue many people reacted to is a shared problem.
                 + min(3, int((lead.get("reactions") or 0) / 10))
                 # A concrete event (a launch or release) beats a think piece.
                 + (1 if lead.get("kind") != "release" and _LAUNCH.search(topic) else 0)
                 - (2 if prerelease else 0))
        suggestions.append({
            "key": key,
            "topic": topic,
            "kind": lead.get("kind"),
            "project": lead.get("project"),
            "why_today": why_today,
            "why_fits": why_fits,
            "audience_need": _audience_need(lead, topic, context),
            "angles": _angles(lead, topic, context),
            "sources": sources,
            "freshness": {**fresh, "published_at": lead.get("published_at")},
            "uncertainty": uncertainty,
            "score": score,
            "research_question": (f"What changed in {topic}, and what should "
                                  f"{context.get('primary') or 'viewers'} do about it?"
                                  if lead.get("kind") == "release"
                                  else f"{topic}: what happened and why does it matter?"),
        })
    suggestions.sort(key=lambda s: (s["score"], str(s["freshness"].get("published_at") or "")),
                     reverse=True)
    # Diversity: at most two suggestions per project or publisher first; the
    # rest fill any slots left over, best first.
    out, per, rest = [], {}, []
    for s in suggestions:
        owner = s.get("project") or (s["sources"][0]["publisher"] if s["sources"] else "")
        if per.get(owner, 0) >= 2:
            rest.append(s)
            continue
        per[owner] = per.get(owner, 0) + 1
        out.append(s)
    out = (out + rest)[:limit]
    out.sort(key=lambda s: (s["score"], str(s["freshness"].get("published_at") or "")),
             reverse=True)
    if stale:
        rejected.append({"topic": f"{stale} item(s)", "reason":
                         f"older than {WINDOW_HOURS} hours or undated: not about today",
                         "source": None})
    return out, rejected[:40]


def related(suggestion: dict, pool: list[dict], limit: int = 5) -> list[dict]:
    """Suggestions that share the project, publisher or two meaningful words."""
    words = {w.lower() for w in content_words(suggestion.get("topic") or "")}
    out = []
    for other in pool:
        if other.get("key") == suggestion.get("key"):
            continue
        shared = words & {w.lower() for w in content_words(other.get("topic") or "")}
        if (suggestion.get("project") and other.get("project") == suggestion.get("project")) \
                or len(shared) >= 2:
            out.append(other)
        if len(out) >= limit:
            break
    return out


# --- one scan ----------------------------------------------------------------------------

def scan(context: dict, *, tz, user_id: str | None = None, deadline: float = SCAN_DEADLINE,
         now: datetime.datetime | None = None, existing: set[str] | None = None,
         dismissed: set[str] | None = None, lanes=None) -> dict:
    """Plan, fetch under the hard deadline and build today's suggestions."""
    started = time.monotonic()
    now = now or datetime.datetime.now(datetime.timezone.utc)
    skipped: list[dict] = []
    if lanes is None:
        lanes, skipped = plan(context, user_id=user_id, now=now, tz=tz)
    items, coverage = collect(lanes, deadline=deadline)
    suggestions, rejected = build_suggestions(items, context, now=now, tz=tz,
                                              existing=existing, dismissed=dismissed)
    failed = [c for c in coverage if c["outcome"] in ("failed", "deadline")]
    # Zero suggestions is never a successful scan. "ok" used to cover the
    # empty case (nothing failed, nothing found), so a day with no new topic
    # looked finished.
    if suggestions and not failed:
        status = "ok"
    elif suggestions:
        status = "partial"
    elif failed:
        status = "failed"
    else:
        status = "empty"
    return {
        "local_day": now.astimezone(tz).date().isoformat(),
        "timezone": _tz_name(tz),
        "generated_at": now.isoformat(),
        "elapsed_seconds": round(time.monotonic() - started, 2),
        "status": status,
        "items": suggestions,
        "rejected": rejected,
        "coverage": coverage + skipped,
        "items_scanned": len(items),
    }


# --- storage and the cached read ---------------------------------------------------------

_refreshing: dict[str, float] = {}
_refresh_lock = threading.Lock()
# The last scan per channel in this process: served when storage is missing
# (before migration 0080) or failed, so a finished scan is never lost.
_memory: dict[str, dict] = {}


def _db():
    from . import db

    return db


def stored(channel_id: str, local_day: str) -> dict | None:
    """The newest finished scan for the channel's local day, with its
    suggestions (dismissed ones excluded), or None. One round trip."""
    rows = _db().read(
        "SELECT s.id, s.status, s.started_at, s.finished_at, s.coverage, s.rejected, "
        "s.timezone, (SELECT coalesce(jsonb_agg(jsonb_build_object("
        "'id', t.id, 'state', t.state, 'interest_id', t.interest_id, 'payload', t.payload) "
        "ORDER BY (t.payload->>'score')::float DESC NULLS LAST), '[]'::jsonb) "
        "FROM topic_suggestions t WHERE t.channel_id = s.channel_id "
        "AND t.local_day = s.local_day AND t.state <> 'dismissed' "
        "AND (t.scan_id = s.id OR t.state IN ('saved', 'researched'))) "
        "FROM topic_suggestion_scans s WHERE s.channel_id = %s AND s.local_day = %s "
        "AND s.status <> 'running' ORDER BY s.started_at DESC LIMIT 1",
        (channel_id, local_day),
    )
    if not rows:
        return None
    r = rows[0]
    items = []
    for t in r[7] or []:
        payload = t.get("payload") or {}
        items.append({**payload, "id": t.get("id"), "state": t.get("state"),
                      "interest_id": t.get("interest_id")})
    return {"scan_id": str(r[0]), "status": r[1],
            "started_at": r[2].isoformat() if r[2] else None,
            "finished_at": r[3].isoformat() if r[3] else None,
            "coverage": r[4] or [], "rejected": r[5] or [], "timezone": r[6],
            "items": items}


def dismissed_keys(channel_id: str) -> set[str]:
    rows = _db().read("SELECT key FROM topic_suggestions WHERE channel_id = %s "
                      "AND state = 'dismissed'", (channel_id,))
    return {r[0] for r in rows}


def save(channel_id: str, result: dict) -> str:
    """Store one finished scan and upsert its suggestions. A suggestion the
    creator already saved, dismissed or researched keeps its state."""
    db = _db()
    with db.session() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "INSERT INTO topic_suggestion_scans (channel_id, local_day, timezone, status, "
                "started_at, finished_at, coverage, rejected) VALUES (%s, %s, %s, %s, "
                "now() - make_interval(secs => %s), now(), %s::jsonb, %s::jsonb) RETURNING id",
                (channel_id, result["local_day"], result["timezone"], result["status"],
                 float(result.get("elapsed_seconds") or 0),
                 json.dumps(result["coverage"], default=str),
                 json.dumps(result["rejected"], default=str)),
            )
            scan_id = cur.fetchone()[0]
            if result["items"]:
                cur.execute(
                    "INSERT INTO topic_suggestions (channel_id, scan_id, key, local_day, payload) "
                    "SELECT %s, %s, x.key, %s, x.payload FROM jsonb_to_recordset(%s::jsonb) "
                    "AS x(key text, payload jsonb) "
                    "ON CONFLICT (channel_id, key) DO UPDATE SET payload = EXCLUDED.payload, "
                    "scan_id = EXCLUDED.scan_id, local_day = EXCLUDED.local_day, "
                    "updated_at = now()",
                    (channel_id, scan_id, result["local_day"],
                     json.dumps([{"key": s["key"], "payload": s} for s in result["items"]],
                                default=str)),
                )
    return str(scan_id)


def refresh_running(channel_id: str) -> bool:
    with _refresh_lock:
        started = _refreshing.get(channel_id)
        return bool(started and time.monotonic() - started < MAX_SCAN_DEADLINE + 15)


def refresh(channel_id: str, context: dict, *, tz, user_id: str | None = None,
            existing: set[str] | None = None, background: bool = True,
            deadline: float = SCAN_DEADLINE) -> dict | None:
    """Run (or start) one scan and store it. At most one per channel at a time
    in this process; returns the result when run in the foreground."""
    with _refresh_lock:
        started = _refreshing.get(channel_id)
        if started and time.monotonic() - started < MAX_SCAN_DEADLINE + 15:
            return None
        _refreshing[channel_id] = time.monotonic()

    def job():
        try:
            try:
                dismissed = dismissed_keys(channel_id)
            except Exception:  # noqa: BLE001 - before 0080: nothing dismissed
                dismissed = set()
            result = scan(context, tz=tz, user_id=user_id, deadline=deadline,
                          existing=existing, dismissed=dismissed)
            try:
                result["scan_id"] = save(channel_id, result)
            except Exception as exc:  # noqa: BLE001 - served from memory, not stored
                result["storage_error"] = f"{type(exc).__name__}"
            result["finished_at"] = datetime.datetime.now(datetime.timezone.utc).isoformat()
            with _refresh_lock:
                if len(_memory) > 500:
                    _memory.clear()
                _memory[channel_id] = result
            return result
        finally:
            with _refresh_lock:
                _refreshing.pop(channel_id, None)

    if background:
        threading.Thread(target=job, name=f"topic-scan-{channel_id[:8]}", daemon=True).start()
        return None
    return job()


def cached_view(channel_id: str, context: dict, *, tz, user_id: str | None = None,
                existing: set[str] | None = None) -> dict:
    """Today's suggestions from storage at once; a refresh starts in the
    background when there are none yet for today or they are older than
    FRESH_SECONDS."""
    now = datetime.datetime.now(datetime.timezone.utc)
    local_day = now.astimezone(tz).date().isoformat()
    try:
        hit = stored(channel_id, local_day)
    except Exception:  # noqa: BLE001 - before 0080 or a slow database
        hit = None
    if hit is None:
        mem = _memory.get(channel_id)
        if mem and mem.get("local_day") == local_day:
            dismissed = set()
            hit = {**mem, "items": [i for i in mem.get("items") or []
                                    if i.get("key") not in dismissed]}
    age = None
    if hit and hit.get("finished_at"):
        age = (now - _parse(hit["finished_at"])).total_seconds()
    stale = hit is None or age is None or age > FRESH_SECONDS
    if stale:
        refresh(channel_id, context, tz=tz, user_id=user_id, existing=existing)
    return {
        "local_day": local_day,
        "timezone": _tz_name(tz),
        "status": ("refreshing" if hit is None else ("stale_refreshing" if stale else "fresh")),
        "refreshing": stale or refresh_running(channel_id),
        "generated_at": (hit or {}).get("finished_at"),
        "age_seconds": round(age) if age is not None else None,
        "scan_id": (hit or {}).get("scan_id"),
        "items": (hit or {}).get("items") or [],
        "rejected": (hit or {}).get("rejected") or [],
        "coverage": (hit or {}).get("coverage") or [],
    }
