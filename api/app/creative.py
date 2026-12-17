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
    # "montage" is packaging only as the video's own format ("GTA 6 montage",
    # "a montage of…"); "Recreating a B&W street photo montage" names the
    # thing a viewer asked about (calibration 2026-12-03, jobs 1c61a362, 796c9b66).
    r"\bshowcase\b|\bhighlight\b|\bmontage(?=\s*$|\s+of\b|\s*\|)|\bdeep dive\b|"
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
    r"\bwhat['’]?s new\b|\bnew features in\b|\bwhich is right for you\b|"
    # A view count is never a title. The product assesses reach potential; it
    # never promises or predicts a number (owner direction 2026-12-05, and the
    # standing rule that no idea guarantees views).
    r"\bmillion views?\b|\b\d+ views?\b|\bviral\b|\bgo viral\b|"
    r"\bview count\b|\bblow up\b|\bguaranteed views?\b)",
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
    # Creative Playbook (api/app/playbook.py, docs/creative-playbook.md).
    "SPOILED_HOOK", "FORCED_COMPARISON", "NEWS_AS_TITLE",
    # Entertaining Breakthrough-style concepts. Technology can be the subject.
    # A tutorial, a technical explainer, a product summary, an article list,
    # predictable "I try X" packaging, or a joke with no mechanism cannot.
    "TECHNICAL_EXPLANATION", "BORING_SUMMARY", "ARTICLE_RECOMMENDATION",
    "PREDICTABLE_TRY", "EMPTY_HUMOR",
)

# Packaging the entertainment bar rejects outright. Rescue must not put these
# back on the Ideas tab after the gate refused them.
ENTERTAINMENT_BLOCKS = frozenset({
    "TECHNICAL_EXPLANATION", "BORING_SUMMARY", "ARTICLE_RECOMMENDATION",
    "PREDICTABLE_TRY", "EMPTY_HUMOR", "GENERIC_TUTORIAL",
})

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
    for finding in out:
        # Wording a retry can repair without changing the idea (see ``triage``).
        finding.setdefault("fixable", is_fixable_finding(finding))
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

# Rewritten 2026-12-03 from the Creative Playbook (api/app/playbook.py). The
# old instruction defined the demonstration as "the concrete thing built, run,
# compared or broken", and its only worked example was a side-by-side cook-off;
# the model answered with a test or a comparison for nearly every concept (the
# owner's "forced, expensive experiments"). Each candidate now picks one of
# twelve premise archetypes, and a test is one archetype among them.
CONCEPT_FIELDS = (
    "audience_problem", "premise", "demonstration",
    "visible_result", "viewer_transformation", "unique_contribution",
    "experiment_status",
    # Mission 031.1: what kind of experiment this is. An undeclared concept is
    # read as a VISUAL_EXPLANATION, never as proof of real software behaviour.
    "experiment_class",
    # Creative Playbook: the kind of video, what keeps a viewer to the end,
    # and the creator's realistic effort (quick | moderate | heavy).
    "archetype", "why_keep_watching", "effort", "humor_mechanism",
    # The one creative mechanism (api/app/playbook.py CREATIVE_MECHANISMS).
    # Advisory prose was not enough: a run generated ten wordings of one
    # question because nothing made the mechanism a discrete, checkable axis.
    "mechanism",
    # The viewer-experience contract (Mission 031). A technically interesting
    # subject is not a video: the candidate must say what is on screen, what
    # happens, what changes, and what the creator physically does.
    "surprise", "creator_action",
)


def concept_instruction(creator: dict | None = None) -> str:
    """The concept contract, with this channel's creative DNA filled in."""
    from . import playbook

    return (
        "\n\n" + playbook.dna_line(playbook.creative_dna(creator)) + "\n"
        "A broad subject is NOT a video. Give each candidate a DIFFERENT "
        "archetype and exactly one creative mechanism:\n"
        + playbook.mechanism_brief() + "\n"
        + playbook.archetype_brief() + "\n"
        "Fields (one or two sentences each): archetype (one code above); mechanism "
        "(one id above — the single creative device this video uses); "
        "audience_problem (the person and what they hit); premise (one sentence a "
        "non-expert would click); why_keep_watching (what unfolds to the end); "
        "demonstration (what happens on screen); visible_result (the payoff the "
        "viewer sees); unique_contribution (what existing videos miss); "
        "humor_mechanism (the comic logic — misunderstanding, reversal, "
        "constraint — not a random joke); surprise (the turn the viewer does not "
        "expect); creator_action (what the creator physically does on camera); "
        "effort (quick|moderate|heavy for THIS creator); experiment_status "
        "(PROPOSED_EXPERIMENT | CREATOR_SUPPLIED_EXPERIENCE | "
        "VERIFIED_COMPLETED_EXPERIMENT | OBSERVED_EXTERNAL_RESULT | "
        "HYPOTHETICAL_OUTCOME).\n"
        "Answer these seven questions: what will viewers SEE (the main visual, "
        "not the subject); what actually HAPPENS; what CHANGES; what makes a "
        "stranger CURIOUS (the open question, not the answer); what is "
        "SURPRISING; what the PAYOFF is; and what the creator must physically "
        "DO. A concept that cannot answer one of them is not ready.\n"
        "experiment_class is one of REAL_TOOL_EXPERIMENT, "
        "ORIGINAL_INTERACTIVE_INVENTION, ILLUSTRATIVE_SIMULATION, "
        "SOFTWARE_COMPARISON, VISUAL_EXPLANATION or CREATIVE_CHALLENGE. "
        "Declare honestly: a simulation is never proof of real software "
        "behaviour, and only a real tool experiment or an original invention "
        "may claim a real result.\n"
        "Rules:\n"
        "- Judge the video as a viewer: would a stranger voluntarily watch it, "
        "is something visibly interesting happening, and does it end somewhere? "
        "Reject an explanation dressed as an experiment.\n"
        "- Reject generic AI news, abstract patent explanations, subjects with "
        "no visual payoff, and ideas whose production effort is unrealistic.\n"
        "- Reject technical explainers, generic tutorials, boring product "
        "summaries, article recommendations, and 'I try X' packaging when the try "
        "is not the hook.\n"
        "- The demonstration must PRODUCE something visible: a chart, a clip, a "
        "file, a measurement, a before-and-after, a failure, a playable result. "
        "'I walk through the steps', 'I show how to fix', 'I explain how' and "
        "'step-by-step' are tutorials; they are rejected before selection.\n"
        "- Prefer a quick idea filmable in one sitting. Run a test only when its "
        "result is unknown and is the point; never do a long task twice.\n"
        "- Never present a proposed result as a completed fact. If it has not been "
        "run, use PROPOSED_EXPERIMENT and describe what you EXPECT. A title states "
        "an outcome ONLY for VERIFIED_COMPLETED_EXPERIMENT, "
        "CREATOR_SUPPLIED_EXPERIENCE or OBSERVED_EXTERNAL_RESULT.\n"
        "- A PROPOSED_EXPERIMENT is written in the FUTURE or conditional tense: "
        "'I'm going to feed…', 'This video tests…', 'We'll see whether…'. Never "
        "the past tense ('I fed…', 'I tested…', 'I watched…') — the creator has "
        "not run it yet, so a past-tense hook reports an experience nobody had.\n"
        "- The hook opens the question; it never states the conclusion.\n"
        "- Curiosity first: any subject, but it must read as a curious video — a "
        "question whose answer is not obvious, never a subject overview.\n"
        "- Reach: it should have the potential to travel to a million viewers — a "
        "question a stranger would ask, a scale anyone can feel. Potential, never "
        "a promise: never claim, predict or imply a view count.\n"
        "- News is the why_now, not the title. Never '<release>: I try it'.\n"
        "- Never invent a source, statistic, quote, version number or personal "
        "experience. 'I tried' is not specificity. Do not copy an evidence title.\n"
        "- Titles never use explained, tutorial, step-by-step, the truth about, "
        "Understanding, guide, for beginners, deep dive, overview, or how to.\n"
        "- The promise never says you'll learn, you'll understand, discover, "
        "explore, or unlock.\n"
        "- why_now uses 'this week', 'latest', 'recently' or 'breaking' ONLY with "
        "an evidence item from the last 7 days.\n"
        "- Cite official, authoritative or news items for facts; a `video` item is "
        "never as the source of a fact.\n"
    )


CONCEPT_INSTRUCTION = concept_instruction(None)


# --- bounded model critique ------------------------------------------------

CRITIQUE_SYSTEM = (
    "You are a demanding editorial critic. Technology may be the subject. A "
    "non-expert watches for entertainment, discovery, or a useful change. "
    "Reject an excessively technical explanation, a generic tutorial, a boring "
    "product summary, an article recommendation, and predictable 'I try X' "
    "packaging when the try is not the hook. Also reject a broad subject and a "
    "title that is the subject plus 'for beginners', 'guide', 'tutorial', "
    "'questions', 'tips', 'review', or 'deep dive'. A humor line that is only "
    "'be funny' or a random joke is EMPTY_HUMOR. A real concept has one "
    "clickable sentence, a recognizable hook, something to watch, a payoff, a "
    "humor mechanism, and a feasible production. Never invent evidence. "
    "Return JSON only."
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
    from . import playbook

    prompt = (
        playbook.dna_line(playbook.creative_dna(creator)) + "\n"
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
    "SPOILED_HOOK": "the hook states the conclusion the video sets out to find; "
                    "open the question instead (playbook P11)",
    "FORCED_COMPARISON": "it forces a comparison or experiment the idea does not "
                         "need (a long task done twice, or a broad question timed "
                         "with a stopwatch); keep the question and show the one "
                         "decisive moment, or pick another archetype (playbook P20)",
    "NEWS_AS_TITLE": "the title is a news item plus a generic act; the news is the "
                     "why_now, the title carries the question or discovery it "
                     "raises (playbook P21)",
    "TECHNICAL_EXPLANATION": "it explains how something works instead of showing "
                             "a surprising, watchable event; keep the technology "
                             "and invent a hook a non-expert would click",
    "BORING_SUMMARY": "it summarizes a product, release, or feature list; show "
                      "one thing behaving in a way the viewer did not expect",
    "ARTICLE_RECOMMENDATION": "it retells an article's recommendations; the "
                              "video has to do something the article did not film",
    "PREDICTABLE_TRY": "the title is 'I try X' and the try is not the hook; name "
                       "the unexpected event, and let the try stay in the method",
    "EMPTY_HUMOR": "the humor line is a random joke or 'be funny'; name the "
                   "comic logic (misunderstanding, reversal, constraint, or "
                   "the tool behaving unexpectedly)",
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
# A template placeholder the model left unfilled ("[Tool Name]", "[X]"). Real
# titles do not carry brackets; a leaked placeholder is a defect, not a title.
_PLACEHOLDER = re.compile(
    r"\[[^\]\n]{0,40}\b(?:tool|feature|name|insert|replace|your|the|a|an|x|n|"
    r"number|here|something|whatever|todo|tbd)\b[^\]\n]{0,40}\]"
    r"|\b(?:TODO|TBD|Lorem ipsum)\b",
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
    # A habit nobody supplied: "3 Mistakes I See Every Week" (real, 2026-12-03).
    r"|\b(?:i|we)\s+(?:see|get|hear|answer|fix|review)\s+(?:\w+\s+){0,2}?(?:every|each)\s+"
    r"(?:day|week|month)\b"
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
        # The release a point release replaces: 21.2.1 implies 21.2 exists
        # (job 6d205256 compared "21.2 and 21.2.1" and was refused for it).
        if any(d.startswith(version + ".") for d in dotted):
            continue
        if not dotted and version.replace(".", "") in digit_tokens:
            continue
        out.append(version)
    return out


def evidenced_version(version: str, candidate: dict,
                      records: list[dict] | None = None) -> str | None:
    """The dotted version the evidence spells for a misread one: "21.21" or
    "2121" for "21.2.1". None when the evidence has no such version."""
    texts = [_ref_text(r, raw=True) for r in _cited(candidate, records)]
    texts += [_ref_text(r, raw=True) for r in records or []]
    digits = version.replace(".", "")
    for dotted in dict.fromkeys(_VERSION.findall(" ".join(texts))):
        if dotted.replace(".", "") == digits and dotted != version:
            return dotted
    return None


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
    word = re.sub(r"['’]s$", "", word.lower().strip("'’"))
    for suffix in _SUFFIXES:
        if word.endswith(suffix) and len(word) - len(suffix) >= 3:
            word = word[: -len(suffix)]
            break
    # "grade", "graded" and "grading" are one word (the node-tree concepts of
    # runs fad5a8e1 and 2aa4ac9b against their source video).
    if len(word) > 4 and word.endswith("e"):
        word = word[:-1]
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


# --- payoff devices (Creative Playbook) -----------------------------------------
#
# A test is one way to pay a viewer off, not the only one. The old gates treated
# "no timer, no side-by-side" as "nothing happens", which pushed every concept
# into an experiment or comparison (the owner's "forced, expensive" complaint).
# A named problem made to go away, a hidden thing revealed, a cause traced, a
# reusable reference built or a before turned into an after is also something
# the viewer watches happen.

_SYMPTOM = re.compile(
    r"\b(?:muddy|blank|crash\w*|freez\w*|stutter\w*|lag\w*|flicker\w*|banding|noisy|"
    r"noise|out of sync|desync\w*|washed[- ]out|blown[- ]out|clipping|overexpos\w*|"
    r"underexpos\w*|grain\w*|blur\w*|jitter\w*|choppy|dropp\w* frames|won['’]?t|"
    r"doesn['’]?t|can['’]?t|fails?|failing|error\w*|stuck|missing|broken|"
    r"(?:too |runs? |painfully )slow|slow (?:render|export|playback|preview)\w*|"
    r"overheat\w*|too (?:loud|quiet|dark|bright|hot)|wrong|mismatch\w*|greyed[- ]out)\b",
    re.I,
)
_REVEAL = re.compile(
    r"\b(?:reveal\w*|uncover\w*|trac(?:e|es|ed|ing)|follow(?:s|ed|ing)? (?:one|the|a)|"
    r"map(?:s|ped|ping)? (?:out|every|each|the)|annotat\w*|highlight\w* (?:where|the)|"
    r"zoom\w* (?:in|into)|open(?:s|ed|ing)? (?:the|its) (?:file|log|settings?|code|menu)|"
    r"read(?:s|ing)? (?:the|a) (?:log|document|changelog|source|filing)|"
    r"worked example|walk(?:s|ing)? through (?:one|a single|the real)|"
    r"diagram|animat\w*|analogy|step by step on|built up)\b",
    re.I,
)
_AFTER = re.compile(
    r"\b(?:before[- ](?:and|&|/)[- ]after|after\b.{0,40}\bbefore|the fixed|now (?:looks|"
    r"plays|runs|reads|works|sounds)|no longer|gone|clean(?:ed)? up|restored|working)\b",
    re.I,
)
_RESOURCE = re.compile(
    r"\b(?:cheat ?sheet|preset|template|checklist|reference (?:chart|card|sheet|table)|"
    r"one[- ]page|lut|map|chart|diagram|downloadable|flow ?chart)\b",
    re.I,
)


def payoff_device(candidate: dict) -> str | None:
    """How the concept pays the viewer off on screen: ``test``, ``fix``,
    ``reveal``, ``resource`` or ``transformation``; None when nothing
    happens that the viewer could watch. A labelled heuristic."""
    concept = _concept(candidate)
    demo = _AUDIENCE_METRIC.sub(" ", concept.get("demonstration") or "")
    visible = concept.get("visible_result") or ""
    problem = " ".join(str(x) for x in (candidate.get("title"),
                                        concept.get("audience_problem")) if x)
    if _STRONG_TEST.search(demo) or _CHECK_TEST.search(demo):
        return "test"
    if _SYMPTOM.search(problem) and _filled(demo, 15) and _filled(visible, 12):
        return "fix"
    if _RESOURCE.search(visible) and _filled(demo, 15):
        return "resource"
    if _AFTER.search(f"{demo} {visible}") and _filled(visible, 12):
        return "transformation"
    if _REVEAL.search(demo) and _filled(visible, 12):
        return "reveal"
    return None


# --- what kind of experiment this is ------------------------------------------
#
# Mission 031.1: "experiment" covered six different things, and a simulation was
# being presented as proof of real software behaviour. The class is declared by
# the concept and read deterministically; an undeclared concept is honestly a
# VISUAL_EXPLANATION, never an experiment by implication.
EXPERIMENT_CLASSES = (
    "REAL_TOOL_EXPERIMENT",
    "ORIGINAL_INTERACTIVE_INVENTION",
    "ILLUSTRATIVE_SIMULATION",
    "SOFTWARE_COMPARISON",
    "VISUAL_EXPLANATION",
    "CREATIVE_CHALLENGE",
)
# Classes that show something actually happen. The viewer-experience exemption
# applies only to these: a declared archetype alone is not an experiment.
OBSERVABLE_CLASSES = frozenset({
    "REAL_TOOL_EXPERIMENT", "ORIGINAL_INTERACTIVE_INVENTION",
    "SOFTWARE_COMPARISON", "CREATIVE_CHALLENGE",
})
_PROOF_LANGUAGE = re.compile(
    r"\b(?:proves?|proved|proof|verified|confirmed|demonstrates? that|"
    r"shows? that .{0,40} works)\b", re.I)


def experiment_class(candidate: dict) -> str:
    """The declared experiment class, or the honest default.

    A concept that declares a class is believed only when the class is one of
    ``EXPERIMENT_CLASSES``; anything else is a visual explanation.
    """
    concept = _concept(candidate)
    declared = str(concept.get("experiment_class") or "").strip().upper()
    if declared in EXPERIMENT_CLASSES:
        return declared
    archetype = str(concept.get("archetype") or "").strip().upper()
    demo = " ".join(str(x) for x in (concept.get("demonstration"),
                                     concept.get("visible_result")) if x)
    if archetype in {"ABSURD_CONSTRAINT", "ORIGINAL_INVENTION", "ORIGINAL INVENTION"}:
        return "ORIGINAL_INTERACTIVE_INVENTION"
    if re.search(r"\b(?:screen[- ]record\w*|open the (?:app|tool)|type into|"
                 r"run the (?:command|tool|app)|install|build the)\b", demo, re.I):
        return "REAL_TOOL_EXPERIMENT"
    if re.search(r"\b(?:versus|vs\.?|compare|comparison)\b", demo, re.I):
        return "SOFTWARE_COMPARISON"
    if archetype in {"CHALLENGE", "CREATIVE_CHALLENGE"} or "challenge" in demo.lower():
        return "CREATIVE_CHALLENGE"
    return "VISUAL_EXPLANATION"


def simulation_presented_as_proof(candidate: dict) -> bool:
    """Whether a simulation claims to prove real software behaviour.

    A simulation is legitimate entertainment or explanation. It becomes an
    integrity defect the moment it asserts a real result: ``proves``, ``proof``,
    ``verified``, or a verified/observed status it cannot have earned.
    """
    concept = _concept(candidate)
    if experiment_class(candidate) != "ILLUSTRATIVE_SIMULATION":
        return False
    status = str(concept.get("experiment_status") or "").upper()
    if status in {"VERIFIED_COMPLETED_EXPERIMENT", "OBSERVED_EXTERNAL_RESULT"}:
        return True
    text = " ".join(str(x) for x in (concept.get("premise"), concept.get("demonstration"),
                                     concept.get("visible_result"), candidate.get("promise")) if x)
    return bool(_PROOF_LANGUAGE.search(text))


# --- independent viewer critic ------------------------------------------------
#
# Mission 031.1: a second read that asks what a viewer would experience, not
# what a researcher found. Deterministic, no model, no audience prediction. The
# questions it cannot answer are recorded as "no" with the reason, never
# guessed as a success.

VIEWER_QUESTIONS = (
    ("voluntary_watch", "Would a stranger voluntarily watch this?"),
    ("visual_interest", "What visually interesting thing happens on screen?"),
    ("premise_clarity", "Is the premise understandable in one sentence?"),
    ("uncertainty", "Is the outcome genuinely uncertain or surprising?"),
    ("recordable", "Can an ordinary creator record it in one session?"),
    ("silent_possible", "Can it be filmed without unnecessary speaking?"),
    ("payoff", "Is there a satisfying payoff?"),
    ("not_already_suggested", "Has this exact experience already been suggested?"),
)

_VISUAL_ACT = re.compile(
    r"\b(?:click|clicks|type|types|drag|drop|run|runs|press|presses|hold|"
    r"compare|compares|record|records|capture|render|renders|show|shows|"
    r"reveal|reveals|draw|draws|build|builds|open|opens|search|searches|"
    r"scroll|scrolls|test|tests|break|breaks|fail|fails|export|exports)\b", re.I)
_SILENT_CAPTURE = re.compile(
    r"\b(?:screen[- ]record\w*|screen capture|capture the screen|type|types|"
    r"click|clicks|drag|drop|scroll|keyboard|shortcut|menu|button|"
    r"split[- ]screen|timeline|cursor|terminal|command)\b", re.I)
# An understanding is a good thing to teach; it is not a payoff to watch.
_UNDERSTANDING_ONLY = re.compile(
    r"^\s*(?:a\s+|an\s+|the\s+)?(?:clear\s+|better\s+|deeper\s+)?"
    r"(?:understanding|insight|clarity|sense|picture|grasp|knowledge|"
    r"explanation|overview)\b", re.I)


def viewer_critic(candidate: dict, prior: list | None = None) -> dict:
    """Eight questions a viewer would ask. ``critical`` failures block leading."""
    concept = _concept(candidate)
    title = candidate.get("title") or ""
    hook = candidate.get("hook") or ""
    premise = concept.get("premise") or ""
    demo = concept.get("demonstration") or ""
    visible = concept.get("visible_result") or ""
    action = concept.get("creator_action") or ""
    promise = candidate.get("promise") or ""
    surprise = concept.get("surprise") or ""
    effort = str(concept.get("effort") or candidate.get("production_effort") or "").lower()
    answers = []

    def ask(key: str, ok: bool, reason: str) -> None:
        answers.append({"id": key, "question": dict(VIEWER_QUESTIONS)[key],
                        "answer": "yes" if ok else "no", "reason": reason})

    question = bool(re.search(r"\b(?:why|how|what|whether|can|does|which)\b",
                              f"{title} {hook} {premise}", re.I))
    watch = bool(_TENSION.search(f"{premise} {hook}")) or (
        question and _filled(visible, 12)) or (
        title_specificity(title) >= 3 and _filled(demo, 15) and _filled(visible, 12))
    ask("voluntary_watch", watch,
        "the hook holds an open question and promises something visible"
        if watch else "the hook states the answer and promises nothing on screen")

    walkthrough = bool(re.search(
        r"\b(?:walk(?:s|ed|ing)? through|show(?:s|ed|ing)? how to|"
        r"explain(?:s|ed|ing)? how|step[- ]by[- ]step|tutorial|guide to)\b",
        f"{demo} {action}", re.I))
    artifact = bool(_ARTIFACT.search(visible))
    visual = artifact or (bool(_VISUAL_ACT.search(demo)) and _filled(demo, 20)
                          and not walkthrough)
    ask("visual_interest", visual,
        "an observable on-screen act is described" if visual
        else "nothing observable is described on screen")

    clear = 20 <= len(premise) <= 240 and title_specificity(title) >= 2
    ask("premise_clarity", clear,
        "the premise names the subject, the act and the question" if clear
        else "the premise is missing, generic or too long to repeat in one sentence")

    uncertain = _filled(surprise, 10) or bool(
        _TENSION.search(f"{premise} {hook}"))
    ask("uncertainty", uncertain,
        "the concept names a turn or holds an unresolved question" if uncertain
        else "the outcome is stated up front, so there is nothing to discover")

    recordable = _filled(demo, 15) and effort != "heavy"
    ask("recordable", recordable,
        "one creator can record the described act in a single session" if recordable
        else "the demonstration is too thin or declared heavy for one session")

    silent = bool(_SILENT_CAPTURE.search(f"{demo} {action}"))
    ask("silent_possible", silent,
        "the described action can be captured silently and narrated later" if silent
        else "no silent capture path is described; a note, not a rejection")

    payoff = bool(
        artifact or _TAKEAWAY.search(promise)
        or (payoff_device(candidate) and _filled(visible, 12)
            and not _UNDERSTANDING_ONLY.search(visible))
        or (bool(_VISUAL_ACT.search(demo)) and _filled(visible, 12)
            and not walkthrough and not _UNDERSTANDING_ONLY.search(visible)))
    if walkthrough and not artifact:
        payoff = False
    ask("payoff", payoff,
        "the viewer gets a visible result, a takeaway or a reveal" if payoff
        else "the visible result is an understanding, not something to watch")

    dupes = near_duplicates(candidate, prior or [], skip_identical=True) if prior else []
    ask("not_already_suggested", not dupes,
        "no stored idea shares this premise, demonstration and payoff" if not dupes
        else f"repeats '{dupes[0]['title']}' (similarity {dupes[0]['similarity']})")

    by_id = {a["id"]: a for a in answers}
    critical = sorted(i for i in ("voluntary_watch", "visual_interest",
                                  "premise_clarity", "payoff")
                      if by_id[i]["answer"] == "no")
    passed = sum(a["answer"] == "yes" for a in answers)
    return {
        "questions": answers,
        "passed": passed,
        "critical": critical,
        "weaknesses": [f"{a['question']} {a['reason']}"
                       for a in answers if a["answer"] == "no"],
        "watchable": not critical,
        "verdict": "WATCHABLE" if not critical and passed >= 6 else "WEAK",
        "method": "deterministic viewer critic; no audience prediction",
    }



# --- entertainment bar -------------------------------------------------------
#
# Technology can be the subject. A non-expert still has to want to click.
# These patterns are the failure modes the prompts name. A recognizable
# mechanism in the hook keeps a technical subject that is actually a video.

_TECH_EXPLAIN = re.compile(
    r"\b(?:how (?:the |a |an |your )?(?:[\w'-]+ ){0,6}?works\b|"
    r"under the hood|\binternals?\b|"
    r"(?:technical|in-depth|detailed) (?:explanation|breakdown|overview)|"
    r"architecture (?:of|overview)|algorithm behind|"
    r"source[- ]code (?:walkthrough|tour)|implementation details)\b",
    re.I,
)
_BORING_SUMMARY = re.compile(
    r"\b(?:product (?:summary|overview|roundup|review)|"
    r"specs?(?: and|&) features|"
    r"feature (?:list|overview|summary|tour)|"
    r"(?:quick |brief |full |complete )?(?:summary|overview|rundown) of "
    r"(?:the )?(?:new )?(?:[\w-]+ ){0,3}?(?:product|app|tool|software|release|"
    r"update|editor)|"
    r"everything (?:new|included) in|what(?:'s| is) included|"
    r"hands-?on overview)\b",
    re.I,
)
_ARTICLE_REC = re.compile(
    r"\b(?:this article|according to (?:the |this )?(?:article|blog post|post|blog)|"
    r"(?:the |this )article (?:recommends|suggests|says)|"
    r"based on (?:the |this )?(?:article|blog post)|"
    r"(?:tips|tools|apps|ideas|things) (?:from|in) (?:the |this )?(?:article|"
    r"blog post|post)|"
    r"as (?:the )?(?:article|post) (?:says|recommends|suggests))\b",
    re.I,
)
_TRY_PACKAGING = re.compile(
    r"^(?:i|we)\s+(?:try|tried|test|tested|use|used|review|reviewed)\b",
    re.I,
)
_JOKE_STUB = re.compile(
    r"^(?:none|n/?a|no humor|no humour|random jokes?|just (?:be )?funny|"
    r"add (?:some |a )?jokes?|haha+|lol+|be humorous|make it funny|"
    r"throw in (?:a |some )?jokes?)\.?$",
    re.I,
)
_COMIC_LOGIC = re.compile(
    r"\b(?:misread\w*|misunderstand\w*|role reversal|"
    r"thinks? (?:it|they|the)|judges?|refuses?|confesses?|"
    r"as if|punchline|the joke is|swaps? places)\b",
    re.I,
)


def humor_is_meaningful(text: str) -> bool:
    """True when the line names comic logic, not a request to be funny."""
    from . import playbook

    text = " ".join((text or "").split())
    if len(text) < 12 or _JOKE_STUB.match(text):
        return False
    return bool(playbook.mechanism_named(text) or _COMIC_LOGIC.search(text))


def _hook_blob(candidate: dict) -> str:
    concept = _concept(candidate)
    return " ".join(str(part) for part in (
        candidate.get("title"), candidate.get("hook"), concept.get("premise"),
    ) if part)


def _has_creative_hook(candidate: dict) -> bool:
    from . import playbook

    blob = _hook_blob(candidate)
    return bool(playbook.mechanism_named(blob) or _COMIC_LOGIC.search(blob))


def _humor_slot(candidate: dict):
    """The humor field when the concept actually carries one, else None.

    A legacy candidate with no humor field is not failed here. A blank or
    joke-stub field is, because the generator was asked for the logic.
    """
    concept = candidate.get("concept")
    if isinstance(concept, dict) and "humor_mechanism" in concept:
        return concept.get("humor_mechanism") or ""
    if "humor_mechanism" in candidate:
        return candidate.get("humor_mechanism") or ""
    return None


def entertainment_findings(candidate: dict) -> list[dict]:
    """Deterministic entertainment failures. Each item matches ``explain_defects``."""
    out: list[dict] = []

    def add(code: str, reason: str, field: str = "title") -> None:
        out.append({"code": code, "reason": reason, "field": field,
                    "evidence_ids": []})

    concept = _concept(candidate)
    title = (candidate.get("title") or "").strip()
    premise = (concept.get("premise") or "").strip()
    promise = (candidate.get("promise") or "").strip()
    angle = (candidate.get("angle") or "").strip()
    body = " ".join(part for part in (title, premise, promise, angle) if part)
    if tech := _TECH_EXPLAIN.search(title) or _TECH_EXPLAIN.search(premise):
        if not _has_creative_hook(candidate):
            add("TECHNICAL_EXPLANATION",
                f"it explains the mechanism ('{tech.group(0)}') instead of a "
                "hook a non-expert would click")
    if summary := _BORING_SUMMARY.search(title) or _BORING_SUMMARY.search(premise):
        add("BORING_SUMMARY",
            f"it summarizes a product ('{summary.group(0)}') instead of showing "
            "one surprising event", "title" if _BORING_SUMMARY.search(title) else "premise")
    if article := _ARTICLE_REC.search(body):
        add("ARTICLE_RECOMMENDATION",
            f"it recommends what an article already said ('{article.group(0)}')",
            "premise" if _ARTICLE_REC.search(premise) else "title")
    if _TRY_PACKAGING.search(title) and not _has_creative_hook(candidate):
        add("PREDICTABLE_TRY",
            "the title is 'I try X' packaging and the try is not the hook")
    slot = _humor_slot(candidate)
    if slot is not None and not humor_is_meaningful(slot):
        shown = " ".join(str(slot).split())[:80] or "empty"
        add("EMPTY_HUMOR",
            f"humor has no mechanism ('{shown}')", "humor_mechanism")
    return out


def entertainment_block_codes(candidate: dict) -> list[str]:
    """Defect codes the entertainment bar fires, in DEFECTS order."""
    found = {item["code"] for item in entertainment_findings(candidate)}
    return [code for code in DEFECTS if code in found]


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
    out.extend(entertainment_findings(candidate))
    concept = _concept(candidate)
    demo = concept.get("demonstration") or ""
    tests = bool(_STRONG_TEST.search(demo))
    body = [(f, t) for f, t in _fields(candidate, ("promise", "demonstration",
                                                   "visible_result"))]

    # Generic tutorial: a how-to shape where nothing happens on camera. A
    # named problem made to go away, a reveal or a built reference is a
    # payoff too (playbook: a test is not the only one).
    tutorial_title = _TUTORIAL_TITLE.search(title)
    tutorial_body = [f for f, t in body if _TUTORIAL_BODY.search(t)]
    device = payoff_device(candidate)
    if not device and (tutorial_title or len(tutorial_body) >= 2):
        what = (f"title opens as a how-to ('{tutorial_title.group(0)}')"
                if tutorial_title else
                f"{' and '.join(tutorial_body)} describe a walkthrough")
        add("GENERIC_TUTORIAL", f"{what} and nothing happens on screen (no "
            "problem made to go away, reveal, reference built or test)",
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

    # Creative Playbook findings (api/app/playbook.py).
    from . import playbook as _playbook

    spoiler = _playbook.spoiled_hook(candidate)
    if spoiler:
        add("SPOILED_HOOK", f"the hook states the verdict the video is meant to "
            f"find ('{spoiler}'); a hook opens the question", "hook")
    forced = _playbook.forced_comparison(candidate)
    if forced:
        add("FORCED_COMPARISON", forced, "demonstration")
    news = _playbook.news_as_title(candidate)
    if news:
        add("NEWS_AS_TITLE", f"the title is the news item ('{news}') plus a generic "
            "act; the news belongs in why_now")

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
    placeholder = _PLACEHOLDER.search(title)
    if placeholder:
        add("GENERIC_TOPIC", f"'{placeholder.group(0)}' is an unfilled template "
            "placeholder, not a title")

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
    selection = unsourced_selection(candidate, cited)
    if selection:
        add("EVIDENCE_MISMATCH", selection["reason"], selection["field"],
            selection["evidence_ids"])

    # Feasibility the creator cannot meet on camera.
    joined = " ".join(t for _f, t in _fields(candidate, ("demonstration",
                                                         "visible_result")))
    if re.search(r"\bupload (?:both|them both|it twice|(?:the same|one) video twice)\b",
                 joined, re.I) and re.search(
            r"\b(?:search )?rank\w*\b|\bviews\b", joined, re.I):
        add("IMPLAUSIBLE_PRODUCTION", "the result depends on uploading the same "
            "video twice and comparing public ranking or views, which the "
            "creator cannot control or film", "demonstration")
    elif metric := audience_metric_payoff(candidate):
        add("IMPLAUSIBLE_PRODUCTION", f"the payoff is an audience metric "
            f"('{metric[1]}') the creator cannot produce on camera; measure "
            "something the recording itself shows (time, fixes, a side-by-side)",
            metric[0])
    return out


# "Three AI editors listed in the Guardian's Cyber Monday deals": products a
# concept says come FROM a cited source (runs 98b3c8f5, 014ee5e4, 8b87acfd,
# c18113f0, e8fe7bf2). The source must at least mention what is selected.
_PRODUCT_NOUN = (r"(?:tools?|editors?|apps?|plugins?|programs?|software|services?|"
                 r"deals?|products?|trackers?|platforms?|models?)")
_SELECTED_FROM = re.compile(
    rf"(?P<what>(?:[\w'’-]+\s+){{0,3}}?){_PRODUCT_NOUN}\s*\(?\s*"
    r"(?:(?:that are |which are )?(?:listed|featured|picked|chosen|taken)\s+)?"
    r"(?:from|in|on|off)\s+(?:the\s+|a\s+|an\s+|e\d+\b)?"
    r"(?P<src>(?:[\w'’-]+\s+){0,4}?(?:lists?|deals?|roundup|round-up|article|"
    r"report|thread|post|picks|e\d+)\b)",
    re.I,
)
_CATEGORY_SKIP = {"three", "two", "four", "five", "six", "several", "different",
                  "specific", "remaining", "cheapest", "best", "top", "popular",
                  "named", "the", "a", "an", "of", "all", "each", "its", "their",
                  "these", "those", "new", "free", "paid", "discounted", "some",
                  "most", "many", "vetted", "same", "and", "or", "every"}


def unsourced_selection(candidate: dict, cited: list[dict] | None = None) -> dict | None:
    """A concept that says its products come from a cited source the source
    does not support: none of the product's own words ("AI", "editing") is in
    any cited non-video item. The "Guardian's Cyber Monday list" never mentions
    an AI editor, so "three AI editing tools from it" is an invented link."""
    cited = cited if cited is not None else _cited(candidate)
    factual = [r for r in cited if _authority(r) not in ("video",)]
    if not factual:
        return None
    for field, text in _fields(candidate, ("demonstration", "premise", "title")):
        for match in _SELECTED_FROM.finditer(text):
            words = [w.lower().strip("'’") for w in re.findall(r"[\w'’-]+", match.group("what"))]
            category = [w for w in words[-2:] if w not in _CATEGORY_SKIP
                        and not w.isdigit() and len(w) >= 2]
            if not category:
                continue
            evidence_words = set()
            for ref in factual:
                for w in re.findall(r"[\w'’-]+", _ref_text(ref).lower()):
                    evidence_words.add(w)
                    evidence_words.add(_stem(w))
            if any(w in evidence_words or _stem(w) in evidence_words for w in category):
                continue
            ids = [r.get("id") for r in factual if r.get("id")]
            sources = "; ".join(f"{r.get('id') or '?'}: '{_ref_text(r)[:60]}'"
                                for r in factual[:2])
            what = " ".join(category)
            return {
                "field": field,
                "evidence_ids": ids,
                "reason": f"says the {what} items come from "
                          f"'{match.group('src').strip()}', but no cited source "
                          f"mentions '{what}' ({sources}); name products the "
                          "evidence actually lists",
            }
    return None


# A payoff measured in audience behaviour after publishing (views, CTR,
# retention, "goes viral") is not something the recording can show (runs
# 98b3c8f5, 8b87acfd, 014ee5e4, c18113f0, 8e19f022).
_AUDIENCE_METRIC = re.compile(
    r"\b(?:view counts?|(?:number of |most |more )views|gets? (?:the )?(?:most|more) "
    r"(?:views|engagement|clicks)|engagement (?:rates?|metrics?)|click[- ]through|"
    r"\bctr\b|retention (?:curves?|data|rates?|graphs?)|watch[- ]time|"
    r"average view duration|(?:more )?likely to go viral|goes? viral|viral[- ]ready|"
    r"search rankings?|subscribers? gained)",
    re.I,
)


def audience_metric_payoff(candidate: dict) -> tuple[str, str] | None:
    """(field, phrase) when the promised result is an audience metric."""
    for field, text in _fields(candidate, ("visible_result", "demonstration",
                                           "promise", "title")):
        match = _AUDIENCE_METRIC.search(text)
        if match:
            return field, match.group(0)
    return None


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


def _has_concept(item) -> bool:
    """A dict that carries a premise or demonstration, not just a title."""
    if not isinstance(item, dict):
        return False
    concept = item.get("concept") if isinstance(item.get("concept"), dict) else {}
    return bool(_filled(concept.get("premise") or item.get("premise"), 20)
                or _filled(concept.get("demonstration") or item.get("demonstration"), 20))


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
        status = item.get("status") if isinstance(item, dict) else None
        if _has_concept(candidate) and _has_concept(item):
            # Both sides carry premise and demonstration: compare the ideas,
            # not the titles (the Cyber Monday rewording scored 0.56 on title).
            sim = concept_similarity(candidate, item, common)
            flagged = (sim["same_direction"] if threshold == NEAR_DUPLICATE_THRESHOLD
                       else sim["similarity"] >= threshold)
            if flagged:
                out.append({"title": title, "similarity": sim["similarity"],
                            "title_similarity": sim["fields"].get("title"),
                            "premise_similarity": sim["fields"].get("premise"),
                            "shared": sim["shared_terms"], "basis": "concept",
                            "fields": sim["fields"], "status": status})
            continue
        result = premise_similarity(candidate, item, common)
        if result["similarity"] >= threshold:
            out.append({"title": title, **result, "status": status})
            continue
        # Paraphrases with no token overlap on title/angle still repeat the idea.
        from . import semantic

        score, sem_basis = semantic.near_duplicate_score(candidate, item)
        sem_limit = (semantic.SEMANTIC_NEAR_EMBED_THRESHOLD
                     if sem_basis == "embedding"
                     else semantic.SEMANTIC_NEAR_THRESHOLD)
        if semantic.shared_source_overlap(candidate, item):
            sem_limit -= 0.06
        if score >= sem_limit:
            shared = sorted(
                semantic.content_tokens(semantic.concept_blob(candidate))
                & semantic.content_tokens(semantic.concept_blob(item))
            )[:8]
            out.append({
                "title": title, "similarity": score, "title_similarity": None,
                "premise_similarity": None, "shared": shared,
                "basis": f"semantic_{sem_basis}", "status": status,
            })
    out.sort(key=lambda r: r["similarity"], reverse=True)
    return out


# --- creative territory coverage ---------------------------------------------

def _coverage_terms(item) -> set[str]:
    """The content words of a stored idea: title plus its premise and demo."""
    concept = _concept(item)
    return (_terms(" ".join([item.get("title") or "",
                             concept.get("premise") or "",
                             concept.get("demonstration") or ""]),
                   frame=True) - _GENERIC_VERBS)


def territory_of(candidate: dict) -> str:
    """The creative territory one candidate occupies, for a rejection steer.

    ``mechanism on subject``: the two axes a retry must change. A title alone
    says nothing about the execution, so this reads the stored mechanism and
    the content words of the title and premise.
    """
    from . import playbook as pb

    concept = _concept(candidate)
    mechanism = pb.mechanism_id(
        concept.get("mechanism") or candidate.get("mechanism") or "") or "unstated mechanism"
    terms = sorted(_coverage_terms(candidate))[:4]
    subject = ", ".join(terms) if terms else "an unstated subject"
    return f"{mechanism} on {subject}"


def coverage_brief(prior: list[dict], topic: str | None = None,
                   limit: int = 8) -> str:
    """Compact map of the creative territory this channel already covered.

    A saturated channel fails by re-proposing the same *execution*, not by
    returning to the same subject. This names the mechanisms and archetypes
    already spent, the ones never used, and the subject words that recur across
    the stored titles, so generation can move to an uncovered territory instead
    of rewording a spent one. Deterministic and bounded: no title list, no
    script text, no model call. Empty when the channel has no history.
    """
    from . import playbook as pb

    items = [p for p in prior or []
             if isinstance(p, dict) and (p.get("title") or "").strip()]
    if not items:
        return ""
    topic_common = _terms(topic or "") if topic else set()
    mechanisms: dict[str, int] = {}
    archetypes: dict[str, int] = {}
    subjects: dict[str, int] = {}
    for item in items:
        concept = _concept(item)
        mid = pb.mechanism_id(concept.get("mechanism") or item.get("mechanism") or "")
        if mid:
            mechanisms[mid] = mechanisms.get(mid, 0) + 1
        arch = str(concept.get("archetype") or item.get("archetype") or "").strip().upper()
        if arch in pb.ARCHETYPES:
            archetypes[arch] = archetypes.get(arch, 0) + 1
        for term in _coverage_terms(item) - topic_common:
            subjects[term] = subjects.get(term, 0) + 1
    used_m = sorted(mechanisms, key=lambda k: (-mechanisms[k], k))
    used_a = sorted(archetypes, key=lambda k: (-archetypes[k], k))
    unused_m = [m for m, *_rest in pb.CREATIVE_MECHANISMS if m not in mechanisms]
    unused_a = [a for a in pb.ARCHETYPE_CODES if a not in archetypes]
    worn = sorted((t for t, n in subjects.items() if n >= 3),
                  key=lambda t: (-subjects[t], t))
    lines = [f"Coverage: {len(items)} idea(s) already stored for this channel."]
    if used_m:
        lines.append("Mechanisms already used: " + ", ".join(
            f"{m} ({mechanisms[m]})" for m in used_m[:limit]) + ".")
    if used_a:
        lines.append("Archetypes already used: " + ", ".join(
            f"{a} ({archetypes[a]})" for a in used_a[:limit]) + ".")
    if worn:
        lines.append("Subject words worn across those titles: "
                     + ", ".join(worn[:10]) + ".")
    if unused_m:
        lines.append("Mechanisms NEVER used by this channel: "
                     + ", ".join(unused_m[:6]) + ".")
    if unused_a:
        lines.append("Archetypes NEVER used: " + ", ".join(unused_a[:4]) + ".")
    if unused_m or unused_a:
        lines.append(
            "A familiar subject is allowed; a spent execution is not. Prefer an "
            "unused mechanism or archetype, or a subject outside the worn list.")
    return "\n".join(lines)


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
# A shopping roundup: deals, sales, discounts, gift lists.
_RETAIL = re.compile(
    r"\b(?:deals?|sales?|discount\w*|coupons?|promo codes?|black friday|"
    r"cyber monday|prime day|gift guide|best buys?|bargains?|price drops?|"
    r"(?:\d+|very) best .{0,30}\bdeals)\b",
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
    elif _RELEASE.search(text) and not _RETAIL.search(text):
        # A shopping roundup is not a release: "Editor's update: Cyber Monday is
        # over" was labelled NEW_CAPABILITY and became the only lens the GTA
        # runs (98b3c8f5, e8fe7bf2, 8b87acfd) could build on.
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
# Scale and universality: the signals a stranger can feel without knowing the
# subject. Used only to *rank* ideas by reach potential, never to promise a
# number — the product never forecasts views.
_STAKES = re.compile(
    r"\b(?:first|last|every|everyone|nobody|no one|never|always|world(?:\s+'s)?|"
    r"biggest|smallest|fastest|slowest|cheapest|most expensive|worst|best|"
    r"million|billion|all of us|nobody has|no one has|still|after \d+|before \d+)\b",
    re.I,
)
_UNIVERSAL = re.compile(
    r"\b(?:money|time|health|sleep|memory|attention|food|sleep|deadline|"
    r"your (?:phone|computer|camera|car|home|job)|everyday|daily)\b",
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
    hook = candidate.get("hook") or ""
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

    # Curiosity: a real open question, not punctuation. The hook is where a
    # viewer's question actually lives — a model that writes a flat premise and
    # a real question in the hook is curious, and scoring only the premise
    # erased every one of them (measured 2026-12-05: 12 stored concepts all
    # scored 0 while their hooks asked "Why does your AI probe change when you
    # ask a different question?").
    value, reasons = 0, []
    if _TENSION.search(f"{premise} {hook}"):
        value += 1
        reasons.append(f"premise or hook holds a tension "
                       f"('{_TENSION.search(f'{premise} {hook}').group(0)}')")
    if lens_names & {"MISSING_DEMONSTRATION", "CONTRADICTORY_ADVICE", "AUDIENCE_QUESTION"}:
        value += 1
        reasons.append("rests on an open question: "
                       + ", ".join(sorted(lens_names & {"MISSING_DEMONSTRATION",
                                                         "CONTRADICTORY_ADVICE",
                                                         "AUDIENCE_QUESTION"})))
    if title_specificity(title) >= 3:
        value += 1
        reasons.append("title names a concrete subject and act")
    if re.search(r"\b(?:whether|which|does|if|why|what)\b",
                 f"{title} {hook} {premise}", re.I):
        value += 1
        reasons.append("names the unknown the video resolves")
    flat = codes & ({"UNVERIFIED_OUTCOME_CLAIM", "GENERIC_TOPIC", "LISTICLE"}
                    | ENTERTAINMENT_BLOCKS)
    if flat:
        if re.search(r"\b(?:whether|which|does|if|why|what)\b",
                     f"{title} {hook}", re.I):
            # Flat prose, but the hook asks a real question: curiosity does not
            # come *only* from packaging, so the penalty does not apply.
            reasons.append("flat premise, but the hook asks a real question")
        else:
            value -= 1
            reasons.append("curiosity comes from packaging or a flat premise: "
                           + ", ".join(sorted(flat)))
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
    generic = codes & ({"LISTICLE", "GENERIC_TOPIC"} | ENTERTAINMENT_BLOCKS)
    if generic:
        value -= 2
        reasons.append("generic format: " + ", ".join(sorted(generic)))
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
    device = payoff_device(candidate)
    if device:
        value += 1
        reasons.append(f"the payoff happens on camera ({device})")
    payoff_defects = codes & (
        {"WEAK_VIEWER_PROMISE", "NO_DEMONSTRABLE_PAYOFF"} | ENTERTAINMENT_BLOCKS)
    if not payoff_defects:
        value += 1
        reasons.append("no vague-promise or walkthrough defect")
    else:
        reasons.append("payoff defect: " + ", ".join(sorted(payoff_defects)))
    score("payoff", value, reasons)

    # Reach potential (owner direction 2026-12-05: "each idea generated on our
    # platform should have potential to reach million views"). This is an
    # editorial *assessment* used to rank and to steer generation — it is never
    # a prediction, never shown as an expected number, and never a promise.
    # Signals: broad curiosity, a scale a stranger can feel, a subject that is
    # not one tool version, and a payoff that travels.
    value, reasons = 0, []
    curiosity_value = int((scores.get("curiosity") or {}).get("score") or 0)
    if curiosity_value >= 2:
        value += 1
        reasons.append(f"curiosity {curiosity_value}/4: a real open question")
    if _STAKES.search(f"{title} {premise} {hook}"):
        value += 1
        reasons.append("names a scale or a first/last a stranger can feel")
    if _UNIVERSAL.search(
            f"{premise} {hook} {promise} {candidate.get('audience') or ''}"):
        value += 1
        reasons.append("rests on something everyday, not one tool version")
    if (scores.get("payoff") or {}).get("score", 0) >= 2 and not (
            codes & {"TECHNICAL_EXPLANATION", "BORING_SUMMARY", "ARTICLE_RECOMMENDATION"}):
        value += 1
        reasons.append("a payoff that travels without a trade audience")
    if not reasons:
        reasons.append("no mass-appeal signal found; it may still be a good niche video")
    score("reach_potential", value, reasons)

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
    if not reasons:
        # Baseline score with no persona and no audience-question lens still
        # needs a reason so ranking and reviews stay inspectable.
        reasons.append(
            "no channel persona or audience-question lens to raise relevance")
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
    if "FORCED_COMPARISON" in codes:
        value -= 1
        reasons.append("the work is done twice for a comparison the idea does not need")
    from . import playbook as _playbook

    effort = _playbook.estimate_effort(candidate, creator)
    if effort["effort"] == "heavy" and not heavy:
        value -= 1
        reasons.append("heavy to produce: " + "; ".join(effort["reasons"][1:3]))
    elif effort["effort"] == "quick" and value >= 4:
        reasons.append("quick to produce: " + effort["reasons"][0])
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
        "viewer_critic": viewer_critic(candidate, prior),
        "scores": quality_scores(candidate, records, creator, prior, lenses, findings),
    }


# --- concept-level originality --------------------------------------------------
#
# Two recommendations can differ in every title word and still be the same video:
# "Testing 3 Cyber Monday AI Editing Tools on a Real GTA 6 Edit" (run 98b3c8f5)
# and "Testing Cyber Monday AI Editing Deals on a Real GTA 6 Clip: Does the
# Discount Match the Quality?" (run 8b87acfd, the same channel's "Research
# again") share a premise (Cyber Monday AI editors), a demonstration (three
# tools on one GTA 6 clip, timed), a payoff (a cost/time/quality table) and
# their only factual source. Their titles score 0.56, under the 0.6 title
# threshold. The comparison below is per field, so the shared idea shows.
# Embedding-free: normalised, stemmed term sets per field, weighted, plus the
# overlap of the evidence each concept rests on.

# "subject" is the concept's core nouns: the terms its title shares with its own
# premise or demonstration ("Tamil love edit", "Bigg Boss eviction",
# "MotionVFX"). Two concepts on one subject with the same act are one video
# even when the wording of every other field differs.
CONCEPT_FIELD_WEIGHTS = {"subject": 0.30, "premise": 0.20, "demonstration": 0.20,
                         "promise": 0.10, "payoff": 0.10, "title": 0.10}
EVIDENCE_WEIGHT = 0.15
# Calibrated on 69 hand-labelled pairs of the 97 stored candidates
# (docs/creative-quality-review-2026-12-03.md): at 0.33, 33 of 39 "same video"
# pairs are caught and 4 of 30 "different video" pairs are merged; the old
# title/premise check at 0.6 caught 17 of 39.
SAME_DIRECTION = 0.33
# Below SAME_DIRECTION but this close is reported as a variant, not refused.
CLOSE_VARIANT = 0.25

# Words every test concept uses; sharing them says nothing about the idea.
_CONCEPT_BOILER = {_stem(w) for w in (
    "table", "column", "columns", "row", "rows", "split", "screen", "split-screen",
    "comparison", "compare", "compared", "comparing", "timer", "stopwatch",
    "final", "output", "result", "results", "quality", "taken", "spent",
    "saved", "saves", "process", "workflow", "step", "steps", "both", "creator",
    "creators", "solo", "short", "form", "short-form", "minute", "minutes",
    "second", "seconds", "record", "recording", "camera", "screen", "overlay",
    "showing", "shows", "clear", "verdict", "walk", "walks", "away", "viewer",
    "viewers", "get", "gets", "can", "now", "decide", "whether", "actually",
    "specific", "exact", "single", "simple", "watch", "work", "works",
    "hours", "time", "times", "highlighted", "highlight", "filled", "side",
    "version", "versions", "edit", "editing", "edited", "video", "videos",
    "clip", "clips", "footage", "project", "real", "manual", "manually",
    "test", "tests", "tested", "testing", "run", "runs", "onscreen",
)}
_LENS_CODE = re.compile(r"^[A-Z_]+$")


def _concept_parts(item) -> dict:
    """The comparable fields of a concept: a candidate, a stored idea or a
    bare title. ``angle`` is dropped when it is only a lens code."""
    if isinstance(item, str):
        return {"title": item, "evidence": set()}
    item = item or {}
    concept = item.get("concept") if isinstance(item.get("concept"), dict) else {}

    def get(name):
        return concept.get(name) or item.get(name) or ""

    angle = item.get("angle") or ""
    if _LENS_CODE.match(angle.strip()):
        angle = ""
    evidence = set()
    for ref in item.get("evidence_refs") or []:
        key = ref.get("url") or ref.get("source_url") or ref.get("title")
        if key:
            evidence.add(str(key).strip().lower())
    for url in item.get("sources") or []:
        if isinstance(url, str) and url.strip():
            evidence.add(url.strip().lower())
    return {
        "title": item.get("title") or "",
        "premise": " ".join(x for x in (get("premise"), angle,
                                        get("audience_problem")) if x),
        "demonstration": get("demonstration"),
        "promise": " ".join(x for x in (item.get("promise") or "",
                                        get("viewer_transformation")) if x),
        "payoff": " ".join(x for x in (get("visible_result"),
                                       item.get("payoff") or "") if x),
        "evidence": evidence,
    }


def _field_terms(text: str, common: set[str]) -> set[str]:
    return (_terms(text, frame=True) - common - _GENERIC_VERBS - _CONCEPT_BOILER)


def _subject_terms(parts: dict, common: set[str]) -> set[str]:
    """The concept's core nouns: title terms its premise or demonstration
    repeats. A bare title is its own subject."""
    title = _field_terms(parts.get("title", ""), common)
    body = _field_terms(" ".join([parts.get("premise", ""),
                                  parts.get("demonstration", "")]), common)
    return (title & body) if body else title


def _overlap(a: set[str], b: set[str]) -> float:
    """Blend of overlap coefficient and Jaccard: robust when one side is a
    one-line premise and the other a paragraph."""
    if not a or not b:
        return 0.0
    inter = len(a & b)
    return (inter / min(len(a), len(b)) + inter / len(a | b)) / 2


def concept_similarity(a, b, common: set[str] | None = None,
                       topic: str | None = None) -> dict:
    """How alike two concepts are at the level of the idea, with reasons.

    Compares premise, demonstration, viewer promise, payoff and title as
    normalised, stemmed term sets (the topic's own words, the "testing it on a
    real video" framing and boilerplate every test concept uses removed),
    weights them, and adds the overlap of the evidence both concepts rest on.
    A field missing on either side is left out and the weights renormalised;
    bare titles fall back to the title alone. A labelled heuristic.
    """
    common = set(common or set()) | _terms(topic or "")
    pa, pb = _concept_parts(a), _concept_parts(b)
    title_a = " ".join(pa["title"].lower().split())
    if title_a and title_a == " ".join(pb["title"].lower().split()):
        return {"similarity": 1.0, "fields": {"title": 1.0}, "shared_evidence": 0.0,
                "shared_terms": sorted(_field_terms(pa["title"], common)),
                "same_direction": True, "reasons": ["the same title"]}
    fields: dict[str, float] = {}
    shared: dict[str, list[str]] = {}
    weight_sum = 0.0
    total = 0.0
    subjects = [_subject_terms(p, common) for p in (pa, pb)]
    for name, weight in CONCEPT_FIELD_WEIGHTS.items():
        if name == "subject":
            ta, tb = subjects
        else:
            ta, tb = _field_terms(pa.get(name, ""), common), _field_terms(pb.get(name, ""), common)
        if len(ta) < 2 or len(tb) < 2:
            continue
        score = _overlap(ta, tb)
        fields[name] = round(score, 2)
        shared[name] = sorted(ta & tb)
        weight_sum += weight
        total += weight * score
    content = total / weight_sum if weight_sum else 0.0
    ev_a, ev_b = pa["evidence"], pb["evidence"]
    evidence = (len(ev_a & ev_b) / min(len(ev_a), len(ev_b))) if ev_a and ev_b else 0.0
    if ev_a and ev_b and weight_sum:
        similarity = (1 - EVIDENCE_WEIGHT) * content + EVIDENCE_WEIGHT * evidence
    else:
        similarity = content
    reasons = []
    for name in sorted(fields, key=lambda n: fields[n], reverse=True):
        if fields[name] >= 0.3 and shared[name]:
            reasons.append(f"{name} overlaps {fields[name]:.2f} on "
                           f"{', '.join(shared[name][:6])}")
    if evidence:
        reasons.append(f"rests on {len(ev_a & ev_b)} of the same evidence item(s)")
    only_title = set(fields) <= {"title"}
    same = similarity >= (NEAR_DUPLICATE_THRESHOLD if only_title else SAME_DIRECTION) or (
        fields.get("premise", 0) >= 0.5 and fields.get("demonstration", 0) >= 0.5)
    return {
        "similarity": round(similarity, 2),
        "fields": fields,
        "shared_evidence": round(evidence, 2),
        "shared_terms": sorted(set().union(*shared.values())) if shared else [],
        "same_direction": bool(same),
        "reasons": reasons or ["no field overlaps meaningfully"],
    }


def same_experience(a, b, common: set[str] | None = None,
                    topic: str | None = None) -> dict:
    """Whether two ideas from one edition are the *same viewer experience*.

    Sharing a subject is not enough. Two interests can legitimately reach the
    same topic; they are only duplicates when the creative mechanism and the
    payoff agree, or when the premise repeats together with what the viewer
    sees happen. This keeps a test and a comparison of one subject apart while
    catching "Why X Fails Without Y" against "Why X Breaks Without Y".

    Returns ``{"same_experience", "similarity", "fields", "mechanism",
    "reasons"}``; it never decides on a bare title.
    """
    from . import playbook

    sim = concept_similarity(a, b, common, topic)
    fields = sim["fields"]
    concept_a = _concept(a)
    concept_b = _concept(b)
    mech_a = playbook.mechanism_id(concept_a.get("mechanism") or a.get("mechanism"))
    mech_b = playbook.mechanism_id(concept_b.get("mechanism") or b.get("mechanism"))
    mechanism_same = bool(mech_a and mech_a == mech_b)
    premise = float(fields.get("premise") or 0)
    demo = float(fields.get("demonstration") or 0)
    payoff = float(fields.get("payoff") or 0)
    same = (
        (sim["same_direction"] and (mechanism_same or premise >= 0.5))
        or (premise >= 0.5 and (demo >= 0.5 or payoff >= 0.5))
    )
    reasons = list(sim["reasons"])
    if mechanism_same:
        reasons.append(f"both use the {mech_a} mechanism")
    return {
        "same_experience": bool(same),
        "similarity": sim["similarity"],
        "fields": fields,
        "mechanism": mech_a or mech_b,
        "reasons": reasons or ["the premise, mechanism and payoff all differ"],
    }


def is_new_direction(candidate: dict, prior_concepts: list, topic: str | None = None,
                     threshold: float | None = None) -> dict:
    """Whether a candidate is a genuinely new direction against earlier ideas
    (the channel's saved, accepted and rejected concepts, or a previous run's).

    Returns ``{"new_direction", "closest", "reasons"}``: ``closest`` lists up
    to three earlier concepts it resembles, most similar first, each with the
    per-field scores that moved it.
    """
    prior_concepts = [p for p in prior_concepts or [] if p]
    titles = [_concept_parts(p)["title"] for p in prior_concepts] + [candidate.get("title") or ""]
    common = topic_terms(titles, topic)
    own = " ".join((candidate.get("title") or "").lower().split())
    matches = []
    for item in prior_concepts:
        parts = _concept_parts(item)
        if not parts["title"] and not parts.get("premise"):
            continue
        result = concept_similarity(candidate, item, common)
        same = result["same_direction"] if threshold is None else (
            result["similarity"] >= threshold)
        entry = {"title": parts["title"], **result, "same_direction": same,
                 "identical_title": bool(own) and own == " ".join(parts["title"].lower().split())}
        if isinstance(item, dict) and item.get("status"):
            entry["status"] = item.get("status")
        matches.append(entry)
    matches.sort(key=lambda m: m["similarity"], reverse=True)
    repeats = [m for m in matches if m["same_direction"]]
    variants = [m["title"] for m in matches
                if not m["same_direction"] and m["similarity"] >= CLOSE_VARIANT]
    reasons = [f"repeats '{m['title']}' (similarity {m['similarity']}: "
               f"{'; '.join(m['reasons'][:2])})" for m in repeats[:3]]
    if not reasons:
        reasons = ["no earlier concept shares its premise and demonstration"
                   + (f" (closest: '{matches[0]['title']}', {matches[0]['similarity']})"
                      if matches else "")]
    return {"new_direction": not repeats, "closest": matches[:3], "reasons": reasons,
            "close_variants": variants[:3]}


# --- research again -----------------------------------------------------------
#
# Root cause of the repeated Cyber Monday premise (docs/creative-quality-review):
# "Research again" re-sent a byte-identical evidence block and lens brief, and
# steered only with prior TITLES. The model kept the only factual item (a
# Guardian deals roundup) as its anchor and reworded the title. The steer below
# carries what to avoid at the level of the idea, what has not been used, and
# questions that point somewhere else.

# Questions, not tests: the old templates asked for a measurement or a
# side-by-side on every lens, so "Research again" pushed the model back into
# the same experiment shape (Creative Playbook P20).
_QUESTION_TEMPLATES = {
    "AUDIENCE_QUESTION": "What is the real answer to what {id} asks ('{text}'), and "
                         "what does the viewer see once it is solved?",
    "NEW_CAPABILITY": "What does {id} ('{text}') make possible that was not before, "
                      "shown once start to finish?",
    "OUTDATED_TUTORIAL": "Which step of the usual workflow stops working because of "
                         "{id} ('{text}'), and what replaces it?",
    "CONTRADICTORY_ADVICE": "Why do people believe the advice in {id} ('{text}'), and "
                            "where does it stop being true?",
    "MISSING_DEMONSTRATION": "What does {id} ('{text}') leave out that a viewer "
                             "would need to see done, start to finish?",
}


def _evidence_key(item: dict) -> set[str]:
    keys = set()
    for name in ("url", "source_url", "title"):
        value = item.get(name)
        if isinstance(value, str) and value.strip():
            keys.add(value.strip().lower())
    return keys


def off_topic_evidence(evidence: list[dict], topic: str | None) -> list[dict]:
    """Factual items that cannot anchor a concept on this topic: a shopping
    roundup that shares no word with the topic, or an item that shares no
    distinctive word with the topic nor with any other evidence item."""
    topic_words = _terms(topic or "")
    if not topic_words:
        return []
    out = []
    for item in evidence or []:
        if _authority(item) in ("video", "social"):
            continue
        terms = _terms(_ref_text(item))
        if terms & topic_words:
            continue
        others = set().union(*(_terms(_ref_text(o)) for o in evidence if o is not item)) \
            if len(evidence) > 1 else set()
        if _RETAIL.search(_ref_text(item)) or not ((terms - _GENERIC_VERBS) & others):
            out.append({"id": item.get("id"), "title": (_ref_text(item))[:90],
                        "reason": "shares no word with the topic"
                                  + (" and is a shopping roundup"
                                     if _RETAIL.search(_ref_text(item)) else "")})
    return out


def research_again_steer(prior_concepts: list, rejected: list | None,
                         evidence: list[dict], topic: str | None = None,
                         max_avoid: int = 8) -> dict:
    """Steer for "Research again": a different direction, not a rewording.

    ``prior_concepts`` are the channel's earlier ideas (dicts with title and,
    ideally, concept, promise, sources/evidence_refs; bare titles work too).
    ``rejected`` are rejected concepts (dicts with title and gates /
    creative_defects / reason). ``evidence`` is the labelled list the ideation
    prompt shows (id, authority, title, url, summary, published_at).

    Returns:
      avoid                 earlier premises and demonstrations not to reuse
      unused_evidence_ids   evidence ids no earlier concept cited
      unexplored_lenses     lenses of evidence no earlier concept was built on,
                            lenses never used before first, with evidence ids
      off_topic_evidence    factual items that must not anchor a concept
      questions             2-3 new questions to investigate
      prompt                the same, as text for the ideation prompt
    Deterministic; nothing here calls a model or invents a source.
    """
    prior_concepts = [p for p in prior_concepts or [] if p]
    rejected = [r for r in rejected or [] if r]
    evidence = [e for e in evidence or [] if isinstance(e, dict)]

    avoid = []
    for source, items in (("earlier idea", prior_concepts), ("rejected", rejected)):
        for item in items:
            parts = _concept_parts(item)
            if not parts["title"]:
                continue
            why = source
            if isinstance(item, dict):
                codes = [*(item.get("gates") or []), *(item.get("creative_defects") or [])]
                reason = item.get("reason") or item.get("rejection_reason")
                if codes or reason:
                    why = f"{source}: {reason or ', '.join(str(c) for c in codes[:3])}"
            avoid.append({"title": parts["title"][:140],
                          "premise": (parts.get("premise") or "")[:200],
                          "demonstration": (parts.get("demonstration") or "")[:200],
                          "why": why})
    avoid = avoid[:max_avoid]

    # Evidence an earlier idea was BUILT on. A rejected concept's evidence is
    # still open: the idea failed, not necessarily the source.
    used_keys: set[str] = set()
    for item in prior_concepts:
        if isinstance(item, dict):
            used_keys |= _concept_parts(item)["evidence"]
    used, unused = [], []
    for item in evidence:
        (used if _evidence_key(item) & used_keys else unused).append(item)
    off_topic = off_topic_evidence(evidence, topic)
    off_ids = {o["id"] for o in off_topic}

    # Lenses earlier concepts already stood on, and lenses still open.
    used_lenses = set()
    for item in prior_concepts + rejected:
        if isinstance(item, dict):
            angle = (item.get("angle") or "").strip()
            if angle in LENSES:
                used_lenses.add(angle)
            quality = (item.get("qualification") or {}).get("opportunity_lens")
            if quality in LENSES:
                used_lenses.add(quality)
    for item in used:
        used_lenses.update(evidence_lens(item))
    open_lenses: dict[str, list[str]] = {}
    for item in unused:
        if item.get("id") in off_ids:
            continue
        # Unused evidence opens its lenses; an unused video at least shows
        # something a viewer could see done that no earlier idea did.
        tags = evidence_lens(item) or (
            ["MISSING_DEMONSTRATION"] if _authority(item) == "video" else [])
        for tag in tags:
            open_lenses.setdefault(tag, []).append(item.get("id"))
    unexplored = [{"lens": lens, "meaning": LENS_MEANING[lens],
                   "evidence_ids": [i for i in ids if i][:4],
                   "used_before": lens in used_lenses}
                  for lens, ids in sorted(open_lenses.items(),
                                          key=lambda kv: (kv[0] in used_lenses,
                                                          LENSES.index(kv[0])))]

    # The subjects earlier concepts keep returning to: the direction to leave.
    counts: dict[str, int] = {}
    topic_words = _terms(topic or "")
    for item in prior_concepts:
        for term in _subject_terms(_concept_parts(item), topic_words):
            counts[term] = counts.get(term, 0) + 1
    worn = [t for t, n in sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))
            if n >= 2][:5]

    by_id = {e.get("id"): e for e in evidence}
    questions: list[str] = []
    asked: set = set()
    for entry in unexplored:
        template = _QUESTION_TEMPLATES.get(entry["lens"])
        for eid in entry["evidence_ids"] if template else []:
            item = by_id.get(eid)
            if not item or eid in asked or len(questions) >= 2 \
                    or not _ref_text(item).strip():
                continue
            asked.add(eid)
            questions.append(template.format(id=eid, text=_ref_text(item)[:70].strip()))
    if worn and len(questions) < 3:
        questions.append("Which question about " + (topic or "this subject")
                         + " can be answered on camera without "
                         + ", ".join(worn[:3]) + " (what every earlier idea used)?")
    if len(questions) < 2:
        for item in unused:
            if item.get("id") in off_ids or not _ref_text(item).strip():
                continue
            questions.append(f"What question does {item.get('id')} "
                             f"('{_ref_text(item)[:70].strip()}') raise that no "
                             "earlier idea answered?")
            if len(questions) >= 2:
                break

    # Concept-level direction: the archetypes earlier ideas used, and the
    # ones still open, each paired with evidence no earlier idea used. A
    # candidate written to an unused archetype cannot be a rewording of an
    # earlier one (the c4c72f1c run resubmitted four earlier titles verbatim
    # when the steer listed only titles).
    from . import playbook as _playbook

    archetypes_used: dict[str, int] = {}
    for item in prior_concepts + rejected:
        if isinstance(item, (dict, str)):
            code = _playbook.archetype_of(item if isinstance(item, dict) else {"title": item})
            if code:
                archetypes_used[code] = archetypes_used.get(code, 0) + 1
    # Only evidence with text can seed a direction (a bare video link cannot).
    open_ids = [e.get("id") for e in unused if e.get("id") and e.get("id") not in off_ids
                and _ref_text(e).strip()]
    fresh = [c for c in _playbook.ARCHETYPE_CODES if c not in archetypes_used]
    # Quick, craft-shaped archetypes first: a new direction should also be
    # one the creator can make this week.
    fresh.sort(key=lambda c: (_playbook.EFFORTS.index(_playbook.ARCHETYPES[c]["effort"]),
                              _playbook.ARCHETYPE_CODES.index(c)))
    directions = [{"archetype": code, "brief": _playbook.ARCHETYPES[code]["brief"],
                   "evidence_ids": open_ids[i:i + 1] or open_ids[:1]}
                  for i, code in enumerate(fresh[:4])]

    steer = {
        "archetypes_used": archetypes_used,
        "directions": directions,
        "avoid": avoid,
        "used_evidence_ids": [e.get("id") for e in used if e.get("id")],
        "unused_evidence_ids": [e.get("id") for e in unused
                                if e.get("id") and e.get("id") not in off_ids],
        "unexplored_lenses": unexplored,
        "off_topic_evidence": off_topic,
        "worn_terms": worn,
        "lenses_used": sorted(used_lenses),
        "questions": questions[:3],
    }
    steer["prompt"] = research_again_prompt(steer)
    return steer


def failure_recovery_prompt(topic_name: str) -> str:
    """Stronger steer when ideation and rescue still have nothing to keep.

    One refined, filmable question and one adjacent direction. It does not
    invent a source, a measurement or a result, and it does not start another
    research pipeline. Deterministic.
    """
    name = " ".join((topic_name or "").split())[:140] or "this subject"
    return (
        "Recovery: previous passes left nothing filmable, and soft rescue "
        "cannot keep them. Refine the question once and take an adjacent "
        "direction. Do not repeat a rejected title.\n"
        f"Reframe “{name}” as one question a stranger would click, answerable "
        "in a single sitting: name one tool, feature, file, misconception or "
        "everyday problem, and the visible test on camera. "
        "Adjacent means a different viewer problem from every rejected title, "
        "still cited from the evidence ids above. "
        "Never invent a source, a number or a result. "
        "If the evidence cannot support that question, return fewer candidates."
    )


def research_again_prompt(steer: dict) -> str:
    """The research-again steer as ideation prompt text. '' when empty."""
    if not steer:
        return ""
    parts = ["Research again: propose a DIFFERENT video, not a rewording. A new "
             "title on the same premise, demonstration or evidence is a repeat."]
    if steer.get("avoid"):
        # One line each: the title and the start of its premise. The full
        # premise + demonstration list cost ~3,700 characters on a real
        # 16-idea channel (2026-12-03) and the model copied titles anyway;
        # the archetype directions below are what moves it elsewhere.
        parts.append("Do not reuse these premises:\n" + "\n".join(
            f"- {a['title'][:90]}"
            + (f" | {a['premise'][:80]}" if a.get("premise") else "")
            for a in steer["avoid"]))
    if steer.get("worn_terms"):
        parts.append("Every earlier idea leaned on: " + ", ".join(steer["worn_terms"])
                     + ". Build on something else.")
    if steer.get("off_topic_evidence"):
        parts.append("Do not anchor a concept on: " + "; ".join(
            f"{o['id']} ({o['reason']})" for o in steer["off_topic_evidence"]))
    if steer.get("unused_evidence_ids"):
        parts.append("Evidence no earlier idea used: "
                     + ", ".join(steer["unused_evidence_ids"][:8]))
    if steer.get("unexplored_lenses"):
        parts.append("Lenses not yet explored: " + "; ".join(
            f"{u['lens']} ({', '.join(u['evidence_ids']) or 'no item'})"
            for u in steer["unexplored_lenses"]))
    if steer.get("questions"):
        parts.append("Questions to investigate:\n" + "\n".join(
            f"{i}. {q}" for i, q in enumerate(steer["questions"], 1)))
    if steer.get("directions"):
        used = ", ".join(sorted(steer.get("archetypes_used") or {})) or "none"
        parts.append(f"Archetypes earlier ideas used: {used}. Write each candidate "
                     "to a DIFFERENT one of these unused archetypes:\n" + "\n".join(
                         f"- {d['archetype']} ({d['brief']})"
                         + (f", e.g. from {', '.join(d['evidence_ids'])}"
                            if d.get("evidence_ids") else "")
                         for d in steer["directions"]))
    return "\n\n" + "\n".join(parts) + "\n"


# --- triage: accept, fixable or reject ------------------------------------------
#
# Calibration (docs/creative-quality-review-2026-12-03.md) found that most
# refused concepts were not bad ideas: 26 of 79 had a sound, filmable test
# under a title that claimed it had already been run. Those get exact rewrite
# instructions instead of a bare code; the rest are refused.

# Defects that are about wording, not the idea: a retry can repair them
# without changing the concept.
WORDING_DEFECTS = ("UNVERIFIED_OUTCOME_CLAIM", "INVENTED_EXPERIENCE",
                   # Playbook: a spoiled hook or a news-headline title is
                   # packaging; the idea under it may be sound. "I try X" is
                   # the same kind of packaging when a real hook sits under it.
                   "SPOILED_HOOK", "NEWS_AS_TITLE", "PREDICTABLE_TRY")
# Gates (qualification / intelligence) a rewrite or a citation can fix.
FIXABLE_GATES = ("video_only_evidence", "unsupported_urgency",
                 "missing_audience", "missing_audience_value", "too_short")

_IRREGULAR_GERUND = {
    "ran": "running", "threw": "throwing", "fed": "feeding", "built": "building",
    "rebuilt": "rebuilding", "broke": "breaking", "took": "taking", "made": "making",
    "gave": "giving", "got": "getting", "did": "doing", "saw": "seeing",
    "found": "finding", "put": "putting", "cut": "cutting", "hit": "hitting",
    "shot": "shooting", "wrote": "writing", "rewrote": "rewriting",
    "caught": "catching", "drove": "driving", "read": "reading", "sent": "sending",
    "spent": "spending", "set": "setting", "began": "beginning", "kept": "keeping",
    "left": "leaving", "brought": "bringing", "bought": "buying", "sat": "sitting",
}


def _gerund(word: str) -> str | None:
    """'rebuilt' -> 'rebuilding', 'mapped' -> 'mapping', 'tried' -> 'trying'."""
    low = word.lower()
    if low in _IRREGULAR_GERUND:
        out = _IRREGULAR_GERUND[low]
    elif low.endswith("ied") and len(low) > 4:
        out = low[:-3] + "ying"
    elif low.endswith("ed") and not low.endswith("eed") and len(low) > 3:
        out = low[:-2] + "ing"
    else:
        return None
    return out[0].upper() + out[1:] if word[:1].isupper() else out


def _gerund_word(word: str) -> str | None:
    """'Color-Graded' -> 'Color-Grading': the last hyphen part is the verb."""
    head, _sep, verb = word.rpartition("-")
    gerund = _gerund(verb)
    if not gerund:
        return None
    return f"{head}-{gerund}" if head else gerund


def proposal_title(candidate: dict, records: list[dict] | None = None) -> str | None:
    """A suggested rewrite of a title that reports an unrun experiment as done.

    "I rebuilt 3 MotionVFX transitions … and timed each one" becomes
    "Rebuilding 3 MotionVFX transitions … and timing each one"; a clause that
    states the invented result ("and It Crashed at Clip 143") is dropped; a
    misread version is replaced with the one the evidence spells. A hint for
    the retry, never applied silently. None when nothing useful would change.
    """
    title = (candidate.get("title") or "").strip()
    if not title or _status(candidate) in OUTCOME_SUPPORTED:
        return None
    sourced = _evidence_numbers(candidate, records)
    outcomes = []
    for pattern in (_ASSERTS_OUTCOME, _OUTCOME_EXT):
        for match in pattern.finditer(title):
            phrase = match.group(0)
            numbers = {n.replace(",", "") for n in _DIGITS.findall(phrase)}
            if re.match(r"(?:i|we)\b", phrase, re.I) or (numbers and numbers <= sourced):
                continue
            outcomes.append(phrase.lower())
    # Split on clause boundaries; a colon only when followed by a space, so a
    # timestamp ("0:07") stays whole.
    pieces = re.split(r"(\s*;\s*|:\s+|\s+[—–]\s+|\s+-\s+|,?\s+and\s+)", title)
    out = pieces[0]
    for i in range(1, len(pieces), 2):
        sep, clause = pieces[i], pieces[i + 1] if i + 1 < len(pieces) else ""
        low = clause.strip().lower()
        if low and any(o in low or low in o for o in outcomes):
            continue  # the clause that states the invented result
        out += sep + clause
    head = re.search(r"\b(?:I|We)\s+(?:just\s+|finally\s+|actually\s+)?([A-Za-z][\w-]*)", out)
    if head and _gerund_word(head.group(1)):
        tail = re.sub(r"\band\s+([A-Za-z][\w-]*)\b",
                      lambda m: "and " + (_gerund_word(m.group(1)) or m.group(1)),
                      out[head.end():])
        out = out[:head.start()] + _gerund_word(head.group(1)) + tail
    for version in unsupported_versions({**candidate, "title": out}, records):
        right = evidenced_version(version, candidate, records)
        if right:
            out = out.replace(version, right)
    out = re.sub(r"\s{2,}", " ", out).strip(" ,;:—–-")
    if out and out[0].islower():
        out = out[0].upper() + out[1:]
    if not out or out == title or len(out.split()) < 4 or len(out) < 0.5 * len(title):
        return None
    return out


def _fix_for(finding: dict, candidate: dict, records: list[dict] | None) -> str:
    code, field, reason = finding["code"], finding.get("field") or "title", finding["reason"]
    phrase = re.search(r"'([^']+)'", reason)
    quoted = f"'{phrase.group(1)}'" if phrase else ""
    if code == "UNVERIFIED_OUTCOME_CLAIM":
        return (f"{field}: {quoted} states a result nobody has produced; remove it "
                "or turn it into the question the video answers")
    if code == "INVENTED_EXPERIENCE":
        return (f"{field}: {quoted} reports something the creator has not done; "
                "describe what the video WILL do (keep experiment_status "
                "PROPOSED_EXPERIMENT)")
    if code == "EVIDENCE_MISMATCH" and reason.startswith("version"):
        bad = re.findall(r"\d+(?:\.\d+)+", reason.split(" is not")[0])
        hints = [f"{v} -> {evidenced_version(v, candidate, records)}" for v in bad
                 if evidenced_version(v, candidate, records)]
        return ("title: use the version the evidence spells"
                + (f" ({', '.join(hints)})" if hints else "; never invent one"))
    advice = DEFECT_ADVICE.get(code)
    return f"{field}: {reason}" + (f" — {advice}" if advice else "")


_GATE_FIX = {
    "video_only_evidence": "sources: cite an official, authoritative or news item "
                           "for the factual claim; a video only shows the gap",
    "unsupported_urgency": "why_now: drop 'recently'/'this week' or cite an item "
                           "from the last 7 days",
    "missing_audience": "audience: name the exact viewer",
    "missing_audience_value": "promise: state what the viewer walks away with",
    "too_short": "hook: write a hook of at least one full sentence",
    "simulation_as_proof": "experiment_class: this is an illustrative simulation; "
                           "either relabel it or run the real tool and record its "
                           "real result. A simulation must never claim proof of "
                           "real software behaviour",
}


def is_fixable_finding(finding: dict) -> bool:
    """True for a defect in the wording, not the idea: an invented result or
    experience, a misread version, or a payoff measured in audience metrics
    when the recording could measure something instead."""
    code, reason = finding.get("code"), finding.get("reason") or ""
    return bool(
        code in WORDING_DEFECTS
        or (code == "EVIDENCE_MISMATCH" and reason.startswith("version"))
        or (code == "IMPLAUSIBLE_PRODUCTION"
            and reason.startswith("the payoff is an audience metric")))


# A check the viewer watches beyond the timed/side-by-side tests: each item run
# against one input, a pass/fail verdict per item, a two-column mapping.
_CHECK_TEST = re.compile(
    r"\b(?:one by one|each (?:one|item|entry|setting|tool|change|task|node|format|"
    r"patch)\b|every (?:entry|item|change|node|patch)\b|pass(?:/| or |, )fail|"
    r"reproduc\w*|(?:a|one) single (?:[\w-]+ ){0,2}(?:profile|input|file|"
    r"timeline|clip|prompt|plate|comp)\b|\b(?:left|right) column\b.{0,80}"
    r"\b(?:left|right)\b)",
    re.I,
)


def concept_is_sound(candidate: dict, records: list[dict] | None = None) -> bool:
    """The idea under the packaging: a demonstration the viewer watches happen
    and at least one opportunity lens."""
    # An audience metric ("compare view counts") is not a test on camera; a
    # fix, reveal, reference or transformation is a payoff without a test
    # (Creative Playbook).
    device = payoff_device(candidate)
    if not device:
        return False
    if opportunity_lenses(candidate, records):
        return True
    # A craft fix, transformation or reference needs no lens when a cited item
    # shows the same problem exists ("Why your colors look muddy" for a
    # one-node muddy-colour fix, run 845b7f4d).
    if device in ("fix", "transformation", "resource"):
        own = _terms(candidate.get("title") or "", frame=True) - _GENERIC_VERBS
        return any(len(own & _terms(_ref_text(r))) >= 1 for r in _cited(candidate, records))
    return False


def triage(candidate: dict, records: list[dict] | None = None,
           gates: list[str] | None = None) -> dict:
    """ACCEPT, FIXABLE or REJECT, with the exact fixes for a fixable concept.

    FIXABLE means the idea underneath is sound — the demonstration is a real
    test the viewer watches (timed, counted, run twice, side by side) and it
    stands on at least one opportunity lens — and every defect is wording a
    retry can repair: an invented result or experience in the packaging, a
    misread version, or a sourcing gate. Anything that is wrong with the idea
    itself (generic format, copy, mismatch, not filmable) is REJECT.
    """
    findings = explain_defects(candidate, records)
    gates = [g for g in gates or [] if g]
    codes = list(dict.fromkeys(f["code"] for f in findings))
    if not findings and not gates:
        return {"verdict": "ACCEPT", "codes": [], "gates": [], "fixes": [],
                "suggested_title": None}
    sound = concept_is_sound(candidate, records)
    wording = all(f.get("fixable") for f in findings)
    fixable_gates = all(g in FIXABLE_GATES for g in gates)
    verdict = "FIXABLE" if sound and wording and fixable_gates else "REJECT"
    fixes = []
    if verdict == "FIXABLE":
        fixes = list(dict.fromkeys(
            [_fix_for(f, candidate, records) for f in findings]
            + [_GATE_FIX.get(g, g) for g in gates]))
    else:
        core = [f for f in findings if not f.get("fixable")]
        if not sound and not core:
            fixes.append("demonstration: nothing the viewer watches happen (a problem "
                         "made to go away, a reveal, a reference built, a before and "
                         "after, or a test) or no opportunity lens in the evidence; "
                         "this needs a new concept, not a rewrite")
        fixes += [_fix_for(f, candidate, records) for f in core[:3]]
    return {
        "verdict": verdict,
        "codes": codes,
        "gates": gates,
        "fixes": fixes,
        "suggested_title": proposal_title(candidate, records) if verdict == "FIXABLE" else None,
    }


def retry_advice(candidate: dict, records: list[dict] | None = None,
                 gates: list[str] | None = None) -> list[str]:
    """The retry instructions for one rejected candidate, most specific first.

    For a FIXABLE concept: what to rewrite, field by field, and a suggested
    proposal-form title. For a REJECT: why the idea itself fails."""
    result = triage(candidate, records, gates)
    advice = list(result["fixes"])
    if result["suggested_title"]:
        advice.insert(0, f"keep the concept; retitle as a proposal, e.g. "
                         f"'{result['suggested_title']}'")
    return advice


# --- premise tournament ---------------------------------------------------------

_AUTHORITY_POINTS = {"official": 3, "authoritative": 2, "news": 2, "video": 1, "social": 1}


def evidence_score(candidate: dict, records: list[dict] | None = None,
                   findings: list[dict] | None = None) -> dict:
    """0-4 for how well a premise rests on the evidence it cites.

    Official and authoritative sources outrank a video-only cite. A second
    source adds a point when the best cite is news or stronger. A mismatch
    with the cited evidence scores 0. A ranking signal, not a gate.
    """
    cited = _cited(candidate, records)
    ids = sorted({r.get("id") for r in cited if r.get("id")})
    if findings and any(f.get("code") == "EVIDENCE_MISMATCH" for f in findings):
        return {
            "score": 0,
            "reasons": ["the concept does not match the evidence it cites"],
            "evidence_ids": ids,
        }
    if not cited:
        return {"score": 0, "reasons": ["cites no evidence"], "evidence_ids": []}
    auths = [_authority(r) or "video" for r in cited]
    best = max(_AUTHORITY_POINTS.get(a, 0) for a in auths)
    best_name = next(a for a in auths if _AUTHORITY_POINTS.get(a, 0) == best)
    value = best
    reasons = [f"strongest cited source is {best_name}"]
    if len(cited) >= 2 and best >= 2:
        value += 1
        reasons.append(f"cites {len(cited)} sources")
    return {
        "score": max(0, min(4, value)),
        "reasons": reasons,
        "evidence_ids": ids,
    }


def rank_premises(candidates: list[dict], evidence: list[dict] | None = None,
                  prior: list | None = None, topic: str | None = None,
                  creator: dict | None = None) -> list[dict]:
    """Rank concise premises so the pipeline writes the strongest first.

    Each candidate is scored 0-4 on audience relevance, curiosity, originality,
    feasibility and evidence (``quality_scores`` plus ``evidence_score``;
    originality also counts concept-level repeats of ``prior`` and of a
    stronger candidate in the same set). Payoff is included in the total.
    Order is the tournament total within a verdict tier: a REJECT sinks below
    every viable premise, and a FIXABLE one ranks after every ACCEPT. Returns
    one entry per candidate, best first. Deterministic.
    """
    records = list(evidence or [])
    prior = list(prior or [])
    entries = []
    for index, candidate in enumerate(candidates or []):
        findings = explain_defects(candidate, records)
        lenses = opportunity_lenses(candidate, records)
        scores = quality_scores(candidate, records, creator, None, lenses, findings)
        direction = is_new_direction(candidate, prior, topic) if prior else {
            "new_direction": True, "closest": [], "reasons": []}
        original = scores["originality"]
        orig_value, orig_reasons = original["score"], list(original["reasons"])
        if not direction["new_direction"]:
            orig_value -= 3 if direction["closest"][0]["similarity"] >= 0.6 else 2
            orig_reasons.append(direction["reasons"][0])
        verdict = triage(candidate, records)["verdict"]
        # Channel relevance gates before development: a premise outside the
        # persona's declared interests sinks below every on-channel one.
        from . import qualification as _qualification

        channel = _qualification.channel_fit(candidate, creator)
        if channel["gates"]:
            verdict = "REJECT"
        picked = {
            "audience_relevance": scores["audience_relevance"],
            "curiosity": scores["curiosity"],
            "originality": {"score": max(0, min(4, orig_value)), "reasons": orig_reasons,
                            "evidence_ids": original["evidence_ids"]},
            "feasibility": scores["feasibility"],
            "evidence": evidence_score(candidate, records, findings),
            "payoff": scores["payoff"],
            "reach_potential": scores["reach_potential"],
        }
        total = sum(s["score"] for s in picked.values())
        entries.append({
            "index": index,
            "title": candidate.get("title"),
            "premise": (_concept(candidate).get("premise") or "")[:240],
            "score": total,
            "scores": picked,
            "verdict": verdict,
            "channel_fit": channel,
            "primary_lens": lenses[0]["lens"] if lenses else None,
            "duplicate_of": None,
        })
    tier = {"ACCEPT": 0, "FIXABLE": 1, "REJECT": 2}

    def _rank_key(entry: dict) -> tuple:
        # Evidence quality breaks ties so an official cite outranks a
        # video-only restatement with the same curiosity/feasibility pack.
        return (tier[entry["verdict"]], -entry["score"],
                -entry["scores"]["evidence"]["score"], entry["index"])

    entries.sort(key=_rank_key)
    # A weaker rewording of a stronger premise in the same set drops below
    # every distinct premise.
    kept: list[dict] = []
    for entry in entries:
        candidate = candidates[entry["index"]]
        for better in kept:
            sim = concept_similarity(candidate, candidates[better["index"]], topic=topic)
            if sim["same_direction"]:
                entry["duplicate_of"] = better["index"]
                entry["scores"]["originality"]["reasons"].append(
                    f"repeats the stronger premise '{better['title']}' "
                    f"(similarity {sim['similarity']})")
                break
        kept.append(entry)
    entries.sort(key=lambda e: (tier[e["verdict"]], e["duplicate_of"] is not None,
                                -e["score"], -e["scores"]["evidence"]["score"],
                                e["index"]))
    for rank, entry in enumerate(entries, 1):
        entry["rank"] = rank
    return entries


# --- completeness of a finished idea ----------------------------------------------

_COMPLETE_ITEMS = ("narration", "evidence_links", "visual_directions",
                   "recording_plan", "thumbnail_concepts", "production_materials",
                   "honest_outcome")


def completeness(idea: dict) -> dict:
    """Whether a finished idea may be shown as complete, and what is missing.

    Checks, in order: full narration (enough beats, every beat narrated, the
    word floor, a hook); evidence links (sources, and every factual claim
    citing one); a visual direction for every beat; a recording plan
    (preparation steps and, for a demonstration, what must be shown); a
    thumbnail concept; production materials (shot list, b-roll, alternative
    titles) that are not still pending; and an honest outcome (a proposed
    experiment whose title or narration states its result is not complete).
    Returns ``{"complete", "missing": [{item, reason}], "checks"}``.
    """
    from . import claims as _claims
    from . import scripts as _scripts

    idea = idea or {}
    script = idea.get("script") if isinstance(idea.get("script"), dict) else {}
    beats = [b for b in script.get("narrative") or [] if isinstance(b, dict)]
    missing: list[dict] = []

    def miss(item, reason):
        missing.append({"item": item, "reason": reason})

    min_beat_words = getattr(_scripts, "MIN_BEAT_WORDS", 25)
    pending = set(script.get("package_pending") or []) | set(script.get("package_missing") or [])

    # Narration.
    if not beats:
        miss("narration", "no script narration")
    else:
        if len(beats) < _scripts.min_beats(script):
            miss("narration", f"only {len(beats)} beat(s); a script needs "
                              f"{_scripts.min_beats(script)}")
        thin = [b.get("beat") or str(i + 1) for i, b in enumerate(beats)
                if len(str(b.get("narration") or "").split()) < min_beat_words]
        if thin:
            miss("narration", f"beat(s) without full narration: {', '.join(map(str, thin[:4]))}")
        words = _scripts.word_count(script)
        floor = _scripts.narration_floor(script)
        if words < floor:
            miss("narration", f"{words} spoken words; a "
                              f"{int(_scripts.declared_seconds(script))} second script needs "
                              f"at least {floor}")
        ceiling = _scripts.narration_ceiling(script)
        if words > ceiling:
            miss("narration", f"{words} spoken words; a "
                               f"{int(_scripts.declared_seconds(script))} second script carries "
                               f"about {floor} to {ceiling} — this is padding")
        if not str(script.get("hook") or idea.get("hook") or "").strip():
            miss("narration", "no hook")

    # Evidence links.
    sources = [s for s in idea.get("sources") or [] if s]
    claim_list = [c for c in idea.get("claims") or [] if isinstance(c, dict)]
    if not sources:
        miss("evidence_links", "the idea cites no source")
    unlinked = [c for c in claim_list if not (c.get("source_ids") or [])
                and c.get("status") not in ("CREATOR_SUPPLIED", "CREATOR_VERIFIED")]
    if unlinked:
        miss("evidence_links", f"{len(unlinked)} claim(s) cite no evidence "
                               f"(first: '{str(unlinked[0].get('text') or '')[:80]}')")
    try:
        from .ideas import blocking_claims
        blocking = blocking_claims(idea)
    except Exception:  # noqa: BLE001 - the approval gate stays the authority
        blocking = [c for c in claim_list if c.get("status") in ("UNSUPPORTED", "DISPUTED")]
    if blocking:
        miss("evidence_links", f"{len(blocking)} claim(s) the evidence does not "
                               "support and the creator has not resolved "
                               f"(first: '{str(blocking[0].get('text') or '')[:80]}')")

    # Visual directions.
    if beats:
        blind = [b.get("beat") or str(i + 1) for i, b in enumerate(beats)
                 if len(str(b.get("visual") or "").strip()) < 5]
        if blind:
            miss("visual_directions", f"beat(s) with no visual direction: "
                                      f"{', '.join(map(str, blind[:4]))}")

    # Recording plan.
    prep = [p for p in script.get("recording_prep") or [] if str(p).strip()]
    if len(prep) < 2 or "recording_prep" in pending:
        miss("recording_plan", "no recording preparation steps")
    concept = idea.get("concept") if isinstance(idea.get("concept"), dict) else {}
    if _filled(concept.get("demonstration"), 15) and (
            not [d for d in script.get("demo_requirements") or [] if str(d).strip()]
            or "demo_requirements" in pending):
        miss("recording_plan", "the demonstration has no on-screen requirements")

    # Thumbnail.
    thumb = str(script.get("thumbnail_concept") or idea.get("thumbnail_concept") or "")
    if len(thumb.strip()) < 10 or "thumbnail_concept" in pending:
        miss("thumbnail_concepts", "no thumbnail concept"
             + (" (still pending)" if "thumbnail_concept" in pending else ""))

    # Production materials.
    if not [s for s in script.get("shot_list") or [] if str(s).strip()]:
        miss("production_materials", "no shot list")
    if not [s for s in script.get("broll_requirements") or [] if str(s).strip()] \
            or "broll_requirements" in pending:
        miss("production_materials", "no b-roll requirements")
    alts = [t for t in script.get("alternative_titles") or idea.get("alternative_titles") or []
            if str(t).strip()]
    if len(alts) < 2 or "alternative_titles" in pending:
        miss("production_materials", "fewer than two alternative titles")
    still = sorted(pending - {"recording_prep", "demo_requirements", "thumbnail_concept",
                              "broll_requirements", "alternative_titles"})
    if still:
        miss("production_materials", f"still pending: {', '.join(still)}")
    if script.get("package_error"):
        miss("production_materials", f"package failed: {str(script['package_error'])[:120]}")

    # Honest outcome: never show an invented result as a finished video.
    if outcome_pending(idea):
        phrase = outcome_assertions(idea)[0]
        miss("honest_outcome", f"{phrase[0]} states a result nobody has produced: "
                               f"'{phrase[1]}'")
    narration = " ".join(str(b.get("narration") or "") for b in beats)
    if narration and _status(idea) not in OUTCOME_SUPPORTED:
        # A phrase a supported claim or the cited evidence itself states is
        # sourced, not invented.
        covered = [str(c.get("text") or "") for c in claim_list
                   if c.get("status") in ("SUPPORTED", "PARTIALLY_SUPPORTED")]
        covered += [_ref_text(r) for r in idea.get("evidence_refs") or []
                    if isinstance(r, dict)]
        invented = _claims.detect_fabricated_outcomes(narration, covered)
        if invented:
            miss("honest_outcome", f"the narration states a result or experience "
                                   f"nobody produced: '{invented[0]['text'][:100]}'"
                                   + (f" (+{len(invented) - 1} more)" if len(invented) > 1 else ""))

    checks = {item: not any(m["item"] == item for m in missing) for item in _COMPLETE_ITEMS}
    return {"complete": not missing, "missing": missing, "checks": checks}
