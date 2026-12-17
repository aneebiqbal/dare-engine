"""Channel context: a bounded audit that writes one versioned document of what
is actually known about a channel, with the source of every field.

The audit reads, in this order and within a hard budget:

1. the channel's saved persona and strategy (the creator's interview answers);
2. the public YouTube channel and its latest uploads, when a public channel is
   attached (Data API, three quota units; a 403/429 quota refusal is recorded
   as such and nothing is guessed in its place);
3. the channel's own research: interests, ideas, rejections and runs;
4. at most ONE model call, which may only propose gaps, things to avoid and
   topic suggestions from the facts above. Its output is labelled
   ``model_inference`` and filtered for invented analytics or demographics.

Every field in the document carries ``provenance`` (one of ``PROVENANCES``).
A fact that is not available is listed under ``unavailable`` with the reason,
never filled in: there is no retention, click-through, watch time or revenue
here, because the public API does not expose them.

The document is stored with the existing append-only version mechanism
(``creators._save_version`` kind ``context``). Creator edits are a new version;
fields the creator edited are carried forward by later audits.

The audit is a durable job on the research queue (kind ``channel_audit.v2``),
not a thread in the API process: its checkpoint (facts, then the model answer)
lives in ``creator_channels.context_audit``, so a retry, a reaped lease or an
API restart resumes at the first missing stage. It is idempotent per channel
per day for automatic triggers and cancellable at any stage.

The context also accumulates ``channel_memory`` (migration 0070): research
findings, rejected ideas with reasons, the creator's approvals and feedback,
and production outcomes, each dated and sourced. ``memory_slice`` returns only
the slice a task needs, so prompts stay small.
"""
from __future__ import annotations

import datetime
import json
import re
import statistics
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid

from fastapi import HTTPException

from . import db

PROVENANCES = ("creator_answer", "youtube_public", "research", "model_inference")
SCHEMA_VERSION = 1

NON_MODEL_BUDGET_SECONDS = 90.0   # everything except the single model call
MODEL_BUDGET_SECONDS = 120.0      # the one model call, hard stop
HTTP_TIMEOUT_SECONDS = 10.0
UPLOADS_SAMPLE = 15
SHORT_FORM_MAX_SECONDS = 180      # YouTube Shorts may run up to three minutes
STALE_RUNNING_SECONDS = 300
MIN_VIDEOS_FOR_PERFORMANCE = 3
MIN_AGE_DAYS_FOR_PERFORMANCE = 2
YOUTUBE_API = "https://www.googleapis.com/youtube/v3/"

# Persona provenance (onboarding vocabulary) -> context provenance.
_PERSONA_PROVENANCE = {
    None: "creator_answer",          # a plain value saved by the creator
    "USER_SELECTED": "creator_answer",
    "USER_SUPPLIED": "creator_answer",
    "AI_SUGGESTED": "model_inference",
    "UNVERIFIED_HYPOTHESIS": "model_inference",
    "PUBLIC_CHANNEL_OBSERVED": "youtube_public",
    "RESEARCH_SUPPORTED": "research",
}

# context field -> (label, persona keys it is read from, in priority order)
PERSONA_FIELDS: dict[str, tuple[str, tuple[str, ...]]] = {
    "niche": ("Niche", ("niche",)),
    "audience": ("Audience", ("audience",)),
    "audience_level": ("Audience level", ("audience_knowledge_level", "audience_level")),
    "languages": ("Language", ("language",)),
    "region": ("Region", ("region",)),
    "formats": ("Formats", ("formats", "format")),
    "production": ("Production capability", ("production_capabilities",)),
    "equipment": ("Equipment", ("equipment",)),
    "weekly_time": ("Weekly time", ("recording_constraints", "time_availability")),
    "publishing_cadence": ("Planned cadence", ("publishing_cadence",)),
    "preferred_duration": ("Video length", ("preferred_duration",)),
    "tone": ("Tone", ("tone",)),
    "humor": ("Humor", ("humor", "humour", "humor_style")),
    "storytelling_style": ("Storytelling style", ("storytelling_style", "narrative_style")),
    "technical_depth": ("Technical depth", ("technical_depth", "depth")),
    "energy": ("Energy", ("energy", "energy_level")),
    "opening_style": ("Opening style", ("opening_style",)),
    "preferred_mechanisms": (
        "Preferred creative mechanisms",
        ("preferred_mechanisms", "creative_mechanisms"),
    ),
    "rejected_mechanisms": (
        "Rejected creative mechanisms",
        ("rejected_mechanisms", "avoid_mechanisms"),
    ),
    "liked_scripts": ("Example scripts you like", ("liked_scripts", "example_scripts")),
    "goals": ("Goals", ("goals",)),
    "expertise": ("Experience", ("expertise",)),
    "expertise_areas": ("First-hand knowledge", ("expertise_areas",)),
    "differentiation": ("Differentiation", ("differentiation", "point_of_view")),
    "avoid": ("Avoid", ("avoid_subjects", "exclusions", "avoid_topics")),
    "monetisation": ("Monetisation", ("monetisation",)),
    "language_strategy": ("Language strategy", ("language_strategy",)),
}
STRATEGY_FIELDS = {
    "pillars": ("Content pillars", "pillars"),
    "positioning": ("Positioning", "positioning"),
    "supporting_niches": ("Supporting niches", "supporting_niches"),
}
MODEL_FIELDS = {
    "positioning_summary": "Positioning summary",
    "gaps": "Gaps to fill",
    "avoid_suggestions": "Suggested things to avoid",
}
# The creator may edit these. Observed YouTube facts and research history are
# records, not opinions, so they are not editable.
EDITABLE = set(PERSONA_FIELDS) | set(STRATEGY_FIELDS) | set(MODEL_FIELDS)
# Persona fields that, when empty, the interview should still ask about.
INTERVIEW_FIELDS = (
    "audience", "audience_level", "formats", "weekly_time",
    "publishing_cadence", "preferred_duration", "tone", "humor",
    "storytelling_style", "technical_depth", "energy", "opening_style",
    "expertise", "differentiation", "avoid", "equipment", "languages", "goals",
)

# Things the public Data API cannot know; a model may not claim them either.
_ANALYTICS = re.compile(
    r"retention|click[- ]?through|\bctr\b|watch[- ]?time|impressions?|"
    r"average view duration|\bavd\b|\brpm\b|\bcpm\b|revenue|earnings|"
    r"returning viewers|unique viewers|subscriber growth rate|\b\d+(?:\.\d+)?\s?%", re.I)


# --- small helpers ----------------------------------------------------------

def _now() -> datetime.datetime:
    return datetime.datetime.now(datetime.timezone.utc)


def _iso(value) -> str | None:
    return value.isoformat() if hasattr(value, "isoformat") else value


def _parse_time(value) -> datetime.datetime | None:
    if isinstance(value, datetime.datetime):
        return value if value.tzinfo else value.replace(tzinfo=datetime.timezone.utc)
    if not isinstance(value, str) or not value:
        return None
    try:
        parsed = datetime.datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=datetime.timezone.utc)


_DURATION = re.compile(r"P(?:(\d+)D)?(?:T(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?)?$")


def parse_duration(value) -> int | None:
    """ISO 8601 video duration (PT1H2M3S) -> seconds; None when unreadable."""
    match = _DURATION.match(str(value or ""))
    if not match or not any(match.groups()):
        return None
    days, hours, minutes, seconds = (int(x or 0) for x in match.groups())
    return days * 86400 + hours * 3600 + minutes * 60 + seconds


def _plain(value):
    if isinstance(value, dict) and "value" in value and set(value) <= {"value", "provenance"}:
        return _plain(value["value"])
    return value


def _clean(value, limit: int = 400):
    """A field value as text or a list of texts; None when empty."""
    value = _plain(value)
    if isinstance(value, (list, tuple)):
        out = []
        for item in value:
            item = _plain(item)
            if isinstance(item, (dict, list)) or item in (None, ""):
                continue
            text = " ".join(str(item).split())[:limit]
            if text and text not in out:
                out.append(text)
        return out[:12] or None
    if isinstance(value, dict) or value in (None, ""):
        return None
    if isinstance(value, bool):
        return None
    text = " ".join(str(value).split())[:limit]
    return text or None


def _text(value) -> str:
    if isinstance(value, list):
        return "; ".join(str(v) for v in value)
    return str(value or "")


def field(label: str, value, provenance: str, *, source: str, detail: str | None = None,
          items: list | None = None, editable: bool | None = None) -> dict:
    """One document field. Every field carries a provenance from PROVENANCES."""
    if provenance not in PROVENANCES:
        raise ValueError(f"unknown provenance {provenance!r}")
    out = {"label": label, "value": value, "provenance": provenance, "source": source}
    if detail:
        out["detail"] = detail
    if items:
        out["items"] = items
    out["editable"] = bool(editable)
    return out


# --- 1. the creator's own answers --------------------------------------------

def persona_fields(persona: dict | None, strategy: dict | None) -> tuple[dict, list[str]]:
    """Context fields from the saved persona and strategy, and the persona
    fields that are still empty (what the interview should ask next)."""
    persona = persona if isinstance(persona, dict) else {}
    strategy = strategy if isinstance(strategy, dict) else {}
    out: dict[str, dict] = {}
    for key, (label, sources) in PERSONA_FIELDS.items():
        for source in sources:
            raw = persona.get(source)
            value = _clean(raw)
            if value is None:
                continue
            provenance = raw.get("provenance") if isinstance(raw, dict) and "value" in raw else None
            mapped = _PERSONA_PROVENANCE.get(provenance, "model_inference")
            out[key] = field(label, value, mapped, source=f"persona.{source}",
                             editable=True)
            break
    scenario_ai = strategy.get("scenario_source") == "ai"
    for key, (label, source) in STRATEGY_FIELDS.items():
        value = _clean(strategy.get(source))
        if value is None or key in out:
            continue
        out[key] = field(label, value, "model_inference" if scenario_ai else "creator_answer",
                         source=f"strategy.{source}",
                         detail="from an AI-drafted direction the creator chose" if scenario_ai
                         else "from the direction the creator chose",
                         editable=True)
    cadence = strategy.get("cadence") if isinstance(strategy.get("cadence"), dict) else {}
    if "weekly_time" not in out and _clean(cadence.get("weekly_time")):
        out["weekly_time"] = field("Weekly time", _clean(cadence["weekly_time"]),
                                   "creator_answer", source="strategy.cadence", editable=True)
    if "publishing_cadence" not in out and _clean(cadence.get("publishing")):
        out["publishing_cadence"] = field("Planned cadence", _clean(cadence["publishing"]),
                                          "creator_answer", source="strategy.cadence",
                                          editable=True)
    unknown = [k for k in INTERVIEW_FIELDS if k not in out]
    return out, unknown


# --- 2. public YouTube data ---------------------------------------------------

class YouTubeError(Exception):
    def __init__(self, status: str, detail: str):
        super().__init__(detail)
        self.status = status
        self.detail = detail


def _http_json(url: str, timeout: float) -> dict:
    req = urllib.request.Request(url, headers={"User-Agent": "clipdesk-channel-context/1.0"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.load(resp)


def _youtube_reason(exc: urllib.error.HTTPError) -> str:
    try:
        body = json.loads(exc.read()[:4000].decode("utf-8", "replace"))
        errors = (body.get("error") or {}).get("errors") or []
        return str((errors[0] if errors else {}).get("reason") or "")
    except Exception:  # noqa: BLE001 - an unreadable body has no reason
        return ""


_QUOTA_REASONS = {"quotaExceeded", "dailyLimitExceeded", "rateLimitExceeded",
                  "userRateLimitExceeded"}


def youtube_get(endpoint: str, params: dict, key: str, timeout: float, http=None) -> dict:
    """One Data API GET. Raises YouTubeError with an honest status; the key is
    never part of a message."""
    http = http or _http_json
    url = YOUTUBE_API + endpoint + "?" + urllib.parse.urlencode({**params, "key": key})
    try:
        return http(url, timeout)
    except urllib.error.HTTPError as exc:
        reason = _youtube_reason(exc)
        if exc.code == 429 or (exc.code == 403 and (reason in _QUOTA_REASONS or not reason)):
            raise YouTubeError(
                "quota_exhausted",
                f"YouTube refused the request (HTTP {exc.code}"
                f"{': ' + reason if reason else ''}); the Data API quota is used up "
                "for today and resets at midnight Pacific time") from None
        raise YouTubeError("refused", f"YouTube refused the request (HTTP {exc.code}"
                           f"{': ' + reason if reason else ''})") from None
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise YouTubeError("unreachable",
                           f"YouTube could not be reached ({type(exc).__name__})") from None
    except ValueError:
        raise YouTubeError("unreachable", "YouTube returned an unreadable response") from None


def fetch_youtube(resolved_id: str, key: str, deadline: float, http=None,
                  on_units=None) -> dict:
    """The public channel and its latest uploads. Raises YouTubeError.

    Three requests, one quota unit each. ``deadline`` is a monotonic time; a
    step that would start after it is not run.
    """
    def timeout() -> float:
        left = deadline - time.monotonic()
        if left <= 0.5:
            raise YouTubeError("skipped", "the audit's time budget ran out before YouTube answered")
        return min(HTTP_TIMEOUT_SECONDS, left)

    def spent(units: int) -> None:
        if on_units:
            on_units(units)

    data = youtube_get("channels", {"part": "snippet,statistics,contentDetails",
                                    "id": resolved_id}, key, timeout(), http)
    spent(1)
    items = data.get("items") or []
    if not items:
        raise YouTubeError("not_found", "YouTube no longer returns this channel")
    channel = items[0]
    uploads = ((channel.get("contentDetails") or {}).get("relatedPlaylists") or {}).get("uploads")
    videos: list[dict] = []
    if uploads:
        listing = youtube_get("playlistItems", {"part": "contentDetails", "playlistId": uploads,
                                                "maxResults": str(UPLOADS_SAMPLE)},
                              key, timeout(), http)
        spent(1)
        ids = [((i.get("contentDetails") or {}).get("videoId")) for i in listing.get("items") or []]
        ids = [i for i in ids if i]
        if ids:
            detail = youtube_get("videos", {"part": "snippet,statistics,contentDetails",
                                            "id": ",".join(ids)}, key, timeout(), http)
            spent(1)
            for item in detail.get("items") or []:
                snippet = item.get("snippet") or {}
                stats = item.get("statistics") or {}
                views = stats.get("viewCount")
                videos.append({
                    "id": item.get("id"),
                    "title": snippet.get("title") or "",
                    "published_at": snippet.get("publishedAt"),
                    "duration_seconds": parse_duration((item.get("contentDetails") or {})
                                                       .get("duration")),
                    # A hidden count stays None: it is unknown, not zero.
                    "views": int(views) if str(views or "").isdigit() else None,
                    "url": f"https://www.youtube.com/watch?v={item.get('id')}",
                })
    return {"channel": channel, "videos": videos}


def analyze_uploads(videos: list[dict], now: datetime.datetime | None = None) -> dict:
    """Cadence, length mix and relative performance from public upload data.

    Performance is only computed from real public view counts (at least
    ``MIN_VIDEOS_FOR_PERFORMANCE`` videos older than two days); otherwise the
    key is absent. Nothing here is analytics: no retention or click-through.
    """
    now = now or _now()
    dated = []
    for video in videos or []:
        published = _parse_time(video.get("published_at"))
        if published:
            dated.append((published, video))
    dated.sort(key=lambda pair: pair[0], reverse=True)
    out: dict = {"sampled": len(dated)}
    if not dated:
        return out
    latest = dated[0][0]
    cadence = {"latest_upload": latest.isoformat(),
               "days_since_latest": max(0, (now - latest).days),
               "uploads_last_90_days": sum(1 for p, _ in dated if (now - p).days <= 90)}
    if len(dated) >= 2:
        gaps = [(dated[i][0] - dated[i + 1][0]).total_seconds() / 86400
                for i in range(len(dated) - 1)]
        cadence["median_days_between"] = round(statistics.median(gaps), 1)
    out["cadence"] = cadence
    durations = [v["duration_seconds"] for _, v in dated if isinstance(v.get("duration_seconds"), int)]
    if durations:
        short = sum(1 for d in durations if d <= SHORT_FORM_MAX_SECONDS)
        out["formats"] = {"sampled": len(durations), "short_form": short,
                          "long_form": len(durations) - short,
                          "median_minutes": round(statistics.median(durations) / 60, 1)}
    rated = []
    for published, video in dated:
        age = (now - published).total_seconds() / 86400
        if isinstance(video.get("views"), int) and age >= MIN_AGE_DAYS_FOR_PERFORMANCE:
            rated.append({**video, "age_days": round(age, 1),
                          "views_per_day": round(video["views"] / age, 1)})
    if len(rated) >= MIN_VIDEOS_FOR_PERFORMANCE:
        median_rate = statistics.median(r["views_per_day"] for r in rated)
        ranked = sorted(rated, key=lambda r: r["views_per_day"], reverse=True)
        top = []
        for r in ranked[:3]:
            relative = round(r["views_per_day"] / median_rate, 1) if median_rate else None
            top.append({"title": r["title"], "url": r.get("url"), "views": r["views"],
                        "published_at": r.get("published_at"),
                        "views_per_day": r["views_per_day"], "relative_to_median": relative,
                        "duration_seconds": r.get("duration_seconds")})
        out["performance"] = {"sampled": len(rated), "median_views_per_day": round(median_rate, 1),
                              "top": top}
    # Compliance: Shorts and long-form are never ranked together, and a
    # one-day-old upload is never compared with a five-year-old one. This is
    # additive; the aggregate above stays for older clients.
    from . import outliers

    out["performance_by_format"] = outliers.analyse(
        [video for _, video in dated], now=now)
    return out


def youtube_fields(channel_item: dict | None, videos: list[dict],
                   now: datetime.datetime | None = None) -> tuple[dict, list[dict]]:
    """Fields observed on the public channel, and what could not be observed."""
    fields: dict[str, dict] = {}
    unavailable: list[dict] = []
    if channel_item:
        snippet = channel_item.get("snippet") or {}
        stats = channel_item.get("statistics") or {}
        facts = []
        if snippet.get("title"):
            facts.append(f"Name: {snippet['title']}")
        if snippet.get("customUrl"):
            facts.append(f"Handle: {snippet['customUrl']}")
        if stats.get("hiddenSubscriberCount"):
            unavailable.append({"field": "subscribers",
                                "reason": "the channel hides its subscriber count"})
        elif str(stats.get("subscriberCount") or "").isdigit():
            facts.append(f"Subscribers: {int(stats['subscriberCount']):,}")
        if str(stats.get("videoCount") or "").isdigit():
            facts.append(f"Public videos: {int(stats['videoCount']):,}")
        if snippet.get("country"):
            facts.append(f"Country: {snippet['country']}")
        if snippet.get("defaultLanguage"):
            facts.append(f"Default language: {snippet['defaultLanguage']}")
        if snippet.get("publishedAt"):
            facts.append(f"Created: {str(snippet['publishedAt'])[:10]}")
        if facts:
            fields["public_profile"] = field("Public channel", facts, "youtube_public",
                                             source="YouTube Data API channels.list")
        description = _clean(snippet.get("description"), 500)
        if description:
            fields["public_description"] = field("Channel description", description,
                                                 "youtube_public",
                                                 source="YouTube Data API channels.list")
    if not videos:
        if channel_item:
            unavailable.append({"field": "uploads", "reason": "the channel has no public uploads"})
        return fields, unavailable
    stats = analyze_uploads(videos, now)
    recent = []
    for video in videos[:10]:
        line = video.get("title") or "(untitled)"
        bits = [str(video.get("published_at") or "")[:10]]
        if isinstance(video.get("views"), int):
            bits.append(f"{video['views']:,} views")
        recent.append(f"{line} ({', '.join(b for b in bits if b)})")
    fields["recent_uploads"] = field(
        "Latest uploads", recent, "youtube_public",
        source="YouTube Data API playlistItems.list + videos.list",
        items=[{k: v.get(k) for k in ("title", "url", "published_at", "views", "duration_seconds")}
               for v in videos[:10]])
    cadence = stats.get("cadence") or {}
    if cadence:
        text = f"{cadence['uploads_last_90_days']} uploads in the last 90 days"
        if cadence.get("median_days_between") is not None:
            text += (f"; typically {cadence['median_days_between']} days apart "
                     f"(median of the last {stats['sampled']} uploads)")
        text += f"; latest {cadence['days_since_latest']} days ago"
        fields["observed_cadence"] = field("Observed cadence", text, "youtube_public",
                                           source="upload dates from the YouTube Data API")
    formats = stats.get("formats")
    if formats:
        fields["observed_formats"] = field(
            "Observed formats",
            f"{formats['short_form']} of {formats['sampled']} recent uploads are 3 minutes or "
            f"shorter; median length {formats['median_minutes']} minutes",
            "youtube_public", source="video durations from the YouTube Data API")
    performance = stats.get("performance")
    if performance:
        lines = []
        for top in performance["top"]:
            rel = (f"{top['relative_to_median']}x the channel's median views per day"
                   if top.get("relative_to_median") else "views per day not comparable")
            lines.append(f"{top['title']} ({rel}; {top['views']:,} public views)")
        fields["what_performs"] = field(
            "What performs (public views)", lines, "youtube_public",
            source="public view counts / days since upload",
            detail=(f"Compared across {performance['sampled']} recent uploads. Public view "
                    "counts only: retention, click-through and watch time are not available "
                    "without the creator's own YouTube Analytics."),
            items=performance["top"])
    else:
        unavailable.append({"field": "what_performs",
                            "reason": f"fewer than {MIN_VIDEOS_FOR_PERFORMANCE} recent uploads "
                                      "with public view counts older than two days"})
    return fields, unavailable


# --- 3. the channel's own research -----------------------------------------

def research_facts(channel_id: str) -> dict:
    """Interests, ideas, rejections and runs of this channel. DB only."""
    facts: dict = {"interests": [], "ideas": {}, "covered": [], "rejections": {}, "runs": {}}
    rows = db.read(
        "SELECT label, status, source, last_researched_at FROM channel_interests "
        "WHERE channel_id = %s ORDER BY priority DESC, created_at LIMIT 40", (channel_id,))
    facts["interests"] = [{"label": r[0], "status": r[1], "source": r[2],
                           "researched": r[3] is not None} for r in rows]
    rows = db.read(
        "SELECT status, coalesce(production_status, 'idea'), count(*) FROM video_ideas "
        "WHERE channel_id = %s GROUP BY 1, 2", (channel_id,))
    for status, production, count in rows:
        facts["ideas"][status] = facts["ideas"].get(status, 0) + int(count)
        if production and production != "idea":
            facts["ideas"]["in_production"] = facts["ideas"].get("in_production", 0) + int(count)
    rows = db.read(
        "SELECT title FROM video_ideas WHERE channel_id = %s AND status <> 'rejected' "
        "ORDER BY updated_at DESC LIMIT 8", (channel_id,))
    facts["covered"] = [r[0] for r in rows if r[0]]
    rows = db.read(
        "SELECT coalesce(rejection_reason, 'no reason given'), count(*) FROM video_ideas "
        "WHERE channel_id = %s AND status = 'rejected' GROUP BY 1 ORDER BY 2 DESC LIMIT 8",
        (channel_id,))
    facts["rejections"] = {r[0]: int(r[1]) for r in rows}
    rows = db.read(
        "SELECT count(*), count(*) FILTER (WHERE status IN ('completed', 'done', 'budget_exhausted', "
        "'partially_completed')), max(finished_at) FROM research_runs WHERE channel_id = %s",
        (channel_id,))
    if rows:
        total, finished, last = rows[0]
        facts["runs"] = {"total": int(total or 0), "finished": int(finished or 0),
                         "last_finished_at": _iso(last)}
    return facts


def research_fields(facts: dict) -> dict:
    out: dict[str, dict] = {}
    interests = facts.get("interests") or []
    active = [i["label"] for i in interests if i.get("status") == "active"]
    if active:
        out["active_topics"] = field("Research topics", active[:12], "creator_answer",
                                     source="channel interests the creator keeps")
    never = [i["label"] for i in interests if i.get("status") == "active" and not i.get("researched")]
    if never:
        out["unresearched_topics"] = field("Topics not researched yet", never[:12], "research",
                                           source="channel interests with no research run")
    ideas = facts.get("ideas") or {}
    if ideas:
        total = sum(v for k, v in ideas.items() if k != "in_production")
        parts = [f"{v} {k.replace('_', ' ')}" for k, v in sorted(ideas.items()) if v]
        out["idea_pipeline"] = field("Idea pipeline", f"{total} ideas: " + ", ".join(parts),
                                     "research", source="video ideas of this channel")
    if facts.get("covered"):
        out["covered_titles"] = field("Already covered (do not repeat)", facts["covered"],
                                      "research", source="latest non-rejected ideas")
    rejections = facts.get("rejections") or {}
    if rejections:
        out["rejection_reasons"] = field(
            "Why ideas were rejected",
            [f"{reason.replace('_', ' ')} x{count}" for reason, count in rejections.items()],
            "creator_answer", source="the creator's rejection reasons")
    runs = facts.get("runs") or {}
    if runs.get("total"):
        text = f"{runs['total']} research runs, {runs['finished']} finished"
        if runs.get("last_finished_at"):
            text += f"; last finished {str(runs['last_finished_at'])[:10]}"
        out["research_history"] = field("Research history", text, "research",
                                        source="research runs of this channel")
    return out


# --- 4. the single model call ---------------------------------------------------

MODEL_SYSTEM = (
    "You audit a YouTube channel plan. Use ONLY the facts given; each fact has a "
    "key. You have no analytics: never mention retention, click-through, watch "
    "time, impressions, revenue, percentages or audience demographics, and never "
    "claim demand or growth. Propose gaps in the plan, things this creator should "
    "avoid, and topics worth researching next, each tied to the fact keys it is "
    "based on. Reply with exactly one JSON object and nothing else."
)
_ITEM = {"type": "object", "required": ["text"],
         "properties": {"text": {"type": "string", "minLength": 4, "maxLength": 240},
                        "based_on": {"type": "array", "items": {"type": "string"}, "maxItems": 6}}}
MODEL_SCHEMA = {
    "type": "object",
    "properties": {
        "positioning_summary": {"type": "string", "maxLength": 320},
        "gaps": {"type": "array", "maxItems": 5, "items": _ITEM},
        "avoid": {"type": "array", "maxItems": 5, "items": _ITEM},
        "topics": {"type": "array", "maxItems": 5, "items": {
            "type": "object", "required": ["label"],
            "properties": {"label": {"type": "string", "minLength": 3, "maxLength": 120},
                           "question": {"type": "string", "maxLength": 240},
                           "based_on": {"type": "array", "items": {"type": "string"},
                                        "maxItems": 6}}}},
    },
}
MODEL_SHAPE = ('{"positioning_summary":"...","gaps":[{"text":"...","based_on":["niche"]}],'
               '"avoid":[{"text":"...","based_on":["rejection_reasons"]}],'
               '"topics":[{"label":"...","question":"...?","based_on":["pillars"]}]}')


def model_prompt(fields: dict, unavailable: list[dict]) -> str:
    facts = {k: {"value": f["value"], "provenance": f["provenance"]} for k, f in fields.items()}
    return (
        "Facts about the channel (key -> value, provenance):\n"
        + json.dumps(facts, ensure_ascii=False)[:9000]
        + "\nNot available (do not guess these): "
        + json.dumps([u["field"] for u in unavailable], ensure_ascii=False)
        + "\n\nTask: up to 4 `gaps`, up to 4 `avoid`, up to 5 research `topics` and a "
          "one-sentence `positioning_summary`. Every item lists the fact keys it is "
          "`based_on`. Keep each string under 200 characters.\nJSON shape: " + MODEL_SHAPE
    )


def _unsafe(text: str) -> bool:
    from . import onboarding

    return bool(_ANALYTICS.search(text) or onboarding._BANNED.search(text)
                or onboarding._DEMOGRAPHIC.search(text))


def shape_model_output(raw, fact_keys) -> dict:
    """Validated model proposals; anything claiming analytics, demand or
    demographics is dropped, unknown fact keys are removed."""
    if not isinstance(raw, dict):
        return {}
    keys = set(fact_keys)

    def items(name: str, text_key: str = "text", limit: int = 5) -> list[dict]:
        out, seen = [], set()
        for item in raw.get(name) or []:
            if isinstance(item, str):
                item = {text_key: item}
            if not isinstance(item, dict):
                continue
            text = " ".join(str(item.get(text_key) or "").split())[:240]
            if len(text) < 3 or text.lower() in seen or _unsafe(text):
                continue
            question = " ".join(str(item.get("question") or "").split())[:240]
            if question and _unsafe(question):
                question = ""
            seen.add(text.lower())
            based = [k for k in (item.get("based_on") or []) if isinstance(k, str) and k in keys]
            entry = {text_key: text, "based_on": based}
            if text_key == "label":
                entry["question"] = question or None
            out.append(entry)
            if len(out) >= limit:
                break
        return out

    summary = " ".join(str(raw.get("positioning_summary") or "").split())[:320]
    return {
        "positioning_summary": summary if summary and not _unsafe(summary) else None,
        "gaps": items("gaps"),
        "avoid": items("avoid"),
        "topics": items("topics", "label"),
    }


def model_insights(user: dict, fields: dict, unavailable: list[dict],
                   budget: float = MODEL_BUDGET_SECONDS, *, durable: bool = False,
                   on_wait=None, request: dict | None = None) -> dict:
    """At most one model call with a hard deadline. Never raises.

    Returns {"status", "detail", "model", "output"}; ``output`` is shaped.
    ``durable`` (the queued audit): a device that has not answered within the
    budget yields ``status = "pending"`` instead of a failure, so the job can
    park and re-attach to the SAME inference job (it is keyed on the prompt).
    ``on_wait`` is called on every poll of a remote call.
    ``request`` (a strategy refresh, channel_profile.model_request) replaces the
    prompt with a compact summary plus what changed; the answer may then also
    carry ``strategy`` extras, filtered the same way.
    """
    from . import execution, onboarding

    if not execution.can_infer():
        return {"status": "not_configured", "detail": "no model is configured", "output": {}}
    if execution.is_remote():
        state = onboarding.device_state(user["id"])
        if state != "ready":
            reason = {"no_device": "no computer is paired to run the model",
                      "device_offline": "your paired computer is offline"}.get(
                state, "the local model could not be reached")
            return {"status": state, "detail": reason, "output": {}}
    holder: dict = {}

    def call() -> None:
        from . import ai

        try:
            ai.set_research_deadline(time.time() + budget)
            if on_wait is not None:
                ai.set_wait_callback(on_wait)
            if request:
                system, prompt, schema = request["system"], request["prompt"], request["schema"]
            else:
                system, prompt, schema = MODEL_SYSTEM, model_prompt(fields, unavailable), MODEL_SCHEMA
            holder["result"] = ai.run_ai(
                user, "channels", "channel_context", system, prompt, schema, durable=durable)
        except Exception as exc:  # noqa: BLE001 - reported, never silent
            if durable and type(exc).__name__ in ("RemotePending", "RunBudgetSpent"):
                holder["pending"] = True
            else:
                holder["error"] = f"{type(exc).__name__}: {str(exc)[:200]}"

    worker = threading.Thread(target=call, name="channel-context-model", daemon=True)
    worker.start()
    worker.join(budget + 2)
    if worker.is_alive():
        return {"status": "timed_out",
                "detail": f"the model did not answer within {int(budget)} seconds",
                "output": {}}
    if holder.get("pending"):
        return {"status": "pending", "output": {},
                "detail": "your computer has not answered the model call yet"}
    if holder.get("error"):
        return {"status": "failed", "detail": holder["error"], "output": {}}
    result, fallback = holder.get("result") or (None, True)
    if fallback or not isinstance(result, dict):
        return {"status": "failed", "detail": "the model call failed or returned nothing usable",
                "output": {}}
    keys = request["keys"] if request else fields.keys()
    shaped = shape_model_output(result, keys)
    if request:
        from . import channel_profile

        shaped["strategy"] = channel_profile.shape_model_extras(result, keys)
    extras = shaped.get("strategy") or {}
    if not (shaped.get("gaps") or shaped.get("avoid") or shaped.get("topics")
            or shaped.get("positioning_summary") or extras.get("creative_approach")
            or extras.get("audience_segments")):
        return {"status": "failed", "detail": "the model's proposals were all filtered out "
                "(unsupported claims or empty)", "output": {}}
    return {"status": "ok", "detail": None, "output": shaped}


def model_fields(output: dict) -> tuple[dict, list[dict]]:
    out: dict[str, dict] = {}
    if output.get("positioning_summary"):
        out["positioning_summary"] = field(MODEL_FIELDS["positioning_summary"],
                                           output["positioning_summary"], "model_inference",
                                           source="one model call over the facts above",
                                           editable=True)
    for key, name in (("gaps", "gaps"), ("avoid_suggestions", "avoid")):
        entries = output.get(name) or []
        if entries:
            out[key] = field(MODEL_FIELDS[key], [e["text"] for e in entries], "model_inference",
                             source="one model call over the facts above",
                             items=entries, editable=True)
    topics = [{"label": t["label"], "question": t.get("question"), "provenance": "model_inference",
               "why": ("based on " + ", ".join(t["based_on"])) if t.get("based_on") else None}
              for t in output.get("topics") or []]
    return out, topics


# --- the document ---------------------------------------------------------------

def suggested_topics(fields: dict, mined: list[dict], model_topics: list[dict],
                     existing_labels) -> list[dict]:
    """Next research topics: pillars not yet researched, topics mined from the
    channel's own research, then the model's. Never one the channel has."""
    taken = {str(x).strip().lower() for x in existing_labels or []}
    out: list[dict] = []

    def add(label, question, provenance, why):
        label = " ".join(str(label or "").split())[:120]
        if len(label) < 3 or label.lower() in taken:
            return
        taken.add(label.lower())
        out.append({"label": label, "question": question, "provenance": provenance, "why": why})

    pillars = fields.get("pillars")
    if pillars:
        for label in pillars["value"] if isinstance(pillars["value"], list) else [pillars["value"]]:
            add(label, None, pillars["provenance"], "a content pillar of the chosen direction")
    for item in mined or []:
        add(item.get("label"), item.get("question"), "research",
            "mined from this channel's own research evidence")
    for item in model_topics or []:
        add(item.get("label"), item.get("question"), "model_inference", item.get("why"))
    return out[:10]


def build_document(*, persona: dict | None, strategy: dict | None,
                   youtube: dict, research: dict | None, model: dict,
                   previous: dict | None = None, mined: list[dict] | None = None,
                   trigger: str = "manual", now: datetime.datetime | None = None,
                   timing: dict | None = None, memory: dict | None = None) -> dict:
    """Assemble the context document. Pure: every input is already fetched.

    ``youtube`` = {"status", "detail", "channel": item|None, "videos": [...]}.
    ``model`` = {"status", "detail", "output": shaped}.
    """
    now = now or _now()
    fields, unknown = persona_fields(persona, strategy)
    unavailable: list[dict] = []
    yt_fields, yt_missing = youtube_fields(youtube.get("channel"), youtube.get("videos") or [], now)
    if youtube.get("status") == "ok":
        fields.update(yt_fields)
        unavailable += yt_missing
    elif youtube.get("status") == "reused":
        # A strategy refresh spends no YouTube quota: the public facts the last
        # audit observed are carried forward as they were (still youtube_public).
        for key, prev in ((previous or {}).get("fields") or {}).items():
            if isinstance(prev, dict) and prev.get("provenance") == "youtube_public":
                fields[key] = prev
    else:
        unavailable.append({"field": "youtube_public",
                            "reason": youtube.get("detail") or youtube.get("status")})
    research = research or {}
    fields.update(research_fields(research))
    fields.update(memory_fields(memory))
    m_fields, m_topics = model_fields((model or {}).get("output") or {})
    fields.update(m_fields)
    if (model or {}).get("status") != "ok":
        unavailable.append({"field": "model_inference",
                            "reason": (model or {}).get("detail") or (model or {}).get("status")})
    # The creator's edits outlive any audit.
    edited = []
    for key, prev in ((previous or {}).get("fields") or {}).items():
        if isinstance(prev, dict) and prev.get("edited") and key in EDITABLE:
            fields[key] = prev
            edited.append(key)
    unknown = [k for k in unknown if k not in fields]
    unavailable += [{"field": k, "reason": "not answered yet"} for k in unknown]
    unavailable.append({"field": "analytics",
                        "reason": "retention, click-through, watch time and revenue need the "
                                  "creator's own YouTube Analytics, which Clipdesk does not read"})
    existing = [i.get("label") for i in research.get("interests") or []]
    topics = suggested_topics(fields, mined or [], m_topics, existing)
    return {
        "schema": SCHEMA_VERSION,
        "generated_at": now.isoformat(),
        "trigger": trigger,
        "fields": fields,
        "unknown": unknown,
        "unavailable": unavailable,
        "suggested_topics": topics,
        "edited_fields": edited,
        "sources": {
            "creator_answer": {"status": "ok" if persona or strategy else "empty"},
            "youtube_public": {"status": youtube.get("status"), "detail": youtube.get("detail"),
                               "units": youtube.get("units", 0)},
            "research": {"status": "ok" if research else "empty",
                         "memory": (memory or {}).get("counts")},
            "model_inference": {"status": (model or {}).get("status"),
                                "detail": (model or {}).get("detail")},
        },
        "timing": timing or {},
    }


# --- channel memory: what the channel has learned, dated and sourced -------------
#
# Four kinds of record accumulate in ``channel_memory`` (migration 0070), one
# row per source record so a re-sync never duplicates anything:
#
# - ``finding``        a completed research run (topic, ideas it saved, why not);
# - ``rejected_idea``  an idea the creator rejected, with the reason they gave;
# - ``feedback``       an idea the creator approved, or "research more" feedback;
# - ``outcome``        a production status the creator reached with an idea.
#
# Prompts never read the table whole: ``memory_slice`` returns only the slice a
# task needs, capped in characters.

MEMORY_KINDS = ("finding", "rejected_idea", "feedback", "outcome")
MEMORY_PROVENANCE = {"finding": "research", "rejected_idea": "creator_feedback",
                     "feedback": "creator_feedback", "outcome": "production"}
MEMORY_SYNC_LIMIT = 40
MEMORY_WINDOW_DAYS = 180
MEMORY_TEXT_CHARS = 700
_FINISHED_RUN = ("done", "partially_completed", "budget_exhausted", "completed")
_SLICES = {
    # task -> how many of each kind it reads (newest first)
    "ideation": {"rejected_idea": 6, "feedback": 4, "finding": 4, "outcome": 3},
    "topic": {"rejected_idea": 4, "feedback": 3, "finding": 3, "outcome": 2},
    "audit": {"rejected_idea": 5, "feedback": 5, "finding": 5, "outcome": 5},
    "selection": {"rejected_idea": 60, "feedback": 60, "finding": 0, "outcome": 30},
}


def _day(value) -> str | None:
    parsed = _parse_time(value) if not isinstance(value, datetime.datetime) else value
    return parsed.date().isoformat() if parsed else None


def memory_records(*, runs=(), rejected=(), approved=(), run_feedback=(),
                   outcomes=(), reviews=()) -> list[dict]:
    """Memory rows from already-read database tuples. Pure.

    runs:         (run_id, topic_name, status, ideas_count, finished_at, no_new_reason, titles)
    rejected:     (idea_id, title, rejection_reason, updated_at)
    approved:     (idea_id, title, updated_at)
    run_feedback: (run_id, topic_name, feedback_dict, created_at)
    outcomes:     (idea_id, title, production_status, updated_at)
    reviews:      (idea_id, title, entry) - a creator-entered outcome review
                  (``video_ideas.production_feedback``, migration 0071)
    """
    out: list[dict] = []

    def add(kind, subject, detail, source_type, source_id, observed):
        subject = " ".join(str(subject or "").split())[:200]
        when = _parse_time(observed) if not isinstance(observed, datetime.datetime) else observed
        if not subject or not source_id or when is None:
            return
        out.append({"kind": kind, "subject": subject, "detail": detail,
                    "provenance": MEMORY_PROVENANCE[kind], "source_type": source_type,
                    "source_id": str(source_id), "observed_at": when.isoformat()})

    for run_id, topic, status, count, finished, no_new, titles in runs:
        titles = [t for t in (titles or []) if t][:5]
        add("finding", topic or "channel research",
            {"status": status, "ideas": int(count or 0), "titles": titles,
             "no_new_reason": no_new or None}, "research_run", run_id, finished)
    for idea_id, title, reason, updated in rejected:
        add("rejected_idea", title, {"reason": reason or "no reason given"},
            "video_idea", idea_id, updated)
    for idea_id, title, updated in approved:
        add("feedback", title, {"action": "approved"}, "video_idea", f"{idea_id}:approved",
            updated)
    for run_id, topic, feedback, created in run_feedback:
        feedback = feedback if isinstance(feedback, dict) else {}
        codes = [str(c) for c in feedback.get("codes") or [] if c][:8]
        note = " ".join(str(feedback.get("note") or "").split())[:300] or None
        if not codes and not note:
            continue
        add("feedback", topic or "channel research",
            {"action": "research_more", "codes": codes, "note": note},
            "research_run", f"{run_id}:feedback", created)
    for idea_id, title, status, updated in outcomes:
        add("outcome", title, {"production_status": status}, "video_idea",
            f"{idea_id}:{status}", updated)
    for idea_id, title, entry in reviews:
        entry = entry if isinstance(entry, dict) else {}
        when = entry.get("recorded_at") or entry.get("measured_at")
        detail = {"production_status": "outcome reported", "creator_reported": True,
                  "platform": entry.get("platform"), "url": entry.get("url"),
                  "measured_at": entry.get("measured_at")}
        for key, value in entry.items():   # only numbers the creator typed
            if isinstance(value, (int, float)) and not isinstance(value, bool):
                detail[key] = value
        notes = " ".join(str(entry.get("notes") or "").split())[:200]
        if notes:
            detail["notes"] = notes
        add("outcome", title, detail, "production_feedback", f"{idea_id}:review:{when}", when)
    return out


def sync_memory(channel_id: str) -> int:
    """Fold this channel's latest runs, rejections, approvals and production
    states into ``channel_memory``. Idempotent; returns the rows offered."""
    limit = MEMORY_SYNC_LIMIT
    runs = db.read(
        "SELECT r.id::text, coalesce(t.name, ''), r.status, coalesce(r.ideas_count, 0), "
        "r.finished_at, r.result->>'no_new_reason', "
        "ARRAY(SELECT v.title FROM video_ideas v WHERE v.run_id = r.id "
        "      ORDER BY v.created_at LIMIT 5) "
        "FROM research_runs r LEFT JOIN topics t ON t.id = r.topic_id "
        "WHERE r.channel_id = %s AND r.status = ANY(%s) AND r.finished_at IS NOT NULL "
        "ORDER BY r.finished_at DESC LIMIT %s",
        (channel_id, list(_FINISHED_RUN), limit))
    rejected = db.read(
        "SELECT id::text, title, rejection_reason, updated_at FROM video_ideas "
        "WHERE channel_id = %s AND status = 'rejected' ORDER BY updated_at DESC LIMIT %s",
        (channel_id, limit))
    approved = db.read(
        "SELECT id::text, title, updated_at FROM video_ideas "
        "WHERE channel_id = %s AND status = 'approved' ORDER BY updated_at DESC LIMIT %s",
        (channel_id, limit))
    feedback = db.read(
        "SELECT r.id::text, coalesce(t.name, ''), to_jsonb(r)->'feedback', r.created_at "
        "FROM research_runs r LEFT JOIN topics t ON t.id = r.topic_id "
        "WHERE r.channel_id = %s AND jsonb_typeof(to_jsonb(r)->'feedback') = 'object' "
        "ORDER BY r.created_at DESC LIMIT 20", (channel_id,))
    outcomes = db.read(
        "SELECT id::text, title, production_status, updated_at FROM video_ideas "
        "WHERE channel_id = %s AND coalesce(production_status, 'idea') "
        "NOT IN ('idea', 'approved') ORDER BY updated_at DESC LIMIT %s",
        (channel_id, limit))
    # Creator-entered outcome reviews (0071); read through to_jsonb so the
    # sync works, without them, before that migration is applied.
    reviews = db.read(
        "SELECT v.id::text, v.title, f.item FROM video_ideas v, jsonb_array_elements("
        "CASE WHEN jsonb_typeof(to_jsonb(v)->'production_feedback') = 'array' "
        "THEN to_jsonb(v)->'production_feedback' ELSE '[]'::jsonb END) f(item) "
        "WHERE v.channel_id = %s ORDER BY f.item->>'recorded_at' DESC NULLS LAST LIMIT %s",
        (channel_id, limit))
    records = memory_records(runs=runs, rejected=rejected, approved=approved,
                             run_feedback=feedback, outcomes=outcomes, reviews=reviews)
    if not records:
        return 0
    db.write_one(
        "INSERT INTO channel_memory (channel_id, kind, subject, detail, provenance, "
        "source_type, source_id, observed_at) "
        "SELECT %s, x.kind, x.subject, x.detail, x.provenance, x.source_type, x.source_id, "
        "x.observed_at FROM jsonb_to_recordset(%s::jsonb) AS x(kind text, subject text, "
        "detail jsonb, provenance text, source_type text, source_id text, "
        "observed_at timestamptz) "
        "ON CONFLICT (channel_id, kind, source_id) DO UPDATE SET "
        "subject = EXCLUDED.subject, detail = EXCLUDED.detail, "
        "observed_at = EXCLUDED.observed_at, updated_at = now() "
        "WHERE channel_memory.detail IS DISTINCT FROM EXCLUDED.detail "
        "OR channel_memory.subject IS DISTINCT FROM EXCLUDED.subject",
        (channel_id, json.dumps(records)))
    return len(records)


def load_memory(channel_id: str, days: int = MEMORY_WINDOW_DAYS, limit: int = 240) -> list[dict]:
    rows = db.read(
        "SELECT kind, subject, detail, provenance, source_type, source_id, observed_at "
        "FROM channel_memory WHERE channel_id = %s "
        "AND observed_at > now() - make_interval(days => %s) "
        "ORDER BY observed_at DESC LIMIT %s", (channel_id, int(days), int(limit)))
    out = []
    for kind, subject, detail, provenance, source_type, source_id, observed in rows:
        if isinstance(detail, str):
            try:
                detail = json.loads(detail)
            except ValueError:
                detail = {}
        out.append({"kind": kind, "subject": subject, "detail": detail or {},
                    "provenance": provenance, "source_type": source_type,
                    "source_id": source_id, "observed_at": _iso(observed)})
    return out


def _words(text: str) -> set[str]:
    return {w for w in re.findall(r"[a-z0-9]+", str(text or "").lower()) if len(w) > 3}


def _memory_line(row: dict) -> str:
    detail = row.get("detail") or {}
    when = _day(row.get("observed_at")) or "?"
    subject = row.get("subject") or ""
    kind = row.get("kind")
    if kind == "rejected_idea":
        return f"rejected \"{subject}\" ({str(detail.get('reason') or 'no reason').replace('_', ' ')}, {when})"
    if kind == "feedback" and detail.get("action") == "approved":
        return f"approved \"{subject}\" ({when})"
    if kind == "feedback":
        bits = [c.replace("_", " ") for c in detail.get("codes") or []]
        if detail.get("note"):
            bits.append(f"note: {detail['note']}")
        return f"asked for more on {subject}: {', '.join(bits)} ({when})"
    if kind == "outcome" and detail.get("creator_reported"):
        views = detail.get("views")
        bits = [f"{views:,} views" if isinstance(views, int) else None, detail.get("platform"),
                f"note: {detail['notes'][:80]}" if detail.get("notes") else None]
        return (f"\"{subject}\" outcome reported by the creator: "
                f"{', '.join(b for b in bits if b) or 'no numbers given'} ({when})")
    if kind == "outcome":
        return f"\"{subject}\" reached {str(detail.get('production_status') or '?').replace('_', ' ')} ({when})"
    titles = detail.get("titles") or []
    found = f"{detail.get('ideas', 0)} ideas" + (f", e.g. \"{titles[0]}\"" if titles else "")
    if not detail.get("ideas") and detail.get("no_new_reason"):
        found = f"no new ideas ({detail['no_new_reason']})"
    return f"researched {subject}: {found} ({when})"


def select_memory(rows: list[dict], task: str = "ideation", topic: str | None = None,
                  max_chars: int = MEMORY_TEXT_CHARS) -> dict:
    """The slice of channel memory a task needs. Pure.

    ``ideation`` and ``audit`` take the newest records of each kind; ``topic``
    keeps records that share words with the topic (plus the newest rejections,
    which apply to every topic); ``selection`` returns the titles a new idea
    must not repeat. ``text`` is capped at ``max_chars``.
    """
    quota = _SLICES.get(task, _SLICES["ideation"])
    rows = sorted(rows or [], key=lambda r: str(r.get("observed_at") or ""), reverse=True)
    if task == "topic" and topic:
        words = _words(topic)

        def related(row):
            detail = row.get("detail") or {}
            text = " ".join([row.get("subject") or "", *(detail.get("titles") or [])])
            return bool(words & _words(text))
        rows = [r for r in rows if related(r) or r.get("kind") == "rejected_idea"]
    picked: list[dict] = []
    for kind in MEMORY_KINDS:
        picked += [r for r in rows if r.get("kind") == kind][:quota.get(kind, 0)]
    picked.sort(key=lambda r: str(r.get("observed_at") or ""), reverse=True)
    if task == "selection":
        titles = [r["subject"] for r in picked if r.get("kind") in ("rejected_idea", "feedback",
                                                                       "outcome")
                  and (r.get("detail") or {}).get("action") != "research_more"]
        return {"task": task, "items": picked, "titles": titles, "text": ""}
    lines: list[str] = []
    used = 0
    header = "What this channel already learned (dated; creator decisions are binding):"
    for row in picked:
        line = "- " + _memory_line(row)
        if used + len(line) + len(header) > max_chars:
            break
        lines.append(line)
        used += len(line) + 1
    text = (header + "\n" + "\n".join(lines)) if lines else ""
    return {"task": task, "items": picked[:len(lines)] if lines else [], "text": text}


def memory_slice(channel_id: str | None, task: str = "ideation", topic: str | None = None,
                 max_chars: int = MEMORY_TEXT_CHARS) -> dict:
    """Read the channel's memory and return the slice for ``task``. Never raises:
    before migration 0070 (or on a read error) the slice is empty."""
    empty = {"task": task, "items": [], "titles": [], "text": ""}
    if not channel_id:
        return empty
    try:
        rows = load_memory(str(channel_id))
    except Exception:  # noqa: BLE001 - memory is an enrichment, never a blocker
        return empty
    return select_memory(rows, task, topic, max_chars)


def memory_summary(rows: list[dict]) -> dict:
    """Counts and the newest records per kind, for the context document."""
    counts = {k: 0 for k in MEMORY_KINDS}
    latest: dict[str, list[dict]] = {k: [] for k in MEMORY_KINDS}
    for row in sorted(rows or [], key=lambda r: str(r.get("observed_at") or ""), reverse=True):
        kind = row.get("kind")
        if kind not in counts:
            continue
        counts[kind] += 1
        if len(latest[kind]) < 6:
            latest[kind].append({"subject": row.get("subject"), "detail": row.get("detail") or {},
                                 "provenance": row.get("provenance"),
                                 "source_type": row.get("source_type"),
                                 "source_id": row.get("source_id"),
                                 "observed_at": row.get("observed_at"),
                                 "line": _memory_line(row)})
    return {"counts": counts, "latest": latest, "window_days": MEMORY_WINDOW_DAYS}


def memory_fields(summary: dict | None) -> dict:
    """Document fields for the accumulated memory, each with its provenance."""
    latest = (summary or {}).get("latest") or {}
    out: dict[str, dict] = {}
    findings = latest.get("finding") or []
    if findings:
        out["recent_findings"] = field(
            "Recent research findings", [f["line"] for f in findings], "research",
            source="completed research runs of this channel (channel memory)", items=findings)
    feedback = (latest.get("rejected_idea") or []) + (latest.get("feedback") or [])
    feedback.sort(key=lambda r: str(r.get("observed_at") or ""), reverse=True)
    if feedback:
        out["creator_feedback"] = field(
            "Creator feedback", [f["line"] for f in feedback[:8]], "creator_answer",
            source="the creator's approve and reject actions on ideas (channel memory)",
            items=feedback[:8])
    outcomes = latest.get("outcome") or []
    if outcomes:
        out["production_outcomes"] = field(
            "Production outcomes", [f["line"] for f in outcomes], "creator_answer",
            source="production status of this channel's ideas (channel memory)", items=outcomes)
    return out


# --- persistence and the durable audit job --------------------------------------
#
# The audit runs on the research queue as kind ``channel_audit.v2``. Its state
# and checkpoint live in ``creator_channels.context_audit``:
#
#   facts  -> YouTube + research + memory, read once (YouTube quota is not spent twice)
#   model  -> the one model call's shaped answer (the inference job is keyed on its
#             prompt, so a retry re-attaches to the same device job, never a second)
#   saved  -> the version and the "done" state are written in one transaction
#
# A retry, a reaped lease or an API restart resumes at the first missing stage.

AUDIT_ACTIVE = ("queued", "running", "waiting")
AUDIT_FINAL = ("done", "failed", "cancelled")
MODEL_WINDOW_SECONDS = 15 * 60     # the one model call may wait this long in total
MAX_MODEL_ATTEMPTS = 4             # claims that poll that one call before giving up
MAX_MANUAL_AUDITS_PER_DAY = 6
HEARTBEAT_EVERY_SECONDS = 10.0
_PUBLIC_AUDIT_KEYS = ("state", "stage", "trigger", "version", "started_at", "finished_at",
                      "error", "youtube", "model", "timing", "job_id", "model_job_id",
                      "date", "claims", "cancel_requested", "detail",
                      # channel intelligence (channel_profile.py): whether this audit
                      # proposes a strategy, its outcome and the job's hard deadline
                      "strategy", "deadline_at")
# The whole audit, every claim included, ends by this; past it the context and
# strategy are saved from what was read, without the model's suggestions.
JOB_DEADLINE_SECONDS = 20 * 60


class AuditCancelled(Exception):
    pass


class _Superseded(Exception):
    """Another audit (or a cancel) owns the channel's audit state now."""


def _channel_row(user_id: str, channel_id: str) -> dict | None:
    with db.session() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT to_jsonb(c) FROM creator_channels c JOIN creator_profiles p "
                "ON p.id = c.profile_id WHERE p.user_id = %s AND c.id = %s",
                (user_id, channel_id),
            )
            row = cur.fetchone()
    data = row[0] if row else None
    if isinstance(data, str):
        data = json.loads(data)
    return data if isinstance(data, dict) else None


def _as_dict(value) -> dict:
    if isinstance(value, str):
        try:
            value = json.loads(value)
        except ValueError:
            return {}
    return value if isinstance(value, dict) else {}


def public_audit(state: dict | None) -> dict:
    """The audit state as the API shows it: never the raw checkpoint."""
    state = state or {}
    if not state.get("state"):
        return {"state": "never_run"}
    return {k: state[k] for k in _PUBLIC_AUDIT_KEYS if k in state}


def _load_audit(channel_id: str) -> dict:
    rows = db.read("SELECT context_audit FROM creator_channels WHERE id = %s", (channel_id,))
    return _as_dict(rows[0][0]) if rows else {}


def _store_audit(channel_id: str, state: dict, expect_job: str | None = None) -> bool:
    """Persist the audit state; with ``expect_job`` only while that job owns it
    and it is not final (a cancel or a newer audit wins)."""
    with db.session() as conn:
        with conn.cursor() as cur:
            if expect_job:
                cur.execute(
                    "UPDATE creator_channels SET context_audit = %s WHERE id = %s "
                    "AND context_audit->>'job_id' = %s "
                    "AND coalesce(context_audit->>'state', '') <> ALL(%s)",
                    (json.dumps(state), channel_id, expect_job, list(AUDIT_FINAL)))
            else:
                cur.execute("UPDATE creator_channels SET context_audit = %s WHERE id = %s",
                            (json.dumps(state), channel_id))
            return getattr(cur, "rowcount", 1) != 0


def _job_state(job_id: str | None) -> tuple | None:
    if not job_id:
        return None
    rows = db.read("SELECT state, error, coalesce(heartbeat_at, updated_at) > "
                   "now() - interval '90 seconds' FROM jobs WHERE id = %s", (job_id,))
    return tuple(rows[0]) if rows else ("missing", None, False)


def audit_state(channel_id: str, row: dict | None) -> dict:
    """The latest audit as stored, reconciled with its queue job."""
    stored = _as_dict((row or {}).get("context_audit"))
    state = public_audit(stored)
    if state.get("state") not in AUDIT_ACTIVE:
        return state
    if not stored.get("job_id"):
        # Written by the retired in-process thread: only age can tell.
        started = _parse_time(stored.get("started_at"))
        if started and (_now() - started).total_seconds() > STALE_RUNNING_SECONDS:
            state = {**state, "state": "interrupted",
                     "error": "the audit stopped before finishing (the server restarted)"}
        return state
    try:
        job = _job_state(stored.get("job_id"))
    except Exception:  # noqa: BLE001 - unknown is shown as stored
        return state
    if job is None:
        return state
    if job[0] == "failed":
        return {**state, "state": "failed",
                "error": state.get("error") or job[1] or "the audit job failed"}
    if job[0] in ("done", "missing"):
        return {**state, "state": "interrupted",
                "error": "the audit job ended before the audit finished"}
    return state


def _today() -> str:
    return _now().date().isoformat()


def start_audit(user: dict, channel_id: str, trigger: str = "manual") -> dict:
    """Queue the durable audit, idempotently.

    - an audit already queued or running for the channel is returned as is;
    - an automatic trigger (onboarding, daily pipeline) reuses today's finished
      audit instead of spending YouTube quota and a model call again;
    - a manual audit runs again, at most ``MAX_MANUAL_AUDITS_PER_DAY`` a day.
    """
    from . import channel_profile, research_worker

    today = _today()
    # A strategy request, or any audit of a channel with a finished
    # questionnaire, also proposes a strategy (channel_profile.py).
    try:
        strategy = channel_profile.wants_strategy(channel_id, trigger, read=db.read)
    except Exception:  # noqa: BLE001 - unknown means "only when asked"
        strategy = trigger == "strategy"
    on_demand = trigger in ("manual", "strategy")
    try:
        with db.session() as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT pg_advisory_xact_lock(hashtext(%s))",
                            (f"channel_audit:{channel_id}",))
                cur.execute("SELECT context_audit FROM creator_channels WHERE id = %s "
                            "FOR UPDATE", (channel_id,))
                row = cur.fetchone()
                if row is None:
                    raise HTTPException(404, "channel not found")
                current = _as_dict(row[0])
                if current.get("state") in AUDIT_ACTIVE and current.get("job_id"):
                    cur.execute("SELECT state FROM jobs WHERE id = %s", (current["job_id"],))
                    job = cur.fetchone()
                    if job and job[0] in ("queued", "running"):
                        # A creator's explicit request (questionnaire complete,
                        # "generate strategy") must not be swallowed by the
                        # automatic onboarding audit that is still running:
                        # the onboarding audit never gathers the questionnaire's
                        # answers, so the strategy request was lost and the
                        # creator saw no draft. Supersede it; the old job sees
                        # its job_id no longer current and stops.
                        current_on_demand = (current.get("trigger") or "") in (
                            "manual", "strategy")
                        if not (on_demand and not current_on_demand):
                            # The daily feed depends on this context. An
                            # onboarding audit queued as competitor intelligence
                            # (P5) is not admitted under Balanced, so the
                            # pipeline waited 240 s for a job that could never
                            # run. Reclassify it as scheduled feed work.
                            if trigger == "daily" and (current.get("trigger") or "") != "daily":
                                from . import golden_time as _gt
                                cur.execute(
                                    "UPDATE jobs SET payload = jsonb_set("
                                    "payload, '{class_hint}', to_jsonb(%s)) "
                                    "WHERE id = %s AND state = 'queued'",
                                    (_gt.P4_SCHEDULED, current["job_id"]))
                                current["trigger"] = "daily"
                            return {**public_audit(current), "already_running": True}
                same_day = current.get("date") == today
                counts = dict(current.get("counts") or {}) if same_day else {}
                if not on_demand and same_day and current.get("state") == "done":
                    return {**public_audit(current), "reused": True}
                bucket = "manual" if on_demand else "automatic"
                if bucket == "manual" and counts.get("manual", 0) >= MAX_MANUAL_AUDITS_PER_DAY:
                    return {**public_audit(current), "limited": True,
                            "detail": f"this channel was audited {MAX_MANUAL_AUDITS_PER_DAY} "
                                      "times today; the next audit is available tomorrow"}
                counts[bucket] = counts.get(bucket, 0) + 1
                audit_id = str(uuid.uuid4())
                from . import golden_time as _gt
                job_id = research_worker.enqueue(
                    cur, research_worker.KIND_AUDIT,
                    {"channel_id": channel_id, "user_id": user["id"], "trigger": trigger,
                     "audit_id": audit_id,
                     # The daily pipeline's audit prepares the channel context the
                     # scheduled feed depends on, so it is scheduled work (P4),
                     # not competitor intelligence (P5). Without this a fresh
                     # channel's context never runs under Balanced.
                     "class_hint": (_gt.P4_SCHEDULED if trigger == "daily"
                                    else _gt.P5_INTELLIGENCE)},
                    f"channel_audit:{channel_id}:{audit_id}")
                state = {"state": "queued", "stage": "waiting for the research queue",
                         "trigger": trigger, "job_id": job_id, "audit_id": audit_id,
                         "date": today, "counts": counts, "started_at": _now().isoformat(),
                         "claims": 0, "checkpoint": {}, "strategy": {"wanted": strategy},
                         "deadline_at": (_now() + datetime.timedelta(
                             seconds=JOB_DEADLINE_SECONDS)).isoformat()}
                cur.execute("UPDATE creator_channels SET context_audit = %s WHERE id = %s",
                            (json.dumps(state), channel_id))
    except HTTPException:
        raise
    except Exception as exc:  # noqa: BLE001 - the failure is the visible state
        message = str(exc)
        if "context_audit" in message:
            message = "the channel-context migration (0069) is not applied yet"
        return {"state": "failed", "error": f"{type(exc).__name__}: {message[:240]}"}
    return public_audit(state)


def _youtube_block(row: dict, trigger: str, deadline: float, http=None) -> dict:
    from . import creators
    from .keys import resolve

    resolved_id = row.get("resolved_id")
    if row.get("connection_method") == "manual" or not resolved_id:
        return {"status": "not_connected", "detail": "no public YouTube channel is attached",
                "channel": None, "videos": [], "units": 0}
    if trigger == "strategy":
        # The strategy works from the stored public metadata; it never spends
        # YouTube quota (the "Audit channel" refresh does that).
        return {"status": "reused", "detail": "the public channel data stored by the last audit "
                "was reused; no YouTube quota was spent", "channel": None, "videos": [], "units": 0}
    key = resolve("youtube")
    if not key:
        return {"status": "not_configured", "detail": "no YouTube Data API key is configured",
                "channel": None, "videos": [], "units": 0}
    if trigger != "manual":
        used = creators._youtube_units_today()
        if used is not None and used >= creators.YOUTUBE_REFRESH_BUDGET_UNITS:
            return {"status": "quota_budget_reached",
                    "detail": f"today's YouTube budget ({creators.YOUTUBE_REFRESH_BUDGET_UNITS} "
                              "units) is spent; refresh tomorrow or on demand",
                    "channel": None, "videos": [], "units": 0}
    spent = {"units": 0}

    def on_units(units: int) -> None:
        spent["units"] += units
        creators._record_youtube_units(units)

    try:
        data = fetch_youtube(resolved_id, key, deadline, http=http, on_units=on_units)
    except YouTubeError as exc:
        return {"status": exc.status, "detail": exc.detail, "channel": None, "videos": [],
                "units": spent["units"]}
    return {"status": "ok", "detail": None, "channel": data["channel"],
            "videos": data["videos"], "units": spent["units"]}


def _store_public_metadata(channel_id: str, item: dict) -> None:
    """The channels.list answer also refreshes the stored public metadata."""
    from . import creators

    try:
        resolved = creators._channel_from_item(item)
        if not resolved.get("resolved_id"):
            return
        with db.session() as conn:
            with conn.cursor() as cur:
                cur.execute(f"UPDATE creator_channels SET {creators._METADATA_SET} WHERE id = %s",
                            (*creators._metadata_values(resolved), channel_id))
    except Exception:  # noqa: BLE001 - the context does not depend on this cache
        pass


def save_context(user_id: str, channel_id: str, doc: dict) -> int:
    from . import creators

    with db.session() as conn:
        with conn.cursor() as cur:
            return creators._save_version(cur, channel_id, "context", doc, user_id)


def gather_facts(row: dict, channel_id: str, trigger: str, *, http=None) -> dict:
    """Stage 1: everything except the model, within ``NON_MODEL_BUDGET_SECONDS``."""
    started = time.monotonic()
    deadline = started + NON_MODEL_BUDGET_SECONDS
    youtube = _youtube_block(row, trigger, deadline, http=http)
    if youtube["status"] == "ok" and youtube.get("channel"):
        _store_public_metadata(channel_id, youtube["channel"])
    research: dict = {}
    mined: list[dict] = []
    memory: dict = {}
    if time.monotonic() < deadline:
        try:
            research = research_facts(channel_id)
        except Exception:  # noqa: BLE001 - recorded as empty research below
            research = {}
        try:
            from . import channel_research

            mined = channel_research.suggest_topics(channel_id, limit=6)
        except Exception:  # noqa: BLE001
            mined = []
    if time.monotonic() < deadline:
        try:
            sync_memory(channel_id)
            memory = memory_summary(load_memory(channel_id))
        except Exception:  # noqa: BLE001 - before migration 0070 there is no memory
            memory = {}
    return {"youtube": youtube, "research": research, "mined": mined, "memory": memory,
            "non_model_ms": int((time.monotonic() - started) * 1000),
            "at": _now().isoformat()}


def _document(row: dict, facts: dict, model: dict, trigger: str,
              timing: dict | None = None) -> dict:
    return build_document(persona=row.get("persona"), strategy=row.get("strategy"),
                          youtube=facts.get("youtube") or {}, research=facts.get("research"),
                          model=model, previous=row.get("context"), mined=facts.get("mined"),
                          memory=facts.get("memory"), trigger=trigger, timing=timing)


def _heartbeat(job_id: str) -> None:
    db.write_one("UPDATE jobs SET heartbeat_at = now() WHERE id = %s AND state = 'running'",
                 (job_id,))


def _cancel_requested(channel_id: str, job_id: str) -> bool:
    rows = db.read("SELECT context_audit->>'cancel_requested', context_audit->>'job_id', "
                   "context_audit->>'state' FROM creator_channels WHERE id = %s", (channel_id,))
    if not rows:
        return True
    flag, owner, state = rows[0]
    return flag == "true" or owner != job_id or state in AUDIT_FINAL


def _waiter(user_id: str, channel_id: str, job_id: str, state: dict | None = None):
    """on_wait for the one model call: keeps the research lease alive, records
    the device job (so the page can show what the model writes) and stops the
    wait when the creator cancels."""
    seen = {"at": 0.0, "job": None}

    def on_wait(_elapsed: int) -> None:
        now = time.monotonic()
        if now - seen["at"] < HEARTBEAT_EVERY_SECONDS:
            return
        seen["at"] = now
        try:
            _heartbeat(job_id)
            if seen["job"] is None:
                rows = db.read(
                    "SELECT id::text FROM jobs WHERE user_id = %s "
                    "AND kind IN ('TEXT_INFERENCE', 'CREATIVE_INFERENCE') "
                    "AND payload->>'kind' = 'channel_context' "
                    "AND state IN ('queued', 'running') ORDER BY updated_at DESC LIMIT 1",
                    (user_id,))
                if rows:
                    seen["job"] = rows[0][0]
                    if state is not None:     # the next full save keeps it too
                        state["model_job_id"] = seen["job"]
                    db.write_one(
                        "UPDATE creator_channels SET context_audit = jsonb_set(context_audit, "
                        "'{model_job_id}', to_jsonb(%s::text)) WHERE id = %s "
                        "AND context_audit->>'job_id' = %s", (seen["job"], channel_id, job_id))
        except Exception:  # noqa: BLE001 - bookkeeping never breaks the wait
            pass
        if _cancel_requested(channel_id, job_id):
            raise AuditCancelled("cancelled by owner")

    return on_wait


def _finish_audit(user_id: str, channel_id: str, job_id: str, doc: dict,
                  final: dict, proposal: dict | None = None) -> int | None:
    """Save the context version and the done state in ONE transaction, so a
    retry can never write the same audit twice. None when superseded.

    ``proposal`` (a strategy refresh) is stored in the same transaction as the
    draft beside the approved strategy, never over it (channel_profile)."""
    from . import channel_profile, creators

    with db.session() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT context_audit->>'job_id', context_audit->>'state' "
                        "FROM creator_channels WHERE id = %s FOR UPDATE", (channel_id,))
            owner = cur.fetchone()
            if not owner or owner[0] != job_id or owner[1] in AUDIT_FINAL:
                return None
            version = creators._save_version(cur, channel_id, "context", doc, user_id)
            final["version"] = version
            if proposal:
                stored = channel_profile.store_proposal(
                    cur, channel_id, user_id, proposal["strategy"], proposal["inputs"],
                    source="intelligence", audit_id=final.get("audit_id"), job_id=job_id)
                final["strategy"] = {**(final.get("strategy") or {}), **stored}
            cur.execute("UPDATE creator_channels SET context_audit = %s WHERE id = %s",
                        (json.dumps(final), channel_id))
            return version


def _cancelled_state(state: dict) -> dict:
    return {**{k: v for k, v in state.items() if k != "checkpoint"}, "state": "cancelled",
            "stage": None, "error": "cancelled by owner", "finished_at": _now().isoformat()}


def execute_audit_job(job_id: str, payload: dict, *, http=None) -> str:
    """One claim of a ``channel_audit.v2`` job. Returns "park" or "done".

    Bounded: the facts stage reads for at most ``NON_MODEL_BUDGET_SECONDS``;
    the one model call waits at most ``MODEL_BUDGET_SECONDS`` per claim and
    ``MODEL_WINDOW_SECONDS`` in total, after which the context is saved without
    model suggestions (and says so).
    """
    channel_id = str((payload or {}).get("channel_id") or "")
    user = {"id": str((payload or {}).get("user_id") or "")}
    state = _load_audit(channel_id) if channel_id else {}
    if state.get("job_id") != job_id or state.get("state") in AUDIT_FINAL:
        return "done"          # superseded by a newer audit, or already final
    trigger = state.get("trigger") or (payload or {}).get("trigger") or "manual"
    ck = state.setdefault("checkpoint", {})
    state["claims"] = int(state.get("claims") or 0) + 1
    if state.get("cancel_requested"):
        _store_audit(channel_id, _cancelled_state(state), expect_job=job_id)
        return "done"

    def save(**changes) -> None:
        state.update(changes)
        if not _store_audit(channel_id, state, expect_job=job_id):
            raise _Superseded()

    try:
        row = _channel_row(user["id"], channel_id)
        if row is None:
            save(state="failed", stage=None, error="channel not found",
                 finished_at=_now().isoformat())
            return "done"
        if "facts" not in ck:
            save(state="running", stage="reading the channel, public YouTube data and research",
                 error=None)
            ck["facts"] = gather_facts(row, channel_id, trigger, http=http)
            save(stage="facts read")
        if _cancel_requested(channel_id, job_id):
            raise AuditCancelled()
        facts = ck["facts"]
        # Channel intelligence (channel_profile.py): one more checkpointed read
        # of answers, stored videos, ideas, competitors and audience questions.
        wants_strategy = bool((state.get("strategy") or {}).get("wanted"))
        if wants_strategy and "intel" not in ck:
            from . import channel_profile

            save(state="running", stage="reading your answers, videos, competitors and "
                 "audience questions")
            ck["intel"] = channel_profile.gather_intel(channel_id, row, facts)
            save(stage="channel intelligence read")
            if _cancel_requested(channel_id, job_id):
                raise AuditCancelled()
        deadline = _parse_time(state.get("deadline_at"))
        past_deadline = bool(deadline and _now() > deadline)
        if "model" not in ck:
            draft = _document(row, facts, {"status": "pending", "output": {}}, trigger)
            first = _parse_time(ck.setdefault("model_started_at", _now().isoformat()))
            waited = (_now() - first).total_seconds() if first else 0
            if past_deadline:
                model = {"status": "timed_out", "output": {},
                         "detail": f"the audit reached its {JOB_DEADLINE_SECONDS // 60}-minute "
                                   "deadline; it was saved without model suggestions"}
            elif waited > MODEL_WINDOW_SECONDS or int(ck.get("model_attempts") or 0) >= MAX_MODEL_ATTEMPTS:
                model = {"status": "timed_out", "output": {},
                         "detail": f"no model answered within {MODEL_WINDOW_SECONDS // 60} "
                                   "minutes; the context was saved without model suggestions"}
            else:
                ck["model_attempts"] = int(ck.get("model_attempts") or 0) + 1
                request = None
                if "intel" in ck:
                    from . import channel_profile

                    # Only a compact summary plus what changed reaches the model.
                    request = channel_profile.model_request(ck["intel"])
                    state["strategy"] = {**(state.get("strategy") or {}),
                                         "delta": request["delta_counts"]}
                save(state="running", stage="asking the model to refine the strategy (one call)"
                     if request else "asking the model for gaps (one call)")
                started = time.monotonic()
                model = model_insights(
                    user, draft["fields"],
                    [u for u in draft["unavailable"] if u["field"] != "model_inference"],
                    durable=True, on_wait=_waiter(user["id"], channel_id, job_id, state),
                    **({"request": request} if request else {}))
                ck["model_ms"] = int(ck.get("model_ms") or 0) + int((time.monotonic() - started) * 1000)
                if _cancel_requested(channel_id, job_id):
                    raise AuditCancelled()
                if model.get("status") == "pending":
                    save(state="waiting",
                         stage="waiting for your computer to answer the one model call")
                    return "park"
            ck["model"] = model
            save(stage="saving")
        timing = {"non_model_ms": int(facts.get("non_model_ms") or 0),
                  "model_ms": int(ck.get("model_ms") or 0)}
        doc = _document(row, facts, ck["model"], trigger, timing)
        final = {k: v for k, v in state.items() if k != "checkpoint"}
        final.update(state="done", stage=None, error=None, finished_at=_now().isoformat(),
                     youtube=(facts.get("youtube") or {}).get("status"),
                     model=ck["model"].get("status"), timing=timing)
        if "intel" in ck:
            from . import channel_profile

            proposal = channel_profile.proposal_from(ck["intel"], ck["model"])
            _finish_audit(user["id"], channel_id, job_id, doc, final, proposal=proposal)
        else:
            _finish_audit(user["id"], channel_id, job_id, doc, final)
        return "done"
    except AuditCancelled:
        _store_audit(channel_id, _cancelled_state(state), expect_job=job_id)
        return "done"
    except _Superseded:
        return "done"
    except Exception as exc:
        message = str(exc)
        if "context" in message and ("column" in message or "constraint" in message):
            message = "the channel-context migration (0069) is not applied yet"
        try:
            # Still active: the queue retries from this checkpoint. When the
            # retries are spent the job fails and audit_state reports it.
            save(stage="retrying after an error", error=f"{type(exc).__name__}: {message[:240]}")
        except Exception:  # noqa: BLE001
            pass
        raise


def cancel_audit(user_id: str, channel_id: str) -> dict:
    """Stop the channel's audit now. The previous context version is kept."""
    row = _channel_row(user_id, channel_id)
    if row is None:
        raise HTTPException(404, "channel not found")
    state = _as_dict(row.get("context_audit"))
    if state.get("state") not in AUDIT_ACTIVE or not state.get("job_id"):
        return {**audit_state(channel_id, row), "ok": False}
    job_id = state["job_id"]
    with db.session() as conn:
        with conn.cursor() as cur:
            cur.execute("UPDATE jobs SET state = 'failed', error = 'cancelled by owner', "
                        "updated_at = now() WHERE id = %s AND state = 'queued'", (job_id,))
            if state.get("model_job_id"):
                cur.execute("UPDATE jobs SET state = 'failed', error = 'cancelled by owner', "
                            "lease_expires_at = NULL, updated_at = now() "
                            "WHERE id = %s AND state IN ('queued', 'running')",
                            (state["model_job_id"],))
            cur.execute("SELECT 1 FROM jobs WHERE id = %s AND state = 'running' "
                        "AND coalesce(heartbeat_at, updated_at) > now() - interval '90 seconds'",
                        (job_id,))
            live = cur.fetchone() is not None
            final = {**state, "cancel_requested": True} if live else _cancelled_state(state)
            cur.execute("UPDATE creator_channels SET context_audit = %s WHERE id = %s "
                        "AND context_audit->>'job_id' = %s", (json.dumps(final), channel_id, job_id))
    return {**public_audit(final), "ok": True, "stopping": live}


def get_context(user_id: str, channel_id: str) -> dict:
    row = _channel_row(user_id, channel_id)
    if row is None:
        raise HTTPException(404, "channel not found")
    context = row.get("context") if isinstance(row.get("context"), dict) else {}
    return {"context": context or None, "version": int(row.get("context_version") or 0),
            "audit": audit_state(channel_id, row),
            "migrated": "context_version" in row}


def _edit_value(value):
    if isinstance(value, list):
        cleaned = _clean(value, 300)
        return cleaned
    return _clean(value, 400)


def edit_context(user_id: str, channel_id: str, edits: dict) -> dict:
    """Creator edits become a new version, labelled ``creator_answer``."""
    if not isinstance(edits, dict) or not edits:
        raise HTTPException(422, "fields must be a non-empty object")
    bad = [k for k in edits if k not in EDITABLE]
    if bad:
        raise HTTPException(422, "these fields are observed or computed and cannot be "
                                 "edited: " + ", ".join(sorted(bad)[:8]))
    row = _channel_row(user_id, channel_id)
    if row is None:
        raise HTTPException(404, "channel not found")
    doc = json.loads(json.dumps(row.get("context") or {}))
    if not doc.get("fields"):
        doc = build_document(persona=row.get("persona"), strategy=row.get("strategy"),
                             youtube={"status": "not_run", "detail": "no audit has run yet"},
                             research={}, model={"status": "not_run",
                                                 "detail": "no audit has run yet"},
                             trigger="edit")
    fields = doc.setdefault("fields", {})
    labels = {**{k: v[0] for k, v in PERSONA_FIELDS.items()},
              **{k: v[0] for k, v in STRATEGY_FIELDS.items()}, **MODEL_FIELDS}
    stamp = _now().isoformat()
    for key, raw in edits.items():
        value = _edit_value(raw)
        if value is None:
            fields.pop(key, None)
            if key in INTERVIEW_FIELDS and key not in doc.setdefault("unknown", []):
                doc["unknown"].append(key)
            continue
        fields[key] = {**field(labels.get(key, key), value, "creator_answer",
                               source="edited by the creator", editable=True),
                       "edited": True, "edited_at": stamp}
        doc["unknown"] = [k for k in doc.get("unknown") or [] if k != key]
        doc["unavailable"] = [u for u in doc.get("unavailable") or [] if u.get("field") != key]
    doc["edited_fields"] = sorted({*(doc.get("edited_fields") or []), *edits})
    doc["trigger"] = "edit"
    doc["edited_at"] = stamp
    save_context(user_id, channel_id, doc)
    return get_context(user_id, channel_id)


def refresh_plan_fields(user_id: str, channel_id: str, trigger: str = "strategy_approved") -> int:
    """Re-derive the persona and strategy fields of the context document after
    the creator approved a strategy (or finished the questionnaire), so research
    prompts see it at once. No YouTube read, no model call; fields the creator
    edited by hand stay as they are. Returns the new context version."""
    row = _channel_row(user_id, channel_id)
    if row is None:
        raise HTTPException(404, "channel not found")
    doc = json.loads(json.dumps(row.get("context") or {}))
    if not doc.get("fields"):
        doc = build_document(persona=row.get("persona"), strategy=row.get("strategy"),
                             youtube={"status": "not_run", "detail": "no audit has run yet"},
                             research={}, model={"status": "not_run",
                                                 "detail": "no audit has run yet"},
                             trigger=trigger)
    plan, unknown = persona_fields(row.get("persona"), row.get("strategy"))
    fields = doc.setdefault("fields", {})
    for key, item in plan.items():
        if not (fields.get(key) or {}).get("edited"):
            fields[key] = item
    doc["unknown"] = [k for k in unknown if k not in fields]
    doc["unavailable"] = [u for u in doc.get("unavailable") or []
                          if u.get("field") not in fields]
    doc["trigger"] = trigger
    doc["generated_at"] = _now().isoformat()
    return save_context(user_id, channel_id, doc)


# --- the research brief ----------------------------------------------------------

_BRIEF_TAG = {"creator_answer": "creator", "youtube_public": "public YouTube data",
              "research": "research history", "model_inference": "model suggestion"}
# context field -> the creator-context key the research prompts already read
_CREATOR_KEYS = {
    "niche": "niche", "audience": "audience", "audience_level": "audience_level",
    "differentiation": "point_of_view", "equipment": "equipment", "formats": "format",
    "weekly_time": "time_availability", "pillars": "content_pillars", "goals": "goals",
}  # language/region already reach the creator context from the persona itself
BRIEF_ORDER = (
    "niche", "audience", "audience_level", "languages", "region", "formats",
    # What the creator can actually record and when: ideas must fit these.
    "production", "equipment", "weekly_time",
    "preferred_duration", "publishing_cadence", "tone", "expertise", "expertise_areas",
    "differentiation", "pillars", "positioning", "avoid", "observed_cadence",
    "observed_formats", "what_performs", "covered_titles", "rejection_reasons",
    "gaps", "avoid_suggestions",
)
BRIEF_MAX_CHARS = 2200


def load_context(channel_id: str | None) -> dict:
    if not channel_id:
        return {}
    try:
        rows = db.read("SELECT to_jsonb(c)->'context' FROM creator_channels c WHERE c.id = %s",
                       (str(channel_id),))
    except Exception:  # noqa: BLE001 - before the migration there is no context
        return {}
    data = rows[0][0] if rows else None
    if isinstance(data, str):
        data = json.loads(data)
    return data if isinstance(data, dict) else {}


def brief_text(doc: dict | None) -> str:
    """The context as prompt lines, each tagged with its provenance."""
    fields = (doc or {}).get("fields") or {}
    if not fields:
        return ""
    lines = ["Channel context (source in brackets; model suggestions are not facts, "
             "and no analytics such as retention or click-through are known):"]
    for key in BRIEF_ORDER:
        item = fields.get(key)
        if not isinstance(item, dict) or item.get("value") in (None, "", []):
            continue
        value = _text(item["value"])[:400]
        lines.append(f"- {item.get('label') or key}: {value} [{_BRIEF_TAG.get(item.get('provenance'), '?')}]")
    text = "\n".join(lines)
    return text[:BRIEF_MAX_CHARS] if len(lines) > 1 else ""


def context_brief(channel_id: str | None) -> str:
    """Prompt text for research/ideation, or "" when the channel has no context."""
    return brief_text(load_context(channel_id))


def enrich_creator_context(creator: dict | None, channel_id: str | None,
                           doc: dict | None = None) -> dict | None:
    """Fill the keys research prompts already read from the channel context.

    Only empty keys are filled, and only from creator answers or observed
    public data: a model inference never becomes a creator fact, and never
    reaches the avoid/exclusion filters. ``channel_context_brief`` carries the
    whole context, provenance-tagged, for prompts that want it verbatim.
    """
    doc = doc if doc is not None else load_context(channel_id)
    fields = (doc or {}).get("fields") or {}
    # Only the slice of the channel's memory that ideation needs, capped.
    memory = memory_slice(channel_id, "ideation")["text"] if channel_id else ""
    if not fields and not memory:
        return creator
    out = dict(creator or {})
    for key, target in _CREATOR_KEYS.items():
        item = fields.get(key)
        if not isinstance(item, dict) or item.get("provenance") not in ("creator_answer",
                                                                         "youtube_public"):
            continue
        if out.get(target) in (None, "", [], {}):
            value = item.get("value")
            out[target] = value if target in ("content_pillars", "goals") else _text(value)
    avoid = fields.get("avoid")
    if isinstance(avoid, dict) and avoid.get("provenance") == "creator_answer":
        values = avoid["value"] if isinstance(avoid["value"], list) else [avoid["value"]]
        merged = list(out.get("avoid_topics") or [])
        merged += [v for v in values if v not in merged]
        out["avoid_topics"] = merged
    brief = "\n".join(part for part in (brief_text(doc), memory) if part)
    if brief:
        out["channel_context_brief"] = brief
    return out
