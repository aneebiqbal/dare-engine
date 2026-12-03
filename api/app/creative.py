"""Creative intelligence: developed production concepts and a bounded critic.

A broad subject is not a video. `qualification.py` scores evidence; this module
is about the *idea itself*: does it name a specific audience problem, a premise
the creator can film, a demonstration with a visible result, and a transformation
the viewer can expect?

Two independent layers, both labelled:

* `defects` is deterministic. It refuses the broad-subject patterns the local
  model reliably falls back to, so a weak generation cannot hide behind a
  citation. It never invents a better idea.
* `critique` is one bounded model pass over a shortlist. It may name a defect
  the deterministic rules miss, but a model criticism is never treated as
  ground truth; the deterministic gate is what rejects a candidate.

The concept fields are stored on the idea so the production dossier and script
can use them.
"""
from __future__ import annotations

import json
import re

from .ai import run_ai
from .config import settings

# --- deterministic defect detection ---------------------------------------

# Packaging that describes a subject rather than a video. Ordered so the most
# specific pattern wins when several match.
GENERIC_TITLE = re.compile(
    r"(\bfor beginners\b|\bbeginners?\b.*\b(guide|tutorial|course|class)\b|"
    r"\b(step[- ]by[- ]step|complete|ultimate|comprehensive|definitive)\b|"
    r"\bguide to\b|\b(a|an|the|your) ([a-z'’-]+ ){0,2}guide\b|"
    r"\btutorial\b|\bexplained\b|\bquestions? (and|&) answers?\b|"
    r"\btips?( and| &) (tricks|strategies|hints)\b|\bbest practices\b|"
    r"\bshowcase\b|\bhighlight\b|\bmontage\b|\bdeep dive\b|"
    r"\btop \d+\b|\bfuture of\b|\beverything you need\b|"
    r"\bintroduction to\b|\boverview of\b|\bwalkthrough\b|"
    r"\bfull course\b|\bcrash course\b|\bmasterclass\b|"
    r"\bcommon (errors?|mistakes?|problems?) (and|&) solutions?\b|"
    r"\btroubleshooting\b|\bhow to (build|make|create|start|use|learn)\b|"
    r"\bwhat you need to know\b|\ba look (at|ahead)\b|\bthe truth about\b|"
    r"\bwhy .{0,30} matters\b|\bevolution of\b|\bimpact of\b)",
    re.I,
)

# A promise that could be attached to any video in the niche.
GENERIC_PROMISE = re.compile(
    r"\b(you'?ll (learn|gain|understand|discover|know|get)|"
    r"by the end of this (video|tutorial)|"
    r"gain (experience|confidence|a deeper understanding)|"
    r"immerse yourself|explore|unlock|master the fundamentals|"
    r"boost your|take your .{0,20} to the next level|"
    r"everything you need|learn the (basics|fundamentals))\b",
    re.I,
)

# A concrete, filmable act: a number, a first-person test, or a named object.
_NUMBER = re.compile(r"\b\d+([.,]\d+)?\b")
_FIRST_PERSON_TEST = re.compile(
    r"\b(i|my|we)\b.{0,40}\b(tried|tested|timed|measured|built|broke|fixed|"
    r"compared|ran|attempted|gave up|failed|shipped|rebuilt|switched|wired|"
    r"added|triggered|caught|rewrote|launched|migrated|removed|replaced|"
    r"doubled|halved|saved|lost|found|proved|disproved|ran|set up|broke)\b",
    re.I,
)
_RESULT_VERB = re.compile(
    r"\b(tested|measured|timed|compared|benchmarked|broke|fixed|built|"
    r"rebuilt|shipped|launched|migrated|removed|replaced|cut|doubled|halved|"
    r"saved|lost|found|proved|disproved|wired|added|triggered|caught|"
    r"rewrote|set up|ran)\b",
    re.I,
)
# An imperative generic verb at the start is the classic broad-subject title.
_IMPERATIVE_GENERIC = re.compile(
    r"^(build|building|make|making|create|creating|learn|learning|discover|"
    r"discovering|explore|exploring|understand|understanding|master|mastering|"
    r"start|starting|getting started|how to|top \d+|"
    r"the (future|ultimate|complete|definitive))\b",
    re.I,
)

DEFECTS = (
    "GENERIC_TOPIC", "WEAK_VIEWER_PROMISE", "NO_DIFFERENTIATION",
    "NO_DEMONSTRABLE_PAYOFF", "UNSUPPORTED_URGENCY", "IMPLAUSIBLE_PRODUCTION",
    "CLICKBAIT_MISMATCH", "COPIED_CONCEPT", "EVIDENCE_MISMATCH",
    "REPETITIVE_FORMAT", "UNVERIFIED_OUTCOME_CLAIM",
)

# A concept is a proposal until the creator has actually run it. The model must
# say which of these it is; a title that asserts a measured outcome while the
# concept is only proposed is exactly the fabrication the critic exists to stop.
EXPERIMENT_STATUSES = (
    "PROPOSED_EXPERIMENT",
    "CREATOR_SUPPLIED_EXPERIENCE",
    "VERIFIED_COMPLETED_EXPERIMENT",
    "OBSERVED_EXTERNAL_RESULT",
    "HYPOTHETICAL_OUTCOME",
)
# Statuses that may honestly carry an asserted result.
OUTCOME_SUPPORTED = ("CREATOR_SUPPLIED_EXPERIENCE", "VERIFIED_COMPLETED_EXPERIMENT",
                     "OBSERVED_EXTERNAL_RESULT")

# A first-person past-tense test or an explicit measured result in the title.
_ASSERTS_OUTCOME = re.compile(
    r"\b(i|we)\b.{0,40}\b(broke|fixed|caught|tested|timed|measured|ran|built|"
    r"compared|rebuilt|shipped|launched|migrated|removed|replaced|proved|"
    r"disproved|won|lost|saved|cut|doubled|halved)\b"
    r"|\b\d+\s*(%|percent|x\b|bugs?|errors?|seconds?|minutes?|hours?|rows?|"
    r"tests?|times|days?)\b"
    # A third-person measured result ("the feature that cuts editing time in
    # half", run 2aa4ac9b) is still a result nobody has produced yet.
    r"|\b(cuts?|halves|halved|doubles?|doubled|triples?|slashes?|saves?|"
    r"boosts?|speeds?\s+up)\b.{0,40}\b(in half|by half|by \d+|twice|"
    r"\d+\s*(%|x|times))"
    r"|\b(twice as (fast|quick)|\d+\s*x\s+faster|\d+\s+times\s+faster)\b",
    re.I,
)


# A named, concrete subject: a mixed-case product name (DaVinci, PostgreSQL,
# macOS), an acronym (API, ORM, CSS), a name joined to a version (Django 5,
# Python 3.12) or a letters-and-digits identifier (Qwen2.5, M3). A bare number
# is not a subject.
_NAMED_TOKEN = re.compile(
    r"\b(?:[A-Z][a-z]+[A-Z][A-Za-z]*|[a-z]+[A-Z][A-Za-z]*|[A-Z]{2,6}s?|"
    r"[A-Z][A-Za-z]+\s\d+(?:\.\d+)*|[A-Za-z]+\d+(?:\.\d+)*[A-Za-z]*)\b"
)
# A concrete act on camera, in any tense: a proposal ("breaking five
# migrations") must score the same as a claimed result ("I broke…"), or the
# scoring itself pushes the model toward inventing outcomes.
_ACT = re.compile(
    r"\b(break\w*|broke|broken|test\w*|tim(?:e|ed|es|ing)|measur\w*|compar\w*|"
    r"benchmark\w*|build\w*|built|rebuil\w*|fix\w*|migrat\w*|replac\w*|"
    r"remov\w*|port(?:s|ed|ing)?|run|ran|running|trac(?:e|ed|es|ing)|debug\w*|"
    r"recreat\w*|reproduc\w*|cook\w*|weigh\w*|install\w*|upgrad\w*|"
    r"downgrad\w*|swap\w*|switch\w*|convert\w*|render\w*|export\w*|"
    r"record\w*|undo\w*|side by side|against|versus|vs)\b",
    re.I,
)


def names_subject(text: str) -> bool:
    """True when the text names a concrete subject rather than a broad topic.

    In a sentence-case title a capitalised word after the first is a proper
    noun ("Breaking Django migrations…"). A Title-Cased title capitalises every
    word, so there only the stronger shapes in ``_NAMED_TOKEN`` count.
    """
    text = (text or "").strip()
    if not text:
        return False
    if _NAMED_TOKEN.search(text):
        return True
    words = re.findall(r"[A-Za-z][A-Za-z'+#.-]*", text)
    if len(words) < 2:
        return False
    capitalised = [w for w in words if w[0].isupper()]
    title_cased = len(capitalised) > len(words) / 2
    return not title_cased and any(w[0].isupper() for w in words[1:])


def title_specificity(title: str) -> int:
    """0-4 how concretely the title names the video. A labelled heuristic.

    Rewards naming a concrete subject and a concrete act on camera. It does
    NOT reward a number, a question mark or a first-person past-tense test:
    those reward the look of specificity, and rewarding them taught the model
    to invent measurements and results ("2 settings broke my export").
    Generic packaging and an imperative generic opening penalise the score.
    """
    title = (title or "").strip()
    if not title:
        return 0
    score = 1
    if len(title) >= 25:
        score += 1
    if names_subject(title):
        score += 1
    if _ACT.search(title):
        score += 1
    if GENERIC_TITLE.search(title) or _IMPERATIVE_GENERIC.search(title):
        score -= 2
    return max(0, min(score, 4))


def _concept(candidate: dict) -> dict:
    concept = candidate.get("concept")
    if isinstance(concept, dict):
        return concept
    # Accept flat fields too, so an older caller or a hand-written candidate
    # still gets checked.
    return {k: candidate.get(k) for k in CONCEPT_FIELDS if candidate.get(k)}


CONCEPT_FIELDS = (
    "audience_problem", "premise", "demonstration",
    "visible_result", "viewer_transformation", "unique_contribution",
    "experiment_status",
)


def _filled(text: str, min_len: int) -> bool:
    """A concept field is filled when it is long enough to be a real answer."""
    return len((text or "").strip()) >= min_len


# Filler that describes the format rather than the contribution. A long,
# specific contribution can still mention "tutorial" or "video"; a short one that
# only says "a comprehensive resource" is a non-answer.
_FILLER = re.compile(
    r"^(a|an|the)?\s*(comprehensive|complete|detailed|practical|useful|"
    r"helpful|valuable|essential|informative|effective|structured)?\s*"
    r"(guide|resource|tutorial|video|overview|introduction|explanation)s?\b",
    re.I,
)


def defects(candidate: dict, records: list[dict] | None = None,
            existing_titles: list[str] | None = None) -> list[str]:
    """Deterministic creative defects for one candidate. Labelled, never final.

    The title carries the primary signal: a broad subject with generic packaging
    is rejected even when the concept fields are filled. The concept fields then
    catch a specific title with no real demonstration behind it.
    """
    out: list[str] = []
    title = (candidate.get("title") or "").strip()
    angle = (candidate.get("angle") or "").strip()
    promise = (candidate.get("promise") or "").strip()
    concept = _concept(candidate)

    if not title:
        return ["GENERIC_TOPIC"]
    spec = title_specificity(title)
    if spec < 2 or len(title) < 12:
        out.append("GENERIC_TOPIC")
    elif GENERIC_TITLE.search(title) and spec < 3:
        out.append("GENERIC_TOPIC")

    if (
        GENERIC_PROMISE.search(promise)
        and not _NUMBER.search(promise)
        and not _RESULT_VERB.search(promise)
    ):
        out.append("WEAK_VIEWER_PROMISE")

    demo = concept.get("demonstration") or ""
    visible = concept.get("visible_result") or ""
    if not _filled(demo, 15) and not _filled(visible, 12):
        out.append("NO_DEMONSTRABLE_PAYOFF")
    contribution = (concept.get("unique_contribution") or "").strip()
    if not _filled(contribution, 10) or (
        len(contribution) < 45 and _FILLER.match(contribution)
    ):
        out.append("NO_DIFFERENTIATION")
    premise = (concept.get("premise") or "").strip()
    if not _filled(premise, 20) or (len(premise) < 45 and _FILLER.match(premise)):
        out.append("NO_DIFFERENTIATION")

    # A title that promises a measured result the concept never demonstrates is
    # a mismatch, not a hook.
    if spec >= 3 and not _filled(demo, 15):
        out.append("CLICKBAIT_MISMATCH")

    if existing_titles:
        key = " ".join(title.lower().split())
        if any(key == " ".join(t.lower().split()) for t in existing_titles):
            out.append("COPIED_CONCEPT")

    seen_angle = (candidate.get("_seen_angle") or "").strip().lower()
    if seen_angle and seen_angle == angle.lower():
        out.append("REPETITIVE_FORMAT")

    # A title or visible result that states an outcome nobody has produced is
    # an invented result, not a hook. It is rejected here, before a script is
    # paid for — not merely flagged for the creator to catch later.
    if outcome_pending(candidate):
        out.append("UNVERIFIED_OUTCOME_CLAIM")
    return list(dict.fromkeys(out))


def outcome_pending(candidate: dict) -> bool:
    """True when the concept asserts a result it has not actually produced.

    A proposed experiment may honestLY say "I will break five migrations"; it
    may not ship "I caught 7 bugs" as if it already happened. The creator
    confirms the outcome before the idea can be approved for publication.
    """
    concept = _concept(candidate)
    status = concept.get("experiment_status") or "PROPOSED_EXPERIMENT"
    if status in OUTCOME_SUPPORTED:
        return False
    return bool(
        _ASSERTS_OUTCOME.search(candidate.get("title") or "")
        or _ASSERTS_OUTCOME.search(concept.get("visible_result") or "")
    )


def concept_score(candidate: dict) -> int:
    """0-4 how developed the concept is. Used for ranking, never as a gate."""
    concept = _concept(candidate)
    score = title_specificity(candidate.get("title") or "")
    if _filled(concept.get("demonstration"), 25):
        score += 1
    return min(score, 4)


def diversity(candidates: list[dict]) -> dict:
    """Structural diversity across a shortlist. Labelled, deterministic.

    Two concepts are near-duplicates when their title tokens overlap heavily or
    their demonstration is the same act. Genuinely different production
    experiences are kept; superficial wording variants are flagged.
    """
    def tokens(text):
        return {w for w in re.findall(r"[^\W_]+", (text or "").lower(), re.UNICODE)
                if len(w) > 3}

    pairs = []
    for i in range(len(candidates)):
        for j in range(i + 1, len(candidates)):
            a, b = candidates[i], candidates[j]
            ta, tb = tokens(a.get("title")), tokens(b.get("title"))
            overlap = len(ta & tb) / max(len(ta), 1) if ta else 0.0
            da = (a.get("concept") or {}).get("demonstration") or a.get("demonstration") or ""
            db = (b.get("concept") or {}).get("demonstration") or b.get("demonstration") or ""
            dd = len(tokens(da) & tokens(db)) / max(len(tokens(da)), 1) if tokens(da) else 0.0
            if overlap >= 0.7 or dd >= 0.7:
                pairs.append({"a": i, "b": j, "title_overlap": round(overlap, 2),
                              "demonstration_overlap": round(dd, 2)})
    return {
        "candidates": len(candidates),
        "near_duplicates": pairs,
        "diverse": not pairs,
    }


# --- concept-first generation ----------------------------------------------

# A worked example is not decoration: measured on the local 14B model, a rule
# list alone still produced the evidence title verbatim, while one concrete
# example moved the larger model to a filmable concept.
CONCEPT_INSTRUCTION = (
    "\n\nA broad subject is NOT a video. For each candidate you must develop a "
    "production concept:\n"
    "  audience_problem     the exact person and the exact friction they hit\n"
    "  premise              the one-sentence idea a viewer would remember\n"
    "  demonstration        the concrete thing the creator will build, run, "
    "compare or break on camera\n"
    "  visible_result       what the viewer literally sees at the end\n"
    "  viewer_transformation the change in the viewer's ability or behaviour\n"
    "  unique_contribution  what only this creator could make\n"
    "  experiment_status    PROPOSED_EXPERIMENT (you have not run it yet), "
    "CREATOR_SUPPLIED_EXPERIENCE, VERIFIED_COMPLETED_EXPERIMENT, "
    "OBSERVED_EXTERNAL_RESULT, or HYPOTHETICAL_OUTCOME\n\n"
    "If the experiment has not been run, set experiment_status to "
    "PROPOSED_EXPERIMENT and describe the outcome you EXPECT, not a result you "
    "already have. Never present a proposed result as a completed fact.\n\n"
    "The title must name the specific tool, feature, document or situation the "
    "video is about and the concrete thing that happens to it on camera. A "
    "number, a question mark or an 'I tried' opener is not specificity: never "
    "add one to make a title look specific, and never invent a version number. "
    "A title states an outcome ONLY when experiment_status is "
    "VERIFIED_COMPLETED_EXPERIMENT, CREATOR_SUPPLIED_EXPERIENCE or "
    "OBSERVED_EXTERNAL_RESULT; a proposed experiment's title names what the "
    "video will test, not what it found. Never use the "
    "bare subject plus 'for beginners', 'guide', 'tutorial', 'questions', "
    "'tips', 'review', 'showcase', 'deep dive', 'the future of', 'top N' or "
    "'a comprehensive guide'. Do not copy an evidence title.\n"
    "These words also get a concept rejected, so never use them in a title: "
    "'explained', 'how to build/make/create/start/use/learn', 'step-by-step', "
    "'complete', 'ultimate', 'what you need to know', 'the truth about', "
    "'why X matters', 'the impact of', 'the evolution of', 'overview', "
    "'introduction to', 'crash course', 'best practices'; and never open a "
    "title with Understanding, Exploring, Discovering, Learning or Mastering.\n"
    "The promise names the concrete thing the viewer walks away with. Never "
    "write 'you'll learn', 'you'll understand', 'discover', 'explore', "
    "'unlock' or 'gain a deeper understanding'.\n"
    "why_now says why this is worth making for this audience. Use words like "
    "'this week', 'latest', 'recently' or 'breaking' ONLY when you cite an "
    "evidence item published in the last 7 days.\n"
    "On an explainer channel the demonstration is a concrete on-screen "
    "walk-through: a chart built step by step, a real document read on "
    "screen, a worked example using figures from the evidence, a map or a "
    "timeline. It is still something the viewer watches happen.\n"
    "Each evidence item has an `authority`. Build the concept on official, "
    "authoritative and news items and cite them; a `video` item only shows "
    "what audiences already watch, so cite one to show the gap you fill, never "
    "as the source of a fact.\n"
    "Keep every field to one or two sentences.\n\n"
    "Example of the standard (a different niche, to show the shape only):\n"
    "  Bad:  'How to make shawarma at home'\n"
    "  Good: 'Home shawarma without the hard-to-find spice, cooked side by side "
    "against the takeaway' (experiment_status PROPOSED_EXPERIMENT) — premise: "
    "home cooks assume the dish needs ingredients they cannot get; "
    "demonstration: cook the same plate twice, once with the hard-to-find "
    "ingredient and once without, weigh both and taste side by side; visible "
    "result: a two-row table of cost, weight and the taste call, filled in on "
    "camera. The title says what will be tested, never what was found.\n"
)


# --- bounded model critique ------------------------------------------------

CRITIQUE_SYSTEM = (
    "You are a demanding editorial critic. For each candidate concept, decide "
    "whether it is a specific, filmable video or a broad subject in disguise. "
    "Check: a named audience problem, a premise the creator can actually film, a "
    "demonstration with a visible result, a real viewer transformation, and a "
    "contribution only this creator could make. Reject a concept whose title is "
    "the subject plus 'for beginners', 'guide', 'tutorial', 'questions', 'tips', "
    "'review' or 'deep dive'. Never invent evidence. Return JSON only."
)
CRITIQUE_SCHEMA = {
    "type": "object",
    "properties": {
        "criticisms": {
            "type": "array",
            "maxItems": 6,
            "items": {
                "type": "object",
                "additionalProperties": False,
                "properties": {
                    "index": {"type": "integer", "minimum": 0},
                    "defect": {"type": "string", "enum": list(DEFECTS)},
                    "reason": {"type": "string", "minLength": 10},
                },
                "required": ["index", "defect", "reason"],
            },
        }
    },
    "required": ["criticisms"],
}


def critique(user: dict, candidates: list[dict], records: list[dict],
             creator: dict | None = None) -> tuple[list[dict], bool]:
    """One bounded critique pass. Returns (criticisms, fallback)."""
    if not candidates:
        return [], True
    payload = [
        {
            "index": i,
            "title": c.get("title"),
            "angle": c.get("angle"),
            "promise": c.get("promise"),
            "concept": _concept(c),
            "sources": c.get("sources") or [],
        }
        for i, c in enumerate(candidates)
    ]
    prompt = (
        f"Channel niche: {(creator or {}).get('niche') or 'unspecified'}\n"
        f"Creator expertise: {', '.join((creator or {}).get('expertise') or []) or 'unspecified'}\n"
        f"Evidence titles: {json.dumps([r.get('title') for r in records[:8]], ensure_ascii=False)}\n\n"
        "Candidates:\n" + json.dumps(payload, ensure_ascii=False)
    )
    model = settings.creative_model or settings.script_model or None
    result, fallback = run_ai(
        user, "research", "creative_critique", CRITIQUE_SYSTEM, prompt,
        CRITIQUE_SCHEMA, model=model, durable=True,
    )
    if fallback or not result:
        return [], True
    out = []
    for item in result.get("criticisms", []):
        index = item.get("index")
        if not isinstance(index, int) or not (0 <= index < len(candidates)):
            continue
        if item.get("defect") not in DEFECTS:
            continue
        out.append({
            "index": index,
            "title": candidates[index].get("title"),
            "defect": item["defect"],
            "reason": (item.get("reason") or "")[:300],
            "source": "model_critique",
        })
    return out, False


def merge_defects(candidate: dict, model_defects: list[str]) -> list[str]:
    """Union of deterministic and model defects, de-duplicated and ordered."""
    combined = [*defects(candidate), *(model_defects or [])]
    return [d for d in DEFECTS if d in combined]
