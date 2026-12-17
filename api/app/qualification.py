"""M2 opportunity qualification: hard gates, classification, evidence-fed scoring.

The deterministic rubric in `shared/editorial.py` stays the arithmetic. What
changes is the *evidence* fed into it and the gates applied before a candidate
may lead. A model opinion is never counted as factual evidence; subjective
judgement is rated separately and marked unevidenced.
"""
from __future__ import annotations

import datetime
import re

from . import calibration
from . import demand
from .scripts import _tokens
from editorial import DIMENSIONS, score_opportunity

QUALIFICATION_VERSION = "ccie-qualification-2"

# Owner direction 2026-12-05: an idea can be about anything, but it has to read
# as a *curious* video. `creative.quality_scores` rates curiosity 0-4; a
# candidate below this floor is a topic, not a video.
#
# Calibrated 2026-12-05 against 12 real concepts the model produced for one
# topic (all 12 scored 0 before the scorer learned to read the hook; after, the
# distribution was five 0s, six 1s and one 2). A floor of 2 rejected every real
# idea and cost two extra 350-430 s model rounds per run; a floor of 1 keeps the
# seven that ask a genuine question and rejects the five that only state a
# subject. Raise it only with reviewed human judgements, not by intuition.
CURIOSITY_FLOOR = 1


def _is_observable_experiment(candidate: dict) -> bool:
    """Whether a self-declared experiment actually shows something happen.

    A declared experiment is normally exempt from the viewer-experience gate:
    the owner's directive is that an original experiment is not refused for
    lacking a historical audience. But a small model labels *explanations* as
    ``PROPOSED_EXPERIMENT`` too ("Exploring Apple's Harbor app and how it handles
    local AI models"), which would exempt every subject overview. Mission 031.1
    closes the same hole through the declared archetype: the exemption now
    requires an observable experiment *class* (a real tool experiment, an
    original interactive invention, a software comparison or a creative
    challenge) and an observable result. A visual explanation or a simulation
    that only promises an understanding is not an experiment, and the gate
    applies.
    """
    from . import creative

    if creative.experiment_class(candidate) not in creative.OBSERVABLE_CLASSES:
        return False
    status = str((candidate.get("concept") or {}).get("experiment_status") or "").upper()
    if not calibration.is_declared_experiment(candidate) and status not in {
            "VERIFIED_COMPLETED_EXPERIMENT", "OBSERVED_EXTERNAL_RESULT"}:
        return False
    concept = candidate.get("concept") or {}
    text = " ".join(str(x) for x in (
        concept.get("visible_result"), candidate.get("promise"),
        concept.get("viewer_transformation")) if x)
    return not bool(re.search(
        r"\b(understand|understanding|insight|insights?|clear picture|"
        r"picture of|clarity|sense of|learn|learnt|learned|grasp)\b", text, re.I))

GENERIC_PREMISE = re.compile(
    r"\b(future of|what (we|to) can expect|everything you need|top \d+|"
    r"the ultimate guide|a comprehensive guide|beginner'?s guide|"
    r"a guide to|introduction to|explained|for beginners|"
    r"the truth about|why .{0,20} matters)\b",
    re.I,
)
# Specificity markers: a concrete subject, a named tool, a place. Not a number:
# a number is the look of specificity, and scoring it taught the model to
# invent measurements (owner directive).
_SPECIFIC = re.compile(
    r"\b(python|javascript|rust|go\b|django|react|node|docker|kubernetes|"
    r"arduino|raspberry|excel|sql|gta|mario|zelda|minecraft|arcade|capsule|"
    r"crt|dup(e|licate)|hashing|api|budget|rent|exam|interview)\b",
    re.I,
)
# A claim of recency, not the bare words "now" or "new": "it is now the largest
# asset manager" and "a new way to see it" are not urgency, and treating them
# as such rejected every evergreen concept whose rationale used ordinary prose.
_URGENCY = re.compile(
    r"\b(today|tonight|yesterday|this (week|month|morning)|last week|breaking|"
    r"latest|recently|right now|just (launched|released|announced|published|"
    r"happened|dropped|cut|raised|passed)|(newly|just) (released|announced)|"
    r"new (release|report|data|figures|rule|law|study|announcement|decision)|"
    # "Recent discussions on sustainable living…" citing a 2024 thread (run
    # 60156908) is a recency claim the evidence does not support.
    r"recent (discussions?|threads?|posts?|videos?|uploads?|reports?|studies|"
    r"research|news|changes|updates?|releases?|complaints?|reddit threads?)|"
    r"(newly|just) (posted|uploaded|dropped)|went viral)\b",
    re.I,
)
_PROBLEM = re.compile(
    r"\b(how to|fix|solve|avoid|prevent|replace|alternative|migrate|"
    r"remove|clean|speed up|cheap|free)\b",
    re.I,
)
_EVERGREEN_DAYS = 28


def specificity(text: str) -> int:
    """0-4 how concrete a title/angle/hook/promise is. A labelled heuristic.

    A named subject and a concrete act on camera count. A number or a question
    mark does not: both reward the look of specificity, and rewarding them
    taught the model to invent measurements and results. Same rule as
    ``creative.title_specificity``.
    """
    from . import creative

    text = (text or "").strip()
    if not text:
        return 0
    score = 1
    if len(text) >= 25:
        score += 1
    if creative.names_subject(text) or _SPECIFIC.search(text):
        score += 1
    if creative._ACT.search(text):
        score += 1
    return min(score, 4)


def _text(value) -> str:
    """A creator field as text: a provenance wrapper is unwrapped and a list
    joined, so an unexpected shape degrades a rating instead of crashing the
    run (it once raised AttributeError on a {value, provenance} dict)."""
    if isinstance(value, dict):
        value = value.get("value", "")
    if isinstance(value, (list, tuple)):
        return " ".join(_text(v) for v in value)
    return value if isinstance(value, str) else ("" if value is None else str(value))


def _items(value) -> list[str]:
    """A creator list field as lower-case strings, tolerating a wrapper."""
    if isinstance(value, dict):
        value = value.get("value")
    if isinstance(value, str):
        value = [value]
    return [_text(v).lower() for v in (value or []) if _text(v).strip()]


# --- channel relevance ---------------------------------------------------
# A candidate is developed and narrated only when it belongs on this channel.
# The persona's own answers are the only source: an unset field never gates, so
# nothing is invented for a channel that has not said what it is about.
_CHANNEL_SUBJECT_KEYS = ("interests", "identity", "audience_segments",
                         "positioning", "niche")
_CHANNEL_FORMAT_KEYS = ("formats", "preferred_formats")
_CHANNEL_PRODUCTION_KEYS = ("production_capabilities", "equipment",
                            "production_resources")
_CHANNEL_DISLIKE_KEYS = ("dislikes", "avoid_topics", "avoid_subjects",
                         "exclusions", "boundaries")
_SUBJECT_STOP = frozenset({
    "with", "from", "that", "this", "into", "your", "yours", "their", "them",
    "about", "which", "where", "when", "what", "will", "would", "could",
    "should", "than", "then", "there", "here", "have", "has", "had", "been",
    "being", "does", "done", "made", "make", "makes", "using", "used", "uses",
    "people", "person", "thing", "things", "stuff", "ways", "way", "something",
    "anything", "everything", "really", "very", "much", "more", "most", "some",
    "many", "into", "onto", "over", "under", "again", "also", "just", "like",
    # Two-letter function words: the subject tokenizer keeps 2-character
    # domain terms ("ai", "ml", "5g", "4k"), so it must drop these explicitly.
    "is", "am", "are", "be", "do", "to", "of", "in", "on", "at", "by", "or",
    "as", "it", "my", "me", "we", "us", "he", "she", "its", "and", "the",
    "for", "was", "were", "did", "a", "an", "if", "so", "up", "out", "off",
})
_CHANNEL_STEM_RE = re.compile(r"(?:ing|ed|es|s)$")


def _stem(word: str) -> str:
    """A light stem so 'gaming'/'gameplay' and 'experiments'/'experiment' meet."""
    if word.endswith("ies") and len(word) > 4:
        return word[:-3] + "y"
    root = word
    for suffix in ("ing", "ed", "es", "s"):
        if word.endswith(suffix) and len(word) - len(suffix) >= 3:
            root = word[:-len(suffix)]
            break
    # 'gaming' -> 'game', 'making' -> 'make': restore the dropped silent e.
    if (word.endswith("ing") and len(root) >= 3 and root[-1] not in "aeiou"
            and root[-2] in "aeiou"):
        root += "e"
    if len(root) >= 3 and root[-1] == root[-2] and root[-1] not in "aeiou":
        root = root[:-1]
    return root


def _token_match(a: str, b: str) -> bool:
    """Equal stems, or one a prefix of the other ('game' / 'gameplay')."""
    if a == b:
        return True
    short, long = (a, b) if len(a) <= len(b) else (b, a)
    return len(short) >= 4 and long.startswith(short)


def _token_overlap(candidate: set[str], persona: set[str]) -> set[str]:
    return {p for p in persona if any(_token_match(p, c) for c in candidate)}


def _subject_tokens(text: str) -> set[str]:
    """Stemmed subject tokens, keeping short domain terms.

    The general claim tokenizer drops words of three characters or fewer,
    which silently removed "ai" — the single most important subject word on a
    technology channel — from both the persona and the candidate, so every AI
    concept was judged off-channel.
    """
    return {_stem(w) for w in re.findall(r"[^\W_]+", (text or "").lower(), re.UNICODE)
            if w not in _SUBJECT_STOP}


def _persona_tokens(creator: dict | None, keys: tuple[str, ...]) -> set[str]:
    """Significant stemmed tokens from a persona's declared list fields."""
    out: set[str] = set()
    for key in keys:
        for item in _items((creator or {}).get(key)):
            out |= _subject_tokens(item)
    return out


def candidate_subject(candidate: dict) -> str:
    """The text a channel-relevance decision reads: every field that says what
    the video is actually about, not just the headline."""
    concept = candidate.get("concept") or {}
    parts = [
        candidate.get("title"), candidate.get("angle"), candidate.get("promise"),
        candidate.get("why_now"), candidate.get("hook"),
        concept.get("premise"), concept.get("demonstration"),
        concept.get("visible_result"), concept.get("unique_contribution"),
        concept.get("audience_problem"),
    ]
    return " ".join(str(p) for p in parts if p)


def _phrase_hits(phrase: str, haystack_lower: str, haystack_tokens: set[str]) -> bool:
    """A dislike matches as a phrase or by every significant word it names."""
    if phrase in haystack_lower:
        return True
    words = [_stem(w) for w in _tokens(phrase) if w not in _SUBJECT_STOP]
    return bool(words) and all(
        any(_token_match(w, t) for t in haystack_tokens) for w in words)


def channel_fit(candidate: dict, creator: dict | None) -> dict:
    """How a candidate matches the channel's stored persona.

    Returns the matches it found and the gates they raise. Only a declared
    subject can reject: a channel with no stored interests is never guessed at.
    """
    fit: dict = {"gates": [], "matched": [], "production_match": None,
                 "format_match": None}
    subject = _persona_tokens(creator, _CHANNEL_SUBJECT_KEYS)
    if subject:
        haystack = _subject_tokens(candidate_subject(candidate))
        matched = sorted(_token_overlap(haystack, subject))
        fit["matched"] = matched
        if not matched:
            fit["gates"].append("off_channel_subject")
    production = _persona_tokens(creator, _CHANNEL_PRODUCTION_KEYS)
    if production:
        needed = {_stem(w) for w in _tokens(candidate_subject(candidate))}
        fit["production_match"] = bool(_token_overlap(needed, production))
    formats = _persona_tokens(creator, _CHANNEL_FORMAT_KEYS)
    if formats:
        fit["format_match"] = bool(_token_overlap(
            {_stem(w) for w in _tokens(candidate_subject(candidate))}, formats))
    return fit


def gates(candidate: dict, creator: dict | None,
          records: list[dict], *, steer: dict | None = None) -> list[str]:
    """Every gate a candidate triggers, before three-tier calibration.

    ``hard_gates`` is this filtered to the hard tier; ``score`` partitions the
    raw list so uncertainty and repairable weaknesses are recorded rather than
    dropped.
    """
    gates: list[str] = []
    title = candidate.get("title") or ""
    angle = candidate.get("angle") or ""
    audience = (candidate.get("audience") or "").strip()
    promise = (candidate.get("promise") or "").strip()
    if not audience or len(audience) < 4:
        gates.append("missing_audience")
    if not promise or len(promise) < 8:
        gates.append("missing_audience_value")
    if GENERIC_PREMISE.search(title) and specificity(title) < 3:
        gates.append("generic_premise")
    if not candidate.get("sources"):
        gates.append("fabricated_evidence")
    if _URGENCY.search(candidate.get("why_now") or ""):
        stamps = [
            r.get("published_at") for r in records
            if r.get("source_url") in set(candidate.get("sources") or [])
            and r.get("published_at")
        ]
        fresh = False
        for stamp in stamps:
            try:
                age = (
                    datetime.datetime.now(datetime.timezone.utc)
                    - datetime.datetime.fromisoformat(str(stamp).replace("Z", "+00:00"))
                ).days
                if age <= 7:
                    fresh = True
            except ValueError:
                continue
        if not fresh:
            gates.append("unsupported_urgency")
    if creator:
        avoid = set(_items(creator.get("avoid_topics"))) | set(
            _items(creator.get("dislikes")))
        exclusions = set(_items(creator.get("exclusions"))) | set(
            _items(creator.get("avoid_subjects")))
        haystack = f"{title} {angle}".lower()
        haystack_tokens = {_stem(w) for w in _tokens(f"{title} {angle}")}
        if any(_phrase_hits(a, haystack, haystack_tokens)
               for a in avoid | exclusions if a):
            gates.append("incompatible_creator_preferences")
        existing = creator.get("existing_ideas") or creator.get("prior_ideas") or []
        dup = near_duplicate_gate(candidate, existing)
        if dup:
            gates.append(dup)
    # Channel relevance: a candidate the persona's own answers exclude is
    # rejected before a script is paid for. Only declared fields gate.
    for code in channel_fit(candidate, creator)["gates"]:
        if code not in gates:
            gates.append(code)
    from . import creative, playbook

    for code in creative.entertainment_block_codes(candidate):
        lowered = code.lower()
        if lowered not in gates:
            gates.append(lowered)
    if playbook.is_tech_entertainment_channel(creator):
        if not playbook.allows_generic_packaging(candidate, steer):
            generic = set(creative.defects(candidate)) & playbook.GENERIC_ENTERTAINMENT_DEFECTS
            if generic:
                gates.append("generic_entertainment_packaging")
            boring = {
                c for c in creative.entertainment_block_codes(candidate)
                if c in ("TECHNICAL_EXPLANATION", "BORING_SUMMARY", "ARTICLE_RECOMMENDATION")
            }
            if boring:
                gates.append("boring_tech_entertainment")
    # Three-tier calibration: only a hard gate rejects. Uncertainty and
    # repairable weaknesses are recorded so a bounded creative pass can address
    # them; they are not hidden and they are not refused outright.
    return list(dict.fromkeys(gates))


def hard_gates(candidate: dict, creator: dict | None,
               records: list[dict], *, steer: dict | None = None) -> list[str]:
    """The hard-rejection gates only. Each is a documented integrity reason."""
    return calibration.partition(gates(candidate, creator, records, steer=steer),
                                 candidate)["gates"]


def classify_opportunity(candidate: dict, records: list[dict],
                         signals: list[dict]) -> str:
    """One of the plan's opportunity classes. Deterministic, labelled."""
    observed = [
        s for s in signals if s.get("classification") == "OBSERVED_DEMAND"
    ]
    cited_urls = set(candidate.get("sources") or [])
    # A candidate that cites nothing must not inherit the whole run pack: the
    # class would then describe the topic, not the candidate.
    cited = [r for r in records if r.get("source_url") in cited_urls]
    stamps = [r.get("published_at") for r in cited if r.get("published_at")]
    newest = None
    for stamp in stamps:
        try:
            moment = datetime.datetime.fromisoformat(str(stamp).replace("Z", "+00:00"))
        except ValueError:
            continue
        newest = moment if newest is None or moment > newest else newest
    age_days = (
        (datetime.datetime.now(datetime.timezone.utc) - newest).days
        if newest else None
    )
    providers = {r.get("provider") for r in cited}
    title = (candidate.get("title") or "").lower()
    if observed and any(
        (s.get("subject") or "").lower()[:20] in title or title[:20] in (s.get("subject") or "").lower()
        for s in observed
    ):
        return "UNANSWERED_AUDIENCE_QUESTION"
    if _PROBLEM.search(candidate.get("angle") or "") or _PROBLEM.search(title):
        return "PRACTICAL_PROBLEM"
    if age_days is not None and age_days <= 3 and len(providers) >= 2:
        return "BREAKING_DEVELOPMENT"
    if age_days is not None and age_days <= 10 and len(providers) >= 2:
        return "EMERGING_TOPIC"
    if age_days is not None and age_days >= _EVERGREEN_DAYS:
        return "EVERGREEN_OPPORTUNITY"
    # A subject with many competing videos is saturated, however fresh it is.
    # The old code called any well-covered subject EMERGING_TOPIC.
    videos = sum(1 for r in cited if (r.get("authority") or "") == "video")
    if videos >= 6:
        return "SATURATED_IDEA"
    if len(cited) <= 6:
        return "CONTENT_GAP_HYPOTHESIS"
    return "EMERGING_TOPIC"


def _titles(existing) -> list[str]:
    """Titles from a list of titles or of idea/concept dicts."""
    out = []
    for item in existing or []:
        title = item.get("title") if isinstance(item, dict) else item
        if isinstance(title, str) and title.strip():
            out.append(title)
    return out


def _distinctiveness(candidate: dict, existing_titles: list) -> int:
    """0-4 originality against the channel's existing ideas.

    Uses token Jaccard via ``semantic.jaccard`` (embedding-ready) with a
    fallback to set overlap on titles alone. Dict ideas also compare premise
    text so near-duplicate angles do not hide behind a reworded title.
    """
    from . import semantic

    hay = f"{candidate.get('title') or ''} {candidate.get('angle') or ''} {candidate.get('premise') or ''}"
    if not hay.strip():
        return 0
    best = 0.0
    for item in existing_titles or []:
        if isinstance(item, dict):
            other = f"{item.get('title') or ''} {item.get('angle') or ''} {item.get('premise') or item.get('concept') or ''}"
        else:
            other = str(item or "")
        if not other.strip():
            continue
        best = max(best, semantic.jaccard(hay, other))
    if best >= 0.72:
        return 0
    if best >= 0.45:
        return 2
    if best >= 0.25:
        return 3
    return 4


def near_duplicate_gate(candidate: dict, existing: list) -> str | None:
    """Reject near-duplicates of prior channel ideas. None when distinct.

    Uses both Jaccard (title/angle/premise) and ``creative.concept_similarity``
    so reworded titles with the same demonstration still fail.
    """
    from . import creative

    if _distinctiveness(candidate, existing) == 0:
        return "near_duplicate_existing_idea"
    for item in existing or []:
        if not isinstance(item, dict):
            item = {"title": str(item)}
        sim = creative.concept_similarity(candidate, item)
        score = float(sim.get("similarity") or 0) if isinstance(sim, dict) else float(sim or 0)
        if score >= 0.78:
            return "near_duplicate_existing_idea"
    return None


def _demand_evidenced(observed: list, indirect: list, demand_match: bool,
                      lenses: list[dict], candidate: dict,
                      records: list[dict]) -> bool:
    """Demand must trace to signals, cited evidence, or an evidenced lens.

    A run with no demand signals still passes when the candidate cites a source
    that carries the premise (official, news, or social frustration). Video-only
    citations do not count: they show coverage, not demand.
    """
    if observed and demand_match:
        return True
    if indirect:
        return True
    # Only an audience-question lens is demand. A news article about a release
    # is a new capability, not evidence that anyone asked for this video; the
    # old factual fallback let a candidate with zero demand signals pass.
    if any(l.get("evidence_ids") for l in lenses
           if l.get("lens") == "AUDIENCE_QUESTION"):
        return True
    from . import creative

    cited = creative._cited(candidate, records)
    return any("AUDIENCE_QUESTION" in creative.evidence_lens(r) for r in cited)


def _differentiation_evidenced(candidate: dict, originality: int,
                             lenses: list[dict], prior_titles: list) -> bool:
    concept = candidate.get("concept") if isinstance(candidate.get("concept"), dict) else {}
    contrib = (concept.get("unique_contribution") or candidate.get("contribution")
               or "").strip()
    if len(contrib) >= 12:
        return True
    if originality >= 3 and prior_titles:
        return True
    gap_lenses = {"MISSING_DEMONSTRATION", "UNEXPLORED_COMPARISON",
                  "CONTRADICTORY_ADVICE", "HIDDEN_DISCOVERY"}
    return any(l.get("lens") in gap_lenses and l.get("evidence_ids") for l in lenses)


def score(candidate: dict, records: list[dict], signals: list[dict],
          creator: dict | None, existing_titles: list,
          *, memory_patterns: list[str] | None = None,
          steer: dict | None = None) -> tuple[dict, dict]:
    """Return (editorial, qualification) for one candidate.

    Ratings are computed from evidence; `evidenced` is true only when the
    backing data exists. The weighted total stays in shared/editorial.py.
    The qualification block also carries the creative-quality read
    (``creative.assess``): opportunity lenses, the five transparent scores and
    every defect with its reason.

    ``existing_titles`` may hold bare titles or the channel's idea dicts
    (title, angle, promise, concept, sources). With dicts, the near-duplicate
    gate compares premise, demonstration, promise and payoff, not only the
    title (``creative.concept_similarity``).
    """
    from . import creative

    observed = [s for s in signals if s.get("classification") == "OBSERVED_DEMAND"]
    indirect = [s for s in signals if s.get("classification") == "INDIRECT_DEMAND_SIGNAL"]
    ratings = {dim: 0 for dim in DIMENSIONS}
    evidence = {dim: False for dim in DIMENSIONS}

    audience_text = _text((creator or {}).get("audience")).lower()
    niche = _text((creator or {}).get("niche")).lower()
    from .trending import content_stems

    candidate_terms = content_stems(
        f"{candidate.get('title') or ''} {candidate.get('angle') or ''}")
    demand_match = any(
        content_stems(s.get("subject") or "") & candidate_terms
        for s in observed
    )
    if len(observed) >= 3 and demand_match:
        ratings["audience_relevance"] = 4
        evidence["audience_relevance"] = True
    elif observed and demand_match:
        ratings["audience_relevance"] = 3
        evidence["audience_relevance"] = True
    elif audience_text or niche:
        # Creator-supplied audience is real information, but it is not
        # *observed demand*; keep it unevidenced so coverage stays honest.
        ratings["audience_relevance"] = 2
    elif observed:
        ratings["audience_relevance"] = 2

    if len(observed) >= 3:
        ratings["verified_current_demand"] = 4
        evidence["verified_current_demand"] = True
    elif observed:
        ratings["verified_current_demand"] = 3
        evidence["verified_current_demand"] = True
    elif indirect:
        ratings["verified_current_demand"] = 2
        evidence["verified_current_demand"] = True
    elif records:
        # Stored evidence shows coverage, not audience demand; never treat it as
        # verified demand (owner directive: do not invent demand).
        ratings["verified_current_demand"] = 1

    originality = _distinctiveness(candidate, existing_titles)
    ratings["originality_differentiation"] = originality
    evidence["originality_differentiation"] = bool(_titles(existing_titles)) or originality >= 3

    # Hook and payoff are subjective packaging judgements. Without a human or a
    # separate anchored review they stay unevidenced, however specific they look.
    hook = candidate.get("hook") or ""
    hook_rating = specificity(hook)
    # A hook that names a real problem earns a point; a trailing question mark
    # does not (owner directive: punctuation is not curiosity).
    if _PROBLEM.search(hook):
        hook_rating = min(hook_rating + 1, 4)
    ratings["hook_packaging_potential"] = hook_rating

    payoff = specificity(candidate.get("promise") or "")
    ratings["viewer_value_payoff"] = payoff

    expertise = set(_items((creator or {}).get("expertise")))
    format_pref = _text((creator or {}).get("format")) or None
    fit = 1
    if expertise:
        fit += 1
    if format_pref and candidate.get("platform") == format_pref:
        fit += 1
    if (creator or {}).get("production_resources"):
        fit += 1
    ratings["creator_production_fit"] = min(fit, 4)
    evidence["creator_production_fit"] = bool(expertise or format_pref)

    stamps = [r.get("published_at") for r in records if r.get("published_at")]
    if stamps:
        try:
            newest = max(
                datetime.datetime.fromisoformat(str(s).replace("Z", "+00:00"))
                for s in stamps
            )
            age = (datetime.datetime.now(datetime.timezone.utc) - newest).days
            ratings["timeliness"] = 4 if age <= 1 else 3 if age <= 7 else 2 if age <= 30 else 1
            evidence["timeliness"] = True
        except ValueError:
            pass

    providers = {r.get("provider") for r in records}
    if len(providers) >= 3:
        ratings["evidence_quality"] = 3
        evidence["evidence_quality"] = True
    elif len(providers) >= 2:
        ratings["evidence_quality"] = 2
        evidence["evidence_quality"] = True
    elif providers:
        ratings["evidence_quality"] = 1
        evidence["evidence_quality"] = True

    prior_pool = list(existing_titles or [])
    for text in memory_patterns or []:
        snippet = " ".join(str(text or "").split())
        if len(snippet) >= 12:
            prior_pool.append({"title": snippet[:140], "status": "memory",
                               "concept": {"premise": snippet[:320]}})

    editorial = score_opportunity(ratings, evidence)
    all_gates = gates(candidate, creator, records, steer=steer)
    unsupported = [
        c for c in (candidate.get("claims") or [])
        if c.get("status") in ("UNSUPPORTED", "DISPUTED")
    ]
    classification = classify_opportunity(candidate, records, signals)
    creative_quality = creative.assess(candidate, records, signals, creator,
                                       prior_pool)
    if creative_quality["near_duplicates"]:
        # "Research again" must bring a different premise, not a rewording of
        # an idea the channel already has or rejected.
        all_gates.append("near_duplicate_premise")
    lenses = creative_quality.get("lenses") or []
    if not _demand_evidenced(observed, indirect, demand_match, lenses,
                            candidate, records):
        all_gates.append("no_evidenced_demand")
    originality = ratings.get("originality_differentiation") or 0
    if not _differentiation_evidenced(candidate, originality, lenses, prior_pool):
        all_gates.append("weak_differentiation")
    # Curiosity is the product (owner direction, 2026-12-05: "it could be any
    # idea but we need to make it like a curious video"). A candidate whose
    # premise holds no tension, names no open question and is not anchored in a
    # real audience problem is a topic, not a video. It is a repairable
    # weakness, not an integrity blocker: the refinement pass rewrites the hook
    # before the concept can lead.
    curiosity = (creative_quality.get("scores") or {}).get("curiosity") or {}
    if int(curiosity.get("score") or 0) < CURIOSITY_FLOOR:
        all_gates.append("low_curiosity")
    # A concept must not qualify merely because it has citations and a
    # technically relevant subject (Mission 031). A candidate whose payoff and
    # reach are both at the floor has no interesting viewer experience: nothing
    # to watch and nothing that travels. It is repairable, so the refinement
    # pass gets an actionable reason rather than a silent acceptance.
    payoff_score = (creative_quality.get("scores") or {}).get("payoff") or {}
    reach_score = (creative_quality.get("scores") or {}).get("reach_potential") or {}
    critic = creative_quality.get("viewer_critic") or {}
    if (not critic.get("watchable", True)
            or (int(payoff_score.get("score") or 0) <= 1
                and int(reach_score.get("score") or 0) <= 1)):
        if not _is_observable_experiment(candidate):
            all_gates.append("no_viewer_experience")
    # A simulation is legitimate entertainment; presenting it as proof of real
    # software behaviour is an integrity defect, not a packaging weakness.
    if creative.simulation_presented_as_proof(candidate):
        all_gates.append("simulation_as_proof")
    tiers = calibration.partition(all_gates, candidate)
    qualification = {
        "algorithm_version": QUALIFICATION_VERSION,
        "classification": classification,
        "gates": tiers["gates"],
        "uncertainty": tiers["uncertainty"],
        "repairable": tiers["repairable"],
        "deferred_reasons": ["unsupported_claims"] if unsupported else [],
        "demand": {
            "observed": len(observed),
            "indirect": len(indirect),
            "demand_match": demand_match,
        },
        "signals": [s.get("id") for s in signals[:12]],
        "specificity": {
            "title": specificity(candidate.get("title") or ""),
            "hook": specificity(hook),
            "payoff": payoff,
        },
        "opportunity_lens": creative_quality["primary_lens"],
        "creative_quality": creative_quality,
        "channel_fit": channel_fit(candidate, creator),
    }
    editorial["qualification"] = qualification
    return editorial, qualification
