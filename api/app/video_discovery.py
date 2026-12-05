"""YouTube-first discovery: query families, video references, channels.

The research object is a video, not an article (mandate §1/§6). A topic is
expanded into several query families — the subject itself, its keywords, then
challenge / transformation / comparison / frustration / experiment / workflow /
misconception / tools / audience questions — and YouTube is searched for each.
Results are deduplicated by video id, enriched with public duration and
statistics, and reduced to the channels worth watching.

Every reference keeps the query family that found it and the retrieval time.
Only public API fields are read; no private analytics, no download, no invented
metrics. When no key is configured or the daily quota is spent, discovery says
so instead of imitating a result.
"""
from __future__ import annotations

import datetime
import json
import re

from . import connectors

# One search.list call costs 100 units of the 10,000/unit default project
# quota, so a run asks at most this many families. Five families x 10 results
# is 50 raw references before deduplication, which comfortably covers the
# 30-60 video target of a healthy run without spending a day's quota.
MAX_VIDEO_QUERIES = 5
MAX_PER_QUERY = 10
DEFAULT_WINDOW_DAYS = 30
MAX_ENRICH = 50          # videos.list takes up to 50 ids for 1 unit

# (family, query template, what the family is for). ``{topic}`` is the topic's
# own words; the templates are deliberately different *angles*, so a run does
# not search the same phrase five times (mandate §6.2).
FAMILIES: tuple[tuple[str, str, str], ...] = (
    ("challenge", "{topic} challenge", "a test with a win condition"),
    ("transformation", "{topic} before and after", "a visible change the viewer watches"),
    ("comparison", "{topic} vs", "two approaches to the same task"),
    ("frustration", "{topic} problem", "a real annoyance the audience hit"),
    ("experiment", "{topic} experiment", "an unusual thing tried on camera"),
    ("workflow", "{topic} workflow", "how the work is actually done"),
    ("misconception", "{topic} myth", "a belief the video can test"),
    ("tools", "{topic} tools", "the instruments people choose between"),
    ("questions", "{topic} questions", "what the audience asks"),
)

_FORMAT_TAG = re.compile(r"#shorts?\b", re.I)


def _clean(text) -> str:
    return " ".join(re.sub(r"[?!\"“”]", " ", text or "").split())


def query_families(topic: dict, limit: int = MAX_VIDEO_QUERIES) -> list[dict]:
    """Bounded, deduplicated query families for one topic.

    The topic's own name leads, then up to two keywords it named, then the
    angle templates. A family that reproduces an earlier query is dropped, so
    a one-word topic still gets distinct angles instead of repeats.
    """
    name = _clean((topic or {}).get("name"))
    out: list[dict] = []
    seen: set[str] = set()

    def add(family: str, query: str, intent: str) -> None:
        text = _clean(query)
        if not text or text.lower() in seen:
            return
        seen.add(text.lower())
        out.append({"family": family, "query": text, "intent": intent})

    if name:
        add("subject", name, "the topic itself")
    for keyword in (topic or {}).get("keywords") or []:
        add("keyword", keyword, "a subject the creator named")
    for family, template, intent in FAMILIES:
        if name:
            add(family, template.format(topic=name), intent)
    return out[:max(1, int(limit))]


def classify_format(record: dict) -> str:
    """`shorts` / `long` / `unknown` from public metadata only.

    A `#shorts` tag is decisive; otherwise the enriched duration decides. Search
    results carry neither, so an unenriched video is honestly `unknown`.
    """
    text = f"{record.get('title') or ''} {record.get('summary') or ''}"
    if _FORMAT_TAG.search(text):
        return "shorts"
    duration = record.get("duration_seconds")
    if isinstance(duration, (int, float)) and duration > 0:
        return "shorts" if duration <= 60 else "long"
    return "unknown"


def channel_landscape(videos: list[dict], limit: int = 20) -> list[dict]:
    """The channels behind a video set, with how many videos each contributed."""
    groups: dict[str, dict] = {}
    for video in videos:
        key = str(video.get("channel_id") or (video.get("channel_title") or "").lower())
        if not key:
            continue
        group = groups.setdefault(key, {
            "channel_id": video.get("channel_id"),
            "channel_title": video.get("channel_title"),
            "videos": 0, "families": set(), "latest": None,
        })
        group["videos"] += 1
        group["families"].update(video.get("families") or [])
        published = str(video.get("published_at") or "")
        if published and (group["latest"] is None or published > group["latest"]):
            group["latest"] = published
    out = [{
        "channel_id": g["channel_id"], "channel_title": g["channel_title"],
        "videos": g["videos"], "families": sorted(g["families"]), "latest": g["latest"],
    } for g in groups.values()]
    out.sort(key=lambda c: (-c["videos"], str(c["channel_title"] or "")))
    return out[:max(1, int(limit))]


def discover(topic: dict, *, window_days: int = DEFAULT_WINDOW_DAYS,
             max_queries: int = MAX_VIDEO_QUERIES, per_query: int = MAX_PER_QUERY,
             timeout: float | None = None, published_after: str | None = None,
             enrich: bool = True, families: list[dict] | None = None) -> dict:
    """Search YouTube across query families and return deduplicated references.

    Returns ``{videos, channels, queries, skipped, counts}``. ``skipped`` is the
    honest reason when no key is configured or the quota is spent; ``videos`` is
    then empty. A failed family is counted, never fatal.
    """
    reason = connectors.youtube_skip_reason()
    if reason:
        return {"videos": [], "channels": [], "queries": [], "skipped": reason,
                "counts": {"queries": 0, "results": 0, "duplicates": 0, "failures": {}}}

    selected = families if families is not None else query_families(topic, max_queries)
    after = published_after or (
        datetime.datetime.now(datetime.timezone.utc)
        - datetime.timedelta(days=window_days)
    ).isoformat()
    videos: dict[str, dict] = {}
    counts = {"queries": 0, "results": 0, "duplicates": 0, "failures": {}}
    for family in selected:
        try:
            rows = connectors.youtube_search(
                family["query"], published_after=after,
                max_results=per_query, timeout=timeout)
        except Exception as exc:  # noqa: BLE001 - one family never sinks the run
            counts["failures"][family["family"]] = f"{type(exc).__name__}: {exc}"[:200]
            continue
        counts["queries"] += 1
        for row in rows or []:
            video_id = row.get("external_id")
            if not video_id:
                continue
            counts["results"] += 1
            existing = videos.get(str(video_id))
            if existing:
                counts["duplicates"] += 1
                if family["family"] not in existing["families"]:
                    existing["families"].append(family["family"])
                continue
            videos[str(video_id)] = {**row, "video_id": str(video_id),
                                     "families": [family["family"]]}

    if enrich and videos:
        details = connectors.youtube_video_details(list(videos)[:MAX_ENRICH],
                                                   timeout=timeout)
        for video_id, info in details.items():
            if video_id in videos:
                videos[video_id].update({k: v for k, v in info.items() if v is not None})

    ordered = sorted(
        videos.values(),
        key=lambda r: (str(r.get("published_at") or ""), str(r.get("title") or "")),
        reverse=True,
    )
    for record in ordered:
        record["format"] = classify_format(record)
    return {
        "videos": ordered,
        "channels": channel_landscape(ordered),
        "queries": [f["query"] for f in selected],
        "skipped": None,
        "counts": counts,
    }


def store_discovered(cur, topic_id: str, videos: list[dict],
                     channel_id: str | None = None) -> int:
    """Upsert one run's video references. Re-reading a topic updates in place."""
    rows = [{
        "topic_id": str(topic_id),
        "clipdesk_channel_id": str(channel_id) if channel_id else None,
        "video_id": str(v.get("video_id") or v.get("external_id") or ""),
        "url": v.get("source_url") or "",
        "title": (v.get("title") or "")[:400],
        "summary": (v.get("summary") or "")[:800] or None,
        "youtube_channel_id": v.get("channel_id"),
        "channel_title": v.get("channel_title"),
        "thumbnail_url": v.get("thumbnail"),
        "published_at": v.get("published_at"),
        "duration_seconds": v.get("duration_seconds"),
        "view_count": v.get("view_count"),
        "like_count": v.get("like_count"),
        "comment_count": v.get("comment_count"),
        "format": v.get("format") or "unknown",
        "families": list(v.get("families") or []),
        "provider": v.get("provider") or "youtube",
        "method": v.get("method") or "search.list",
        "retrieved_at": v.get("retrieved_at"),
    } for v in videos or [] if (v.get("video_id") or v.get("external_id"))]
    if not rows:
        return 0
    cur.execute(
        "INSERT INTO discovered_videos (topic_id, clipdesk_channel_id, video_id, "
        "url, title, summary, youtube_channel_id, channel_title, thumbnail_url, "
        "published_at, duration_seconds, view_count, like_count, comment_count, "
        "format, families, provider, method, retrieved_at) "
        "SELECT x.topic_id, x.clipdesk_channel_id, x.video_id, x.url, x.title, "
        "x.summary, x.youtube_channel_id, x.channel_title, x.thumbnail_url, "
        "x.published_at, x.duration_seconds, x.view_count, x.like_count, "
        "x.comment_count, x.format, x.families, x.provider, x.method, "
        "COALESCE(x.retrieved_at, now()) "
        "FROM jsonb_to_recordset(%s::jsonb) AS x(topic_id uuid, "
        "clipdesk_channel_id uuid, video_id text, url text, title text, "
        "summary text, youtube_channel_id text, channel_title text, "
        "thumbnail_url text, published_at timestamptz, duration_seconds "
        "double precision, view_count bigint, like_count bigint, comment_count "
        "bigint, format text, families text[], provider text, method text, "
        "retrieved_at timestamptz) "
        "ON CONFLICT (topic_id, video_id) DO UPDATE SET title = EXCLUDED.title, "
        "summary = EXCLUDED.summary, youtube_channel_id = EXCLUDED.youtube_channel_id, "
        "channel_title = EXCLUDED.channel_title, thumbnail_url = EXCLUDED.thumbnail_url, "
        "published_at = EXCLUDED.published_at, duration_seconds = EXCLUDED.duration_seconds, "
        "view_count = EXCLUDED.view_count, like_count = EXCLUDED.like_count, "
        "comment_count = EXCLUDED.comment_count, format = EXCLUDED.format, "
        "families = EXCLUDED.families, retrieved_at = EXCLUDED.retrieved_at, "
        "updated_at = now()",
        (json.dumps(rows, default=str),),
    )
    return max(0, cur.rowcount)
