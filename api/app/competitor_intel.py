"""Competitor intelligence: reference creators near this channel and an
evidence-backed editorial profile of each, from public metadata only.

Discovery (``discover``) builds a few queries from the persona's interests and
the adjacent lenses (tech, education, entertainment, gaming), then spends a
bounded amount of YouTube Data API quota through the existing guards:

* the configured key (``keys.resolve('youtube')``), the shared quota block
  (``connectors.youtube_block``) and the shared daily ledger
  (``creators._youtube_units_today`` / ``_record_youtube_units``), stopping
  short of ``creators.YOUTUBE_REFRESH_BUDGET_UNITS``;
* per run at most ``MAX_SEARCHES`` search.list calls (100 units each), one
  channels.list and two calls (playlistItems + videos, 1 unit each) for at
  most ``MAX_CREATORS`` creators.

Recorded fixtures (``competitor_fixtures.json``, synthetic channels clearly
named as fixtures) replace the network in tests and, on a development stack
only, when explicitly requested; every profile records its ``origin``.

The editorial profile (``editorial_profile``) is pure. Every claim is tied to
concrete public videos (ids, titles, URLs): topic selection, premise patterns
(the playbook archetypes), humour signals, formats and cadence, title
patterns, title-framed hooks, production complexity and how ordinary and
weaker videos compare with the channel's own median. Thumbnails are only
listed by their official URL: the images are not analysed, so composition is
stated as unknown. It never states CTR, retention, revenue, audience overlap
or viewer psychology, and says explicitly that view counts do not prove why a
video did well. Lessons are paraphrased as transferable principles; no title,
script or persona is copied into ClipDesk's own output.
"""
from __future__ import annotations

import collections
import datetime
import html
import json
import os
import re
import statistics
import time

from fastapi import HTTPException

from . import db

FIXTURE_FILE = os.path.join(os.path.dirname(__file__), "competitor_fixtures.json")
MAX_SEARCHES = 1
SEARCH_RESULTS = 25
MAX_CREATORS = 3
VIDEOS_PER_CREATOR = 12
UNITS_PER_SEARCH = 100
RUN_UNIT_CAP = MAX_SEARCHES * UNITS_PER_SEARCH + 1 + 2 * MAX_CREATORS
RUN_BUDGET_SECONDS = 60.0
LENSES = ("tech", "education", "entertainment", "gaming")
CAVEATS = (
    "View counts are public totals: they show what happened, not why. A video doing "
    "better than the channel's median does not prove its title, topic or format caused it.",
    "ClipDesk cannot see click-through rate, retention, revenue, audience overlap or "
    "viewer psychology for other channels, so none of it is stated or estimated here.",
    "Thumbnail images are not analysed; only the official thumbnail URL is listed, so "
    "thumbnail composition is unknown.",
    "Hooks are read from title framing only; what happens in the first seconds of a "
    "video is not visible in public metadata.",
    "These are principles to learn from, not material to copy: never reuse a title, "
    "script, persona or thumbnail.",
)

_LENS_WORDS = {
    "tech": "",
    "education": "explained",
    "entertainment": "funny",
    "gaming": "gaming",
}


def _now() -> datetime.datetime:
    return datetime.datetime.now(datetime.timezone.utc)


def _clean(value, limit: int = 160) -> str:
    return " ".join(html.unescape(str(value or "")).split())[:limit]


def _as_list(value) -> list:
    if isinstance(value, str):
        try:
            value = json.loads(value)
        except ValueError:
            return []
    return value if isinstance(value, list) else []


def _as_dict(value) -> dict:
    if isinstance(value, str):
        try:
            value = json.loads(value)
        except ValueError:
            return {}
    return value if isinstance(value, dict) else {}


# --- queries ---------------------------------------------------------------------

def discovery_queries(interests: list[str], personality: list[str] | None = None,
                      limit: int = 4) -> list[dict]:
    """A few search queries: the creator's subjects through adjacent lenses.
    The entertainment lens leads for a humorous persona."""
    personality = [p.lower() for p in personality or []]
    lenses = list(LENSES)
    if "humorous" in personality or "playful" in personality:
        lenses.remove("entertainment")
        lenses.insert(0, "entertainment")
    out, seen = [], set()
    subjects = [i for i in interests if i][:3] or ["technology"]
    for lens in lenses:
        for subject in subjects:
            word = _LENS_WORDS[lens]
            if lens == "gaming" and not re.search(r"game|gaming|gpu|pc", subject, re.I):
                q = f"{subject} gaming"
            else:
                q = f"{subject} {word}".strip()
            if q.lower() not in seen:
                seen.add(q.lower())
                out.append({"q": q, "lens": lens, "subject": subject})
                break
    for subject in subjects[1:]:
        if len(out) >= limit:
            break
        q = f"{subject} {_LENS_WORDS[lenses[0]]}".strip()
        if q.lower() not in seen:
            seen.add(q.lower())
            out.append({"q": q, "lens": lenses[0], "subject": subject})
    return out[:limit]


# --- transport: live API behind the guards, or recorded fixtures ------------------

class Budget:
    """Units spent this run and the reason a step was skipped."""

    def __init__(self, cap: int = RUN_UNIT_CAP, ledger=None):
        self.cap = cap
        self.spent = 0
        self.calls = 0
        self.ledger = ledger
        self.stopped: str | None = None

    def allow(self, units: int) -> bool:
        if self.stopped:
            return False
        if self.spent + units > self.cap:
            self.stopped = f"this run's cap of {self.cap} YouTube units would be exceeded"
            return False
        return True

    def charge(self, units: int) -> None:
        self.spent += units
        self.calls += 1
        if self.ledger:
            self.ledger(units)


def load_fixtures(path: str = FIXTURE_FILE) -> dict:
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def fixture_http(fixtures: dict):
    """An ``http(endpoint, params)`` that answers from recorded responses."""
    def http(endpoint: str, params: dict) -> dict:
        if endpoint == "search":
            return fixtures.get("search", {}).get(params.get("q", "").lower()) \
                or fixtures.get("search", {}).get("*") or {"items": []}
        if endpoint == "channels":
            ids = params.get("id", "").split(",")
            return {"items": [fixtures["channels"][i] for i in ids if i in fixtures["channels"]]}
        if endpoint == "playlistItems":
            return fixtures.get("playlistItems", {}).get(params.get("playlistId"), {"items": []})
        if endpoint == "videos":
            ids = params.get("id", "").split(",")
            return {"items": [fixtures["videos"][i] for i in ids if i in fixtures["videos"]]}
        return {"items": []}
    return http


def live_http(key: str, deadline: float):
    from .channel_context import HTTP_TIMEOUT_SECONDS, YouTubeError, youtube_get

    def http(endpoint: str, params: dict) -> dict:
        left = deadline - time.monotonic()
        if left <= 0.5:
            raise YouTubeError("skipped", "the discovery time budget ran out")
        return youtube_get(endpoint, params, key, min(HTTP_TIMEOUT_SECONDS, left))
    return http


def _duration(value) -> int | None:
    from .channel_context import parse_duration

    return parse_duration(value)


def fetch_references(queries: list[dict], http, budget: Budget, *,
                     exclude: set[str] | None = None) -> dict:
    """search.list -> group by channel -> channels.list -> latest uploads.
    Returns {"creators": [...], "steps": [...]} and never raises on a refused
    or skipped step: the step is recorded instead."""
    from .channel_context import YouTubeError

    exclude = {e for e in (exclude or set()) if e}
    steps: list[dict] = []
    hits: dict[str, list[dict]] = collections.defaultdict(list)
    for query in queries[:MAX_SEARCHES]:
        if not budget.allow(UNITS_PER_SEARCH):
            steps.append({"step": "search", "q": query["q"], "status": "skipped",
                          "detail": budget.stopped})
            break
        try:
            data = http("search", {"part": "snippet", "q": query["q"], "type": "video",
                                   "maxResults": str(SEARCH_RESULTS),
                                   "relevanceLanguage": "en", "safeSearch": "moderate"})
        except YouTubeError as exc:
            steps.append({"step": "search", "q": query["q"], "status": exc.status,
                          "detail": exc.detail})
            break
        budget.charge(UNITS_PER_SEARCH)
        items = data.get("items") or []
        steps.append({"step": "search", "q": query["q"], "status": "ok", "items": len(items)})
        for item in items:
            sn = item.get("snippet") or {}
            cid = sn.get("channelId")
            vid = (item.get("id") or {}).get("videoId")
            if cid and vid and cid not in exclude:
                hits[cid].append({"video_id": vid, "title": _clean(sn.get("title")),
                                  "query": query["q"], "lens": query["lens"]})
    ranked = sorted(hits, key=lambda c: -len(hits[c]))[:MAX_CREATORS]
    creators: list[dict] = []
    if not ranked:
        return {"creators": [], "steps": steps}
    if not budget.allow(1):
        steps.append({"step": "channels", "status": "skipped", "detail": budget.stopped})
        return {"creators": [], "steps": steps}
    try:
        meta = http("channels", {"part": "snippet,statistics,contentDetails",
                                 "id": ",".join(ranked)})
        budget.charge(1)
    except YouTubeError as exc:
        steps.append({"step": "channels", "status": exc.status, "detail": exc.detail})
        return {"creators": [], "steps": steps}
    by_id = {i.get("id"): i for i in meta.get("items") or []}
    steps.append({"step": "channels", "status": "ok", "items": len(by_id)})
    for cid in ranked:
        item = by_id.get(cid)
        if not item:
            continue
        sn = item.get("snippet") or {}
        stats = item.get("statistics") or {}
        uploads = ((item.get("contentDetails") or {}).get("relatedPlaylists") or {}).get("uploads")
        creator = {"external_id": cid, "display_name": _clean(sn.get("title"), 100),
                   "source_url": f"https://www.youtube.com/channel/{cid}",
                   "description": _clean(sn.get("description"), 300),
                   "subscriber_count": int(stats["subscriberCount"])
                   if str(stats.get("subscriberCount") or "").isdigit()
                   and not stats.get("hiddenSubscriberCount") else None,
                   "matched": hits[cid][:5], "videos": []}
        if uploads and budget.allow(2):
            try:
                listing = http("playlistItems", {"part": "contentDetails", "playlistId": uploads,
                                                 "maxResults": str(VIDEOS_PER_CREATOR)})
                budget.charge(1)
                ids = [((i.get("contentDetails") or {}).get("videoId"))
                       for i in listing.get("items") or []]
                ids = [i for i in ids if i]
                if ids:
                    detail = http("videos", {"part": "snippet,statistics,contentDetails",
                                             "id": ",".join(ids)})
                    budget.charge(1)
                    creator["videos"] = [_video(v) for v in detail.get("items") or []]
                steps.append({"step": "uploads", "channel": cid, "status": "ok",
                              "items": len(creator["videos"])})
            except YouTubeError as exc:
                steps.append({"step": "uploads", "channel": cid, "status": exc.status,
                              "detail": exc.detail})
        elif uploads:
            steps.append({"step": "uploads", "channel": cid, "status": "skipped",
                          "detail": budget.stopped})
        creators.append(creator)
    return {"creators": creators, "steps": steps}


def _video(item: dict) -> dict:
    sn = item.get("snippet") or {}
    stats = item.get("statistics") or {}
    views = stats.get("viewCount")
    thumbs = sn.get("thumbnails") or {}
    thumb = next(((thumbs.get(s) or {}).get("url") for s in ("medium", "high", "default")
                  if (thumbs.get(s) or {}).get("url")), None)
    vid = item.get("id")
    return {"id": vid, "title": _clean(sn.get("title"), 140),
            "published_at": sn.get("publishedAt"),
            "duration_seconds": _duration((item.get("contentDetails") or {}).get("duration")),
            "views": int(views) if str(views or "").isdigit() else None,
            "thumbnail_url": thumb, "url": f"https://www.youtube.com/watch?v={vid}"}


# --- the editorial profile (pure) -----------------------------------------------------

_STOP = set("a an and are as at be but by can do for from has have how i if in into is it "
            "its my of on or so than that the this to was we what when why with you your "
            "vs new just video videos ever every".split())
_HUMOR = re.compile(r"\b(funny|fail\w*|roast\w*|prank\w*|chaos|chaotic|cursed|ruin\w*|"
                    r"disaster|ridiculous|stupid|dumb|worst|weird\w*|insane|accidentally|badly|useless|broke|breaks|"
                    r"tried|regret|oops|meme\w*|lol)\b|😂|🤣|💀", re.I)
_FIRST_PERSON = re.compile(r"^(i|i'm|i've|we|my)\b", re.I)
_NUMBER = re.compile(r"\b\d+\b")
_CAPS = re.compile(r"\b[A-Z]{3,}\b")
_BRACKET = re.compile(r"[\(\[].+?[\)\]]")
_CHALLENGE = re.compile(r"\b(\d+ (?:hours?|days?|minutes?|seconds?)|challenge|until|only "
                        r"using|without|for a (?:day|week))\b", re.I)
_CURIOSITY = re.compile(r"\b(this|nobody|secret|hidden|actually|truth|never|why)\b", re.I)


def _terms(text: str) -> list[str]:
    words = re.findall(r"[a-z0-9][a-z0-9+#]*", text.lower())
    return [w for w in words if len(w) >= 3 and w not in _STOP and not w.isdigit()]


def _ref(v: dict) -> dict:
    return {"id": v.get("id"), "title": v.get("title"), "url": v.get("url"),
            "views": v.get("views"), "published_at": v.get("published_at")}


def _claim(text: str, videos: list[dict], total: int, **extra) -> dict:
    return {"claim": text, "count": len(videos), "of": total,
            "evidence": [_ref(v) for v in videos[:4]], **extra}


def _relative(videos: list[dict], now: datetime.datetime) -> list[dict]:
    """Views per day relative to this channel's own median, for videos at
    least two days old with a public count."""
    rated = []
    for v in videos:
        try:
            pub = datetime.datetime.fromisoformat(str(v.get("published_at")).replace("Z", "+00:00"))
        except ValueError:
            continue
        age = (now - pub).total_seconds() / 86400
        if isinstance(v.get("views"), int) and age >= 2:
            rated.append({**v, "views_per_day": v["views"] / age, "age_days": round(age, 1)})
    if len(rated) < 3:
        return []
    med = statistics.median(r["views_per_day"] for r in rated)
    for r in rated:
        r["relative"] = round(r["views_per_day"] / med, 2) if med else None
    return sorted(rated, key=lambda r: -(r["relative"] or 0))


def editorial_profile(creator: dict, *, now: datetime.datetime | None = None,
                      persona_terms: set[str] | None = None) -> dict:
    from . import playbook

    now = now or _now()
    videos = [v for v in creator.get("videos") or [] if v.get("title")]
    total = len(videos)
    out: dict = {"sampled_videos": total, "caveats": list(CAVEATS), "claims": {}}
    if not total:
        out["exploratory"] = True
        out["unavailable"] = "no public uploads were retrieved for this channel"
        return out
    claims = out["claims"]

    # Topic selection: recurring subject words, with the videos behind each.
    by_term: dict[str, list[dict]] = collections.defaultdict(list)
    for v in videos:
        for t in dict.fromkeys(_terms(v["title"])):
            by_term[t].append(v)
    recurring = sorted(((t, vs) for t, vs in by_term.items() if len(vs) >= 2),
                       key=lambda tv: -len(tv[1]))[:5]
    claims["topic_selection"] = [
        _claim(f"Returns to “{t}” in {len(vs)} of {total} recent titles", vs, total, term=t)
        for t, vs in recurring] or [
        _claim("No subject word repeats across recent titles: topics vary video to video",
               videos[:3], total)]
    if persona_terms:
        overlap = [t for t, _ in recurring if t in persona_terms]
        if overlap:
            out["overlap_with_you"] = overlap

    # Premise patterns: the playbook archetypes read from titles (labelled guess).
    arche: dict[str, list[dict]] = collections.defaultdict(list)
    for v in videos:
        code = playbook.archetype_of({"title": v["title"]})
        arche[code or "UNCLASSIFIED"].append(v)
    claims["premise_patterns"] = [
        _claim(f"{(playbook.ARCHETYPES.get(c) or {}).get('name', 'No clear premise type')}: "
               f"{len(vs)} of {total} titles (read from the title only)", vs, total,
               archetype=c if c in playbook.ARCHETYPES else None)
        for c, vs in sorted(arche.items(), key=lambda kv: (kv[0] == "UNCLASSIFIED", -len(kv[1])))[:4]]

    # Humour signals in titles.
    funny = [v for v in videos if _HUMOR.search(v["title"])]
    claims["humor"] = [_claim(
        f"{len(funny)} of {total} titles carry a humour or mishap signal "
        "(words like 'fail', 'cursed', 'accidentally')" if funny else
        "No humour signal in the titles; on-screen humour cannot be seen from metadata",
        funny or videos[:2], total, signal=bool(funny))]

    # Formats: length mix and cadence.
    durs = [v for v in videos if isinstance(v.get("duration_seconds"), int)]
    buckets = collections.OrderedDict((("Shorts (up to 1 min)", []), ("Up to 3 min", []),
                                       ("3-8 min", []), ("8-15 min", []), ("15+ min", [])))
    for v in durs:
        d = v["duration_seconds"]
        key = ("Shorts (up to 1 min)" if d <= 60 else "Up to 3 min" if d <= 180 else
               "3-8 min" if d <= 480 else "8-15 min" if d <= 900 else "15+ min")
        buckets[key].append(v)
    claims["formats"] = [_claim(f"{k}: {len(vs)} of {len(durs)} uploads", vs, len(durs), bucket=k)
                         for k, vs in buckets.items() if vs]
    dates = sorted((v["published_at"] for v in videos if v.get("published_at")), reverse=True)
    if len(dates) >= 3:
        parsed = [datetime.datetime.fromisoformat(d.replace("Z", "+00:00")) for d in dates]
        gaps = [(parsed[i] - parsed[i + 1]).total_seconds() / 86400 for i in range(len(parsed) - 1)]
        out["cadence_days"] = round(statistics.median(gaps), 1)
        claims["formats"].append(_claim(f"Publishes about every {out['cadence_days']} days "
                                        f"(median gap over {len(dates)} uploads)", videos[:2], total))

    # Title patterns: structure only.
    pats = (("Question titles", lambda t: t.rstrip().endswith("?")),
            ("First-person framing ('I ...')", lambda t: bool(_FIRST_PERSON.search(t))),
            ("A number in the title", lambda t: bool(_NUMBER.search(t))),
            ("An ALL-CAPS word for emphasis", lambda t: bool(_CAPS.search(t))),
            ("A bracketed qualifier", lambda t: bool(_BRACKET.search(t))),
            ("A 'vs' comparison", lambda t: bool(re.search(r"\bvs\.?\b|versus", t, re.I))))
    tp = []
    for name, test in pats:
        vs = [v for v in videos if test(v["title"])]
        if vs:
            tp.append(_claim(f"{name}: {len(vs)} of {total}", vs, total, pattern=name))
    lens = [len(v["title"]) for v in videos]
    tp.append(_claim(f"Median title length: {int(statistics.median(lens))} characters",
                     videos[:2], total))
    claims["title_patterns"] = sorted(tp, key=lambda c: -c["count"])

    # Hooks, from title framing only.
    hooks = []
    for name, rx in (("Challenge or constraint framing", _CHALLENGE),
                     ("Curiosity-gap wording ('this', 'nobody', 'actually')", _CURIOSITY)):
        vs = [v for v in videos if rx.search(v["title"])]
        if vs:
            hooks.append(_claim(f"{name}: {len(vs)} of {total} titles", vs, total))
    claims["hooks"] = hooks or [_claim("No consistent hook framing visible in titles",
                                       videos[:2], total)]

    # Thumbnails: official URLs only, nothing analysed.
    thumbs = [v for v in videos if v.get("thumbnail_url")]
    claims["thumbnail_composition"] = [_claim(
        "Composition unknown: thumbnails are not analysed; official thumbnail URLs are "
        f"listed for {len(thumbs)} of {total} videos so you can look yourself",
        thumbs, total, analysed=False)]

    # Production complexity, labelled heuristic.
    eff: dict[str, list[dict]] = collections.defaultdict(list)
    for v in videos:
        eff[playbook.estimate_effort({"title": v["title"]})["effort"]].append(v)
    long_ones = [v for v in durs if v["duration_seconds"] > 900]
    pc = [_claim(f"Looks {k} to produce (heuristic from title and premise type): "
                 f"{len(vs)} of {total}", vs, total, effort=k)
          for k, vs in sorted(eff.items(), key=lambda kv: -len(kv[1]))]
    if long_ones:
        pc.append(_claim(f"{len(long_ones)} uploads run over 15 minutes: more editing per video",
                         long_ones, total))
    claims["production_complexity"] = pc

    # Ordinary and weaker videos, against the channel's own median.
    rel = _relative(videos, now)
    if rel:
        top = [r for r in rel if (r["relative"] or 0) >= 1.5][:3]
        ordinary = [r for r in rel if 0.67 <= (r["relative"] or 0) < 1.5][:3]
        weak = [r for r in reversed(rel) if (r["relative"] or 0) < 0.67][:3]
        out["performance_context"] = {
            "note": CAVEATS[0], "sampled": len(rel),
            "above_median": [{**_ref(r), "relative": r["relative"]} for r in top],
            "ordinary": [{**_ref(r), "relative": r["relative"]} for r in ordinary],
            "below_median": [{**_ref(r), "relative": r["relative"]} for r in weak]}
    else:
        out["performance_context"] = {"note": "fewer than three dated public view counts; "
                                              "no comparison is made", "sampled": 0}
    out["principles"] = principles(claims, total)
    out["exploratory"] = total < 6
    return out


def principles(claims: dict, total: int) -> list[dict]:
    """Transferable, paraphrased lessons, each tied to the claim behind it."""
    out = []

    def find(section, key, value):
        return next((c for c in claims.get(section) or [] if c.get(key) == value), None)

    q = find("title_patterns", "pattern", "Question titles")
    if q and q["count"] >= max(2, total // 4):
        out.append({"principle": "Package the video as the question it answers",
                    "from": q["claim"], "evidence": q["evidence"][:3]})
    fp = find("title_patterns", "pattern", "First-person framing ('I ...')")
    if fp and fp["count"] >= max(2, total // 4):
        out.append({"principle": "Put the creator inside the premise: they do the thing, on screen",
                    "from": fp["claim"], "evidence": fp["evidence"][:3]})
    humor = (claims.get("humor") or [{}])[0]
    if humor.get("signal") and humor["count"] >= max(2, total // 5):
        out.append({"principle": "Let things go wrong on purpose: the mishap is part of the payoff",
                    "from": humor["claim"], "evidence": humor["evidence"][:3]})
    for c in claims.get("hooks") or []:
        if c["claim"].startswith("Challenge") and c["count"] >= 2:
            out.append({"principle": "A visible constraint (a timer, a limit, one tool only) makes "
                                     "the premise instantly clear", "from": c["claim"],
                        "evidence": c["evidence"][:3]})
    for c in (claims.get("premise_patterns") or [])[:1]:
        if c.get("archetype"):
            out.append({"principle": f"One dependable premise type "
                                     f"({c['claim'].split(':')[0].lower()}) gives the channel a "
                                     "recognisable shape", "from": c["claim"],
                        "evidence": c["evidence"][:3], "archetype": c["archetype"]})
    return out[:5]


# --- storage and the API surface ---------------------------------------------------------

_COLS = ("id, external_id, platform, display_name, source_url, niche, discovered_by, videos, "
         "profile, origin, status, fetched_at, updated_at")


def _row(r) -> dict:
    return {"id": str(r[0]), "external_id": r[1], "platform": r[2], "display_name": r[3],
            "source_url": r[4], "niche": r[5], "discovered_by": _as_dict(r[6]),
            "videos": _as_list(r[7]), "profile": _as_dict(r[8]), "origin": r[9], "status": r[10],
            "fetched_at": r[11].isoformat() if hasattr(r[11], "isoformat") else r[11],
            "updated_at": r[12].isoformat() if hasattr(r[12], "isoformat") else r[12]}


def list_profiles(channel_id: str, include_dismissed: bool = False) -> list[dict]:
    try:
        rows = db.read(f"SELECT {_COLS} FROM competitor_profiles WHERE channel_id = %s "
                       + ("" if include_dismissed else "AND status = 'active' ")
                       + "ORDER BY updated_at DESC LIMIT 20", (channel_id,))
    except Exception:  # noqa: BLE001 - before migration 0088
        return []
    return [_row(r) for r in rows]


def _store(channel_id: str, creator: dict, profile: dict, origin: str, query: dict) -> None:
    with db.session() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "INSERT INTO competitor_profiles (channel_id, external_id, display_name, "
                "source_url, niche, discovered_by, videos, profile, origin, fetched_at) "
                "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,now()) ON CONFLICT (channel_id, platform, "
                "external_id) DO UPDATE SET display_name = EXCLUDED.display_name, "
                "videos = EXCLUDED.videos, profile = EXCLUDED.profile, "
                "discovered_by = EXCLUDED.discovered_by, origin = EXCLUDED.origin, "
                "niche = EXCLUDED.niche, fetched_at = now(), updated_at = now()",
                (channel_id, creator["external_id"], creator.get("display_name"),
                 creator.get("source_url"), query.get("lens"),
                 json.dumps({"queries": sorted({m["query"] for m in creator.get("matched") or []}),
                             "lens": query.get("lens"),
                             "matched_videos": creator.get("matched") or [],
                             "subscriber_count": creator.get("subscriber_count"),
                             "description": creator.get("description")}),
                 json.dumps(creator.get("videos") or []), json.dumps(profile), origin))


def _fixtures_allowed() -> bool:
    from .config import settings

    return bool(settings.dev_auth_enabled) or os.environ.get("COMPETITOR_FIXTURES") == "1"


def discover(user: dict, channel_id: str, mode: str = "live", *, http=None) -> dict:
    """Find and profile reference creators. ``mode``: live (YouTube Data API
    behind the guards) or fixture (recorded responses; development stacks
    only). Returns {status, origin, steps, units, calls, profiles}."""
    from . import creators, persona
    from .keys import resolve

    if mode not in ("live", "fixture"):
        raise HTTPException(422, "mode must be live or fixture")
    brief = persona.creative_brief(channel_id)
    interests = brief.get("interests") or []
    if not interests:
        raise HTTPException(422, "tell ClipDesk what the channel is about first (persona)")
    queries = discovery_queries(interests, brief.get("personality"))
    own = db.read("SELECT resolved_id FROM creator_channels WHERE id = %s", (channel_id,))
    exclude = {own[0][0]} if own and own[0][0] else set()
    if mode == "fixture":
        if http is None and not _fixtures_allowed():
            raise HTTPException(403, "recorded fixtures are only available on development stacks")
        http = http or fixture_http(load_fixtures())
        budget = Budget(ledger=None)
        origin = "fixture"
    else:
        from . import connectors

        key = resolve("youtube")
        if not key and http is None:
            return {"status": "not_configured", "origin": "youtube_api",
                    "detail": "no YouTube Data API key is configured; nothing was fetched",
                    "steps": [], "units": 0, "calls": 0, "queries": queries,
                    "profiles": list_profiles(channel_id)}
        if http is None and connectors.youtube_block(key):
            return {"status": "quota_exhausted", "origin": "youtube_api",
                    "detail": "the YouTube quota is used up for today; nothing was fetched",
                    "steps": [], "units": 0, "calls": 0, "queries": queries,
                    "profiles": list_profiles(channel_id)}
        used = creators._youtube_units_today()
        if used is not None and used + RUN_UNIT_CAP > creators.YOUTUBE_REFRESH_BUDGET_UNITS:
            return {"status": "quota_budget_reached", "origin": "youtube_api",
                    "detail": f"today's YouTube budget ({creators.YOUTUBE_REFRESH_BUDGET_UNITS} "
                              "units) would be exceeded; try tomorrow",
                    "steps": [], "units": 0, "calls": 0, "queries": queries,
                    "profiles": list_profiles(channel_id)}
        http = http or live_http(key, time.monotonic() + RUN_BUDGET_SECONDS)
        budget = Budget(ledger=creators._record_youtube_units)
        origin = "youtube_api"
    result = fetch_references(queries, http, budget, exclude=exclude)
    pterms = set()
    for i in interests:
        pterms |= set(_terms(i))
    stored = 0
    for creator in result["creators"]:
        profile = editorial_profile(creator, persona_terms=pterms)
        q = next((x for x in queries if x["q"] in {m["query"] for m in creator["matched"]}),
                 queries[0])
        _store(channel_id, creator, profile, origin, q)
        stored += 1
    status = "ok" if stored else ("no_results" if all(s.get("status") == "ok"
                                                      for s in result["steps"]) else "partial")
    if stored:
        try:
            from . import playbook

            playbook.build_and_store(channel_id, user.get("id"))
        except Exception:  # noqa: BLE001 - the playbook is rebuilt on its next read
            pass
    return {"status": status, "origin": origin, "steps": result["steps"],
            "units": budget.spent, "calls": budget.calls, "queries": queries,
            "detail": budget.stopped, "profiles": list_profiles(channel_id)}


def dismiss(channel_id: str, profile_id: str, restore: bool = False) -> dict:
    db.write_one("UPDATE competitor_profiles SET status = %s, updated_at = now() "
                 "WHERE id = %s AND channel_id = %s",
                 ("active" if restore else "dismissed", profile_id, channel_id))
    return {"profiles": list_profiles(channel_id)}


def view(channel_id: str) -> dict:
    profiles = list_profiles(channel_id)
    return {"profiles": profiles, "caveats": list(CAVEATS),
            "origins": sorted({p["origin"] for p in profiles}),
            "limits": {"max_searches": MAX_SEARCHES, "max_creators": MAX_CREATORS,
                       "unit_cap": RUN_UNIT_CAP}}


def summary_for_playbook(profiles: list[dict]) -> list[dict]:
    """Principles across all active reference creators, with their sources."""
    out = []
    for p in profiles:
        for pr in (p.get("profile") or {}).get("principles") or []:
            out.append({**pr, "creator": p.get("display_name"), "creator_id": p.get("id"),
                        "origin": p.get("origin")})
    return out
