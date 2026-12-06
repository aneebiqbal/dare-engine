"""The Creative Playbook, machine-usable (docs/creative-playbook.md is the prose).

What the ideation prompts, the deterministic gates and Today's Opportunities
read. Every principle carries one label and, where there is one, its source:

* PLATFORM_GUIDANCE  - an official YouTube / Google page (URL).
* CREATOR_REPORTED   - a creator describing their own method (URL).
* OBSERVED           - a pattern visible across many public videos; no single
                       source, nothing counted.
* HYPOTHESIS         - an editorial hypothesis: reasonable, unproven.

Nothing here is a CTR, retention, revenue or analytics figure, and nothing is
a copied title, script, thumbnail or identity. Principles are paraphrased.
Pure data and pure functions: no database, no model.
"""
from __future__ import annotations

import re

PLAYBOOK_VERSION = "creative-playbook-1"   # bump with docs/creative-playbook.md
LABELS = ("PLATFORM_GUIDANCE", "CREATOR_REPORTED", "OBSERVED", "HYPOTHESIS")

SOURCES = {
    "yt-title-thumb": ("PLATFORM_GUIDANCE", "YouTube Help: Thumbnail & title tips",
                       "https://support.google.com/youtube/answer/12340300"),
    "yt-key-moments": ("PLATFORM_GUIDANCE", "YouTube Help: Measure key moments for audience retention",
                       "https://support.google.com/youtube/answer/9314415"),
    "yt-ab-test": ("PLATFORM_GUIDANCE", "YouTube Help: A/B test titles & thumbnails",
                   "https://support.google.com/youtube/answer/16391400"),
    "yt-inspiration": ("PLATFORM_GUIDANCE", "YouTube Help: Explore Inspiration tab",
                       "https://support.google.com/youtube/answer/15575509"),
    "yt-recs-blog": ("PLATFORM_GUIDANCE", "YouTube Blog: On YouTube's recommendation system",
                     "https://blog.youtube/inside-youtube/on-youtubes-recommendation-system/"),
    "muller-sydney": ("CREATOR_REPORTED", "Derek Muller, 'An element of truth' (University of Sydney)",
                      "https://sydney.edu.au/news-opinion/news/2024/11/05/the-element-of-truth.html"),
    "muller-clickbait": ("CREATOR_REPORTED", "Veritasium, 'We Need To Talk About Clickbait'",
                         "https://www.veritasium.com/videos/2021/8/17/we-need-to-talk-about-clickbait"),
    "rober-ted": ("CREATOR_REPORTED", "Mark Rober on ReThinking with Adam Grant (TED transcript)",
                  "https://www.ted.com/podcasts/how-mark-rober-hides-science-vegetables-in-viral-videos-transcript"),
    "scott-wvfrm": ("CREATOR_REPORTED", "Tom Scott on the WVFRM podcast (caption-derived copy)",
                    "https://rosetta.to/u/waveform/how-tom-scott-makes-videos"),
    "galloway-cs": ("CREATOR_REPORTED", "Colin and Samir: The new rules of YouTube from Paddy Galloway",
                    "https://www.colinandsamir.com/resources/the-new-rules-of-youtube-from-paddy-galloway"),
    "cs-playbook": ("CREATOR_REPORTED", "Colin and Samir: The YouTube Playbook in 37 minutes (guest compilation)",
                    "https://www.youtube.com/watch?v=8XSssH3B_Dk"),
    "mkbhd-yc": ("CREATOR_REPORTED", "Marques Brownlee on the Y Combinator blog",
                 "https://ycombinator.com/blog/marques-brownlee-on-building-an-audience-and-other-advice-for-creators"),
    "harris-storybench": ("CREATOR_REPORTED", "Johnny Harris, Storybench interview",
                          "https://www.storybench.org/?p=12011"),
}

# (id, category, label, source ids, principle). The ids are what gates and
# prompts cite, so a rejection can say which principle it applied.
PRINCIPLES = (
    ("P1", "topic", "PLATFORM_GUIDANCE", ("yt-inspiration",),
     "Check how the idea fits the channel and what unique angle this creator brings."),
    ("P2", "topic", "CREATOR_REPORTED", ("galloway-cs",),
     "Familiar to the niche, with one twist; most videos stay close to the core audience."),
    ("P3", "topic", "CREATOR_REPORTED", ("mkbhd-yc",),
     "Do not remake what already exists; find your own angle on it."),
    ("P4", "curiosity", "CREATOR_REPORTED", ("muller-sydney",),
     "Start from the belief or misconception the viewer already holds, then resolve it."),
    ("P5", "curiosity", "CREATOR_REPORTED", ("rober-ted",),
     "Aim for something the viewer has not seen before, not a restated headline."),
    ("P6", "title_thumbnail", "PLATFORM_GUIDANCE", ("yt-title-thumb", "yt-ab-test"),
     "Packaging says what the video is about; key words first; the thumbnail is one large, readable idea."),
    ("P7", "title_thumbnail", "PLATFORM_GUIDANCE", ("yt-recs-blog", "yt-title-thumb"),
     "Title and thumbnail must match the video; a click the video does not honour costs watch time."),
    ("P8", "title_thumbnail", "CREATOR_REPORTED", ("muller-clickbait",),
     "Packaging may compress the real content into a question; it must never deceive."),
    ("P9", "title_thumbnail", "HYPOTHESIS", (),
     "Title and thumbnail carry different halves: the title names the subject, the thumbnail shows the tension."),
    ("P10", "hook", "PLATFORM_GUIDANCE", ("yt-key-moments",),
     "The opening confirms the click: show the promised subject in the first seconds."),
    ("P11", "hook", "OBSERVED", (),
     "A hook opens a question; it does not state the conclusion the video is meant to reach."),
    ("P12", "progression", "CREATOR_REPORTED", ("cs-playbook",),
     "Keep momentum with a steady supply of new problems; link beats with 'but' and 'therefore'."),
    ("P13", "progression", "PLATFORM_GUIDANCE", ("yt-key-moments",),
     "Bring compelling material forward; a gradual decline means interest fades over time."),
    ("P14", "visual", "CREATOR_REPORTED", ("harris-storybench",),
     "Show rather than narrate; find concrete examples before filming."),
    ("P15", "visual", "CREATOR_REPORTED", ("rober-ted",),
     "Wrap the lesson inside a story or spectacle so the viewer learns without noticing."),
    ("P16", "clarity", "CREATOR_REPORTED", ("scott-wvfrm", "mkbhd-yc"),
     "Cut the research down to the few paragraphs that tell one story; the shortest complete way wins."),
    ("P17", "payoff", "CREATOR_REPORTED", ("cs-playbook", "rober-ted"),
     "Plan the payoff before filming; the video should land somewhere and make the viewer feel something."),
    ("P18", "payoff", "PLATFORM_GUIDANCE", ("yt-recs-blog",),
     "Satisfaction, not the click, is what is valued: the payoff must deliver what was promised."),
    ("P19", "feasibility", "HYPOTHESIS", (),
     "A solo creator wins with concepts filmable with gear and software they already own, in one session."),
    ("P20", "feasibility", "HYPOTHESIS", (),
     "A test or comparison earns its cost only when its result is genuinely unknown and is the point of the video."),
    ("P21", "topic", "HYPOTHESIS", (),
     "News is a reason to make a video now, not the video: the title carries the question the news raises."),
)

# --- premise archetypes -----------------------------------------------------------
#
# Twelve fundamentally different kinds of video. Each says why a viewer clicks,
# why they keep watching and what the payoff is, so a concept is more than a
# subject plus "I test it". ``effort`` is the typical recording effort for a
# solo creator (quick | moderate | heavy). ``factual`` archetypes rest on facts
# from sources; craft archetypes rest on what the creator does on screen.

ARCHETYPES = {
    "HIDDEN_DISCOVERY": {
        "brief": "reveal what most users never notice, then use it",
        "name": "Hidden discovery", "mix": "high_curiosity", "effort": "quick", "factual": False,
        "click": "something in a familiar tool or subject most people never notice",
        "keep": "the search for it, then why it matters",
        "payoff": "the hidden thing revealed on screen and put to use"},
    "COUNTERINTUITIVE_EXPLANATION": {
        "brief": "why a common belief is wrong, mechanism shown",
        "name": "Counterintuitive explanation", "mix": "high_curiosity", "effort": "moderate",
        "factual": True,
        "click": "a belief the audience holds that is wrong or incomplete",
        "keep": "the mechanism, built up step by step",
        "payoff": "the viewer sees why, and what to do instead"},
    "USEFUL_EXPERIMENT": {
        "brief": "a cheap one-session test whose result nobody can guess",
        "name": "Useful experiment", "mix": "investigation", "effort": "moderate", "factual": False,
        "click": "a question whose answer nobody can guess and the viewer cares about",
        "keep": "the setup, the surprise along the way",
        "payoff": "the result, measured on screen in one session"},
    "UNANSWERED_QUESTION": {
        "brief": "answer what viewers ask and videos leave open",
        "name": "Unanswered question", "mix": "investigation", "effort": "quick", "factual": False,
        "click": "a question real viewers ask that existing videos leave open",
        "keep": "each wrong answer ruled out",
        "payoff": "the answer worked out on screen"},
    "TECHNICAL_BREAKTHROUGH": {
        "brief": "do once, start to finish, what just became possible",
        "name": "Technical breakthrough", "mix": "timely", "effort": "moderate", "factual": True,
        "click": "something that just became possible",
        "keep": "what was impossible before, then the new way",
        "payoff": "the new thing done once, start to finish"},
    "UNEXPECTED_CONNECTION": {
        "brief": "link two things the audience never linked",
        "name": "Unexpected connection", "mix": "high_curiosity", "effort": "moderate",
        "factual": True,
        "click": "two things the audience never linked",
        "keep": "the thread that joins them, one step at a time",
        "payoff": "the link made visible and useful"},
    "FAILURE_INVESTIGATION": {
        "brief": "trace why something broke to its cause",
        "name": "Failure investigation", "mix": "investigation", "effort": "moderate",
        "factual": False,
        "click": "something that broke or failed for people",
        "keep": "suspects ruled out until the cause is found",
        "payoff": "the cause shown, and how to avoid it"},
    "REAL_WORLD_STORY": {
        "brief": "a dated real event told with its stakes",
        "name": "Real-world story", "mix": "timely", "effort": "moderate", "factual": True,
        "click": "a dated, real event with stakes",
        "keep": "what happened next, and why",
        "payoff": "how it ended and what it means for the viewer"},
    "TRANSFORMATION": {
        "brief": "a recognisable before turned into an after on screen",
        "name": "Transformation", "mix": "evergreen", "effort": "moderate", "factual": False,
        "click": "a dramatic before that the viewer recognises",
        "keep": "each change and its visible effect",
        "payoff": "the after, next to the before"},
    "MISSING_RESOURCE": {
        "brief": "the reference viewers look for and cannot find",
        "name": "Missing educational resource", "mix": "easy_educational", "effort": "quick",
        "factual": False,
        "click": "the explanation or reference the audience keeps looking for and cannot find",
        "keep": "each piece of the map added in order",
        "payoff": "a reusable reference (chart, preset, checklist) the viewer keeps"},
    "PRACTICAL_SOLUTION": {
        "brief": "a named problem made to go away on screen, fast",
        "name": "Practical solution", "mix": "easy_educational", "effort": "quick", "factual": False,
        "click": "a named, painful problem the viewer has right now",
        "keep": "why the usual fix fails, then the one that works",
        "payoff": "the problem gone on screen"},
    "ACCESSIBLE_DEMONSTRATION": {
        "brief": "a complex idea made simple with one visual",
        "name": "Accessible demonstration", "mix": "easy_educational", "effort": "moderate",
        "factual": False,
        "click": "a complex idea the audience finds intimidating",
        "keep": "one analogy or visual that makes each part click",
        "payoff": "the viewer can picture how it works"},
}
ARCHETYPE_CODES = tuple(ARCHETYPES)
EFFORTS = ("quick", "moderate", "heavy")
MIX_CLASSES = ("high_curiosity", "easy_educational", "timely", "investigation", "evergreen")
MIX_LABEL = {"high_curiosity": "High curiosity", "easy_educational": "Easy educational",
             "timely": "Timely", "investigation": "Investigation", "evergreen": "Evergreen"}

# The six questions every concept must answer (the task's contract).
CONCEPT_QUESTIONS = (
    ("why_click", "why a viewer clicks"),
    ("why_keep_watching", "what keeps them watching to the end"),
    ("demonstration", "the genuinely interesting thing that happens on screen"),
    ("unique_contribution", "what this creator adds that existing videos do not"),
    ("visible_result", "the satisfying payoff the viewer sees"),
    ("effort", "whether this creator can realistically make it: quick, moderate or heavy"),
)


def archetype_brief() -> str:
    """The archetypes as compact prompt lines (~190 tokens)."""
    return "\n".join(f"  {code}: {a['brief']}" for code, a in ARCHETYPES.items())


# --- deterministic readings ---------------------------------------------------------

_ARCHETYPE_HINTS = (
    ("FAILURE_INVESTIGATION", r"\b(why (?:does|do|did|is|are)\b.{0,40}\b(?:fail|break|crash|"
     r"freeze|stutter|lag|flicker|drop)\w*|what (?:broke|went wrong)|root cause|investigat\w*|"
     r"post-?mortem|trac(?:e|ing) (?:the|why))"),
    ("PRACTICAL_SOLUTION", r"\b(fix\w*|solv\w*|workaround|stop (?:\w+ ){0,2}from|get rid of|"
     r"repair\w*|unstuck|recover\w*)\b"),
    ("USEFUL_EXPERIMENT", r"\b(test\w*|experiment\w*|measur\w*|benchmark\w*|tim(?:e|ed|ing) "
     r"(?:it|each|how)|side[- ]by[- ]side|vs\.?|versus|against)\b"),
    ("HIDDEN_DISCOVERY", r"\b(hidden|nobody (?:uses|knows|notices)|buried|secret|overlooked|"
     r"undocumented|you never (?:noticed|saw)|easter egg)\b"),
    ("COUNTERINTUITIVE_EXPLANATION", r"\b(actually|wrong about|myth|misconception|"
     r"counter-?intuitive|not what you think|backwards|why .{0,30} (?:isn'?t|is not|doesn'?t))\b"),
    ("UNEXPECTED_CONNECTION", r"\b(what .{0,30} (?:and|has to do with) .{0,30}|connection|"
     r"links?|in common|borrow\w* from)\b"),
    ("TRANSFORMATION", r"\b(before (?:and|&|/) after|transform\w*|turn\w* .{0,30} into|"
     r"from .{0,30} to .{0,30}|make ?over|rescu\w*)\b"),
    ("MISSING_RESOURCE", r"\b(cheat ?sheet|map of|chart of|reference|every .{0,20} (?:in one|"
     r"on one)|checklist|preset|template|one page)\b"),
    ("ACCESSIBLE_DEMONSTRATION", r"\b(analogy|visuali[sz]\w*|picture|simple model|with "
     r"(?:lego|paper|water|a diagram)|in plain|for anyone)\b"),
    ("TECHNICAL_BREAKTHROUGH", r"\b(now (?:possible|can)|first time|just (?:became|got)|new "
     r"(?:model|engine|api|release|feature)|breakthrough)\b"),
    ("REAL_WORLD_STORY", r"\b(story|incident|outage|breach|lawsuit|the day|when .{0,30} "
     r"(?:happened|went down)|inside the)\b"),
    ("UNANSWERED_QUESTION", r"(\?|\b(?:does|can|is|should|which|what happens)\b)"),
)
_ARCHETYPE_RE = [(code, re.compile(rx, re.I)) for code, rx in _ARCHETYPE_HINTS]


def _concept(candidate: dict) -> dict:
    concept = candidate.get("concept")
    return concept if isinstance(concept, dict) else {}


def archetype_of(candidate: dict) -> str | None:
    """The concept's archetype: the one it declares, else a labelled guess from
    its title, premise and demonstration (first matching hint wins). None when
    nothing matches."""
    declared = (_concept(candidate).get("archetype") or candidate.get("archetype") or "")
    declared = str(declared).strip().upper().replace(" ", "_")
    if declared in ARCHETYPES:
        return declared
    concept = _concept(candidate)
    text = " ".join(str(x) for x in (candidate.get("title"), concept.get("premise"),
                                     concept.get("demonstration")) if x)
    for code, rx in _ARCHETYPE_RE:
        if rx.search(text):
            return code
    return None


def is_factual(candidate: dict) -> bool:
    """True when the concept rests on facts a source must carry (a story, a
    release, an explanation of a mechanism); a craft concept rests on what the
    creator does on screen and an audience question is its evidence."""
    code = archetype_of(candidate)
    return bool(code and ARCHETYPES[code]["factual"])


# What a recording needs beyond one session at one desk.
_HEAVY_WORK = re.compile(
    r"\b(?:over \d+ (?:days|weeks)|\d+ (?:days|weeks)\b|multi-?day|survey\w*|interview\w*|"
    r"\d{3,} (?:clips|files|videos|people)|several (?:days|sessions)|travel\w*|on location|"
    r"multiple (?:devices|machines|cameras|locations)|buy\w*|purchas\w*|hire\w*|"
    r"a (?:model|actor|crew)|on a model\b)",
    re.I,
)
_LONG_WORK = re.compile(
    r"\b(?:full|entire|whole|complete) (?:short-form |long-form |)(?:video|edit|project|film|"
    r"workflow|series|season|day|pipeline|stack|course|app|website|channel)|\b\d+[- ]?(?:minute|min|hour|hr)s?[- ](?:long[- ])?"
    r"(?:clip|video|edit|project|timeline|film|vlog|footage|recording|render)s?\b|"
    r"\b\d+ hours? of\b",
    re.I,
)
_DOUBLE_WORK = re.compile(
    r"\b(?:with and without|both ways|twice|two (?:full |complete )?(?:versions|edits|runs|"
    r"workflows|projects)|compar\w* (?:it |them |that |this )?(?:to|with|against) "
    r"(?:doing it |the )?(?:manual|by hand|hand|the old|traditional|a human)|"
    r"against (?:manual|doing it by hand|a human)|vs\.? (?:manual|by hand|a human)|"
    r"manual (?:vs\.?|versus))\b",
    re.I,
)
_DEVICE = re.compile(
    r"\b(ipad|iphone|android|tablet|drone|gimbal|rtx ?\d{3,4}|macbook|mac studio|"
    r"studio monitor|reference monitor|calibrat\w+ (?:monitor|display)|camera rig|"
    r"green ?screen|teleprompter|lav(?:alier)? mic)\b",
    re.I,
)
RECORDING = {
    "quick": "about 1-2 hours: one screen or desk recording session",
    "moderate": "about half a day: recording plus graphics, b-roll or a second take",
    "heavy": "1-2 days or more: several sessions, a long task done twice, or gear you may not have",
}


def _owned(creator: dict | None) -> str:
    creator = creator or {}
    parts = []
    for key in ("equipment", "production_resources", "format", "channel_context_brief"):
        value = creator.get(key)
        if isinstance(value, dict):
            value = value.get("value")
        if isinstance(value, (list, tuple)):
            value = " ".join(str(v) for v in value)
        parts.append(str(value or ""))
    return " ".join(parts).lower()


def estimate_effort(candidate: dict, creator: dict | None = None,
                    topic: str | None = None) -> dict:
    """Production difficulty and recording effort for THIS creator. Labelled
    heuristic: archetype baseline, raised by a long task, a task done twice,
    multi-day or bought work, and gear the creator has not said they own; the
    model's own estimate can only raise it. Never lowers below the evidence."""
    concept = _concept(candidate)
    text = " ".join(str(x) for x in (candidate.get("title"), concept.get("demonstration"),
                                     concept.get("visible_result"), concept.get("premise"))
                    if x)
    code = archetype_of(candidate)
    level = EFFORTS.index(ARCHETYPES[code]["effort"]) if code else 1
    reasons = [f"{ARCHETYPES[code]['name'].lower()} baseline: {ARCHETYPES[code]['effort']}"
               if code else "no archetype: moderate baseline"]
    long_work = _LONG_WORK.search(text)
    double = _DOUBLE_WORK.search(text)
    heavy = _HEAVY_WORK.search(text)
    if double and long_work:
        level = 2
        reasons.append(f"a long task ('{long_work.group(0)}') done twice ('{double.group(0)}')")
    elif double:
        level = max(level, 1)
        reasons.append(f"the work is done twice ('{double.group(0)}')")
    elif long_work:
        level = max(level, 1)
        reasons.append(f"a long task ('{long_work.group(0)}')")
    if heavy:
        level = 2
        reasons.append(f"needs more than one session or resources ('{heavy.group(0)}')")
    needs = []
    owned = _owned(creator)
    # Gear the interest itself names ("NitroSense on an RTX 4050") is the
    # creator's own; gear nobody listed is only a question to check.
    known = f"{owned} {(topic or '').lower()}"
    for match in _DEVICE.finditer(text):
        gear = match.group(0).lower()
        if gear.split()[0] not in known:
            needs.append(match.group(0))
    if needs and owned.strip():
        level = min(2, level + 1)
        reasons.append("needs gear the channel profile does not list: "
                       + ", ".join(dict.fromkeys(needs)))
    elif needs:
        reasons.append("check you have: " + ", ".join(dict.fromkeys(needs)))
    stated = str(_concept(candidate).get("effort") or candidate.get("effort") or "").lower()
    if stated in EFFORTS and EFFORTS.index(stated) > level:
        level = EFFORTS.index(stated)
        reasons.append(f"the concept itself says {stated}")
    effort = EFFORTS[level]
    return {"difficulty": {"quick": "easy", "moderate": "moderate", "heavy": "hard"}[effort],
            "effort": effort, "recording": RECORDING[effort], "reasons": reasons,
            "needs": list(dict.fromkeys(needs))}


# --- playbook findings (read by creative.explain_defects) ---------------------------

# A verdict stated as fact: the conclusion the video is meant to reach.
_VERDICT = re.compile(
    r"\b(?:can['’]?t|cannot|won['’]?t|doesn['’]?t|isn['’]?t|aren['’]?t|is not|are not|"
    r"will never|never|always|beats?|outperforms?|is (?:better|worse|faster|slower|dead|"
    r"overrated|useless|enough|all you need)|replaces?|is the (?:best|only)|"
    r"not (?:a|the) (?:driver|hardware|software) (?:issue|problem))\b",
    re.I,
)
_OPEN_QUESTION = re.compile(r"\?|\b(?:whether|can|does|is it|which|will)\b", re.I)


# A title that promises a verdict nobody has tested: "The 5-Minute AI Agent
# That Replaces Your Entire DevOps Pipeline" (real output, 2026-12-03).
_TITLE_OVERCLAIM = re.compile(
    r"\bthat (?:replaces?|beats?|kills?|ends?|fixes?|solves?|automates?) (?:your |the |all |"
    r"every )?(?:entire|whole|every|all)\b|\bsolves? \d+ ?% of\b",
    re.I,
)


def spoiled_hook(candidate: dict) -> str | None:
    """The hook states the verdict the video sets out to find (principle P11):
    'AI can't replace your color grading skills.' on a proposed AI-vs-manual
    test. Returns the phrase, or None. A hook that asks, or that promises a
    fix without claiming an untested outcome, is fine."""
    overclaim = _TITLE_OVERCLAIM.search(" ".join(str(candidate.get(k) or "")
                                                 for k in ("title", "hook")))
    concept_status = (_concept(candidate).get("experiment_status") or "PROPOSED_EXPERIMENT")
    if overclaim and concept_status in ("PROPOSED_EXPERIMENT", "HYPOTHETICAL_OUTCOME"):
        return overclaim.group(0)
    hook = str(candidate.get("hook") or "").strip()
    if not hook or hook.endswith("?"):
        return None
    match = _VERDICT.search(hook)
    if not match:
        return None
    concept = _concept(candidate)
    code = archetype_of(candidate)
    status = concept.get("experiment_status") or "PROPOSED_EXPERIMENT"
    if status not in ("PROPOSED_EXPERIMENT", "HYPOTHETICAL_OUTCOME"):
        return None
    sets_out = code in ("USEFUL_EXPERIMENT", "UNANSWERED_QUESTION", "FAILURE_INVESTIGATION") \
        or _OPEN_QUESTION.search(" ".join(str(x) for x in (candidate.get("title"),
                                                           concept.get("premise")) if x)) \
        or _DOUBLE_WORK.search(str(concept.get("demonstration") or ""))
    return match.group(0) if sets_out else None


_BROAD_QUESTION = re.compile(
    r"\b(?:still worth|worth it|worth (?:learning|pursuing)|is .{0,30} dead|"
    r"replace (?:your|human|editors?|developers?|artists?|colou?rists?)|"
    r"can (?:ai|it) (?:really )?replace|future of)\b",
    re.I,
)


def forced_comparison(candidate: dict) -> str | None:
    """A comparison or experiment the idea does not need and the creator pays
    for twice (principle P20): a long task done both ways, or a broad question
    ('is editing still worth it') answered with a stopwatch. Returns the reason,
    or None."""
    concept = _concept(candidate)
    text = " ".join(str(x) for x in (candidate.get("title"), concept.get("demonstration"),
                                     concept.get("premise")) if x)
    double = _DOUBLE_WORK.search(text)
    if not double:
        return None
    long_work = _LONG_WORK.search(text)
    broad = _BROAD_QUESTION.search(text)
    if long_work:
        return (f"a long task ('{long_work.group(0)}') is done twice to compare "
                f"('{double.group(0)}')")
    if broad:
        return (f"a broad question ('{broad.group(0)}') is reduced to a comparison "
                f"('{double.group(0)}') that cannot answer it")
    return None


# A news item or release worn as the title, followed by a generic act.
_NEWS_SUBJECT = re.compile(
    r"^(?P<lead>[^:?]{3,80}?\b(?:v?\d+\.\d+(?:\.\d+)?|update|release[ds]?|announcement|"
    r"announc\w+|launch\w*|incident|revelations?|plan|leak\w*|outage|breach|lawsuit|ruling|"
    r"bill|report|analysis|thread|news)\b[^:?]{0,40}?)\s*[:—–-]\s+(?P<rest>.+)$",
    re.I,
)
_GENERIC_ACT = re.compile(
    r"^(?:i (?:edit|test|try|use|review|explain|break down|look at)|what (?:it|this|that) "
    r"means|here['’]?s what|what (?:open|you|we|it) .{0,30}(?:tell|need|can)|"
    r"(?:a |the )?(?:comprehensive|complete|full|first|quick|detailed) "
    r"(?:look|comparison|review|guide|breakdown|test)|comparison|hands[- ]on|first look|"
    r"protecting|testing|reviewing|everything|the (?:hidden )?pattern|a challenge)",
    re.I,
)


def news_as_title(candidate: dict) -> str | None:
    """The title turns a news item into the video ('<release/incident>: I edit
    a video…', '<plan>: protecting X') instead of the question it raises
    (principle P21). Returns the news lead, or None."""
    title = " ".join(str(candidate.get("title") or "").split())
    match = _NEWS_SUBJECT.match(title)
    if not match:
        return None
    rest = match.group("rest").strip()
    if _GENERIC_ACT.match(rest):
        return match.group("lead").strip()
    return None


def card_mix(candidate: dict, newest_days: float | None = None) -> str:
    """Which part of Today's mix a concept fills: timely when it rests on
    evidence from the last 7 days and its archetype is news-shaped, else its
    archetype's class; evergreen without an archetype."""
    code = archetype_of(candidate)
    if newest_days is not None and newest_days <= 7 and code in (
            "TECHNICAL_BREAKTHROUGH", "REAL_WORLD_STORY", "FAILURE_INVESTIGATION",
            "UNANSWERED_QUESTION", None):
        return "timely"
    if code and ARCHETYPES[code]["mix"] == "timely" and (newest_days is None or newest_days > 7):
        return "evergreen"
    return ARCHETYPES[code]["mix"] if code else "evergreen"


def principle(pid: str) -> dict:
    for p in PRINCIPLES:
        if p[0] == pid:
            return {"id": p[0], "category": p[1], "label": p[2],
                    "sources": [{"id": s, "title": SOURCES[s][1], "url": SOURCES[s][2]}
                                for s in p[3]], "principle": p[4]}
    raise KeyError(pid)


def as_dict() -> dict:
    """The whole playbook as JSON for the API and the docs check."""
    return {"version": PLAYBOOK_VERSION,
            "sources": [{"id": k, "label": v[0], "title": v[1], "url": v[2]}
                        for k, v in SOURCES.items()],
            "principles": [principle(p[0]) for p in PRINCIPLES],
            "archetypes": ARCHETYPES, "mix_classes": MIX_LABEL}


# --- the per-channel Creative Playbook (round 4) ------------------------------------
#
# An ORIGINAL playbook for one channel: recurring signature formats, the
# creative mechanisms behind them, storytelling and presentation, derived from
# the creator's persona (persona.py) and from principles learned from public
# reference creators (competitor_intel.py). Each format is a generic mechanism
# instantiated with this creator's subjects and traits; it says why it fits
# (persona evidence), which principle it borrows (competitor evidence, as a
# paraphrased principle) and why it is not a copy. Nothing in it is a title,
# script or persona taken from another channel.

CHANNEL_PLAYBOOK_SCHEMA = 1

# Generic mechanisms. ``fits`` are persona traits that make one suit a creator;
# ``needs`` recording modes (any one); ``effort`` the usual effort.
MECHANISMS = (
    {"id": "wrong_tool", "name": "The Wrong Tool for the Job", "archetype": "USEFUL_EXPERIMENT",
     "fits": ("humorous", "inventive", "surprising", "playful"),
     "needs": ("screen", "camera", "hands"), "effort": "moderate",
     "mechanism": "Give {subject} a job it was never meant to do, try it for real, and let the "
                  "honest result be the punchline",
     "shape": "One-line absurd brief -> set-up on screen -> three escalating attempts -> the real "
              "result (filmed, never assumed) -> the one useful thing it taught"},
    {"id": "myth_court", "name": "Myth Court", "archetype": "COUNTERINTUITIVE_EXPLANATION",
     "fits": ("intelligent but accessible", "curious", "humorous", "analytical"),
     "needs": ("screen", "voice", "camera", "animation"), "effort": "quick",
     "mechanism": "Put a belief people hold about {subject} on trial: evidence for, evidence "
                  "against, a verdict shown on screen",
     "shape": "The accused belief -> the case for it -> the demonstration that tests it -> "
              "verdict -> what to do instead"},
    {"id": "explain_with_wrong_thing", "name": "Explained With the Wrong Thing",
     "archetype": "ACCESSIBLE_DEMONSTRATION",
     "fits": ("playful", "visual", "humorous", "intelligent but accessible"),
     "needs": ("hands", "camera", "animation", "screen"), "effort": "quick",
     "mechanism": "Explain one {subject} idea using an everyday object that has no business "
                  "explaining it, until the analogy clicks",
     "shape": "The intimidating idea -> the unlikely object appears -> each part mapped, one gag "
              "per step -> the real thing shown with the analogy overlaid"},
    {"id": "rescue_clock", "name": "The Rescue Clock", "archetype": "PRACTICAL_SOLUTION",
     "fits": ("energetic", "visual", "human", "calm"), "needs": ("screen", "hands", "camera"),
     "effort": "quick",
     "mechanism": "A real, named {subject} problem fixed against a visible clock; the fix that "
                  "works is the payoff",
     "shape": "The broken thing -> the clock starts -> the usual fix fails -> the real fix -> "
              "before and after side by side"},
    {"id": "hidden_button", "name": "Hidden Button Hunt", "archetype": "HIDDEN_DISCOVERY",
     "fits": ("curious", "surprising", "visual"), "needs": ("screen",), "effort": "quick",
     "mechanism": "Hunt for a feature of {subject} most people never notice, then put it to "
                  "an unexpected use",
     "shape": "The everyday task -> 'there is a button for that' -> the hunt -> the reveal -> "
              "one surprising use nobody expects"},
    {"id": "crossover", "name": "Crossover Episode", "archetype": "UNEXPECTED_CONNECTION",
     "fits": ("inventive", "curious", "surprising"), "needs": ("screen", "voice", "camera"),
     "effort": "moderate",
     "mechanism": "Borrow a trick from {other} and use it in {subject}; the connection is the "
                  "discovery",
     "shape": "Two worlds that never meet -> the shared idea -> the borrowed trick applied -> "
              "does it hold up?"},
    {"id": "fail_forensics", "name": "Fail Forensics", "archetype": "FAILURE_INVESTIGATION",
     "fits": ("curious", "analytical", "humorous", "human"), "needs": ("screen", "voice"),
     "effort": "moderate",
     "mechanism": "Take a {subject} failure (your own first) and investigate it like a crime "
                  "scene until the cause is found",
     "shape": "The crime scene -> suspects listed -> each ruled out on screen -> the culprit -> "
              "how to never meet it again"},
    {"id": "what_if_small", "name": "What If, But Small", "archetype": "TECHNICAL_BREAKTHROUGH",
     "fits": ("inventive", "playful", "surprising"), "needs": ("screen", "hands", "camera"),
     "effort": "moderate",
     "mechanism": "Imagine a ridiculous {subject} future, then build the smallest real version "
                  "you can in one session",
     "shape": "The silly 'what if' -> what would actually be needed -> the tiny real build -> "
              "it works / it doesn't -> what that says about the real future"},
)
EFFORT_RANK = {"quick": 0, "moderate": 1, "heavy": 2}
_DIFFICULTY_CAP = {"easy": 0, "moderate": 1, "ambitious": 2}


def _pval(fields: dict, key: str):
    f = (fields or {}).get(key) or {}
    if f.get("status") == "rejected":
        return None
    return f.get("value")


def _plist(fields: dict, key: str) -> list:
    v = _pval(fields, key)
    return v if isinstance(v, list) else [v] if v else []


def _recording_modes(fields: dict) -> set[str]:
    text = " ".join(str(x) for x in _plist(fields, "production_capabilities")).lower()
    modes = set()
    for mode, words in (("screen", ("screen",)), ("camera", ("on camera", "camera (my face)")),
                        ("voice", ("voice",)), ("hands", ("hands", "overhead")),
                        ("animation", ("animation", "motion")), ("field", ("out and about",))):
        if any(w in text for w in words):
            modes.add(mode)
    return modes


def _borrowed(m: dict, principles: list[dict]) -> list[dict]:
    """Competitor principles that a mechanism applies (paraphrased, cited)."""
    out = []
    for p in principles:
        text = str(p.get("principle") or "")
        if p.get("archetype") == m["archetype"] \
                or (m["id"] in ("wrong_tool", "what_if_small", "fail_forensics")
                    and "go wrong" in text) \
                or (m["id"] == "rescue_clock" and "constraint" in text) \
                or (m["id"] == "myth_court" and "question" in text) \
                or (m["id"] == "wrong_tool" and "inside the premise" in text):
            out.append(p)
    return out


def channel_playbook(fields: dict, competitor_principles: list[dict] | None = None,
                     persona_version: int | None = None) -> dict:
    """Pure: the channel's original playbook from persona fields and the
    principles learned from reference creators."""
    competitor_principles = competitor_principles or []
    traits = [str(t).lower() for t in _plist(fields, "personality")]
    interests = [str(i) for i in _plist(fields, "interests")]
    modes = _recording_modes(fields)
    boundaries = " ".join(str(b) for b in _plist(fields, "boundaries")).lower()
    if "no on-camera" in boundaries:
        modes.discard("camera")
    diff = str(_pval(fields, "production_difficulty") or "").lower()
    cap = next((v for k, v in _DIFFICULTY_CAP.items() if diff.startswith(k)), 1)
    chosen = {str(x).lower() for x in _plist(fields, "signature_formats")}
    exploratory = not interests or not traits
    other = interests[1] if len(interests) > 1 else "a completely different field"
    scored = []
    for m in MECHANISMS:
        fit = [t for t in m["fits"] if t in traits]
        feasible = not modes or bool(set(m["needs"]) & modes)
        within = EFFORT_RANK[m["effort"]] <= cap
        borrowed = _borrowed(m, competitor_principles)
        score = (2 * len(fit) + (3 if m["name"].lower() in chosen else 0)
                 + (1 if borrowed else 0) - (0 if feasible else 5) - (0 if within else 2))
        scored.append((score, m, fit, feasible, within, borrowed))
    scored.sort(key=lambda s: (-s[0], MECHANISMS.index(s[1])))
    formats = []
    for score, m, fit, feasible, within, borrowed in scored:
        if not feasible or len(formats) >= 4:
            continue
        subj = interests[len(formats) % len(interests)] if interests else "your subject"
        why = []
        if fit:
            why.append({"kind": "persona", "text": "Fits your " + ", ".join(fit) + " side",
                        "ref": "personality"})
        if m["name"].lower() in chosen:
            why.append({"kind": "persona", "text": "You picked this format",
                        "ref": "signature_formats"})
        if modes:
            why.append({"kind": "persona", "text": "Recordable with "
                        + ", ".join(sorted(set(m["needs"]) & modes)),
                        "ref": "production_capabilities"})
        if not within:
            why.append({"kind": "persona", "text": f"Usually {m['effort']} effort: above your "
                                                   "preferred difficulty", "ref": "production_difficulty"})
        learned = [{"principle": b["principle"], "creator": b.get("creator"),
                    "origin": b.get("origin"),
                    "evidence": [e.get("url") or e.get("id") for e in b.get("evidence") or []][:2]}
                   for b in borrowed[:2]]
        formats.append({
            "id": m["id"], "name": m["name"], "archetype": m["archetype"],
            "mechanism": m["mechanism"].format(subject=subj, other=other),
            "example_shape": m["shape"], "effort": m["effort"],
            "within_preferred_effort": within, "why": why, "learned_from": learned,
            "originality": "A generic mechanism applied to your subjects and personality; it "
                           "borrows a principle, never a title, script or persona.",
            "score": score})
    humor = _pval(fields, "humor_style")
    storytelling = [{"pattern": s, "basis": "your persona (storytelling)"}
                    for s in _plist(fields, "storytelling")[:3]]
    if humor:
        storytelling.append({"pattern": f"Humour lands as: {humor}",
                             "basis": "your persona (humour style)"})
    storytelling.append({"pattern": "Open on the question the video answers; end on a result "
                                    "filmed for real, never an assumed outcome",
                         "basis": "Creative Playbook P10, P11, P18"})
    presentation = []
    if "visual" in traits or "screen" in modes:
        presentation.append({"pattern": "Show, don't narrate: the screen carries the proof; "
                                        "the voice carries the joke", "basis": "persona: visual"})
    if "no on-camera" in boundaries or (modes and "camera" not in modes):
        presentation.append({"pattern": "No face needed: hands, cursor and on-screen text are "
                                        "the presenter", "basis": "persona: boundaries"})
    narr = _pval(fields, "narration_style")
    if narr:
        presentation.append({"pattern": f"Narration: {narr}", "basis": "persona: narration style"})
    for p in competitor_principles[:3]:
        presentation.append({"pattern": p["principle"],
                             "basis": f"principle seen at {p.get('creator')} "
                                      f"({p.get('origin')}); paraphrased, not copied",
                             "evidence": [e.get("url") or e.get("id")
                                          for e in p.get("evidence") or []][:2]})
    return {"schema": CHANNEL_PLAYBOOK_SCHEMA, "persona_version": persona_version,
            "identity": _pval(fields, "identity"),
            "signature_formats": formats,
            "creative_mechanisms": [{"name": f["name"], "how": f["mechanism"]} for f in formats],
            "storytelling": storytelling, "presentation": presentation,
            "learned_principles": [{k: p.get(k) for k in ("principle", "creator", "origin", "from")}
                                   for p in competitor_principles[:6]],
            "exploratory": exploratory,
            "notes": ["Original by construction: generic mechanisms, your subjects, your "
                      "personality. Principles from other creators are paraphrased and cited; "
                      "their titles, scripts and personas are never reused."]
            + (["Exploratory: the persona has no subjects or personality yet."]
               if exploratory else [])}


def latest_channel_playbook(channel_id: str) -> dict | None:
    from . import db

    try:
        rows = db.read("SELECT version, playbook, created_at FROM channel_playbooks WHERE "
                       "channel_id = %s ORDER BY version DESC LIMIT 1", (channel_id,))
    except Exception:  # noqa: BLE001 - before migration 0088
        return None
    if not rows:
        return None
    pb = rows[0][1] if isinstance(rows[0][1], dict) else {}
    return {**pb, "version": int(rows[0][0]),
            "created_at": rows[0][2].isoformat() if hasattr(rows[0][2], "isoformat") else None}


def build_and_store(channel_id: str, user_id: str | None = None) -> dict:
    """Rebuild from the current persona and reference creators; store a new
    version only when the content changed."""
    import hashlib
    import json

    from . import competitor_intel, db, persona

    p = persona.current(channel_id) or persona.rebuild(channel_id, user_id, "initial")
    principles = competitor_intel.summary_for_playbook(competitor_intel.list_profiles(channel_id))
    pb = channel_playbook(p.get("fields") or {}, principles, p.get("version"))
    prev = latest_channel_playbook(channel_id)

    def digest(x):
        body = {k: v for k, v in (x or {}).items()
                if k not in ("version", "created_at", "persona_version")}
        return hashlib.sha256(json.dumps(body, sort_keys=True, default=str).encode()).hexdigest()

    if prev and digest(prev) == digest(pb):
        return prev
    with db.session() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT pg_advisory_xact_lock(hashtext(%s))", (f"playbook:{channel_id}",))
            cur.execute("SELECT coalesce(max(version), 0) FROM channel_playbooks WHERE "
                        "channel_id = %s", (channel_id,))
            version = int(cur.fetchone()[0]) + 1
            cur.execute("INSERT INTO channel_playbooks (channel_id, version, playbook, "
                        "persona_version, created_by) VALUES (%s, %s, %s, %s, %s)",
                        (channel_id, version, json.dumps(pb), p.get("version"), user_id))
    return {**pb, "version": version}
