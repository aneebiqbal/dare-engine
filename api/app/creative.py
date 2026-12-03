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
    r"\bwhy .{0,40} matters?\b|\bevolution of\b|\bimpact of\b|"
    # Explainer and news-recap packaging seen in real runs (a6de0088,
    # 00698bc7): "a timeline of programming's evolution", "What's New".
    r"[a-z]['’]s evolution\b|\btimeline of\b|\bhistory of\b|\bthe rise of\b|"
    r"\bwhat['’]?s new\b|\bnew features in\b|\bwhich is right for you\b)",
    re.I,
)

# A promise that could be attached to any video in the niche.
GENERIC_PROMISE = re.compile(
    r"\b(you'?ll (learn|gain|understand|discover|know|get)|"
    r"by the end of this (video|tutorial)|"
    r"gain (experience|confidence|a deeper understanding)|"
    r"immerse yourself|explore|unlock|master the fundamentals|"
    r"boost your|take your .{0,20} to the next level|"
    r"everything you need|learn the (basics|fundamentals)|"
    r"(a|an) (simple |clear |practical |proven |step-by-step )?framework (for|to)|"
    r"(actionable|valuable|key|deeper) insights?|"
    r"(a|an) (clear|better|deeper|complete) (understanding|picture|map|sense) of)\b",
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
    # Added by the creative-quality pass (docs/creative-quality-review-2026-12-03.md).
    "GENERIC_TUTORIAL", "LISTICLE", "RESTATED_SOURCE", "INVENTED_EXPERIENCE",
    "NEAR_DUPLICATE_PREMISE",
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
    r"|\b\d+\s*(%|percent|x\b(?!\s+(?:users?|posts?|threads?|complaints?|"
    r"accounts?|handles?))|bugs?|errors?|seconds?|minutes?|hours?|rows?|"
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
    catch a specific title with no real demonstration behind it. The reasons
    behind each code are in ``explain_defects``.
    """
    return list(dict.fromkeys(
        f["code"] for f in explain_defects(candidate, records, existing_titles)))


def explain_defects(candidate: dict, records: list[dict] | None = None,
                    existing_titles: list[str] | None = None) -> list[dict]:
    """Every deterministic defect with its reason, the field it was found in
    and the evidence ids it rests on. ``defects`` is the list of codes."""
    out: list[dict] = []

    def add(code: str, reason: str, field: str = "title",
            evidence_ids: list[str] | None = None) -> None:
        out.append({"code": code, "reason": reason, "field": field,
                    "evidence_ids": list(evidence_ids or [])})

    title = (candidate.get("title") or "").strip()
    angle = (candidate.get("angle") or "").strip()
    promise = (candidate.get("promise") or "").strip()
    concept = _concept(candidate)

    if not title:
        add("GENERIC_TOPIC", "no title")
        return out
    spec = title_specificity(title)
    if spec < 2 or len(title) < 12:
        add("GENERIC_TOPIC", f"title specificity {spec}/4: it names a broad "
                             "subject, not a concrete subject and an act on camera")
    elif GENERIC_TITLE.search(title) and spec < 3:
        add("GENERIC_TOPIC", "generic packaging: "
                             f"'{GENERIC_TITLE.search(title).group(0)}'")

    if (
        GENERIC_PROMISE.search(promise)
        and not _NUMBER.search(promise)
        and not _RESULT_VERB.search(promise)
    ):
        add("WEAK_VIEWER_PROMISE", "the promise is a vague learning promise: "
            f"'{GENERIC_PROMISE.search(promise).group(0)}'", "promise")

    demo = concept.get("demonstration") or ""
    visible = concept.get("visible_result") or ""
    if not _filled(demo, 15) and not _filled(visible, 12):
        add("NO_DEMONSTRABLE_PAYOFF", "no demonstration or visible result",
            "demonstration")
    contribution = (concept.get("unique_contribution") or "").strip()
    if not _filled(contribution, 10) or (
        len(contribution) < 45 and _FILLER.match(contribution)
    ):
        add("NO_DIFFERENTIATION", "the unique contribution is missing or filler",
            "unique_contribution")
    premise = (concept.get("premise") or "").strip()
    if not _filled(premise, 20) or (len(premise) < 45 and _FILLER.match(premise)):
        add("NO_DIFFERENTIATION", "the premise is missing or filler", "premise")

    # A title that promises a measured result the concept never demonstrates is
    # a mismatch, not a hook.
    if spec >= 3 and not _filled(demo, 15):
        add("CLICKBAIT_MISMATCH", "a specific title with no demonstration behind it",
            "demonstration")

    if existing_titles:
        key = " ".join(title.lower().split())
        if any(key == " ".join(t.lower().split()) for t in existing_titles):
            add("COPIED_CONCEPT", "the channel already has this exact title")

    seen_angle = (candidate.get("_seen_angle") or "").strip().lower()
    if seen_angle and seen_angle == angle.lower():
        add("REPETITIVE_FORMAT", "the same angle as the previous concept", "angle")

    # A title or visible result that states an outcome nobody has produced is
    # an invented result, not a hook. It is rejected here, before a script is
    # paid for — not merely flagged for the creator to catch later.
    for field, phrase in outcome_assertions(candidate, records):
        add("UNVERIFIED_OUTCOME_CLAIM",
            f"states a result nobody has produced yet: '{phrase}'", field)
    out.extend(quality_findings(candidate, records))
    return out


def outcome_pending(candidate: dict, records: list[dict] | None = None) -> bool:
    """True when the concept asserts a result it has not actually produced.

    A proposed experiment may honestly say "I will break five migrations"; it
    may not ship "I caught 7 bugs" as if it already happened. The creator
    confirms the outcome before the idea can be approved for publication.
    """
    return bool(outcome_assertions(candidate, records))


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
    # Compacted 2026-12-03 (~3,560 -> ~2,300 characters): the 27B paid ~9 ms of
    # prompt evaluation per token before its first token. Every rule is kept;
    # the duplicated banned-word lists are merged into one.
    "\n\nA broad subject is NOT a video. Develop each candidate as a production "
    "concept, one or two sentences per field:\n"
    "  audience_problem: the exact person and the friction they hit\n"
    "  premise: the one-sentence idea a viewer remembers\n"
    "  demonstration: the concrete thing built, run, compared or broken on "
    "camera (on an explainer channel: a chart built step by step, a real "
    "document read on screen, a worked example with figures from the "
    "evidence, a map or a timeline)\n"
    "  visible_result: what the viewer literally sees at the end\n"
    "  viewer_transformation: what the viewer can now do\n"
    "  unique_contribution: what only this creator could make\n"
    "  experiment_status: PROPOSED_EXPERIMENT (not run yet), "
    "CREATOR_SUPPLIED_EXPERIENCE, VERIFIED_COMPLETED_EXPERIMENT, "
    "OBSERVED_EXTERNAL_RESULT or HYPOTHETICAL_OUTCOME\n"
    "Rules:\n"
    "- Never present a proposed result as a completed fact: if it has not "
    "been run, use PROPOSED_EXPERIMENT and describe the outcome you EXPECT. A "
    "title states an outcome ONLY for VERIFIED_COMPLETED_EXPERIMENT, "
    "CREATOR_SUPPLIED_EXPERIENCE or OBSERVED_EXTERNAL_RESULT; otherwise it "
    "names what the video will test.\n"
    "- Never invent a source, statistic, quote, version number or personal "
    "experience.\n"
    "- The title names the specific tool, feature, document or situation and "
    "what happens to it on camera. A number, a question mark or an 'I tried' "
    "opener is not specificity. Do not copy an evidence title.\n"
    "- Titles never use: for beginners, guide, tutorial, explained, "
    "step-by-step, complete, ultimate, comprehensive, deep dive, overview, "
    "introduction to, crash course, best practices, tips, review, showcase, "
    "questions, top N, the future of, the truth about, what you need to know, "
    "why X matters, the impact of, the evolution of, how to "
    "build/make/create/start/use/learn; and never open with Understanding, "
    "Exploring, Discovering, Learning or Mastering.\n"
    "- The promise names the concrete thing the viewer walks away with; never "
    "'you'll learn', 'you'll understand', discover, explore, unlock or 'gain a "
    "deeper understanding'.\n"
    "- why_now says why this audience needs it now; 'this week', 'latest', "
    "'recently' or 'breaking' ONLY when you cite an evidence item from the "
    "last 7 days.\n"
    "- Build on official, authoritative and news items and cite them; a "
    "`video` item only shows what audiences already watch: cite it to show the "
    "gap you fill, never as the source of a fact.\n"
    "Example of the standard (another niche, shape only): Bad: 'How to make "
    "shawarma at home'. Good: 'Home shawarma without the hard-to-find spice, "
    "cooked side by side against the takeaway' (PROPOSED_EXPERIMENT): premise, "
    "home cooks assume they need ingredients they cannot get; demonstration, "
    "cook the plate twice, with and without the ingredient, weigh and taste "
    "both; visible result, a two-row cost/weight/taste table filled in on "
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


def merge_defects(candidate: dict, model_defects: list[str],
                  records: list[dict] | None = None) -> list[str]:
    """Union of deterministic and model defects, de-duplicated and ordered.

    ``records`` is optional: with them, a number or version the evidence
    actually contains is recognised as sourced rather than invented."""
    combined = [*defects(candidate, records), *(model_defects or [])]
    return [d for d in DEFECTS if d in combined]


# --- creative quality: formats, fabrication, lenses, scores ------------------
#
# Every rule below was written against real stored candidates (jobs and runs
# cited in docs/creative-quality-review-2026-12-03.md). Each is a labelled
# heuristic: it returns a reason, the field it fired on and, where it rests on
# evidence, the evidence ids, so a creator can see why a concept was refused.

CREATIVE_QUALITY_VERSION = "creative-quality-2"

# What each new defect means, in words the model can act on when it retries.
# The intelligence engine merges these into its REJECTION_ADVICE.
DEFECT_ADVICE = {
    "GENERIC_TUTORIAL": "it is a how-to the audience can already find; build it "
                        "around a test, comparison or failure the viewer watches "
                        "happen, not a walkthrough",
    "LISTICLE": "it is a list ('top N', 'N mistakes'); pick ONE item and test it "
                "on camera",
    "RESTATED_SOURCE": "it restates a source (release notes, an article, an "
                       "existing video); do something to the subject the source "
                       "did not do",
    "INVENTED_EXPERIENCE": "it reports something the creator never did (an 'I "
                           "tried…' title, an interview, 'my own' footage); "
                           "describe what the video WILL do",
    "NEAR_DUPLICATE_PREMISE": "the premise repeats an idea the channel already "
                              "has; choose a different subject or act",
    "EVIDENCE_MISMATCH": "the concept shares nothing with the evidence it cites, "
                         "or names a version the evidence does not contain",
    "COPIED_CONCEPT": "it repeats an existing title or an evidence video's "
                      "concept",
    "IMPLAUSIBLE_PRODUCTION": "the creator cannot film this as described",
}

_NUM_WORD = (r"(?:(?<![.\d])\d+|one|two|three|four|five|six|seven|eight|nine|"
             r"ten|eleven|twelve|twenty)")
_LIST_NUM = (r"(?:(?<![.\d])\d+|two|three|four|five|six|seven|eight|nine|ten|"
             r"eleven|twelve|twenty)")

# A strong, observable test: something is timed, counted, run twice, overlaid
# or broken on camera. "Before and after" alone is a tutorial's result, not a test.
_STRONG_TEST = re.compile(
    r"\b(?:tim(?:e|ed|es|ing)|stopwatch|timer|measur\w*|benchmark\w*|"
    r"count(?:s|ed|ing)?|zoom\w*|diff(?:s|ed|ing)?|overlay\w*|reproduc\w*|"
    r"twice|two (?:runs|renders|versions|passes|instances)|"
    r"same (?:[\w-]+ ){0,3}?(?:clip|video|project|timeline|plate|footage|"
    r"sequence|edit|task|vlog|comp|composition|grade|file|still|image|frame|"
    r"profile|prompt|scene|recipe|dish|build|query|dataset)s?|"
    r"side[- ]by[- ]side|a/b|head[- ]to[- ]head|split[- ]screen|"
    r"stress[- ]test\w*|plot\w*|crash\w*|break(?:s|ing)?|broke|"
    r"against (?:the|a|an|doing|each|its)|versus|vs\.?)(?![\w-])",
    re.I,
)
_PER_ITEM = re.compile(r"\b(?:each|every|all \d+|per)\b", re.I)

_TUTORIAL_TITLE = re.compile(
    r"^(?:how (?:to|i)|recreat(?:e|ing)|build(?:ing)?|us(?:e|ing)|"
    r"creat(?:e|ing)|mak(?:e|ing)|install(?:ing)?|set(?:ting)? up|add(?:ing)?|"
    r"apply(?:ing)?|replac(?:e|ing)|edit(?:ing)?|achiev(?:e|ing)|get(?:ting)?|"
    r"(?:the )?(?:correct|right|proper|best|easiest|fastest) "
    r"(?:order|way|settings?|workflow|method))\b"
    r"|\bwhich (?:one )?is right for you\b"
    r"|\b(?:step[- ]by[- ]step|detailed|complete|full|beginner'?s?) "
    r"(?:guide|walkthrough|tutorial)\b|\bwalkthrough\b",
    re.I,
)
_TUTORIAL_BODY = re.compile(
    r"\b(?:(?:a|an) (?:[\w,-]+ ){0,3}?(?:tutorial|walkthrough|walk-through|"
    r"guide|explanation|rundown) (?:on|of|to|for)\b|"
    r"(?:will|to) walk (?:you )?through|walk(?:s|ing)? through the "
    r"(?:process|steps|installation|new features)|"
    r"explain(?:s|ing)? (?:each|every) step|showing each step|"
    r"step[- ]by[- ]step (?:tutorial|guide|process|walkthrough)|"
    r"(?:a|an) (?:detailed|step-by-step|expert'?s?) (?:review|list|guide|"
    r"tutorial|explanation)|how to use (?:it|them)\b)",
    re.I,
)

_LIST_HEAD = re.compile(
    rf"(?:^|[:|–—]\s*|\+\s*[\w ]+:\s*)(?:the\s+)?(?:top\s+)?{_LIST_NUM}\s+"
    r"(?:[\w'-]+\s+){0,2}?(?P<noun>mistakes?|tips?|tricks?|hacks?|secrets?|"
    r"reasons?|things?|ways?|habits?|rules?|myths?|ideas?|lessons?|steps?|"
    r"features?|skills?|tools?|plugins?|settings?|shortcuts?|apps?)\b",
    re.I,
)
_TOP_N = re.compile(r"\btop\s+\d+\b", re.I)
_PURE_LIST_NOUNS = {"mistake", "tip", "trick", "hack", "secret", "reason",
                    "thing", "way", "habit", "rule", "myth", "idea", "lesson",
                    "step"}

_RESTATE_TITLE = re.compile(
    r"\b(?:what['’]?s new|new features? in|everything new|release notes?:|"
    r"patch notes|update:? (?:what|everything)|recap|roundup|round-up|"
    r"news digest|is here|just dropped|key takeaways|how it affects)\b",
    re.I,
)
_RESTATE_BODY = re.compile(
    r"\b(?:introduces? (?:several|many|a number of|some|a host of) new|"
    r"need to know (?:about )?the latest|stay (?:up to date|informed)|"
    r"keep up with|about the new features|"
    r"(?:review|overview|summary|recap|rundown) of the (?:new|latest)|"
    r"highlight(?:s|ing)? (?:the|their|its) (?:key|new|main)|"
    r"summari[sz]\w*|recap\w*|"
    r"insights? from (?:the )?community discussions?|"
    r"(?:the )?latest updates? (?:in|to) )",
    re.I,
)
# "the new feature(s)" without saying which one: release-note packaging.
_UNNAMED_FEATURE = re.compile(
    r"\b(?:the|its|their)\s+(?:new|latest|recent)\s+(?:features?|tools?|"
    r"updates?|changes|capabilit(?:y|ies)|options?)\b(?!\s+(?:called|named|['\"]))",
    re.I,
)

# --- fabrication: results, experiences, versions -----------------------------

# Hedged clauses describe a hypothesis, not a result.
_HEDGE = re.compile(
    r"\b(?:whether|might|may|could|if|expect\w*|hypothes\w*|predict\w*|"
    r"likely|probably|possibly|suspect\w*|see (?:which|whether|if)|"
    r"find out|check (?:which|whether|if)|test (?:which|whether|if)|"
    r"will|would|should)\b",
    re.I,
)
_OUTCOME_EXT = re.compile(
    # "4 Failed", "3 missed it", "3 nodes silently changed", "2 are not listed",
    # "3 of Them Assume", "1 node replaced them all" (runs e67c3eaa, 2a9e842c,
    # 5e37a76a, 3e19978a, ceb6cbec).
    rf"\b{_NUM_WORD}\s+(?:of\s+(?:them|the\s+\w+|{_NUM_WORD})\s+|out\s+of\s+\d+\s+)?"
    r"(?:[\w-]+\s+){0,3}?(?:failed|missed|broke|crashed|froze|changed|"
    r"shifted|differed|diverged|passed|survived|went silent|"
    r"(?:are|were|aren'?t|weren'?t) not listed|(?:are|were) missing|"
    r"assumed?|clipped|died|replaced them all|beat|won|lost)\b"
    # "Crashed at Clip 143", "started clipping at 0:07"
    r"|\b(?:crash(?:es|ed)?|froze|freez(?:es|ing)|died|dies|fail(?:s|ed)|broke|"
    r"clipp(?:ing|ed)|stall(?:s|ed)|hung)\s+(?:\w+\s+){0,2}?at\s+"
    r"(?:clip|frame|node|minute|second|the)?\s*\d+(?::\d{2})?"
    # A timestamp is where something already happened: "at the 4:12 mark".
    r"|\b\d{1,2}:\d{2}\b"
    # "It Took 11 Hours", "the full render took 6 minutes", "takes 30 seconds"
    r"|\b(?:took|takes|lasted)\s+(?:me\s+|us\s+|only\s+|just\s+|about\s+|"
    r"under\s+|over\s+|less than\s+){0,2}\d+(?:\.\d+)?\s*(?:hours?|hrs?|"
    r"minutes?|mins?|seconds?|secs?|days?)\b"
    # "the midtone histogram shifted 0.3 stops"
    r"|\b(?:shifted|dropped|rose|jumped|fell|gained|lost|improved|degraded)\s+"
    r"(?:by\s+)?\d+(?:\.\d+)?\s*(?:stops?|%|percent|fps|ms|db|points?)\b"
    # A causal verdict stated as fact: "the one mistake that ruins your color
    # grade", "the workflow gap that breaks automation".
    r"|\bthe\s+(?:[\w-]+\s+){0,3}?(?:mistake|setting|feature|trick|node|fix|"
    r"change|order|bug|error|gap|habit|step|option|toggle|shortcut|plugin|"
    r"tool|update)\s+that(?:['’]s|\s+is)?\s+(?:\w+ly\s+)?(?:ruin|kill|break|"
    r"cut|save|double|halve|fix|destroy|tank|slow|speed|boost|wreck)\w*",
    re.I,
)
_PAST_IRREGULAR = {
    "ran", "built", "broke", "threw", "fed", "took", "made", "did", "got",
    "saw", "found", "rebuilt", "rewrote", "caught", "shot", "won", "lost",
    "spent", "put", "cut", "hit", "read", "led", "drove", "gave", "went",
    "kept", "left", "sent", "spoke", "told", "heard", "wrote", "sat",
    "stood", "began", "brought", "bought", "thought", "taught", "fought",
}
_PAST_ADVERBS = {"just", "finally", "actually", "then", "also", "recently",
                 "already", "first", "once", "personally", "literally"}
_FIRST_PERSON_HEAD = re.compile(r"\b(?:i|we)\s+([a-z][\w-]*)(?:\s+([a-z][\w-]*))?",
                                re.I)
_PERSONAL_DETAIL = re.compile(
    r"\b(?:my|our|the creator['’]?s)\s+own\b"
    r"|\b(?:i|we)\s+(?:interviewed|surveyed|polled|asked|spoke\s+(?:to|with)|"
    r"talked\s+(?:to|with)|emailed|called|messaged|dm['’]?d)\b"
    r"|\b(?:after|in|from)\s+(?:my|our)\s+\d+\s+(?:years?|months?)\b"
    r"|\b(?:a|one|my)\s+(?:viewer|subscriber|client|follower|colleague|friend|"
    r"student)s?\s+(?:told|sent|asked|showed|emailed)\s+(?:me|us)\b",
    re.I,
)
_VERSION = re.compile(
    r"(?<![\w.])[1-9]\d{0,2}(?:\.\d{1,3}){1,3}(?![\w.])"
    r"(?!\s*(?:stops?|%|percent|x\b|times|seconds?|secs?|s\b|ms|gb|mb|tb|k\b|"
    r"fps|hours?|minutes?|mins?|db|points?|stars?))", re.I)
_DIGITS = re.compile(r"\d+(?:[.,]\d+)?")


def _status(candidate: dict) -> str:
    return _concept(candidate).get("experiment_status") or "PROPOSED_EXPERIMENT"


def _fields(candidate: dict, names: tuple[str, ...]) -> list[tuple[str, str]]:
    concept = _concept(candidate)
    out = []
    for name in names:
        value = candidate.get(name) if name in ("title", "hook", "angle",
                                                 "promise", "why_now") else concept.get(name)
        if isinstance(value, str) and value.strip():
            out.append((name, value.strip()))
    return out


def _clauses(text: str) -> list[str]:
    return [c for c in re.split(r"(?<=[.!?;:])\s+|\s+[—–]\s+|,\s+(?:and|but|so)\s+",
                                text or "") if c.strip()]


def _evidence_numbers(candidate: dict, records: list[dict] | None) -> set[str]:
    """Numbers the cited evidence itself contains (title, summary, URL)."""
    texts = [_ref_text(r, raw=True) for r in _cited(candidate, records)]
    return {n.replace(",", "") for t in texts for n in _DIGITS.findall(t)}


def outcome_assertions(candidate: dict,
                       records: list[dict] | None = None) -> list[tuple[str, str]]:
    """(field, phrase) for every result the concept states as already found.

    Checks the title, hook, premise and visible result of a proposal. A
    hedged clause ("see whether…", "might…") is a hypothesis and passes; a
    number the cited evidence itself contains is sourced, not invented.
    Creator-supplied, verified and observed results are never flagged.
    """
    if _status(candidate) in OUTCOME_SUPPORTED:
        return []
    sourced = _evidence_numbers(candidate, records)
    found: list[tuple[str, str]] = []
    for field, text in _fields(candidate, ("title", "visible_result", "premise",
                                           "hook")):
        patterns = (_OUTCOME_EXT,) if field in ("premise", "hook") else (
            _ASSERTS_OUTCOME, _OUTCOME_EXT)
        for clause in _clauses(text):
            if field != "title" and _HEDGE.search(clause):
                continue
            for pattern in patterns:
                for match in pattern.finditer(clause):
                    numbers = {n.replace(",", "") for n in _DIGITS.findall(match.group(0))}
                    if numbers and numbers <= sourced and not re.search(
                            r"\b(i|we)\b", match.group(0), re.I):
                        continue  # the evidence states this number
                    found.append((field, match.group(0).strip()))
                    break
                else:
                    continue
                break
    return list(dict.fromkeys(found))


def invented_experiences(candidate: dict) -> list[tuple[str, str]]:
    """(field, phrase) for each personal experience a proposal reports as done.

    A proposed experiment's title says what the video WILL do. "I fed…",
    "I diffed…", "I showed…", an interview, a survey, "my own stream VOD" or "the
    creator's own rig" are experiences nobody supplied (runs e67c3eaa,
    2a9e842c, 4b989356, 5e37a76a).
    """
    if _status(candidate) in OUTCOME_SUPPORTED:
        return []
    found: list[tuple[str, str]] = []
    for field, text in _fields(candidate, ("title", "hook", "premise",
                                           "demonstration", "unique_contribution")):
        match = _PERSONAL_DETAIL.search(text)
        if match:
            found.append((field, match.group(0)))
            continue
        if field not in ("title", "hook", "premise"):
            continue
        for head in _FIRST_PERSON_HEAD.finditer(text):
            word = head.group(1).lower()
            if word in _PAST_ADVERBS and head.group(2):
                word = head.group(2).lower()
            if word in _PAST_IRREGULAR or (
                len(word) > 3 and word.endswith("ed") and not word.endswith("eed")
            ):
                found.append((field, head.group(0)))
                break
    return found


def unsupported_versions(candidate: dict,
                         records: list[dict] | None = None) -> list[str]:
    """Dotted version numbers in the title that the evidence does not contain.

    "21.21", "21.20" and "2121" were the model misreading a Reddit slug
    ("davinci_resolve_2121_release_note") for 21.2.1. When the evidence spells a
    dotted version the title must use it exactly; when it only has an undotted
    slug, the digits must at least match.
    """
    title = candidate.get("title") or ""
    versions = _VERSION.findall(title)
    if not versions:
        return []
    texts = [_ref_text(r, raw=True) for r in _cited(candidate, records)]
    if records:
        texts += [_ref_text(r, raw=True) for r in records]
    if not texts:
        return []
    joined = " ".join(texts)
    dotted = set(_VERSION.findall(joined))
    digit_tokens = set(re.findall(r"\d+", joined))
    out = []
    for version in versions:
        if version in dotted:
            continue
        if not dotted and version.replace(".", "") in digit_tokens:
            continue
        out.append(version)
    return out


# --- evidence text ------------------------------------------------------------

_STOP = {
    "the", "and", "for", "are", "was", "were", "has", "have", "had", "not",
    "but", "all", "any", "can", "its", "our", "out", "own", "you", "your",
    "with", "from", "into", "this", "that", "these", "those", "they", "them",
    "their", "there", "then", "than", "what", "which", "who", "why", "how",
    "when", "where", "will", "would", "could", "should", "does", "did", "done",
    "about", "after", "before", "over", "under", "more", "most", "only", "just",
    "also", "each", "every", "one", "two", "three", "four", "five", "same",
    "real", "new", "latest", "make", "made", "get", "gets", "got", "use",
    "using", "used", "show", "shows", "showing", "video", "videos", "creator",
    "creators", "viewer", "viewers", "test", "testing", "tested", "tests",
    "side", "time", "way", "ways", "thing", "things", "very", "really", "still",
    "here", "now", "today", "week", "it's", "i'm", "don't", "isn't", "can't",
    "via", "per", "vs", "versus", "against", "between", "without", "within",
    "first", "next", "last", "other", "another", "some", "many", "much",
    "such", "like", "want", "need", "needs", "know", "see", "look", "let",
    "http", "https", "www", "com", "watch", "status", "comments",
}
# "…on a real short-form video", "which one actually saves you time": framing
# the model wraps around an existing video's subject (run 4adbf106).
_FRAME = re.compile(
    r"\b(?:(?:on|with|in) a real (?:[\w-]+ ){0,2}?(?:video|edit|vlog|project|"
    r"clip|timeline|footage|workflow)|(?:and )?which (?:one )?(?:actually )?"
    r"(?:saves you time|is worth (?:it|using)|wins|works)|"
    r"(?:a )?(?:real[- ]world |side-by-side |\d+-day )?(?:replacement )?test(?:ing)?|"
    r"for solo creators|short-form)\b",
    re.I,
)
_SUFFIXES = ("ations", "ation", "ments", "ment", "ities", "ity", "ings", "ing",
             "able", "ible", "ers", "ies", "ed", "es", "s")


def _stem(word: str) -> str:
    word = word.lower().strip("'’")
    for suffix in _SUFFIXES:
        if word.endswith(suffix) and len(word) - len(suffix) >= 3:
            word = word[: -len(suffix)]
            break
    return word[:6]


# Words any two texts share; an overlap on these alone is not a shared subject.
_GENERIC_VERBS = {_stem(w) for w in (
    "create", "build", "make", "transform", "change", "help", "work", "start",
    "find", "take", "give", "turn", "keep", "move", "add", "run", "set", "put",
    "bring", "try", "learn", "explain", "could", "new", "kind", "differ",
    "different", "better", "actual", "actually", "both", "improve", "success",
    "successful", "one", "many", "people", "way")}


def _terms(text: str, frame: bool = False) -> set[str]:
    """Distinctive stemmed terms: no stop words, no framing, no bare numbers."""
    text = text or ""
    if frame:
        text = _FRAME.sub(" ", text)
    words = re.findall(r"[^\W_]+(?:['’][^\W_]+)?", text.lower(), re.UNICODE)
    return {_stem(w) for w in words
            if len(w) >= 3 and w not in _STOP and not w.isdigit()}


def _slug(url: str) -> str:
    """Readable words from a URL path: a Reddit thread's slug is its question."""
    if not url:
        return ""
    path = re.sub(r"^https?://[^/]+", "", url).split("?")[0]
    parts = [p for p in path.split("/") if p]
    if "comments" in parts:
        index = parts.index("comments")
        parts = parts[index + 2:index + 3]
    words = [p for p in parts if re.search(r"[a-z]{3,}[_-][a-z]", p, re.I)]
    return " ".join(words).replace("_", " ").replace("-", " ")


def _ref_text(ref: dict, raw: bool = False) -> str:
    title = ref.get("title") or ""
    url = ref.get("url") or ref.get("source_url") or ""
    if title.startswith("http"):
        url, title = url or title, ""
    text = f"{title} {ref.get('summary') or ''} {_slug(url)}"
    return text if raw else text.strip()


def _cited(candidate: dict, records: list[dict] | None = None) -> list[dict]:
    """The evidence a candidate cites, richest copy first (a record carries a
    summary; an evidence ref only the title and URL)."""
    refs = list(candidate.get("evidence_refs") or [])
    sources = set(candidate.get("sources") or [])
    by_url = {}
    for record in records or []:
        url = record.get("source_url") or record.get("url")
        if url:
            by_url[url] = record
    out = []
    seen = set()
    for ref in refs:
        url = ref.get("url") or ref.get("source_url")
        record = by_url.get(url)
        merged = {**ref, **({"summary": record.get("summary")} if record else {})}
        out.append(merged)
        seen.add(url)
    for url in sources - seen:
        if url in by_url:
            out.append(by_url[url])
    return out


_QUESTION_TEXT = re.compile(
    r"\?|^\s*(?:how|why|what|is|are|can|does|do|should|trying|help|anyone|"
    r"need|where|which|any(?:one)? know)\b|\b(?:can'?t|cannot|won'?t|doesn'?t|"
    r"not working|struggl\w*|stuck|confused|issue|problem|help me|how do i)\b",
    re.I,
)


def _is_question_source(ref: dict) -> bool:
    """A viewer asking: a forum or social post whose words are a question or a
    complaint. A video is a creator's answer, never the audience's question,
    and a forum post that only links release notes is news, not a question."""
    if _authority(ref) == "video":
        return False
    url = (ref.get("url") or ref.get("source_url") or "").lower()
    text = _ref_text(ref)
    forum = any(host in url for host in (
        "reddit.com/r/", "stackexchange.com", "stackoverflow.com",
        "news.ycombinator", "forum", "community.", "discourse", "x.com/",
        "twitter.com/"))
    return bool(_QUESTION_TEXT.search(text)) and (forum or _authority(ref) == "social"
                                                 or "?" in text)


def _authority(ref: dict) -> str:
    return (ref.get("authority") or "").lower()


# --- format and evidence rules -----------------------------------------------

def quality_findings(candidate: dict,
                     records: list[dict] | None = None) -> list[dict]:
    """The creative-quality rules added on 2026-12-03, each with a reason."""
    out: list[dict] = []

    def add(code, reason, field="title", evidence_ids=None):
        out.append({"code": code, "reason": reason, "field": field,
                    "evidence_ids": list(evidence_ids or [])})

    title = (candidate.get("title") or "").strip()
    if not title:
        return out
    concept = _concept(candidate)
    demo = concept.get("demonstration") or ""
    tests = bool(_STRONG_TEST.search(demo))
    body = [(f, t) for f, t in _fields(candidate, ("promise", "demonstration",
                                                   "visible_result"))]

    # Generic tutorial: a how-to shape with nothing tested on camera.
    tutorial_title = _TUTORIAL_TITLE.search(title)
    tutorial_body = [f for f, t in body if _TUTORIAL_BODY.search(t)]
    if not tests and (tutorial_title or len(tutorial_body) >= 2):
        what = (f"title opens as a how-to ('{tutorial_title.group(0)}')"
                if tutorial_title else
                f"{' and '.join(tutorial_body)} describe a walkthrough")
        add("GENERIC_TUTORIAL", f"{what} and the demonstration tests nothing "
            "(no timing, measurement, side-by-side run or failure)",
            "title" if tutorial_title else tutorial_body[0])

    # Listicle: "top N" or "N mistakes/tips…". A list of features or tools is
    # accepted only when the demonstration tests each item.
    head = _LIST_HEAD.search(title)
    if _TOP_N.search(title) or head:
        noun = _stem(head.group("noun")) if head else "top"
        pure = noun == "top" or any(noun.startswith(_stem(n)) for n in _PURE_LIST_NOUNS)
        if pure or not (tests and _PER_ITEM.search(demo)):
            add("LISTICLE", f"list packaging ('{(_TOP_N.search(title) or head).group(0).strip()}')"
                + ("" if pure else " and the demonstration does not test each item"))

    # Restated release notes / article summary.
    restate = _RESTATE_TITLE.search(title)
    restate_body = [(f, _RESTATE_BODY.search(t).group(0))
                    for f, t in _fields(candidate, ("promise", "premise",
                                                    "demonstration"))
                    if _RESTATE_BODY.search(t)]
    if not tests and (restate or restate_body):
        phrase = restate.group(0) if restate else restate_body[0][1]
        add("RESTATED_SOURCE", f"it summarises a source ('{phrase}') instead of "
            "doing something to the subject", "title" if restate else restate_body[0][0])
    unnamed = _UNNAMED_FEATURE.search(title)
    if unnamed:
        add("GENERIC_TOPIC", f"'{unnamed.group(0)}' does not say which feature; "
            "name it")

    # Fabrication.
    for field, phrase in invented_experiences(candidate):
        add("INVENTED_EXPERIENCE", f"reports an experience nobody supplied: "
            f"'{phrase}' (experiment_status {_status(candidate)})", field)
    cited = _cited(candidate, records)
    bad_versions = unsupported_versions(candidate, records)
    if bad_versions:
        add("EVIDENCE_MISMATCH", f"version {', '.join(bad_versions)} is not in "
            "the evidence; never invent a version number",
            evidence_ids=[r.get("id") for r in cited if r.get("id")])

    # Evidence: copied or unrelated.
    out.extend(_evidence_findings(candidate, cited))

    # Feasibility the creator cannot meet on camera.
    joined = " ".join(t for _f, t in _fields(candidate, ("demonstration",
                                                         "visible_result")))
    if re.search(r"\bupload (?:both|them both|it twice|(?:the same|one) video twice)\b",
                 joined, re.I) and re.search(
            r"\b(?:search )?rank\w*\b|\bviews\b", joined, re.I):
        add("IMPLAUSIBLE_PRODUCTION", "the result depends on uploading the same "
            "video twice and comparing public ranking or views, which the "
            "creator cannot control or film", "demonstration")
    return out


def _evidence_findings(candidate: dict, cited: list[dict]) -> list[dict]:
    out = []
    title = candidate.get("title") or ""
    concept = _concept(candidate)
    title_terms = _terms(title, frame=True)
    concept_terms = _terms(" ".join(
        [title, concept.get("premise") or "", concept.get("demonstration") or "",
         concept.get("audience_problem") or "", candidate.get("angle") or ""]))
    readable = [(r, _terms(_ref_text(r))) for r in cited]
    # An item with no readable text (an X post, a bare video URL) cannot be
    # judged either way, so a mismatch is only called when every item is legible.
    all_legible = bool(readable) and all(len(terms) >= 3 for _r, terms in readable)
    readable = [(r, terms) for r, terms in readable if len(terms) >= 3]

    # Copy: what is left of the title once the "testing it on a real video"
    # framing is removed is a cited video's (or article's) own subject.
    if len(title_terms) >= 3:
        for ref, terms in readable:
            if _is_question_source(ref) and _authority(ref) != "video":
                continue  # answering a question in its own words is the point
            shared = title_terms & terms
            if len(shared) / len(title_terms) >= 0.8:
                code = ("COPIED_CONCEPT" if _authority(ref) in ("video", "social")
                        else "RESTATED_SOURCE")
                out.append({
                    "code": code,
                    "reason": f"the title restates evidence {ref.get('id') or ''} "
                              f"('{(_ref_text(ref))[:80]}'); "
                              f"shared terms: {', '.join(sorted(shared))}",
                    "field": "title",
                    "evidence_ids": [ref.get("id")] if ref.get("id") else [],
                })
                break

    # Mismatch: the concept shares not one distinctive term with anything it
    # cites (run 8e19f022 cited a brain-cell computer for "AI thumbnails"), or
    # only the topic's name while the demonstration is about something else
    # (run 60156908: "Sustainable living on a $0 budget: testing a free
    # editing workflow", citing a thread on whether sustainable living is
    # affordable).
    if all_legible and len(concept_terms) >= 5:
        union = set().union(*(terms for _r, terms in readable)) - _GENERIC_VERBS
        demo_terms = _terms(concept.get("demonstration") or "") - _GENERIC_VERBS
        shared = (concept_terms - _GENERIC_VERBS) & union
        unrelated_demo = (len(demo_terms) >= 5 and not (demo_terms & union)
                          and len(title_terms & union) <= 2)
        if not shared or unrelated_demo:
            what = ("the concept shares no term with the evidence it cites"
                    if not shared else
                    "the demonstration shares no term with the evidence it cites "
                    f"(only '{', '.join(sorted(shared))}' overlaps)")
            out.append({
                "code": "EVIDENCE_MISMATCH",
                "reason": what + " ("
                          + "; ".join(f"{r.get('id') or '?'}: "
                                      f"'{_ref_text(r)[:60]}'" for r, _t in readable[:3])
                          + ")",
                "field": "sources",
                "evidence_ids": [r.get("id") for r, _t in readable if r.get("id")],
            })
    return out


# --- near-duplicate premises ---------------------------------------------------

def _prior_parts(item) -> tuple[str, str]:
    """(title, premise text) of an existing idea, a dict or a bare title."""
    if isinstance(item, str):
        return item, ""
    concept = item.get("concept") if isinstance(item.get("concept"), dict) else {}
    premise = " ".join(str(x) for x in (
        item.get("angle"), concept.get("premise") or item.get("premise"),
        concept.get("demonstration") or item.get("demonstration")) if x)
    return item.get("title") or "", premise


def topic_terms(titles: list[str], topic: str | None = None) -> set[str]:
    """Terms every idea on this subject shares (the topic's own name), which
    therefore say nothing about whether two premises differ."""
    common = _terms(topic or "")
    sets = [_terms(t, frame=True) for t in titles if t]
    if len(sets) >= 4:
        counts: dict[str, int] = {}
        for terms in sets:
            for term in terms:
                counts[term] = counts.get(term, 0) + 1
        common |= {t for t, n in counts.items() if n / len(sets) >= 0.6}
    return common


def premise_similarity(a, b, common: set[str] | None = None) -> dict:
    """How alike two concepts are, beyond the words their topic forces on them.

    Titles are compared after removing the "testing it on a real video"
    framing and the topic's own terms, with light stemming, so "the correct
    order on a real short-form video" and "the correct order for color grading
    on a real vlog" are recognised as one premise. When both sides carry a
    premise or demonstration, that is compared too. A labelled heuristic.
    """
    common = common or set()
    title_a, premise_a = _prior_parts(a)
    title_b, premise_b = _prior_parts(b)
    if " ".join(title_a.lower().split()) == " ".join(title_b.lower().split()) and title_a:
        return {"similarity": 1.0, "title_similarity": 1.0, "premise_similarity": None,
                "shared": sorted(_terms(title_a, frame=True)), "basis": "same title"}
    ta = _terms(title_a, frame=True) - common
    tb = _terms(title_b, frame=True) - common
    title_sim = 0.0
    if min(len(ta), len(tb)) >= 2:
        inter = len(ta & tb)
        title_sim = (inter / min(len(ta), len(tb)) + inter / len(ta | tb)) / 2
    pa = (_terms(premise_a) | ta) - common if premise_a else set()
    pb = (_terms(premise_b) | tb) - common if premise_b else set()
    premise_sim = None
    if len(pa) >= 5 and len(pb) >= 5:
        premise_sim = len(pa & pb) / len(pa | pb)
    sim = title_sim if premise_sim is None else max(title_sim, min(1.0, premise_sim * 1.6))
    shared = sorted((ta & tb) | (pa & pb))
    basis = "title" if premise_sim is None or title_sim >= premise_sim * 1.6 else "premise"
    return {"similarity": round(sim, 2), "title_similarity": round(title_sim, 2),
            "premise_similarity": None if premise_sim is None else round(premise_sim, 2),
            "shared": shared, "basis": basis}


NEAR_DUPLICATE_THRESHOLD = 0.6


def near_duplicates(candidate: dict, prior: list, topic: str | None = None,
                    threshold: float = NEAR_DUPLICATE_THRESHOLD,
                    skip_identical: bool = False) -> list[dict]:
    """Existing or rejected ideas this candidate repeats, most similar first.

    ``prior`` holds the channel's ideas (dicts with title and, ideally, angle
    and concept, or bare titles). ``skip_identical`` ignores an exact title
    match, for re-scoring an idea that is itself in ``prior``.
    """
    titles = [_prior_parts(p)[0] for p in prior] + [candidate.get("title") or ""]
    common = topic_terms(titles, topic)
    own = " ".join((candidate.get("title") or "").lower().split())
    out = []
    for item in prior or []:
        title, _premise = _prior_parts(item)
        if not title:
            continue
        if skip_identical and " ".join(title.lower().split()) == own:
            continue
        result = premise_similarity(candidate, item, common)
        if result["similarity"] >= threshold:
            out.append({"title": title, **result,
                        "status": item.get("status") if isinstance(item, dict) else None})
    out.sort(key=lambda r: r["similarity"], reverse=True)
    return out


# --- opportunity lenses ------------------------------------------------------

LENSES = (
    "AUDIENCE_QUESTION", "OUTDATED_TUTORIAL", "MISSING_DEMONSTRATION",
    "PRACTICAL_EXPERIMENT", "NEW_CAPABILITY", "UNEXPLORED_COMPARISON",
    "CONTRADICTORY_ADVICE",
)
LENS_MEANING = {
    "AUDIENCE_QUESTION": "answer a question real viewers are asking",
    "OUTDATED_TUTORIAL": "redo what existing tutorials now get wrong",
    "MISSING_DEMONSTRATION": "show on camera what sources only describe",
    "PRACTICAL_EXPERIMENT": "run a test the viewer watches happen",
    "NEW_CAPABILITY": "put a just-released feature to work",
    "UNEXPLORED_COMPARISON": "compare two things no source has compared",
    "CONTRADICTORY_ADVICE": "test advice that sources disagree on",
}

_RELEASE = re.compile(
    r"\b(?:release(?:d|s)?|release notes?|changelog|patch|update[ds]?|version|"
    r"launch\w*|announc\w*|introduc\w*|unveil\w*|beta|now available|"
    r"new feature|rolls? out|ships?)\b|\bv?\d+\.\d+(?:\.\d+)?\b",
    re.I,
)
_DEPRECATION = re.compile(
    r"\b(?:ends? (?:it|support)|end of (?:support|life)|sunset\w*|discontinu\w*|"
    r"deprecat\w*|no longer (?:works?|supported|available)|removed in|"
    r"shut(?:s|ting)? down|pulls? the plug|outdated|obsolete|broken since)\b",
    re.I,
)
_ADVICE = re.compile(
    r"\b(?:stop|don'?t|never|always|wrong|correct|right way|myths?|mistakes?|"
    r"should(?:n'?t)?|must|best (?:way|order|settings?)|secret)\b",
    re.I,
)
_CONTRAST = re.compile(
    r"\b(?:claims?|assum\w*|myth|contradict\w*|conflict\w*|disagree\w*|"
    r"actually|but|yet|instead|wrong|is it (?:true|worth)|does it|really)\b",
    re.I,
)
_GAP = re.compile(
    r"\b(?:no ?one|nobody|none of (?:them|the \w+)|no (?:tutorial|video|source|"
    r"guide|english-language source)s?)\s+(?:\w+\s+){0,2}?(?:has|have|had|is|"
    r"shows?|showed|tests?|tested|zooms?|times?|timed|covers?|measur\w*|"
    r"demonstrat\w*|compar\w*|rebuil\w*|benchmark\w*|ran|run|tried|stress)"
    r"|\b(?:never|rarely) (?:show|zoom|test|time|measure|demonstrat)\w*"
    r"|\b(?:unverified|untested|undocumented|unanswered|stop before|cut away|"
    r"abandon\w*|leav(?:e|es|ing) (?:viewers|users|the audience) with)\b",
    re.I,
)
_COMPARE = re.compile(r"\b(?:vs\.?|versus|against|compared (?:to|with)|side[- ]by[- ]side|"
                      r"head[- ]to[- ]head)(?![\w-])", re.I)


def _days_old(stamp) -> float | None:
    import datetime as _dt

    if not stamp:
        return None
    try:
        moment = _dt.datetime.fromisoformat(str(stamp).replace("Z", "+00:00"))
    except ValueError:
        return None
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=_dt.timezone.utc)
    return (_dt.datetime.now(_dt.timezone.utc) - moment).total_seconds() / 86400


def evidence_lens(ref: dict) -> list[str]:
    """Which lenses one evidence item can support, from what it is.

    Deterministic: a forum thread or question is an audience question, a
    release or changelog is a new capability, an end-of-support notice makes
    tutorials outdated, a video that gives firm advice is advice to test.
    """
    text = _ref_text(ref)
    authority = _authority(ref)
    out = []
    if _is_question_source(ref):
        out.append("AUDIENCE_QUESTION")
    if _DEPRECATION.search(text):
        out.append("OUTDATED_TUTORIAL")
    elif _RELEASE.search(text):
        age = _days_old(ref.get("published_at"))
        if age is None or age <= 45:
            out.append("NEW_CAPABILITY")
    if authority in ("video", "social") and _ADVICE.search(text):
        out.append("CONTRADICTORY_ADVICE")
    if authority == "video":
        age = _days_old(ref.get("published_at"))
        if age is not None and age >= 365:
            out.append("OUTDATED_TUTORIAL")
    return list(dict.fromkeys(out))


def opportunity_lenses(candidate: dict, records: list[dict] | None = None,
                       signals: list[dict] | None = None) -> list[dict]:
    """The opportunity lenses a candidate stands on, each with its reason and
    the evidence ids behind it. Strongest first. Empty means the concept has no
    evidenced reason to exist beyond its topic.
    """
    concept = _concept(candidate)
    title = candidate.get("title") or ""
    body = " ".join(str(x) for x in (
        title, candidate.get("angle"), concept.get("premise"),
        concept.get("audience_problem"), candidate.get("hook")) if x)
    demo = concept.get("demonstration") or ""
    cited = _cited(candidate, records)
    tagged = [(r, evidence_lens(r)) for r in cited]
    found: dict[str, dict] = {}

    def add(lens, reason, ids=(), fields=()):
        if lens not in found:
            found[lens] = {"lens": lens, "reason": reason,
                           "evidence_ids": [i for i in ids if i],
                           "fields": list(fields)}

    def ids_for(lens):
        return [r.get("id") for r, tags in tagged if lens in tags]

    def label(lens):
        return "; ".join(f"{r.get('id') or '?'} '{_ref_text(r)[:70]}'"
                         for r, tags in tagged if lens in tags)

    observed = [s for s in signals or [] if s.get("classification") == "OBSERVED_DEMAND"
                and (s.get("subject") or "").lower()[:20] in body.lower()]
    if ids_for("AUDIENCE_QUESTION"):
        add("AUDIENCE_QUESTION", f"cites a viewer question: {label('AUDIENCE_QUESTION')}",
            ids_for("AUDIENCE_QUESTION"), ["sources"])
    elif observed:
        add("AUDIENCE_QUESTION", f"matches observed demand: {observed[0].get('subject')}",
            [], ["signals"])
    if ids_for("OUTDATED_TUTORIAL") or (_DEPRECATION.search(body) and cited):
        add("OUTDATED_TUTORIAL",
            "existing workflows go stale: "
            + (label("OUTDATED_TUTORIAL") or _DEPRECATION.search(body).group(0)),
            ids_for("OUTDATED_TUTORIAL"), ["sources"])
    gap = _GAP.search(" ".join([body, demo, candidate.get("why_now") or ""]))
    if gap:
        videos = [r.get("id") for r in cited if _authority(r) == "video"]
        add("MISSING_DEMONSTRATION", f"says sources stop short: '{gap.group(0)}'",
            videos, ["premise"])
    if _STRONG_TEST.search(demo):
        add("PRACTICAL_EXPERIMENT",
            f"the demonstration is a test: '{_STRONG_TEST.search(demo).group(0)}'",
            [], ["demonstration"])
    if ids_for("NEW_CAPABILITY"):
        add("NEW_CAPABILITY", f"builds on a release: {label('NEW_CAPABILITY')}",
            ids_for("NEW_CAPABILITY"), ["sources"])
    compare = _COMPARE.search(f"{title} {demo}")
    if compare:
        covered = [r.get("id") for r in cited if _authority(r) == "video"
                   and _COMPARE.search(_ref_text(r))
                   and len(_terms(title, frame=True) & _terms(_ref_text(r))) >= 3]
        if not covered:
            add("UNEXPLORED_COMPARISON",
                f"compares two named things ('{compare.group(0)}') "
                "and no cited video already makes that comparison",
                [], ["title" if _COMPARE.search(title) else "demonstration"])
    if ids_for("CONTRADICTORY_ADVICE") and _CONTRAST.search(body):
        add("CONTRADICTORY_ADVICE",
            f"tests firm advice: {label('CONTRADICTORY_ADVICE')}",
            ids_for("CONTRADICTORY_ADVICE"), ["premise"])
    # Evidence-backed lenses first, in the order of LENSES.
    ordered = sorted(found.values(), key=lambda f: (not f["evidence_ids"],
                                                     LENSES.index(f["lens"])))
    return ordered


def lens_brief(evidence: list[dict], limit: int = 12) -> str:
    """Compact, deterministic lens labels for the ideation prompt.

    ``evidence`` is the labelled list the prompt already sends (id, authority,
    title, url, published_at, summary). Returns '' when no item supports a
    lens, so the prompt grows only when there is something to say.
    """
    lines = []
    for item in evidence[: max(limit, 0) or len(evidence)]:
        tags = evidence_lens(item)
        if not tags:
            continue
        text = _ref_text(item)[:70].strip() or "(no text)"
        lines.append(f"  {item.get('id') or '?'} {'/'.join(tags)}: {text}")
    if not lines:
        return ""
    return (
        "\n\nOpportunity lenses found in the evidence. Build each concept on ONE "
        "of them and cite that item; a concept with no lens is only its topic:\n"
        + "\n".join(lines) + "\n"
        + "  " + "; ".join(f"{k} = {v}" for k, v in LENS_MEANING.items()) + "\n"
    )


# --- transparent quality scores -----------------------------------------------

_ARTIFACT = re.compile(
    r"\b(?:table|chart|graph|plot|split[- ]screen|side[- ]by[- ]side|overlay|"
    r"preset|template|file|log|timeline|map|checklist|zoom\w*|histogram|"
    r"screenshot|scorecard|matrix|diagram|waveform|before[- ]and[- ]after|"
    r"timer|stopwatch|crop)\b",
    re.I,
)
_TAKEAWAY = re.compile(
    r"\b(?:preset|template|file|table|settings?|fix|command|checklist|"
    r"prompts?|node (?:chain|graph|tree)|numbers?|values?|workaround|verdict|"
    r"go/no-go|call on|which (?:one|to)|decide|pick)\b",
    re.I,
)
_TENSION = re.compile(
    r"\b(?:but|yet|instead|without|assum\w*|claims?|still|whether|nobody|"
    r"no one|unverified|untested|myth|wrong|actually|really|does it)\b",
    re.I,
)
_HEAVY = re.compile(
    r"\b(?:over \d+ (?:days|hours)|\d+ (?:days|weeks)\b|upload\w*|survey\w*|"
    r"interview\w*|\d{3,} (?:clips|files|videos|people)|\d+ hours|"
    r"multiple (?:devices|machines|cameras)|buy|purchase)\b",
    re.I,
)


def quality_scores(candidate: dict, records: list[dict] | None = None,
                   creator: dict | None = None, prior: list | None = None,
                   lenses: list[dict] | None = None,
                   findings: list[dict] | None = None) -> dict:
    """0-4 curiosity, originality, payoff, audience relevance and feasibility.

    Each score lists the reasons that moved it and the evidence ids it rests
    on. A labelled heuristic for ranking and review, never a gate and never
    evidence of demand.
    """
    concept = _concept(candidate)
    title = candidate.get("title") or ""
    premise = concept.get("premise") or ""
    demo = concept.get("demonstration") or ""
    visible = concept.get("visible_result") or ""
    promise = candidate.get("promise") or ""
    lenses = lenses if lenses is not None else opportunity_lenses(candidate, records)
    findings = findings if findings is not None else explain_defects(candidate, records)
    codes = {f["code"] for f in findings}
    lens_names = {l["lens"] for l in lenses}
    scores: dict[str, dict] = {}

    def score(name, value, reasons, evidence=()):
        scores[name] = {"score": max(0, min(4, value)), "reasons": reasons,
                        "evidence_ids": sorted({e for e in evidence if e})}

    # Curiosity: a real open question, not punctuation.
    value, reasons = 0, []
    if _TENSION.search(premise):
        value += 1
        reasons.append(f"premise holds a tension ('{_TENSION.search(premise).group(0)}')")
    if lens_names & {"MISSING_DEMONSTRATION", "CONTRADICTORY_ADVICE", "AUDIENCE_QUESTION"}:
        value += 1
        reasons.append("rests on an open question: "
                       + ", ".join(sorted(lens_names & {"MISSING_DEMONSTRATION",
                                                         "CONTRADICTORY_ADVICE",
                                                         "AUDIENCE_QUESTION"})))
    if title_specificity(title) >= 3:
        value += 1
        reasons.append("title names a concrete subject and act")
    if re.search(r"\b(?:whether|which|does|if)\b", f"{title} {premise}", re.I):
        value += 1
        reasons.append("names the unknown the video resolves")
    if codes & {"UNVERIFIED_OUTCOME_CLAIM", "GENERIC_TOPIC", "LISTICLE"}:
        value -= 2
        reasons.append("curiosity comes from a stated result or packaging: "
                       + ", ".join(sorted(codes & {"UNVERIFIED_OUTCOME_CLAIM",
                                                   "GENERIC_TOPIC", "LISTICLE"})))
    score("curiosity", value, reasons,
          [i for l in lenses for i in l["evidence_ids"]])

    # Originality: distance from cited coverage and from the channel's ideas.
    value, reasons, evidence = 4, [], []
    copied = [f for f in findings if f["code"] in ("COPIED_CONCEPT", "RESTATED_SOURCE")]
    if copied:
        value -= 3
        reasons.append(copied[0]["reason"])
        evidence += copied[0]["evidence_ids"]
    dupes = near_duplicates(candidate, prior or [], skip_identical=True) if prior else []
    if dupes:
        value -= 3 if dupes[0]["similarity"] >= 0.8 else 2
        reasons.append(f"repeats '{dupes[0]['title']}' "
                       f"(similarity {dupes[0]['similarity']})")
    if codes & {"GENERIC_TUTORIAL", "LISTICLE", "GENERIC_TOPIC"}:
        value -= 2
        reasons.append("generic format: " + ", ".join(sorted(
            codes & {"GENERIC_TUTORIAL", "LISTICLE", "GENERIC_TOPIC"})))
    if not lenses:
        value -= 1
        reasons.append("no opportunity lens")
    if not reasons:
        reasons.append("no copy, near-duplicate or generic format found")
    score("originality", value, reasons, evidence)

    # Payoff: what the viewer literally gets.
    value, reasons = 0, []
    if _ARTIFACT.search(visible):
        value += 1
        reasons.append(f"visible result is an artifact ('{_ARTIFACT.search(visible).group(0)}')")
    if _TAKEAWAY.search(promise):
        value += 1
        reasons.append(f"promise names a reusable takeaway ('{_TAKEAWAY.search(promise).group(0)}')")
    if _STRONG_TEST.search(demo):
        value += 1
        reasons.append("the payoff is produced by a test on camera")
    if not (codes & {"WEAK_VIEWER_PROMISE", "NO_DEMONSTRABLE_PAYOFF", "GENERIC_TUTORIAL"}):
        value += 1
        reasons.append("no vague-promise or walkthrough defect")
    else:
        reasons.append("payoff defect: " + ", ".join(sorted(
            codes & {"WEAK_VIEWER_PROMISE", "NO_DEMONSTRABLE_PAYOFF", "GENERIC_TUTORIAL"})))
    score("payoff", value, reasons)

    # Audience relevance: the channel's own audience and pillars, plus a real
    # viewer question in the evidence. Creator context is not observed demand.
    value, reasons, evidence = 1, [], []
    creator = creator or {}
    strategy = creator.get("strategy") if isinstance(creator.get("strategy"), dict) else {}
    pillars = creator.get("content_pillars") or strategy.get("content_pillars") or []
    if isinstance(pillars, str):
        pillars = [pillars]
    context_text = " ".join(str(x) for x in (
        creator.get("niche"), creator.get("audience"), *pillars) if x)
    concept_terms = _terms(" ".join([title, premise, demo,
                                     concept.get("audience_problem") or ""]))
    shared = concept_terms & (_terms(context_text) - _GENERIC_VERBS)
    if context_text and shared:
        value += 1 if len(shared) < 3 else 2
        reasons.append(f"matches the channel's niche/audience/pillars on: {', '.join(sorted(shared)[:6])}")
    elif context_text:
        reasons.append("shares no term with the channel's niche, audience or pillars")
    if "AUDIENCE_QUESTION" in lens_names:
        value += 1
        q = next(l for l in lenses if l["lens"] == "AUDIENCE_QUESTION")
        reasons.append(q["reason"])
        evidence += q["evidence_ids"]
    if any(f["code"] == "EVIDENCE_MISMATCH" and f["field"] == "sources"
           for f in findings):
        value = 0
        reasons.append("the concept does not match the evidence it cites")
    score("audience_relevance", value, reasons, evidence)

    # Feasibility: one creator, one machine, one sitting.
    value, reasons = 4, []
    heavy = _HEAVY.findall(f"{demo} {visible}")
    if heavy:
        value -= min(2, len(heavy))
        reasons.append("needs time or resources beyond one recording session: "
                       + ", ".join(dict.fromkeys(h if isinstance(h, str) else h[0]
                                                 for h in heavy)))
    if "IMPLAUSIBLE_PRODUCTION" in codes:
        value -= 3
        reasons.append("cannot be filmed as described")
    if "INVENTED_EXPERIENCE" in codes:
        value -= 1
        reasons.append("relies on an experience or equipment nobody supplied")
    if not _filled(demo, 25):
        value -= 1
        reasons.append("the demonstration is too thin to plan a shoot")
    if not reasons:
        reasons.append("a single-session screen or camera recording")
    score("feasibility", value, reasons)
    return scores


def assess(candidate: dict, records: list[dict] | None = None,
           signals: list[dict] | None = None, creator: dict | None = None,
           prior: list | None = None, topic: str | None = None) -> dict:
    """The full creative-quality read of one candidate, for the qualification
    block: defects with reasons, opportunity lenses, near-duplicates and the
    five scores. Deterministic; nothing here calls a model."""
    findings = explain_defects(candidate, records)
    lenses = opportunity_lenses(candidate, records, signals)
    dupes = near_duplicates(candidate, prior or [], topic=topic,
                            skip_identical=True) if prior else []
    if dupes:
        top = dupes[0]
        findings.append({
            "code": "NEAR_DUPLICATE_PREMISE",
            "reason": f"repeats the channel's idea '{top['title']}' "
                      f"(similarity {top['similarity']} on {top['basis']}; "
                      f"shared: {', '.join(top['shared'][:6])})",
            "field": "title", "evidence_ids": [],
        })
    return {
        "version": CREATIVE_QUALITY_VERSION,
        "defects": findings,
        "defect_codes": [d for d in DEFECTS if d in {f["code"] for f in findings}],
        "lenses": lenses,
        "primary_lens": lenses[0]["lens"] if lenses else None,
        "near_duplicates": dupes[:3],
        "scores": quality_scores(candidate, records, creator, prior, lenses, findings),
    }
