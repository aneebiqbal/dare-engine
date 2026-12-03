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


# --- relevance to the channel ------------------------------------------------
# A phrase that recurs across popular uploads is not automatically a topic for
# THIS channel. Observed for the niche "video editing" (2026-12-03): YouTube's
# most viewed recent uploads for "edit" are fan edits and Hindi how-to Shorts,
# and the raw phrases were "Edit Gta", "Edit Love", "Kaise Banaye" and
# "Ai Video Kaise". Four deterministic rules keep only phrases that name a
# subject this channel can make a video about:
#   1. filler: multilingual glue words ("kaise", "banaye", "kya", "hai"),
#      platform words ("video", "viral", "shorts", "status") and the genre
#      suffix "edit" carry no subject; a phrase may not start or end on one,
#      and one made only of them is dropped;
#   2. relevance: the phrase shares a (stemmed) word with the channel's niche,
#      pillars or interests, or most of the videos using it are about the
#      seed subject itself (a title says "editing", "editor", "edit like a
#      pro", not "GTA 6 Edit");
#   3. genre: fan-edit/meme uploads (song + "(Slowed)", #edit #fyp, emoji
#      walls) are penalised, and dropped for an educational channel;
#   4. ranking: the view-velocity score is multiplied by the relevance.

FILLER = frozenset("""
kaise kese kaisa kaisi banaye banaen banate banana banao bnaye banta bane kare karo karen
karna karte kya kyu kyun kyon hai hain ho tha thi ka ki ke ko se me mein mai par aur ek bhi
wala wali wale waala sabse naya nayi apna apne apni hindi urdu tamil telugu bangla bengali
marathi punjabi kannada malayalam gujarati bhojpuri
video videos vid vids viral shorts short reel reels status trending trend fyp foryou
foryoupage youtube yt subscribe edit edits edited song songs slowed reverb lyrics lyric
remix phonk meme memes funny whatsapp instagram tiktok
como hacer para fazer faire comment
pro free beginner beginners complete ultimate easy simple secret secrets hack hacks insane
amazing perfect real actually really everything nobody people way ways thing things stop
start using use like vs versus better faster ever need needs want know
""".split())

# Hashtags that mark fan-edit / meme uploads, not a subject.
_GENRE_TAGS = frozenset({"edit", "edits", "fyp", "foryou", "foryoupage", "viral",
                         "trending", "meme", "memes", "status", "aesthetic", "phonk",
                         "slowed", "reverb", "shortsfeed", "viralshort", "viralvideo",
                         "explore", "fypシ", "rek", "rec"})
# Song credits of a music edit ("Song - Love me not", "(Slowed)"): the genre.
_EDIT_SONG = re.compile(r"\bslowed\b|\breverb\b|\bsped up\b|\bnightcore\b|"
                        r"\bsong\s*[-:–—]", re.I)
# Music-video markers: not a fan edit, but not a subject for a trend either.
_MUSIC = re.compile(r"\bft\.|\bfeat\.|\bofficial (?:music |lyric )?video\b|"
                    r"\blyric video\b|\(live\b|\bcover\)", re.I)
_EMOJI = re.compile("[\U0001F300-\U0001FAFF☀-➿❤❣]")
# "edit" is the subject (a how-to) after these words or before these words;
# anywhere else it is the fan-edit genre suffix ("GTA 6 Edit").
_EDIT_VERB_BEFORE = frozenset({"to", "how", "i", "you", "we", "can", "and", "or", "will",
                               "should", "fast", "quickly", "ai"})
_EDIT_VERB_AFTER = frozenset({"like", "your", "my", "a", "the", "video", "videos", "in",
                              "with", "faster", "footage", "photos", "clips", "this", "on",
                              "audio", "podcasts", "youtube", "reels", "shorts", "vlogs",
                              "tips", "tricks", "workflow", "settings", "tutorial", "course",
                              "breakdown", "mode", "page", "panel", "tools"})
# Persona/format words that make a channel educational (teaching, testing or
# explaining). Matched as word stems in the channel's own description.
_EDUCATIONAL = re.compile(
    r"\b(tutorial|teach|learn|educat|explain|how[ -]to|course|lesson|screen ?record|"
    r"walkthrough|guide|tips|review|test|tool|skill|beginner|workflow|productiv|"
    r"edit(ing|or)|coding|programm|design|financ|science|history|analysis|breakdown)",
    re.I)
MIN_SUPPORT = 0.34       # share of a phrase's videos that must be about the seed,
MIN_SUPPORTED = 2        # or this many of its videos (titles that name the seed)
MIN_UNCONFIRMED = 3      # clean results needed when no title names the seed
UNCONFIRMED_RELEVANCE = 0.4
MIN_RELEVANCE = 0.25


def stem(word: str) -> str:
    """A small deterministic English stemmer: editing/editor/edits/edited ->
    edit, thumbnails -> thumbnail, tutorials -> tutorial. Consistency, not
    linguistics: the same word always maps to the same stem."""
    w = word.lower().strip("'")
    if len(w) <= 3:
        return w
    if w.endswith("ies") and len(w) > 4:
        w = w[:-3] + "y"
    elif w.endswith("es") and w[:-2].endswith(("sh", "ch", "x", "z", "ss")):
        w = w[:-2]
    elif w.endswith("s") and not w.endswith(("ss", "us", "is")):
        w = w[:-1]
    for suffix in ("ing", "ers", "ors", "er", "or", "ed"):
        if suffix in ("or", "ors") and not w[:-len(suffix)].endswith("t"):
            continue  # editor/creator/animator, but not color or minor
        if w.endswith(suffix) and len(w) - len(suffix) >= 3:
            base = w[:-len(suffix)]
            if len(base) >= 4 and base[-1] == base[-2] and base[-1] not in "aeiouls":
                base = base[:-1]  # "cutting" -> "cut"
            return base
    return w


def _is_content(word: str) -> bool:
    return (word not in STOPWORDS and word not in FILLER and not word.isdigit()
            and len(word) >= 2)


def content_stems(text: str) -> set[str]:
    """Stems of the subject words of free text (filler and stopwords removed)."""
    return {stem(w) for w in _words(text) if _is_content(w)}


def looks_educational(text: str) -> bool:
    return bool(_EDUCATIONAL.search(text or ""))


def _unwrap(value):
    """Wizard-saved fields carry provenance ({"value": ..., "provenance": ...});
    reading them as plain strings silently dropped the channel's own niche."""
    if isinstance(value, dict) and "value" in value:
        return value.get("value")
    return value


def _plain_brief(brief: dict) -> tuple[dict, dict]:
    persona = {k: _unwrap(v) for k, v in (brief.get("persona") or {}).items()}
    strategy = {k: _unwrap(v) for k, v in (brief.get("strategy") or {}).items()}
    # The strategy wizard stores "primary_niche" and "pillars".
    if not persona.get("niche") and isinstance(strategy.get("primary_niche"), str):
        persona["niche"] = strategy["primary_niche"]
    if not strategy.get("content_pillars") and isinstance(strategy.get("pillars"), list):
        strategy["content_pillars"] = strategy["pillars"]
    return persona, strategy


def context_for(brief: dict, interests: list[str]) -> dict:
    """What the channel is about, for relevance: stemmed subject words of its
    niche, pillars and active interests, and whether it is educational (its
    niche, format, audience or point of view teach, test or explain)."""
    persona, strategy = _plain_brief(brief)
    subject: list[str] = []
    for value in (persona.get("niche"), *(brief.get("niches") or []),
                  *(persona.get("content_pillars") or []),
                  *(strategy.get("content_pillars") or []), *(interests or [])):
        if isinstance(value, str) and value.strip():
            subject.append(value)
    describe = " ".join(str(v) for v in (
        persona.get("niche"), persona.get("format"), persona.get("audience"),
        persona.get("point_of_view"), persona.get("positioning"), persona.get("goal"),
        strategy.get("positioning"), " ".join(subject)) if v)
    terms: set[str] = set()
    for value in subject:
        terms |= content_stems(value)
    return {"terms": sorted(terms), "educational": looks_educational(describe)}


def _default_context(seeds: list[str]) -> dict:
    terms: set[str] = set()
    for seed in seeds:
        terms |= content_stems(seed)
    return {"terms": sorted(terms), "educational": looks_educational(" ".join(seeds))}


def _edit_is_genre(words: list[str], i: int) -> bool:
    before = words[i - 1] if i > 0 else ""
    after = words[i + 1] if i + 1 < len(words) else ""
    return not (before in _EDIT_VERB_BEFORE or after in _EDIT_VERB_AFTER)


def title_profile(title: str, seed_terms: set[str]) -> dict:
    """``{"seed": bool, "genre": bool}`` for one title.

    ``seed``: the title is about the seed subject, i.e. it carries a seed
    stem in a non-genre use ("Video Editing", "editor", "Edit like a PRO";
    not the "Edit" of "GTA 6 Edit" or a #edit hashtag).
    ``genre``: a fan-edit/meme upload: a bare "Edit"/"Edits" suffix or an
    edit's song credit ("Song - ...", "(Slowed)"), or two or more of: genre
    hashtags, many hashtags, music-video markers, an emoji wall.
    ``marks``: the number of such markers (0 = a clean title)."""
    raw = html.unescape(title or "")
    words = _words(raw)
    genre_edit = any(w in ("edit", "edits") and _edit_is_genre(words, i)
                     for i, w in enumerate(words))
    stems = set()
    for i, w in enumerate(words):
        if w in ("edit", "edits") and _edit_is_genre(words, i):
            continue
        if w in STOPWORDS or w.isdigit():
            continue
        stems.add(stem(w))
    tags = [t.lower() for t in re.findall(r"#([^\s#]+)", raw)]
    markers = 0
    markers += any(t in _GENRE_TAGS for t in tags)
    markers += len(tags) >= 5
    markers += 2 * bool(_EDIT_SONG.search(raw))
    markers += bool(_MUSIC.search(raw))
    markers += 2 * genre_edit   # "GTA 6 Edit": the genre named outright
    markers += len(_EMOJI.findall(raw)) >= 2
    return {"seed": bool(stems & seed_terms), "genre": markers >= 2, "marks": markers}


def _relevance(phrase: str, vids: list[dict], seed_stems: set[str], ctx_terms: set[str],
               educational: bool, channels: int) -> tuple[float, str]:
    """(relevance 0..1, reason). 0 means dropped; the reason says why.

    Tiers: a word shared with the channel (1.0); the phrase's videos name the
    seed subject in their titles (0.5-1.0); otherwise only a phrase that
    recurs in at least ``MIN_UNCONFIRMED`` clean results (no fan-edit, song or
    hashtag markers at all) from
    two or more sources is kept, at ``UNCONFIRMED_RELEVANCE`` ("air fryer
    recall" for "cooking": the search found it, no title says "cooking")."""
    tokens = phrase.split()
    if tokens[0] in FILLER or tokens[-1] in FILLER:
        return 0.0, "fragment (starts or ends on a filler word)"
    content = {stem(t) for t in tokens if _is_content(t)}
    if not content:
        return 0.0, "filler only"
    if content <= seed_stems:
        return 0.0, "restates the niche"
    n = len(vids)
    supported = sum(1 for v in vids if v.get("_seed"))
    genre = sum(1 for v in vids if v.get("_genre"))
    support, genre_share = supported / n, genre / n
    if educational and genre_share >= 0.5:
        return 0.0, "fan-edit/meme uploads (channel is educational)"
    if content & ctx_terms:
        relevance, why = 1.0, "shares a word with the channel's niche or interests"
    elif supported >= MIN_SUPPORTED or (supported and support >= MIN_SUPPORT):
        relevance = 0.5 + 0.5 * support
        why = (f"{supported} of {n} videos using it name "
               f"{', '.join(sorted(seed_stems)[:3])} in the title")
    elif (n >= MIN_UNCONFIRMED and channels >= 2
          and not any(v.get("_marks") for v in vids)):
        relevance = UNCONFIRMED_RELEVANCE
        why = "recurs in results for the channel's niche; no title names it (weaker match)"
    else:
        return 0.0, "off-topic for this channel (no shared word, no title names the niche)"
    if genre_share:
        relevance *= (1 - genre_share) if educational else (1 - 0.4 * genre_share)
    if relevance < MIN_RELEVANCE:
        return 0.0, "too weakly related"
    return round(relevance, 2), why


def rank(videos: list[dict], seeds: list[str], existing: set[str],
         now: datetime.datetime | None = None, limit: int = MAX_TOPICS,
         context: dict | None = None, diagnostics: dict | None = None) -> list[dict]:
    """Pure ranking over fetched videos. ``videos`` items carry ``title``,
    ``url``, ``channel``, ``views`` and ``published_at``. Deterministic.

    ``context`` (from ``context_for``) says what the channel is about; without
    it the seeds stand in. ``diagnostics``, when given, receives the phrases
    that were dropped for relevance and why (``filtered``)."""
    now = now or datetime.datetime.now(datetime.timezone.utc)
    context = context or _default_context(seeds)
    seed_terms = set()
    for s in seeds:
        seed_terms |= content_stems(s)
    seed_stems = seed_terms
    ctx_terms = set(context.get("terms") or []) | seed_terms
    educational = bool(context.get("educational"))
    by_phrase: dict[str, dict] = defaultdict(lambda: {"videos": {}, "channels": set()})
    for v in videos:
        velocity = (v.get("views") or 0) / _age_days(v.get("published_at"), now)
        profile = title_profile(v.get("title") or "", seed_terms)
        if not profile["seed"] and v.get("description"):
            # The upload's own description (returned free with the search)
            # may name the subject when the title does not.
            profile["seed"] = title_profile(str(v["description"])[:300], seed_terms)["seed"]
        for p in phrases(v.get("title") or ""):
            # A phrase made only of the seed's own words restates the niche
            # ("sustainable living") instead of naming what is trending in it.
            if set(p.split()) <= {w for s in seeds for w in _words(s)}:
                continue
            slot = by_phrase[p]
            slot["videos"][v["url"]] = {**v, "velocity": velocity,
                                        "_seed": profile["seed"], "_genre": profile["genre"],
                                        "_marks": profile["marks"]}
            if v.get("channel"):
                slot["channels"].add(v["channel"])

    scored = []
    filtered: list[dict] = []
    for phrase, slot in by_phrase.items():
        vids = list(slot["videos"].values())
        if len(vids) < MIN_VIDEOS or len(slot["channels"]) < 2:
            continue
        if phrase in existing:
            continue
        velocity = sum(v["velocity"] for v in vids)
        # Breadth matters: three channels covering it beats one big upload.
        # Without view counts (news), coverage across sources is the signal.
        base = (math.log10(1 + velocity) + 0.8 * math.log2(1 + len(vids))) \
            * (1 + 0.35 * (len(slot["channels"]) - 1))
        relevance, why = _relevance(phrase, vids, seed_stems, ctx_terms, educational,
                                    len(slot["channels"]))
        if relevance <= 0:
            filtered.append({"phrase": phrase, "reason": why, "videos": len(vids),
                             "score": round(base, 2)})
            continue
        scored.append((base * relevance, phrase, vids, slot["channels"], relevance, why))
    scored.sort(key=lambda s: (-s[0], s[1]))
    if diagnostics is not None:
        filtered.sort(key=lambda f: (-f["score"], f["phrase"]))
        diagnostics["filtered"] = filtered[:12]
        diagnostics["educational"] = educational

    out: list[dict] = []
    taken_words: list[set[str]] = []
    for score, phrase, vids, channels, relevance, rel_why in scored:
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
            "relevance": relevance,
            "relevance_reason": rel_why,
            "videos": len(vids),
            "channels": len(channels),
            "views": views,
            "why_now": why,
            "evidence": [
                {"title": v["title"], "url": v["url"], "channel": v.get("channel"),
                 "views": v.get("views") if isinstance(v.get("views"), int) else None,
                 "published_at": v.get("published_at"),
                 "retrieved_at": v.get("retrieved_at"),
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
                "description": html.unescape(sn.get("description") or "")[:300],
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
    persona, strategy = _plain_brief(brief)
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


_sc_blocked = __import__("threading").local()


def _socialcrawl_enabled() -> bool:
    """SocialCrawl may be asked now: a key, enabled, and today's budget can
    cover a search (``socialcrawl.unavailable``; the reason is kept in
    ``_sc_blocked.info`` for the chain)."""
    from . import connectors

    if not connectors.resolve("socialcrawl"):
        return False
    try:
        from . import socialcrawl as sc

        if not sc.get_settings().get("enabled"):
            return False
        _sc_blocked.info = sc.unavailable()
        return _sc_blocked.info is None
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
    refused = len(problems)
    if "quota" in problems:
        notes.append(QUOTA_NOTE)
    elif problems:
        notes.append(problems[0].rstrip("."))
    if videos:
        _youtube_views(list(videos.values()))
    chain.append({"source": "youtube", "outcome": "ok" if videos else "empty",
                  "found": len(videos), "refused": refused,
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
# Each user's share of that allowance per Pacific day (env override). Two
# uncached clicks of three seeds: 600 units. Ledgered across processes.
TRENDING_USER_DAILY_SEARCHES = max(0, int(__import__("os").environ.get(
    "TRENDING_USER_DAILY_SEARCHES", "6") or 0))
SEARCH_UNITS = 100                    # search.list
LEDGER_PROVIDER = "youtube_trending"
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


def _give_back_search_budget(n: int) -> None:
    from . import connectors

    day = connectors.pacific_today().isoformat()
    with _guard:
        _spend[day] = max(0, _spend.get(day, 0) - n)


def reserve_user_searches(user_id: str, n: int) -> tuple[str | None, str | None]:
    """(ledger_day, refusal) for ``n`` trending searches by one user.

    Atomic across processes (``web_research.reserve_pair``): the user's daily
    share and the all-users trending allowance are reserved in one
    transaction, in YouTube units, on the Pacific quota day. ``refusal`` is a
    plain sentence when either is spent or the ledger is unreachable."""
    from . import connectors, web_research

    day = connectors.pacific_today().isoformat()
    try:
        ledger_day = web_research.reserve_pair(
            LEDGER_PROVIDER, n * SEARCH_UNITS, user_id,
            global_cap=TRENDING_DAILY_SEARCHES * SEARCH_UNITS,
            user_cap=TRENDING_USER_DAILY_SEARCHES * SEARCH_UNITS,
            day=day, global_table="provider_user_usage")
    except web_research.BudgetExhausted as exc:
        text = str(exc)
        if "your daily share" in text:
            n_s = TRENDING_USER_DAILY_SEARCHES
            return None, (f"your trending allowance for today is used up "
                          f"({n_s} YouTube search{'' if n_s == 1 else 'es'} per person "
                          "per day; resets at midnight Pacific)")
        if "usage ledger unavailable" in text:
            return None, "the usage ledger is unreachable, so no YouTube quota is spent"
        return None, ("today's YouTube allowance for trending is used up (the rest of "
                      "the quota is kept for research)")
    return ledger_day or day, None


def release_user_searches(user_id: str, n: int, day: str | None) -> None:
    """Give back searches YouTube certainly did not bill (refused requests)."""
    from . import web_research

    if n > 0:
        web_research.adjust_pair(LEDGER_PROVIDER, -n * SEARCH_UNITS, user_id, day=day,
                                 global_table="provider_user_usage")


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


def trending_for(seeds: list[str], existing: set[str], limit: int = MAX_TOPICS, *,
                 context: dict | None = None, user_id: str | None = None) -> dict:
    """Fetch (or reuse a fetch younger than CACHE_SECONDS) and rank down the
    fallback chain. Returns items plus an honest status of what ran
    (``chain``: every step, its outcome and why) and ``fetched_at``.

    ``context`` (``context_for(brief, interests)``) makes ranking relevant to
    the channel; ``user_id`` charges an uncached YouTube fetch to that user's
    daily trending share as well as the all-users allowance."""
    import time as _time

    if not seeds:
        return {"items": [], "seeds": [], "status": "no_seed",
                "detail": "Add a niche or an interest to this channel first."}
    window = cached_result(seeds)
    cached = window is not None
    if window is None:
        window = _fetch_window(seeds, user_id=user_id)
        # A window shaped by one user's spent allowance is not everyone's answer.
        if not window.get("user_limited"):
            _fetch_cache[_cache_key(seeds)] = (_time.time(), window)
        if len(_fetch_cache) > 500:
            oldest = sorted(_fetch_cache.items(), key=lambda kv: kv[1][0])[:250]
            for k, _ in oldest:
                _fetch_cache.pop(k, None)
    return _rank_window(window, seeds, existing, limit, cached=cached, context=context)


FETCH_DEADLINE = 20.0  # the whole trending fallback chain, seconds


def _fetch_window(seeds: list[str], user_id: str | None = None) -> dict:
    """The fallback chain under one hard deadline: no step may outlive it."""
    import time as _time

    from . import connectors

    with connectors.call_scope(deadline=_time.monotonic() + FETCH_DEADLINE):
        return _fetch_window_inner(seeds, user_id)


def _fetch_window_inner(seeds: list[str], user_id: str | None = None) -> dict:
    from . import connectors

    now = datetime.datetime.now(datetime.timezone.utc)
    since = (now - datetime.timedelta(days=WINDOW_DAYS)).strftime("%Y-%m-%dT%H:%M:%SZ")
    videos: dict[str, dict] = {}
    notes: list[str] = []
    chain: list[dict] = []
    source = "youtube"
    key = connectors.resolve("youtube")
    n = min(len(seeds), MAX_SEEDS)
    refusal, ledger_day, user_limited = None, None, False
    if key and not _take_search_budget(n):
        refusal = ("today's YouTube allowance for trending is used up (the rest of "
                   "the quota is kept for research)")
        detail = (f"trending may use {TRENDING_DAILY_SEARCHES} YouTube searches a day; "
                  "resets at midnight Pacific")
    elif key and user_id and not connectors.youtube_block(key):
        ledger_day, refusal = reserve_user_searches(user_id, n)
        detail = refusal
        if refusal:
            _give_back_search_budget(n)
            user_limited = True
    if key and refusal:
        notes.append(refusal)
        chain.append({"source": "youtube", "outcome": "skipped", "detail": detail})
    elif key:
        videos = _youtube_step(seeds, since, key, notes, chain)
        if user_id and ledger_day:
            # Reconcile: a refused search (quota, rejected key) was not billed.
            refused = (chain[-1].get("refused") or 0) if chain else 0
            if chain and chain[-1].get("outcome") == "skipped":
                refused = n
            release_user_searches(user_id, refused, ledger_day)
    else:
        notes.append("no YouTube Data API key is configured")
        chain.append({"source": "youtube", "outcome": "skipped",
                      "detail": "no YouTube Data API key configured"})

    _sc_blocked.info = None
    if not videos and not _socialcrawl_enabled() and getattr(_sc_blocked, "info", None):
        # Budget spent: skipped without a request until it resets or the
        # owner raises the cap.
        info = _sc_blocked.info
        chain.append({"source": "socialcrawl", "outcome": "unavailable",
                      "detail": info["detail"], "resets_at": info["resets_at"]})
    elif not videos and _socialcrawl_enabled():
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
        # ONE query for the seeds (GDELT allows one request every 5 s), and
        # none at all while its circuit is open.
        source = "news"
        blocked = connectors.unavailable("gdelt")
        if blocked:
            chain.append({"source": "gdelt", "outcome": "unavailable",
                          "detail": blocked["detail"], "resets_at": blocked["resets_at"]})
        else:
            query = connectors.gdelt_query(seeds[:3])
            for v in _news_window(query) if query else []:
                videos.setdefault(v["id"], v)
            seen = connectors.LAST_STATUS.get("gdelt") or {}
            chain.append({"source": "gdelt", "outcome": "ok" if videos else (
                "failed" if seen.get("ok") is False else "empty"),
                "found": len(videos),
                "detail": None if videos or seen.get("ok") is not False else seen.get("reason")})
    return {"videos": list(videos.values()), "notes": notes, "chain": chain,
            "source": source, "fetched_at": now.isoformat(), "user_limited": user_limited}


def _rank_window(window: dict, seeds: list[str], existing: set[str], limit: int,
                 *, cached: bool, context: dict | None = None) -> dict:
    now = datetime.datetime.now(datetime.timezone.utc)
    # Every evidence item says when it was fetched: a reused window keeps its
    # ORIGINAL fetch time, never "now".
    videos = {v["id"]: {**v, "retrieved_at": v.get("retrieved_at") or window["fetched_at"]}
              for v in window["videos"]}
    notes, chain, source = list(window["notes"]), window["chain"], window["source"]
    stamp = {"fetched_at": window["fetched_at"], "cached": cached}
    if not videos:
        return {"items": [], "seeds": seeds, "status": "no_results", "source": None,
                "notes": notes, "window_days": WINDOW_DAYS, "chain": chain, **stamp,
                "detail": (("; ".join(notes)[:1].upper() + "; ".join(notes)[1:] + ". ")
                           if notes else "")
                + f"No recent videos or news found for {', '.join(seeds[:2])}."}
    diagnostics: dict = {}
    items = rank([dict(v) for v in videos.values()], seeds, existing, now=now, limit=limit,
                 context=context, diagnostics=diagnostics)
    # Vague phrases ("Edit Gta", "Kaise Banaye") are never offered: moved to
    # `filtered` with the reason.
    from .topic_discovery import vague_reason

    kept = []
    for item in items:
        reason = vague_reason(item.get("label") or "")
        if reason:
            diagnostics.setdefault("filtered", []).append(
                {"phrase": item.get("label"), "reason": reason})
        else:
            kept.append(item)
    items = kept
    label = {"youtube": "videos", "social": "social posts", "web": "web pages",
             "news": "news articles"}[source]
    where = {"social": "From SocialCrawl", "web": "From recent web coverage",
             "news": "From the news"}
    if items:
        detail = (f"{where[source]}, because {'; '.join(notes)}."
                  if source != "youtube" and notes else None)
    elif diagnostics.get("filtered"):
        detail = (f"{len(videos)} recent {label} scanned; the recurring phrases were not "
                  "about this channel's subject (e.g. “"
                  + diagnostics["filtered"][0]["phrase"].title() + "”: "
                  + diagnostics["filtered"][0]["reason"] + ").")
    else:
        detail = (f"{len(videos)} recent {label} scanned; no phrase recurred across "
                  "sources strongly enough to call it a trend.")
    return {
        "items": items, "seeds": seeds, "status": "ok" if items else "no_trend",
        "source": source, "source_label": SOURCE_LABELS[SOURCE_BY_KIND[source]],
        "notes": notes, "chain": chain,
        "videos_scanned": len(videos), "window_days": WINDOW_DAYS,
        "detail": detail, **stamp,
        # What relevance removed, and why: never a silent filter.
        "filtered": diagnostics.get("filtered") or [],
        "educational": diagnostics.get("educational"),
    }
