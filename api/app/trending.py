"""Trending topics for a channel, from what is actually getting views now.

The creator asks "what is hot in my niche this week?". This answers from
observed data only and makes no model call, so it returns in seconds:

1. Seed queries come from the channel itself: niche, content pillars and
   active interests (never invented).
2. For each seed (at most ``MAX_SEEDS``), YouTube search returns the most
   viewed videos uploaded in the last ``WINDOW_DAYS`` days; one
   ``videos.list`` call adds real view counts and exact upload times.
3. Recurring 2-3 word phrases across those titles are scored by view
   *velocity* (views per day since upload), summed over the distinct videos
   that use the phrase. A phrase needs at least ``MIN_VIDEOS`` videos from
   at least two channels, so one viral upload alone is not called a trend.
4. Each topic carries its evidence (titles, URLs, views, dates) and a
   plain-language "why now". Phrases the channel already has are dropped.

When YouTube cannot answer (no key, or its daily quota is used up — then it
is skipped until midnight Pacific, shared by every process), the same question
goes down a fallback chain, each step labelled on every topic it produces:

    YouTube (real view counts)            source = trending_youtube
    SocialCrawl, when enabled             source = trending_social
        (real engagement when the platform reports it, else none)
    Tavily / Exa recent web, when keyed   source = trending_web
        (coverage across sites; no view counts)
    GDELT news                            source = trending_news

A view count is never invented: a video or post without a reported count has
``views = None`` and the text says "views not reported".
"""
from __future__ import annotations

import datetime
import html
import json
import math
import re
import urllib.error
import urllib.parse
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor

WINDOW_DAYS = 14
MAX_SEEDS = 3
PER_SEED = 25
MIN_VIDEOS = 2
MAX_TOPICS = 6
REQUEST_TIMEOUT = 8

STOPWORDS = frozenset("""
a an and are as at be been but by can could did do does for from had has have how
i if in into is it its just me my new no not of on or our out so than that the
their them then there these they this to too up us was we were what when where which
who why will with you your vs video videos official full part episode ep shorts short
live today best top most ever every all one two three first last more make makes
made get got go going here now day days week weeks year years 2023 2024 2025 2026
2027 tips guide tutorial review reviews explained watch must try trying tried
""".split())

_WORD = re.compile(r"[a-z0-9][a-z0-9'&\-]*", re.I)


def _words(title: str) -> list[str]:
    text = html.unescape(title or "").lower()
    text = re.sub(r"#\S+", " ", text)
    return _WORD.findall(text)


def phrases(title: str) -> set[str]:
    """Candidate 2-3 word phrases in a title that do not start or end on a
    stopword and are not all digits."""
    words = _words(title)
    out: set[str] = set()
    for size in (2, 3):
        for i in range(len(words) - size + 1):
            gram = words[i:i + size]
            if gram[0] in STOPWORDS or gram[-1] in STOPWORDS:
                continue
            if all(w.isdigit() for w in gram):
                continue
            if any(len(w) < 2 for w in gram):
                continue
            out.add(" ".join(gram))
    return out


def _age_days(published_at: str | None, now: datetime.datetime) -> float:
    if not published_at:
        return float(WINDOW_DAYS)
    try:
        when = datetime.datetime.fromisoformat(published_at.replace("Z", "+00:00"))
    except ValueError:
        return float(WINDOW_DAYS)
    return max(0.5, (now - when).total_seconds() / 86400)


def _compact(n: int) -> str:
    if n >= 1_000_000:
        return f"{n / 1_000_000:.1f}M"
    if n >= 1_000:
        return f"{n / 1_000:.0f}K"
    return str(n)


def rank(videos: list[dict], seeds: list[str], existing: set[str],
         now: datetime.datetime | None = None, limit: int = MAX_TOPICS) -> list[dict]:
    """Pure ranking over fetched videos. ``videos`` items carry ``title``,
    ``url``, ``channel``, ``views`` and ``published_at``. Deterministic."""
    now = now or datetime.datetime.now(datetime.timezone.utc)
    seed_words = {w for s in seeds for w in _words(s)}
    by_phrase: dict[str, dict] = defaultdict(lambda: {"videos": {}, "channels": set()})
    for v in videos:
        velocity = (v.get("views") or 0) / _age_days(v.get("published_at"), now)
        for p in phrases(v.get("title") or ""):
            # A phrase made only of the seed's own words restates the niche
            # ("sustainable living") instead of naming what is trending in it.
            if set(p.split()) <= seed_words:
                continue
            slot = by_phrase[p]
            slot["videos"][v["url"]] = {**v, "velocity": velocity}
            if v.get("channel"):
                slot["channels"].add(v["channel"])

    scored = []
    for phrase, slot in by_phrase.items():
        vids = list(slot["videos"].values())
        if len(vids) < MIN_VIDEOS or len(slot["channels"]) < 2:
            continue
        if phrase in existing:
            continue
        velocity = sum(v["velocity"] for v in vids)
        # Breadth matters: three channels covering it beats one big upload.
        # Without view counts (news), coverage across sources is the signal.
        score = (math.log10(1 + velocity) + 0.8 * math.log2(1 + len(vids))) \
            * (1 + 0.35 * (len(slot["channels"]) - 1))
        scored.append((score, phrase, vids, slot["channels"]))
    scored.sort(key=lambda s: (-s[0], s[1]))

    out: list[dict] = []
    taken_words: list[set[str]] = []
    for score, phrase, vids, channels in scored:
        words = set(phrase.split())
        # Skip near-duplicates of a topic already chosen ("air fryer recipes"
        # after "air fryer").
        if any(len(words & t) >= min(len(words), len(t)) for t in taken_words):
            continue
        taken_words.append(words)
        vids.sort(key=lambda v: -v["velocity"])
        counted = [v["views"] for v in vids if isinstance(v.get("views"), int)]
        views = sum(counted) if counted else None
        newest = min(_age_days(v.get("published_at"), now) for v in vids)
        top = vids[0]
        kinds = {v.get("kind") or "youtube" for v in vids}
        kind = kinds.pop() if len(kinds) == 1 else "mixed"
        top_age = max(1, round(_age_days(top.get("published_at"), now)))
        if kind == "news":
            why = (f"{len(vids)} articles from {len(channels)} sites in the last "
                   f"{WINDOW_DAYS} days. Latest: “{top['title']}” ({top_age}d ago).")
        elif kind == "web":
            why = (f"{len(vids)} web pages from {len(channels)} sites in the last "
                   f"{WINDOW_DAYS} days (web coverage; no view counts). Latest: "
                   f"“{top['title']}” ({top_age}d ago).")
        else:
            noun = "videos" if kind == "youtube" else "posts"
            where = "channels" if kind == "youtube" else "creators"
            top_views = (f"{_compact(top['views'])} views" if isinstance(top.get("views"), int)
                         else "views not reported")
            total = (f", {_compact(views)} views combined"
                     + (f" ({len(counted)} of {len(vids)} report views)"
                        if len(counted) < len(vids) else "")
                     if views is not None else "; view counts not reported")
            why = (f"{len(vids)} {noun} from {len(channels)} {where} in the last "
                   f"{WINDOW_DAYS} days{total}. Top: “{top['title']}” ({top_views}, "
                   f"{top_age}d ago)."
                   + (f" Newest {max(1, round(newest))}d ago." if newest < 3 else ""))
        source = SOURCE_BY_KIND.get(kind, "trending_mixed")
        out.append({
            "label": phrase.title() if phrase.islower() else phrase,
            "question": f"What is new with {phrase} right now?",
            "source": source,
            "source_label": SOURCE_LABELS.get(source, source),
            "classification": "observed_trend",
            "score": round(score, 2),
            "videos": len(vids),
            "channels": len(channels),
            "views": views,
            "why_now": why,
            "evidence": [
                {"title": v["title"], "url": v["url"], "channel": v.get("channel"),
                 "views": v.get("views") if isinstance(v.get("views"), int) else None,
                 "published_at": v.get("published_at"),
                 "source": SOURCE_BY_KIND.get(v.get("kind") or "youtube")}
                for v in vids[:3]
            ],
        })
        if len(out) >= limit:
            break
    return out


SOURCE_BY_KIND = {"youtube": "trending_youtube", "social": "trending_social",
                  "web": "trending_web", "news": "trending_news"}
SOURCE_LABELS = {
    "trending_youtube": "YouTube (real view counts)",
    "trending_social": "SocialCrawl (platform engagement where reported)",
    "trending_web": "Recent web coverage (Tavily/Exa; no view counts)",
    "trending_news": "News coverage (GDELT; no view counts)",
    "trending_mixed": "Mixed sources",
}
QUOTA_NOTE = ("YouTube's daily search quota is used up (it resets at "
              "midnight Pacific time)")


class QuotaExceeded(Exception):
    """YouTube refused the search: the project's daily quota is used up."""


def _news_window(seed: str) -> list[dict]:
    """GDELT articles from the window: free, keyless, dated, many publishers.
    No view counts, so a topic needs coverage across several sites."""
    from . import connectors

    try:
        records = connectors.gdelt_articles(seed, max_records=75, timeout=REQUEST_TIMEOUT,
                                            timespan=f"{WINDOW_DAYS}d")
    except Exception:  # noqa: BLE001 - rate limited or unreachable: no news trend
        return []
    return [{
        "id": r["fingerprint"], "title": r["title"], "url": r["source_url"],
        "channel": r.get("external_id"), "published_at": r.get("published_at"),
        "views": 0, "kind": "news",
    } for r in records]


def _youtube_window(seed: str, since: str) -> list[dict]:
    from . import connectors

    key = connectors.resolve("youtube")
    if not key:
        return []
    url = "https://www.googleapis.com/youtube/v3/search?" + urllib.parse.urlencode({
        "part": "snippet", "q": seed, "order": "viewCount", "type": "video",
        "maxResults": PER_SEED, "publishedAfter": since, "key": key,
        "relevanceLanguage": "en",
    })
    try:
        data = json.loads(connectors._fetch(url, timeout=REQUEST_TIMEOUT))
    except urllib.error.HTTPError as exc:
        # The classifier marks a quota refusal for every process until
        # midnight Pacific; a rejected key is reported as a rejected key.
        kind = connectors._note_http("youtube", exc)
        if kind == "quota_exhausted":
            raise QuotaExceeded() from None
        if kind == "key_rejected":
            raise KeyRejected((connectors.LAST_STATUS.get("youtube") or {}).get("reason")
                              or "YouTube rejected the API key") from None
        return []
    except (urllib.error.URLError, ValueError, OSError):
        return []
    connectors.record_youtube_units(100)  # search.list
    connectors._status("youtube", True, f"{len(data.get('items') or [])} items (trending)")
    out = []
    for item in data.get("items") or []:
        vid = (item.get("id") or {}).get("videoId")
        sn = item.get("snippet") or {}
        if vid and sn.get("title"):
            out.append({
                "id": vid, "title": html.unescape(sn["title"]),
                "url": f"https://www.youtube.com/watch?v={vid}",
                "channel": sn.get("channelTitle"),
                # Unknown until videos.list answers; never a made-up 0.
                "published_at": sn.get("publishedAt"), "views": None,
                "kind": "youtube",
            })
    return out


class KeyRejected(Exception):
    """YouTube refused the key itself (invalid, restricted or API disabled)."""


def _youtube_views(videos: list[dict]) -> None:
    from . import connectors

    key = connectors.resolve("youtube")
    ids = [v["id"] for v in videos if v.get("id")]
    for i in range(0, len(ids), 50):
        url = "https://www.googleapis.com/youtube/v3/videos?" + urllib.parse.urlencode({
            "part": "statistics", "id": ",".join(ids[i:i + 50]), "key": key,
        })
        data = connectors.fetch_json(url, timeout=REQUEST_TIMEOUT, provider="youtube") or {}
        if data:
            connectors.record_youtube_units(1)  # videos.list
        stats = {it.get("id"): (it.get("statistics") or {}) for it in data.get("items") or []}
        for v in videos:
            s = stats.get(v.get("id"))
            if s and str(s.get("viewCount", "")).isdigit():
                v["views"] = int(s["viewCount"])


def seeds_for(brief: dict, interests: list[str]) -> list[str]:
    persona = brief.get("persona") or {}
    strategy = brief.get("strategy") or {}
    pools: list = [persona.get("niche"), *(brief.get("niches") or []),
                   *(persona.get("content_pillars") or []),
                   *(strategy.get("content_pillars") or []), *interests,
                   brief.get("category")]
    out: list[str] = []
    for value in pools:
        if not isinstance(value, str):
            continue
        value = " ".join(value.split())[:80]
        if value and value.lower() not in {s.lower() for s in out}:
            out.append(value)
        if len(out) >= MAX_SEEDS:
            break
    return out


def _social_window(seed: str) -> list[dict]:
    """SocialCrawl multi search for one seed (budgeted there). Views and likes
    are the platform's own numbers, or None when it did not report them."""
    from . import socialcrawl as sc

    settings = sc.get_settings()
    platforms = sc.platforms_for_topic(seed, disabled=settings.get("disabled_platforms"))
    platforms = (["youtube"] + [p for p in platforms if p != "youtube"])[:3]
    since = (datetime.datetime.now(datetime.timezone.utc)
             - datetime.timedelta(days=WINDOW_DAYS)).date().isoformat()
    result = sc.search_multi(seed, platforms, purpose="trending", since=since,
                             timeout=REQUEST_TIMEOUT * 3)
    out = []
    for record in sc.items_to_records(result):
        out.append({
            "id": record["fingerprint"], "title": record["title"],
            "url": record["source_url"],
            "channel": record.get("author") or record.get("original_platform"),
            "published_at": record.get("published_at"),
            "views": record.get("views"), "kind": "social",
            "platform": record.get("original_platform"),
        })
    return out


def _web_window(seed: str, provider: str) -> list[dict]:
    """Recent web pages (Tavily or Exa), budgeted and reused like research.
    No view counts: a topic needs coverage across several sites."""
    from . import connectors, web_research

    since = datetime.date.today() - datetime.timedelta(days=WINDOW_DAYS)
    if provider == "tavily":
        records = web_research.tavily_search(f"{seed} news this week", max_results=10,
                                             timeout=REQUEST_TIMEOUT, days=WINDOW_DAYS)
    else:
        records = web_research.exa_search(f"recent developments in {seed}", max_results=10,
                                          timeout=REQUEST_TIMEOUT,
                                          start_published_date=since)
    return [{
        "id": r["fingerprint"], "title": r["title"], "url": r["source_url"],
        "channel": connectors._host(r["source_url"]) or provider,
        "published_at": r.get("published_at"), "views": None, "kind": "web",
        "provider": provider,
    } for r in records]


def _socialcrawl_enabled() -> bool:
    from . import connectors

    if not connectors.resolve("socialcrawl"):
        return False
    try:
        from . import socialcrawl as sc

        return bool(sc.get_settings().get("enabled"))
    except Exception:  # noqa: BLE001 - settings unreadable: not enabled
        return False


def _youtube_step(seeds: list[str], since: str, key: str, notes: list[str],
                  chain: list[dict]) -> dict[str, dict]:
    from . import connectors

    videos: dict[str, dict] = {}
    if connectors.youtube_block(key):
        notes.append(QUOTA_NOTE)
        chain.append({"source": "youtube", "outcome": "skipped",
                      "detail": connectors.youtube_skip_reason(key)})
        return videos

    def window(seed):
        try:
            return _youtube_window(seed, since), None
        except QuotaExceeded:
            return [], "quota"
        except KeyRejected as exc:
            return [], str(exc)

    with ThreadPoolExecutor(max_workers=MAX_SEEDS) as pool:
        batches = list(pool.map(window, seeds[:MAX_SEEDS]))
    for batch, _ in batches:
        for v in batch:
            videos.setdefault(v["id"], v)
    problems = [p for _, p in batches if p]
    if "quota" in problems:
        notes.append(QUOTA_NOTE)
    elif problems:
        notes.append(problems[0].rstrip("."))
    if videos:
        _youtube_views(list(videos.values()))
    chain.append({"source": "youtube", "outcome": "ok" if videos else "empty",
                  "found": len(videos),
                  "detail": "; ".join(dict.fromkeys(problems)) or None})
    return videos


# --- spend control -------------------------------------------------------------
# Every trending fetch can cost up to MAX_SEEDS YouTube searches (100 units
# each) out of a 10,000-unit project quota shared by all users. Three guards:
#   1. the fetched window is reused for CACHE_SECONDS per seed set (repeat
#      clicks, and every channel with the same seeds, cost nothing);
#   2. trending may spend at most TRENDING_DAILY_SEARCHES YouTube searches per
#      Pacific day, leaving the rest of the quota for research runs;
#   3. a per-user cooldown (``allow_request``) for the route to apply.

CACHE_SECONDS = 30 * 60
EMPTY_CACHE_SECONDS = 5 * 60
TRENDING_DAILY_SEARCHES = 30          # 3,000 units: 30% of the default quota
USER_COOLDOWN_SECONDS = 20
_fetch_cache: dict[str, tuple[float, dict]] = {}
_spend: dict[str, int] = {}
_user_last: dict[str, float] = {}
_guard = __import__("threading").Lock()


def _cache_key(seeds: list[str]) -> str:
    import hashlib

    norm = sorted({" ".join(s.lower().split()) for s in seeds[:MAX_SEEDS] if s})
    return hashlib.sha256(json.dumps(norm).encode()).hexdigest()[:32]


def _take_search_budget(n: int) -> bool:
    """Reserve ``n`` trending YouTube searches for today; False when the daily
    trending share is spent."""
    from . import connectors

    day = connectors.pacific_today().isoformat()
    with _guard:
        for old in [d for d in _spend if d != day]:
            _spend.pop(old, None)
        if _spend.get(day, 0) + n > TRENDING_DAILY_SEARCHES:
            return False
        _spend[day] = _spend.get(day, 0) + n
        return True


def allow_request(user_id: str, now: float | None = None) -> tuple[bool, float]:
    """(allowed, seconds_to_wait) for one user's trending click. The route
    calls this before ``trending_for``; a cached answer is served regardless."""
    import time as _time

    now = _time.monotonic() if now is None else now
    with _guard:
        last = _user_last.get(user_id)
        if last is not None and now - last < USER_COOLDOWN_SECONDS:
            return False, round(USER_COOLDOWN_SECONDS - (now - last), 1)
        if len(_user_last) > 5000:
            _user_last.clear()
        _user_last[user_id] = now
        return True, 0.0


def cached_result(seeds: list[str]) -> dict | None:
    """The last fetched window for these seeds, if younger than CACHE_SECONDS."""
    import time as _time

    hit = _fetch_cache.get(_cache_key(seeds))
    # An empty window (a failure or a quiet niche) is retried sooner.
    ttl = CACHE_SECONDS if hit and hit[1].get("videos") else EMPTY_CACHE_SECONDS
    if hit and _time.time() - hit[0] < ttl:
        return hit[1]
    return None


def trending_for(seeds: list[str], existing: set[str], limit: int = MAX_TOPICS) -> dict:
    """Fetch (or reuse a fetch younger than CACHE_SECONDS) and rank down the
    fallback chain. Returns items plus an honest status of what ran
    (``chain``: every step, its outcome and why) and ``fetched_at``."""
    import time as _time

    if not seeds:
        return {"items": [], "seeds": [], "status": "no_seed",
                "detail": "Add a niche or an interest to this channel first."}
    window = cached_result(seeds)
    cached = window is not None
    if window is None:
        window = _fetch_window(seeds)
        _fetch_cache[_cache_key(seeds)] = (_time.time(), window)
        if len(_fetch_cache) > 500:
            oldest = sorted(_fetch_cache.items(), key=lambda kv: kv[1][0])[:250]
            for k, _ in oldest:
                _fetch_cache.pop(k, None)
    return _rank_window(window, seeds, existing, limit, cached=cached)


def _fetch_window(seeds: list[str]) -> dict:
    from . import connectors

    now = datetime.datetime.now(datetime.timezone.utc)
    since = (now - datetime.timedelta(days=WINDOW_DAYS)).strftime("%Y-%m-%dT%H:%M:%SZ")
    videos: dict[str, dict] = {}
    notes: list[str] = []
    chain: list[dict] = []
    source = "youtube"
    key = connectors.resolve("youtube")
    if key and not _take_search_budget(min(len(seeds), MAX_SEEDS)):
        notes.append("today's YouTube allowance for trending is used up (the rest of "
                     "the quota is kept for research)")
        chain.append({"source": "youtube", "outcome": "skipped",
                      "detail": f"trending may use {TRENDING_DAILY_SEARCHES} YouTube "
                                "searches a day; resets at midnight Pacific"})
    elif key:
        videos = _youtube_step(seeds, since, key, notes, chain)
    else:
        notes.append("no YouTube Data API key is configured")
        chain.append({"source": "youtube", "outcome": "skipped",
                      "detail": "no YouTube Data API key configured"})

    if not videos and _socialcrawl_enabled():
        source = "social"
        for seed in seeds[:2]:
            try:
                for v in _social_window(seed):
                    videos.setdefault(v["id"], v)
            except Exception as exc:  # noqa: BLE001 - budget, credits, network
                chain.append({"source": "socialcrawl", "outcome": "error",
                              "detail": str(exc)[:160]})
                break
        if videos:
            chain.append({"source": "socialcrawl", "outcome": "ok", "found": len(videos)})

    if not videos:
        for provider in ("tavily", "exa"):
            if not connectors.resolve(provider):
                continue
            source = "web"
            for seed in seeds[:2]:
                try:
                    for v in _web_window(seed, provider):
                        videos.setdefault(v["id"], v)
                except Exception as exc:  # noqa: BLE001 - budget or provider refusal
                    chain.append({"source": provider, "outcome": "error",
                                  "detail": str(exc)[:160]})
                    break
            if videos:
                chain.append({"source": provider, "outcome": "ok", "found": len(videos)})
                break

    if not videos:
        # Same question, asked of the news: what is being written about now.
        source = "news"
        for seed in seeds[:2]:
            for v in _news_window(seed):
                videos.setdefault(v["id"], v)
        chain.append({"source": "gdelt", "outcome": "ok" if videos else "empty",
                      "found": len(videos)})
    return {"videos": list(videos.values()), "notes": notes, "chain": chain,
            "source": source, "fetched_at": now.isoformat()}


def _rank_window(window: dict, seeds: list[str], existing: set[str], limit: int,
                 *, cached: bool) -> dict:
    now = datetime.datetime.now(datetime.timezone.utc)
    videos = {v["id"]: v for v in window["videos"]}
    notes, chain, source = list(window["notes"]), window["chain"], window["source"]
    stamp = {"fetched_at": window["fetched_at"], "cached": cached}
    if not videos:
        return {"items": [], "seeds": seeds, "status": "no_results", "source": None,
                "notes": notes, "window_days": WINDOW_DAYS, "chain": chain, **stamp,
                "detail": (("; ".join(notes)[:1].upper() + "; ".join(notes)[1:] + ". ")
                           if notes else "")
                + f"No recent videos or news found for {', '.join(seeds[:2])}."}
    items = rank([dict(v) for v in videos.values()], seeds, existing, now=now, limit=limit)
    label = {"youtube": "videos", "social": "social posts", "web": "web pages",
             "news": "news articles"}[source]
    where = {"social": "From SocialCrawl", "web": "From recent web coverage",
             "news": "From the news"}
    if items:
        detail = (f"{where[source]}, because {'; '.join(notes)}."
                  if source != "youtube" and notes else None)
    else:
        detail = (f"{len(videos)} recent {label} scanned; no phrase recurred across "
                  "sources strongly enough to call it a trend.")
    return {
        "items": items, "seeds": seeds, "status": "ok" if items else "no_trend",
        "source": source, "source_label": SOURCE_LABELS[SOURCE_BY_KIND[source]],
        "notes": notes, "chain": chain,
        "videos_scanned": len(videos), "window_days": WINDOW_DAYS,
        "detail": detail, **stamp,
    }
