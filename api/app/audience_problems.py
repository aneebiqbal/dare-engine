"""Audience problem map: what the topic's audience actually struggles with.

A topic name is not a video idea, and neither is a news headline. This module
investigates where the audience asks for help (Stack Exchange, GitHub issue
trackers of the subject's tools, community forum feeds, SocialCrawl/Reddit
within budget, an owner-run SearXNG when configured), then clusters what it
finds into evidence-backed audience problems (contract #3,
docs/engineering/round4-rules.md):

    {id, problem, who, evidence_ids[], quote (<= 200 chars, attributed),
     signals: {mentions, recency_days, sources}, kind, opportunity}

plus, per problem: ``audience_language`` (the phrases people use),
``workarounds`` (what answers/replies suggest), ``disagreements`` (where
answers conflict), ``coverage`` (what YouTube already shows for it, title-level,
within quota) and ``quote_source`` (who said it, where, licence).

Rules:
* every problem cites at least one retrieved record; nothing is generated;
* no evidence -> ``[]`` and a plain reason, never an invented problem;
* the sweep runs under per-provider guards (circuits, cooldowns, quota
  floors, robots.txt) and one hard deadline; a failing source is reported,
  never retried in a loop;
* at most one small model call (``sources.plan.model_terms``) adds search
  words; problems are derived deterministically from evidence.

Persisted per run in ``audience_problem_maps`` (migration 0090, additive);
``for_run(run_id)`` returns the problems.
"""
from __future__ import annotations

import datetime
import hashlib
import json
import math
import re
import threading
import time
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait

from . import connectors, db
from .sources import catalog, feeds, github, plan as research_plan, searxng, stackexchange

SWEEP_SECONDS = 45.0          # hard ceiling for one audience sweep
QUICK_SWEEP_SECONDS = 20.0
MODEL_WAIT_SECONDS = 12.0     # how long the sweep waits for the optional model terms
MAX_PROBLEMS = 8
MAX_EVIDENCE = 80
MAX_REPLY_TOPICS = 3
MAX_COVERAGE_SEARCHES = 2     # YouTube search.list is 100 units each
QUOTE_CHARS = 200

KIND_LABEL = {
    "frustration": "Keeps going wrong",
    "confusion": "Confuses people",
    "slow_task": "Takes too long",
    "expensive_tool": "Costs too much",
    "outdated_tutorial": "Old instructions no longer work",
    "misunderstood_feature": "Misunderstood feature",
    "repetitive_task": "Repetitive work",
    "unusual_problem": "Unusual problem",
}
KIND_PRIORITY = ("expensive_tool", "outdated_tutorial", "repetitive_task", "slow_task",
                 "misunderstood_feature", "confusion", "frustration", "unusual_problem")

_PROBLEM_SIGNAL = re.compile(
    r"(\?|\b(how (do|can|to) i|how to|why (does|do|is)|can't|cannot|won't|doesn't|"
    r"does not|not working|problem|issue|error|crash|fail|stuck|help|slow|lag|"
    r"broken|bug|unable|trying to|any way|is it possible|alternative|workaround)\b)",
    re.I)
_SHOWCASE = re.compile(r"\b(my (new|latest|first) (video|edit|short|film)|check out|"
                       r"showcase|made with|packopening|giveaway|announcing|released?|"
                       r"is now available|now available|beta version|release notes|"
                       r"release candidate|changelog|what's new|new version \d)\b", re.I)
# Jargon that makes a problem hard to turn into an accessible video: command
# flags, error codes, codec/driver identifiers, version-heavy titles.
_JARGON = re.compile(r"(^|\s)-{1,2}[a-z][\w:-]*|\b0x[0-9a-f]+\b|\b[0-9a-f]{8}\b|"
                     r"\b\w+_\w+\b|\b[A-Z0-9]{2,}\d+[A-Z0-9]*\b|\b(d3d\d+|nvenc|vaapi|"
                     r"qsv|cuda|h\.?26[45]|hevc|yuv\w*|pix_fmt|ffprobe|exc_\w+)\b", re.I)
_STOP = frozenset("""
a an the and or but of for to in on at by with from into over under about as is are was
were be been being it its this that these those i me my we our you your he she they them
their there here what which who whom whose when where why how can could would should will
shall do does did done have has had having not no yes so if then than too very just also
any some all each every more most other such only own same few both up down out off again
further once one two get got getting make made use using used want need like way thing
things anyone someone something anything help please thanks thank question questions
problem problems issue issues work works working file files video videos new possible
open take create right left side run user users want set add change show find keep try
look able start stop time first last best good better see know after before while still
even now without within between around latest version versions via guide tool tools
software program app application mode option options doesn't don't can't won't isn't
edit editor editing clip clips seem seems trying tried getting issue question way ways
""".split())
# Openings of a reply that carry no workaround ("Thanks!", "Same here").
_PLEASANTRY = re.compile(r"^(thanks|thank you|same|i was|i have the same|well,|for anyone|"
                         r"hi\b|hello|welcome|good question|i assume|by chance)", re.I)
_WORKAROUND = re.compile(r"\b(workaround|work around|what i do|i usually|instead|try |"
                         r"you can|you could|use |switch(ed)? to|fixed (it|this)|solved|"
                         r"the trick|set (the|it)|turn (off|on)|disable|enable)\b", re.I)
_CONTRAST = re.compile(r"(\bdisagree|\bdoesn't work|\bdidn't work|\bdoes not work|"
                       r"\bdid not work|\bnot true\b|\bwon't work|\bthat's wrong|\bis wrong\b|"
                       r"^no,|^actually,|^however,|\bnot recommended\b|\bbad idea\b)", re.I)
_BEGINNER = re.compile(r"\b(beginner|new to|first time|newbie|just started|learning|"
                       r"family (projects|videos)|hobby|novice)\b", re.I)
_PRO = re.compile(r"\b(clients?|professional(ly)?|colou?rist|deadlines?|broadcast|"
                  r"production house|agency|freelanc\w*)\b", re.I)
_HARDWARE = re.compile(r"\b(laptop|mini pc|old pc|low[- ]end|integrated graphics|"
                       r"\d+ ?gb (of )?ram|gpu|graphics card|cpu)\b", re.I)


# --- the sweep ------------------------------------------------------------------------

class _Lane:
    """One provider's ordered task list, run serially (free APIs are paced)."""

    def __init__(self, provider: str, tasks: list):
        self.provider = provider
        self.tasks = tasks


def _tag(records: list[dict], lens: str | None, query: dict) -> list[dict]:
    for record in records:
        if lens:
            record.setdefault("lenses", [])
            if lens not in record["lenses"]:
                record["lenses"].append(lens)
        record.setdefault("queries", []).append(
            {k: query.get(k) for k in ("source", "site", "q", "lens") if query.get(k)})
    return records


def lanes_for(plan: dict, *, socialcrawl_ok: bool = False) -> list[_Lane]:
    """Provider lanes for one plan (each a list of zero-argument callables
    returning records)."""
    lanes: list[_Lane] = []
    se_tasks = []
    for query in list(plan.get("sweep") or []) + [
            q for lens in plan.get("lenses") or [] for q in lens.get("queries") or []
            if q.get("source") == "stackexchange"]:
        if query.get("q") is None and not query.get("tagged"):
            se_tasks.append(lambda q=query: _tag(
                stackexchange.top_questions(q["site"], pagesize=15), q.get("lens"), q))
        else:
            se_tasks.append(lambda q=query: _tag(
                stackexchange.search(q["site"], q=q.get("q"), tagged=q.get("tagged"),
                                     sort=q.get("sort") or "relevance", pagesize=10),
                q.get("lens"), q))
    if se_tasks:
        lanes.append(_Lane("stackexchange", se_tasks))
    gh_tasks = [
        (lambda q=query: _tag(github.search_issues(q["q"], q.get("repos") or [],
                                                   sort=q.get("sort") or "reactions",
                                                   per_page=10), q.get("lens"), q))
        for lens in plan.get("lenses") or [] for query in lens.get("queries") or []
        if query.get("source") == "github"]
    if gh_tasks:
        lanes.append(_Lane("github_issues", gh_tasks))
    if github.token() and plan.get("repos"):
        lanes.append(_Lane("github_discussions", [
            lambda: _tag(github.search_discussions(plan.get("core") or "", plan["repos"]),
                         None, {"source": "github_discussions", "q": plan.get("core")})]))
    feed_urls = list(plan.get("feeds") or [])
    if feed_urls:
        lanes.append(_Lane("forum", [
            (lambda u=url: _tag(feeds.read(u), None, {"source": "forum", "q": u}))
            for url in feed_urls]))
    if searxng.enabled() and plan.get("core"):
        lanes.append(_Lane("searxng", [
            (lambda q=f"{plan['core']} {term}", lens=lens: _tag(searxng.search(q), lens, {
                "source": "searxng", "q": q, "lens": lens}))
            for lens, term in (("frustration", "frustrating"), ("slow_task", "takes forever"))]))
    if socialcrawl_ok and plan.get("core"):
        def _reddit(core=plan["core"]):
            from . import socialcrawl as sc

            result = sc.search_multi(f"{core} frustrating", ["reddit"], purpose="research",
                                     timeout=20)
            records = sc.items_to_records(result)
            for r in records:
                r.setdefault("authority", "social")
            return _tag(records, "frustration", {"source": "socialcrawl", "q": core})
        lanes.append(_Lane("socialcrawl", [_reddit]))
    return lanes


def _unavailable(provider: str) -> dict | None:
    try:
        if provider == "socialcrawl":
            from . import socialcrawl

            return socialcrawl.unavailable()
        if provider == "stackexchange" and stackexchange.blocked_for() > 0:
            return {"provider": provider, "kind": "rate_limited",
                    "detail": "Stack Exchange backoff / quota floor"}
        return connectors.unavailable(provider)
    except Exception:  # noqa: BLE001 - advisory
        return None


def _socialcrawl_ok() -> bool:
    try:
        from . import socialcrawl as sc

        return bool(sc.configured() and sc.enabled() and sc.unavailable() is None)
    except Exception:  # noqa: BLE001
        return False


def sweep(topic: dict, *, user: dict | None = None, seconds: float = SWEEP_SECONDS,
          use_model: bool = True, plan: dict | None = None) -> dict:
    """Run the audience research plan under one deadline.

    Returns ``{plan, records, counters}``; ``counters`` has per-source
    requests/ok/failed/items, ``first_evidence_seconds``, ``seconds``."""
    started = time.monotonic()
    deadline_at = started + max(3.0, float(seconds))
    plan = plan or research_plan.build(topic)
    model_box: dict = {}
    model_thread = None
    if use_model and user:
        def _model():
            model_box["terms"], model_box["used"] = research_plan.model_terms(user, topic)
        model_thread = threading.Thread(target=_model, daemon=True, name="audience-plan-model")
        model_thread.start()
    lanes = lanes_for(plan, socialcrawl_ok=_socialcrawl_ok())
    counters: dict = {"sources": {}, "unavailable": [], "first_evidence_seconds": None}
    results: list[dict] = []
    lock = threading.Lock()

    def note(provider: str, field: str, n: int = 1) -> None:
        with lock:
            entry = counters["sources"].setdefault(
                provider, {"requests": 0, "ok": 0, "failed": 0, "items": 0, "errors": []})
            entry[field] += n

    def run_lane(lane: _Lane) -> None:
        for task in lane.tasks:
            if time.monotonic() >= deadline_at - 0.5:
                note(lane.provider, "failed")
                counters["sources"][lane.provider]["errors"].append("deadline: not started")
                break
            blocked = _unavailable(lane.provider)
            if blocked:
                with lock:
                    counters["unavailable"].append(
                        {"source": lane.provider, "detail": blocked.get("detail")})
                break
            note(lane.provider, "requests")
            try:
                with connectors.call_scope(lane.provider, deadline=deadline_at, sink={}):
                    got = list(task() or [])
            except (connectors.RateLimited, PermissionError) as exc:
                note(lane.provider, "failed")
                counters["sources"][lane.provider]["errors"].append(str(exc)[:160])
                if isinstance(exc, connectors.RateLimited):
                    break  # asking a limiter again only extends the block
                continue
            except Exception as exc:  # noqa: BLE001 - reported, never fatal
                note(lane.provider, "failed")
                counters["sources"][lane.provider]["errors"].append(
                    f"{type(exc).__name__}: {str(exc)[:140]}")
                continue
            note(lane.provider, "ok")
            note(lane.provider, "items", len(got))
            with lock:
                results.extend(got)
                if got and counters["first_evidence_seconds"] is None:
                    counters["first_evidence_seconds"] = round(time.monotonic() - started, 2)

    pool = ThreadPoolExecutor(max_workers=max(1, len(lanes)), thread_name_prefix="audience")
    try:
        futures = [pool.submit(run_lane, lane) for lane in lanes]
        pending = set(futures)
        while pending and time.monotonic() < deadline_at:
            done, pending = wait(pending, timeout=max(0.1, deadline_at - time.monotonic()),
                                 return_when=FIRST_COMPLETED)
        for future in pending:
            future.cancel()
        # Phase 2 (within the same deadline): answers to the best Stack
        # Exchange questions and replies of the most engaged forum topics,
        # i.e. the workarounds and disagreements.
        if time.monotonic() < deadline_at - 3:
            _phase_two(results, deadline_at, note, counters)
    finally:
        pool.shutdown(wait=False, cancel_futures=True)
    if model_thread is not None:
        model_thread.join(timeout=max(0.0, min(MODEL_WAIT_SECONDS,
                                               deadline_at - time.monotonic())))
        terms = model_box.get("terms") or []
        counters["model_terms"] = terms
        counters["model_used"] = bool(model_box.get("used"))
        if terms:
            plan["extra_terms"] = terms
            plan["method"] = "deterministic lens templates + model-suggested terms"
    unique, duplicates = _merge(results)
    counters["duplicates_removed"] = duplicates
    counters["records"] = len(unique)
    counters["seconds"] = round(time.monotonic() - started, 2)
    counters["stackexchange_quota"] = stackexchange.quota()
    return {"plan": plan, "records": unique[:MAX_EVIDENCE * 2], "counters": counters}


def _phase_two(results: list[dict], deadline_at: float, note, counters: dict) -> None:
    sites = []
    for record in results:
        if record.get("provider") == "stackexchange" and record.get("site") not in sites:
            sites.append(record.get("site"))
    for site in sites[:research_plan.MAX_SE_ANSWER_CALLS]:
        if time.monotonic() >= deadline_at - 2 or _unavailable("stackexchange"):
            break
        picks = sorted([r for r in results if r.get("site") == site],
                       key=lambda r: -((r.get("score") or 0) + (r.get("answer_count") or 0)))
        note("stackexchange", "requests")
        try:
            with connectors.call_scope("stackexchange", deadline=deadline_at, sink={}):
                stackexchange.attach_answers(picks, site)
            note("stackexchange", "ok")
        except Exception as exc:  # noqa: BLE001
            note("stackexchange", "failed")
            counters["sources"]["stackexchange"]["errors"].append(
                f"answers: {type(exc).__name__}"[:160])
            if isinstance(exc, connectors.RateLimited):
                break
    topics = sorted([r for r in results if r.get("provider") == "forum"
                     and "/t/" in str(r.get("source_url")) and _is_problem(r)],
                    key=lambda r: -len(r.get("text") or ""))[:MAX_REPLY_TOPICS]
    for record in topics:
        if time.monotonic() >= deadline_at - 2:
            break
        note("forum", "requests")
        try:
            with connectors.call_scope("forum", deadline=deadline_at, sink={}):
                replies = feeds.topic_replies(record["source_url"])
            note("forum", "ok")
            if replies:
                record["replies"] = replies
        except Exception:  # noqa: BLE001
            note("forum", "failed")


def _merge(records: list[dict]) -> tuple[list[dict], int]:
    by_fp: dict[str, dict] = {}
    order: list[str] = []
    for record in records:
        fp = record.get("fingerprint")
        if not fp:
            continue
        if fp in by_fp:
            kept = by_fp[fp]
            for lens in record.get("lenses") or []:
                kept.setdefault("lenses", [])
                if lens not in kept["lenses"]:
                    kept["lenses"].append(lens)
            for field in ("answers", "replies"):
                if record.get(field) and not kept.get(field):
                    kept[field] = record[field]
            continue
        by_fp[fp] = record
        order.append(fp)
    unique = [by_fp[fp] for fp in order]
    return unique, len(records) - len(unique)


# --- interpretation ----------------------------------------------------------------------

def evidence_id(record: dict) -> str:
    return "ap" + hashlib.sha256(str(record.get("fingerprint") or record.get("source_url")
                                     or "").encode()).hexdigest()[:10]


def _hay(record: dict) -> str:
    return f"{record.get('title') or ''} {record.get('text') or record.get('summary') or ''}"


def technical_level(record: dict) -> str:
    """low | medium | high: how much command-line/codec/error-code jargon the
    title carries (a creator-facing video needs an accessible problem)."""
    hits = len(_JARGON.findall(record.get("title") or ""))
    return "high" if hits >= 2 else "medium" if hits == 1 else "low"


def _is_problem(record: dict) -> bool:
    title = record.get("title") or ""
    if _SHOWCASE.search(title) and not re.search(r"\?|\b(crash|bug|error|broken|not working|"
                                                 r"problem|issue|fail)", title, re.I):
        return False
    if record.get("provider") in ("stackexchange", "github_issues", "github_discussions"):
        return True  # questions and issue reports are problems by construction
    return bool(_PROBLEM_SIGNAL.search(_hay(record)[:1200]))


def lenses_of(record: dict) -> list[str]:
    """Lenses the record's own words match (plus the lens its query asked)."""
    hay = _hay(record).lower()[:1500]
    found = list(record.get("lenses") or [])
    for lens, spec in research_plan.LENSES.items():
        if lens in found:
            continue
        if any(word in hay for word in spec["filter"]):
            found.append(lens)
    return found


def _kind_hits(text: str) -> dict[str, int]:
    hits: dict[str, int] = {}
    for spec in research_plan.LENSES.values():
        n = sum(1 for word in spec["filter"] if word in text)
        if n:
            hits[spec["kind"]] = hits.get(spec["kind"], 0) + n
    return hits


def kind_of(record: dict) -> str:
    """One problem kind, deterministic. The TITLE decides first (most specific
    kind it names); otherwise the opening of the post (most frequent kind,
    ties by specificity); otherwise a question is confusion and a report is a
    frustration. The lens a query asked for never decides it alone."""
    title = (record.get("title") or "").lower()
    hits = _kind_hits(title)
    if hits:
        return next(k for k in KIND_PRIORITY if k in hits)
    body = (record.get("text") or record.get("summary") or "").lower()[:600]
    hits = _kind_hits(body)
    if hits:
        top = max(hits.values())
        return next(k for k in KIND_PRIORITY if hits.get(k) == top)
    if record.get("provider") in ("github_issues",):
        return "frustration"
    return "confusion" if "?" in title or title.startswith(("how ", "what ", "why ")) \
        else "frustration"


def _stem(word: str) -> str:
    for suffix in ("ing", "ed", "es", "s"):
        if word.endswith(suffix) and len(word) - len(suffix) >= 4:
            return word[: -len(suffix)]
    return word


def _tokens(text: str, drop: set[str]) -> set[str]:
    words = re.findall(r"[a-z0-9][a-z0-9+#.\-]*", (text or "").lower())
    out = set()
    for w in words:
        w = w.strip(".-")
        if len(w) < 3 or w in _STOP or w.isdigit() or re.fullmatch(r"[\d.]+", w):
            continue
        w = _stem(w)
        if w in drop or w in _STOP:
            continue
        out.add(w)
    return out


# Where a source's engagement counts for less: an issue tracker's reactions
# measure developer interest, not a creator audience's.
_SOURCE_WEIGHT = {"github_issues": 0.5, "github_discussions": 0.7}


def _engagement(record: dict) -> float:
    total = 0.0
    for field, weight in (("score", 1.0), ("answer_count", 1.0), ("comments", 0.5),
                          ("reactions", 1.0), ("view_count", 0.002)):
        value = record.get(field)
        if isinstance(value, (int, float)) and value > 0:
            total += value * weight
    total += 0.5 * len(record.get("replies") or [])
    return total * _SOURCE_WEIGHT.get(record.get("provider") or "", 1.0)


def _age_days(record: dict, now: datetime.datetime) -> int | None:
    best = None
    for field in ("last_activity_at", "published_at"):
        value = record.get(field)
        if not value:
            continue
        try:
            when = datetime.datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        except ValueError:
            continue
        if when.tzinfo is None:
            when = when.replace(tzinfo=datetime.timezone.utc)
        days = max(0, (now - when).days)
        best = days if best is None else min(best, days)
    return best


def _site(record: dict) -> str:
    if record.get("provider") == "stackexchange":
        site = record.get("site") or "stackexchange"
        return {"stackoverflow": "stackoverflow.com", "superuser": "superuser.com"}.get(
            site, f"{site}.stackexchange.com")
    if record.get("provider") in ("github_issues", "github_discussions"):
        return f"github.com/{record.get('repository')}" if record.get("repository") else "github.com"
    if record.get("site"):
        return str(record["site"])
    return connectors._host(record.get("source_url") or "") or str(record.get("provider"))


MAX_GROUP = 8


def theme_tokens(record: dict, drop: set[str]) -> set[str]:
    """What a post is about: its title words and tags (stemmed, without the
    topic's own words and stop words)."""
    tags = set()
    for tag in record.get("tags") or []:
        tags |= _tokens(str(tag).replace("-", " "), drop)
    return _tokens(record.get("title") or "", drop) | tags


def cluster(records: list[dict], drop: set[str]) -> list[list[dict]]:
    """Deterministic theme grouping of problem posts.

    Repeatedly takes the most widely shared theme among the posts not yet
    grouped: a PAIR of content words that two or more posts share in their
    titles/tags (e.g. "export" + "slow"), preferring pairs seen on more
    distinct sources, then more posts. One shared word alone joined unrelated
    posts in practice (2026-12-04 run: "audio", "open"), so it never groups.
    Each group keeps its most engaged posts (at most ``MAX_GROUP``). Posts
    that share no pair stay single. The theme is recorded as ``_theme``."""
    items = sorted(records, key=lambda r: (-_engagement(r), r.get("fingerprint") or ""))
    toks = {id(r): sorted(theme_tokens(r, drop))[:14] for r in items}
    unassigned = list(items)
    groups: list[list[dict]] = []
    while len(unassigned) >= 2:
        pairs: dict[tuple, list[dict]] = {}
        for record in unassigned:
            words = toks[id(record)]
            for i, a in enumerate(words):
                for b in words[i + 1:]:
                    pairs.setdefault((a, b), []).append(record)
        ranked = sorted(
            (-len({_site(m) for m in members}), -len(members), key)
            for key, members in pairs.items() if len(members) >= 2)
        if not ranked:
            break
        key = ranked[0][2]
        members = pairs[key][:MAX_GROUP]
        for member in members:
            member["_theme"] = list(key)
        groups.append(members)
        taken = {id(m) for m in members}
        unassigned = [r for r in unassigned if id(r) not in taken]
    for record in unassigned:
        record["_theme"] = []
        groups.append([record])
    return groups


def group_kind(group: list[dict]) -> str:
    """The group's kind: the most common kind of its posts; ties go to the
    kind of the most engaged post."""
    counts: dict[str, int] = {}
    for record in group:
        counts[record["_kind"]] = counts.get(record["_kind"], 0) + 1
    top = max(counts.values())
    for record in group:
        if counts[record["_kind"]] == top:
            return record["_kind"]
    return group[0]["_kind"]


def _prose(sentence: str) -> bool:
    words = sentence.split()
    if len(words) < 6 or "###" in sentence or "http" in sentence or "_No response_" in sentence:
        return False
    alpha = sum(1 for w in words if re.fullmatch(r"[A-Za-z'’,.;:!?()-]+", w))
    return alpha / len(words) >= 0.8


def _sentences(text: str) -> list[str]:
    return [s.strip() for s in re.split(r"(?<=[.!?])\s+", text or "") if len(s.strip()) > 20]


def _short(text: str, limit: int = QUOTE_CHARS) -> str:
    text = " ".join((text or "").split())
    if len(text) <= limit:
        return text
    cut = text[: limit - 1].rsplit(" ", 1)[0]
    return cut + "…"


def pick_quote(record: dict, kind: str) -> str:
    """The sentence of the record's own text that best states the problem."""
    words = [w for lens, spec in research_plan.LENSES.items() if spec["kind"] == kind
             for w in spec["filter"]]
    candidates = [s for s in _sentences(record.get("text") or record.get("summary") or "")
                  if _prose(s)]
    for sentence in candidates:
        if sentence.rstrip().endswith("?") and len(sentence) <= QUOTE_CHARS:
            return _short(sentence)
    for sentence in candidates:
        if any(w in sentence.lower() for w in words) or "?" in sentence:
            return _short(sentence)
    if candidates:
        return _short(candidates[0])
    return _short(record.get("title") or "")


def attribution(record: dict, url: str | None = None, author: str | None = None,
                author_url: str | None = None) -> dict:
    out = {
        "provider": record.get("provider"),
        "site": _site(record),
        "url": url or record.get("source_url"),
        "title": record.get("title"),
        "published_at": record.get("published_at"),
        "evidence_id": evidence_id(record),
    }
    if record.get("provider") == "stackexchange":
        out["author"] = author if author is not None else record.get("author")
        out["author_url"] = author_url if author_url is not None else record.get("author_url")
        out["license"] = stackexchange.LICENSE
    return out


def attribution_text(source: dict) -> str:
    parts = []
    if source.get("author"):
        parts.append(f"{source['author']} on {source.get('site')}")
    else:
        parts.append(str(source.get("site") or source.get("provider")))
    if source.get("published_at"):
        parts.append(str(source["published_at"])[:10])
    if source.get("license"):
        parts.append("CC BY-SA")
    return " · ".join(parts)


def audience_language(group: list[dict], drop: set[str], limit: int = 6) -> list[dict]:
    """Phrases (2-3 words) people repeat across the group's titles and posts;
    for a single post, its distinctive title words. Counts are real."""
    counts: dict[str, int] = {}
    for record in group:
        text = _hay(record)[:1500].lower()
        words = re.findall(r"[a-z0-9][a-z0-9+#'\-]*", text)
        seen: set[str] = set()
        for n in (2, 3):
            for i in range(len(words) - n + 1):
                gram = words[i:i + n]
                if gram[0] in _STOP or gram[-1] in _STOP or any(len(w) < 3 for w in gram):
                    continue
                phrase = " ".join(gram)
                if phrase not in seen:
                    seen.add(phrase)
                    counts[phrase] = counts.get(phrase, 0) + 1
    repeated = sorted(((c, p) for p, c in counts.items() if c >= 2), key=lambda x: (-x[0], x[1]))
    out = [{"phrase": p, "count": c} for c, p in repeated[:limit]]
    if not out and group:
        # One post: its own title words, as written (not stemmed).
        words = []
        for w in re.findall(r"[A-Za-z0-9][A-Za-z0-9+#'\-]*", group[0].get("title") or ""):
            low = w.lower()
            if len(low) >= 3 and low not in _STOP and _stem(low) not in drop \
                    and low not in drop and low not in words:
                words.append(low)
        out = [{"phrase": w, "count": 1, "note": "from one post"} for w in words[:limit]]
    return out


def _useful_sentence(text: str, *, need_cue: bool) -> str | None:
    """The sentence of an answer/reply that states what to do: one with a
    workaround cue, else (answers only) the longest substantive sentence of
    its opening. Pleasantries and fragments never qualify."""
    sentences = [s for s in _sentences(text) if _prose(s) and not _PLEASANTRY.search(s)]
    cued = next((s for s in sentences if _WORKAROUND.search(s)), None)
    if cued or need_cue:
        return cued
    opening = sentences[:3]
    return max(opening, key=len) if opening else None


def workarounds(group: list[dict], limit: int = 3) -> list[dict]:
    out = []
    for record in group:
        for answer in record.get("answers") or []:
            sentence = _useful_sentence(answer["text"], need_cue=False)
            if not sentence:
                continue
            out.append({
                "text": _short(sentence),
                "accepted": bool(answer.get("accepted")),
                "score": answer.get("score"),
                "source": attribution(record, answer.get("link"), answer.get("author"),
                                      answer.get("author_url")),
            })
        for reply in record.get("replies") or []:
            sentence = _useful_sentence(reply["text"], need_cue=True)
            if sentence:
                out.append({"text": _short(sentence), "accepted": False, "score": None,
                            "source": attribution(record, reply.get("link"))})
    out.sort(key=lambda w: (not w["accepted"], -(w["score"] or 0)))
    return out[:limit]


def disagreements(group: list[dict], profile: dict, limit: int = 3) -> list[dict]:
    """Where the answers/replies of the same problem conflict: different tools
    recommended, or a reply contradicting an earlier one. Quoted, attributed."""
    out: list[dict] = []
    for record in group:
        responses = [(a["text"], a.get("link"), a.get("author"), a.get("author_url"))
                     for a in record.get("answers") or []]
        responses += [(r["text"], r.get("link"), None, None) for r in record.get("replies") or []]
        if len(responses) < 2:
            continue
        tools = {text: catalog.tools_in(text, profile) for text, *_ in responses}
        named = {t for ts in tools.values() for t in ts}
        if len(named) >= 2 and sum(1 for ts in tools.values() if ts) >= 2:
            out.append({
                "text": "Responses recommend different tools: " + ", ".join(sorted(named)[:4]),
                "kind": "different_tools",
                "source": attribution(record),
            })
        for text, link, author, author_url in responses[1:]:
            sentence = next((s for s in _sentences(text) if _CONTRAST.search(s)), None)
            if sentence:
                out.append({"text": _short(sentence), "kind": "contradiction",
                            "source": attribution(record, link, author, author_url)})
                break
    return out[:limit]


def who_for(group: list[dict], profile: dict) -> tuple[str, list[str]]:
    """Who has the problem, from cues in the posts themselves (returned as
    ``basis``); the subject's audience when there are no cues."""
    text = " ".join(_hay(r)[:1200] for r in group)
    basis: list[str] = []
    tools = []
    for record in group:
        for tool in catalog.tools_in(_hay(record), profile):
            if tool not in tools:
                tools.append(tool)
    beginner = _BEGINNER.search(text)
    pro = _PRO.search(text)
    hardware = _HARDWARE.search(text)
    subject = profile.get("label") or "this subject"
    if beginner:
        who = f"beginners in {subject}"
        basis.append(f"says “{beginner.group(0)}”")
    elif pro:
        who = f"people doing {subject} for clients or work"
        basis.append(f"mentions “{pro.group(0)}”")
    elif tools:
        who = f"{tools[0]} users"
        basis.append(f"names {tools[0]}")
    else:
        who = profile.get("audience") or f"people working on {subject}"
        basis.append("no audience cue in the posts; the subject's general audience")
    if hardware and "hardware" not in who:
        who += " on modest hardware" if re.search(r"laptop|mini pc|old|low|integrated",
                                                  hardware.group(0), re.I) else ""
        basis.append(f"mentions “{hardware.group(0)}”")
    if tools and not who.startswith(tools[0]):
        basis.append(f"names {', '.join(tools[:3])}")
    return who, basis


def headline(record: dict) -> str:
    title = " ".join(str(record.get("title") or "").split())
    title = re.sub(r"\s*\[(closed|duplicate|solved)\]\s*$", "", title, flags=re.I)
    return title[:140]


OPPORTUNITY = {
    "frustration": "Show why “{h}” happens and the fix that actually works{w}",
    "confusion": "Explain “{h}” visually, the way a beginner would need to see it",
    "slow_task": "Race the slow way against a faster method for “{h}”, on screen",
    "expensive_tool": "Test whether an accessible tool can do what people pay for in “{h}”",
    "outdated_tutorial": "Redo the outdated how-to behind “{h}” on the current version",
    "misunderstood_feature": "Demonstrate what “{h}” really does, with a before/after",
    "repetitive_task": "Automate “{h}” live and count the steps it saves",
    "unusual_problem": "Investigate “{h}” on camera and find the real cause",
}


def opportunity(kind: str, head: str, mentions: int, sources: list[str],
                coverage: dict, has_workaround: bool, lenses: list | None = None) -> str:
    template = OPPORTUNITY.get(kind, OPPORTUNITY["frustration"])
    if kind == "confusion" and "never_demonstrated" in (lenses or []):
        template = ("Demonstrate “{h}” step by step: people ask for it and say they "
                    "cannot find a clear walkthrough")
    base = template.format(
        h=head[:90], w=" (answers already point at one)" if has_workaround else "")
    evidence = (f"{mentions} post(s) across {len(sources)} source(s)" if mentions > 1
                else f"one post on {sources[0]}" if sources else "one post")
    level = coverage.get("level")
    if level == "none_found":
        gap = "; a title-level YouTube check found no video on it"
    elif level == "thin":
        gap = f"; only {coverage.get('count')} matching YouTube video(s) found (title-level)"
    elif level == "covered":
        gap = (f"; {coverage.get('count')} YouTube videos already cover it, so it needs a "
               "new angle")
    else:
        gap = "; YouTube coverage not checked"
    return f"{base} — evidence: {evidence}{gap}."


def coverage_from(problem_tokens: set[str], youtube_records: list[dict], *, checked: bool,
                  method: str, queries: list[str], reason: str | None = None) -> dict:
    matches = []
    for record in youtube_records:
        shared = problem_tokens & _tokens(record.get("title") or "", set())
        if len(shared) >= 2 or (problem_tokens and len(shared) >= max(1, len(problem_tokens) // 2)):
            matches.append({"title": record.get("title"), "url": record.get("source_url"),
                            "published_at": record.get("published_at"),
                            "shared_words": sorted(shared)[:5]})
    if not checked:
        level = "not_checked"
    elif not matches:
        level = "none_found"
    elif len(matches) <= 2:
        level = "thin"
    else:
        level = "covered"
    out = {"checked": checked, "method": method, "level": level, "count": len(matches),
           "videos": matches[:5], "queries": queries}
    if reason:
        out["reason"] = reason
    return out


def build(topic: dict, plan: dict, records: list[dict], *,
          youtube_records: list[dict] | None = None,
          now: datetime.datetime | None = None) -> dict:
    """Problems (contract #3) from swept records. Deterministic; no I/O.

    Returns ``{problems, evidence, reason, stats}``; ``problems`` is [] with a
    ``reason`` when no record states a problem."""
    now = now or datetime.datetime.now(datetime.timezone.utc)
    profile = plan.get("profile") or catalog.merged(topic.get("name") or "")
    drop = _tokens(" ".join([topic.get("name") or "", plan.get("core") or "",
                             *(profile.get("match") or [])]), set())
    problems_in = [r for r in records if _is_problem(r)]
    stats = {"records": len(records), "problem_records": len(problems_in),
             "dropped_not_a_problem": len(records) - len(problems_in)}
    if not problems_in:
        reason = ("no audience source returned anything for this topic"
                  if not records else
                  f"{len(records)} record(s) retrieved, none states an audience problem "
                  "(questions, reports or complaints)")
        return {"problems": [], "evidence": [], "reason": reason, "stats": stats}
    for record in problems_in:
        record["_kind"] = kind_of(record)
    groups = cluster(problems_in, drop)
    scored = []
    for group in groups:
        sources = sorted({_site(r) for r in group})
        ages = [a for a in (_age_days(r, now) for r in group) if a is not None]
        recency = min(ages) if ages else None
        # Community Q&A and forums are where a creator's audience speaks; an
        # issue tracker is mostly developers (it still counts, for less).
        community = sum(1 for r in group if r.get("provider") not in _SOURCE_WEIGHT)
        # The owner's ideas were "too technical": a jargon-heavy problem ranks
        # lower (it is kept and labelled, never hidden).
        jargon = {"high": 3.0, "medium": 1.0}.get(technical_level(group[0]), 0.0)
        score = (2.0 * len(group) + 2.0 * len(sources)
                 + math.log1p(sum(_engagement(r) for r in group))
                 + (1.0 if recency is not None and recency <= 90 else 0.0)
                 + (1.0 if community else 0.0) - jargon)
        scored.append((score, group, sources, recency))
    scored.sort(key=lambda x: (-x[0], x[1][0].get("fingerprint") or ""))
    youtube_records = list(youtube_records or [])
    problems: list[dict] = []
    evidence: dict[str, dict] = {}
    for score, group, sources, recency in scored[:MAX_PROBLEMS]:
        kind = group_kind(group)
        lead = next((r for r in group if r["_kind"] == kind), group[0])
        head = headline(lead)
        quote_text = pick_quote(lead, kind)
        quote_source = attribution(lead)
        who, basis = who_for(group, profile)
        found_workarounds = workarounds(group)
        tokens = _tokens(head, drop)
        problem_id = "prob_" + hashlib.sha256(
            (str(topic.get("id") or topic.get("name")) + "|" + "|".join(
                sorted(r["fingerprint"] for r in group))).encode()).hexdigest()[:12]
        coverage = coverage_from(tokens, youtube_records, checked=False,
                                 method="title-level", queries=[])
        ids = []
        for record in group:
            eid = evidence_id(record)
            ids.append(eid)
            evidence[eid] = {
                "id": eid, "provider": record.get("provider"), "site": _site(record),
                "url": record.get("source_url"), "title": record.get("title"),
                "published_at": record.get("published_at"),
                "excerpt": _short(record.get("text") or record.get("summary") or "", 300),
                "engagement": {k: record.get(k) for k in
                               ("score", "answer_count", "view_count", "comments",
                                "reactions") if record.get(k) is not None},
                "author": record.get("author") if record.get("provider") == "stackexchange"
                else None,
                "author_url": record.get("author_url")
                if record.get("provider") == "stackexchange" else None,
                "license": record.get("license"),
                "lenses": lenses_of(record),
                "answers": len(record.get("answers") or []),
                "replies": len(record.get("replies") or []),
            }
        problems.append({
            "id": problem_id,
            "problem": f"{KIND_LABEL.get(kind, 'Problem')}: {head}",
            "headline": head,
            "theme": list(lead.get("_theme") or []),
            "technical_level": technical_level(lead),
            "who": who,
            "who_basis": basis,
            "kind": kind,
            "evidence_ids": ids,
            "quote": quote_text,
            "quote_source": quote_source,
            "quote_attribution": attribution_text(quote_source),
            "signals": {"mentions": len(group), "recency_days": recency, "sources": sources,
                        "engagement": round(sum(_engagement(r) for r in group), 1)},
            "audience_language": audience_language(group, drop),
            "workarounds": found_workarounds,
            "disagreements": disagreements(group, profile),
            "coverage": coverage,
            "lenses": sorted({lens for r in group for lens in lenses_of(r)}),
            "score": round(score, 2),
            "opportunity": "",
            "_tokens": sorted(tokens),
        })
    for problem in problems:
        problem["opportunity"] = opportunity(
            problem["kind"], problem["headline"], problem["signals"]["mentions"],
            problem["signals"]["sources"], problem["coverage"], bool(problem["workarounds"]),
            problem.get("lenses"))
    stats.update({"clusters": len(groups), "problems": len(problems)})
    return {"problems": problems, "evidence": list(evidence.values()), "reason": None,
            "stats": stats}


def attach_coverage(result: dict, topic: dict, plan: dict, youtube_records: list[dict], *,
                    search: bool = True, max_searches: int = MAX_COVERAGE_SEARCHES,
                    deadline_at: float | None = None) -> dict:
    """Existing YouTube coverage per problem: the run's own YouTube records
    first (free), then at most ``max_searches`` targeted YouTube searches for
    the top problems when the key and quota allow (100 units each)."""
    problems = result.get("problems") or []
    pool = list(youtube_records or [])
    searched = 0
    skip_reason = None
    if search:
        try:
            from .intelligence import _youtube_block_reason, _youtube_configured

            if not _youtube_configured():
                skip_reason = "no YouTube Data API key configured"
            else:
                skip_reason = _youtube_block_reason()
        except Exception:  # noqa: BLE001
            skip_reason = "YouTube availability unknown"
    else:
        skip_reason = "coverage search not allowed for this run"
    for index, problem in enumerate(problems):
        tokens = set(problem.get("_tokens") or [])
        queries: list[str] = []
        own = [r for r in pool if r.get("provider") == "youtube"]
        if (skip_reason is None and index < max_searches and searched < max_searches
                and (deadline_at is None or time.monotonic() < deadline_at - 3)):
            words = [w for w in re.findall(r"[A-Za-z0-9][A-Za-z0-9+#.\-]*",
                                           problem.get("headline") or "")
                     if w.lower() not in _STOP][:6]
            query = " ".join(words).strip()[:120] or (plan.get("core") or "")
            try:
                with connectors.call_scope("youtube", deadline=deadline_at):
                    got = connectors.youtube_search(query, max_results=8)
                searched += 1
                queries.append(query)
                own = own + got
            except Exception:  # noqa: BLE001 - coverage stays "own records only"
                pass
        checked = bool(queries) or bool(own)
        problem["coverage"] = coverage_from(
            tokens, own, checked=checked,
            method="title-level match on YouTube search results"
            + (" (targeted search)" if queries else " (this run's YouTube results)"),
            queries=queries,
            reason=None if checked else (skip_reason or "no YouTube results in this run"))
        problem["opportunity"] = opportunity(
            problem["kind"], problem["headline"], problem["signals"]["mentions"],
            problem["signals"]["sources"], problem["coverage"], bool(problem["workarounds"]),
            problem.get("lenses"))
    result.setdefault("stats", {})["youtube_coverage_searches"] = searched
    if skip_reason:
        result["stats"]["youtube_coverage_skipped"] = skip_reason
    return result


def public(problem: dict) -> dict:
    return {k: v for k, v in problem.items() if not k.startswith("_")}


# --- persistence -----------------------------------------------------------------------------

DDL = """
CREATE TABLE IF NOT EXISTS audience_problem_maps (
    run_id      uuid PRIMARY KEY,
    topic_id    uuid,
    channel_id  uuid,
    problems    jsonb NOT NULL DEFAULT '[]',
    evidence    jsonb NOT NULL DEFAULT '[]',
    plan        jsonb NOT NULL DEFAULT '{}',
    stats       jsonb NOT NULL DEFAULT '{}',
    reason      text,
    created_at  timestamptz NOT NULL DEFAULT now(),
    updated_at  timestamptz NOT NULL DEFAULT now()
)
"""


def compact_plan(plan: dict) -> dict:
    return {
        "topic": plan.get("topic"), "core": plan.get("core"),
        "subjects": plan.get("subjects"), "method": plan.get("method"),
        "audience": plan.get("audience"),
        "lenses": [{"lens": l["lens"], "kind": l["kind"], "question": l["question"],
                    "queries": [{k: q.get(k) for k in ("source", "site", "q", "repos")
                                 if q.get(k)} for q in l.get("queries") or []]}
                   for l in plan.get("lenses") or []],
        "sweep": [{k: q.get(k) for k in ("source", "site", "q", "sort") if q.get(k)}
                  for q in plan.get("sweep") or []],
        "feeds": plan.get("feeds"), "repos": plan.get("repos"),
        "extra_terms": plan.get("extra_terms"), "requests": plan.get("requests"),
    }


def save(run_id: str, topic_id: str | None, channel_id: str | None, result: dict,
         plan: dict) -> None:
    payload = (
        str(run_id), str(topic_id) if topic_id else None,
        str(channel_id) if channel_id else None,
        json.dumps([public(p) for p in result.get("problems") or []], default=str),
        json.dumps(result.get("evidence") or [], default=str),
        json.dumps(compact_plan(plan), default=str),
        json.dumps(result.get("stats") or {}, default=str),
        result.get("reason"),
    )
    sql = ("INSERT INTO audience_problem_maps (run_id, topic_id, channel_id, problems, "
           "evidence, plan, stats, reason) VALUES (%s, %s, %s, %s, %s, %s, %s, %s) "
           "ON CONFLICT (run_id) DO UPDATE SET problems = EXCLUDED.problems, "
           "evidence = EXCLUDED.evidence, plan = EXCLUDED.plan, stats = EXCLUDED.stats, "
           "reason = EXCLUDED.reason, updated_at = now()")
    for attempt in (1, 2):
        try:
            with db.session() as conn:
                with conn.cursor() as cur:
                    cur.execute(sql, payload)
            return
        except Exception as exc:  # noqa: BLE001
            if attempt == 1 and type(exc).__name__ == "UndefinedTable":
                with db.session() as conn:
                    with conn.cursor() as cur:
                        cur.execute(DDL)
                continue
            raise


def _row(row) -> dict:
    return {
        "run_id": str(row[0]), "topic_id": str(row[1]) if row[1] else None,
        "channel_id": str(row[2]) if row[2] else None,
        "problems": row[3] or [], "evidence": row[4] or [], "plan": row[5] or {},
        "stats": row[6] or {}, "reason": row[7],
        "created_at": row[8].isoformat() if row[8] else None,
    }


_COLUMNS = "run_id, topic_id, channel_id, problems, evidence, plan, stats, reason, created_at"


def map_for_run(run_id: str) -> dict | None:
    try:
        with db.session() as conn:
            with conn.cursor() as cur:
                cur.execute(f"SELECT {_COLUMNS} FROM audience_problem_maps WHERE run_id = %s",
                            (str(run_id),))
                row = cur.fetchone()
    except Exception as exc:  # noqa: BLE001
        if type(exc).__name__ == "UndefinedTable":
            return None
        raise
    return _row(row) if row else None


def for_run(run_id: str) -> list:
    """Contract #3: the persisted problems of one run ([] = no evidence / none)."""
    found = map_for_run(run_id)
    return list((found or {}).get("problems") or [])


def latest_for_topic(topic_id: str) -> dict | None:
    try:
        with db.session() as conn:
            with conn.cursor() as cur:
                cur.execute(f"SELECT {_COLUMNS} FROM audience_problem_maps WHERE topic_id = %s "
                            "ORDER BY created_at DESC LIMIT 1", (str(topic_id),))
                row = cur.fetchone()
    except Exception as exc:  # noqa: BLE001
        if type(exc).__name__ == "UndefinedTable":
            return None
        raise
    return _row(row) if row else None


# --- pipeline entry points ------------------------------------------------------------------

def sweep_seconds(mode: str | None, remaining: float | None) -> float:
    """The sweep's own ceiling: shorter in quick mode, never more than the
    run has left minus what ideation and one script need."""
    base = QUICK_SWEEP_SECONDS if mode == "quick" else SWEEP_SECONDS
    if remaining is None:
        return base
    return max(5.0, min(base, float(remaining) - 150.0 if mode != "quick" else
                        float(remaining) - 40.0))


def finish(run_id: str, topic: dict, swept: dict, *, youtube_records: list[dict],
           channel_id: str | None, deadline_at: float | None = None,
           coverage_search: bool = True) -> dict:
    """Swept records -> problem map (with coverage) -> persisted. Returns the
    map ``{problems, evidence, reason, stats, plan}`` with public problems."""
    plan = swept.get("plan") or research_plan.build(topic)
    result = build(topic, plan, swept.get("records") or [], youtube_records=youtube_records)
    if result["problems"]:
        attach_coverage(result, topic, plan, youtube_records, search=coverage_search,
                        deadline_at=deadline_at)
    result["stats"]["sweep"] = swept.get("counters") or {}
    result["problems"] = [public(p) for p in result["problems"]]
    try:
        save(run_id, topic.get("id"), channel_id, result, plan)
        result["stats"]["persisted"] = True
    except Exception as exc:  # noqa: BLE001 - the run keeps the map in its cache
        result["stats"]["persisted"] = False
        result["stats"]["persist_error"] = type(exc).__name__
    result["plan"] = compact_plan(plan)
    return result


def evidence_records(swept: dict, result: dict) -> list[dict]:
    """The swept records that back a problem, as storable evidence records
    (``store_evidence`` shape)."""
    ids = {eid for p in result.get("problems") or [] for eid in p.get("evidence_ids") or []}
    out = []
    for record in swept.get("records") or []:
        if evidence_id(record) in ids:
            out.append({k: record.get(k) for k in (
                "provider", "method", "source_url", "external_id", "title", "summary",
                "published_at", "fingerprint", "retrieved_at")})
    return out


is_problem = _is_problem      # public names for the pipeline's fallback
engagement = _engagement


def start_sweep(topic: dict, user: dict | None, *, mode: str | None,
                remaining: float | None) -> dict:
    """Run one sweep now (called on a background thread at retrieval start).
    Returns the sweep result plus ``started`` (monotonic) for timing."""
    started = time.monotonic()
    seconds = sweep_seconds(mode, remaining)
    try:
        out = sweep(topic, user=user, seconds=seconds, use_model=mode != "quick")
    except Exception as exc:  # noqa: BLE001 - the stage reports it
        out = {"plan": research_plan.build(topic), "records": [],
               "counters": {"error": f"{type(exc).__name__}: {str(exc)[:200]}"}}
    out["started"] = started
    out["ceiling_seconds"] = seconds
    return out


def run_stage(run_id: str, topic: dict, user: dict, *, records: list[dict],
              pending=None, channel_id: str | None, mode: str | None,
              deadline_epoch: float | None, run_started: float,
              coverage_search: bool = True) -> dict:
    """The run's "audience" stage: wait for the sweep started at retrieval
    (or run one now), build and persist the map. Never raises.

    Returns ``{problems, evidence, reason, plan, stats, timing, store}`` where
    ``store`` are the evidence records to add to the topic's evidence."""
    remaining = (deadline_epoch - time.time()) if deadline_epoch else None
    swept = None
    if pending is not None:
        try:
            swept = pending.result(timeout=max(1.0, SWEEP_SECONDS + MODEL_WAIT_SECONDS + 2))
        except Exception:  # noqa: BLE001 - run it inline instead
            swept = None
    if swept is None:
        swept = start_sweep(topic, user, mode=mode, remaining=remaining)
    deadline_at = None
    if deadline_epoch:
        deadline_at = time.monotonic() + max(0.0, deadline_epoch - time.time() - 150.0)
    try:
        result = finish(run_id, topic, swept, youtube_records=[
            r for r in records if r.get("provider") == "youtube"],
            channel_id=channel_id, deadline_at=deadline_at, coverage_search=coverage_search)
    except Exception as exc:  # noqa: BLE001 - an empty map with the real reason
        result = {"problems": [], "evidence": [], "plan": compact_plan(swept.get("plan") or {}),
                  "reason": f"problem mapping failed: {type(exc).__name__}",
                  "stats": {"sweep": swept.get("counters") or {}}}
    counters = swept.get("counters") or {}
    sweep_started = float(swept.get("started") or run_started)
    first = counters.get("first_evidence_seconds")
    result["timing"] = {
        "sweep_started_seconds": round(sweep_started - run_started, 2),
        "first_evidence_seconds": (round(sweep_started - run_started + first, 2)
                                   if first is not None else None),
        "sweep_seconds": counters.get("seconds"),
        "problem_map_seconds": round(time.monotonic() - run_started, 2),
        "ceiling_seconds": swept.get("ceiling_seconds"),
    }
    result["store"] = evidence_records(swept, result)
    # Ledger every request this stage made (YouTube search.list = 100 units).
    try:
        from .intelligence import record_usage

        reqs = {p: int(e.get("requests") or 0)
                for p, e in (counters.get("sources") or {}).items() if e.get("requests")}
        searched = int((result.get("stats") or {}).get("youtube_coverage_searches") or 0)
        if searched:
            reqs["youtube"] = reqs.get("youtube", 0) + searched
        if reqs:
            record_usage({"requests_by_provider": reqs})
        result["stats"]["requests_by_provider"] = reqs
    except Exception:  # noqa: BLE001 - bookkeeping only
        pass
    return result
