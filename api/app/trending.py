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

Brave web search (when configured) adds a corroboration count only; it never
creates a topic on its own, because a web page has no reliable view count or
date. With no YouTube key the function says so instead of guessing.
"""
from __future__ import annotations

import datetime
import html
import math
import re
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
        score = math.log10(1 + velocity) * (1 + 0.35 * (len(slot["channels"]) - 1))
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
        views = sum(v.get("views") or 0 for v in vids)
        newest = min(_age_days(v.get("published_at"), now) for v in vids)
        top = vids[0]
        out.append({
            "label": phrase.title() if phrase.islower() else phrase,
            "question": f"What is new with {phrase} right now?",
            "source": "trending_youtube",
            "classification": "observed_trend",
            "score": round(score, 2),
            "videos": len(vids),
            "channels": len(channels),
            "views": views,
            "why_now": (
                f"{len(vids)} videos from {len(channels)} channels in the last "
                f"{WINDOW_DAYS} days, {_compact(views)} views combined. Top: "
                f"“{top['title']}” ({_compact(top.get('views') or 0)} views, "
                f"{max(1, round(_age_days(top.get('published_at'), now)))}d ago)."
                + (f" Newest {max(1, round(newest))}d ago." if newest < 3 else "")
            ),
            "evidence": [
                {"title": v["title"], "url": v["url"], "channel": v.get("channel"),
                 "views": v.get("views"), "published_at": v.get("published_at")}
                for v in vids[:3]
            ],
        })
        if len(out) >= limit:
            break
    return out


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
    data = connectors.fetch_json(url, timeout=REQUEST_TIMEOUT, provider="youtube") or {}
    out = []
    for item in data.get("items") or []:
        vid = (item.get("id") or {}).get("videoId")
        sn = item.get("snippet") or {}
        if vid and sn.get("title"):
            out.append({
                "id": vid, "title": html.unescape(sn["title"]),
                "url": f"https://www.youtube.com/watch?v={vid}",
                "channel": sn.get("channelTitle"),
                "published_at": sn.get("publishedAt"), "views": 0,
            })
    return out


def _youtube_views(videos: list[dict]) -> None:
    from . import connectors

    key = connectors.resolve("youtube")
    ids = [v["id"] for v in videos if v.get("id")]
    for i in range(0, len(ids), 50):
        url = "https://www.googleapis.com/youtube/v3/videos?" + urllib.parse.urlencode({
            "part": "statistics", "id": ",".join(ids[i:i + 50]), "key": key,
        })
        data = connectors.fetch_json(url, timeout=REQUEST_TIMEOUT, provider="youtube") or {}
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


def trending_for(seeds: list[str], existing: set[str], limit: int = MAX_TOPICS) -> dict:
    """Fetch and rank. Returns items plus an honest status of what ran."""
    from . import connectors

    if not seeds:
        return {"items": [], "seeds": [], "status": "no_seed",
                "detail": "Add a niche or an interest to this channel first."}
    if not connectors.resolve("youtube"):
        return {"items": [], "seeds": seeds, "status": "no_youtube_key",
                "detail": "Trending topics need the YouTube Data API key in Settings."}
    now = datetime.datetime.now(datetime.timezone.utc)
    since = (now - datetime.timedelta(days=WINDOW_DAYS)).strftime("%Y-%m-%dT%H:%M:%SZ")
    with ThreadPoolExecutor(max_workers=MAX_SEEDS) as pool:
        batches = list(pool.map(lambda s: _youtube_window(s, since), seeds[:MAX_SEEDS]))
    videos: dict[str, dict] = {}
    for batch in batches:
        for v in batch:
            videos.setdefault(v["id"], v)
    if not videos:
        return {"items": [], "seeds": seeds, "status": "no_results",
                "detail": f"YouTube returned no videos from the last {WINDOW_DAYS} days."}
    _youtube_views(list(videos.values()))
    items = rank(list(videos.values()), seeds, existing, now=now, limit=limit)
    return {
        "items": items, "seeds": seeds, "status": "ok" if items else "no_trend",
        "videos_scanned": len(videos), "window_days": WINDOW_DAYS,
        "detail": None if items else (
            f"{len(videos)} recent videos scanned; no phrase recurred across "
            "channels strongly enough to call it a trend."
        ),
    }
