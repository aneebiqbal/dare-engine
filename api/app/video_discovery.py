"""YouTube-first discovery: adaptive query families, references, quota.

The research object is a video, not an article (mandate §1/§6). A topic is
expanded into several query families — the subject itself, its keywords, then
challenge / transformation / comparison / frustration / experiment / workflow /
misconception / tools / audience questions — and YouTube is searched for each.

Two problems this module exists to solve (mandate §3/§4):

* **Yield.** ``order=viewCount`` inside a fixed 30-day window hides the
  established reference videos a creator actually needs, and a family that
  returns nothing used to consume its slot anyway. Each query now carries a
  strategy (evergreen references, current demand, closest relevance) and the
  remaining budget is re-allocated toward the strategies that are producing
  evidence.
* **Quota.** One ``search.list`` call costs 100 units of a 10,000-unit day.
  The planner reads the provider ledger, reserves units for interactive
  creator requests, and never spends the reserve on autonomous work.

Every reference keeps the query family and strategy that found it, the channel
it came from and the retrieval time. Only public API fields are read; no
private analytics, no download, no invented metrics. When no key is configured
or the daily quota is spent, discovery says so instead of imitating a result.
"""
from __future__ import annotations

import datetime
import json
import re
import time

from . import connectors

# One search.list call costs 100 units of the 10,000/unit default project
# quota. Five families x 10 results is 50 raw references before deduplication,
# which covers the 30-60 video target of a healthy run without spending a day.
MAX_VIDEO_QUERIES = 5
# The adaptive planner may draw on more families than it runs, so an empty
# family's budget is redirected instead of wasted.
MAX_CANDIDATE_QUERIES = 9
# A topic's own keywords are searched, but never more than this many, so a long
# keyword list cannot consume the whole plan and hide the angle families.
MAX_KEYWORD_QUERIES = 2
MAX_PER_QUERY = 10
DEFAULT_WINDOW_DAYS = 30
MAX_ENRICH = 50          # videos.list takes up to 50 ids for 1 unit

SEARCH_UNITS_PER_QUERY = 100
DEFAULT_DAILY_SEARCH_UNITS = 10000
# Held back for interactive creator requests (mandate §4): autonomous research
# must never be able to spend the whole day and leave the owner unable to ask
# a question. Two searches' worth is the floor; the owner can raise it.
RESERVED_SEARCH_UNITS = 2000

# (order, window_days, what the strategy is for). ``window_days`` None means
# no publishedAfter filter: the objective is not recency.
STRATEGIES: dict[str, dict] = {
    "evergreen": {
        "order": "viewCount", "window_days": None,
        "intent": "established reference videos people still watch",
    },
    "recent": {
        "order": "date", "window_days": 21,
        "intent": "what the audience is watching now",
    },
    "relevance": {
        "order": "relevance", "window_days": None,
        "intent": "the closest match to the topic",
    },
}
# Which strategy leads each family. The subject and the creator's own keywords
# are searched for established references first; the angle families alternate
# relevance / recent so one run sees both the canon and the current demand.
_STRATEGY_CYCLE = ("evergreen", "relevance", "recent")

# (family, query template, what the family is for). ``{topic}`` is the topic's
# own words; the templates are deliberately different *angles*, so a run does
# not search the same phrase five times (mandate §3).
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
_STOP = frozenset(
    "a an and are as at be by for from how in is it its of on or that the to was "
    "what when where which who why will with you your".split())


def _clean(text) -> str:
    return " ".join(re.sub(r"[?!\"“”]", " ", text or "").split())


def topic_terms(topic: dict) -> set[str]:
    """The words that make a result about this topic (name + named keywords)."""
    words: set[str] = set()
    for text in [((topic or {}).get("name") or "")] + list(
            (topic or {}).get("keywords") or []):
        words |= {w for w in re.findall(r"[a-z0-9]+", str(text).lower())
                  if len(w) > 2 and w not in _STOP}
    return words


def matched_terms(record: dict, terms: set[str]) -> list[str]:
    """Which of the topic's words a record's own title/description carries."""
    if not terms:
        return []
    text = f"{record.get('title') or ''} {record.get('summary') or ''}"
    words = set(re.findall(r"[a-z0-9]+", text.lower()))
    return sorted(terms & words)


def candidate_queries(topic: dict, limit: int = MAX_CANDIDATE_QUERIES) -> list[dict]:
    """Every distinct query for one topic, each with its search strategy.

    The topic's own name leads as an established-reference search, then its
    keywords, then the angle families alternating relevance / recent / evergreen
    so a single run sees the canon, the current demand and the closest match.
    A query that reproduces an earlier phrase is dropped.
    """
    name = _clean((topic or {}).get("name"))
    out: list[dict] = []
    seen: set[str] = set()

    def add(family: str, query: str, intent: str, strategy: str) -> None:
        text = _clean(query)
        if not text or text.lower() in seen:
            return
        seen.add(text.lower())
        spec = STRATEGIES[strategy]
        out.append({
            "family": family, "query": text, "intent": intent,
            "strategy": strategy, "order": spec["order"],
            "window_days": spec["window_days"],
        })

    if name:
        add("subject", name, STRATEGIES["evergreen"]["intent"], "evergreen")
    # A topic's own keywords are searched, but they must not crowd out the angle
    # families: a long keyword list would otherwise consume the whole plan and a
    # run would never see the challenge / comparison / question angles. Two
    # keyword queries are interleaved with the angles, not stacked in front.
    keywords = [k for k in ((topic or {}).get("keywords") or [])[:MAX_KEYWORD_QUERIES]]
    cycle = _STRATEGY_CYCLE
    ki = 0
    for n, (family, template, intent) in enumerate(FAMILIES):
        if not name:
            break
        if ki < len(keywords):
            add("keyword", keywords[ki], "a subject the creator named",
                "evergreen" if ki % 2 == 0 else "relevance")
            ki += 1
        add(family, template.format(topic=name), intent, cycle[n % len(cycle)])
    # Keywords beyond the interleaved slots still get a place at the end.
    while ki < len(keywords):
        add("keyword", keywords[ki], "a subject the creator named", "relevance")
        ki += 1
    return out[:max(1, int(limit))]


def query_families(topic: dict, limit: int = MAX_VIDEO_QUERIES) -> list[dict]:
    """The first ``limit`` candidates: the plan a run starts from."""
    return candidate_queries(topic)[:max(1, int(limit))]


def search_budget(used_units: int | None, max_queries: int = MAX_VIDEO_QUERIES,
                  daily_units: int = DEFAULT_DAILY_SEARCH_UNITS,
                  reserved: int = RESERVED_SEARCH_UNITS) -> tuple[int, int]:
    """How many searches this run may make, and the units left after the reserve.

    ``used_units`` is what the provider ledger has already spent today. Unknown
    (None) is treated as "no capacity proven", so an autonomous run makes no
    search rather than assuming the day is free.
    """
    if used_units is None:
        return 0, 0
    remaining = max(0, int(daily_units) - int(used_units) - int(reserved))
    return max(0, min(int(max_queries), remaining // SEARCH_UNITS_PER_QUERY)), remaining


def allocate(candidates: list[dict], budget: int,
             yields: dict[str, int] | None = None) -> list[dict]:
    """Order the candidates for the remaining budget.

    ``yields`` maps a strategy to the unique relevant results it has produced
    so far. A strategy that is producing evidence is tried first; an untested
    one keeps its planned place. This is how a family that returns nothing
    redirects the remaining budget toward the angles that are working
    (mandate §3) instead of consuming its slot and stopping.
    """
    gains = yields or {}
    order = {id(c): i for i, c in enumerate(candidates)}
    return sorted(
        candidates[:max(0, int(budget))],
        key=lambda c: (-int(gains.get(c.get("strategy") or "", 0)), order[id(c)]),
    )


def classify_format(record: dict) -> str:
    """`shorts` / `long` / `unknown` from public metadata only.

    A `#shorts` tag is decisive; otherwise the enriched duration decides. Search
    results carry neither, so an unenriched video is honestly `unknown`. The
    duration heuristic is a guess and is labelled as one — it is never reported
    as a platform-declared format.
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


def published_after_for(strategy: str, window_days: int = DEFAULT_WINDOW_DAYS,
                        published_after: str | None = None,
                        now: datetime.datetime | None = None) -> str | None:
    """The publishedAfter value for one query, or None for an unbounded search."""
    if published_after:
        return published_after
    days = STRATEGIES[strategy].get("window_days")
    if days is None:
        return None
    moment = now or datetime.datetime.now(datetime.timezone.utc)
    return (moment - datetime.timedelta(days=int(days or window_days))).isoformat()


def discover(topic: dict, *, window_days: int = DEFAULT_WINDOW_DAYS,
             max_queries: int = MAX_VIDEO_QUERIES, per_query: int = MAX_PER_QUERY,
             timeout: float | None = None, published_after: str | None = None,
             enrich: bool = True, families: list[dict] | None = None,
             used_units: int | None = 0, adaptive: bool = True,
             daily_units: int = DEFAULT_DAILY_SEARCH_UNITS,
             reserved_units: int = RESERVED_SEARCH_UNITS) -> dict:
    """Search YouTube across query families and return deduplicated references.

    Returns ``{videos, channels, queries, skipped, counts}``. ``skipped`` is the
    honest reason when no key is configured, the quota is spent or the ledger is
    unreadable; ``videos`` is then empty. A failed family is counted, never
    fatal, and an empty family's budget is redirected to the next candidate.

    ``counts["per_query"]`` carries what each query returned, what it cost and
    what it added, so a run can be judged by relevant evidence per unit rather
    than by call count (mandate §3).

    ``used_units`` is what the provider ledger has already spent today. The
    research pipeline passes ``connectors.youtube_units_today()``; passing None
    means the ledger is unreadable, which is treated as "no proven capacity"
    (no searches) rather than as a free day.
    """
    reason = connectors.youtube_skip_reason()
    if reason:
        return {"videos": [], "channels": [], "queries": [], "skipped": reason,
                "counts": _empty_counts()}

    if families is not None:
        # An explicit plan (a test or a caller that already chose its queries):
        # run it in order, honouring the units the caller allows.
        allowed, remaining = search_budget(used_units, len(families),
                                          daily_units, reserved_units)
        candidates = [dict(f) for f in families][:max(0, allowed)]
        pool: list[dict] = []
    else:
        allowed, remaining = search_budget(used_units, max_queries,
                                          daily_units, reserved_units)
        full = candidate_queries(topic, MAX_CANDIDATE_QUERIES)
        candidates = full[:max(0, allowed)]
        pool = full[allowed:]

    if not candidates:
        return {
            "videos": [], "channels": [], "queries": [], "skipped": None,
            "counts": {**_empty_counts(), "budget": allowed,
                       "remaining_units": remaining,
                       "reason": "no search budget left after the reserve"},
        }

    now = datetime.datetime.now(datetime.timezone.utc)
    terms = topic_terms(topic)
    videos: dict[str, dict] = {}
    yields: dict[str, int] = {}
    per_query_rows: list[dict] = []
    failures: dict[str, str] = {}
    results_total = duplicates = 0
    pending = list(candidates)

    while pending and len(per_query_rows) < allowed:
        if adaptive and len(per_query_rows) and pool:
            pending = allocate(pending + pool, allowed - len(per_query_rows), yields)
            pool = []
        nxt = pending.pop(0)
        strategy = nxt.get("strategy") or "evergreen"
        after = published_after_for(strategy, window_days, published_after, now)
        started = time.monotonic()
        # A rate-limited or failing key answers 200 with no items, so an empty
        # result is not proof of "nothing matched". The connector's own status
        # is the only place the real reason is recorded; read it, but only when
        # this call is the one that wrote it.
        before = (connectors.last_status("youtube") or {}).get("checked_at")
        try:
            rows = connectors.youtube_search(
                nxt["query"], published_after=after, max_results=per_query,
                timeout=timeout, order=nxt.get("order") or STRATEGIES[strategy]["order"])
        except Exception as exc:  # noqa: BLE001 - one family never sinks the run
            failures[nxt["family"]] = f"{type(exc).__name__}: {exc}"[:200]
            # The run's status sink and the cross-run circuit must hear about a
            # provider that is failing, or the next run repeats the same call.
            connectors.note_provider_failure(
                "youtube", failures[nxt["family"]], kind="network")
            per_query_rows.append({
                "family": nxt["family"], "query": nxt["query"],
                "strategy": strategy, "order": nxt.get("order"),
                "window_days": STRATEGIES[strategy]["window_days"],
                "units": SEARCH_UNITS_PER_QUERY, "latency_ms": int(
                    (time.monotonic() - started) * 1000),
                "returned": 0, "unique": 0, "duplicates": 0, "relevant": 0,
                "information_gain": 0, "error": failures[nxt["family"]],
            })
            continue
        latency = int((time.monotonic() - started) * 1000)
        outcome = connectors.last_status("youtube") or {}
        if outcome.get("ok") is False and outcome.get("checked_at") != before:
            kind = outcome.get("kind") or "error"
            detail = outcome.get("detail") or "no answer"
            failures[nxt["family"]] = f"{kind}: {detail}"[:200]
            if kind == "network":
                connectors.note_network_failure("youtube", detail)
        unique = relevant = dups = 0
        for row in rows or []:
            video_id = row.get("external_id")
            if not video_id:
                continue
            results_total += 1
            existing = videos.get(str(video_id))
            if existing:
                duplicates += 1
                dups += 1
                if nxt["family"] not in existing["families"]:
                    existing["families"].append(nxt["family"])
                continue
            hits = matched_terms(row, terms)
            unique += 1
            relevant += 1 if hits else 0
            videos[str(video_id)] = {**row, "video_id": str(video_id),
                                     "families": [nxt["family"]],
                                     "strategy": strategy,
                                     "matched_terms": hits}
        gains = relevant
        yields[strategy] = yields.get(strategy, 0) + gains
        per_query_rows.append({
            "family": nxt["family"], "query": nxt["query"],
            "strategy": strategy, "order": nxt.get("order"),
            "window_days": STRATEGIES[strategy]["window_days"],
            "units": SEARCH_UNITS_PER_QUERY, "latency_ms": latency,
            "returned": len(rows or []), "unique": unique,
            "duplicates": dups,
            "relevant": relevant, "matched_terms": sorted(
                {t for row in (rows or [])
                 for t in matched_terms(row, terms)})[:8],
            "information_gain": gains,
            "error": failures.get(nxt["family"]),
        })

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
    counts = {
        "queries": len(per_query_rows), "results": results_total,
        "duplicates": duplicates, "failures": failures,
        "unique": len(ordered), "relevant": sum(
            1 for v in ordered if v.get("matched_terms")),
        "units": len(per_query_rows) * SEARCH_UNITS_PER_QUERY,
        "budget": allowed, "remaining_units": remaining,
        "strategies": dict(sorted(yields.items())),
        "per_query": per_query_rows,
    }
    return {
        "videos": ordered,
        "channels": channel_landscape(ordered),
        "queries": [f["query"] for f in candidates],
        "skipped": None,
        "counts": counts,
    }


def _empty_counts() -> dict:
    return {"queries": 0, "results": 0, "duplicates": 0, "failures": {},
            "unique": 0, "relevant": 0, "units": 0, "budget": 0,
            "remaining_units": 0, "strategies": {}, "per_query": []}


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
        "strategy": v.get("strategy"),
        "matched_terms": list(v.get("matched_terms") or []),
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
        "format, families, strategy, matched_terms, provider, method, retrieved_at) "
        "SELECT x.topic_id, x.clipdesk_channel_id, x.video_id, x.url, x.title, "
        "x.summary, x.youtube_channel_id, x.channel_title, x.thumbnail_url, "
        "x.published_at, x.duration_seconds, x.view_count, x.like_count, "
        "x.comment_count, x.format, x.families, x.strategy, x.matched_terms, "
        "x.provider, x.method, COALESCE(x.retrieved_at, now()) "
        "FROM jsonb_to_recordset(%s::jsonb) AS x(topic_id uuid, "
        "clipdesk_channel_id uuid, video_id text, url text, title text, "
        "summary text, youtube_channel_id text, channel_title text, "
        "thumbnail_url text, published_at timestamptz, duration_seconds "
        "double precision, view_count bigint, like_count bigint, comment_count "
        "bigint, format text, families text[], strategy text, "
        "matched_terms text[], provider text, method text, "
        "retrieved_at timestamptz) "
        "ON CONFLICT (topic_id, video_id) DO UPDATE SET title = EXCLUDED.title, "
        "summary = EXCLUDED.summary, youtube_channel_id = EXCLUDED.youtube_channel_id, "
        "channel_title = EXCLUDED.channel_title, thumbnail_url = EXCLUDED.thumbnail_url, "
        "published_at = EXCLUDED.published_at, duration_seconds = EXCLUDED.duration_seconds, "
        "view_count = EXCLUDED.view_count, like_count = EXCLUDED.like_count, "
        "comment_count = EXCLUDED.comment_count, format = EXCLUDED.format, "
        "families = EXCLUDED.families, strategy = EXCLUDED.strategy, "
        "matched_terms = EXCLUDED.matched_terms, retrieved_at = EXCLUDED.retrieved_at, "
        "updated_at = now()",
        (json.dumps(rows, default=str),),
    )
    return max(0, cur.rowcount)


# --- the structured research brief (mandate §2) ---------------------------------

_BRIEF_LIMIT = 8


def _repeated_premises(videos: list[dict], terms: set[str]) -> list[dict]:
    """Words that several titles share, with the titles that share them.

    This is an observation about the retrieved set — "these references are
    worded alike" — not a judgement that any of them is good.
    """
    holders: dict[str, set[int]] = {}
    for i, video in enumerate(videos):
        words = {w for w in re.findall(r"[a-z0-9]+", str(video.get("title") or "").lower())
                 if len(w) > 3 and w not in _STOP and w not in terms}
        for word in words:
            holders.setdefault(word, set()).add(i)
    out = [{"term": word, "count": len(idxs),
            "titles": [videos[i]["title"] for i in sorted(idxs)][:4]}
           for word, idxs in holders.items() if len(idxs) >= 2]
    out.sort(key=lambda c: (-c["count"], c["term"]))
    return out[:_BRIEF_LIMIT]


def build_brief(topic: dict, videos: list[dict], counts: dict | None = None,
                evidence: list[dict] | None = None) -> dict:
    """The structured video-intelligence summary for one research direction.

    Every section is derived from the retrieved evidence and says so. Nothing
    here is a quality judgement, a predicted metric or an invented reference;
    the creative engine reads it so it knows what already exists before it
    proposes a premise (mandate §2/§9).
    """
    counts = counts or {}
    terms = topic_terms(topic)
    videos = videos or []
    formats: dict[str, int] = {}
    families: set[str] = set()
    dates = [str(v.get("published_at") or "") for v in videos if v.get("published_at")]
    unenriched = 0
    for video in videos:
        formats[video.get("format") or "unknown"] = formats.get(
            video.get("format") or "unknown", 0) + 1
        families.update(video.get("families") or [])
        if not video.get("duration_seconds") and video.get("view_count") is None:
            unenriched += 1

    per_query = counts.get("per_query") or []
    empty = [row for row in per_query if not row.get("unique")]
    uncovered = sorted({row.get("family") for row in empty if row.get("family")})

    problems = []
    for record in evidence or []:
        authority = record.get("authority") or connectors.authority_class(
            record.get("provider"), record.get("source_url"))
        if connectors.is_audience_problem({**record, "authority": authority}):
            text = " ".join(str(record.get("summary") or record.get("title") or "").split())
            if text:
                problems.append({"problem": text[:200],
                                 "provider": record.get("provider")})

    repeated = _repeated_premises(videos, terms)
    opportunities = [
        {"kind": "crowded", "detail": f"{c['count']} references share the word "
                                      f"'{c['term']}'", "term": c["term"]}
        for c in repeated[:4]
    ] + [
        {"kind": "uncovered", "detail": f"the '{family}' angle returned no "
                                        "reference", "family": family}
        for family in uncovered[:4]
    ]
    limitations = []
    if counts.get("skipped") or counts.get("reason"):
        limitations.append(str(counts.get("skipped") or counts.get("reason")))
    for family, message in sorted((counts.get("failures") or {}).items()):
        limitations.append(f"query family '{family}' failed: {message}")
    if uncovered:
        limitations.append("angles with no reference retrieved: "
                           + ", ".join(uncovered))
    if unenriched:
        limitations.append(f"{unenriched} reference(s) have no public duration or "
                           "statistics (enrichment unavailable)")
    if not problems:
        limitations.append("no audience-problem evidence was retrieved for this "
                           "direction")
    limitations.append("references are public metadata only; no video was "
                       "watched, transcribed or analysed")

    return {
        "video_landscape": {
            "videos": len(videos),
            "channels": len({v.get("channel_id") or v.get("channel_title")
                             for v in videos if (v.get("channel_id")
                                                 or v.get("channel_title"))}),
            "formats": formats,
            "families_covered": sorted(families),
            "published": {"newest": max(dates) if dates else None,
                          "oldest": min(dates) if dates else None},
            "strategies": counts.get("strategies") or {},
        },
        "channel_landscape": channel_landscape(videos),
        "existing_formats": formats,
        "repeated_premises": repeated,
        "underexplored_questions": uncovered,
        "audience_problems": problems[:_BRIEF_LIMIT],
        "creative_opportunities": opportunities,
        "evidence_limitations": limitations,
        "provenance": {
            "provider": "youtube", "method": "search.list+videos.list",
            "queries": counts.get("queries"), "units": counts.get("units"),
            "retrieved_at": datetime.datetime.now(
                datetime.timezone.utc).isoformat(timespec="seconds"),
        },
    }


def store_brief(cur, topic_id: str, brief: dict, counts: dict | None = None,
                channel_id: str | None = None) -> None:
    """Upsert one topic's research brief. Re-reading a topic replaces it."""
    cur.execute(
        "INSERT INTO research_briefs (topic_id, clipdesk_channel_id, payload, "
        "counts) VALUES (%s, %s, %s, %s) "
        "ON CONFLICT (topic_id) DO UPDATE SET payload = EXCLUDED.payload, "
        "counts = EXCLUDED.counts, clipdesk_channel_id = EXCLUDED.clipdesk_channel_id, "
        "updated_at = now()",
        (str(topic_id), str(channel_id) if channel_id else None,
         json.dumps(brief, default=str), json.dumps(counts or {}, default=str)),
    )


def load_videos(cur, topic_id: str, limit: int = 40) -> list[dict]:
    """Stored videos for a topic, newest first.

    Reuse: a keyless run (or one whose quota is spent) still gets a video lane
    and a brief from what the last run really discovered, instead of an empty
    lane. These rows are already persisted, so nothing is fetched.
    """
    if not topic_id:
        return []
    cur.execute(
        "SELECT video_id, url, title, summary, youtube_channel_id, channel_title, "
        "thumbnail_url, published_at, duration_seconds, view_count, like_count, "
        "comment_count, format, families, strategy, matched_terms, provider, "
        "method, retrieved_at "
        "FROM discovered_videos WHERE topic_id = %s "
        "ORDER BY retrieved_at DESC NULLS LAST, published_at DESC NULLS LAST "
        "LIMIT %s",
        (str(topic_id), int(limit)),
    )
    cols = ("video_id", "url", "title", "summary", "channel_id", "channel_title",
            "thumbnail", "published_at", "duration_seconds", "view_count",
            "like_count", "comment_count", "format", "families", "strategy",
            "matched_terms", "provider", "method", "retrieved_at")
    out = []
    for row in cur.fetchall():
        item = dict(zip(cols, row))
        if item.get("video_id"):
            out.append(item)
    return out


def load_brief(cur, topic_id: str) -> dict | None:
    """The stored brief for a topic: ``{brief, counts, updated_at}`` or None."""
    cur.execute(
        "SELECT payload, counts, updated_at::text FROM research_briefs "
        "WHERE topic_id = %s", (str(topic_id),))
    row = cur.fetchone()
    if not row:
        return None
    return {"brief": row[0], "counts": row[1] or {}, "updated_at": row[2]}
