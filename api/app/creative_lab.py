"""Creative Invention Lab: entertaining, original, recordable video concepts.

Round 4 (agent D). The ideas the old ideation produced were technical, news-
shaped and hard to film ("Node.js 26.14.0: Introducing fs.mkstemp()"). The
lab changes the intelligence, not the presentation:

* Six logical specialists share ONE local model runtime, batched into three
  compact structured calls:

  1. ``writers_room``  - Inventor + Comedy Writer + Storyteller pitch 10-14
     short premises, each built on a named creative MECHANISM (role reversal,
     absurd constraint, simple invention, ...) and on a real audience problem.
  2. ``critic_room``   - Audience Strategist + Creative Critic judge every
     premise as a stranger who knows nothing about the topic would, reject
     the boring / predictable / repetitive / impractical / misleading ones and
     say the one exciting sentence in plain words.
  3. ``producer_room`` - Producer + Storyteller + Strategist develop the
     strongest 4-5 into complete idea artifacts (contract #4): hook, humour,
     twist, payoff, what is filmed, effort, resources, three honest title +
     thumbnail combinations and the eight breakout checks, reasoned.

* Everything else is deterministic code: validation, premise-level
  de-duplication (not title wording), mechanism diversity, Research Again
  exclusions, jargon / sensational / invented-outcome gates, selection with
  labelled reasons, packaging checks and formatting.

The lab never fabricates qualification: concepts that do not pass every gate
are delivered only as clearly labelled ``exploratory`` concepts, and an empty
result is reported as such by the caller. No view forecasts, no scores shown
as predictions; the breakout checks are reasoned yes/no answers.

Contracts consumed (all optional, degrade to existing behaviour):
  #1 ``channel_profile.creative_brief(channel_id)``   persona brief
  #2 ``creative_memory.retrieve(channel_id, purpose, topic)``  creative memory
  #3 ``cache["audience_problems"]`` / ``audience_problems.for_run(run_id)``
Contract owned: #4 idea artifact (docs/contracts/round4-D.md).
"""
from __future__ import annotations

import json
import re
import time

from . import creative
from . import playbook
from .ai import run_ai
from .config import settings

LAB_VERSION = "creative-lab-1"

# --- mechanisms -----------------------------------------------------------------
#
# Each mechanism is a reason a stranger clicks that is NOT "learn about X".
# ``archetype`` maps onto the playbook archetype the older gates read (craft vs
# factual evidence rule). ``cap`` bounds how many premises of one pool may use
# it, so the pool cannot collapse into one format (the old "experiment for
# everything" failure). ``comic`` marks mechanisms with built-in humour.

MECHANISMS: dict[str, dict] = {
    "unexpected_combination": {
        "name": "Unexpected combination", "archetype": "UNEXPECTED_CONNECTION",
        "brief": "two things nobody puts together, made to work together",
        "shape": "<everyday thing> meets <the tool>, and it works better or worse than it should",
        "cap": 2, "comic": True},
    "role_reversal": {
        "name": "Role reversal", "archetype": "ACCESSIBLE_DEMONSTRATION",
        "brief": "the usual roles swap: the tool directs the human, the beginner coaches the pro",
        "shape": "<the one who normally follows> is put in charge of <the one who leads>",
        "cap": 2, "comic": True},
    "absurd_constraint": {
        "name": "Absurd constraint", "archetype": "USEFUL_EXPERIMENT",
        "brief": "a ridiculous but honest limit that forces creativity",
        "shape": "doing <normal task> with only <silly limit>",
        "cap": 2, "comic": True},
    "before_after": {
        "name": "Before / after transformation", "archetype": "TRANSFORMATION",
        "brief": "a recognisably bad 'before' turned into a satisfying 'after' on screen",
        "shape": "rescuing <a familiar disaster> into <something people want>",
        "cap": 2, "comic": False},
    "funny_misunderstanding": {
        "name": "Funny misunderstanding", "archetype": "ACCESSIBLE_DEMONSTRATION",
        "brief": "a tool or person takes an instruction too literally, and that reveals how it works",
        "shape": "asking <the tool> for <ordinary thing> and taking its answer literally",
        "cap": 2, "comic": True},
    "simple_invention": {
        "name": "Simple invention", "archetype": "PRACTICAL_SOLUTION",
        "brief": "a small, buildable gadget, shortcut or setup that fixes an everyday annoyance",
        "shape": "building <a tiny thing> that makes <an annoyance> disappear",
        "cap": 2, "comic": False},
    "playful_challenge": {
        "name": "Playful challenge", "archetype": "USEFUL_EXPERIMENT",
        "brief": "a game with clear rules and stakes the viewer can play along with",
        "shape": "can <someone> do <task> before <playful limit>? the viewer guesses along",
        "cap": 2, "comic": True},
    "tech_misbehaves": {
        "name": "Technology behaving unexpectedly", "archetype": "FAILURE_INVESTIGATION",
        "brief": "a tool does something strange or wrong, and we find out why",
        "shape": "<the tool> keeps doing <strange thing>; we chase the reason",
        "cap": 2, "comic": True},
    "everyday_frustration": {
        "name": "Everyday frustration", "archetype": "PRACTICAL_SOLUTION",
        "brief": "a small pain everyone has, dramatised and then defeated",
        "shape": "that moment when <relatable annoyance> - and the fix nobody uses",
        "cap": 2, "comic": True},
    "hidden_discovery": {
        "name": "Hidden discovery", "archetype": "HIDDEN_DISCOVERY",
        "brief": "something hiding in plain sight in a familiar tool, revealed and put to use",
        "shape": "the thing in <familiar tool> almost nobody notices, and what it can do",
        "cap": 2, "comic": False},
    "surprising_explanation": {
        "name": "Surprising explanation", "archetype": "COUNTERINTUITIVE_EXPLANATION",
        "brief": "why something familiar works the way it does, shown with a visual analogy",
        "shape": "why <familiar thing> does <odd thing>, shown with <household object>",
        "cap": 2, "comic": False},
    "unexpected_ending": {
        "name": "Unexpected ending", "archetype": "UNANSWERED_QUESTION",
        "brief": "a story that sets up an obvious ending and lands somewhere else, honestly",
        "shape": "setting out to <obvious goal> and ending up with <something different we find>",
        "cap": 2, "comic": True},
    "honest_experiment": {
        "name": "Honest experiment", "archetype": "USEFUL_EXPERIMENT",
        "brief": "a cheap, one-session test whose answer nobody can guess (use sparingly)",
        "shape": "does <surprising question> hold up? one cheap test on camera",
        "cap": 1, "comic": False},
}
MECHANISM_CODES = tuple(MECHANISMS)

FLAWS = ("none", "boring", "predictable", "too_technical", "impractical",
         "misleading", "repetitive", "unclear", "forced_joke")
VERDICTS = ("strong", "fixable", "reject")
EFFORT_LEVELS = ("easy", "moderate", "hard")
_EFFORT_TO_PLAYBOOK = {"easy": "quick", "moderate": "moderate", "hard": "heavy"}

# The eight breakout questions (contract #4 quality checks). Reasoned yes/no
# answers, never a forecast.
BREAKOUT_CHECKS = (
    ("non_expert_click", "Would someone who knows nothing about the topic click?"),
    ("one_sentence", "Can it be explained in one exciting sentence?"),
    ("thumbnail_curiosity", "Does the thumbnail communicate curiosity at a glance?"),
    ("entertaining_moment", "Is there a genuinely entertaining moment?"),
    ("twist_or_discovery", "Is there a meaningful twist or discovery?"),
    ("recordable", "Can the creator record it without unreasonable difficulty?"),
    ("ending_delivers", "Does the ending deliver what the opening promised?"),
    ("reason_to_share", "Is there a reason to share it?"),
)
CHECK_KEYS = tuple(k for k, _q in BREAKOUT_CHECKS)

POOL_MIN, POOL_MAX = 10, 14
POOL_ASK = 12
SEEDS_MIN, SEEDS_MAX = 4, 6
TARGET_MIN, TARGET_MAX = 4, 5
CRITIC_SHORTLIST = POOL_MAX

# Seconds each call is expected to need on the local 14B (measured on the
# owner's M3 Max while other work shared it: ~15-27 tok/s; the room writes
# ~1.3k tokens, the critic ~0.6k, one developed concept ~0.55k). A call is
# started only when the lab deadline still covers it.
EST_ROOM_SECONDS = 80
EST_CRITIC_SECONDS = 40
EST_DEVELOP_SECONDS_EACH = 30
EST_DEVELOP_BASE = 10

# --- schemas ----------------------------------------------------------------------
#
# Every string carries a maxLength: schema-constrained decoding enforces it,
# so one rambling field can no longer spend the run's clock (the prompt asks
# for about half of each cap, so text normally ends on its own).


def _s(cap: int) -> dict:
    return {"type": "string", "minLength": 1, "maxLength": cap}


_SHORT = {"type": "string", "minLength": 1}


def room_schema(map_mode: bool, count: int = POOL_ASK) -> dict:
    """Writers' room contract. Without an audience problem map the room first
    names 4-6 concrete audience moments ("seeds") from the evidence and every
    premise grows from one seed, so its citation is structural, not a
    sequential id the model attaches."""
    premise = {
        "type": "object", "additionalProperties": False,
        "properties": {
            "seed": _s(12),
            "mechanism": {"type": "string", "enum": list(MECHANISM_CODES)},
            "premise": _s(170),
            "funny_moment": _s(150),
            "twist": _s(150),
            "payoff": _s(130),
            "film": _s(130),
            "effort": {"type": "string", "enum": list(EFFORT_LEVELS)},
        },
        "required": ["seed", "mechanism", "premise", "funny_moment", "twist",
                     "payoff", "film", "effort"],
    }
    props = {"premises": {"type": "array", "minItems": min(count, POOL_MIN),
                          "maxItems": max(count, POOL_MIN) + 2, "items": premise}}
    required = ["premises"]
    if not map_mode:
        props = {"seeds": {
            "type": "array", "minItems": SEEDS_MIN, "maxItems": SEEDS_MAX,
            "items": {"type": "object", "additionalProperties": False,
                      "properties": {"id": _s(6),
                                     "evidence_ids": {"type": "array", "minItems": 1,
                                                      "maxItems": 2, "items": _s(8)},
                                     "who": _s(60), "moment": _s(140)},
                      "required": ["id", "evidence_ids", "who", "moment"]}},
            **props}
        required = ["seeds", "premises"]
    return {"type": "object", "properties": props, "required": required}


ROOM_SCHEMA = room_schema(False)

CRITIC_SCHEMA = {
    "type": "object",
    "properties": {
        "reviews": {
            "type": "array", "minItems": 1, "maxItems": POOL_MAX + 4,
            "items": {
                "type": "object", "additionalProperties": False,
                "properties": {
                    "id": {"type": "integer", "minimum": 1},
                    "rank": {"type": "integer", "minimum": 1},
                    "verdict": {"type": "string", "enum": list(VERDICTS)},
                    "flaw": {"type": "string", "enum": list(FLAWS)},
                    "stranger_pitch": _s(140),
                    "note": _s(110),
                },
                "required": ["id", "rank", "verdict", "flaw", "stranger_pitch", "note"],
            },
        },
    },
    "required": ["reviews"],
}

_CHECK = {"type": "object", "additionalProperties": False,
          "properties": {"ok": {"type": "boolean"}, "why": _s(80)},
          "required": ["ok", "why"]}
_THUMB = {"type": "object", "additionalProperties": False,
          "properties": {"composition": _s(110), "focal_point": _s(60),
                         "contrast": _s(80), "text": {"type": "string", "maxLength": 32},
                         "curiosity": _s(110)},
          "required": ["composition", "focal_point", "contrast", "text", "curiosity"]}
_DEVELOP_ITEM = {
    "type": "object", "additionalProperties": False,
    "properties": {
        "id": {"type": "integer", "minimum": 1},
        "title": _s(72),
        "premise_sentence": _s(180),
        "hook": _s(170),
        "target_audience": _s(110),
        "reason_to_watch": _s(170),
        "original_contribution": _s(170),
        "humor_mechanism": _s(190),
        "twist": _s(170),
        "visual_direction": _s(200),
        "viewer_payoff": _s(170),
        "effort": {"type": "string", "enum": list(EFFORT_LEVELS)},
        "effort_why": _s(110),
        "required_resources": {"type": "array", "minItems": 1, "maxItems": 5,
                               "items": _s(48)},
        "packaging": {"type": "array", "minItems": 3, "maxItems": 3,
                      "items": {"type": "object", "additionalProperties": False,
                                "properties": {"title": _s(72), "thumbnail": _THUMB},
                                "required": ["title", "thumbnail"]}},
        "checks": {"type": "object", "additionalProperties": False,
                   "properties": {k: _CHECK for k in CHECK_KEYS},
                   "required": list(CHECK_KEYS)},
    },
    "required": ["id", "title", "premise_sentence", "hook", "target_audience",
                 "reason_to_watch", "original_contribution", "humor_mechanism",
                 "twist", "visual_direction", "viewer_payoff", "effort", "effort_why",
                 "required_resources", "packaging", "checks"],
}


def develop_schema(count: int) -> dict:
    """Producer contract for exactly ``count`` concepts. Named "candidates" so
    the run's partial-output reader surfaces the first finished concept while
    the others are still being written."""
    count = max(1, int(count))
    return {"type": "object",
            "properties": {"candidates": {"type": "array", "minItems": count,
                                          "maxItems": count, "items": _DEVELOP_ITEM}},
            "required": ["candidates"]}


DEVELOP_SCHEMA = develop_schema(TARGET_MAX)

# --- prompts ----------------------------------------------------------------------

ROOM_SYSTEM = (
    "You are the writers' room of one YouTube channel: an INVENTOR (unconventional "
    "premises, simple useful inventions), a COMEDY WRITER (relatable humour, absurd "
    "contrasts, visual jokes that grow out of the situation - never a joke pasted "
    "on) and a STORYTELLER (setup, escalation, payoff). You pitch short video "
    "premises that a curious stranger who knows nothing about the topic would "
    "click and enjoy. Technology is the subject; entertainment, discovery and a "
    "useful transformation are why people watch. Plain words. Never invent facts, "
    "numbers, quotes, results or reactions: what nobody has filmed yet is what we "
    "will try, not what happened. Return JSON only."
)

CRITIC_SYSTEM = (
    "You are the channel's AUDIENCE STRATEGIST and a tough CREATIVE CRITIC. You "
    "protect viewers from boring, predictable, repetitive, impractical, "
    "over-technical or misleading videos. Judge every premise as a stranger "
    "scrolling YouTube who knows nothing about the topic. Be strict and "
    "comparative: most pitches are average. Return JSON only."
)

DEVELOP_SYSTEM = (
    "You are the PRODUCER and head writer of this channel, with the storyteller "
    "and the audience strategist at the table. You turn chosen premises into "
    "complete, honest, recordable video concepts: what is filmed, where the laugh "
    "is, the twist, the payoff, and three honest title + thumbnail combinations. "
    "You never invent results, reactions, numbers, quotes or personal history; a "
    "result nobody has filmed yet is a question the video answers. Packaging "
    "never promises more than the video delivers. Return JSON only."
)

_ROOM_RULES = (
    "RULES:\n"
    "- premise: ONE first-person sentence ('I', 'my'), at most 22 words, with a "
    "concrete object or person and an action. Say what HAPPENS in the video, not "
    "what it teaches. A stranger must get it instantly.\n"
    "- funny_moment: the exact gag the viewer SEES (an object, a face, a screen) - "
    "never 'the absurdity of' or 'funny reactions'.\n"
    "- twist: the turn that flips the expectation, written as a possibility "
    "('might', 'could', 'turns out to need') - never just 'it works'.\n"
    "- payoff: what the viewer sees or takes away at the end. film: what the "
    "camera literally shows.\n"
    "- Not a tutorial, not news, not a feature list, not a review, not 'X vs Y' "
    "(only honest_experiment may test something, at most once).\n"
    "- No version numbers, no product release as the idea, at most one technical "
    "word (one a stranger knows).\n"
    "- Recordable by one person in one or two sessions with a computer, a phone "
    "and things from home. No travel, crowds, paid actors or weeks-long tests.\n"
    "- Pick the mechanism that fits each seed best; use at least seven different "
    "mechanisms; vary the mood (silly, satisfying, surprising, wholesome).\n"
    "BORING (never like this): 'Node.js 26: the new fs.mkstemp() explained' (news + "
    "tutorial); 'I tried AI editing vs manual editing for 10 hours' (forced, "
    "expensive comparison); 'Top 5 hidden features of <app>' (listicle); 'Building a "
    "gadget to hold video clips' (a problem nobody has).\n"
    "SPECIFIC ENOUGH (other subjects, do not copy): 'I let my smart speaker plan "
    "dinner and follow every instruction literally, even \"add a pinch of chaos\"'; "
    "'I fix my neighbour's wobbly table using only what is in the recycling bin'.\n"
)


def _rotation(seed_text: str) -> int:
    return sum(ord(ch) for ch in seed_text or "") % len(MECHANISM_CODES)


def mechanism_brief(exclude_first: list[str] | None = None, rotate: int = 0) -> str:
    """Compact mechanism menu (~260 tokens). Mechanisms the channel already
    used for this topic are listed last and marked, so a new run leads with
    the unused ones."""
    used = [m for m in (exclude_first or []) if m in MECHANISMS]
    base = list(MECHANISM_CODES)
    if rotate:
        # A different starting point per topic/run: the local model tends to
        # walk a menu top to bottom, one premise per line.
        base = base[rotate % len(base):] + base[:rotate % len(base)]
    order = [m for m in base if m not in used] + used
    lines = []
    for code in order:
        m = MECHANISMS[code]
        mark = "  (already used by earlier ideas: only with a new problem)" if code in used else ""
        lines.append(f"  {code}: {m['brief']} - shape: {m['shape']}{mark}")
    return "\n".join(lines)


# --- context: persona (#1), memory (#2), audience problems (#3) ---------------------

def _binding(provenance: dict | None, field: str) -> bool:
    return (provenance or {}).get(field) in ("confirmed", "approved", "edited")


def persona_lines(channel_id: str | None, creator: dict | None,
                  topic: dict | None) -> tuple[str, dict]:
    """The persona block of the prompts and what it rests on.

    Contract #1 (``channel_profile.creative_brief``) when available; inferred
    fields are sent as hints, confirmed/approved/edited ones as binding.
    Falls back to the run's creator context."""
    brief = None
    if channel_id:
        try:
            from . import channel_profile as _cp

            brief = _cp.creative_brief(str(channel_id))
        except (ImportError, AttributeError, KeyError, TypeError, ValueError):
            brief = None
        except Exception:  # noqa: BLE001 - a persona read never blocks ideation
            brief = None
    lines: list[str] = []
    meta = {"source": "creative_brief" if isinstance(brief, dict) and brief else "creator_context"}
    if isinstance(brief, dict) and brief:
        prov = brief.get("provenance") if isinstance(brief.get("provenance"), dict) else {}

        def add(label, field, limit=3):
            value = brief.get(field)
            if isinstance(value, list):
                parts = []
                for v in value[:limit]:
                    if isinstance(v, dict):
                        v = v.get("name") or v.get("mechanism") or json.dumps(v)[:80]
                    parts.append(str(v))
                value = "; ".join(p for p in parts if p.strip())
            value = " ".join(str(value or "").split())[:220]
            if value:
                tag = "" if _binding(prov, field) else " (hint)"
                lines.append(f"{label}{tag}: {value}")

        add("Channel identity", "identity")
        add("Positioning", "positioning")
        add("Audience", "audience_segments")
        add("Personality", "personality", 6)
        add("Humour style", "humor_style")
        add("Storytelling", "storytelling")
        add("Signature formats", "formats")
        add("Can film with", "production_capabilities", 5)
        add("Interests", "interests", 6)
        add("Never do", "dislikes", 5)
        add("Boundaries", "boundaries", 5)
        add("Duration", "preferred_duration")
        add("Narration", "narration_style")
        meta["version"] = brief.get("version")
    else:
        creator = creator or {}

        def text(value):
            if isinstance(value, dict):
                value = value.get("value", value)
            if isinstance(value, (list, tuple)):
                value = ", ".join(str(v) for v in value if str(v).strip())
            if isinstance(value, dict):
                value = ", ".join(f"{k}: {v}" for k, v in value.items())
            return " ".join(str(value or "").split())[:220]

        for label, key in (("Channel niche", "niche"), ("Audience", "audience"),
                           ("Interests", "interests"), ("Expertise", "expertise"),
                           ("Point of view", "point_of_view"),
                           ("Can film with", "production_resources"),
                           ("Equipment", "equipment"), ("Formats", "preferred_formats"),
                           ("Never do", "avoid_topics"), ("Exclusions", "exclusions")):
            value = text(creator.get(key))
            if value:
                lines.append(f"{label}: {value}")
        context = text(creator.get("channel_context_brief"))
        if context:
            lines.append(context[:400])
    if not lines:
        lines.append(f"Channel about {(topic or {}).get('name') or 'technology'}; "
                     "no persona recorded yet (keep it broad and friendly).")
    return "\n".join(lines[:16]), meta


def memory_notes(channel_id: str | None, topic: dict | None,
                 steer: dict | None = None) -> tuple[list[str], list[str]]:
    """(lean_toward, avoid) lines from creative memory (contract #2), plus the
    run's own explicit feedback steer. Bounded; never invented."""
    lean: list[str] = []
    avoid: list[str] = []
    if channel_id:
        try:
            from . import creative_memory as _cm

            items = _cm.retrieve(str(channel_id), "ideation",
                                 topic=(topic or {}).get("name"), limit=8) or []
        except (ImportError, AttributeError, KeyError, TypeError, ValueError):
            items = []
        except Exception:  # noqa: BLE001 - memory is an enrichment
            items = []
        for item in items:
            if not isinstance(item, dict):
                continue
            text = " ".join(str(item.get("text") or "").split())[:160]
            if not text:
                continue
            kind = item.get("kind")
            if kind in ("rejected_pattern",):
                avoid.append(text)
            elif kind in ("liked_pattern", "preference", "production_note",
                          "audience_question", "open_opportunity"):
                lean.append(text)
    steer = steer or {}
    feedback_words = {
        "too_generic": "be more specific and surprising",
        "too_technical": "use fewer technical words",
        "not_original": "take a direction nobody has filmed",
        "too_difficult": "make it easier to record",
    }
    for code in steer.get("feedback") or []:
        if code in feedback_words:
            lean.append(feedback_words[code])
    if steer.get("note"):
        lean.append(str(steer["note"])[:200])
    for line in steer.get("live_instructions") or []:
        lean.append(str(line)[:200])
    for row in (steer.get("rejected") or [])[:6]:
        title = (row.get("title") if isinstance(row, dict) else str(row)) or ""
        reason = row.get("reason") if isinstance(row, dict) else None
        if title:
            avoid.append(f"rejected: '{title[:90]}'" + (f" ({reason})" if reason else ""))
    return lean[:8], avoid[:8]


_PROBLEM_KINDS = ("frustration", "confusion", "slow_task", "expensive_tool",
                  "outdated_tutorial", "misunderstood_feature", "repetitive_task",
                  "unusual_problem")


def audience_problems(run_id: str | None, cache: dict | None) -> list[dict]:
    """The audience problem map (contract #3): the run cache first, then the
    persisted map. Empty means "no evidence"; nothing is invented here."""
    problems = (cache or {}).get("audience_problems")
    if not isinstance(problems, list) or not problems:
        problems = []
        if run_id:
            try:
                from . import audience_problems as _ap

                problems = _ap.for_run(str(run_id)) or []
            except (ImportError, AttributeError, KeyError, TypeError, ValueError):
                problems = []
            except Exception:  # noqa: BLE001 - optional enrichment
                problems = []
    out = []
    for i, p in enumerate(problems):
        if not isinstance(p, dict) or not str(p.get("problem") or "").strip():
            continue
        out.append({
            "id": str(p.get("id") or f"p{i + 1}"),
            "problem": " ".join(str(p.get("problem")).split())[:200],
            "who": " ".join(str(p.get("who") or "").split())[:80],
            "kind": p.get("kind") if p.get("kind") in _PROBLEM_KINDS else None,
            "quote": " ".join(str(p.get("quote") or "").split())[:200],
            "evidence_ids": [str(e) for e in (p.get("evidence_ids") or [])][:4],
            "signals": p.get("signals") if isinstance(p.get("signals"), dict) else {},
            "opportunity": " ".join(str(p.get("opportunity") or "").split())[:160],
        })
    return out[:12]


def _problem_evidence(problem: dict, labelled: list[dict]) -> list[str]:
    """Labelled evidence ids (e1..) a problem rests on. Its own ids are used
    when they are labelled ids; otherwise matched on URL / fingerprint."""
    by_id = {item["id"]: item for item in labelled}
    out = [e for e in problem.get("evidence_ids") or [] if e in by_id]
    if out:
        return out
    wanted = {str(e).strip().lower() for e in problem.get("evidence_ids") or []}
    for item in labelled:
        keys = {str(item.get("url") or "").lower(), str(item.get("fingerprint") or "").lower(),
                str(item.get("evidence_id") or "").lower()}
        if wanted & keys:
            out.append(item["id"])
    return out


def problem_block(problems: list[dict], labelled: list[dict]) -> str:
    """The audience-problem section of the room prompt. Falls back to the
    evidence itself (titles and short summaries) when no map exists."""
    if problems:
        rows = []
        for p in problems:
            ev = _problem_evidence(p, labelled)
            sig = p.get("signals") or {}
            mentions = sig.get("mentions")
            rows.append(
                f"  {p['id']} [{p.get('kind') or 'problem'}] {p['problem']}"
                + (f" - who: {p['who']}" if p.get("who") else "")
                + (f" - \"{p['quote'][:140]}\"" if p.get("quote") else "")
                + (f" ({mentions} mentions)" if mentions else "")
                + (f" evidence: {', '.join(ev)}" if ev else ""))
        return ("REAL AUDIENCE PROBLEMS (from real posts and videos). Every premise "
                "names ONE of these ids as its seed:\n" + "\n".join(rows) + "\n")
    shown = [{"id": i["id"], "kind": i.get("authority"), "title": i["title"][:120],
              "summary": (i.get("summary") or "")[:110]}
             for i in labelled]
    return ("WHAT REAL PEOPLE POST, WATCH AND ASK (real evidence; no audience problem "
            "map yet):\n" + json.dumps(shown, ensure_ascii=False) + "\n"
            "FIRST write 4-6 seeds: each a concrete, relatable moment real people "
            "have with this topic, read from 1-2 evidence items (id s1, s2, ...; who; "
            "moment in plain words, e.g. 'staring at an export bar stuck at 99%'). "
            "Skip items that say nothing about people. THEN every premise names ONE "
            "seed id.\n")


# --- deterministic checks ----------------------------------------------------------

_VERSION = re.compile(r"\b[vV]?\d+\.\d+(?:\.\d+)?\b")
_CODEY = re.compile(r"[A-Za-z_]+\(\)|\b\w+\.(?:js|py|ts|json|yaml|exe)\b|--[a-z]|`")
_CAMEL = re.compile(r"\b[a-z]+[A-Z][A-Za-z]+\b")
_ACRONYM = re.compile(r"\b[A-Z]{2,6}s?\b")
_PLAIN_ACRONYMS = {"AI", "TV", "PC", "USB", "GPS", "DIY", "OK", "YOUTUBE", "UK", "US",
                   "TIKTOK", "VR", "AR", "4K", "HD", "LED", "DJ", "SD"}
_JARGON = re.compile(
    r"\b(?:api|sdk|cli|latency|codec|bitrate|lut|luts|node graph|kernel|refactor\w*|"
    r"deploy\w*|middleware|framework|endpoint|regex|compil\w+|runtime|dependenc\w+|"
    r"repo(?:sitory)?|subprocess|async|thread(?:ing|s)?|throughput|benchmark\w*|"
    r"inference|token(?:s|izer)?|quantiz\w+|parameters?|vram|gpu|cpu|ram|"
    r"chroma|keyframe\w*|interpolat\w+|proxy|proxies|transcod\w+|render queue|"
    r"color space|gamut|lts|changelog|release notes|ci/cd|pipeline|docker|kubernetes)\b",
    re.I,
)
_SENSATIONAL = re.compile(
    r"\b(?:you won.?t believe|shocking|insane|mind[- ]?blowing|nobody tells you|"
    r"this changes everything|the truth about|destroy\w*|gone wrong|"
    r"secret they|exposed|must see|literally (?:dying|insane))\b|!{2,}",
    re.I,
)
# Packaging words that make every title read the same (seen in the first real
# lab run: "Foot-Controlled Magic", "A One-Handed Adventure", "The Ultimate…").
_CLICHE = re.compile(
    r"\b(?:magic(?:al)?|adventure|epic|ultimate|game[- ]?changer|revolutioni[sz]\w*|"
    r"unleash\w*|unlock\w*|journey|hacks?|next level|like a pro|masterclass)\b",
    re.I,
)
# A measured result in a premise ("I cut my export time in half"): only a
# measurement or a past-tense finding counts; "I have to cut to a new clip"
# is a plan, not an outcome.
_PREMISE_OUTCOME = re.compile(
    r"\b(?:in half|by half|twice as (?:fast|quick|good)|\d+\s*(?:x faster|"
    r"times faster))\b|\b(?:i|we) (?:proved|discovered that|found out that|found that|"
    r"measured that)\b",
    re.I,
)
_LEARN_PAYOFF = re.compile(r"^\s*(?:you'?ll |viewers? )?(?:learn|understand|discover|know)\b", re.I)
_GENERIC_FUNNY = re.compile(
    r"^\s*(?:funny|hilarious|humou?rous|comedic|jokes?|lighthearted|light-hearted)"
    r"(?: moments?| reactions?| commentary| tone| bits?)?\.?\s*$",
    re.I,
)
_VISUAL_WORDS = re.compile(
    r"\b(?:screen|split|hands?|desk|close-?up|timer|clock|props?|phone|laptop|"
    r"keyboard|mouse|face|reaction|overlay|before|after|side by side|zoom|"
    r"sticky notes?|paper|whiteboard|cardboard|cup|mug|cat|dog|kitchen|room|"
    r"monitor|webcam|tripod|lamp|box)\b",
    re.I,
)


def jargon_terms(text: str) -> list[str]:
    """Technical words a stranger would not know, found in ``text``."""
    text = text or ""
    found = [m.group(0) for m in _VERSION.finditer(text)]
    found += [m.group(0) for m in _CODEY.finditer(text)]
    found += [m.group(0) for m in _CAMEL.finditer(text)]
    found += [m.group(0) for m in _ACRONYM.finditer(text)
              if m.group(0).upper().rstrip("S") not in _PLAIN_ACRONYMS
              and m.group(0).upper() not in _PLAIN_ACRONYMS]
    found += [m.group(0) for m in _JARGON.finditer(text)]
    return list(dict.fromkeys(found))


def _words(text: str) -> int:
    return len(re.findall(r"[^\W_]+(?:['’][^\W_]+)?", text or ""))


def _clean(value, limit: int = 400) -> str:
    return " ".join(str(value or "").split())[:limit]


def _premise_as_candidate(p: dict) -> dict:
    """A premise in the shape the concept-similarity and outcome checks read.

    The idea is what is compared: the premise, its gag and twist, its payoff.
    Staging ("desk camera and screen recording") and the audience problem are
    left out on purpose: every premise is filmed at the same desk, and two
    different ideas about one real problem are exactly what the room is for."""
    return {
        "title": p.get("premise") or "",
        "angle": p.get("premise") or "",
        "concept": {
            "premise": p.get("premise") or "",
            "demonstration": " ".join(x for x in (p.get("funny_moment"), p.get("twist")) if x),
            "visible_result": p.get("payoff") or "",
            "experiment_status": "PROPOSED_EXPERIMENT",
        },
        "promise": p.get("payoff") or "",
        "evidence_refs": [],
    }


def _idea_view(item: dict) -> dict:
    """What two ideas are compared on: a raw premise, a developed lab concept
    (premise sentence, gag, twist, payoff - not its staging) or an older
    stored concept as it is."""
    concept = item.get("concept") if isinstance(item.get("concept"), dict) else None
    if concept is None:
        return _premise_as_candidate(item)
    if concept.get("lab_version"):
        return _premise_as_candidate({
            "premise": concept.get("premise_sentence") or concept.get("premise"),
            "funny_moment": concept.get("humor_mechanism"),
            "twist": concept.get("twist"),
            "payoff": concept.get("viewer_payoff")})
    return item


def premise_findings(p: dict) -> list[dict]:
    """Deterministic problems with one premise, each with a code and reason."""
    out = []

    def add(code, reason, hard=False):
        out.append({"code": code, "reason": reason, "hard": hard})

    premise = p.get("premise") or ""
    words = _words(premise)
    if words < 6:
        add("UNCLEAR_PREMISE", f"the premise is {words} words: not an idea yet", hard=True)
    elif words > 30:
        add("UNCLEAR_PREMISE", f"the premise needs {words} words; one exciting "
                               "sentence is under ~22")
    jargon = jargon_terms(premise)
    if len(jargon) >= 2:
        add("TOO_TECHNICAL", f"a stranger would stumble on: {', '.join(jargon[:4])}")
    if _VERSION.search(premise):
        add("NEWS_AS_PREMISE", f"a version number ('{_VERSION.search(premise).group(0)}') "
                               "is news, not an idea", hard=True)
    generic = creative.GENERIC_TITLE.search(premise)
    if generic:
        # "explained" / "the truth about" inside an honest sentence is a soft
        # signal; tutorial and listicle packaging is a hard one.
        soft = generic.group(0).lower() in ("explained", "highlight", "showcase")
        add("GENERIC_PREMISE", f"generic packaging: '{generic.group(0)}'", hard=not soft)
    if _SENSATIONAL.search(premise):
        add("SENSATIONAL", f"sensational wording: '{_SENSATIONAL.search(premise).group(0)}'")
    # The premise is checked as a premise (hedges allowed, present tense is a
    # plan), not with the stricter title rule; the developed title still is.
    asserted = [a[1] for a in creative.outcome_assertions({**_premise_as_candidate(p), "title": ""})]
    measured = _PREMISE_OUTCOME.search(premise)
    if measured:
        asserted.append(measured.group(0))
    if asserted:
        add("INVENTED_OUTCOME", f"states a result nobody filmed: '{asserted[0]}'", hard=True)
    if _GENERIC_FUNNY.match(p.get("funny_moment") or "") or _words(p.get("funny_moment")) < 4:
        add("NO_REAL_MOMENT", "the funny moment is a label, not a moment")
    if _LEARN_PAYOFF.match(p.get("payoff") or ""):
        add("WEAK_PAYOFF", "the payoff is 'you learn', not something the viewer sees or gets")
    film = " ".join(str(x) for x in (p.get("film"), premise) if x)
    heavy = playbook._HEAVY_WORK.search(film)
    if heavy:
        add("HARD_TO_PRODUCE", f"needs more than one session or resources ('{heavy.group(0)}')")
    if not p.get("evidence_ids"):
        add("UNGROUNDED", "cites no real problem or evidence", hard=True)
    return out


def similar_premises(a: dict, b: dict, topic: str | None = None) -> dict:
    """Premise-level similarity of two premises (or a premise and an earlier
    concept), never their titles alone. A labelled heuristic.

    Two premises filmed the same way at the same desk share their staging
    words; that alone is not the same idea. ``same_direction`` therefore also
    needs the premises themselves to overlap, unless the whole concept is a
    near copy (similarity >= 0.6)."""
    sim = creative.concept_similarity(_idea_view(a), _idea_view(b), topic=topic)
    premise = sim["fields"].get("premise")
    if sim["same_direction"] and sim["similarity"] < 0.6 and (premise is not None
                                                              and premise < 0.3):
        sim = {**sim, "same_direction": False,
               "reasons": sim["reasons"] + ["premises differ; only the staging overlaps"]}
    return sim


def normalize_seeds(raw: list[dict] | None, labelled: list[dict]) -> list[dict]:
    """Seeds the room read from the evidence: each a concrete audience moment
    resting on 1-2 evidence ids that exist. A seed citing nothing known is
    dropped, and so is every premise built on it."""
    known = {item["id"] for item in labelled}
    out = []
    for i, r in enumerate(raw or []):
        if not isinstance(r, dict):
            continue
        ev = [e for e in (r.get("evidence_ids") or []) if e in known]
        moment = _clean(r.get("moment"), 200)
        if not ev or not moment:
            continue
        out.append({"id": _clean(r.get("id"), 12) or f"s{i + 1}", "evidence_ids": ev[:2],
                    "who": _clean(r.get("who"), 80), "problem": moment,
                    "source": "evidence_seed"})
    return out


def normalize_premises(raw: list[dict], labelled: list[dict],
                       problems: list[dict], seeds: list[dict] | None = None) -> list[dict]:
    """Model premises cleaned and grounded. A premise inherits the evidence of
    the seed or audience problem it names, so its citation is structural. A
    premise naming nothing known is dropped (its grounding cannot be shown)."""
    known = {item["id"]: item for item in labelled}
    by_problem = {p["id"]: p for p in problems}
    by_seed = {s["id"]: s for s in seeds or []}
    out = []
    for r in raw or []:
        if not isinstance(r, dict):
            continue
        mechanism = str(r.get("mechanism") or "").strip()
        if mechanism not in MECHANISMS:
            continue
        seed_id = _clean(r.get("seed") or r.get("problem_id"), 40)
        p = {
            "mechanism": mechanism,
            "premise": _clean(r.get("premise"), 300),
            "problem": _clean(r.get("problem"), 240),
            "problem_id": None,
            "seed": None,
            "funny_moment": _clean(r.get("funny_moment"), 240),
            "twist": _clean(r.get("twist"), 240),
            "payoff": _clean(r.get("payoff"), 240),
            "film": _clean(r.get("film"), 240),
            "effort": r.get("effort") if r.get("effort") in EFFORT_LEVELS else "moderate",
        }
        cited: list[str] = []
        if seed_id in by_problem:
            problem = by_problem[seed_id]
            p["problem_id"] = seed_id
            p["problem"] = p["problem"] or problem["problem"]
            cited = _problem_evidence(problem, labelled)
        elif seed_id in by_seed:
            seed = by_seed[seed_id]
            p["seed"] = seed_id
            p["problem"] = seed["problem"]
            p["who"] = seed.get("who")
            cited = list(seed["evidence_ids"])
        # A model that also lists evidence ids directly (older contract) adds them.
        cited += [e for e in (r.get("evidence_ids") or []) if e in known]
        p["evidence_ids"] = list(dict.fromkeys(cited))[:3]
        p["evidence_refs"] = [
            {"id": e, "title": known[e].get("title"), "url": known[e].get("url"),
             "provider": known[e].get("provider"), "authority": known[e].get("authority"),
             "published_at": known[e].get("published_at"),
             "summary": known[e].get("summary")}
            for e in p["evidence_ids"]]
        if not p["premise"]:
            continue
        p["n"] = len(out) + 1
        out.append(p)
    return out


def prior_mechanisms(prior: list[dict] | None) -> list[str]:
    """Mechanisms earlier concepts of this channel already used."""
    out = []
    for item in prior or []:
        concept = item.get("concept") if isinstance(item, dict) and isinstance(
            item.get("concept"), dict) else {}
        mech = concept.get("mechanism")
        if mech in MECHANISMS and mech not in out:
            out.append(mech)
    return out


def screen_pool(pool: list[dict], prior: list[dict] | None,
                topic: str | None) -> tuple[list[dict], list[dict]]:
    """Gate and de-duplicate the premise pool. Returns (kept, rejected rows).

    Order matters only for duplicates: the earlier of two same-direction
    premises is kept. Research Again: a premise that repeats an earlier
    concept of the channel at the premise level is rejected here."""
    kept: list[dict] = []
    rejected: list[dict] = []
    prior = [p for p in (prior or []) if isinstance(p, dict)]
    for p in pool:
        findings = premise_findings(p)
        p["findings"] = findings
        hard = [f for f in findings if f["hard"]]
        if hard:
            rejected.append({"title": p["premise"], "gates": [f["code"] for f in hard],
                             "reasons": [f["reason"] for f in hard], "stage": "lab_premise",
                             "mechanism": p["mechanism"]})
            continue
        dup = None
        for other in kept:
            sim = similar_premises(p, other, topic)
            if sim["same_direction"]:
                dup = ("pool", other["premise"], sim)
                break
        if dup is None and prior:
            direction = creative.is_new_direction(_premise_as_candidate(p), prior, topic)
            if not direction["new_direction"]:
                closest = direction["closest"][0] if direction["closest"] else {}
                dup = ("prior", closest.get("title") or "", closest)
        if dup:
            rejected.append({"title": p["premise"],
                             "gates": ["near_duplicate_premise" if dup[0] == "pool"
                                       else "already_covered"],
                             "reasons": [f"repeats '{dup[1][:100]}' at the premise level "
                                         f"(similarity {dup[2].get('similarity')})"],
                             "stage": "lab_dedupe", "mechanism": p["mechanism"]})
            continue
        kept.append(p)
    return kept, rejected


# --- selection -----------------------------------------------------------------------

def _title_jaccard(a: str, b: str) -> float:
    ta = set(re.findall(r"[a-z0-9]+", (a or "").lower()))
    tb = set(re.findall(r"[a-z0-9]+", (b or "").lower()))
    return len(ta & tb) / len(ta | tb) if ta and tb else 0.0


def _overlap_words(a: str, b: str) -> bool:
    ta = {w for w in re.findall(r"[a-z]{4,}", (a or "").lower())}
    tb = {w for w in re.findall(r"[a-z]{4,}", (b or "").lower())}
    return bool(ta & tb)


def criteria(p: dict, review: dict | None, persona_text: str,
             lean: list[str], avoid: list[str], used_mechanisms: list[str],
             problems: list[dict]) -> dict:
    """Labelled heuristic reading of the selection criteria. Each criterion is
    met (2), partly (1) or not (0) with its reason. Used to ORDER premises, never
    shown as a prediction or a score of success."""
    out: dict[str, tuple[int, str]] = {}
    findings = {f["code"] for f in p.get("findings") or []}
    verdict = (review or {}).get("verdict")
    flaw = (review or {}).get("flaw") or "none"

    novel = p["mechanism"] not in used_mechanisms
    out["originality"] = ((2 if novel and flaw not in ("predictable", "repetitive") else
                           1 if flaw not in ("predictable", "repetitive") else 0),
                          ("a mechanism this channel has not used on the topic" if novel
                           else "the mechanism was used before") +
                          (f"; critic: {flaw}" if flaw in ("predictable", "repetitive") else ""))
    jargon = jargon_terms(p["premise"])
    out["non_expert_appeal"] = ((0 if "TOO_TECHNICAL" in findings or flaw == "too_technical"
                                 else 2 if not jargon else 1),
                                "no technical words" if not jargon else
                                f"technical words: {', '.join(jargon[:3])}")
    words = _words(p["premise"])
    out["clarity"] = ((2 if words <= 22 and flaw != "unclear" else 1 if words <= 30 else 0),
                      f"{words}-word premise" + ("; critic: unclear" if flaw == "unclear" else ""))
    comic = MECHANISMS[p["mechanism"]]["comic"]
    real_moment = "NO_REAL_MOMENT" not in findings
    out["humor_potential"] = ((2 if comic and real_moment and flaw != "forced_joke" else
                               1 if real_moment else 0),
                              ("a situation built for a laugh" if comic else
                               "humour must come from the moment") +
                              ("; critic: forced joke" if flaw == "forced_joke" else ""))
    twist = _words(p.get("twist")) >= 6
    out["curiosity"] = ((2 if twist and verdict == "strong" else 1 if twist else 0),
                        "a twist or open question" if twist else "no real twist")
    visual = len(_VISUAL_WORDS.findall(" ".join([p.get("film") or "", p["premise"]])))
    out["visual_potential"] = ((2 if visual >= 2 else 1 if visual == 1 else 0),
                               f"{visual} concrete visual element(s) named")
    payoff = "WEAK_PAYOFF" not in findings and _words(p.get("payoff")) >= 5
    out["payoff"] = (2 if payoff else 0, "a payoff the viewer sees" if payoff
                     else "payoff is vague")
    ease = {"easy": 2, "moderate": 1, "hard": 0}[p.get("effort") or "moderate"]
    if "HARD_TO_PRODUCE" in findings or flaw == "impractical":
        ease = 0
    out["ease_of_production"] = (ease, f"effort {p.get('effort')}" +
                                 ("; needs more than one session" if
                                  "HARD_TO_PRODUCE" in findings else ""))
    fit = 1
    reasons = []
    if any(_overlap_words(p["premise"] + " " + p["problem"], line) for line in lean):
        fit += 1
        reasons.append("matches what the creator liked")
    if any(_overlap_words(p["premise"], line) for line in avoid):
        fit -= 1
        reasons.append("resembles something the creator rejected")
    if persona_text and _overlap_words(p["premise"] + " " + p["film"], persona_text):
        reasons.append("fits the channel's stated interests")
    out["channel_fit"] = (max(0, min(2, fit)), "; ".join(reasons) or "neutral fit")
    problem = next((x for x in problems if x["id"] == p.get("problem_id")), None)
    authority = {r.get("authority") for r in p.get("evidence_refs") or []}
    if problem:
        out["evidence_quality"] = (2, f"built on audience problem {problem['id']}")
    elif authority & {"social", "video", "official", "authoritative", "news"}:
        out["evidence_quality"] = (1, f"rests on {', '.join(sorted(a for a in authority if a))} evidence")
    else:
        out["evidence_quality"] = (0, "weak evidence")
    return {k: {"level": v[0], "reason": v[1]} for k, v in out.items()}


def selection_order(pool: list[dict], reviews: dict[int, dict], **ctx) -> list[dict]:
    """Premises ordered for development: critic verdict tier first, then the
    labelled criteria, then a mechanism-diversity pass (no mechanism twice in
    the first picks while another one is available)."""
    tier = {"strong": 0, "fixable": 1, None: 1, "reject": 9}
    for p in pool:
        review = reviews.get(p["n"])
        p["review"] = review
        p["criteria"] = criteria(p, review, **ctx)
        p["criteria_total"] = sum(c["level"] for c in p["criteria"].values())
    viable = [p for p in pool if tier.get((p.get("review") or {}).get("verdict"), 1) < 9]

    def rank_bonus(p):
        # The critic's comparative rank (1 = best) weighs as much as the
        # labelled criteria: it is the only signal that compares premises.
        rank = (p.get("review") or {}).get("rank")
        return max(0, 8 - rank) if isinstance(rank, int) and rank > 0 else 0

    viable.sort(key=lambda p: (tier.get((p.get("review") or {}).get("verdict"), 1),
                               -(p["criteria_total"] + rank_bonus(p)), p["n"]))
    picked, rest, seen = [], [], set()
    for p in viable:
        if p["mechanism"] in seen:
            rest.append(p)
        else:
            seen.add(p["mechanism"])
            picked.append(p)
    return picked + rest


# --- developed concepts -> idea artifacts ----------------------------------------------

def _thumb(raw: dict | None) -> tuple[dict, list[str]]:
    raw = raw if isinstance(raw, dict) else {}
    notes = []
    text = _clean(raw.get("text"), 60).strip().strip('"')
    if text and _words(text) > 4:
        notes.append(f"thumbnail text '{text}' is over 4 words; left off")
        text = ""
    if text and _SENSATIONAL.search(text):
        notes.append(f"thumbnail text '{text}' is sensational; left off")
        text = ""
    return {
        "composition": _clean(raw.get("composition"), 200),
        "focal_point": _clean(raw.get("focal_point"), 160),
        "contrast": _clean(raw.get("contrast"), 160),
        "text": text or None,
        "curiosity": _clean(raw.get("curiosity"), 200),
    }, notes


def packaging_findings(packaging: list[dict], premise: str,
                       status: str = "PROPOSED_EXPERIMENT") -> tuple[list[dict], list[str], list[str]]:
    """(kept options, defect codes, notes). Honest, distinct and complete:
    an option that is sensational, asserts an unfilmed result or names nothing
    from the premise is removed; fewer than three left is a defect."""
    kept, notes = [], []
    for option in packaging or []:
        if not isinstance(option, dict):
            continue
        title = _clean(option.get("title"), 120)
        thumb, tnotes = _thumb(option.get("thumbnail"))
        notes += tnotes
        if not title:
            continue
        if _SENSATIONAL.search(title):
            notes.append(f"dropped title '{title}': sensational wording")
            continue
        cliche = _CLICHE.search(title) or creative.GENERIC_TITLE.search(title)
        if cliche:
            notes.append(f"dropped title '{title}': clichéd packaging ('{cliche.group(0)}')")
            continue
        asserted = creative._ASSERTS_OUTCOME.search(title)
        if asserted and status not in creative.OUTCOME_SUPPORTED:
            notes.append(f"dropped title '{title}': states a result nobody filmed "
                         f"('{asserted.group(0)}')")
            continue
        if not (thumb["composition"] and thumb["focal_point"] and thumb["curiosity"]):
            notes.append(f"title '{title}' has an incomplete thumbnail")
            continue
        if any(_title_jaccard(title, k["title"]) >= 0.7 for k in kept):
            notes.append(f"dropped title '{title}': a rewording of another option")
            continue
        kept.append({"title": title, "thumbnail": thumb})
    codes = []
    if len(kept) < 3:
        codes.append("PACKAGING_INCOMPLETE")
    elif all(k["title"].rstrip().endswith("?") for k in kept):
        codes.append("PACKAGING_INCOMPLETE")
        notes.append("every title leans on a question mark")
    if kept and not any(_overlap_words(k["title"], premise) for k in kept):
        codes.append("MISLEADING_PACKAGING")
        notes.append("no title names anything the premise is about")
    return kept, codes, notes


def _checks(raw: dict | None) -> dict:
    raw = raw if isinstance(raw, dict) else {}
    out = {}
    for key, question in BREAKOUT_CHECKS:
        item = raw.get(key) if isinstance(raw.get(key), dict) else {}
        out[key] = {"question": question, "ok": bool(item.get("ok")),
                    "why": _clean(item.get("why"), 200) or "not answered",
                    "source": "producer"}
    return out


_TEMPLATE_HOOK = re.compile(r"^\s*(?:watch (?:how|as|me)|in this video|today (?:i|we)|"
                            r"hey (?:guys|everyone)|welcome back|can you\b)", re.I)
_SUCCESS_TWIST = re.compile(r"^\s*(?:it|the \w+(?: \w+)?) (?:works|succeeds|is successful)\b|"
                            r"\b(?:successfully|works (?:surprisingly |perfectly )?well)\b", re.I)


def code_checks(dev: dict, premise: dict, checks: dict, packaging: list[dict]) -> list[str]:
    """Deterministic second opinion on the producer's breakout answers. A
    check the code can see is not met is set to not met, labelled
    ``source: code`` with the reason; the code never turns a 'no' into a 'yes'."""
    notes = []

    def overrule(key, why):
        if checks[key]["ok"]:
            checks[key] = {**checks[key], "ok": False, "why": why, "source": "code"}
        notes.append(why)

    twist = dev.get("twist") or premise.get("twist") or ""
    if _SUCCESS_TWIST.search(twist):
        overrule("twist_or_discovery", "the twist is only that it works")
    if _words(dev.get("premise_sentence") or premise["premise"]) > 30:
        overrule("one_sentence", "the premise needs more than one short sentence")
    if len(jargon_terms(dev.get("premise_sentence") or "")) >= 2:
        overrule("non_expert_click", "technical words a stranger would stumble on")
    if not packaging or not any(o["thumbnail"].get("curiosity") for o in packaging):
        overrule("thumbnail_curiosity", "no honest thumbnail option survived the checks")
    if playbook._HEAVY_WORK.search(" ".join(str(x) for x in (
            dev.get("visual_direction"), premise.get("film"), dev.get("effort_why")) if x)):
        overrule("recordable", "needs more than one session or resources")
    if _TEMPLATE_HOOK.search(dev.get("hook") or ""):
        notes.append("the hook opens like a template; open on the situation instead")
    return notes


def why_now_for(refs: list[dict], problem: dict | None) -> str:
    """A why-now line from what the concept actually rests on. Never claims
    recency (the urgency gate reads this field)."""
    if problem:
        who = f" ({problem['who']})" if problem.get("who") else ""
        return f"An audience problem people keep raising{who}: {problem['problem'][:140]}"
    if refs:
        return f"People are posting about it: '{(refs[0].get('title') or '')[:120]}'"
    return "Evergreen: an everyday situation the audience recognises"


def to_candidate(dev: dict, premise: dict, problems: list[dict],
                 run_meta: dict | None = None) -> dict:
    """A developed concept as the run stores it: the legacy concept fields the
    gates and the script stage read, plus the contract #4 artifact."""
    problem = next((x for x in problems if x["id"] == premise.get("problem_id")), None)
    refs = premise.get("evidence_refs") or []
    effort = dev.get("effort") if dev.get("effort") in EFFORT_LEVELS else premise.get("effort")
    effort = effort if effort in EFFORT_LEVELS else "moderate"
    review = premise.get("review") or {}
    premise_sentence = _clean(dev.get("premise_sentence"), 300) or premise["premise"]
    packaging, pack_codes, pack_notes = packaging_findings(
        dev.get("packaging") or [], premise_sentence + " " + premise["premise"])
    checks = _checks(dev.get("checks"))
    code_notes = code_checks(dev, premise, checks, packaging)
    title = _clean(dev.get("title"), 140)
    if not title or _CLICHE.search(title) or _SENSATIONAL.search(title):
        # The headline title must pass the same packaging checks as the options.
        title = packaging[0]["title"] if packaging else (title or premise["premise"])
    resources = [_clean(r, 120) for r in dev.get("required_resources") or [] if _clean(r, 120)]
    critic_notes = []
    if review:
        critic_notes.append(f"critic: {review.get('verdict')}"
                            + (f" ({review.get('flaw')})" if review.get("flaw") not in (None, "none") else "")
                            + (f" - {review.get('note')}" if review.get("note") else ""))
    critic_notes += [f["reason"] for f in premise.get("findings") or [] if not f["hard"]]
    critic_notes += pack_notes + code_notes
    failed = [k for k, c in checks.items() if not c["ok"]]
    for key in failed:
        if checks[key]["source"] != "code":
            critic_notes.append(f"check '{key}' not met: {checks[key]['why']}")
    artifact = {
        "lab_version": LAB_VERSION,
        "premise_sentence": premise_sentence,
        "target_audience": _clean(dev.get("target_audience"), 200),
        "reason_to_watch": _clean(dev.get("reason_to_watch"), 300),
        "audience_problem_id": premise.get("problem_id"),
        "supporting_evidence_ids": premise.get("evidence_ids") or [],
        "original_contribution": _clean(dev.get("original_contribution"), 300),
        "mechanism": premise["mechanism"],
        "mechanism_name": MECHANISMS[premise["mechanism"]]["name"],
        "humor_mechanism": _clean(dev.get("humor_mechanism"), 300),
        "twist": _clean(dev.get("twist"), 300) or premise.get("twist"),
        "visual_direction": _clean(dev.get("visual_direction"), 300),
        "viewer_payoff": _clean(dev.get("viewer_payoff"), 300) or premise.get("payoff"),
        "production_effort": {"level": effort, "why": _clean(dev.get("effort_why"), 240)},
        "required_resources": resources[:6],
        "packaging": packaging,
        "readiness": "concept_ready",
        "exploratory": False,
        "critic_notes": critic_notes[:12],
        "quality_checks": checks,
        "one_sentence_pitch": _clean(review.get("stranger_pitch"), 240) or None,
        "funny_moment": premise.get("funny_moment"),
        "audience_problem_source": ("problem_map" if problem else
                                    "evidence_seed" if premise.get("seed") else "evidence"),
        "selection": {k: v for k, v in (premise.get("criteria") or {}).items()},
    }
    if run_meta:
        artifact["lab_run"] = run_meta
    demonstration = " ".join(x for x in (premise.get("film"), artifact["visual_direction"]) if x)
    concept = {
        # Legacy concept fields (gates, dossier and script stage read these).
        "audience_problem": (problem or {}).get("problem") or premise.get("problem"),
        "premise": premise_sentence,
        "demonstration": demonstration[:500] or premise_sentence,
        "visible_result": artifact["viewer_payoff"],
        "viewer_transformation": artifact["reason_to_watch"],
        "unique_contribution": artifact["original_contribution"],
        "experiment_status": "PROPOSED_EXPERIMENT",
        "archetype": MECHANISMS[premise["mechanism"]]["archetype"],
        "why_keep_watching": artifact["twist"],
        "effort": _EFFORT_TO_PLAYBOOK[effort],
        **artifact,
    }
    return {
        "title": title,
        "angle": premise_sentence,
        "audience": artifact["target_audience"] or (problem or {}).get("who") or "curious viewers",
        "why_now": why_now_for(refs, problem),
        "hook": _clean(dev.get("hook"), 400),
        "promise": artifact["viewer_payoff"] or artifact["reason_to_watch"],
        "concept": concept,
        "sources": [r["url"] for r in refs if r.get("url")],
        "evidence_refs": refs,
        "alternative_titles": [o["title"] for o in packaging if o["title"] != title][:3],
        "lab": {"premise_n": premise["n"], "packaging_defects": pack_codes,
                "failed_checks": failed},
    }


def lab_defects(candidate: dict) -> list[str]:
    """Lab-specific deterministic defects of a developed concept (added to the
    run's creative defects; the older gates still apply on top)."""
    codes = list((candidate.get("lab") or {}).get("packaging_defects") or [])
    concept = candidate.get("concept") or {}
    failed = (candidate.get("lab") or {}).get("failed_checks") or []
    if len(failed) >= 2:
        codes.append("WEAK_BREAKOUT")
    if len(jargon_terms(concept.get("premise_sentence") or "")) >= 2:
        codes.append("TOO_TECHNICAL")
    if _SENSATIONAL.search(candidate.get("title") or "") or _SENSATIONAL.search(
            candidate.get("hook") or ""):
        codes.append("MISLEADING_PACKAGING")
    for field in ("hook", "premise_sentence", "humor_mechanism", "twist",
                  "viewer_payoff", "visual_direction"):
        text = candidate.get(field) if field == "hook" else concept.get(field)
        if _words(text) < 4:
            codes.append("INCOMPLETE_ARTIFACT")
            break
    return list(dict.fromkeys(codes))


# --- the lab ----------------------------------------------------------------------------

class LabSession:
    """One invention pass for one run. Holds the premise pool so a streamed
    develop reply can be shaped while it is still being written."""

    def __init__(self, user: dict, topic: dict, labelled: list[dict], *,
                 creator: dict | None = None, channel_id: str | None = None,
                 run_id: str | None = None, cache: dict | None = None,
                 prior: list[dict] | None = None, steer: dict | None = None,
                 deadline_epoch: float | None = None, model: str | None = None,
                 call=None):
        self.user = user
        self.topic = topic
        self.labelled = labelled
        self.creator = creator
        self.channel_id = channel_id
        self.run_id = run_id
        self.prior = [p for p in (prior or []) if isinstance(p, dict)]
        self.steer = steer or {}
        self.deadline = deadline_epoch
        self.model = model or settings.creative_model or settings.script_model or None
        self._call = call or run_ai
        self.problems = audience_problems(run_id, cache)
        self.persona, self.persona_meta = persona_lines(channel_id, creator, topic)
        self.lean, self.avoid = memory_notes(channel_id, topic, steer)
        self.used_mechanisms = prior_mechanisms(self.prior)
        self.pool: list[dict] = []
        self.seeds: list[dict] = []
        self.by_n: dict[int, dict] = {}
        self.developing: list[dict] = []
        self.developed_ns: set[int] = set()
        self.rejected: list[dict] = []
        self.calls: list[dict] = []
        self.stats = {"lab": LAB_VERSION, "pool": 0, "pool_kept": 0, "critic_rejected": 0,
                      "developed": 0, "recovery": [], "calls": 0, "mechanisms": {},
                      "problem_map": bool(self.problems), "persona": self.persona_meta["source"]}

    # -- clock
    def remaining(self) -> float:
        if not self.deadline:
            return 1e9
        return self.deadline - time.time()

    def _run(self, kind: str, system: str, prompt: str, schema: dict):
        started = time.monotonic()
        result, fallback = self._call(self.user, "topics", kind, system, prompt, schema,
                                      model=self.model, durable=True)
        self.calls.append({"kind": kind, "seconds": round(time.monotonic() - started, 1),
                           "fallback": bool(fallback), "prompt_chars": len(prompt)})
        self.stats["calls"] += 1
        return result, fallback

    # -- prompts
    def _exclusions(self) -> str:
        lines = []
        for item in self.prior[:14]:
            concept = item.get("concept") if isinstance(item.get("concept"), dict) else {}
            text = concept.get("premise_sentence") or concept.get("premise") or item.get("angle") \
                or item.get("title")
            if text:
                lines.append(f"  - {_clean(text, 150)}")
        for row in self.rejected[-6:]:
            if row.get("stage") == "lab_dedupe":
                lines.append(f"  - {_clean(row.get('title'), 150)}")
        if not lines:
            return ""
        return ("ALREADY PITCHED (do not repeat these premises, their subject + "
                "mechanism pairing or their problem; go somewhere else):\n"
                + "\n".join(lines[:18]) + "\n")

    def room_prompt(self, count: int = POOL_ASK, recovery: str | None = None) -> str:
        topic = self.topic.get("name") or "technology"
        used = self.used_mechanisms + [p["mechanism"] for p in self.pool]
        unused_problems = [p["id"] for p in self.problems
                           if p["id"] not in {x.get("problem_id") for x in self.pool}
                           and p["id"] not in {((i.get("concept") or {}).get("audience_problem_id"))
                                               for i in self.prior}]
        rotate = _rotation(f"{topic}:{len(self.prior)}:{len(self.pool)}")
        parts = [
            "CHANNEL\n" + self.persona + "\n",
            (("Lean toward: " + "; ".join(self.lean) + "\n") if self.lean else ""),
            (("Avoid: " + "; ".join(self.avoid) + "\n") if self.avoid else ""),
            f"\nTOPIC: {topic}\n\n",
            problem_block(self.problems, self.labelled),
            "\nMECHANISMS (each premise uses ONE; at most two premises per mechanism; "
            "honest_experiment at most once):\n" + mechanism_brief(used, rotate) + "\n\n",
            self._exclusions(),
            (f"Problems nobody has used yet: {', '.join(unused_problems[:8])}\n"
             if unused_problems and (self.prior or recovery) else ""),
            f"\nWRITE {count} premises. Fields: seed (the "
            + ("problem id" if self.problems else "seed id")
            + "); mechanism; premise; funny_moment; twist; payoff; film; effort "
            "(easy|moderate|hard for one person at a desk).\n",
            _ROOM_RULES,
        ]
        if recovery:
            parts.append("\nRECOVERY - the first pitches were not strong enough. "
                         + recovery + "\n")
        return "".join(parts)

    def critic_prompt(self, premises: list[dict]) -> str:
        rows = [{"id": p["n"], "mechanism": p["mechanism"], "premise": p["premise"],
                 "problem": p.get("problem", "")[:100],
                 "funny": p["funny_moment"][:120], "twist": p["twist"][:120],
                 "payoff": p["payoff"][:100], "film": p["film"][:100],
                 "effort": p["effort"]} for p in premises]
        strong = max(3, min(5, len(premises) // 2))
        return (
            "CHANNEL\n" + self.persona + "\n\nTOPIC: " + (self.topic.get("name") or "") + "\n\n"
            + "PREMISES:\n" + json.dumps(rows, ensure_ascii=False) + "\n\n"
            "Review EVERY premise: rank (1 = the one a stranger would most want to "
            "watch; every rank different); verdict strong|fixable|reject; flaw (none, "
            "boring, predictable, too_technical, impractical, misleading, repetitive, "
            "unclear, forced_joke); stranger_pitch: the one exciting sentence you would "
            "say to a friend who knows nothing about the topic (plain words, max 20, no "
            "question mark, no invented result); note: max 12 words - the one change "
            "that would make it better, or why it fails.\n"
            f"At most {strong} strong. Reject at least two: tutorials in disguise, news, "
            "things viewers have seen a hundred times, a problem nobody really has, "
            "jokes pasted on, anything needing days, money or other people, anything "
            "promising a result nobody filmed.\n"
        )

    def develop_prompt(self, premises: list[dict]) -> str:
        rows = []
        for p in premises:
            review = p.get("review") or {}
            problem = next((x for x in self.problems if x["id"] == p.get("problem_id")), None)
            rows.append({
                "id": p["n"], "mechanism": p["mechanism"], "premise": p["premise"],
                "problem": (problem or {}).get("problem") or p["problem"],
                "funny_moment": p["funny_moment"], "twist": p["twist"],
                "payoff": p["payoff"], "film": p["film"], "effort": p["effort"],
                "critic": review.get("note") or "",
                "pitch": review.get("stranger_pitch") or "",
            })
        ids = [p["n"] for p in premises]
        return (
            "CHANNEL\n" + self.persona + "\n"
            + (("Lean toward: " + "; ".join(self.lean) + "\n") if self.lean else "")
            + "\nTOPIC: " + (self.topic.get("name") or "") + "\n\n"
            + f"CHOSEN PREMISES - develop exactly {len(ids)} concepts, ids {ids} in this "
            "order. Apply each critic note: if it says predictable, change the twist or "
            "the angle so nobody can guess the ending.\n"
            + json.dumps(rows, ensure_ascii=False) + "\n\n"
            "FIELDS (short, plain, first person for the creator):\n"
            "title: max 55 chars, names the situation; no colon tagline, no 'Magic', "
            "'Ultimate', 'Adventure', 'Epic', 'Hack', 'Secret'.\n"
            "premise_sentence: the one exciting sentence, max 22 words.\n"
            "hook: the first spoken line, in the creator's voice, dropped straight into "
            "the situation; it opens a question and never states the answer; never "
            "'Watch', 'In this video', 'Can you'.\n"
            "target_audience: who exactly, including people new to the topic.\n"
            "reason_to_watch; original_contribution (what this adds that other videos "
            "do not).\n"
            "humor_mechanism: the specific visual gag and when it lands.\n"
            "twist: the turn the viewer will not see coming (a possibility, never "
            "'it works').\n"
            "visual_direction: framing, props, what is on screen.\n"
            "viewer_payoff: what the viewer sees or takes away at the end.\n"
            "effort easy|moderate|hard + effort_why; required_resources (ordinary "
            "things).\n"
            "packaging: THREE title + thumbnail pairs from different angles (the "
            "situation, the tension, the payoff); not all questions. thumbnail: "
            "composition, focal_point (one thing), contrast (what vs what), text "
            "(max 4 words or \"\"), curiosity (the gap it opens).\n"
            "checks: ok true/false + why (max 10 words) for non_expert_click, "
            "one_sentence, thumbnail_curiosity, entertaining_moment, twist_or_discovery, "
            "recordable, ending_delivers, reason_to_share. Answer honestly; 'false' is "
            "allowed.\n"
            "Never invent results, numbers, reactions or quotes.\n"
        )

    # -- stages
    def writers_room(self, count: int = POOL_ASK, recovery: str | None = None) -> list[dict]:
        map_mode = bool(self.problems)
        result, fallback = self._run("creative_lab_room", ROOM_SYSTEM,
                                     self.room_prompt(count, recovery),
                                     room_schema(map_mode, count))
        if fallback or not isinstance(result, dict):
            return []
        seeds = [] if map_mode else normalize_seeds(result.get("seeds"), self.labelled)
        # Seed ids are per call: keep earlier seeds under their own ids.
        if seeds and self.seeds:
            tag = f"r{self.stats['calls']}"
            for s in seeds:
                s["id"] = f"{tag}{s['id']}"
            for raw in result.get("premises") or []:
                if isinstance(raw, dict) and raw.get("seed"):
                    raw["seed"] = f"{tag}{raw['seed']}"
        self.seeds += seeds
        fresh = normalize_premises(result.get("premises") or [], self.labelled,
                                   self.problems, self.seeds)
        base = max(self.by_n) if self.by_n else 0
        for i, p in enumerate(fresh):
            p["n"] = base + i + 1
        self.stats["pool"] += len(fresh)
        self.stats["seeds"] = len(self.seeds)
        # Screen against the earlier pool too (Research Again inside one run).
        kept, rejected = screen_pool(fresh, self.prior + [_premise_as_candidate(p)
                                                          for p in self.pool],
                                     self.topic.get("name"))
        # Mechanism caps, in pitch order.
        counts: dict[str, int] = {}
        for p in self.pool:
            counts[p["mechanism"]] = counts.get(p["mechanism"], 0) + 1
        capped = []
        for p in kept:
            cap = MECHANISMS[p["mechanism"]]["cap"]
            if counts.get(p["mechanism"], 0) >= cap:
                rejected.append({"title": p["premise"], "gates": ["mechanism_cap"],
                                 "reasons": [f"already {cap} premise(s) using "
                                             f"{p['mechanism']}"],
                                 "stage": "lab_diversity", "mechanism": p["mechanism"]})
                continue
            counts[p["mechanism"]] = counts.get(p["mechanism"], 0) + 1
            capped.append(p)
        self.rejected += rejected
        self.pool += capped
        for p in capped:
            self.by_n[p["n"]] = p
        self.stats["pool_kept"] = len(self.pool)
        self.stats["mechanisms"] = counts
        return capped

    def critic(self, premises: list[dict]) -> dict[int, dict]:
        if not premises:
            return {}
        result, fallback = self._run("creative_lab_critic", CRITIC_SYSTEM,
                                     self.critic_prompt(premises), CRITIC_SCHEMA)
        if fallback or not isinstance(result, dict):
            return {}
        reviews = {}
        known = {p["n"] for p in premises}
        for r in result.get("reviews") or []:
            if not isinstance(r, dict) or r.get("id") not in known:
                continue
            reviews[int(r["id"])] = {
                "verdict": r.get("verdict") if r.get("verdict") in VERDICTS else "fixable",
                "flaw": r.get("flaw") if r.get("flaw") in FLAWS else "none",
                "rank": r.get("rank") if isinstance(r.get("rank"), int) else None,
                "stranger_pitch": _clean(r.get("stranger_pitch"), 240),
                "note": _clean(r.get("note"), 200),
                "source": "model_critic",
            }
        for n, review in reviews.items():
            if review["verdict"] == "reject":
                p = self.by_n.get(n)
                self.stats["critic_rejected"] += 1
                if p:
                    self.rejected.append({
                        "title": p["premise"], "gates": ["critic_rejected"],
                        "reasons": [f"{review['flaw']}: {review['note']}"],
                        "stage": "lab_critic", "mechanism": p["mechanism"]})
        return reviews

    def order(self, reviews: dict[int, dict]) -> list[dict]:
        return selection_order(
            [p for p in self.pool if p["n"] not in self.developed_ns], reviews,
            persona_text=self.persona, lean=self.lean, avoid=self.avoid,
            used_mechanisms=self.used_mechanisms, problems=self.problems)

    def shape(self, raw: list[dict]) -> list[dict]:
        """Developed objects (possibly a prefix of a streamed reply) as run
        candidates. Unknown ids are matched by position among those asked."""
        out = []
        for i, obj in enumerate(raw or []):
            if not isinstance(obj, dict):
                continue
            premise = self.by_n.get(obj.get("id"))
            if premise is None and i < len(self.developing):
                premise = self.developing[i]
            if premise is None:
                continue
            out.append(to_candidate(obj, premise, self.problems,
                                    {"calls": len(self.calls)}))
        return out

    def develop(self, premises: list[dict]) -> list[dict]:
        if not premises:
            return []
        self.developing = list(premises)
        result, fallback = self._run("creative_lab_develop", DEVELOP_SYSTEM,
                                     self.develop_prompt(premises),
                                     develop_schema(len(premises)))
        for p in premises:
            self.developed_ns.add(p["n"])
        if fallback or not isinstance(result, dict):
            return []
        shaped = self.shape(result.get("candidates") or [])
        self.stats["developed"] += len(shaped)
        return shaped

    def develop_seconds(self, n: int) -> float:
        return EST_DEVELOP_BASE + EST_DEVELOP_SECONDS_EACH * n


RECOVERY_MOVES = (
    ("refine_problem", "Refine the problem: pick a narrower, more relatable moment of "
                       "one real problem and build on that."),
    ("change_mechanism", "Change the mechanism: use only mechanisms not used above."),
    ("adjacent_question", "Ask an adjacent question: what happens right before or "
                          "after this problem, or to someone else who has it?"),
    ("simplify_production", "Simplify production: everything must be filmable at one "
                            "desk in one afternoon with no special gear."),
    ("different_perspective", "Take a different perspective: tell it from the tool's, "
                              "a beginner's or a bystander's point of view."),
)


def invent(session: LabSession, gate, *, target: int = TARGET_MAX,
           minimum: int = TARGET_MIN, progress=None) -> dict:
    """Run the lab: room -> critic -> select -> develop -> gate, then bounded
    recovery. ``gate(candidates) -> (passed, rejected_rows, soft)`` is the run's
    deterministic gate stack (it may annotate candidates); ``soft`` are gated
    concepts with no integrity defect, eligible as exploratory.

    Returns ``{"candidates", "exploratory", "rejected", "stats", "fallback"}``.
    ``fallback`` is True only when the very first model call failed, so the
    caller can fall back to the older ideation path."""
    say = progress or (lambda _m: None)
    started = time.monotonic()
    qualified: list[dict] = []
    soft: list[dict] = []
    rejected: list[dict] = []

    def budget_for(seconds: float) -> bool:
        return session.remaining() >= seconds

    say("Writers' room: pitching premises…")
    pool = session.writers_room()
    if not pool and not session.pool:
        if session.calls and session.calls[-1]["fallback"]:
            return {"candidates": [], "exploratory": [], "rejected": session.rejected,
                    "stats": {**session.stats, "seconds": round(time.monotonic() - started, 1),
                              "calls_detail": session.calls}, "fallback": True}
    reviews: dict[int, dict] = {}
    if pool and budget_for(EST_CRITIC_SECONDS + session.develop_seconds(minimum)):
        say(f"Critic reviewing {len(pool)} premises…")
        reviews = session.critic(pool[:CRITIC_SHORTLIST])
    session.stats["critic_ran"] = bool(reviews)

    def develop_round(n: int) -> None:
        ordered = session.order(reviews)
        picks = ordered[:n]
        if not picks:
            return
        say(f"Developing {len(picks)} concept(s)…")
        developed = session.develop(picks)
        passed, gated, gated_soft = gate(developed)
        names = {c.get("title") for c in qualified}
        for c in passed:
            if c.get("title") not in names and not _same_as_any(c, qualified, session):
                qualified.append(c)
        rejected.extend(gated)
        soft.extend(gated_soft)

    # The main development: as many as the clock allows, up to target.
    n = target
    while n > minimum and not budget_for(session.develop_seconds(n)):
        n -= 1
    if session.pool and budget_for(session.develop_seconds(min(n, minimum))):
        develop_round(n)

    # Bounded recovery: first the next-best premises already pitched, then
    # at most one fresh, re-directed writers' room pass. Every call is
    # started only when the lab deadline still covers it.
    attempts = 0
    room_recovery_done = False
    while len(qualified) < minimum and attempts < 3:
        attempts += 1
        missing = minimum - len(qualified) + 1
        if session.order(reviews) and budget_for(session.develop_seconds(min(missing, 3))):
            session.stats["recovery"].append("develop_next_premises")
            develop_round(missing)
            continue
        if not room_recovery_done and budget_for(
                EST_ROOM_SECONDS + session.develop_seconds(min(missing, 3))):
            room_recovery_done = True
            moves = [m for m in RECOVERY_MOVES]
            # Rotate which moves lead so two runs do not recover identically.
            k = len(session.prior) % len(moves)
            chosen = (moves[k:] + moves[:k])[:3]
            session.stats["recovery"].append("room:" + "+".join(m[0] for m in chosen))
            session.writers_room(count=8, recovery=" ".join(m[1] for m in chosen))
            continue
        break

    # Exploratory: never presented as qualified.
    exploratory = []
    if len(qualified) < minimum:
        for c in soft:
            if len(qualified) + len(exploratory) >= minimum:
                break
            if _same_as_any(c, qualified + exploratory, session):
                continue
            exploratory.append(mark_exploratory(c))
    rejected = session.rejected + rejected
    stats = {**session.stats, "qualified": len(qualified),
             "exploratory": len(exploratory),
             "seconds": round(time.monotonic() - started, 1),
             "calls_detail": session.calls}
    return {"candidates": qualified[:target], "exploratory": exploratory,
            "rejected": rejected, "stats": stats, "fallback": False}


def _same_as_any(candidate: dict, others: list[dict], session: LabSession) -> bool:
    for other in others:
        if similar_premises(candidate, other, session.topic.get("name"))["same_direction"]:
            return True
    return False


def mark_exploratory(candidate: dict) -> dict:
    """Label a gated concept as exploratory. Its gates stay visible; it is
    never shown as qualified and never gets an automatic script."""
    c = dict(candidate)
    concept = dict(c.get("concept") or {})
    concept["exploratory"] = True
    notes = list(concept.get("critic_notes") or [])
    reasons = (c.get("qualification") or {}).get("gates") or []
    defects = c.get("creative_defects") or []
    notes.insert(0, "EXPLORATORY: did not pass every quality gate ("
                 + ", ".join([*reasons, *defects][:5]) + ")")
    concept["critic_notes"] = notes[:12]
    c["concept"] = concept
    c["exploratory"] = True
    return c


# --- contract #4 helpers for readers (API / UI) -------------------------------------------

ARTIFACT_KEYS = (
    "premise_sentence", "target_audience", "reason_to_watch", "audience_problem_id",
    "supporting_evidence_ids", "original_contribution", "mechanism", "humor_mechanism",
    "twist", "visual_direction", "viewer_payoff", "production_effort",
    "required_resources", "packaging", "readiness", "exploratory", "critic_notes",
)


def artifact_of(idea: dict) -> dict | None:
    """The contract #4 artifact of a stored idea, or None for an older idea.
    ``readiness`` reflects the idea's real script state on read."""
    concept = idea.get("concept") if isinstance(idea.get("concept"), dict) else {}
    if not concept.get("lab_version") and not concept.get("premise_sentence"):
        return None
    out = {k: concept.get(k) for k in ARTIFACT_KEYS}
    out.update({
        "lab_version": concept.get("lab_version"),
        "mechanism_name": concept.get("mechanism_name")
        or (MECHANISMS.get(concept.get("mechanism") or "") or {}).get("name"),
        "quality_checks": concept.get("quality_checks") or {},
        "one_sentence_pitch": concept.get("one_sentence_pitch"),
        "story": concept.get("story"),
        "selection": concept.get("selection") or {},
    })
    script = idea.get("script") if isinstance(idea.get("script"), dict) else {}
    if idea.get("script_state") == "ready" or (script and script.get("narrative")):
        out["readiness"] = "script_ready"
    else:
        out["readiness"] = "concept_ready"
    out["exploratory"] = bool(concept.get("exploratory"))
    return out
