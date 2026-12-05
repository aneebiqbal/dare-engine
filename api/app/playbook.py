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

PLAYBOOK_VERSION = "creative-playbook-2"   # bump with docs/creative-playbook.md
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

# Editable creative DNA. The default is a proposal for a technology channel.
# A channel replaces any field by storing ``creative_dna`` on the creator
# profile or on ``persona``. Unset fields keep the default. It is not a claim
# that every channel uses this identity.
DEFAULT_CREATIVE_DNA = {
    "identity": "Making technology unexpectedly entertaining",
    "personality": (
        "curious", "humorous", "playful", "inventive", "surprising",
        "intelligent-but-accessible", "visual", "human",
    ),
    "subject": "technology",
    "why_watch": ("entertainment", "discovery", "useful transformation"),
    "accessibility": "A non-expert can understand the sentence and still learn something real",
}

# Invention mechanisms. ``humor`` and ``visual`` match the lab's score weights.
# Ids stay stable so a stored candidate still names a known mechanism.
CREATIVE_MECHANISMS = (
    ("unexpected_combination", "two unrelated things combined into one video", False, False),
    ("role_reversal", "the viewer, the tool or the creator swaps places", True, False),
    ("absurd_constraint", "one ridiculous rule the video must obey", True, False),
    ("before_after_transformation", "a visible before turned into an after", False, True),
    ("funny_misunderstanding", "someone reasonable reads a situation wrong", True, False),
    ("simple_invention", "a small useful thing built from what is at hand", False, True),
    ("playful_challenge", "a game with a win condition the viewer watches", True, False),
    ("technology_behaving_unexpectedly", "a tool does something its own docs deny", True, False),
    ("everyday_frustration", "a small daily annoyance made the subject", False, False),
    ("hidden_discovery", "something plain hiding in plain sight is revealed", False, True),
    ("surprising_explanation", "a counter-intuitive cause is traced and shown", False, True),
    ("unexpected_ending", "the payoff lands somewhere the setup did not point", True, True),
    ("myth_testing", "a common belief is put on camera and proven or broken", False, True),
    ("free_vs_paid_showdown", "the free tool and the paid tool face the same task", False, True),
    ("internet_investigation", "a viral claim or forgotten tech is chased to a real answer", False, True),
    ("personal_experience", "the creator's own attempt becomes the evidence on screen", True, False),
)
_MECHANISM_PHRASE = re.compile(
    r"\b(?:unexpected combinations?|role reversals?|absurd constraints?|"
    r"funny misunderstandings?|misunderstands?|misreads?|"
    r"simple inventions?|behaving unexpectedly|everyday frustrations?|"
    r"hidden discover(?:y|ies)|surprising explanations?|unexpected endings?|"
    r"before and after|before-and-after|myth tests?|myth testing|"
    r"free vs paid|free versus paid|internet investigations?|"
    r"personal experiences?)\b",
    re.I,
)


def _dna_list(value, fallback: tuple[str, ...]) -> list[str]:
    if isinstance(value, str):
        parts = [part.strip() for part in value.split(",") if part.strip()]
    elif isinstance(value, (list, tuple)):
        parts = [str(part).strip() for part in value if str(part).strip()]
    else:
        parts = []
    return parts[:12] or list(fallback)


def creative_dna(creator: dict | None = None) -> dict:
    """The channel's creative DNA, or the default proposal when unset."""
    base = {
        "identity": DEFAULT_CREATIVE_DNA["identity"],
        "personality": list(DEFAULT_CREATIVE_DNA["personality"]),
        "subject": DEFAULT_CREATIVE_DNA["subject"],
        "why_watch": list(DEFAULT_CREATIVE_DNA["why_watch"]),
        "accessibility": DEFAULT_CREATIVE_DNA["accessibility"],
    }
    raw: dict = {}
    if isinstance(creator, dict):
        direct = creator.get("creative_dna")
        if isinstance(direct, dict):
            raw.update(direct)
        persona = creator.get("persona")
        if isinstance(persona, dict) and isinstance(persona.get("creative_dna"), dict):
            raw.update(persona["creative_dna"])
    for key in ("identity", "subject", "accessibility"):
        value = raw.get(key)
        if isinstance(value, str):
            text = " ".join(value.split())
            if text:
                base[key] = text[:180]
    if "personality" in raw:
        base["personality"] = _dna_list(
            raw.get("personality"), DEFAULT_CREATIVE_DNA["personality"])
    if "why_watch" in raw:
        base["why_watch"] = _dna_list(
            raw.get("why_watch"), DEFAULT_CREATIVE_DNA["why_watch"])
    return base


def dna_line(dna: dict | None = None) -> str:
    """One prompt line. A channel override replaces only the fields it sets."""
    dna = dna or creative_dna(None)
    subject = str(dna["subject"])
    if subject[:1].islower():
        subject = subject[:1].upper() + subject[1:]
    access = str(dna["accessibility"]).rstrip(".")
    return (
        f"Channel creative DNA, editable. {dna['identity']}. "
        f"Personality is {', '.join(dna['personality'])}. "
        f"{subject} is the subject. "
        f"People watch for {', '.join(dna['why_watch'])}. {access}."
    )


_MECHANISM_WORDS = {
    mid: [w for w in re.split(r"[_\s]+", mid) if len(w) > 3]
    for mid, *_rest in CREATIVE_MECHANISMS
}


def mechanism_id(text: str) -> str | None:
    """The known mechanism id a model-written value names, or None.

    The generation contract asks for an id, but a model that writes prose must
    still be readable: an exact id wins, then the distinctive words of an id.
    Unknown text returns None, which simply means "not deduplicable" — never a
    wrong match.
    """
    raw = (text or "").strip().lower().replace("-", "_")
    if not raw:
        return None
    for mid, *_rest in CREATIVE_MECHANISMS:
        if raw in (mid, mid.replace("_", " ")) or raw.replace(" ", "_") == mid:
            return mid
    for mid, words in _MECHANISM_WORDS.items():
        if words and all(w in raw for w in words):
            return mid
    return None


def mechanism_named(text: str) -> bool:
    """True when the text names a creative mechanism, not a subject alone."""
    return bool(_MECHANISM_PHRASE.search(text or ""))


# Archetypes Breakthrough Pulse and similar tech-entertainment channels should
# lead with before generic news, listicles or dense tutorials.
PREFERRED_ENTERTAINMENT_ARCHETYPES = frozenset({
    "USEFUL_EXPERIMENT", "FAILURE_INVESTIGATION", "COUNTERINTUITIVE_EXPLANATION",
    "HIDDEN_DISCOVERY", "PRACTICAL_SOLUTION", "TRANSFORMATION",
    "UNEXPECTED_CONNECTION", "UNANSWERED_QUESTION",
})

GENERIC_ENTERTAINMENT_DEFECTS = frozenset({
    "LISTICLE", "GENERIC_TUTORIAL", "NEWS_AS_TITLE", "BORING_SUMMARY",
    "RESTATED_SOURCE", "ARTICLE_RECOMMENDATION", "TECHNICAL_EXPLANATION",
})


def is_tech_entertainment_channel(creator: dict | None) -> bool:
    """Named Breakthrough Pulse or DNA that is technology for entertainment."""
    if not isinstance(creator, dict):
        return False
    name = " ".join(str(creator.get("name") or "").casefold().split())
    if name == "breakthrough pulse":
        return True
    dna = creative_dna(creator)
    why = " ".join(str(x).lower() for x in (dna.get("why_watch") or []))
    identity = str(dna.get("identity") or "").lower()
    subject = str(dna.get("subject") or "").lower()
    if "technolog" in subject and (
            "entertainment" in why or "entertaining" in identity):
        return True
    return False


def allows_generic_packaging(candidate: dict, steer: dict | None = None) -> bool:
    """Creator explicitly asked for news, listicles or a tutorial walkthrough."""
    steer = steer or {}
    if candidate.get("allow_generic_packaging"):
        return True
    text = " ".join(str(x).lower() for x in (
        steer.get("note"), steer.get("prompt"),
        *steer.get("live_instructions", []),
        *steer.get("feedback", [])) if x)
    return bool(re.search(
        r"\b(news recap|roundup|listicle|top \d+|tutorial|walkthrough|deep dive|"
        r"explainer|guide)\b",
        text,
    ))


def entertainment_format_penalty(candidate: dict, creator: dict | None = None,
                                 *, defects: set[str] | None = None,
                                 steer: dict | None = None) -> int:
    """Points to subtract on opportunity slates for generic tech packaging."""
    if not is_tech_entertainment_channel(creator):
        return 0
    if allows_generic_packaging(candidate, steer):
        return 0
    from . import creative as _creative

    arch = archetype_of(candidate)
    # Filmable preferred formats (experiments, challenges, comparisons…) keep
    # their score even when soft packaging defects also fire.
    if arch in PREFERRED_ENTERTAINMENT_ARCHETYPES:
        return 0
    codes = defects if defects is not None else set(_creative.defects(candidate))
    entertainment = set(_creative.entertainment_block_codes(candidate))
    penalty = 0
    if codes & GENERIC_ENTERTAINMENT_DEFECTS:
        penalty += 4
    if entertainment & {"TECHNICAL_EXPLANATION", "BORING_SUMMARY", "ARTICLE_RECOMMENDATION"}:
        penalty += 2
    if arch and arch not in PREFERRED_ENTERTAINMENT_ARCHETYPES:
        if arch == "TECHNICAL_BREAKTHROUGH":
            penalty += 3
        else:
            penalty += 2
    return penalty


def mechanism_brief() -> str:
    """The mechanisms as compact prompt lines."""
    return "\n".join(f"- {mid}: {brief}" for mid, brief, *_rest in CREATIVE_MECHANISMS)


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
            "archetypes": ARCHETYPES, "mix_classes": MIX_LABEL,
            "creative_dna": creative_dna(None),
            "mechanisms": [
                {"id": mid, "brief": brief, "humor": humor, "visual": visual}
                for mid, brief, humor, visual in CREATIVE_MECHANISMS
            ]}
