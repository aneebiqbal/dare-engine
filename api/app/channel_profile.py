"""Channel profile and strategy: a short adaptive questionnaire, the strategy
the channel intelligence job proposes from it, review and approval, and
actionable channel health.

1. **Questionnaire.** About a dozen questions, two to three minutes: interests,
   expertise, preferred content, languages, goals, what the creator can record,
   weekly time and creative preferences. The bank is deterministic; follow-ups
   appear or change wording and options from earlier answers (``questions``).
   Every question takes several choices where that makes sense and the
   creator's own words. When a channel context document exists (after an
   audit), up to three bank or audit-specific questions are promoted or
   injected to close gaps the context and intelligence read still show. At most
   one light model call may add two questions specific to the chosen interests
   (``request_followups``).

2. **Channel intelligence.** The durable ``channel_audit.v2`` job
   (channel_context.execute_audit_job) gains one checkpointed stage when the
   channel has a questionnaire or the creator asks for a strategy:
   ``gather_intel`` reads the answers, the stored public channel data (video
   titles, description), existing ideas, research topics, saved competitors,
   stored audience questions (demand_signals) and evidence counts. The job's
   single model call then receives only a compact summary of the current
   strategy plus what changed since it was built (``model_request``), never the
   whole history. ``build_strategy`` is deterministic and complete without the
   model; the model only refines positioning, creative approach, audience
   segments and topics, and only by citing the keys it was given.

3. **Review.** Every proposal is a row in ``channel_strategy_proposals``
   (migration 0082). At most one is approved and at most one is an open draft.
   A refresh never replaces the approved strategy: it lands as the draft with a
   section diff against it. The creator edits sections, approves or discards.
   Approval also writes the legacy ``creator_channels.strategy`` keys (a normal
   strategy version) and the questionnaire writes persona keys, so research and
   ideation prompts on every runtime see the same approved direction and what
   the creator can actually record.

4. **Health.** ``health`` computes strategy completeness, research freshness,
   uncovered pillars and audience questions, ideas stuck at each production
   stage and the age of audience evidence, from stored rows only, with
   recommendations whose actions the web client can run.

Every inferred item carries ``basis`` (which answer, video, audience question,
competitor, idea or model citation it rests on) and ``uncertainty``
(low/medium/high, see ``uncertainty``).
"""
from __future__ import annotations

import datetime
import hashlib
import json
import re
import time
import uuid

from fastapi import HTTPException

from . import db

SCHEMA_VERSION = 1
SECONDS_PER_QUESTION = 10          # chips and a few words: ~2-3 minutes total
INTEL_BUDGET_SECONDS = 30.0        # the intelligence reads, all DB-local
FOLLOWUP_KIND = "channel_profile_followups"
FOLLOWUP_DEADLINE_SECONDS = 90
MAX_FOLLOWUP_CALLS_PER_DAY = 3
MAX_AUDIT_FOLLOWUPS = 3
MAX_QUESTIONNAIRE_QUESTIONS = 18   # ~3 minutes at SECONDS_PER_QUESTION
STUCK_DAYS = 7
RESEARCH_FRESH_DAYS = 7
RESEARCH_STALE_DAYS = 21


# --- question bank -------------------------------------------------------------

def _o(oid: str, label: str, **extra) -> dict:
    return {"id": oid, "label": label, **extra}


EXPERTISE = [_o("pro", "I do this professionally"), _o("experienced", "Experienced hobbyist"),
             _o("learning", "Learning as I go"), _o("curious", "Curious newcomer")]
CONTENT = [_o("tutorials", "Tutorials and how-tos"), _o("explainers", "Explainers"),
           _o("reviews", "Reviews and comparisons"), _o("experiments", "Tests and experiments"),
           _o("commentary", "Commentary and reactions"),
           _o("stories", "Stories, sketches and short films"),
           _o("compilations", "Compilations, quotes and clips"), _o("news", "News and updates")]
RECORDING = [_o("camera", "On camera (my face)"), _o("screen", "Screen recording"),
             _o("voice", "Voice-over only"), _o("hands", "Hands or overhead shots"),
             _o("field", "Out and about"), _o("animation", "Animation or motion graphics"),
             _o("licensed", "Edits of footage I am allowed to use")]
# Planning assumptions, shown as such wherever they are used.
TIME = [_o("lt2", "Under 2 hours a week", hours=1.5), _o("2to5", "2 to 5 hours a week", hours=3.5),
        _o("5to10", "5 to 10 hours a week", hours=7.5),
        _o("10plus", "More than 10 hours a week", hours=12.0)]
LANGUAGES = [_o("en", "English"), _o("ur", "Urdu"), _o("hi", "Hindi"), _o("ar", "Arabic"),
             _o("es", "Spanish"), _o("fr", "French"), _o("de", "German"),
             _o("pt", "Portuguese"), _o("tr", "Turkish"), _o("id", "Indonesian")]
GOALS = [_o("grow", "Grow an audience"), _o("teach", "Teach and help people"),
         _o("authority", "Build authority for my work or business"),
         _o("income", "Earn from the channel"), _o("creative", "A creative outlet")]
LENGTHS = [_o("shorts", "Shorts under a minute", hours=1.0),
           _o("short", "3 to 8 minutes", hours=3.0), _o("mid", "8 to 15 minutes", hours=6.0),
           _o("long", "15 to 30 minutes", hours=10.0)]
CADENCES = [_o("monthly", "About once a month", per_week=0.25),
            _o("fortnightly", "Every two weeks", per_week=0.5),
            _o("weekly", "Once a week", per_week=1.0), _o("twice", "Twice a week", per_week=2.0),
            _o("daily", "Most days", per_week=5.0)]
TONES = [_o("calm", "Calm and explanatory"), _o("energetic", "Energetic and entertaining"),
         _o("analytical", "Analytical and data-led"), _o("candid", "Personal and candid"),
         _o("humorous", "Humorous")]
AVOIDS = [_o("face", "Showing my face"), _o("politics", "Politics"),
          _o("sponsored", "Sponsored content"), _o("rumours", "Unverified rumours"),
          _o("cant_record", "Topics I cannot record myself")]
MONETISE = [_o("ads", "Ad revenue"), _o("sponsors", "Sponsorships"),
            _o("products", "My own products or courses"), _o("services", "Services or clients"),
            _o("affiliate", "Affiliate links")]
LANG_STRATEGY = [_o("separate", "Separate videos per language"),
                 _o("subtitles", "One language with subtitles"),
                 _o("mixed", "Mix languages within a video")]
VISUALS = [_o("screen_demo", "Screen demos"), _o("broll", "Stock footage or B-roll"),
           _o("animation", "Animation or motion graphics"),
           _o("text", "Text on screen and slides"), _o("hands", "Hands or objects on a desk")]
SCREEN_SUBJECTS = [_o("software", "Software walkthroughs"), _o("editing", "Editing timelines"),
                   _o("code", "Code"), _o("games", "Gameplay"), _o("web", "Websites and apps")]
LEARNING = [_o("public", "Learn in public and show the mistakes"),
            _o("research", "Research first, then explain"),
            _o("guests", "Bring in people who know more")]

# What each content type needs from the recording answer (any one is enough).
CONTENT_NEEDS = {
    "tutorials": {"screen", "camera", "hands"},
    "explainers": {"voice", "camera", "animation", "screen"},
    "reviews": {"camera", "hands", "screen"},
    "experiments": {"camera", "screen", "hands"},
    "commentary": {"camera", "voice"},
    "stories": {"camera", "animation", "field"},
    "compilations": {"licensed", "animation"},
    "news": {"voice", "camera", "screen"},
}
CORE = ("interests", "expertise", "content", "recording", "time", "languages", "goals")
# Short nouns for sentences ("tutorials about X, made with screen recordings").
CONTENT_NOUN = {"tutorials": "tutorials", "explainers": "explainers", "reviews": "reviews",
                "experiments": "tests", "commentary": "commentary",
                "stories": "short films and sketches", "compilations": "compilations and quote clips",
                "news": "news updates"}
RECORDING_NOUN = {"camera": "on-camera presenting", "screen": "screen recordings",
                  "voice": "voice-over", "hands": "hands-on shots", "field": "field footage",
                  "animation": "animation", "licensed": "licensed footage"}
REQUIRED = ("interests", "content", "recording", "time")


def _q(qid: str, prompt: str, options: list[dict], *, multi: bool, group: str = "core",
       why: str | None = None, hint: str | None = None, custom: bool = True,
       required: bool = False) -> dict:
    return {"id": qid, "prompt": prompt, "hint": hint, "multi": multi, "options": options,
            "allow_custom": custom, "required": required, "group": group, "why": why,
            "source": "bank"}


def _clean_text(value, limit: int = 120) -> str:
    return " ".join(str(value or "").split())[:limit]


def _values(answers: dict, qid: str) -> list[str]:
    raw = (answers or {}).get(qid)
    if raw in (None, "", [], {}):
        return []
    raw = raw if isinstance(raw, list) else [raw]
    out = []
    for item in raw:
        text = _clean_text(item)
        if text and text not in out:
            out.append(text)
    return out[:12]


def _ids(answers: dict, qid: str) -> set[str]:
    return set(_values(answers, qid))


def _labels(options: list[dict], values: list[str]) -> list[str]:
    by_id = {o["id"]: o["label"] for o in options}
    return [by_id.get(v, v) for v in values]


def _option(options: list[dict], oid: str) -> dict | None:
    return next((o for o in options if o["id"] == oid), None)


_BULLET = re.compile(r"^[^\w\s]+\s*")
_SEPARATORS = re.compile(r"\s+[–—-]\s+|:\s")


def description_subjects(description: str | None) -> list[str]:
    """Subjects a channel description lists as bullet lines ("Funny Clips -
    ..."), so the questionnaire can offer them. Pure; at most six."""
    out: list[str] = []
    for line in str(description or "").splitlines():
        line = line.strip()
        if not line or not _BULLET.match(line) or line[0].isalnum():
            continue
        text = _BULLET.sub("", line)
        head = _SEPARATORS.split(text, maxsplit=1)[0].strip(" .!")
        if 3 <= len(head) <= 60 and head.lower() not in (s.lower() for s in out):
            out.append(head)
    return out[:6]


def interest_seeds(channel: dict) -> list[dict]:
    """Options for "what do you want to make videos about", from what the
    channel already has: its research topics, niches and the subjects its
    public description lists. Each says where it came from."""
    seeds: list[dict] = []

    def add(label, origin):
        label = _clean_text(label, 80)
        if len(label) >= 3 and label.lower() not in (s["id"].lower() for s in seeds):
            seeds.append({"id": label, "label": label, "from": origin})

    for label in channel.get("interest_labels") or []:
        add(label, "your research topics")
    for label in channel.get("niches") or []:
        add(label, "your channel niches")
    if channel.get("niche"):
        add(channel["niche"], "your channel niche")
    for label in description_subjects(channel.get("description")):
        add(label, "your public channel description")
    return seeds[:10]


def questions(answers: dict | None, seeds: list[dict] | None = None,
              model_questions: list[dict] | None = None,
              channel_language: str | None = None,
              audit_context: dict | None = None,
              audit_intel: dict | None = None) -> list[dict]:
    """The questions that apply given the answers so far, in order.

    Pure and deterministic. Follow-ups appear only once the answer they build
    on is given, and their options follow it (a small weekly budget never
    offers long episodes, a creator who does not appear on camera is asked how
    they will show things, and so on).
    """
    a = answers or {}
    out = [
        _q("interests", "What do you want to make videos about?", list(seeds or []), multi=True,
           required=True, hint="Pick or type up to five. Suggestions come from your channel."),
        _q("expertise", "How well do you know these subjects?", EXPERTISE, multi=False),
        _q("content", "What kind of videos do you want to make?", CONTENT, multi=True,
           required=True),
        _q("recording", "What can you actually record?", RECORDING, multi=True, required=True,
           hint="Ideas that need anything else are flagged as not producible."),
        _q("time", "How much time can you give the channel each week?", TIME, multi=False,
           required=True),
    ]
    languages = list(LANGUAGES)
    if channel_language and not _option(languages, channel_language.split("-")[0]):
        languages.insert(0, _o(channel_language, channel_language))
    out.append(_q("languages", "Which languages will you publish in?", languages, multi=True))
    out.append(_q("goals", "What should the channel do for you?", GOALS, multi=True))

    interests = _values(a, "interests")
    expertise = _ids(a, "expertise")
    content = _ids(a, "content")
    recording = _ids(a, "recording")
    focus = ", ".join(interests[:2]) or "your subjects"

    if expertise & {"pro", "experienced"}:
        out.append(_q("firsthand", f"Which parts of {focus} can you speak about first-hand?",
                      [_o(i, i) for i in interests[:5]]
                      + [_o("tools", "The tools and workflows I use every day"),
                         _o("mistakes", "Mistakes I made and fixed")],
                      multi=True, group="followup", why="you said you know these well"))
    elif expertise & {"learning", "curious"}:
        out.append(_q("learning_style", "How should your learning show up in the videos?",
                      LEARNING, multi=False, group="followup", why="you are still learning"))
    if expertise:
        audiences = ([_o("pros", "Professionals in my field"),
                      _o("intermediate", "People who know the basics"),
                      _o("beginners", "Beginners")] if expertise & {"pro", "experienced"}
                     else [_o("beginners", "Complete beginners"),
                           _o("same_problem", "People with the same problem I had"),
                           _o("hobbyists", "Hobbyists like me")])
        if content & {"stories", "compilations", "commentary"}:
            audiences.append(_o("general", "General viewers looking to be entertained"))
        out.append(_q("audience", "Who are the videos mainly for?", audiences, multi=True,
                      group="followup", why="depends on how well you know the subject"))
    if recording and "camera" not in recording:
        visuals = [v for v in VISUALS if v["id"] != "screen_demo" or "screen" in recording]
        out.append(_q("visuals", "Without appearing on camera, how will you show things?",
                      visuals, multi=True, group="followup", why="you did not pick on camera"))
    if "screen" in recording:
        out.append(_q("screen_subjects", "What will you screen-record most?",
                      [_o(i, i) for i in interests[:3]] + SCREEN_SUBJECTS, multi=True,
                      group="followup", why="you can screen-record"))
    time_id = next(iter(_ids(a, "time")), None)
    if time_id:
        rank = [t["id"] for t in TIME].index(time_id) if _option(TIME, time_id) else None
        lengths = LENGTHS[:2] if rank == 0 else LENGTHS[:3] if rank == 1 else LENGTHS
        out.append(_q("length", "How long should a typical video be?", lengths, multi=True,
                      group="followup",
                      why="options fit the weekly time you chose" if rank is not None and rank < 2
                      else None))
        cadences = CADENCES[: 2 + (rank or 0) + (1 if (rank or 0) >= 2 else 0)] if rank is not None \
            else CADENCES
        out.append(_q("cadence", "How often do you want to publish?", cadences, multi=False,
                      group="followup", why="options fit the weekly time you chose"))
    tones = list(TONES)
    if content & {"compilations", "stories"}:
        tones.append(_o("inspirational", "Inspirational and motivational"))
    out.append(_q("tone", "How should your videos feel?", tones, multi=True, group="creative"))
    out.append(_q("avoid", "Anything you never want to cover or show?", AVOIDS, multi=True,
                  group="creative"))
    if len(_values(a, "languages")) >= 2:
        out.append(_q("language_strategy", "You chose more than one language. How will you "
                      "handle that?", LANG_STRATEGY, multi=False, group="followup",
                      why="you publish in several languages"))
    if "income" in _ids(a, "goals"):
        out.append(_q("monetise", "How would you like the channel to earn?", MONETISE,
                      multi=True, group="followup", why="you want the channel to earn"))
    if audit_context is not None or audit_intel is not None:
        out = _apply_audit_fed_questions(out, a, seeds, channel_language, audit_context, audit_intel)
    for mq in model_questions or []:
        out.append({**mq, "group": "model", "source": "model_inference"})
    seen: set[str] = set()
    deduped: list[dict] = []
    for q in out:
        if q["id"] in seen:
            continue
        seen.add(q["id"])
        deduped.append(q)
    return deduped[:MAX_QUESTIONNAIRE_QUESTIONS]


# --- audit-fed gaps (context + intelligence) ------------------------------------

CONTEXT_FIELD_TO_QUESTION = {
    "audience": "audience",
    "audience_level": "audience",
    "formats": "content",
    "weekly_time": "time",
    "publishing_cadence": "cadence",
    "preferred_duration": "length",
    "tone": "tone",
    "expertise": "expertise",
    "differentiation": "firsthand",
    "avoid": "avoid",
    "equipment": "recording",
    "languages": "languages",
    "goals": "goals",
}
_COMPETITOR_FOCUS = [_o("youtube", "Other YouTube channels in my niche"),
                     _o("creators", "Creators I want to be like"),
                     _o("brands", "Brands or media in my space"),
                     _o("searching", "Still looking"), _o("unsure", "Not sure yet")]


def _context_field_text(fields: dict, key: str) -> str | None:
    item = fields.get(key)
    if not isinstance(item, dict):
        return None
    value = item.get("value")
    if value in (None, "", [], {}):
        return None
    if isinstance(value, list):
        parts = [_clean_text(v, 120) for v in value if _clean_text(v, 120)]
        return "; ".join(parts) if parts else None
    return _clean_text(value, 200)


def audit_gap_targets(context: dict | None, intel: dict | None, answers: dict | None) -> list[dict]:
    """Up to ``MAX_AUDIT_FOLLOWUPS`` questionnaire ids that close gaps the
    stored context document and intelligence read still show. Pure."""
    if not context or not isinstance(context, dict):
        return []
    fields = context.get("fields") if isinstance(context.get("fields"), dict) else {}
    by_qid: dict[str, dict] = {}

    def offer(qid: str, why: str, rank: int) -> None:
        if _values(answers, qid):
            return
        prev = by_qid.get(qid)
        if prev is not None and rank >= prev["rank"]:
            return
        by_qid[qid] = {"qid": qid, "why": why, "rank": rank}

    for key in context.get("unknown") or []:
        qid = CONTEXT_FIELD_TO_QUESTION.get(key)
        if qid:
            offer(qid, f"your channel context still lacks {key.replace('_', ' ')}", 40)
    if not _context_field_text(fields, "niche") and not _values(answers, "interests"):
        offer("interests", "your niche is unclear from public channel data", 50)
    if not _values(answers, "recording") and not _context_field_text(fields, "equipment"):
        offer("recording", "production capability is still unknown", 10)
    if not _values(answers, "audience") and not _context_field_text(fields, "audience"):
        offer("audience", "who the videos are for is still unclear", 15)
    if intel is not None and not (intel.get("competitors") or []):
        offer("competitor_focus", "the channel audit has no saved competitors yet", 12)
    for entry in (fields.get("gaps") or {}).get("items") or []:
        if not isinstance(entry, dict):
            continue
        text = _clean_text(entry.get("text"), 160)
        if len(text) < 8 or "competitor" not in text.lower():
            continue
        offer("competitor_focus", text[:160], 16)
        break
    targets = sorted(by_qid.values(), key=lambda t: t["rank"])
    return targets[:MAX_AUDIT_FOLLOWUPS]


def _standalone_bank_question(qid: str, answers: dict, seeds: list[dict] | None,
                              channel_language: str | None) -> dict | None:
    """One bank question without the adaptive gates that normally hide it."""
    interests = _values(answers, "interests")
    focus = ", ".join(interests[:2]) or "your subjects"
    if qid == "interests":
        return _q("interests", "What do you want to make videos about?", list(seeds or []), multi=True,
                  required=True, hint="Pick or type up to five. Suggestions come from your channel.")
    if qid == "expertise":
        return _q("expertise", "How well do you know these subjects?", EXPERTISE, multi=False)
    if qid == "content":
        return _q("content", "What kind of videos do you want to make?", CONTENT, multi=True,
                  required=True)
    if qid == "recording":
        return _q("recording", "What can you actually record?", RECORDING, multi=True, required=True,
                  hint="Ideas that need anything else are flagged as not producible.")
    if qid == "time":
        return _q("time", "How much time can you give the channel each week?", TIME, multi=False,
                  required=True)
    if qid == "languages":
        languages = list(LANGUAGES)
        if channel_language and not _option(languages, channel_language.split("-")[0]):
            languages.insert(0, _o(channel_language, channel_language))
        return _q("languages", "Which languages will you publish in?", languages, multi=True)
    if qid == "goals":
        return _q("goals", "What should the channel do for you?", GOALS, multi=True)
    if qid == "audience":
        expertise = _ids(answers, "expertise")
        audiences = ([_o("pros", "Professionals in my field"),
                      _o("intermediate", "People who know the basics"),
                      _o("beginners", "Beginners")] if expertise & {"pro", "experienced"}
                     else [_o("beginners", "Complete beginners"),
                           _o("same_problem", "People with the same problem I had"),
                           _o("hobbyists", "Hobbyists like me")])
        content = _ids(answers, "content")
        if content & {"stories", "compilations", "commentary"}:
            audiences.append(_o("general", "General viewers looking to be entertained"))
        return _q("audience", "Who are the videos mainly for?", audiences, multi=True,
                 group="followup")
    if qid == "firsthand":
        return _q("firsthand", f"Which parts of {focus} can you speak about first-hand?",
                  [_o(i, i) for i in interests[:5]]
                  + [_o("tools", "The tools and workflows I use every day"),
                     _o("mistakes", "Mistakes I made and fixed")],
                  multi=True, group="followup")
    if qid == "length":
        time_id = next(iter(_ids(answers, "time")), None)
        rank = [t["id"] for t in TIME].index(time_id) if _option(TIME, time_id) else None
        lengths = LENGTHS[:2] if rank == 0 else LENGTHS[:3] if rank == 1 else LENGTHS
        return _q("length", "How long should a typical video be?", lengths, multi=True,
                 group="followup")
    if qid == "cadence":
        time_id = next(iter(_ids(answers, "time")), None)
        rank = [t["id"] for t in TIME].index(time_id) if _option(TIME, time_id) else None
        cadences = CADENCES[: 2 + (rank or 0) + (1 if (rank or 0) >= 2 else 0)] if rank is not None \
            else CADENCES
        return _q("cadence", "How often do you want to publish?", cadences, multi=False,
                 group="followup")
    if qid == "tone":
        tones = list(TONES)
        if _ids(answers, "content") & {"compilations", "stories"}:
            tones.append(_o("inspirational", "Inspirational and motivational"))
        return _q("tone", "How should your videos feel?", tones, multi=True, group="creative")
    if qid == "avoid":
        return _q("avoid", "Anything you never want to cover or show?", AVOIDS, multi=True,
                 group="creative")
    if qid == "competitor_focus":
        return _q("competitor_focus",
                  "Which channels or creators are closest to what you want to make?",
                  _COMPETITOR_FOCUS, multi=True, group="audit",
                  hint="Names are enough; we use them in research.")
    return None


def _apply_audit_fed_questions(out: list[dict], answers: dict, seeds: list[dict] | None,
                               channel_language: str | None, context: dict | None,
                               intel: dict | None) -> list[dict]:
    targets = audit_gap_targets(context, intel, answers)
    if not targets:
        return out
    insert_at = 1 if out and out[0]["id"] == "interests" else 0
    fed = 0
    for target in targets:
        if fed >= MAX_AUDIT_FOLLOWUPS or len(out) >= MAX_QUESTIONNAIRE_QUESTIONS:
            break
        qid, why = target["qid"], target["why"]
        existing = next((i for i, q in enumerate(out) if q["id"] == qid), None)
        if existing is not None:
            q = {**out.pop(existing), "why": why, "source": "audit_context"}
            if existing < insert_at:
                insert_at -= 1
        else:
            q = _standalone_bank_question(qid, answers, seeds, channel_language)
            if q is None:
                continue
            q = {**q, "why": why, "source": "audit_context"}
        out.insert(min(insert_at, len(out)), q)
        insert_at += 1
        fed += 1
    return out


def load_audit_inputs(channel_id: str, facts: dict | None = None) -> tuple[dict | None, dict | None]:
    """Context and intelligence for audit-fed questions; both None when no
    audit has run yet."""
    try:
        rows = db.read(
            "SELECT display_name, description, video_count, subscriber_count, language, category, "
            "niche, niches, resolved_handle, persona, strategy, context, context_version "
            "FROM creator_channels WHERE id = %s", (channel_id,))
    except Exception:  # noqa: BLE001 - treat as no audit context
        return None, None
    if not rows or int(rows[0][12] or 0) <= 0:
        return None, None
    context = _as_dict(rows[0][11])
    if not context:
        return None, None
    row = {"display_name": rows[0][0], "description": rows[0][1], "video_count": rows[0][2],
           "subscriber_count": rows[0][3], "language": rows[0][4], "category": rows[0][5],
           "niche": rows[0][6], "niches": rows[0][7], "resolved_handle": rows[0][8],
           "persona": rows[0][9], "strategy": rows[0][10]}
    return context, gather_intel(channel_id, row, facts)


def progress(qs: list[dict], answers: dict, skipped) -> dict:
    skipped = set(skipped or [])
    settled = [q for q in qs if _values(answers, q["id"]) or q["id"] in skipped]
    left = len(qs) - len(settled)
    missing = [q["id"] for q in qs if q.get("required") and not _values(answers, q["id"])]
    return {"answered": len(settled), "total": len(qs),
            "estimated_seconds_left": left * SECONDS_PER_QUESTION,
            "missing_required": missing, "ready": not missing}


# --- answers: storage -------------------------------------------------------------

def _as_dict(value) -> dict:
    if isinstance(value, str):
        try:
            value = json.loads(value)
        except ValueError:
            return {}
    return value if isinstance(value, dict) else {}


def _as_list(value) -> list:
    if isinstance(value, str):
        try:
            value = json.loads(value)
        except ValueError:
            return []
    return value if isinstance(value, list) else []


def _now() -> datetime.datetime:
    return datetime.datetime.now(datetime.timezone.utc)


def _iso(value) -> str | None:
    return value.isoformat() if hasattr(value, "isoformat") else value


def _parse_time(value) -> datetime.datetime | None:
    if isinstance(value, datetime.datetime):
        return value if value.tzinfo else value.replace(tzinfo=datetime.timezone.utc)
    try:
        parsed = datetime.datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=datetime.timezone.utc)


def _days(value, now: datetime.datetime | None = None) -> float | None:
    when = _parse_time(value)
    if when is None:
        return None
    return round(max(0.0, ((now or _now()) - when).total_seconds() / 86400), 1)


def load_answers(channel_id: str) -> dict:
    """The stored questionnaire; an empty one when none (or before 0082)."""
    try:
        rows = db.read("SELECT answers, skipped, followups, revision, completed_at, updated_at "
                       "FROM channel_profile_answers WHERE channel_id = %s", (channel_id,))
    except Exception:  # noqa: BLE001 - before migration 0082 there is nothing stored
        return {"answers": {}, "skipped": [], "followups": {}, "revision": 0,
                "completed_at": None, "updated_at": None, "migrated": False}
    if not rows:
        return {"answers": {}, "skipped": [], "followups": {}, "revision": 0,
                "completed_at": None, "updated_at": None, "migrated": True}
    r = rows[0]
    return {"answers": _as_dict(r[0]), "skipped": _as_list(r[1]), "followups": _as_dict(r[2]),
            "revision": int(r[3] or 0), "completed_at": _iso(r[4]), "updated_at": _iso(r[5]),
            "migrated": True}


def channel_facts(channel_id: str) -> dict:
    """What the questionnaire seeds its first question from. DB only."""
    rows = db.read("SELECT display_name, description, niche, niches, language, category "
                   "FROM creator_channels WHERE id = %s", (channel_id,))
    if not rows:
        return {}
    name, description, niche, niches, language, category = rows[0]
    labels = [r[0] for r in db.read(
        "SELECT label FROM channel_interests WHERE channel_id = %s AND status = 'active' "
        "ORDER BY priority DESC, created_at LIMIT 12", (channel_id,))]
    return {"display_name": name, "description": description, "niche": niche,
            "niches": niches if isinstance(niches, list) else [], "language": language,
            "category": category, "interest_labels": labels}


def _model_questions(followups: dict) -> list[dict]:
    return [q for q in followups.get("questions") or [] if isinstance(q, dict)]


def questionnaire(channel_id: str, stored: dict | None = None,
                  facts: dict | None = None) -> dict:
    stored = stored if stored is not None else load_answers(channel_id)
    facts = facts if facts is not None else channel_facts(channel_id)
    answers = stored["answers"]
    seeds = interest_seeds(facts)
    # A custom interest the creator typed stays visible as an option.
    for value in _values(answers, "interests"):
        if value.lower() not in (s["id"].lower() for s in seeds):
            seeds.append({"id": value, "label": value, "from": "your answer"})
    audit_context, audit_intel = load_audit_inputs(channel_id, facts)
    qs = questions(answers, seeds, _model_questions(stored["followups"]), facts.get("language"),
                    audit_context, audit_intel)
    known = {q["id"] for q in qs}
    return {
        "questions": qs,
        "answers": {k: v for k, v in answers.items() if k in known},
        "skipped": [s for s in stored["skipped"] if s in known],
        "progress": progress(qs, answers, stored["skipped"]),
        "complete": bool(stored.get("completed_at")),
        "completed_at": stored.get("completed_at"),
        "updated_at": stored.get("updated_at"),
        "revision": stored.get("revision", 0),
        "followups": public_followups(stored["followups"]),
        "migrated": stored.get("migrated", True),
    }


def _normalise_answers(raw: dict, allowed: set[str]) -> dict:
    if not isinstance(raw, dict):
        raise HTTPException(422, "answers must be an object of question id -> values")
    out = {}
    for qid, value in raw.items():
        qid = str(qid)
        if qid not in allowed:
            raise HTTPException(422, f"unknown question {qid!r}")
        out[qid] = _values({qid: value}, qid)
    return out


def save_answers(user_id: str, channel_id: str, payload: dict) -> dict:
    """Merge answers (an empty list clears one) and skips; returns the
    questionnaire as it now applies."""
    payload = payload if isinstance(payload, dict) else {}
    stored = load_answers(channel_id)
    if not stored.get("migrated", True):
        raise HTTPException(503, "the questionnaire migration (0082) is not applied yet")
    facts = channel_facts(channel_id)
    current = questionnaire(channel_id, stored, facts)
    # Ids valid now, or valid once this very request's answers are applied.
    allowed = {q["id"] for q in current["questions"]}
    incoming = payload.get("answers") or {}
    preview = {**stored["answers"], **{k: v for k, v in (incoming if isinstance(incoming, dict)
                                                          else {}).items()}}
    allowed |= {q["id"] for q in questions(preview, [{"id": "x", "label": "x"}],
                                           _model_questions(stored["followups"]))}
    updates = _normalise_answers(incoming, allowed)
    answers = dict(stored["answers"])
    for qid, values in updates.items():
        if values:
            answers[qid] = values
        else:
            answers.pop(qid, None)
    skipped = [s for s in stored["skipped"] if s not in updates]
    for qid in payload.get("skip") or []:
        if str(qid) in allowed and str(qid) not in skipped and not answers.get(str(qid)):
            skipped.append(str(qid))
    with db.session() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "INSERT INTO channel_profile_answers (channel_id, answers, skipped, revision, "
                "updated_by) VALUES (%s, %s, %s, 1, %s) ON CONFLICT (channel_id) DO UPDATE SET "
                "answers = EXCLUDED.answers, skipped = EXCLUDED.skipped, "
                "revision = channel_profile_answers.revision + 1, "
                "updated_by = EXCLUDED.updated_by, updated_at = now()",
                (channel_id, json.dumps(answers), json.dumps(skipped), user_id))
    return questionnaire(channel_id, None, facts)


# --- the one light model call for follow-ups ------------------------------------

FOLLOWUP_SYSTEM = (
    "You help a YouTube creator set up their channel. Ask at most two short "
    "multiple-choice questions that are specific to the subjects they chose and "
    "would change which videos suit them (a sub-topic, the depth, access to "
    "material). Never ask about anything already answered. Reply with one JSON "
    "object only."
)
FOLLOWUP_SCHEMA = {
    "type": "object", "required": ["questions"],
    "properties": {"questions": {"type": "array", "maxItems": 2, "items": {
        "type": "object", "required": ["prompt", "options"],
        "properties": {"prompt": {"type": "string", "minLength": 8, "maxLength": 160},
                       "multi": {"type": "boolean"},
                       "options": {"type": "array", "minItems": 2, "maxItems": 5,
                                   "items": {"type": "string", "maxLength": 60}}}}}},
}


def _followup_fingerprint(answers: dict) -> str:
    core = {k: sorted(_values(answers, k)) for k in ("interests", "expertise", "content")}
    return hashlib.sha256(json.dumps(core, sort_keys=True).encode()).hexdigest()[:16]


def followup_prompt(answers: dict) -> str:
    qs = questions(answers, [{"id": v, "label": v} for v in _values(answers, "interests")])
    lines = ["What the creator answered:"]
    for q in qs:
        values = _labels(q["options"], _values(answers, q["id"]))
        if values:
            lines.append(f"- {q['prompt']} -> {'; '.join(values)}")
    lines.append("Already asked (never repeat): " + ", ".join(q["id"] for q in qs))
    lines.append('JSON shape: {"questions":[{"prompt":"...?","multi":true,'
                 '"options":["...","..."]}]}')
    return "\n".join(lines)


def shape_followups(raw) -> list[dict]:
    from .channel_context import _unsafe

    out = []
    for i, item in enumerate((raw or {}).get("questions") or [] if isinstance(raw, dict) else []):
        if not isinstance(item, dict):
            continue
        prompt = _clean_text(item.get("prompt"), 160)
        options = [_clean_text(o, 60) for o in item.get("options") or [] if _clean_text(o, 60)]
        if len(prompt) < 8 or len(options) < 2 or _unsafe(prompt):
            continue
        out.append({"id": f"model_{i + 1}", "prompt": prompt, "hint": None,
                    "multi": bool(item.get("multi", True)),
                    "options": [_o(f"m{i + 1}_{j}", text) for j, text in enumerate(options[:5])],
                    "allow_custom": True, "required": False,
                    "why": "suggested by your local model from your interests"})
        if len(out) >= 2:
            break
    return out


def public_followups(f: dict) -> dict:
    return {k: f.get(k) for k in ("state", "detail", "job_id", "asked_at", "model")
            if f.get(k) is not None} or {"state": "not_requested"}


def _store_followups(channel_id: str, followups: dict) -> None:
    db.write_one("UPDATE channel_profile_answers SET followups = %s, updated_at = now() "
                 "WHERE channel_id = %s", (json.dumps(followups), channel_id))


def _poll_followups(channel_id: str, f: dict) -> dict:
    """Settle a queued follow-up job once it has finished or expired."""
    if f.get("state") not in ("queued", "running") or not f.get("job_id"):
        return f
    rows = db.read("SELECT state, result, error FROM jobs WHERE id = %s", (f["job_id"],))
    expired = float(f.get("deadline_epoch") or 0) < time.time()
    if not rows or rows[0][0] == "failed" or (expired and rows[0][0] != "done"):
        f = {**f, "state": "failed",
             "detail": "the model did not answer in time; the questions above are enough"
             if expired else ((rows[0][2] if rows else None) or "the model call failed")[:200]}
    elif rows[0][0] == "done":
        result = _as_dict(rows[0][1])
        try:
            from .remote_inference import _parse_output

            output = result.get("output")
            parsed = output if isinstance(output, dict) else _parse_output(str(output or ""))
        except Exception:  # noqa: BLE001 - an unusable answer is a failure, not questions
            parsed = {}
        qs = shape_followups(parsed)
        f = {**f, "state": "done" if qs else "failed", "questions": qs,
             "model": result.get("model"),
             "detail": None if qs else "the model's questions were unusable"}
    else:
        f = {**f, "state": rows[0][0]}
    _store_followups(channel_id, f)
    return f


def request_followups(user: dict, channel_id: str) -> dict:
    """Ask the model, at most once per set of core answers, for two
    interest-specific questions. Never blocks: the job runs on the creator's
    device and the questionnaire works without it."""
    from . import execution, onboarding, remote_inference
    from .config import settings

    stored = load_answers(channel_id)
    answers = stored["answers"]
    f = dict(stored["followups"])
    if not _values(answers, "interests"):
        raise HTTPException(422, "answer what the channel is about first")
    fingerprint = _followup_fingerprint(answers)
    if f.get("fingerprint") == fingerprint and f.get("state") in ("queued", "running", "done"):
        return questionnaire(channel_id, {**stored, "followups": _poll_followups(channel_id, f)})
    today = _now().date().isoformat()
    calls = int(f.get("calls") or 0) if f.get("day") == today else 0
    if calls >= MAX_FOLLOWUP_CALLS_PER_DAY:
        f = {**f, "state": "limited", "detail": "follow-up suggestions are used up for today"}
    elif not execution.is_remote():
        f = {"state": "not_configured", "detail": "no local model is configured"}
    else:
        device = onboarding.device_state(user["id"])
        if device != "ready":
            f = {"state": device, "fingerprint": fingerprint, "day": today, "calls": calls,
                 "detail": {"no_device": "no computer is paired to run the model",
                            "device_offline": "your paired computer is offline"}.get(
                                device, "the local model could not be reached")}
        else:
            prompt = followup_prompt(answers)
            model = remote_inference.worker_model(FOLLOWUP_KIND) or None
            body = {"system": FOLLOWUP_SYSTEM, "prompt": prompt, "schema": FOLLOWUP_SCHEMA,
                    "kind": FOLLOWUP_KIND, "model": model,
                    "deployment_id": settings.resolved_deployment_id,
                    "order_epoch": round(time.time(), 3),
                    "deadline_epoch": round(time.time() + FOLLOWUP_DEADLINE_SECONDS, 3)}
            key = remote_inference._key(user["id"], FOLLOWUP_KIND, model or "", FOLLOWUP_SYSTEM,
                                        prompt, FOLLOWUP_SCHEMA)
            with db.session() as conn:
                with conn.cursor() as cur:
                    # The capability column must match the stamped model: a
                    # hardcoded TEXT_INFERENCE let the device accept the job
                    # without a creative model and fall back silently.
                    job_id = remote_inference._enqueue(
                        cur, user["id"], remote_inference._capability(FOLLOWUP_KIND), key, body)
            f = {"state": "queued", "job_id": job_id, "fingerprint": fingerprint, "day": today,
                 "calls": calls + 1, "asked_at": _now().isoformat(),
                 "deadline_epoch": body["deadline_epoch"]}
    if stored.get("migrated", True):
        db.write_one(
            "INSERT INTO channel_profile_answers (channel_id, followups) VALUES (%s, %s) "
            "ON CONFLICT (channel_id) DO UPDATE SET followups = EXCLUDED.followups, "
            "updated_at = now()", (channel_id, json.dumps(f)))
    return questionnaire(channel_id, {**stored, "followups": f})


def refresh_followups(channel_id: str) -> dict:
    stored = load_answers(channel_id)
    f = stored["followups"]
    if f.get("state") in ("queued", "running"):
        stored = {**stored, "followups": _poll_followups(channel_id, f)}
    return questionnaire(channel_id, stored)


# --- answers -> persona (the creator's own facts) ----------------------------------

def answer_labels(answers: dict, qs: list[dict] | None = None) -> dict[str, list[str]]:
    """{question id: human labels} for every answered question."""
    qs = qs or questions(answers, [{"id": v, "label": v} for v in _values(answers, "interests")])
    out = {}
    for q in qs:
        values = _values(answers, q["id"])
        if values:
            out[q["id"]] = _labels(q["options"], values)
    return out


def _wrap(values: list[str], options: list[dict] | None = None, shape: str = "auto"):
    """A persona value with its provenance. ``shape``: "text" joins (keys the
    research prompts concatenate as text), "list" always a list (keys merged as
    lists), "auto" a single value or a list."""
    ids = {o["id"] for o in options or []}
    provenance = "USER_SELECTED" if options and all(
        v in ids or v in {o["label"] for o in options} for v in values) else "USER_SUPPLIED"
    value = ("; ".join(values) if shape == "text" else list(values) if shape == "list"
             else values if len(values) != 1 else values[0])
    return {"value": value, "provenance": provenance}


def capability_text(answers: dict) -> str:
    rec = _ids(answers, "recording")
    can = _labels(RECORDING, [r["id"] for r in RECORDING if r["id"] in rec])
    can += [v for v in _values(answers, "recording") if not _option(RECORDING, v)]
    cannot = [r["label"] for r in RECORDING if r["id"] not in rec and r["id"] in ("camera", "screen", "voice")]
    text = "Can record: " + (", ".join(can) or "not stated")
    if cannot:
        text += ". Cannot: " + ", ".join(c.lower() for c in cannot)
    return text


def persona_from_answers(answers: dict, persona: dict | None) -> dict:
    """The existing persona with the questionnaire's answers written over the
    keys research and ideation prompts read. Other keys are kept."""
    out = dict(persona or {})
    labels = answer_labels(answers)

    def put(key, qid, options=None, values=None, shape="auto"):
        vals = values if values is not None else labels.get(qid)
        if vals:
            out[key] = _wrap(vals, options, shape)

    # Shapes follow how intelligence.creator_context / channel_context read them:
    # audience/format/time are concatenated as text, avoid/goals merged as lists.
    put("niche", "interests", values=labels.get("interests", [])[:1] or None, shape="text")
    put("interests", "interests", shape="list")
    put("expertise", "expertise", EXPERTISE, shape="list")
    put("expertise_areas", "firsthand", shape="list")
    put("formats", "content", CONTENT, shape="list")
    put("format", "content", CONTENT, shape="text")
    put("production_capabilities", "recording", RECORDING, shape="list")
    if labels.get("recording"):
        out["equipment"] = {"value": capability_text(answers), "provenance": "USER_SELECTED"}
    put("recording_constraints", "time", TIME, shape="text")
    put("time_availability", "time", TIME, shape="text")
    put("audience", "audience", shape="text")
    put("goals", "goals", GOALS, shape="list")
    put("tone", "tone", TONES, shape="list")
    put("avoid_subjects", "avoid", AVOIDS, shape="list")
    put("avoid_topics", "avoid", AVOIDS, shape="list")
    put("preferred_duration", "length", LENGTHS, shape="list")
    put("publishing_cadence", "cadence", CADENCES, shape="text")
    put("language_strategy", "language_strategy", LANG_STRATEGY, shape="text")
    put("monetisation", "monetise", MONETISE, shape="list")
    langs = _values(answers, "languages")
    if langs:
        out["language"] = {"value": langs[0], "provenance": "USER_SELECTED"}
        if len(langs) > 1:
            out["languages"] = {"value": langs, "provenance": "USER_SELECTED"}
    out["questionnaire"] = {"schema": SCHEMA_VERSION, "at": _now().isoformat()}
    return out


def complete(user: dict, channel_id: str) -> dict:
    """Finish the questionnaire: the answers become a persona version and the
    channel intelligence job is queued to propose a strategy."""
    from . import channel_context, creators

    stored = load_answers(channel_id)
    view = questionnaire(channel_id, stored)
    if not view["progress"]["ready"]:
        raise HTTPException(422, "answer these first: " + ", ".join(view["progress"]["missing_required"]))
    rows = db.read("SELECT persona FROM creator_channels WHERE id = %s", (channel_id,))
    persona = persona_from_answers(stored["answers"], _as_dict(rows[0][0]) if rows else {})
    with db.session() as conn:
        with conn.cursor() as cur:
            creators._save_version(cur, channel_id, "persona", persona, user["id"])
            cur.execute("UPDATE channel_profile_answers SET completed_at = now(), "
                        "updated_at = now() WHERE channel_id = %s", (channel_id,))
    audit = channel_context.start_audit(user, channel_id, "strategy")
    return {"profile": questionnaire(channel_id), "audit": audit}


# --- text helpers for the intelligence ---------------------------------------------

_STOP = set(
    "a an and are as at be been but by can could do does did for from get got has have how i "
    "if in into is it its just like make me more most my new no not now of on or our out over "
    "so than that the their them then there these they this those to too up us use using vs "
    "was we what when where which who why will with without you your yourself video videos "
    "short shorts youtube viral part best top one two three way ways every all any here day "
    "edit edits".split())
_WORD = re.compile(r"[a-z0-9][a-z0-9+]*")


def terms(text: str | None) -> set[str]:
    """Significant words of a title or label, lightly stemmed."""
    out = set()
    for word in _WORD.findall(str(text or "").lower()):
        if len(word) > 5 and word.endswith("ing"):
            word = word[:-3]
        elif len(word) > 3 and word.endswith("s") and not word.endswith("ss"):
            word = word[:-1]
        if len(word) >= 3 and word not in _STOP:
            out.add(word)
    return out


def matches(label_terms: set[str], text_terms: set[str]) -> bool:
    if not label_terms:
        return False
    need = 1 if len(label_terms) == 1 else 2
    return len(label_terms & text_terms) >= need


def clean_title(text: str | None, limit: int = 140) -> str:
    """A title or question without hashtags and emoji, for display."""
    text = re.sub(r"#\w+", " ", str(text or ""))
    text = "".join(ch for ch in text if ch.isalnum() or ch.isspace() or ch in "?!.,'&:()-/+%$")
    return " ".join(text.split())[:limit]


def _h(text: str) -> str:
    return hashlib.sha256(str(text).encode()).hexdigest()[:12]


# --- 2. channel intelligence: what the job reads --------------------------------------

def _stored_videos(row: dict, facts: dict | None) -> tuple[list[dict], str]:
    """Video titles from this audit's public fetch, else the ones the last
    audit stored. (list, where they came from)."""
    youtube = (facts or {}).get("youtube") or {}
    if youtube.get("status") == "ok" and youtube.get("videos"):
        vids = youtube["videos"]
        origin = "fetched from the public YouTube channel by this audit"
    else:
        fields = _as_dict(row.get("context")).get("fields") or {}
        vids = ((fields.get("recent_uploads") or {}).get("items") or [])
        origin = "stored by an earlier channel audit"
    out = []
    for v in vids[:25]:
        if isinstance(v, dict) and v.get("title"):
            out.append({k: v.get(k) for k in ("title", "url", "published_at", "views",
                                                "duration_seconds")})
    performs = ((_as_dict(row.get("context")).get("fields") or {}).get("what_performs") or {})
    for item in performs.get("items") or []:
        for v in out:
            if v["title"] == item.get("title"):
                v["relative_to_median"] = item.get("relative_to_median")
    return out, origin


def gather_intel(channel_id: str, row: dict, facts: dict | None = None,
                 budget: float = INTEL_BUDGET_SECONDS) -> dict:
    """Everything the strategy is built from, read once and checkpointed.

    DB only (no provider call); each read is bounded and a read that fails or
    runs past the budget is recorded under ``partial``, never guessed.
    """
    deadline = time.monotonic() + budget
    out: dict = {"at": _now().isoformat(), "partial": []}
    stored = load_answers(channel_id)
    out["answers"] = stored["answers"]
    out["answers_revision"] = stored.get("revision", 0)
    out["public"] = {k: row.get(k) for k in ("display_name", "description", "video_count",
                                              "subscriber_count", "language", "category",
                                              "niche", "niches", "resolved_handle")}
    out["videos"], out["videos_origin"] = _stored_videos(row, facts)
    persona = _as_dict(row.get("persona"))
    out["persona_differentiation"] = _clean_text(
        (persona.get("differentiation") or {}).get("value")
        if isinstance(persona.get("differentiation"), dict) else persona.get("differentiation"), 200)

    def read(name, fn):
        if time.monotonic() > deadline:
            out["partial"].append({"what": name, "reason": "the intelligence read budget ran out"})
            return
        try:
            fn()
        except Exception as exc:  # noqa: BLE001 - recorded, never silent
            out["partial"].append({"what": name, "reason": f"{type(exc).__name__}: {str(exc)[:120]}"})

    def ideas():
        rows = db.read(
            "SELECT id::text, title, status, coalesce(production_status, 'idea'), "
            "coalesce(script_state, 'none'), updated_at, created_at, rejection_reason "
            "FROM video_ideas WHERE channel_id = %s ORDER BY updated_at DESC LIMIT 200",
            (channel_id,))
        out["ideas"] = [{"id": r[0], "title": r[1], "status": r[2], "production_status": r[3],
                         "script_state": r[4], "updated_at": _iso(r[5]), "created_at": _iso(r[6]),
                         "rejection_reason": r[7]} for r in rows]

    def interests():
        rows = db.read(
            "SELECT id::text, label, status, source, last_researched_at FROM channel_interests "
            "WHERE channel_id = %s ORDER BY priority DESC, created_at LIMIT 60", (channel_id,))
        out["interests"] = [{"id": r[0], "label": r[1], "status": r[2], "source": r[3],
                             "last_researched_at": _iso(r[4])} for r in rows]

    def demand():
        rows = db.read(
            "SELECT id::text, provider, subject, question, classification, retrieved_at, "
            "source_url FROM demand_signals WHERE channel_id = %s "
            "ORDER BY retrieved_at DESC NULLS LAST LIMIT 120", (channel_id,))
        out["demand"] = [{"id": r[0], "provider": r[1], "subject": r[2], "question": r[3],
                          "classification": r[4], "retrieved_at": _iso(r[5]), "url": r[6]}
                         for r in rows]

    def evidence():
        rows = db.read(
            "SELECT count(*), max(e.retrieved_at), min(e.retrieved_at) FROM evidence_items e "
            "JOIN topics t ON t.id = e.topic_id WHERE t.channel_id = %s", (channel_id,))
        count, newest, oldest = rows[0] if rows else (0, None, None)
        titles = db.read(
            "SELECT e.title FROM evidence_items e JOIN topics t ON t.id = e.topic_id "
            "WHERE t.channel_id = %s AND e.provider = 'youtube' AND e.title IS NOT NULL "
            "ORDER BY e.retrieved_at DESC LIMIT 60", (channel_id,))
        out["evidence"] = {"count": int(count or 0), "newest_at": _iso(newest),
                           "oldest_at": _iso(oldest), "titles": [t[0] for t in titles]}

    def competitors():
        rows = db.read(
            "SELECT id::text, coalesce(display_name, resolved_handle, ref), why_relevant, "
            "content_pillars, video_formats, observations, subscriber_count FROM reference_channels "
            "WHERE channel_id = %s AND NOT archived ORDER BY created_at DESC LIMIT 10",
            (channel_id,))
        comps = []
        for r in rows:
            vids = db.read("SELECT title FROM reference_videos WHERE reference_channel_id = %s "
                           "AND title IS NOT NULL ORDER BY created_at DESC LIMIT 5", (r[0],))
            comps.append({"id": r[0], "name": r[1], "why": r[2],
                          "pillars": _as_list(r[3]), "formats": _as_list(r[4]),
                          "observations": r[5], "subscribers": r[6],
                          "videos": [v[0] for v in vids]})
        out["competitors"] = comps

    def runs():
        rows = db.read(
            "SELECT count(*), count(*) FILTER (WHERE status IN ('done', 'completed', "
            "'partially_completed', 'budget_exhausted')), max(finished_at) FROM research_runs "
            "WHERE channel_id = %s", (channel_id,))
        total, finished, last = rows[0] if rows else (0, 0, None)
        out["runs"] = {"total": int(total or 0), "finished": int(finished or 0),
                       "last_finished_at": _iso(last)}

    def proposals():
        current = current_proposals(channel_id)
        out["previous"] = {k: ({"version": p["version"], "inputs": p.get("inputs") or {},
                                "summary": strategy_summary(p.get("strategy") or {})}
                               if p else None) for k, p in current.items()}

    for name, fn in (("ideas", ideas), ("interests", interests), ("demand", demand),
                     ("evidence", evidence), ("competitors", competitors), ("runs", runs),
                     ("proposals", proposals)):
        read(name, fn)
    for key, empty in (("ideas", []), ("interests", []), ("demand", []), ("competitors", []),
                       ("evidence", {"count": 0, "titles": []}), ("runs", {}),
                       ("previous", {"approved": None, "draft": None})):
        out.setdefault(key, empty)
    return out


# --- 2b. the deterministic strategy ----------------------------------------------------

SECTIONS = (
    ("positioning", "Positioning", "text"),
    ("audience_segments", "Audience segments", "items"),
    ("content_pillars", "Content pillars", "items"),
    ("niches", "Niches", "items"),
    ("formats", "Formats", "items"),
    ("creative_approach", "Creative approach", "items"),
    ("production_constraints", "Production constraints", "items"),
    ("recommended_strategy", "Recommended strategy", "items"),
    ("initial_topics", "Initial topics", "items"),
    ("strengths", "Strengths and differentiation", "items"),
    ("research_opportunities", "Research opportunities", "items"),
)
SECTION_KEYS = tuple(k for k, _, _ in SECTIONS)
SECTION_LABELS = {k: label for k, label, _ in SECTIONS}
SECTION_KIND = {k: kind for k, _, kind in SECTIONS}
UNCERTAINTY = ("low", "medium", "high")
_DATA_KINDS = ("video", "demand", "evidence", "competitor", "idea", "research", "channel")


def basis(kind: str, text: str, ref: str | None = None, **extra) -> dict:
    out = {"kind": kind, "text": _clean_text(text, 220)}
    if ref:
        out["ref"] = str(ref)[:200]
    out.update({k: v for k, v in extra.items() if v is not None})
    return out


def uncertainty(items: list[dict], *, derived: bool = False) -> str:
    """How sure the strategy is of one item, from what it rests on.

    low    - the creator said it (an answer or an edit) and nothing was inferred;
    medium - inferred from an answer (a planning assumption) or from at least
             three stored data points, or corroborated by two kinds of source;
    high   - one or two data points, or a model suggestion alone.
    """
    kinds = [b.get("kind") for b in items or []]
    stated = any(k in ("answer", "edit") for k in kinds)
    data = [k for k in kinds if k in _DATA_KINDS]
    if stated and not derived:
        return "low"
    if stated or len(data) >= 3 or len(set(data)) >= 2:
        return "medium"
    return "high"


def _item(label: str, base: list[dict], *, provenance: str, derived: bool = False,
          detail: str | None = None, level: str | None = None, **extra) -> dict:
    """``level`` overrides the computed uncertainty for a plain count of rows."""
    if provenance == "model_inference" and not level:
        # A model suggestion is never "low": medium when it cites real rows.
        level = "medium" if any(b.get("kind") not in ("model",) for b in base) else "high"
    out = {"label": _clean_text(label, 200), "basis": base[:6],
           "uncertainty": level or uncertainty(base, derived=derived), "provenance": provenance}
    if detail:
        out["detail"] = _clean_text(detail, 300)
    out.update({k: v for k, v in extra.items() if v is not None})
    return out


def _section(key: str, *, value: str | None = None, items: list[dict] | None = None,
             base: list[dict] | None = None, provenance: str = "derived",
             derived: bool = True) -> dict:
    items = items or []
    if base is None:
        base = [b for it in items[:3] for b in it.get("basis", [])[:2]]
    if items and value is None:
        ranks = [UNCERTAINTY.index(it.get("uncertainty", "high")) for it in items]
        level = UNCERTAINTY[round(sum(ranks) / len(ranks))]
    else:
        level = uncertainty(base, derived=derived) if base else "high"
    return {"key": key, "label": SECTION_LABELS[key], "kind": SECTION_KIND[key],
            "value": value, "items": items, "basis": base[:6], "uncertainty": level,
            "provenance": provenance, "edited": False}


def _answer_basis(answers: dict, qid: str, labels: dict) -> list[dict]:
    if not labels.get(qid):
        return []
    return [basis("answer", f"You answered: {'; '.join(labels[qid])[:180]}", qid)]


def _support(label: str, intel: dict) -> dict:
    """Stored rows that mention a subject, by kind, with a few examples."""
    lt = terms(label)
    found = {"demand": [], "videos": [], "ideas": [], "evidence": 0, "competitors": []}
    for d in intel.get("demand") or []:
        if matches(lt, terms(f"{d.get('subject')} {d.get('question')}")):
            found["demand"].append(d)
    for v in intel.get("videos") or []:
        if matches(lt, terms(v.get("title"))):
            found["videos"].append(v)
    for i in intel.get("ideas") or []:
        if i.get("status") != "rejected" and matches(lt, terms(i.get("title"))):
            found["ideas"].append(i)
    for t in (intel.get("evidence") or {}).get("titles") or []:
        if matches(lt, terms(t)):
            found["evidence"] += 1
    for c in intel.get("competitors") or []:
        text = " ".join([str(c.get("name") or ""), str(c.get("why") or ""),
                         " ".join(map(str, c.get("pillars") or [])), " ".join(c.get("videos") or [])])
        if matches(lt, terms(text)):
            found["competitors"].append(c)
    return found


def _support_basis(found: dict) -> list[dict]:
    out = []
    for d in found["demand"][:2]:
        out.append(basis("demand", f"Audience question: {clean_title(d.get('question') or d.get('subject'))}",
                         d.get("id"), at=str(d.get("retrieved_at") or "")[:10] or None))
    for v in found["videos"][:2]:
        out.append(basis("video", f"Your video: {clean_title(v.get('title'))}", v.get("url")))
    for c in found["competitors"][:1]:
        out.append(basis("competitor", f"Saved competitor: {c.get('name')}", c.get("id")))
    for i in found["ideas"][:1]:
        out.append(basis("idea", f"Existing idea: {clean_title(i.get('title'))}", i.get("id")))
    if found["evidence"]:
        out.append(basis("evidence", f"{found['evidence']} stored research results mention it",
                         "evidence_items"))
    return out


def _support_text(found: dict) -> str:
    parts = []
    for key, word in (("demand", "audience question"), ("videos", "of your videos"),
                      ("ideas", "idea"), ("competitors", "competitor")):
        n = len(found[key])
        if n:
            parts.append(f"{n} {word}{'' if n == 1 or key == 'videos' else 's'}"
                         if key != "videos" else f"{n} of your videos")
    if found["evidence"]:
        parts.append(_plural(found["evidence"], "research result"))
    return ", ".join(parts) or "no stored data mentions it yet"


def _score(found: dict) -> int:
    return (3 * len(found["demand"]) + 2 * len(found["videos"]) + len(found["ideas"])
            + 2 * len(found["competitors"]) + min(found["evidence"], 10))


def _hours_per_video(answers: dict) -> tuple[float, str]:
    lengths = [o for o in LENGTHS if o["id"] in _ids(answers, "length")]
    if not lengths:
        return 3.0, "about 3 hours per video (no length chosen yet)"
    hours = min(o["hours"] for o in lengths)
    label = next(o["label"] for o in lengths if o["hours"] == hours)
    return hours, f"about {_plural(hours, 'hour')} per video for {label.lower()}"


def _nouns(table: dict, answers: dict, qid: str, limit: int = 3) -> str:
    """"a, b and c" from the chosen option ids, in bank order."""
    words = [table[i] for i in table if i in _ids(answers, qid)][:limit]
    words += [v for v in _values(answers, qid) if v not in table][: max(0, limit - len(words))]
    return words[0] if len(words) == 1 else ", ".join(words[:-1]) + " and " + words[-1] if words else ""


def _plural(n: float, word: str) -> str:
    return f"{n:g} {word}" + ("" if n == 1 else "s")


def _feasible(content_id: str, recording: set[str]) -> bool:
    need = CONTENT_NEEDS.get(content_id)
    return not need or bool(need & recording) or not recording


def build_strategy(intel: dict, model: dict | None = None,
                   now: datetime.datetime | None = None) -> dict:
    """The strategy proposal, every section with basis and uncertainty.

    Pure: ``intel`` is ``gather_intel``'s checkpoint and ``model`` the shaped
    output of the job's one model call (or None). Without the model the
    strategy is complete; the model only adds items it can cite.
    """
    now = now or _now()
    answers = intel.get("answers") or {}
    labels = answer_labels(answers)
    public = intel.get("public") or {}
    notes: list[dict] = []
    unavailable: list[dict] = []
    recording = _ids(answers, "recording")
    content = _ids(answers, "content")
    interests = _values(answers, "interests")
    rec_basis = _answer_basis(answers, "recording", labels)
    time_basis = _answer_basis(answers, "time", labels)

    # --- pillars: the creator's interests, ranked by what the data supports
    support = {label: _support(label, intel) for label in interests}
    ranked = sorted(interests, key=lambda lab: (-_score(support[lab]), interests.index(lab)))
    pillars = []
    for label in ranked[:5]:
        found = support[label]
        pillars.append(_item(label, [basis("answer", "You chose this subject", "interests")]
                             + _support_basis(found), provenance="creator_answer",
                             detail=_support_text(found), score=_score(found),
                             support={"demand": len(found["demand"]), "videos": len(found["videos"]),
                                      "ideas": len(found["ideas"]), "evidence": found["evidence"],
                                      "competitors": len(found["competitors"])}))
    # Subjects the public channel lists that the creator did not pick.
    chosen_terms = set().union(*(terms(i) for i in interests)) if interests else set()
    desc_subjects = description_subjects(public.get("description"))
    for subject in desc_subjects:
        if not (terms(subject) & chosen_terms) and len(pillars) < 6:
            found = _support(subject, intel)
            pillars.append(_item(
                subject, [basis("channel", "Your public channel description lists it", "description")]
                + _support_basis(found), provenance="youtube_public",
                detail="Suggested from your channel description; you did not choose it. "
                       + _support_text(found), role="suggested", score=_score(found)))
    if desc_subjects and interests and not any(terms(s) & chosen_terms for s in desc_subjects):
        notes.append({"kind": "direction_mismatch",
                      "text": "Your public channel description is about "
                              + ", ".join(desc_subjects[:3]) + ", but you chose "
                              + ", ".join(interests[:3]) + ". Decide which one this channel is: "
                              "viewers subscribed for the first.",
                      "basis": [basis("channel", "Public channel description", "description"),
                                basis("answer", "Your chosen subjects", "interests")]})
    off_topic = [i for i in intel.get("interests") or []
                 if i.get("status") == "active" and interests
                 and not any(matches(terms(i["label"]), terms(x)) or matches(terms(x), terms(i["label"]))
                             for x in interests)]
    if off_topic:
        notes.append({"kind": "research_off_strategy",
                      "text": f"{_plural(len(off_topic), 'research topic')} outside the subjects "
                              "you chose: " + ", ".join(clean_title(i["label"], 60) for i in off_topic[:4]),
                      "basis": [basis("research", f"Research topic: {i['label']}", i["id"])
                                for i in off_topic[:3]],
                      "interest_ids": [i["id"] for i in off_topic]})

    # --- niches
    niches = []
    for n, item in enumerate(p for p in pillars if p.get("role") != "suggested"):
        niches.append({**item, "role": "primary" if n == 0 else "supporting",
                       "detail": ("Leads: most supported by your data. " if n == 0 and item.get("score")
                                  else "") + item.get("detail", "")})
    for extra in [public.get("niche")] + list(public.get("niches") or []):
        if extra and extra.lower() not in (x["label"].lower() for x in niches):
            niches.append(_item(extra, [basis("channel", "Saved as a niche of this channel", "niches")],
                                provenance="creator_answer", role="supporting"))

    # --- formats and production constraints
    hours_week = next((o["hours"] for o in TIME if o["id"] in _ids(answers, "time")), None)
    per_video, per_video_text = _hours_per_video(answers)
    formats, constraints = [], []
    lengths = labels.get("length") or []
    for cid in [c["id"] for c in CONTENT if c["id"] in content]:
        label = _option(CONTENT, cid)["label"]
        ok = _feasible(cid, recording)
        need = ", ".join(_labels(RECORDING, sorted(CONTENT_NEEDS.get(cid, set()))))
        detail = (f"Fits what you can record ({', '.join(labels.get('recording', []))})" if ok
                  else f"Needs one of: {need}. You did not pick any of them")
        if lengths:
            detail += f"; {', '.join(lengths).lower()}"
        formats.append(_item(label, _answer_basis(answers, "content", labels) + rec_basis,
                             provenance="creator_answer", derived=True, detail=detail,
                             feasible=ok))
        if not ok:
            constraints.append(_item(f"{label} is not producible with your setup",
                                     _answer_basis(answers, "content", labels) + rec_basis,
                                     provenance="derived", derived=True,
                                     detail=f"Needs one of: {need}"))
    for custom in [v for v in _values(answers, "content") if not _option(CONTENT, v)]:
        formats.append(_item(custom, _answer_basis(answers, "content", labels),
                             provenance="creator_answer", feasible=True))
    if hours_week and per_video:
        per_week = hours_week / per_video
        cadence_label = (labels.get("cadence") or [None])[0]
        wanted = next((o["per_week"] for o in CADENCES if o["id"] in _ids(answers, "cadence")), None)
        text = (f"About {per_week:.1f} videos a week fit {labels['time'][0].lower()} "
                f"({per_video_text}; a planning assumption, not a measurement)")
        constraints.append(_item(text, time_basis + _answer_basis(answers, "length", labels),
                                 provenance="derived", derived=True))
        if wanted and wanted > per_week * 1.25:
            constraints.append(_item(
                f"Publishing {cadence_label.lower()} needs more time than you have",
                time_basis + _answer_basis(answers, "cadence", labels), provenance="derived",
                derived=True, detail=f"Plan for about {per_week:.1f} a week, or choose shorter videos"))
    if recording:
        constraints.insert(0, _item(capability_text(answers), rec_basis, provenance="creator_answer"))
    if labels.get("languages"):
        constraints.append(_item("Publishes in " + ", ".join(labels["languages"]),
                                 _answer_basis(answers, "languages", labels),
                                 provenance="creator_answer"))
    if labels.get("avoid"):
        constraints.append(_item("Never: " + ", ".join(labels["avoid"]),
                                 _answer_basis(answers, "avoid", labels), provenance="creator_answer"))

    # --- audience segments
    segments = []
    goals = labels.get("goals") or []
    for aud in labels.get("audience") or []:
        need = ("learn " + (pillars[0]["label"] if pillars else "the subject") + " step by step"
                if "teach" in _ids(answers, "goals") or "Beginner" in aud
                else "be entertained" if "entertain" in aud.lower() else "go deeper")
        segments.append(_item(aud, _answer_basis(answers, "audience", labels)
                              + _answer_basis(answers, "goals", labels),
                              provenance="creator_answer", derived=bool(goals),
                              detail=f"Wants to {need}"))
    for p in pillars:
        found = support.get(p["label"]) or {"demand": []}
        qs = [d for d in found.get("demand") or []]
        if len(qs) >= 2:
            examples = "; ".join(clean_title(d.get("question") or d.get("subject"), 70) for d in qs[:2])
            segments.append(_item(f"People asking how-to questions about {p['label']}",
                                  _support_basis(found), provenance="research",
                                  detail=f"{len(qs)} stored audience questions, e.g. {examples}"))
    if not segments:
        unavailable.append({"what": "audience_segments",
                            "reason": "no audience answer and fewer than two stored audience "
                                      "questions per subject"})

    # --- creative approach
    creative = []
    for t in labels.get("tone") or []:
        creative.append(_item(f"Tone: {t}", _answer_basis(answers, "tone", labels),
                              provenance="creator_answer"))
    if labels.get("visuals"):
        creative.append(_item("Show it with " + ", ".join(v.lower() for v in labels["visuals"]),
                              _answer_basis(answers, "visuals", labels), provenance="creator_answer"))
    elif recording:
        creative.append(_item("Made with " + _nouns(RECORDING_NOUN, answers, "recording"),
                              rec_basis, provenance="creator_answer"))
    if labels.get("learning_style"):
        creative.append(_item(labels["learning_style"][0],
                              _answer_basis(answers, "learning_style", labels),
                              provenance="creator_answer"))
    if labels.get("language_strategy"):
        creative.append(_item(labels["language_strategy"][0],
                              _answer_basis(answers, "language_strategy", labels),
                              provenance="creator_answer"))
    demand_all = intel.get("demand") or []
    asked = [d for d in demand_all if d.get("question")]
    if asked:
        creative.append(_item("Open with the exact question a viewer asked, then answer it on screen",
                              [basis("demand", f"Audience question: {clean_title(d['question'])}", d["id"])
                               for d in asked[:3]], provenance="research",
                              detail=f"{len(asked)} stored audience questions are phrased as questions"))

    # --- strengths and differentiation
    strengths = []
    if labels.get("expertise"):
        strengths.append(_item(labels["expertise"][0], _answer_basis(answers, "expertise", labels),
                               provenance="creator_answer"))
    for area in labels.get("firsthand") or []:
        strengths.append(_item(f"First-hand: {area}", _answer_basis(answers, "firsthand", labels),
                               provenance="creator_answer"))
    if intel.get("persona_differentiation"):
        strengths.append(_item(intel["persona_differentiation"],
                               [basis("answer", "Your saved differentiation", "persona.differentiation")],
                               provenance="creator_answer"))
    for v in sorted((x for x in intel.get("videos") or [] if x.get("relative_to_median")),
                    key=lambda x: -(x.get("relative_to_median") or 0))[:2]:
        strengths.append(_item(f"“{clean_title(v['title'], 80)}” drew {v['relative_to_median']}x "
                               "your median public views per day",
                               [basis("video", f"Your video: {clean_title(v['title'])}", v.get("url"))],
                               provenance="youtube_public"))
    if not intel.get("videos"):
        unavailable.append({"what": "videos",
                            "reason": "no video titles are stored for this channel yet; a "
                                      "channel audit stores them once the YouTube quota allows"})
    if not intel.get("competitors"):
        unavailable.append({"what": "competitors",
                            "reason": "no reference channels are saved for this channel"})

    # --- topics: audience questions inside the pillars, then unresearched topics
    covered_terms = [terms(i.get("title")) for i in intel.get("ideas") or []
                     if i.get("status") != "rejected"]
    covered_terms += [terms(i.get("label")) for i in intel.get("interests") or []]

    def covered(text: str) -> bool:
        tt = terms(text)
        return any(len(tt & c) >= max(2, min(len(tt), len(c)) // 2 + 1) for c in covered_terms if c)

    topics, opportunities, seen = [], [], set()
    for p in pillars:
        for d in (support.get(p["label"]) or {}).get("demand") or []:
            text = clean_title(d.get("question") or d.get("subject"), 120)
            if len(text) < 6 or text.lower() in seen:
                continue
            seen.add(text.lower())
            item = _item(text, [basis("demand", f"Asked on {d.get('provider')}", d.get("id"),
                                      at=str(d.get("retrieved_at") or "")[:10] or None),
                                basis("answer", f"Fits your subject “{p['label']}”", "interests")],
                         provenance="research", pillar=p["label"], derived=True,
                         question=text if text.endswith("?") else None,
                         covered=covered(text))
            (opportunities if item["covered"] is False and len(topics) >= 6 else topics).append(item)
    for p in pillars:
        if p.get("role") != "suggested" and not any(t.get("pillar") == p["label"] for t in topics):
            # Nothing stored mentions this pillar yet: start by researching it.
            topics.append(_item(p["label"], [basis("answer", "A subject you chose", "interests")],
                                provenance="creator_answer", pillar=p["label"],
                                detail="No stored audience question mentions it yet; researching "
                                       "it collects real questions and evidence",
                                role=p.get("role")))
            seen.add(p["label"].lower())
    for i in intel.get("interests") or []:
        if i.get("status") == "active" and not i.get("last_researched_at") and \
                i["label"].lower() not in seen and i not in off_topic:
            seen.add(i["label"].lower())
            topics.append(_item(i["label"], [basis("research", "A research topic never researched",
                                                   i["id"])], provenance="research",
                                interest_id=i["id"], detail="Never researched yet"))
    # Only questions near the chosen subjects are opportunities for THIS strategy.
    near = set().union(*(terms(x) for x in interests + _values(answers, "firsthand")
                         + _values(answers, "screen_subjects"))) if interests else set()
    off_subject = 0
    for d in demand_all:
        text = clean_title(d.get("question") or d.get("subject"), 120)
        if len(text) < 6 or text.lower() in seen or covered(text):
            continue
        if near and not (terms(text) & near):
            off_subject += 1
            continue
        seen.add(text.lower())
        opportunities.append(_item(f"Uncovered audience question: {text}",
                                   [basis("demand", f"Asked on {d.get('provider')}", d.get("id"),
                                          at=str(d.get("retrieved_at") or "")[:10] or None)],
                                   provenance="research", topic=text, level="medium",
                                   detail="Near your subjects; no idea or research topic of this "
                                          "channel covers it yet"))
    if off_subject:
        unavailable.append({"what": "off_subject_questions",
                            "reason": f"{_plural(off_subject, 'stored audience question')} not near "
                                      "the subjects you chose were left out"})
    for c in intel.get("competitors") or []:
        for pillar in (c.get("pillars") or [])[:3]:
            if isinstance(pillar, str) and not covered(pillar) and pillar.lower() not in seen:
                seen.add(pillar.lower())
                opportunities.append(_item(f"{c.get('name')} covers “{pillar}”; you do not yet",
                                           [basis("competitor", f"Saved competitor: {c.get('name')}",
                                                  c.get("id"))], provenance="research", topic=pillar))

    # --- the model's citations, mapped back to real basis
    model = model or {}
    keys = citation_index(intel)

    def cited(refs) -> list[dict]:
        out = [keys[r] for r in refs or [] if r in keys]
        return out + [basis("model", "Suggested by one model call over the summary and changes",
                            "channel_context")]

    for t in (model.get("topics") or [])[:5]:
        label = clean_title(t.get("label"), 120)
        if label and label.lower() not in seen:
            seen.add(label.lower())
            topics.append(_item(label, cited(t.get("based_on")), provenance="model_inference",
                                question=t.get("question")))
    for g in (model.get("gaps") or [])[:3]:
        opportunities.append(_item(g["text"], cited(g.get("based_on")), provenance="model_inference"))
    strategy_extra = model.get("strategy") or {}
    for s in strategy_extra.get("audience_segments") or []:
        if s["name"].lower() not in (x["label"].lower() for x in segments):
            segments.append(_item(s["name"], cited(s.get("based_on")), provenance="model_inference",
                                  detail=s.get("need")))
    for c in strategy_extra.get("creative_approach") or []:
        creative.append(_item(c["text"], cited(c.get("based_on")), provenance="model_inference"))
    for a in (model.get("avoid") or [])[:3]:
        creative.append(_item(f"Avoid: {a['text']}", cited(a.get("based_on")),
                              provenance="model_inference"))

    # --- positioning
    primary = next((n["label"] for n in niches if n.get("role") == "primary"), None)
    # Only formats the creator can actually produce go into the positioning.
    producible = [c for c in _values(answers, "content")
                  if c not in CONTENT_NEEDS or _feasible(c, recording)]
    kinds = _nouns(CONTENT_NOUN, {"content": producible}, "content", 2) or "videos"
    who = (labels.get("audience") or ["viewers"])[0]
    who = who[0].lower() + who[1:]
    how = _nouns(RECORDING_NOUN, answers, "recording", 3)
    deterministic = None
    if primary:
        deterministic = (f"{kinds[0].upper() + kinds[1:]} about {primary}"
                         + (f" and {niches[1]['label']}" if len(niches) > 1 else "")
                         + f" for {who}" + (f", made with {how}" if how else "")
                         + ("" if "camera" in recording or not recording
                            else " (no on-camera presenting)")
                         + (f", in {', '.join(labels['languages'])}" if labels.get("languages") else "")
                         + ".")
    pos_basis = (_answer_basis(answers, "interests", labels) + _answer_basis(answers, "content", labels)
                 + _answer_basis(answers, "audience", labels) + rec_basis)
    if model.get("positioning_summary"):
        positioning = _section("positioning", value=model["positioning_summary"],
                               base=cited([]) + pos_basis[:2], provenance="model_inference")
        positioning["uncertainty"] = "medium"
        positioning["alternative"] = deterministic
    else:
        positioning = _section("positioning", value=deterministic, base=pos_basis,
                               provenance="derived", derived=True)
        if not deterministic:
            unavailable.append({"what": "positioning", "reason": "no subjects chosen yet"})

    # --- the recommended strategy, as concrete next moves
    recommend = []
    if pillars:
        lead = pillars[0]
        recommend.append(_item(f"Lead with {lead['label']}", lead["basis"], provenance="derived",
                               derived=True, detail=lead.get("detail")))
    if hours_week and per_video:
        per_week = hours_week / per_video
        shortest = (labels.get("length") or ["short videos"])[0].lower()
        recommend.append(_item(f"Publish about {max(per_week, 0.25):.1f} videos ({shortest}) a "
                               "week; keep that pace for six weeks before changing it",
                               time_basis + _answer_basis(answers, "length", labels),
                               provenance="derived", derived=True))
    feasible = [f for f in formats if f.get("feasible")]
    if feasible:
        recommend.append(_item(f"Make {feasible[0]['label'].lower()} first: it fits what you can record",
                               feasible[0]["basis"], provenance="derived", derived=True))
    for n in notes:
        if n["kind"] == "direction_mismatch":
            recommend.append(_item("Decide what this channel is about before researching more",
                                   n["basis"], provenance="derived", derived=True, detail=n["text"]))
        if n["kind"] == "research_off_strategy":
            recommend.append(_item("Pause research topics outside your chosen subjects",
                                   n["basis"], provenance="research", level="low",
                                   detail=n["text"]))
    never = [t for t in topics if t.get("interest_id")]
    if never:
        recommend.append(_item(f"Research “{never[0]['label']}” next: never researched",
                               never[0]["basis"], provenance="derived", derived=True))
    waiting = [i for i in intel.get("ideas") or [] if i.get("status") == "candidate"]
    if waiting:
        recommend.append(_item(f"Review the {len(waiting)} ideas waiting for a decision",
                               [basis("idea", f"Idea: {clean_title(w['title'])}", w["id"])
                                for w in waiting[:2]], provenance="research", level="low",
                               detail="A count of stored ideas, not an estimate"))

    sections = {
        "positioning": positioning,
        "audience_segments": _section("audience_segments", items=segments[:6]),
        "content_pillars": _section("content_pillars", items=pillars[:6]),
        "niches": _section("niches", items=niches[:6]),
        "formats": _section("formats", items=formats[:8]),
        "creative_approach": _section("creative_approach", items=creative[:8]),
        "production_constraints": _section("production_constraints", items=constraints[:8]),
        "recommended_strategy": _section("recommended_strategy", items=recommend[:7]),
        "initial_topics": _section("initial_topics", items=topics[:10]),
        "strengths": _section("strengths", items=strengths[:6]),
        "research_opportunities": _section("research_opportunities", items=opportunities[:8]),
    }
    return {
        "schema": SCHEMA_VERSION,
        "generated_at": now.isoformat(),
        "sections": sections,
        "notes": notes,
        "unavailable": unavailable + list(intel.get("partial") or []),
        "inputs_summary": {
            "answers": len(labels), "videos": len(intel.get("videos") or []),
            "videos_origin": intel.get("videos_origin"),
            "ideas": len(intel.get("ideas") or []), "interests": len(intel.get("interests") or []),
            "audience_questions": len(demand_all),
            "evidence_items": (intel.get("evidence") or {}).get("count", 0),
            "competitors": len(intel.get("competitors") or []),
        },
        "model": {"used": bool(model), "status": (model or {}).get("status")},
    }


# --- incremental refresh: fingerprints, delta and the model request ----------------------

def fingerprints(intel: dict) -> dict:
    answers = intel.get("answers") or {}
    return {
        "answers": {k: _h(json.dumps(sorted(_values(answers, k)))) for k in sorted(answers)},
        "videos": sorted(_h(v.get("title")) for v in intel.get("videos") or []),
        "demand": sorted(str(d.get("id")) for d in intel.get("demand") or []),
        "competitors": sorted(str(c.get("id")) for c in intel.get("competitors") or []),
        "interests": sorted(_h(i.get("label")) for i in intel.get("interests") or []),
        "ideas": len(intel.get("ideas") or []),
        "evidence": int((intel.get("evidence") or {}).get("count") or 0),
    }


def delta(previous_inputs: dict | None, intel: dict) -> dict:
    """What changed since the inputs a proposal was built from."""
    now = fingerprints(intel)
    prev = previous_inputs or {}
    first = not prev
    answers = intel.get("answers") or {}
    old_answers = prev.get("answers") or {}
    changed = [k for k, h in now["answers"].items() if old_answers.get(k) != h]
    removed = [k for k in old_answers if k not in now["answers"]]
    old_v, old_d, old_c = (set(prev.get(k) or []) for k in ("videos", "demand", "competitors"))
    return {
        "first": first,
        "answers_changed": changed, "answers_removed": removed,
        "new_videos": [v for v in intel.get("videos") or [] if _h(v.get("title")) not in old_v],
        "new_demand": [d for d in intel.get("demand") or [] if str(d.get("id")) not in old_d],
        "new_competitors": [c for c in intel.get("competitors") or []
                            if str(c.get("id")) not in old_c],
        "ideas_delta": now["ideas"] - int(prev.get("ideas") or 0),
        "evidence_delta": now["evidence"] - int(prev.get("evidence") or 0),
        "answers": {k: _values(answers, k) for k in changed},
    }


def strategy_summary(strategy: dict, limit: int = 900) -> str:
    """A compact text of a strategy: what the model gets instead of history."""
    sections = (strategy or {}).get("sections") or {}
    parts = []
    pos = (sections.get("positioning") or {}).get("value")
    if pos:
        parts.append(f"Positioning: {pos}")
    for key in ("content_pillars", "formats", "production_constraints", "audience_segments"):
        items = [i.get("label") for i in (sections.get(key) or {}).get("items") or []][:5]
        if items:
            parts.append(f"{SECTION_LABELS[key]}: " + "; ".join(items))
    return "\n".join(parts)[:limit]


def citation_index(intel: dict) -> dict[str, dict]:
    """Keys the model may cite -> the real basis entry each one stands for."""
    out: dict[str, dict] = {}
    labels = answer_labels(intel.get("answers") or {})
    for qid, values in labels.items():
        out[f"answer.{qid}"] = basis("answer", f"You answered: {'; '.join(values)[:160]}", qid)
    for n, v in enumerate((intel.get("videos") or [])[:8]):
        out[f"video.{n + 1}"] = basis("video", f"Your video: {clean_title(v.get('title'))}", v.get("url"))
    for n, d in enumerate((intel.get("demand") or [])[:12]):
        out[f"demand.{n + 1}"] = basis("demand", f"Audience question: "
                                       f"{clean_title(d.get('question') or d.get('subject'))}", d.get("id"))
    for n, c in enumerate((intel.get("competitors") or [])[:5]):
        out[f"competitor.{n + 1}"] = basis("competitor", f"Saved competitor: {c.get('name')}", c.get("id"))
    return out


STRATEGY_MARKER = "STRATEGY REFRESH"
MODEL_SYSTEM = (
    "You refine a YouTube channel strategy. Use ONLY the summary and the changes "
    "given; every item cites the keys it is based on. You have no analytics: never "
    "mention retention, click-through, watch time, impressions, revenue, percentages "
    "or demographics, and never claim demand or growth. Never suggest a video the "
    "creator cannot record with what they listed. Reply with one JSON object only."
)
_CITED = {"type": "object", "required": ["text"],
          "properties": {"text": {"type": "string", "minLength": 4, "maxLength": 240},
                         "based_on": {"type": "array", "items": {"type": "string"}, "maxItems": 6}}}
MODEL_SCHEMA = {
    "type": "object",
    "properties": {
        "positioning_summary": {"type": "string", "maxLength": 320},
        "gaps": {"type": "array", "maxItems": 4, "items": _CITED},
        "avoid": {"type": "array", "maxItems": 3, "items": _CITED},
        "topics": {"type": "array", "maxItems": 5, "items": {
            "type": "object", "required": ["label"],
            "properties": {"label": {"type": "string", "minLength": 3, "maxLength": 120},
                           "question": {"type": "string", "maxLength": 240},
                           "based_on": {"type": "array", "items": {"type": "string"},
                                        "maxItems": 6}}}},
        "creative_approach": {"type": "array", "maxItems": 3, "items": _CITED},
        "audience_segments": {"type": "array", "maxItems": 3, "items": {
            "type": "object", "required": ["name"],
            "properties": {"name": {"type": "string", "minLength": 3, "maxLength": 100},
                           "need": {"type": "string", "maxLength": 200},
                           "based_on": {"type": "array", "items": {"type": "string"},
                                        "maxItems": 6}}}},
    },
}
_MODEL_SHAPE = ('{"positioning_summary":"...","creative_approach":[{"text":"...","based_on":'
                '["answer.tone"]}],"audience_segments":[{"name":"...","need":"...","based_on":'
                '["demand.1"]}],"topics":[{"label":"...","question":"...?","based_on":'
                '["demand.2"]}],"gaps":[{"text":"...","based_on":["answer.interests"]}],'
                '"avoid":[{"text":"...","based_on":["answer.recording"]}]}')


def model_request(intel: dict) -> dict:
    """The one model call of a strategy refresh: a compact summary of the
    current strategy plus only what changed since it was built. Deterministic
    for a given checkpoint, so a parked job re-attaches to the same device job.
    """
    previous = (intel.get("previous") or {})
    base = previous.get("approved") or previous.get("draft")
    d = delta((base or {}).get("inputs"), intel)
    keys = citation_index(intel)
    key_of = {v.get("ref"): k for k, v in keys.items()}
    lines = [STRATEGY_MARKER]
    if base and base.get("summary"):
        lines += ["Current strategy (compact summary):", base["summary"]]
    else:
        lines += ["Current strategy: none yet. Deterministic draft built from the answers:",
                  strategy_summary(build_strategy(intel))]
    lines.append("What changed since then:" if base else "Inputs (first strategy; capped):")
    labels = answer_labels(intel.get("answers") or {})
    for qid in d["answers_changed"]:
        if qid in labels:
            lines.append(f"- [answer.{qid}] {qid.replace('_', ' ')}: {'; '.join(labels[qid])[:200]}")
    for qid in d["answers_removed"]:
        lines.append(f"- answer removed: {qid.replace('_', ' ')}")
    for v in d["new_videos"][:8]:
        lines.append(f"- [{key_of.get(v.get('url'), 'video')}] new video: {clean_title(v.get('title'), 120)}")
    for item in d["new_demand"][:10]:
        lines.append(f"- [{key_of.get(item.get('id'), 'demand')}] audience question: "
                     f"{clean_title(item.get('question') or item.get('subject'), 140)}")
    for c in d["new_competitors"][:5]:
        lines.append(f"- [{key_of.get(c.get('id'), 'competitor')}] competitor: {c.get('name')}"
                     + (f" ({'; '.join(map(str, c.get('pillars') or []))[:120]})" if c.get("pillars") else ""))
    if d["ideas_delta"]:
        lines.append(f"- ideas: {d['ideas_delta']:+d} since then")
    if d["evidence_delta"]:
        lines.append(f"- stored research results: {d['evidence_delta']:+d} since then")
    if len(lines) <= 4:
        lines.append("- nothing material changed")
    lines.append("Keys you may cite: " + ", ".join(sorted(keys))[:900])
    lines.append("Task: a one-sentence `positioning_summary`; up to 3 `creative_approach` "
                 "items; up to 3 `audience_segments`; up to 5 research `topics` the creator "
                 "can record; up to 4 `gaps`; up to 3 things to `avoid`. Keep strings under "
                 "200 characters.\nJSON shape: " + _MODEL_SHAPE)
    return {"system": MODEL_SYSTEM, "prompt": "\n".join(lines)[:6000], "schema": MODEL_SCHEMA,
            "keys": sorted(keys), "delta_counts": {k: (len(v) if isinstance(v, list) else v)
                                                   for k, v in d.items() if k != "answers"}}


def shape_model_extras(raw, keys) -> dict:
    """The strategy-only parts of the model answer, filtered like the rest."""
    from .channel_context import _unsafe

    if not isinstance(raw, dict):
        return {}
    allowed = set(keys or [])
    out: dict = {"creative_approach": [], "audience_segments": []}
    for item in raw.get("creative_approach") or []:
        text = _clean_text(item.get("text") if isinstance(item, dict) else item, 240)
        if len(text) >= 4 and not _unsafe(text):
            out["creative_approach"].append(
                {"text": text, "based_on": [k for k in (item.get("based_on") or [])
                                            if k in allowed] if isinstance(item, dict) else []})
    for item in raw.get("audience_segments") or []:
        if not isinstance(item, dict):
            continue
        name = _clean_text(item.get("name"), 100)
        need = _clean_text(item.get("need"), 200)
        if len(name) >= 3 and not _unsafe(name) and not (need and _unsafe(need)):
            out["audience_segments"].append(
                {"name": name, "need": need or None,
                 "based_on": [k for k in item.get("based_on") or [] if k in allowed]})
    out["creative_approach"] = out["creative_approach"][:3]
    out["audience_segments"] = out["audience_segments"][:3]
    return out


def proposal_from(intel: dict, model: dict | None) -> dict:
    """{"strategy", "inputs"} for the job's save stage."""
    output = (model or {}).get("output") if (model or {}).get("status") == "ok" else None
    strategy = build_strategy(intel, {**(output or {}), "status": (model or {}).get("status")}
                              if output else None)
    strategy["model"] = {"used": bool(output), "status": (model or {}).get("status"),
                         "detail": (model or {}).get("detail")}
    return {"strategy": strategy, "inputs": fingerprints(intel)}


# --- 3. proposals: diff, store, review, approve ------------------------------------------

def _norm(text) -> str:
    return " ".join(str(text or "").lower().split())


def diff_strategies(before: dict | None, after: dict) -> dict:
    """Section-by-section changes from ``before`` (the approved strategy, or
    None) to ``after``. Lists compare item labels; counts and dates in the
    details are not changes, so a refresh with nothing new is not a draft."""
    b_sections = ((before or {}).get("sections") or {}) if before else {}
    a_sections = (after or {}).get("sections") or {}
    changes = []
    for key, label, kind in SECTIONS:
        b, a = b_sections.get(key) or {}, a_sections.get(key) or {}
        if kind == "text":
            bv, av = b.get("value"), a.get("value")
            if _norm(bv) != _norm(av):
                change = "added" if not bv else "removed" if not av else "changed"
                changes.append({"key": key, "label": label, "change": change,
                                "before": bv, "after": av})
            continue
        bl = [i.get("label") for i in b.get("items") or []]
        al = [i.get("label") for i in a.get("items") or []]
        bset, aset = {_norm(x) for x in bl}, {_norm(x) for x in al}
        added = [x for x in al if _norm(x) not in bset]
        removed = [x for x in bl if _norm(x) not in aset]
        if added or removed:
            changes.append({"key": key, "label": label,
                            "change": "added" if not bl else "removed" if not al else "changed",
                            "added": added, "removed": removed,
                            "before_count": len(bl), "after_count": len(al)})
    return {"changes": changes, "changed_sections": [c["key"] for c in changes],
            "first": before is None}


def _proposal(row) -> dict:
    return {"id": str(row[0]), "version": int(row[1]), "status": row[2], "source": row[3],
            "strategy": _as_dict(row[4]), "diff": _as_dict(row[5]), "base_version": row[6],
            "inputs": _as_dict(row[7]), "created_at": _iso(row[8]), "updated_at": _iso(row[9]),
            "approved_at": _iso(row[10])}


_PROPOSAL_COLUMNS = ("id, version, status, source, strategy, diff, base_version, inputs, "
                     "created_at, updated_at, approved_at")


def _proposal_persona_id(channel_id: str, cur) -> str | None:
    from . import channel_personas

    try:
        return channel_personas.active_persona_id(cur, channel_id)
    except Exception:  # noqa: BLE001 - before 0097 or missing channel
        return None


def current_proposals(channel_id: str, cur=None) -> dict:
    persona_clause = ""
    params: list = [channel_id]
    if cur is not None:
        pid = _proposal_persona_id(channel_id, cur)
        if pid:
            persona_clause = " AND persona_id = %s"
            params.append(pid)
        cur.execute(
            f"SELECT {_PROPOSAL_COLUMNS} FROM channel_strategy_proposals WHERE channel_id = %s "
            f"AND status IN ('approved', 'draft'){persona_clause} FOR UPDATE",
            tuple(params),
        )
        rows = cur.fetchall()
    else:
        rows = db.read(
            f"SELECT {_PROPOSAL_COLUMNS} FROM channel_strategy_proposals WHERE channel_id = %s "
            "AND status IN ('approved', 'draft')",
            (channel_id,),
        )
    out = {"approved": None, "draft": None}
    for r in rows:
        p = _proposal(r)
        out[p["status"]] = p
    return out


def _carry_edits(strategy: dict, base: dict | None) -> list[str]:
    """Sections the creator edited outlive a refresh: copy them forward."""
    carried = []
    for key, section in (((base or {}).get("strategy") or {}).get("sections") or {}).items():
        if isinstance(section, dict) and section.get("edited") and key in SECTION_KEYS:
            strategy.setdefault("sections", {})[key] = section
            carried.append(key)
    return carried


def _insert(cur, channel_id: str, user_id: str | None, strategy: dict, diff: dict,
            base_version, inputs: dict, source: str, audit_id=None, job_id=None) -> dict:
    persona_id = _proposal_persona_id(channel_id, cur)
    if persona_id:
        cur.execute(
            "SELECT coalesce(max(version), 0) FROM channel_strategy_proposals "
            "WHERE channel_id = %s AND persona_id = %s",
            (channel_id, persona_id),
        )
    else:
        cur.execute("SELECT coalesce(max(version), 0) FROM channel_strategy_proposals "
                    "WHERE channel_id = %s", (channel_id,))
    version = int(cur.fetchone()[0]) + 1
    if persona_id:
        cur.execute(
            "INSERT INTO channel_strategy_proposals "
            "(channel_id, persona_id, version, status, source, strategy, "
            "diff, base_version, inputs, audit_id, job_id, created_by) "
            "VALUES (%s, %s, %s, 'draft', %s, %s, %s, %s, %s, %s, %s, %s) RETURNING id",
            (channel_id, persona_id, version, source, json.dumps(strategy), json.dumps(diff),
             base_version, json.dumps(inputs or {}), audit_id, job_id, user_id))
    else:
        cur.execute(
            "INSERT INTO channel_strategy_proposals (channel_id, version, status, source, strategy, "
            "diff, base_version, inputs, audit_id, job_id, created_by) "
            "VALUES (%s, %s, 'draft', %s, %s, %s, %s, %s, %s, %s, %s) RETURNING id",
            (channel_id, version, source, json.dumps(strategy), json.dumps(diff), base_version,
             json.dumps(inputs or {}), audit_id, job_id, user_id))
    return {"id": str(cur.fetchone()[0]), "version": version}


def _lock(cur, channel_id: str) -> None:
    cur.execute("SELECT pg_advisory_xact_lock(hashtext(%s))", (f"channel_strategy:{channel_id}",))


def store_proposal(cur, channel_id: str, user_id: str | None, strategy: dict, inputs: dict,
                   *, source: str = "intelligence", audit_id=None, job_id=None) -> dict:
    """Save a generated strategy as the draft, inside the caller's transaction.

    Never touches the approved strategy. Sections the creator edited are kept.
    When nothing changed against the open draft (or, without one, the approved
    strategy) no draft is created; that row's input fingerprints are updated
    so the next refresh sends only newer changes.
    """
    _lock(cur, channel_id)
    current = current_proposals(channel_id, cur)
    approved, draft = current["approved"], current["draft"]
    carried = _carry_edits(strategy, draft or approved)
    compare = draft or approved
    if compare is not None and not diff_strategies(compare["strategy"], strategy)["changes"]:
        cur.execute("UPDATE channel_strategy_proposals SET inputs = %s, updated_at = now() "
                    "WHERE id = %s", (json.dumps(inputs or {}), compare["id"]))
        return {"stored": False, "reason": "unchanged", "version": compare["version"],
                "status": compare["status"]}
    diff = diff_strategies(approved["strategy"] if approved else None, strategy)
    if draft:
        cur.execute("UPDATE channel_strategy_proposals SET status = 'superseded', "
                    "updated_at = now() WHERE id = %s", (draft["id"],))
    row = _insert(cur, channel_id, user_id, strategy, diff,
                  approved["version"] if approved else None, inputs, source, audit_id, job_id)
    return {"stored": True, **row, "status": "draft", "changes": len(diff["changes"]),
            "carried_edits": carried, "replaced_draft": draft["version"] if draft else None}


def _public(p: dict | None) -> dict | None:
    if not p:
        return None
    return {k: p[k] for k in ("id", "version", "status", "source", "strategy", "diff",
                              "base_version", "created_at", "updated_at", "approved_at")}


def strategy_view(user_id: str, channel_id: str) -> dict:
    from . import channel_context

    try:
        current = current_proposals(channel_id)
        rows = db.read(
            "SELECT version, status, source, created_at, approved_at, "
            "jsonb_array_length(coalesce(diff->'changes', '[]'::jsonb)) "
            "FROM channel_strategy_proposals WHERE channel_id = %s ORDER BY version DESC LIMIT 12",
            (channel_id,))
        migrated = True
    except Exception:  # noqa: BLE001 - before migration 0082
        current, rows, migrated = {"approved": None, "draft": None}, [], False
    history = [{"version": r[0], "status": r[1], "source": r[2], "created_at": _iso(r[3]),
                "approved_at": _iso(r[4]), "changes": r[5]} for r in rows]
    row = channel_context._channel_row(user_id, channel_id)
    stored = load_answers(channel_id)
    return {"approved": _public(current["approved"]), "draft": _public(current["draft"]),
            "history": history, "audit": channel_context.audit_state(channel_id, row),
            "profile": {"complete": bool(stored.get("completed_at")),
                        "answered": len(stored["answers"]),
                        "completed_at": stored.get("completed_at")},
            "sections": [{"key": k, "label": label, "kind": kind} for k, label, kind in SECTIONS],
            "migrated": migrated and stored.get("migrated", True)}


def _edited_section(key: str, value, previous: dict | None) -> dict:
    stamp = _now().isoformat()
    edit = [basis("edit", "Edited by you", "creator")]
    if SECTION_KIND[key] == "text":
        text = _clean_text(value, 400) if isinstance(value, str) else None
        if not text:
            raise HTTPException(422, f"{SECTION_LABELS[key]} needs text")
        return {**_section(key, value=text, base=edit, provenance="creator_answer", derived=False),
                "edited": True, "edited_at": stamp}
    if not isinstance(value, list):
        raise HTTPException(422, f"{SECTION_LABELS[key]} needs a list")
    old = {_norm(i.get("label")): i for i in (previous or {}).get("items") or []}
    items = []
    for entry in value[:12]:
        label = _clean_text(entry.get("label") if isinstance(entry, dict) else entry, 200)
        if not label:
            continue
        detail = _clean_text(entry.get("detail"), 300) if isinstance(entry, dict) else None
        kept = old.get(_norm(label))
        if kept and not detail:
            items.append(kept)          # unchanged item: its own basis stays
        else:
            items.append(_item(label, edit, provenance="creator_answer", detail=detail
                               or (kept or {}).get("detail")))
    return {**_section(key, items=items, base=edit, provenance="creator_answer", derived=False),
            "edited": True, "edited_at": stamp}


def edit_section(user_id: str, channel_id: str, key: str, value) -> dict:
    """Edit one section. The open draft is edited in place; with no draft,
    the edit starts one from the approved strategy (it never edits the
    approved row itself)."""
    if key not in SECTION_KEYS:
        raise HTTPException(422, f"unknown section {key!r}")
    with db.session() as conn:
        with conn.cursor() as cur:
            _lock(cur, channel_id)
            current = current_proposals(channel_id, cur)
            approved, draft = current["approved"], current["draft"]
            base = draft or approved
            if base is None:
                raise HTTPException(409, "there is no strategy to edit yet; answer the "
                                         "questionnaire or generate one first")
            strategy = json.loads(json.dumps(base["strategy"]))
            sections = strategy.setdefault("sections", {})
            sections[key] = _edited_section(key, value, sections.get(key))
            diff = diff_strategies(approved["strategy"] if approved else None, strategy)
            if draft:
                cur.execute("UPDATE channel_strategy_proposals SET strategy = %s, diff = %s, "
                            "updated_at = now() WHERE id = %s",
                            (json.dumps(strategy), json.dumps(diff), draft["id"]))
            else:
                _insert(cur, channel_id, user_id, strategy, diff, approved["version"],
                        approved.get("inputs") or {}, "creator_edit")
    return strategy_view(user_id, channel_id)


def legacy_strategy(strategy: dict, version: int, approved_at: str) -> dict:
    """The approved strategy in the keys every runtime's prompts already read
    (pillars, content_pillars, positioning, supporting_niches, cadence)."""
    sections = strategy.get("sections") or {}

    def labels(key, **match):
        return [i["label"] for i in (sections.get(key) or {}).get("items") or []
                if all(i.get(k) == v for k, v in match.items())]

    pillars = [i["label"] for i in (sections.get("content_pillars") or {}).get("items") or []
               if i.get("role") != "suggested"]
    niches = (sections.get("niches") or {}).get("items") or []
    return {
        "positioning": (sections.get("positioning") or {}).get("value"),
        "pillars": pillars, "content_pillars": pillars,
        "primary_niche": next((n["label"] for n in niches if n.get("role") == "primary"), None),
        "supporting_niches": [n["label"] for n in niches if n.get("role") != "primary"],
        "formats": labels("formats", feasible=True) or labels("formats"),
        "audience": labels("audience_segments"),
        "production_requirements": labels("production_constraints"),
        "creative_approach": labels("creative_approach"),
        "scenario_source": "approved_strategy",
        "intelligence": {"version": version, "approved_at": approved_at,
                         "schema": strategy.get("schema")},
    }


def merge_approved_strategy(current, approved: dict) -> dict:
    """The channel's strategy record after an approval.

    The approved proposal wins for every key it actually states. Keys it does
    not state (a cadence the creator saved, a positioning approved in the
    creative brief, anything a runtime added) are kept: before this an
    approval replaced the whole record and silently erased them. An empty
    value in the proposal (None, "", []) never erases an existing one."""
    base = dict(current) if isinstance(current, dict) else {}
    for key, value in (approved or {}).items():
        if value is None or value == "" or value == []:
            base.setdefault(key, value)
            continue
        base[key] = value
    return base


def approve(user_id: str, channel_id: str, proposal_id: str | None = None) -> dict:
    """Approve the open draft: it becomes the approved strategy, the previous
    one is kept as superseded, and the legacy strategy keys get a version."""
    from . import channel_context, creators

    with db.session() as conn:
        with conn.cursor() as cur:
            _lock(cur, channel_id)
            current = current_proposals(channel_id, cur)
            draft, approved = current["draft"], current["approved"]
            if draft is None:
                raise HTTPException(409, "there is no draft strategy to approve")
            if proposal_id and str(proposal_id) != draft["id"]:
                raise HTTPException(409, "that proposal is no longer the open draft; reload")
            if approved:
                cur.execute("UPDATE channel_strategy_proposals SET status = 'superseded', "
                            "updated_at = now() WHERE id = %s", (approved["id"],))
            cur.execute("UPDATE channel_strategy_proposals SET status = 'approved', "
                        "approved_at = now(), approved_by = %s, updated_at = now() "
                        "WHERE id = %s RETURNING approved_at", (user_id, draft["id"]))
            approved_at = _iso(cur.fetchone()[0])
            cur.execute("SELECT strategy FROM creator_channels WHERE id = %s", (channel_id,))
            row = cur.fetchone()
            creators._save_version(
                cur, channel_id, "strategy",
                merge_approved_strategy(
                    row[0] if row else None,
                    legacy_strategy(draft["strategy"], draft["version"], approved_at)),
                user_id)
    try:
        channel_context.refresh_plan_fields(user_id, channel_id, "strategy_approved")
    except Exception:  # noqa: BLE001 - the approval stands; the next audit refreshes the context
        pass
    try:
        # The approved strategy's six research directions become research
        # topics at once (api/app/directions.py): strategy leads into research.
        from . import directions

        directions.sync(channel_id)
    except Exception:  # noqa: BLE001 - the approval stands; "refresh directions" retries
        pass
    return strategy_view(user_id, channel_id)


def discard(user_id: str, channel_id: str, proposal_id: str | None = None) -> dict:
    with db.session() as conn:
        with conn.cursor() as cur:
            _lock(cur, channel_id)
            draft = current_proposals(channel_id, cur)["draft"]
            if draft is None:
                raise HTTPException(409, "there is no draft strategy to discard")
            if proposal_id and str(proposal_id) != draft["id"]:
                raise HTTPException(409, "that proposal is no longer the open draft; reload")
            cur.execute("UPDATE channel_strategy_proposals SET status = 'discarded', "
                        "updated_at = now() WHERE id = %s", (draft["id"],))
    return strategy_view(user_id, channel_id)


def wants_strategy(channel_id: str, trigger: str, read=None) -> bool:
    """Should this audit also propose a strategy? Yes when the creator asked,
    or when the channel has a completed questionnaire."""
    if trigger == "strategy":
        return True
    try:
        rows = (read or db.read)("SELECT completed_at IS NOT NULL FROM channel_profile_answers "
                       "WHERE channel_id = %s", (channel_id,))
    except Exception:  # noqa: BLE001 - before 0082
        return False
    return bool(rows and rows[0][0])


# --- 4. actionable channel health ------------------------------------------------------

PIPELINE_STAGES = (
    ("review", "Waiting for your review", "Ideas the research saved that you have not decided on"),
    ("script", "Needs a script", "Approved ideas without a finished script"),
    ("record", "Ready to record", "Approved ideas with a script, not recorded yet"),
    ("edit", "Recording and edit", "Recorded, being edited or reviewed"),
    ("publish", "Ready to publish", "Finished, not published yet"),
)
_EDIT_STATUSES = ("recorded", "editing", "review_required", "changes_requested")


def idea_stage(idea: dict) -> str | None:
    status, production = idea.get("status"), idea.get("production_status") or "idea"
    if status in ("rejected", "archived") or production in ("published", "learning", "archived"):
        return None
    if status == "candidate":
        return "review"
    if production in _EDIT_STATUSES:
        return "edit"
    if production == "ready_to_publish":
        return "publish"
    if (idea.get("script_state") or "none") not in ("ready", "done", "complete"):
        return "script"
    return "record"


def compute_health(data: dict, now: datetime.datetime | None = None) -> dict:
    """Health from stored rows only. Pure: ``data`` is ``health``'s reads.

    No score is invented: every number is a count or an age of real rows, and
    every recommendation names the rows it comes from and an action to take.
    """
    now = now or _now()
    approved = data.get("approved")
    draft = data.get("draft")
    stored = data.get("answers") or {}
    qs = questions(stored.get("answers") or {}, [{"id": "x", "label": "x"}])
    prog = progress(qs, stored.get("answers") or {}, stored.get("skipped"))
    sections = ((approved or {}).get("strategy") or {}).get("sections") or {}
    filled = [k for k in SECTION_KEYS
              if (sections.get(k) or {}).get("value") or (sections.get(k) or {}).get("items")]
    missing = [SECTION_LABELS[k] for k in SECTION_KEYS if k not in filled]
    strategy = {
        "state": ("approved_with_draft" if approved and draft else "approved" if approved
                  else "draft_only" if draft else "none"),
        "questionnaire": {"answered": prog["answered"], "total": prog["total"],
                          "complete": bool(stored.get("completed_at")),
                          "completed_at": stored.get("completed_at")},
        "sections_filled": len(filled), "sections_total": len(SECTION_KEYS),
        "missing_sections": missing,
        "approved_version": (approved or {}).get("version"),
        "approved_age_days": _days((approved or {}).get("approved_at"), now),
        "draft_version": (draft or {}).get("version"),
        "draft_changes": len(((draft or {}).get("diff") or {}).get("changes") or []),
    }
    # research freshness
    runs = data.get("runs") or {}
    last = runs.get("last_finished_at")
    age = _days(last, now)
    interests = [i for i in data.get("interests") or [] if i.get("status") == "active"]
    never = [i for i in interests if not i.get("last_researched_at")]
    stale = [i for i in interests if i.get("last_researched_at")
             and (_days(i["last_researched_at"], now) or 0) > RESEARCH_STALE_DAYS]
    research = {
        "last_finished_at": last, "age_days": age,
        "freshness": ("never" if age is None else "fresh" if age <= RESEARCH_FRESH_DAYS
                      else "aging" if age <= RESEARCH_STALE_DAYS else "stale"),
        "runs_finished": runs.get("finished", 0), "topics_active": len(interests),
        "topics_never_researched": [{"id": i["id"], "label": i["label"]} for i in never[:6]],
        "topics_stale": [{"id": i["id"], "label": i["label"],
                          "age_days": _days(i["last_researched_at"], now)} for i in stale[:6]],
    }
    # coverage: approved pillars and audience questions against ideas and topics
    ideas = data.get("ideas") or []
    live_ideas = [i for i in ideas if i.get("status") != "rejected"]
    pillars = [i for i in (sections.get("content_pillars") or {}).get("items") or []
               if i.get("role") != "suggested"]
    coverage = []
    for p in pillars:
        lt = terms(p["label"])
        n_ideas = sum(1 for i in live_ideas if matches(lt, terms(i.get("title"))))
        n_topics = [i for i in interests if matches(lt, terms(i.get("label")))
                    or matches(terms(i.get("label")), lt)]
        coverage.append({"label": p["label"], "ideas": n_ideas, "topics": len(n_topics),
                         "researched": any(t.get("last_researched_at") for t in n_topics)})
    uncovered = [c for c in coverage if not c["ideas"] and not c["topics"]]
    covered_terms = [terms(i.get("title")) for i in live_ideas] + [terms(i.get("label")) for i in interests]
    open_questions = []
    # With an approved strategy only questions near its pillars count.
    near = set().union(*(terms(p["label"]) for p in pillars)) if pillars else set()
    for d in data.get("demand") or []:
        text = clean_title(d.get("question") or d.get("subject"), 120)
        tt = terms(text)
        if near and not (tt & near):
            continue
        if len(text) >= 6 and not any(len(tt & c) >= max(2, min(len(tt), len(c)) // 2 + 1)
                                      for c in covered_terms if c):
            open_questions.append({"id": d.get("id"), "text": text,
                                   "retrieved_at": d.get("retrieved_at")})
    # production bottlenecks
    stages = []
    for sid, label, detail in PIPELINE_STAGES:
        rows = [i for i in ideas if idea_stage(i) == sid]
        ages = [_days(i.get("updated_at"), now) or 0 for i in rows]
        stuck = [i for i, a in zip(rows, ages) if a > STUCK_DAYS]
        stages.append({"id": sid, "label": label, "detail": detail, "count": len(rows),
                       "oldest_days": max(ages) if ages else None, "stuck": len(stuck),
                       "examples": [{"id": i["id"], "title": clean_title(i.get("title"), 90)}
                                    for i in sorted(rows, key=lambda r: str(r.get("updated_at")))[:3]]})
    worst = max(stages, key=lambda s: (s["stuck"], s["count"]), default=None)
    bottleneck = worst["id"] if worst and (worst["stuck"] or worst["count"] >= 5) else None
    published = sum(1 for i in ideas if (i.get("production_status") or "") in ("published", "learning"))
    # audience evidence
    demand = data.get("demand") or []
    dates = sorted(str(d.get("retrieved_at")) for d in demand if d.get("retrieved_at"))
    classes: dict[str, int] = {}
    for d in demand:
        classes[d.get("classification") or "unclassified"] = classes.get(
            d.get("classification") or "unclassified", 0) + 1
    evidence = data.get("evidence") or {}
    audience = {
        "signals": len(demand), "newest_at": dates[-1] if dates else None,
        "oldest_at": dates[0] if dates else None,
        "newest_age_days": _days(dates[-1], now) if dates else None,
        "oldest_age_days": _days(dates[0], now) if dates else None,
        "by_classification": classes,
        "evidence_items": int(evidence.get("count") or 0),
        "evidence_newest_at": evidence.get("newest_at"),
        "evidence_age_days": _days(evidence.get("newest_at"), now),
    }
    # recommendations, most important first
    recs: list[dict] = []

    def rec(rid, priority, title, detail, action, basis_text=None):
        recs.append({"id": rid, "priority": priority, "title": title, "detail": detail,
                     "basis": basis_text, "action": action})

    audit = data.get("audit") or {}
    if audit.get("state") in ("queued", "running", "waiting"):
        rec("job_running", 0, "The channel intelligence job is running",
            audit.get("stage") or "It reads your answers and stored channel data.",
            {"kind": "open_strategy", "label": "Follow it"})
    if not prog["ready"] and not stored.get("completed_at"):
        rec("questionnaire", 1, "Answer the 2-minute channel questionnaire",
            f"{strategy['questionnaire']['answered']} of {prog['total']} answered. The strategy "
            "and every idea depend on what you can record and how much time you have.",
            {"kind": "open_questionnaire", "label": "Answer now"})
    elif not approved and not draft:
        rec("generate", 1, "Generate your strategy",
            "Your answers are in; no strategy has been proposed yet.",
            {"kind": "generate_strategy", "label": "Generate strategy"})
    if draft:
        rec("review_draft", 1, f"Review the proposed strategy (v{draft['version']})",
            f"{strategy['draft_changes']} section(s) differ from "
            + ("your approved strategy." if approved else "nothing: it is the first proposal."),
            {"kind": "review_draft", "label": "Review and approve"})
    for n in (((draft or approved or {}).get("strategy") or {}).get("notes") or [])[:2]:
        if n.get("kind") == "research_off_strategy" and n.get("interest_ids"):
            rec("pause_off_strategy", 2, "Pause research that does not fit your strategy",
                n["text"], {"kind": "pause_topics", "label": "Pause these topics",
                            "interest_ids": n["interest_ids"][:6]})
        elif n.get("kind") == "direction_mismatch":
            rec("direction", 2, "Your channel description and your chosen subjects disagree",
                n["text"], {"kind": "open_strategy", "label": "Edit positioning"})
    for c in uncovered[:2]:
        rec(f"cover:{_h(c['label'])}", 2, f"Nothing covers your pillar “{c['label']}”",
            "No idea and no research topic matches it yet.",
            {"kind": "add_topic", "label": "Add as research topic", "topic": c["label"]})
    off_ids = {i for n in (((draft or approved or {}).get("strategy") or {}).get("notes") or [])
               for i in n.get("interest_ids") or []}
    never = [i for i in never if i["id"] not in off_ids]
    if never:
        rec("research_never", 3, f"Research “{never[0]['label']}”",
            f"{_plural(len(never), 'active topic')} never researched.",
            {"kind": "research_topic", "label": "Research now", "interest_id": never[0]["id"]})
    elif research["freshness"] in ("stale", "aging") and interests:
        rec("research_stale", 3, "Research is getting old",
            f"The last finished research run was {age:g} days ago.",
            {"kind": "research_all", "label": "Research all topics again"})
    if bottleneck:
        stage = next(s for s in stages if s["id"] == bottleneck)
        action = ({"kind": "open_ideas", "label": "Review ideas"} if bottleneck == "review"
                  else {"kind": "open_production", "label": "Open production"})
        verb = "stuck at" if stage["stuck"] else "waiting at"
        rec(f"bottleneck:{bottleneck}", 3, f"{_plural(stage['count'], 'idea')} {verb} “{stage['label']}”",
            f"{stage['stuck']} have not moved for over {STUCK_DAYS} days"
            + (f"; the oldest for {stage['oldest_days']:g} days." if stage["oldest_days"] else "."),
            action)
    for q in open_questions[:2]:
        rec(f"question:{_h(q['text'])}", 4, "An audience question nothing answers yet",
            q["text"], {"kind": "add_topic", "label": "Add as research topic", "topic": q["text"]},
            "stored audience question")
    if not demand:
        rec("no_audience", 4, "No audience questions are stored for this channel",
            "Research a topic to collect real questions viewers ask.",
            {"kind": "open_topics", "label": "Open topics"})
    recs.sort(key=lambda r: r["priority"])
    return {
        "generated_at": now.isoformat(), "strategy": strategy, "research": research,
        "coverage": {"pillars": coverage, "uncovered": [c["label"] for c in uncovered],
                     "open_questions": open_questions[:6],
                     "open_questions_total": len(open_questions)},
        "pipeline": {"stages": stages, "bottleneck": bottleneck, "published": published,
                     "total_ideas": len(ideas)},
        "audience": audience, "recommendations": recs[:8],
    }


def health(user_id: str, channel_id: str) -> dict:
    from . import channel_context

    row = channel_context._channel_row(user_id, channel_id)
    if row is None:
        raise HTTPException(404, "channel not found")
    intel = gather_intel(channel_id, row)
    try:
        current = current_proposals(channel_id)
    except Exception:  # noqa: BLE001 - before 0082
        current = {"approved": None, "draft": None}
    data = {**intel, "approved": current["approved"], "draft": current["draft"],
            "answers": load_answers(channel_id),
            "audit": channel_context.audit_state(channel_id, row)}
    return compute_health(data)


def pause_topics(user_id: str, channel_id: str, interest_ids: list) -> dict:
    """Pause research topics (the health action for off-strategy research)."""
    ids = []
    for raw in interest_ids or []:
        try:
            ids.append(str(uuid.UUID(str(raw))))
        except (TypeError, ValueError):
            continue
    if not ids:
        raise HTTPException(422, "interest_ids is required")
    with db.session() as conn:
        with conn.cursor() as cur:
            cur.execute("UPDATE channel_interests SET status = 'paused', updated_at = now() "
                        "WHERE channel_id = %s AND id = ANY(%s::uuid[]) AND status = 'active'",
                        (channel_id, ids[:20]))
            count = getattr(cur, "rowcount", 0)
    return {"paused": count}


# --- creative identity -------------------------------------------------------------
#
# One brief per channel. A field the creator confirmed, approved or edited is
# binding. A field the model or a named-channel proposal filled is a hint until
# the creator approves, edits or rejects it. Rejection sticks, so the proposal
# does not come back and the interview does not ask again.
#
# The only named proposal is Breakthrough Pulse. Every other channel gets its
# own persona and no sentence from this table.

BRIEF_FIELDS = (
    "identity", "positioning", "audience_segments", "personality", "humor_style",
    "storytelling", "formats", "production_capabilities", "interests", "dislikes",
    "boundaries", "preferred_duration", "language", "narration_style",
    "growth_objectives",
)
_LIST_FIELDS = frozenset({
    "audience_segments", "personality", "storytelling", "formats",
    "production_capabilities", "interests", "dislikes", "boundaries",
    "growth_objectives",
})
_BINDING_STATUS = frozenset({"confirmed", "approved", "edited"})
_BINDING_PROVENANCE = frozenset({
    "confirmed", "approved", "edited", "USER_SELECTED", "USER_SUPPLIED", "creator_answer",
})
# First existing value wins. The write key is where approve, edit and reject land.
_FIELD_SOURCES = {
    "identity": (("persona", "identity"), ("persona", "creator_identity")),
    "positioning": (("strategy", "positioning"), ("persona", "positioning")),
    "audience_segments": (("persona", "audience_segments"), ("persona", "audience")),
    "personality": (("persona", "personality"),),
    "humor_style": (("persona", "humor_style"),),
    "storytelling": (("persona", "storytelling"),),
    "formats": (("persona", "formats"), ("persona", "format"), ("persona", "preferred_formats")),
    "production_capabilities": (("persona", "production_capabilities"), ("persona", "equipment")),
    "interests": (("persona", "interests"),),
    "dislikes": (
        ("persona", "dislikes"), ("persona", "avoid_subjects"),
        ("persona", "avoid_topics"), ("persona", "exclusions"),
    ),
    "boundaries": (("persona", "boundaries"),),
    "preferred_duration": (("persona", "preferred_duration"),),
    "language": (("persona", "language"),),
    "narration_style": (("persona", "narration_style"),),
    "growth_objectives": (
        ("persona", "growth_objectives"), ("persona", "goals"), ("strategy", "goals"),
    ),
}
_FIELD_WRITE = {field: sources[0] for field, sources in _FIELD_SOURCES.items()}
_PROPOSALS = {
    "breakthrough pulse": {
        "identity": "Making technology unexpectedly entertaining.",
        "personality": [
            "curious", "humorous", "playful", "inventive", "surprising",
            "intelligent but accessible", "relatable", "experimental",
        ],
        "humor_style": "Playful and surprising, intelligent enough to teach and easy to follow.",
        "positioning": (
            "Technology. Tested Differently. Entertainment-first, multi-topic "
            "technology: people watch for curiosity, discovery and a useful change."
        ),
        # The creator's definitive four (2026-12-07 reset). A proposal that
        # lists more leaks the extras back into ideation as ``open_topics``.
        "interests": [
            "AI and unusual experiments",
            "Forgotten technology and internet curiosities",
            "Gaming technology and digital discoveries",
            "Software, filmmaking and creative engineering",
        ],
        # ``dislikes`` is the brief field that already collects avoid_topics /
        # avoid_subjects / exclusions; the proposal key must match it or
        # ``stamp_proposal`` raises KeyError on the named channel.
        "dislikes": [
            "generic tutorials", "AI news summaries",
            "repetitive software comparisons", "dark technical explanations",
            "recycled competitor titles",
        ],
    },
}
_DNA_LINES = (
    ("identity", "Creative identity"),
    ("personality", "Personality"),
    ("humor_style", "Humor"),
    ("storytelling", "Storytelling"),
    ("narration_style", "Narration"),
    ("preferred_duration", "Preferred duration"),
)
_BRIEF_LIMIT = 2048


def _channel_key(name: str | None) -> str:
    return " ".join(str(name or "").casefold().split())


def proposal_for(name: str | None) -> dict:
    """The named-channel proposal, or {} for every other channel."""
    return dict(_PROPOSALS.get(_channel_key(name)) or {})


def _blank(value) -> bool:
    if value is None:
        return True
    if isinstance(value, str):
        return not value.strip()
    if isinstance(value, (list, dict)):
        return len(value) == 0
    return False


def _unwrap(raw):
    """(value, provenance, plain). A bare value is legacy creator data."""
    if isinstance(raw, dict) and "value" in raw and "provenance" in raw:
        return raw.get("value"), raw.get("provenance"), False
    return raw, None, True


def _status(provenance, plain: bool) -> str:
    if provenance in ("approved", "edited"):
        return provenance
    if provenance in _BINDING_PROVENANCE:
        return "confirmed"
    if provenance == "rejected":
        return "rejected"
    if plain and provenance is None:
        return "confirmed"
    return "inferred"


def _clip_text(value, limit: int) -> str:
    return " ".join(str(value or "").split())[:limit]


def _clip_value(value):
    if isinstance(value, str):
        return _clip_text(value, 240)
    if isinstance(value, list):
        out = []
        for item in value[:8]:
            if isinstance(item, str):
                text = _clip_text(item, 80)
                if text:
                    out.append(text)
            elif item not in (None, ""):
                out.append(item)
        return out
    return value


def _line(value) -> str:
    if isinstance(value, list):
        return ", ".join(str(v) for v in value if str(v).strip())
    return _clip_text(value, 240)


def _bag(store: str, persona: dict, strategy: dict) -> dict:
    return persona if store == "persona" else strategy


def _read_field(field: str, persona: dict, strategy: dict):
    """(value, status, rejected). A rejected write key hides aliases and proposals."""
    store, key = _FIELD_WRITE[field]
    value, provenance, plain = _unwrap(_bag(store, persona, strategy).get(key))
    if provenance == "rejected":
        return None, "rejected", True
    if not _blank(value):
        return value, _status(provenance, plain), False
    for alt_store, alt_key in _FIELD_SOURCES[field]:
        if (alt_store, alt_key) == (store, key):
            continue
        value, provenance, plain = _unwrap(_bag(alt_store, persona, strategy).get(alt_key))
        if provenance == "rejected" or _blank(value):
            continue
        return value, _status(provenance, plain), False
    return None, None, False


def _brief_size(brief: dict) -> int:
    return len(json.dumps(brief, ensure_ascii=False, default=str).encode())


def _shrink_brief(brief: dict) -> bool:
    """Shorten the longest string in place. False when nothing can shrink."""
    longest = None
    for key, value in brief.items():
        if key in ("provenance", "version", "set_aside", "open_topics"):
            continue
        if isinstance(value, str) and len(value) > 80:
            if longest is None or len(value) > len(brief[longest]):
                longest = key
        elif isinstance(value, list) and len(value) > 4:
            brief[key] = value[:4]
            return True
    if longest is None:
        return False
    brief[longest] = brief[longest][: max(80, len(brief[longest]) // 2)].rstrip()
    return True


def creative_brief_from(name, persona, strategy, version: int = 1) -> dict:
    """The creative brief for one channel. Missing fields are omitted.

    ``provenance`` maps each present field to confirmed, approved, edited or
    inferred. Only the first three bind ideation. ``set_aside`` lists rejected
    fields whose named proposal can be edited back. The JSON encoding stays
    within 2 KB.
    """
    persona = persona if isinstance(persona, dict) else {}
    strategy = strategy if isinstance(strategy, dict) else {}
    proposal = proposal_for(name)
    out: dict = {}
    provenance: dict[str, str] = {}
    for field in BRIEF_FIELDS:
        value, status, rejected = _read_field(field, persona, strategy)
        if rejected:
            continue
        if _blank(value) and field in proposal:
            value, status = proposal[field], "inferred"
        if _blank(value) or status is None:
            continue
        out[field] = _clip_value(value)
        provenance[field] = status
    set_aside = []
    for field in BRIEF_FIELDS:
        _, status, rejected = _read_field(field, persona, strategy)
        if rejected and field in proposal:
            set_aside.append({"field": field, "value": _clip_value(proposal[field])})
    open_topics = None
    if proposal.get("interests") and provenance.get("interests") == "confirmed":
        if _line(out.get("interests")) != _line(proposal["interests"]):
            open_topics = _clip_value(proposal["interests"])
    brief = {
        **out,
        "provenance": provenance,
        "version": int(version or 1),
        "set_aside": set_aside,
    }
    if open_topics:
        brief["open_topics"] = open_topics
    while _brief_size(brief) > _BRIEF_LIMIT and _shrink_brief(brief):
        pass
    for field in ("storytelling", "formats", "narration_style", "production_capabilities"):
        if _brief_size(brief) <= _BRIEF_LIMIT:
            break
        brief.pop(field, None)
        brief["provenance"].pop(field, None)
    if _brief_size(brief) > _BRIEF_LIMIT:
        brief["set_aside"] = []
        brief.pop("open_topics", None)
    return brief


def _put_field(persona: dict, strategy: dict, field: str, wrapped: dict) -> str:
    store, key = _FIELD_WRITE[field]
    bag = persona if store == "persona" else strategy
    current = bag.get(key)
    if current == wrapped:
        return ""
    bag[key] = wrapped
    return store


def apply_decision(persona, strategy, *, name, field: str, action: str, value=None):
    """Approve, edit or reject one brief field.

    Returns ``(persona, strategy, touched)`` where ``touched`` names which
    document changed. The same decision twice changes nothing.
    """
    if field not in _FIELD_WRITE:
        raise ValueError("unknown field")
    if action not in ("approve", "edit", "reject"):
        raise ValueError("action must be approve, edit or reject")
    persona = dict(persona or {})
    strategy = dict(strategy or {})
    if action == "reject":
        wrapped = {"value": None, "provenance": "rejected"}
    elif action == "edit":
        wrapped = {"value": _clean_edit(field, value), "provenance": "edited"}
    else:
        brief = creative_brief_from(name, persona, strategy)
        if field not in brief:
            raise ValueError("nothing to approve")
        wrapped = {"value": brief[field], "provenance": "approved"}
    store = _put_field(persona, strategy, field, wrapped)
    return persona, strategy, {"persona": store == "persona", "strategy": store == "strategy"}


def _clean_edit(field: str, value):
    if field in _LIST_FIELDS:
        if isinstance(value, str):
            parts = re.split(r"[\n,]", value)
        elif isinstance(value, list):
            parts = value
        else:
            raise ValueError("value must be text or a list")
        items = [_clip_text(part, 80) for part in parts if str(part or "").strip()]
        if not items:
            raise ValueError("value required")
        return items[:8]
    if isinstance(value, list):
        value = ", ".join(str(part) for part in value if str(part or "").strip())
    if not isinstance(value, str):
        raise ValueError("value must be text")
    text = _clip_text(value, 240)
    if not text:
        raise ValueError("value required")
    return text


def stamp_proposal(built: dict, channel_name: str | None) -> dict:
    """Fill empty DNA fields on an onboarding draft. Never replaces a value or a rejection."""
    proposal = proposal_for(channel_name)
    if not proposal or not isinstance(built, dict):
        return built
    persona = dict(built.get("persona") or {})
    strategy = dict(built.get("strategy") or {})
    for field, proposed in proposal.items():
        value, _, rejected = _read_field(field, persona, strategy)
        if rejected or not _blank(value):
            continue
        store, key = _FIELD_WRITE[field]
        bag = persona if store == "persona" else strategy
        bag[key] = {"value": proposed, "provenance": "inferred"}
    out = dict(built)
    out["persona"] = persona
    out["strategy"] = strategy
    return out


def creative_brief(channel_id: str) -> dict:
    rows = db.read(
        "SELECT display_name, persona, strategy, COALESCE(persona_version, 1) "
        "FROM creator_channels WHERE id = %s",
        (channel_id,),
    )
    if not rows:
        raise HTTPException(404, "channel not found")
    name, persona, strategy, version = rows[0]
    return creative_brief_from(name, _as_dict(persona), _as_dict(strategy), int(version or 1))


def decide_creative_field(user_id: str, channel_id: str, field: str, action: str,
                          value=None) -> dict:
    """Store one decision on the persona or strategy version and return the brief."""
    rows = db.read(
        "SELECT display_name, persona, strategy, COALESCE(persona_version, 1) "
        "FROM creator_channels WHERE id = %s",
        (channel_id,),
    )
    if not rows:
        raise HTTPException(404, "channel not found")
    name, persona, strategy, version = rows[0]
    persona = _as_dict(persona)
    strategy = _as_dict(strategy)
    try:
        persona, strategy, touched = apply_decision(
            persona, strategy, name=name, field=field, action=action, value=value)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    if touched["persona"] or touched["strategy"]:
        from . import creators

        with db.session() as conn:
            with conn.cursor() as cur:
                if touched["persona"]:
                    creators._save_version(cur, channel_id, "persona", persona, user_id)
                if touched["strategy"]:
                    creators._save_version(cur, channel_id, "strategy", strategy, user_id)
        fresh = db.read(
            "SELECT COALESCE(persona_version, 1) FROM creator_channels WHERE id = %s",
            (channel_id,),
        )
        version = fresh[0][0] if fresh else version
    return creative_brief_from(name, persona, strategy, int(version or 1))


def _union(current, extra) -> list:
    if isinstance(extra, str):
        extra = [extra]
    out = []
    for item in list(current or []) + list(extra or []):
        text = _clip_text(item, 120)
        if text and text not in out:
            out.append(text)
    return out


def attach_creative_dna(merged: dict, *, name, persona, strategy) -> dict:
    """Add the brief to a creator context.

    Binding dislikes and boundaries join the filters ideation already sends.
    Binding identity fills an empty point of view, so it is not sent twice.
    Inferred fields stay in ``creative_dna`` hints and do not become filters.
    """
    persona = persona if isinstance(persona, dict) else {}
    strategy = strategy if isinstance(strategy, dict) else {}
    brief = creative_brief_from(name, persona, strategy)
    merged = dict(merged or {})
    provenance = brief.get("provenance") or {}
    copied_identity = False
    if provenance.get("identity") in _BINDING_STATUS and brief.get("identity") \
            and not merged.get("point_of_view"):
        merged["point_of_view"] = brief["identity"]
        copied_identity = True
    if provenance.get("interests") in _BINDING_STATUS and brief.get("interests") \
            and not merged.get("interests"):
        merged["interests"] = brief["interests"]
    if provenance.get("personality") in _BINDING_STATUS and brief.get("personality") \
            and not merged.get("tone"):
        merged["tone"] = _line(brief["personality"])
    if provenance.get("audience_segments") in _BINDING_STATUS and brief.get("audience_segments") \
            and not merged.get("audience"):
        merged["audience"] = _line(brief["audience_segments"])
    if provenance.get("formats") in _BINDING_STATUS and brief.get("formats") \
            and not merged.get("format"):
        merged["format"] = _line(brief["formats"])
    if provenance.get("production_capabilities") in _BINDING_STATUS \
            and brief.get("production_capabilities") and not merged.get("equipment"):
        merged["equipment"] = _line(brief["production_capabilities"])
    if provenance.get("humor_style") in _BINDING_STATUS and brief.get("humor_style"):
        merged["humor_style"] = brief["humor_style"]
    if provenance.get("narration_style") in _BINDING_STATUS and brief.get("narration_style"):
        merged["narration_style"] = brief["narration_style"]
    if provenance.get("growth_objectives") in _BINDING_STATUS and brief.get("growth_objectives") \
            and not merged.get("goals"):
        goals = brief["growth_objectives"]
        merged["goals"] = goals if isinstance(goals, list) else [goals]
    if provenance.get("dislikes") in _BINDING_STATUS and brief.get("dislikes"):
        merged["avoid_topics"] = _union(merged.get("avoid_topics"), brief["dislikes"])
    if provenance.get("boundaries") in _BINDING_STATUS and brief.get("boundaries"):
        merged["exclusions"] = _union(merged.get("exclusions"), brief["boundaries"])
    strat = merged.get("strategy")
    if isinstance(strat, dict):
        positioning = strat.get("positioning")
        if isinstance(positioning, dict) and "value" in positioning:
            strat = dict(strat)
            if provenance.get("positioning") in _BINDING_STATUS:
                strat["positioning"] = brief.get("positioning") or ""
            else:
                strat["positioning"] = ""
            merged["strategy"] = strat
        elif provenance.get("positioning") in _BINDING_STATUS and not strat.get("positioning") \
                and brief.get("positioning"):
            strat = dict(strat)
            strat["positioning"] = brief["positioning"]
            merged["strategy"] = strat
    elif provenance.get("positioning") in _BINDING_STATUS and brief.get("positioning"):
        merged["strategy"] = {"positioning": brief["positioning"]}
    binding, hints = [], []
    for field, label in _DNA_LINES:
        if field not in brief:
            continue
        if field == "identity" and copied_identity:
            continue
        line = f"{label}: {_line(brief[field])}"
        if provenance.get(field) in _BINDING_STATUS:
            binding.append(line)
        elif provenance.get(field) == "inferred":
            hints.append(line)
    if provenance.get("interests") == "inferred" and brief.get("interests"):
        hints.append(f"Topics: {_line(brief['interests'])}")
    if provenance.get("positioning") == "inferred" and brief.get("positioning"):
        hints.append(f"Positioning: {_line(brief['positioning'])}")
    if brief.get("open_topics"):
        hints.append(f"Open topics: {_line(brief['open_topics'])}")
    for field, label in (
        ("audience_segments", "Audience"),
        ("formats", "Formats"),
        ("production_capabilities", "Production"),
        ("language", "Language"),
        ("growth_objectives", "Goals"),
        ("dislikes", "Avoid"),
        ("boundaries", "Boundaries"),
    ):
        if provenance.get(field) == "inferred" and brief.get(field):
            hints.append(f"{label}: {_line(brief[field])}")
    if binding or hints:
        merged["creative_dna"] = {"binding": binding, "hints": hints}
    return merged
