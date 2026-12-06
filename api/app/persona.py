"""Creator persona: who this creator is, as a versioned document whose every
field says whether the creator said it or the system inferred it.

1. **Interview.** Nothing long up front. If the channel questionnaire
   (channel_profile.py) is not answered, a three-tap quick start asks what the
   channel is about, how videos should feel and what the creator can record.
   After that, at most three contextual follow-ups at a time, chosen from what
   is still unknown: a question is never asked when its answer is already
   available (the questionnaire, the persona, the public channel metadata or
   stored video titles), its options are built from what is known (the
   creator's own subjects, the software their interests name), and its wording
   rotates so a returning creator does not read the same sentence twice. One
   optional model call (on the creator's paired device) may propose inferred
   fields, each citing the facts it rests on, and up to two more questions.

2. **Persona.** ``derive`` is pure: answers, channel facts, stored videos, the
   approved strategy and the shaped model output in; field records out. Each
   field record carries ``status``:

   * ``confirmed`` - the creator said it (an answer);
   * ``inferred``  - derived by a rule or the model, with ``evidence`` refs and
     ``confidence`` (0-1); a hint, never binding;
   * ``approved``  - an inferred value the creator approved;
   * ``edited``    - the creator replaced the value;
   * ``rejected``  - the creator rejected it; it is never proposed again with
     the same value.

   Every change is a new row in ``channel_persona_versions`` (migration 0088);
   reverting copies an older version forward, so history is never lost.

3. **Brief.** ``creative_brief(channel_id)`` (round-4 contract #1) is the
   compact (<= 2 KB) projection the ideation and script prompts read. Only
   confirmed / approved / edited fields are listed under ``binding``.

The creative identity is proposed from the answers by a template over the
creator's subject domain and personality ("Making technology unexpectedly
entertaining" for a humorous, surprise-loving tech channel), never hard-coded
for one channel, and always lands as ``inferred`` until the creator approves it.
"""
from __future__ import annotations

import datetime
import hashlib
import json
import re
import statistics
import time

from fastapi import HTTPException

from . import db

SCHEMA_VERSION = 1
BRIEF_MAX_BYTES = 2048
QUESTIONS_PER_ROUND = 3
INFERENCE_KIND = "persona_inference"
INFERENCE_DEADLINE_SECONDS = 600   # the Mac is shared: the device may be busy with other jobs
MAX_INFERENCE_CALLS_PER_DAY = 4
STATUSES = ("confirmed", "inferred", "approved", "edited", "rejected")
BINDING = ("confirmed", "approved", "edited")

# (key, group, label, kind). Groups are the mandate's persona sections.
FIELDS = (
    ("identity", "Identity & expertise", "Creative identity", "text"),
    ("expertise", "Identity & expertise", "Expertise", "list"),
    ("positioning", "Positioning", "Positioning", "text"),
    ("audience_segments", "Audience", "Audience segments", "list"),
    ("personality", "Creative personality", "Personality traits", "list"),
    ("humor_style", "Creative personality", "Humour style", "text"),
    ("storytelling", "Storytelling", "Storytelling preferences", "list"),
    ("production_capabilities", "Production", "Production capabilities", "list"),
    ("production_difficulty", "Production", "Production difficulty preference", "text"),
    ("interests", "Topics", "Topic interests", "list"),
    ("explains_best", "Topics", "Enjoys explaining", "list"),
    ("dislikes", "Boundaries", "Disliked topics", "list"),
    ("boundaries", "Boundaries", "Creative boundaries", "list"),
    ("signature_formats", "Formats", "Signature formats", "list"),
    ("preferred_duration", "Formats", "Preferred duration", "text"),
    ("language", "Language & narration", "Language", "text"),
    ("narration_style", "Language & narration", "Narration style", "text"),
    ("growth_objectives", "Growth", "Growth objectives", "list"),
    ("evidence_uncertainty", "Evidence & uncertainty", "What is still uncertain", "list"),
)
FIELD_KEYS = tuple(f[0] for f in FIELDS)
FIELD_KIND = {f[0]: f[3] for f in FIELDS}
FIELD_LABEL = {f[0]: f[2] for f in FIELDS}
FIELD_GROUP = {f[0]: f[1] for f in FIELDS}
# Informational, never approvable or binding.
META_FIELDS = ("evidence_uncertainty",)


def _now() -> datetime.datetime:
    return datetime.datetime.now(datetime.timezone.utc)


def _clean(value, limit: int = 160) -> str:
    return " ".join(str(value or "").split())[:limit]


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


def _vals(answers: dict, qid: str) -> list[str]:
    raw = (answers or {}).get(qid)
    if raw in (None, "", [], {}):
        return []
    raw = raw if isinstance(raw, list) else [raw]
    out = []
    for item in raw:
        text = _clean(item, 120)
        if text and text not in out:
            out.append(text)
    return out[:12]


def ev(kind: str, text: str, ref: str | None = None) -> dict:
    """One piece of evidence. kind: answer | persona_answer | channel | video |
    strategy | model | competitor | rule."""
    out = {"kind": kind, "text": _clean(text, 200)}
    if ref:
        out["ref"] = str(ref)[:200]
    return out


def record(key: str, value, status: str, *, evidence: list[dict] | None = None,
           confidence: float | None = None, source: str = "rule", **extra) -> dict:
    if FIELD_KIND.get(key) == "list":
        value = [v for v in (value if isinstance(value, list) else [value]) if v][:10]
    out = {"value": value, "status": status, "source": source,
           "evidence": (evidence or [])[:6],
           "confidence": None if status == "confirmed" or confidence is None
           else round(max(0.05, min(0.95, confidence)), 2)}
    out.update({k: v for k, v in extra.items() if v is not None})
    return out


def _confidence(evidence: list[dict], base: float = 0.35) -> float:
    kinds = {e.get("kind") for e in evidence}
    return base + 0.12 * min(len(evidence), 4) + (0.08 if len(kinds) >= 2 else 0.0)


# --- vocabulary -----------------------------------------------------------------

# Subject domains for the identity template. A label matches a domain when one
# of the domain's words appears in it.
DOMAINS = (
    ("technology", ("ai", "artificial intelligence", "tech", "technology", "software", "code",
                    "coding", "programming", "developer", "engineering", "editing",
                    "video editing", "davinci", "premiere", "after effects", "blender",
                    "productivity", "gadget", "computer", "laptop", "gpu", "pc", "app",
                    "apps", "automation", "digital", "emerging", "robot", "robotics", "3d",
                    "photoshop", "chatgpt", "creative tools", "inventions", "gaming tech",
                    "electronics", "arduino", "linux", "web", "cybersecurity", "data")),
    ("gaming", ("gaming", "games", "game", "gameplay", "esports", "minecraft", "speedrun")),
    ("cooking", ("cooking", "recipe", "recipes", "food", "baking", "kitchen")),
    ("money", ("finance", "money", "investing", "budget", "crypto", "business")),
    ("fitness", ("fitness", "workout", "gym", "health", "running", "yoga")),
    ("science", ("science", "physics", "chemistry", "biology", "space", "math")),
    ("music", ("music", "guitar", "piano", "producing", "beats", "singing")),
    ("history", ("history", "historical", "war", "ancient")),
    ("art and design", ("art", "drawing", "design", "illustration", "painting", "animation")),
    ("travel", ("travel", "places", "city", "cities")),
    ("motivation", ("quotes", "motivation", "motivational", "inspiration", "wisdom")),
    ("comedy", ("funny", "comedy", "humor", "humour", "memes", "sketch", "sketches")),
)
SOFTWARE = ("OBS Studio", "DaVinci Resolve", "Premiere Pro", "Final Cut Pro", "CapCut",
            "After Effects", "Blender", "VS Code", "ChatGPT or other AI tools", "Canva",
            "Figma", "Photoshop")
GEAR = ("A decent USB or XLR microphone", "Webcam", "Mirrorless or DSLR camera",
        "Phone camera", "Lights", "A second monitor", "A gaming or GPU desktop",
        "A laptop only", "Green screen")
LAUGH = (("absurd", "Absurd situations taken seriously"),
         ("twist", "Unexpected twists"),
         ("fails", "Things going wrong"),
         ("deadpan", "Deadpan understatement"),
         ("wordplay", "Clever wordplay"),
         ("self", "Laughing at myself"),
         ("characters", "Characters and voices"),
         ("serious", "Keep my videos mostly serious"))
STORY = (("reveal", "Build up to a reveal"),
         ("struggle", "Problem, struggle, then the fix"),
         ("diary", "An experiment diary: try, fail, adjust"),
         ("list", "A fast run of surprises"),
         ("sketch", "Short sketches or skits"),
         ("explainer", "Step-by-step explanation"))
FEEL = (("learned", "I learned something useful"),
        ("laughed", "That was genuinely funny"),
        ("try", "I want to try that myself"),
        ("mindblown", "I did not know that was possible"),
        ("calm", "That was relaxing to watch"))
DIFFICULTY = (("easy", "Easy: one session at my desk"),
              ("moderate", "Moderate: about half a day with some graphics"),
              ("ambitious", "Ambitious: several days for the right idea"))
NARRATION = (("friend", "Conversational, like talking to a friend"),
             ("punchy", "Fast and punchy"),
             ("precise", "Calm and precise"),
             ("characters", "Playful, with voices and asides"),
             ("text", "Mostly on-screen text, little voice"))
DISLIKE_GENERIC = ("Doom and fear-mongering", "Clickbait drama", "Unboxings and gear hauls",
                   "Crypto and get-rich-quick", "Politics", "Celebrity gossip")
DISLIKE_TECH = ("AI hype and doom", "Spec-sheet comparisons", "'Top 10 apps' lists",
                "Tech news recaps")
QUICK_TONES = (("humorous", "Funny"), ("energetic", "Energetic"), ("calm", "Calm and clear"),
               ("analytical", "Analytical"), ("candid", "Personal"))
QUICK_RECORDING = (("screen", "Screen recording"), ("voice", "Voice-over"),
                   ("camera", "On camera"), ("hands", "Hands or desk shots"),
                   ("animation", "Animation"))


def _o(oid: str, label: str) -> dict:
    return {"id": oid, "label": label}


def _label(table, oid: str) -> str:
    return next((label for i, label in table if i == oid), oid)


def _labels(table, values: list[str]) -> list[str]:
    return [_label(table, v) for v in values]


def domain_of(labels: list[str]) -> tuple[str | None, list[str]]:
    """The subject domain most of the labels belong to, and the labels that
    put it there."""
    counts: dict[str, list[str]] = {}
    for label in labels:
        low = f" {label.lower()} "
        for name, words in DOMAINS:
            if any(re.search(rf"(?<![a-z]){re.escape(w)}(?![a-z])", low) for w in words):
                counts.setdefault(name, []).append(label)
                break
    if not counts:
        return None, []
    name = max(counts, key=lambda k: (len(counts[k]), -[d[0] for d in DOMAINS].index(k)))
    return name, counts[name]


# --- inputs -----------------------------------------------------------------------

def load_state(channel_id: str) -> dict:
    try:
        rows = db.read("SELECT answers, asked, inference, updated_at FROM channel_persona_state "
                       "WHERE channel_id = %s", (channel_id,))
    except Exception:  # noqa: BLE001 - before migration 0088
        return {"answers": {}, "asked": [], "inference": {}, "migrated": False}
    if not rows:
        return {"answers": {}, "asked": [], "inference": {}, "migrated": True}
    r = rows[0]
    return {"answers": _as_dict(r[0]), "asked": _as_list(r[1]), "inference": _as_dict(r[2]),
            "updated_at": r[3].isoformat() if hasattr(r[3], "isoformat") else r[3],
            "migrated": True}


def gather_inputs(channel_id: str, state: dict | None = None) -> dict:
    """Everything the persona is derived from. DB only, no provider call."""
    from . import channel_profile

    state = state if state is not None else load_state(channel_id)
    rows = db.read("SELECT display_name, description, niche, niches, language, category, "
                   "context, resolved_id FROM creator_channels WHERE id = %s", (channel_id,))
    channel, videos = {}, []
    if rows:
        name, description, niche, niches, language, category, context, resolved_id = rows[0]
        channel = {"display_name": name, "description": description, "niche": niche,
                   "niches": niches if isinstance(niches, list) else [],
                   "language": language, "category": category, "resolved_id": resolved_id}
        try:
            videos, _origin = channel_profile._stored_videos({"context": context}, None)
        except Exception:  # noqa: BLE001 - no stored uploads is a fact, not an error
            videos = []
    answers = channel_profile.load_answers(channel_id).get("answers") or {}
    strategy = None
    try:
        approved = channel_profile.current_proposals(channel_id).get("approved")
        if approved:
            pos = ((approved.get("strategy") or {}).get("sections") or {}).get("positioning") or {}
            strategy = {"positioning": pos.get("value"), "version": approved.get("version")}
    except Exception:  # noqa: BLE001 - before 0082 there is no approved strategy
        strategy = None
    return {"channel": channel, "answers": answers, "persona_answers": state.get("answers") or {},
            "videos": videos, "strategy": strategy,
            "model": (state.get("inference") or {}).get("result") or {}}


def merged_answers(inputs: dict) -> dict:
    """Questionnaire answers, with the quick-start answers filling any gap."""
    out = dict(inputs.get("persona_answers") or {})
    for k, v in (inputs.get("answers") or {}).items():
        if _vals({k: v}, k):
            out[k] = v
    return out


# --- 2. derive ----------------------------------------------------------------------

_HUMOR_WORDS = re.compile(r"\b(funny|fun|humou?r|comedy|laugh\w*|memes?|jokes?|hilarious|"
                          r"sketch\w*|viral moments|relatable)\b", re.I)


def _trait(traits: dict, name: str, evidence: dict) -> None:
    traits.setdefault(name, []).append(evidence)


def derive(inputs: dict) -> dict:
    """Pure: the persona field records derived from ``inputs``."""
    from .channel_profile import CONTENT, LANGUAGES, RECORDING, answer_labels

    a = merged_answers(inputs)
    pa = inputs.get("persona_answers") or {}
    channel = inputs.get("channel") or {}
    videos = inputs.get("videos") or []
    model = inputs.get("model") or {}
    labels = answer_labels(a)
    fields: dict[str, dict] = {}

    def answered(qid, text=None):
        vals = labels.get(qid) or _vals(a, qid)
        return ev("answer" if qid in (inputs.get("answers") or {}) else "persona_answer",
                  text or f"You answered: {'; '.join(vals)[:150]}", qid)

    interests = _vals(a, "interests")
    tone = set(_vals(a, "tone"))
    content = set(_vals(a, "content"))
    recording = set(_vals(a, "recording"))
    laugh = set(_vals(pa, "p_laugh"))
    feel = set(_vals(pa, "p_feel"))
    story = _vals(pa, "p_story")
    description = str(channel.get("description") or "")

    # --- topics
    if interests:
        fields["interests"] = record("interests", interests, "confirmed",
                                     evidence=[answered("interests")], source="questionnaire")
    elif channel.get("niches") or channel.get("niche"):
        vals = [x for x in [channel.get("niche")] + list(channel.get("niches") or []) if x]
        fields["interests"] = record("interests", vals, "inferred", confidence=0.5,
                                     evidence=[ev("channel", "Saved channel niches", "niches")],
                                     source="channel")
    if _vals(pa, "p_explain"):
        fields["explains_best"] = record("explains_best", _vals(pa, "p_explain"), "confirmed",
                                         evidence=[answered("p_explain")], source="interview")
    elif "explainers" in content or "tutorials" in content:
        fields["explains_best"] = record(
            "explains_best", [f"How {i} works" for i in interests[:2]] or ["How things work"],
            "inferred", confidence=0.4, evidence=[answered("content")], source="rule")

    # --- expertise
    exp = (labels.get("expertise") or []) + [f"First-hand: {x}" for x in labels.get("firsthand") or []]
    if exp:
        fields["expertise"] = record("expertise", exp, "confirmed",
                                     evidence=[answered("expertise")], source="questionnaire")

    # --- humour
    if laugh and laugh != {"serious"}:
        fields["humor_style"] = record(
            "humor_style", "; ".join(_labels(LAUGH, [x for x in _vals(pa, "p_laugh") if x != "serious"])),
            "confirmed", evidence=[answered("p_laugh")], source="interview")
    elif laugh == {"serious"}:
        fields["humor_style"] = record("humor_style", "Mostly serious; light humour at most",
                                       "confirmed", evidence=[answered("p_laugh")],
                                       source="interview")
    else:
        hev = []
        if "humorous" in tone:
            hev.append(answered("tone"))
        if _HUMOR_WORDS.search(description):
            hev.append(ev("channel", "Your public channel description mentions humour",
                          "description"))
        if hev:
            style = ("Playful and observational" if "energetic" in tone or "stories" in content
                     else "Light, observational humour")
            fields["humor_style"] = record("humor_style", style, "inferred",
                                           confidence=_confidence(hev, 0.25), evidence=hev,
                                           source="rule")
    if model.get("humor_style") and "humor_style" not in fields:
        m = model["humor_style"]
        fields["humor_style"] = record("humor_style", m["text"], "inferred", confidence=0.5,
                                       evidence=m["evidence"], source="model")

    # --- personality traits, each with its evidence
    traits: dict[str, list[dict]] = {}
    humorous = "humorous" in tone or (laugh and laugh != {"serious"}) or \
        bool(_HUMOR_WORDS.search(description))
    if len(interests) >= 3:
        _trait(traits, "curious", ev("answer", f"{len(interests)} different subjects chosen",
                                     "interests"))
    if content & {"experiments", "explainers"}:
        _trait(traits, "curious", answered("content"))
    if humorous:
        _trait(traits, "humorous", answered("tone") if "humorous" in tone else
               answered("p_laugh") if laugh else
               ev("channel", "Your channel description mentions humour", "description"))
    if humorous and (tone & {"energetic"} or laugh & {"absurd", "wordplay", "characters"}
                     or "stories" in content):
        _trait(traits, "playful", answered("p_laugh") if laugh & {"absurd", "wordplay", "characters"}
               else answered("tone") if "energetic" in tone else answered("content"))
    inventive_terms = [i for i in interests if re.search(r"experiment|invent|creative tool|build|"
                                                         r"maker|hack|diy|automation", i, re.I)]
    if "experiments" in content or inventive_terms:
        _trait(traits, "inventive", answered("content") if "experiments" in content else
               ev("answer", f"Interests include {', '.join(inventive_terms[:2])}", "interests"))
    if laugh & {"twist", "absurd"} or feel & {"mindblown"}:
        _trait(traits, "surprising", answered("p_laugh") if laugh & {"twist", "absurd"}
               else answered("p_feel"))
    elif "experiments" in content and humorous:
        _trait(traits, "surprising", ev("rule", "Experiments with humour lean on unexpected "
                                                "outcomes", "content+tone"))
    expertise = set(_vals(a, "expertise"))
    audience = set(_vals(a, "audience"))
    if (expertise & {"pro", "experienced"} and (audience & {"beginners", "general", "same_problem"}
                                                 or humorous)) or \
            ("teach" in set(_vals(a, "goals")) and humorous):
        _trait(traits, "intelligent but accessible",
               answered("expertise") if expertise else answered("goals"))
    if recording & {"screen", "animation", "hands"} or _vals(a, "visuals"):
        _trait(traits, "visual", answered("recording"))
    if recording & {"camera"} or tone & {"candid"} or "public" in set(_vals(a, "learning_style")) \
            or laugh & {"self"}:
        _trait(traits, "human", answered("recording") if "camera" in recording
               else answered("tone") if "candid" in tone else
               answered("p_laugh") if "self" in laugh else answered("learning_style"))
    for tid, word in (("calm", "calm"), ("analytical", "analytical"), ("energetic", "energetic"),
                      ("candid", "candid")):
        if tid in tone:
            _trait(traits, word, answered("tone"))
    for item in model.get("personality") or []:
        if item["trait"] not in traits:
            traits[item["trait"]] = item["evidence"] + [ev("model", "Proposed by the local model")]
    order = ["curious", "humorous", "playful", "inventive", "surprising",
             "intelligent but accessible", "visual", "human", "calm", "analytical",
             "energetic", "candid"]
    names = sorted(traits, key=lambda t: order.index(t) if t in order else 99)
    if names:
        flat = [e for t in names for e in traits[t][:1]]
        fields["personality"] = record(
            "personality", names, "inferred", confidence=_confidence(flat, 0.2),
            evidence=flat, source="rule+model" if model.get("personality") else "rule",
            per_item={t: traits[t][:2] for t in names})

    # --- identity: a template over the subject domain and the personality
    subject_labels = interests or list((fields.get("interests") or {}).get("value") or [])
    domain, domain_labels = domain_of(subject_labels)
    if domain:
        domain_ev = ev("answer", f"Your subjects ({', '.join(domain_labels[:3])}) are about "
                                 f"{domain}", "interests")
        if "humorous" in traits and "surprising" in traits:
            text = f"Making {domain} unexpectedly entertaining"
        elif "humorous" in traits:
            text = f"Making {domain} genuinely funny"
        elif "inventive" in traits:
            text = f"Putting {domain} to the test"
        elif "stories" in content:
            text = f"Telling the human stories behind {domain}"
        else:
            text = f"Making {domain} easy to understand"
        id_ev = [domain_ev] + [traits[t][0] for t in ("humorous", "surprising", "inventive")
                               if t in traits]
        alternatives = []
        if model.get("identity") and _clean(model["identity"]["text"]).lower() != text.lower():
            alternatives.append({"value": model["identity"]["text"], "source": "model",
                                 "evidence": model["identity"]["evidence"]})
        fields["identity"] = record("identity", text, "inferred",
                                    confidence=_confidence(id_ev, 0.2), evidence=id_ev,
                                    source="rule", alternatives=alternatives or None,
                                    domain=domain)
    elif model.get("identity"):
        fields["identity"] = record("identity", model["identity"]["text"], "inferred",
                                    confidence=0.45, evidence=model["identity"]["evidence"],
                                    source="model")

    # --- positioning: the approved strategy, else a derived sentence
    strategy = inputs.get("strategy") or {}
    if strategy.get("positioning"):
        fields["positioning"] = record(
            "positioning", strategy["positioning"], "approved", source="strategy",
            evidence=[ev("strategy", f"Approved channel strategy v{strategy.get('version')}",
                         f"strategy:{strategy.get('version')}")])
    elif interests:
        kinds = [x["label"].lower() for x in CONTENT if x["id"] in content][:2]
        who = (labels.get("audience") or ["curious viewers"])[0].lower()
        text = (f"{' and '.join(kinds).capitalize() or 'Videos'} about "
                f"{', '.join(interests[:3])} for {who}")
        if "identity" in fields:
            text += f" - {fields['identity']['value'][0].lower()}{fields['identity']['value'][1:]}"
        pev = [answered("interests")] + ([answered("content")] if content else [])
        fields["positioning"] = record("positioning", text, "inferred",
                                       confidence=_confidence(pev, 0.2), evidence=pev,
                                       source="rule")

    # --- audience
    if labels.get("audience"):
        fields["audience_segments"] = record("audience_segments", labels["audience"],
                                             "confirmed", evidence=[answered("audience")],
                                             source="questionnaire")
    else:
        segs, sev = [], []
        if expertise & {"pro", "experienced"}:
            segs.append("People who know the basics and want the next step")
            sev.append(answered("expertise"))
        if humorous or content & {"stories", "compilations", "commentary"}:
            segs.append("General viewers who want to be entertained while learning")
            sev.append(answered("tone") if "humorous" in tone else answered("content"))
        for s in model.get("audience_segments") or []:
            segs.append(s["text"])
            sev.extend(s["evidence"][:1])
        if segs:
            fields["audience_segments"] = record("audience_segments", segs, "inferred",
                                                 confidence=_confidence(sev, 0.15),
                                                 evidence=sev, source="rule")

    # --- storytelling
    st = _labels(STORY, story) + [f"Viewer should feel: {x}" for x in _labels(FEEL, _vals(pa, "p_feel"))]
    if st:
        fields["storytelling"] = record("storytelling", st, "confirmed",
                                        evidence=[answered("p_story")] if story
                                        else [answered("p_feel")], source="interview")
    else:
        inferred, sev = [], []
        if "experiments" in content:
            inferred.append("An experiment diary: try, fail, adjust")
            sev.append(answered("content"))
        if "stories" in content:
            inferred.append("Short sketches or skits")
            sev.append(answered("content"))
        if content & {"tutorials", "explainers"}:
            inferred.append("Problem, struggle, then the fix")
            sev.append(answered("content"))
        for s in model.get("storytelling") or []:
            inferred.append(s["text"])
            sev.extend(s["evidence"][:1])
        if inferred:
            fields["storytelling"] = record("storytelling", list(dict.fromkeys(inferred)),
                                            "inferred", confidence=_confidence(sev, 0.15),
                                            evidence=sev, source="rule")

    # --- production
    caps = [x["label"] for x in RECORDING if x["id"] in recording]
    caps += [v for v in _vals(a, "recording") if v not in {x["id"] for x in RECORDING}]
    caps += _vals(pa, "p_gear") + _vals(pa, "p_software")
    if caps:
        cev = [answered("recording")] if recording else []
        if _vals(pa, "p_gear"):
            cev.append(answered("p_gear"))
        if _vals(pa, "p_software"):
            cev.append(answered("p_software"))
        fields["production_capabilities"] = record("production_capabilities", caps, "confirmed",
                                                   evidence=cev, source="questionnaire+interview")
    if _vals(pa, "p_difficulty"):
        fields["production_difficulty"] = record(
            "production_difficulty", _label(DIFFICULTY, _vals(pa, "p_difficulty")[0]),
            "confirmed", evidence=[answered("p_difficulty")], source="interview")
    elif _vals(a, "time"):
        t = _vals(a, "time")[0]
        level = {"lt2": "easy", "2to5": "easy", "5to10": "moderate"}.get(t, "ambitious")
        fields["production_difficulty"] = record(
            "production_difficulty", _label(DIFFICULTY, level), "inferred", confidence=0.55,
            evidence=[answered("time")], source="rule")

    # --- boundaries and dislikes
    avoid = _vals(a, "avoid")
    boundary_ids = {"face": "No on-camera presenting", "sponsored": "No sponsored content",
                    "cant_record": "Only ideas I can record myself"}
    bounds = [boundary_ids[x] for x in avoid if x in boundary_ids]
    dislikes = [{"politics": "Politics", "rumours": "Unverified rumours"}.get(x, x)
                for x in avoid if x not in boundary_ids]
    dislikes += _vals(pa, "p_dislike")
    if dislikes:
        fields["dislikes"] = record("dislikes", list(dict.fromkeys(dislikes)), "confirmed",
                                    evidence=[answered("avoid")] if avoid else [answered("p_dislike")],
                                    source="questionnaire+interview")
    if bounds:
        fields["boundaries"] = record("boundaries", bounds, "confirmed",
                                      evidence=[answered("avoid")], source="questionnaire")
    elif recording and "camera" not in recording:
        fields["boundaries"] = record("boundaries", ["No on-camera presenting"], "inferred",
                                      confidence=0.6, evidence=[answered("recording")],
                                      source="rule")

    # --- duration
    if labels.get("length"):
        fields["preferred_duration"] = record("preferred_duration", "; ".join(labels["length"]),
                                              "confirmed", evidence=[answered("length")],
                                              source="questionnaire")
    else:
        durations = [v["duration_seconds"] for v in videos
                     if isinstance(v.get("duration_seconds"), (int, float))]
        if len(durations) >= 3:
            med = statistics.median(durations)
            bucket = ("Shorts under a minute" if med <= 60 else "Short-form up to 3 minutes"
                      if med <= 180 else "3 to 8 minutes" if med <= 480 else "8 to 15 minutes"
                      if med <= 900 else "15 minutes or more")
            fields["preferred_duration"] = record(
                "preferred_duration", bucket, "inferred", confidence=0.5, source="channel",
                evidence=[ev("video", f"Median length of {len(durations)} stored uploads: "
                                      f"{med / 60:.1f} min", "videos")])

    # --- language and narration
    if _vals(a, "languages"):
        langs = labels.get("languages") or _vals(a, "languages")
        fields["language"] = record("language", ", ".join(langs), "confirmed",
                                    evidence=[answered("languages")], source="questionnaire")
    elif channel.get("language"):
        lang = channel["language"]
        name = next((x["label"] for x in LANGUAGES if x["id"] == lang.split("-")[0]), lang)
        fields["language"] = record("language", name, "inferred", confidence=0.8,
                                    evidence=[ev("channel", f"Public channel language: {lang}",
                                                 "language")], source="channel")
    if _vals(pa, "p_narration"):
        fields["narration_style"] = record(
            "narration_style", _label(NARRATION, _vals(pa, "p_narration")[0]), "confirmed",
            evidence=[answered("p_narration")], source="interview")
    elif tone:
        style = ("Conversational and playful, with quick asides" if "humorous" in tone
                 else "Fast and punchy" if "energetic" in tone
                 else "Calm and precise" if tone & {"calm", "analytical"}
                 else "Conversational, like talking to a friend")
        fields["narration_style"] = record("narration_style", style, "inferred",
                                           confidence=0.45, evidence=[answered("tone")],
                                           source="rule")

    # --- growth
    growth = (labels.get("goals") or []) + _vals(pa, "p_ambition")
    if growth:
        gev = ([answered("goals")] if labels.get("goals") else []) + \
            ([answered("p_ambition")] if _vals(pa, "p_ambition") else [])
        fields["growth_objectives"] = record("growth_objectives", growth, "confirmed",
                                             evidence=gev, source="questionnaire+interview")

    # --- signature formats the creator picked in the interview
    if _vals(pa, "p_signature"):
        fields["signature_formats"] = record("signature_formats", _vals(pa, "p_signature"),
                                             "confirmed", evidence=[answered("p_signature")],
                                             source="interview")
    elif fields.get("personality") and fields.get("interests"):
        from .playbook import channel_playbook

        top = [f["name"] for f in channel_playbook(fields)["signature_formats"][:3]]
        if top:
            fields["signature_formats"] = record(
                "signature_formats", top, "inferred", confidence=0.4, source="playbook",
                evidence=[ev("rule", "Generic playbook mechanisms that fit your personality "
                                     "and what you can record", "playbook")])

    # --- evidence & uncertainty
    gaps = []
    for key in ("identity", "personality", "humor_style", "audience_segments", "storytelling",
                "narration_style", "production_difficulty", "preferred_duration"):
        f = fields.get(key)
        if not f:
            gaps.append(f"{FIELD_LABEL[key]}: not known yet")
        elif f["status"] == "inferred" and (f.get("confidence") or 0) < 0.5:
            gaps.append(f"{FIELD_LABEL[key]}: a weak inference "
                        f"({int((f.get('confidence') or 0) * 100)}% confidence)")
    if not videos:
        gaps.append("No stored uploads: nothing is inferred from your published videos")
    gaps.append("Nothing here uses analytics: retention, CTR and audience demographics "
                "are not available to ClipDesk")
    fields["evidence_uncertainty"] = record("evidence_uncertainty", gaps, "inferred",
                                            confidence=None, source="system")
    return fields


# --- merging a new derivation into the stored persona -------------------------------

def _same(a, b) -> bool:
    norm = (lambda v: json.dumps(v if not isinstance(v, str) else v.strip().lower(),
                                 sort_keys=True))
    return norm(a) == norm(b)


def merge(previous: dict | None, derived: dict) -> dict:
    """Creator decisions win. Approved and edited fields stay (a different new
    derivation is attached as ``suggestion``); a rejected value never comes
    back; confirmed and inferred fields follow the latest derivation."""
    previous = previous or {}
    out: dict = {}
    for key in FIELD_KEYS:
        prev, new = previous.get(key), derived.get(key)
        if prev and prev.get("status") in ("approved", "edited"):
            kept = {k: v for k, v in prev.items() if k != "suggestion"}
            if new and not _same(new["value"], prev["value"]) and new["status"] == "confirmed":
                # The creator answered something new since: their latest word wins.
                out[key] = {**new, "history_note": "replaced an earlier decision"}
                continue
            if new and not _same(new["value"], prev["value"]):
                kept["suggestion"] = {"value": new["value"], "source": new.get("source"),
                                      "evidence": new.get("evidence"),
                                      "confidence": new.get("confidence")}
            out[key] = kept
            continue
        rejected = list((prev or {}).get("rejected_values") or [])
        if prev and prev.get("status") == "rejected" and \
                not any(_same(prev["value"], r) for r in rejected):
            rejected.append(prev["value"])
        if new and any(_same(new["value"], r) for r in rejected) and new["status"] != "confirmed":
            out[key] = {**prev, "status": "rejected", "rejected_values": rejected[-5:]} \
                if prev else None
            if out[key] is None:
                out.pop(key)
            continue
        if new:
            out[key] = {**new, **({"rejected_values": rejected[-5:]} if rejected else {})}
        elif prev and prev.get("status") == "rejected":
            out[key] = {**prev, "rejected_values": rejected[-5:]}
    return out


def _fingerprint(fields: dict) -> str:
    slim = {k: [v.get("value"), v.get("status"), v.get("suggestion", {}).get("value")
                if isinstance(v.get("suggestion"), dict) else None]
            for k, v in sorted(fields.items())}
    return hashlib.sha256(json.dumps(slim, sort_keys=True, default=str).encode()).hexdigest()


# --- storage ------------------------------------------------------------------------

def current(channel_id: str) -> dict | None:
    try:
        rows = db.read("SELECT version, fields, change, created_at FROM channel_persona_versions "
                       "WHERE channel_id = %s ORDER BY version DESC LIMIT 1", (channel_id,))
    except Exception:  # noqa: BLE001 - before migration 0088
        return None
    if not rows:
        return None
    r = rows[0]
    return {"version": int(r[0]), "fields": _as_dict(r[1]), "change": _as_dict(r[2]),
            "created_at": r[3].isoformat() if hasattr(r[3], "isoformat") else r[3]}


def _write_version(channel_id: str, user_id: str | None, fields: dict, change: dict) -> int:
    with db.session() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT pg_advisory_xact_lock(hashtext(%s))", (f"persona:{channel_id}",))
            cur.execute("SELECT coalesce(max(version), 0) FROM channel_persona_versions "
                        "WHERE channel_id = %s", (channel_id,))
            version = int(cur.fetchone()[0]) + 1
            cur.execute("INSERT INTO channel_persona_versions (channel_id, version, fields, "
                        "change, created_by) VALUES (%s, %s, %s, %s, %s)",
                        (channel_id, version, json.dumps(fields), json.dumps(change), user_id))
    return version


def rebuild(channel_id: str, user_id: str | None = None, reason: str = "refresh",
            state: dict | None = None) -> dict:
    """Derive, merge over the current version and store a new version when
    anything changed. Returns the current persona."""
    inputs = gather_inputs(channel_id, state)
    prev = current(channel_id)
    merged = merge((prev or {}).get("fields"), derive(inputs))
    if prev and _fingerprint(prev["fields"]) == _fingerprint(merged):
        return prev
    changed = sorted(k for k in FIELD_KEYS
                     if json.dumps((prev or {}).get("fields", {}).get(k, {}).get("value"),
                                   default=str)
                     != json.dumps(merged.get(k, {}).get("value"), default=str))
    version = _write_version(channel_id, user_id, merged, {"action": reason, "fields": changed})
    return {"version": version, "fields": merged, "change": {"action": reason, "fields": changed}}


def history(channel_id: str, limit: int = 30) -> list[dict]:
    try:
        rows = db.read("SELECT version, change, created_at, created_by FROM "
                       "channel_persona_versions WHERE channel_id = %s ORDER BY version DESC "
                       "LIMIT %s", (channel_id, limit))
    except Exception:  # noqa: BLE001
        return []
    return [{"version": int(r[0]), "change": _as_dict(r[1]),
             "at": r[2].isoformat() if hasattr(r[2], "isoformat") else r[2],
             "by": "creator" if r[3] else "system"} for r in rows]


# --- creator decisions --------------------------------------------------------------

def _coerce(key: str, value):
    if FIELD_KIND[key] == "list":
        items = value if isinstance(value, list) else re.split(r"[;\n]", str(value or ""))
        items = [_clean(i, 160) for i in items if _clean(i, 160)]
        if not items:
            raise HTTPException(422, "an edited list needs at least one item")
        return items[:10]
    text = _clean(value, 400)
    if not text:
        raise HTTPException(422, "an edited value cannot be empty")
    return text


def act(user_id: str, channel_id: str, key: str, action: str, value=None) -> dict:
    """approve | edit | reject | restore one field; each is a new version."""
    if key not in FIELD_KEYS or key in META_FIELDS:
        raise HTTPException(422, f"unknown or read-only persona field {key!r}")
    if action not in ("approve", "edit", "reject", "restore", "accept_suggestion"):
        raise HTTPException(422, "action must be approve, edit, reject, restore or "
                                 "accept_suggestion")
    cur_p = current(channel_id) or rebuild(channel_id, user_id, "initial")
    fields = dict(cur_p["fields"])
    before = fields.get(key)
    if before is None and action != "edit":
        raise HTTPException(404, "this field has no value yet; edit it to set one")
    now = _now().isoformat()
    if action == "approve":
        if before["status"] == "rejected":
            raise HTTPException(409, "restore the field before approving it")
        after = {**before, "status": "approved" if before["status"] != "confirmed" else "confirmed",
                 "decided_at": now}
        after.pop("suggestion", None)
    elif action == "accept_suggestion":
        sug = (before or {}).get("suggestion")
        if not sug:
            raise HTTPException(409, "there is no newer suggestion for this field")
        after = {**before, "value": sug["value"], "status": "approved", "decided_at": now,
                 "evidence": sug.get("evidence") or before.get("evidence")}
        after.pop("suggestion", None)
    elif action == "edit":
        after = {**(before or {}), "value": _coerce(key, value), "status": "edited",
                 "source": "creator", "decided_at": now, "confidence": None,
                 "previous_value": (before or {}).get("value")}
        after.setdefault("evidence", [])
        after.pop("suggestion", None)
    elif action == "reject":
        after = {**before, "status": "rejected", "decided_at": now}
        after.pop("suggestion", None)
    else:  # restore a rejected field to an inferred hint
        if before["status"] != "rejected":
            raise HTTPException(409, "only a rejected field can be restored")
        after = {**before, "status": "inferred", "decided_at": now,
                 "rejected_values": [r for r in before.get("rejected_values") or []
                                     if not _same(r, before["value"])]}
    fields[key] = after
    version = _write_version(channel_id, user_id, fields,
                             {"action": action, "fields": [key],
                              "before": (before or {}).get("value"), "after": after.get("value"),
                              "before_status": (before or {}).get("status"),
                              "after_status": after["status"]})
    return persona_view(user_id, channel_id, version_hint=version)


def revert(user_id: str, channel_id: str, version: int) -> dict:
    rows = db.read("SELECT fields FROM channel_persona_versions WHERE channel_id = %s AND "
                   "version = %s", (channel_id, int(version)))
    if not rows:
        raise HTTPException(404, "persona version not found")
    _write_version(channel_id, user_id, _as_dict(rows[0][0]),
                   {"action": "revert", "to": int(version), "fields": []})
    return persona_view(user_id, channel_id)


# --- 1. the interview -----------------------------------------------------------------

def _variant(channel_id: str, qid: str, round_no: int, n: int) -> int:
    return int(hashlib.sha256(f"{channel_id}:{qid}:{round_no}".encode()).hexdigest(), 16) % n


def _known_software(inputs: dict) -> list[str]:
    text = " ".join(_vals(merged_answers(inputs), "interests") + _vals(merged_answers(inputs),
                                                                       "screen_subjects"))
    text += " " + str((inputs.get("channel") or {}).get("description") or "")
    found = []
    for name in SOFTWARE:
        head = name.split(" or ")[0].split()[0].lower()
        if head in ("chatgpt",):
            if re.search(r"\b(chatgpt|ai tools?|llm)\b", text, re.I):
                found.append(name)
        elif re.search(rf"\b{re.escape(head)}\b", text, re.I) and head not in ("final", "vs"):
            found.append(name)
    return found


def question_bank(inputs: dict, fields: dict, channel_id: str, round_no: int) -> list[dict]:
    """Every persona question that applies, in priority order, with ``known``
    explaining why one is skipped. Pure."""
    a = merged_answers(inputs)
    pa = inputs.get("persona_answers") or {}
    channel = inputs.get("channel") or {}
    interests = _vals(a, "interests")
    focus = ", ".join(interests[:2]) or "your subjects"
    tone = set(_vals(a, "tone"))
    recording = set(_vals(a, "recording"))
    humorous = "humorous" in tone or bool(_HUMOR_WORDS.search(str(channel.get("description") or "")))
    out: list[dict] = []

    def decided(key):
        f = fields.get(key) or {}
        return f.get("status") in ("confirmed", "approved", "edited")

    def overridden(key):
        # The creator approved or edited the whole field: its facets are settled.
        return (fields.get(key) or {}).get("status") in ("approved", "edited")

    def q(qid, field, variants, options, *, multi=True, why=None, known=None, hint=None,
          custom=True):
        prompt = variants[_variant(channel_id, qid, round_no, len(variants))]
        out.append({"id": qid, "field": field, "prompt": prompt, "hint": hint, "multi": multi,
                    "options": options, "allow_custom": custom, "required": False,
                    "group": "persona", "why": why, "source": "persona_bank",
                    "known": known})

    # Quick start: only what the questionnaire has not already answered.
    if not interests:
        from .channel_profile import interest_seeds

        known_niches = [x for x in dict.fromkeys([channel.get("niche")]
                                                 + list(channel.get("niches") or [])) if x]
        seeds = interest_seeds({"interest_labels": [], "niches": channel.get("niches") or [],
                                "niche": channel.get("niche"),
                                "description": channel.get("description")})
        q("interests", "interests", ["What do you want to make videos about?",
                                     "Which subjects should this channel cover?"],
          [_o(n, n) for n in known_niches]
          + [_o(s["id"], s["label"]) for s in seeds if s["id"] not in known_niches],
          hint="Pick or type up to five.",
          why=("your channel's saved niches are " + ", ".join(known_niches)
               + ": confirm or change them") if known_niches
          else "the first thing every idea depends on")
    if not tone:
        q("tone", "personality", ["How should your videos feel?",
                                  "Pick the vibe of your channel."],
          [_o(i, l) for i, l in QUICK_TONES])
    if not recording:
        q("recording", "production_capabilities",
          ["What can you actually record?", "How will you film your videos?"],
          [_o(i, l) for i, l in QUICK_RECORDING])

    if not _vals(pa, "p_laugh") and not decided("humor_style"):
        if humorous:
            q("p_laugh", "humor_style",
              ["What kind of funny is yours?", "What makes you laugh out loud?",
               "Which humour feels most like you?"],
              [_o(i, l) for i, l in LAUGH if i != "serious"],
              why="you want your videos to be funny" if "humorous" in tone
              else "your channel description mentions humour")
        else:
            q("p_laugh", "humor_style",
              ["Is there room for humour in your videos? What makes you laugh?",
               "What makes you laugh, if anything belongs in your videos?"],
              [_o(i, l) for i, l in LAUGH])
    if not _vals(pa, "p_explain") and not decided("explains_best") and interests:
        opts = [_o(f"How {i} actually works", f"How {i} actually works") for i in interests[:2]]
        opts += [_o(f"Shortcuts most people miss in {interests[0]}",
                    f"Shortcuts most people miss in {interests[0]}"),
                 _o(f"Why {interests[0]} goes wrong", f"Why {interests[0]} goes wrong"),
                 _o("Comparing ways to do the same thing", "Comparing ways to do the same thing")]
        q("p_explain", "explains_best",
          [f"What do you enjoy explaining most about {focus}?",
           f"When you talk about {focus}, what could you explain for hours?"],
          opts, why=f"built from your subjects ({focus})")
    known_sw = _known_software(inputs)
    if not _vals(pa, "p_software") and not overridden("production_capabilities"):
        q("p_software", "production_capabilities",
          ["Which software do you already use?", "What is on your computer for making videos?"],
          [_o(s, s) for s in SOFTWARE if s not in known_sw],
          why="so ideas only need tools you have",
          known=(f"already known from your subjects: {', '.join(known_sw)}"
                 if known_sw else None))
    if not _vals(pa, "p_gear") and not overridden("production_capabilities"):
        gear = [g for g in GEAR if not ("camera" in g.lower() and recording
                                        and "camera" not in recording)]
        q("p_gear", "production_capabilities",
          ["What recording gear do you have?", "Which of these do you own?"],
          [_o(g, g) for g in gear],
          why=("camera gear is left out because you do not record on camera"
               if recording and "camera" not in recording else "what ideas can assume"))
    if not _vals(pa, "p_difficulty") and not decided("production_difficulty"):
        time_known = _vals(a, "time")
        q("p_difficulty", "production_difficulty",
          ["How hard should a typical video be to make?",
           "How much production effort do you enjoy per video?"],
          [_o(i, l) for i, l in DIFFICULTY], multi=False,
          why="you told us your weekly time; this is about effort per video" if time_known
          else None)
    if not _vals(pa, "p_story") and not overridden("storytelling"):
        q("p_story", "storytelling",
          ["How do you like to tell a story?", "Which shape do your best videos take?"],
          [_o(i, l) for i, l in STORY])
    if not _vals(pa, "p_signature") and not overridden("signature_formats") and interests:
        from .playbook import MECHANISMS

        proposed = list((fields.get("signature_formats") or {}).get("value") or [])
        names = proposed + [m["name"] for m in MECHANISMS if m["name"] not in proposed]
        q("p_signature", "signature_formats",
          ["Which of these could you make again and again?",
           "Pick the formats you would enjoy making every week."],
          [_o(n, n) for n in names[:6]],
          why="the first options fit what you told us so far" if proposed else None)
    if not _vals(pa, "p_feel") and not overridden("storytelling"):
        q("p_feel", "storytelling",
          ["How should a viewer feel when the video ends?",
           "What should someone say right after watching?"],
          [_o(i, l) for i, l in FEEL])
    if not _vals(pa, "p_narration") and not decided("narration_style") and \
            (not recording or recording & {"voice", "camera"}):
        q("p_narration", "narration_style",
          ["How do you sound on the mic?", "What is your speaking style?"],
          [_o(i, l) for i, l in NARRATION], multi=False)
    if not _vals(pa, "p_dislike") and not overridden("dislikes"):
        dom, _ = domain_of(interests)
        opts = list(DISLIKE_TECH if dom == "technology" else ()) + list(DISLIKE_GENERIC)
        already = {x.lower() for x in _vals(a, "avoid")}
        q("p_dislike", "dislikes",
          ["Any topics you are sick of seeing?", "What should your channel never become?"],
          [_o(x, x) for x in opts if x.lower() not in already],
          why="you already excluded: " + ", ".join(_vals(a, "avoid")) if already else None)
    if not _vals(pa, "p_ambition") and not overridden("growth_objectives"):
        goals = set(_vals(a, "goals"))
        opts = []
        if "income" in goals:
            opts += ["Pay for my gear and tools", "A real part-time income"]
        if "teach" in goals or "authority" in goals:
            opts += [f"The place people go for {interests[0] if interests else 'my subject'}"]
        opts += ["Make videos I am proud of every week", "Reach 1,000 subscribers",
                 "Build a community that makes things with me"]
        q("p_ambition", "growth_objectives",
          ["Where do you want the channel to be in a year?",
           "What would make this channel a success for you?"],
          [_o(x, x) for x in dict.fromkeys(opts)],
          why="more specific than the goals you picked" if goals else None)
    for mq in (inputs.get("model") or {}).get("questions") or []:
        if not _vals(pa, mq["id"]):
            out.insert(0, {**mq, "group": "persona", "source": "model_inference",
                           "why": "suggested by your local model from what it knows so far",
                           "known": None, "required": False, "allow_custom": True,
                           "hint": None})
    return out


QUICK = ("interests", "tone", "recording")


def next_questions(inputs: dict, fields: dict, state: dict, channel_id: str) -> list[dict]:
    asked = state.get("asked") or []
    skipped = {a["id"] for a in asked if isinstance(a, dict) and a.get("skipped")}
    bank = [q for q in question_bank(inputs, fields, channel_id, len(asked))
            if q["id"] not in skipped]
    quick = [q for q in bank if q["id"] in QUICK]
    return (quick or bank)[:QUESTIONS_PER_ROUND]


def interview_view(channel_id: str, inputs: dict, fields: dict, state: dict) -> dict:
    qs = next_questions(inputs, fields, state, channel_id)
    bank = question_bank(inputs, fields, channel_id, len(state.get("asked") or []))
    from .channel_profile import answer_labels

    known = []
    a = merged_answers(inputs)
    shown = answer_labels(a)
    for qid, label in (("interests", "Subjects"), ("tone", "Vibe"), ("recording", "Recording"),
                       ("languages", "Language"), ("length", "Video length"),
                       ("audience", "Audience")):
        if _vals(a, qid):
            known.append({"what": label, "from": "your answers",
                          "value": ", ".join(shown.get(qid) or _vals(a, qid))[:120]})
    ch = inputs.get("channel") or {}
    if ch.get("language") and not _vals(a, "languages"):
        known.append({"what": "Language", "from": "public channel metadata",
                      "value": ch["language"]})
    if inputs.get("videos"):
        known.append({"what": "Published videos", "from": "channel audit",
                      "value": f"{len(inputs['videos'])} stored titles"})
    return {"questions": qs, "remaining": len(bank), "asked": len(state.get("asked") or []),
            "quick_start_done": not any(q["id"] in QUICK for q in qs),
            "known": known, "inference": public_inference(state.get("inference") or {})}


def _store_state(channel_id: str, user_id: str | None, answers: dict, asked: list,
                 inference: dict | None = None) -> None:
    with db.session() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "INSERT INTO channel_persona_state (channel_id, answers, asked, inference, "
                "updated_by) VALUES (%s, %s, %s, %s, %s) ON CONFLICT (channel_id) DO UPDATE SET "
                "answers = EXCLUDED.answers, asked = EXCLUDED.asked, "
                "inference = CASE WHEN %s THEN EXCLUDED.inference "
                "ELSE channel_persona_state.inference END, "
                "updated_by = EXCLUDED.updated_by, updated_at = now()",
                (channel_id, json.dumps(answers), json.dumps(asked),
                 json.dumps(inference or {}), user_id, inference is not None))


def answer(user_id: str, channel_id: str, payload: dict) -> dict:
    """Body: {"answers": {qid: [values]}, "skip": [qid]}. Quick-start answers
    (interests, tone, recording) are written to the questionnaire too, so the
    strategy and research see them; everything else lives in the persona state."""
    from . import channel_profile

    payload = payload if isinstance(payload, dict) else {}
    state = load_state(channel_id)
    if not state.get("migrated", True):
        raise HTTPException(503, "the persona migration (0088) is not applied yet")
    inputs = gather_inputs(channel_id, state)
    prev = current(channel_id)
    bank = {q["id"]: q for q in question_bank(inputs, (prev or {}).get("fields") or {},
                                               channel_id, len(state["asked"]))}
    incoming = payload.get("answers") or {}
    if not isinstance(incoming, dict):
        raise HTTPException(422, "answers must be an object of question id -> values")
    answers = dict(state["answers"])
    asked = list(state["asked"])
    quick_updates = {}
    for qid, value in incoming.items():
        qid = str(qid)
        if qid not in bank and qid not in answers:
            raise HTTPException(422, f"unknown or already settled question {qid!r}")
        vals = _vals({qid: value}, qid)
        if qid in QUICK:
            quick_updates[qid] = vals
        if vals:
            answers[qid] = vals
        else:
            answers.pop(qid, None)
        asked.append({"id": qid, "at": _now().isoformat(),
                      "prompt": (bank.get(qid) or {}).get("prompt")})
    for qid in payload.get("skip") or []:
        if str(qid) in bank:
            asked.append({"id": str(qid), "at": _now().isoformat(), "skipped": True})
    _store_state(channel_id, user_id, answers, asked[-200:])
    if quick_updates:
        try:
            channel_profile.save_answers(user_id, channel_id, {"answers": quick_updates})
        except HTTPException:
            pass  # the persona state already holds them
    rebuild(channel_id, user_id, "interview")
    return persona_view(user_id, channel_id)


# --- the one optional model call ----------------------------------------------------------

INFERENCE_SYSTEM = (
    "You help a YouTube creator describe their own creative persona. From the facts "
    "given, propose a short creative identity, personality traits, a humour style, "
    "storytelling preferences and audience segments. Every item must cite the fact "
    "keys it rests on in based_on. Never invent analytics, audience demographics, "
    "views or anything not in the facts. Ask at most two short multiple-choice "
    "questions about things the facts do not answer. Reply with one JSON object only."
)
_CITED_TEXT = {"type": "object", "required": ["text", "based_on"],
               "properties": {"text": {"type": "string", "maxLength": 160},
                              "based_on": {"type": "array", "items": {"type": "string"}}}}
INFERENCE_SCHEMA = {
    "type": "object", "required": ["identity", "personality"],
    "properties": {
        "identity": _CITED_TEXT,
        "personality": {"type": "array", "maxItems": 6, "items": {
            "type": "object", "required": ["trait", "based_on"],
            "properties": {"trait": {"type": "string", "maxLength": 40},
                           "based_on": {"type": "array", "items": {"type": "string"}}}}},
        "humor_style": _CITED_TEXT,
        "storytelling": {"type": "array", "maxItems": 3, "items": _CITED_TEXT},
        "audience_segments": {"type": "array", "maxItems": 3, "items": _CITED_TEXT},
        "questions": {"type": "array", "maxItems": 2, "items": {
            "type": "object", "required": ["prompt", "options"],
            "properties": {"prompt": {"type": "string", "maxLength": 160},
                           "field": {"type": "string"},
                           "options": {"type": "array", "minItems": 2, "maxItems": 5,
                                       "items": {"type": "string", "maxLength": 60}}}}},
    },
}


def inference_facts(inputs: dict) -> dict[str, str]:
    """Citable fact keys -> text. Compact: the prompt stays under ~1.5 KB."""
    from .channel_profile import answer_labels

    a = merged_answers(inputs)
    facts: dict[str, str] = {}
    for qid, vals in answer_labels(a).items():
        facts[f"A:{qid}"] = "; ".join(vals)[:140]
    labels = {"p_laugh": LAUGH, "p_story": STORY, "p_feel": FEEL, "p_difficulty": DIFFICULTY,
              "p_narration": NARRATION}
    for qid, vals in (inputs.get("persona_answers") or {}).items():
        if qid.startswith("p_") or qid.startswith("model_"):
            table = labels.get(qid)
            vals = _vals({qid: vals}, qid)
            facts[f"P:{qid}"] = "; ".join(_labels(table, vals) if table else vals)[:140]
    desc = _clean((inputs.get("channel") or {}).get("description"), 300)
    if desc:
        facts["C:description"] = desc
    for i, v in enumerate((inputs.get("videos") or [])[:10], 1):
        facts[f"V{i}"] = _clean(v.get("title"), 100)
    return facts


def inference_prompt(facts: dict[str, str]) -> str:
    lines = ["Facts (cite keys in based_on):"] + [f"{k}: {v}" for k, v in facts.items()]
    lines.append('JSON shape: {"identity":{"text":"Making ... ","based_on":["A:interests"]},'
                 '"personality":[{"trait":"curious","based_on":["A:content"]}],'
                 '"humor_style":{"text":"...","based_on":[]},"storytelling":[{"text":"...",'
                 '"based_on":[]}],"audience_segments":[{"text":"...","based_on":[]}],'
                 '"questions":[{"prompt":"...?","field":"humor_style","options":["...","..."]}]}')
    return "\n".join(lines)


def _cite(refs, facts: dict) -> list[dict]:
    out = []
    for r in refs or []:
        r = str(r).strip()
        if r in facts:
            kind = {"A": "answer", "P": "persona_answer", "C": "channel"}.get(r[0], "video")
            out.append(ev(kind, f"{r}: {facts[r]}", r))
    return out[:4]


def shape_inference(raw, facts: dict) -> dict:
    """Keep only cited, safe items. An item citing nothing real is dropped."""
    from .channel_context import _unsafe

    raw = raw if isinstance(raw, dict) else {}
    out: dict = {}

    def text_item(item):
        if not isinstance(item, dict):
            return None
        text = _clean(item.get("text"), 160)
        cites = _cite(item.get("based_on"), facts)
        if len(text) < 4 or not cites or _unsafe(text):
            return None
        return {"text": text, "evidence": cites}

    ident = text_item(raw.get("identity"))
    if ident:
        out["identity"] = ident
    hum = text_item(raw.get("humor_style"))
    if hum:
        out["humor_style"] = hum
    traits = []
    for item in raw.get("personality") or []:
        if isinstance(item, dict):
            trait = _clean(item.get("trait"), 40).lower()
            cites = _cite(item.get("based_on"), facts)
            if 3 <= len(trait) and cites and not _unsafe(trait) and \
                    trait not in (t["trait"] for t in traits):
                traits.append({"trait": trait, "evidence": cites})
    if traits:
        out["personality"] = traits[:6]
    for key in ("storytelling", "audience_segments"):
        items = [x for x in (text_item(i) for i in raw.get(key) or []) if x]
        if items:
            out[key] = items[:3]
    qs = []
    for i, item in enumerate(raw.get("questions") or []):
        if not isinstance(item, dict):
            continue
        prompt = _clean(item.get("prompt"), 160)
        options = [_clean(o, 60) for o in item.get("options") or [] if _clean(o, 60)]
        field = str(item.get("field") or "")
        if len(prompt) < 8 or len(options) < 2 or _unsafe(prompt):
            continue
        qs.append({"id": f"model_{i + 1}", "prompt": prompt,
                   "field": field if field in FIELD_KEYS else None, "multi": True,
                   "options": [_o(o, o) for o in options[:5]]})
    if qs:
        out["questions"] = qs[:2]
    return out


def public_inference(f: dict) -> dict:
    return {k: f.get(k) for k in ("state", "detail", "job_id", "asked_at", "model", "kept")
            if f.get(k) is not None} or {"state": "not_requested"}


def _poll_inference(channel_id: str, f: dict) -> tuple[dict, bool]:
    """(state, finished_now)."""
    if f.get("state") not in ("queued", "running") or not f.get("job_id"):
        return f, False
    rows = db.read("SELECT state, result, error FROM jobs WHERE id = %s", (f["job_id"],))
    expired = float(f.get("deadline_epoch") or 0) < time.time()
    if not rows or rows[0][0] == "failed" or (expired and rows[0][0] != "done"):
        f = {**f, "state": "failed",
             "detail": "the model did not answer in time; the persona works without it"
             if expired else ((rows[0][2] if rows else None) or "the model call failed")[:200]}
    elif rows[0][0] == "done":
        result = _as_dict(rows[0][1])
        try:
            from .remote_inference import _parse_output

            output = result.get("output")
            parsed = output if isinstance(output, dict) else _parse_output(str(output or ""))
        except Exception:  # noqa: BLE001 - an unusable answer is a failure
            parsed = {}
        shaped = shape_inference(parsed, f.get("facts") or {})
        kept = sum(len(v) if isinstance(v, list) else 1 for v in shaped.values())
        f = {**f, "state": "done" if shaped else "failed", "result": shaped,
             "model": result.get("model"), "kept": kept,
             "detail": None if shaped else "the model's answer cited no real facts; nothing kept"}
    else:
        return {**f, "state": rows[0][0]}, False
    with db.session() as conn:
        with conn.cursor() as cur:
            cur.execute("UPDATE channel_persona_state SET inference = %s, updated_at = now() "
                        "WHERE channel_id = %s", (json.dumps(f), channel_id))
    return f, True


def request_inference(user: dict, channel_id: str) -> dict:
    """Queue the one model call on the creator's paired device. Never blocks."""
    from . import execution, onboarding, remote_inference
    from .config import settings

    state = load_state(channel_id)
    if not state.get("migrated", True):
        raise HTTPException(503, "the persona migration (0088) is not applied yet")
    inputs = gather_inputs(channel_id, state)
    facts = inference_facts(inputs)
    if not any(k.startswith("A:interests") for k in facts):
        raise HTTPException(422, "answer what the channel is about first")
    f = dict(state.get("inference") or {})
    fp = hashlib.sha256(json.dumps(facts, sort_keys=True).encode()).hexdigest()[:16]
    if f.get("fingerprint") == fp and f.get("state") in ("queued", "running", "done"):
        return persona_view(user["id"], channel_id)
    today = _now().date().isoformat()
    calls = int(f.get("calls") or 0) if f.get("day") == today else 0
    if calls >= MAX_INFERENCE_CALLS_PER_DAY:
        f = {**f, "state": "limited", "detail": "persona suggestions are used up for today"}
    elif not execution.is_remote():
        f = {"state": "not_configured", "detail": "no local model is configured"}
    else:
        device = onboarding.device_state(user["id"])
        if device != "ready":
            f = {"state": device, "detail": {"no_device": "no computer is paired to run the model",
                                             "device_offline": "your paired computer is offline"}
                 .get(device, "the local model could not be reached")}
        else:
            prompt = inference_prompt(facts)
            model = remote_inference.worker_model(INFERENCE_KIND) or None
            body = {"system": INFERENCE_SYSTEM, "prompt": prompt, "schema": INFERENCE_SCHEMA,
                    "kind": INFERENCE_KIND, "model": model,
                    "deployment_id": settings.resolved_deployment_id,
                    "order_epoch": round(time.time(), 3),
                    "deadline_epoch": round(time.time() + INFERENCE_DEADLINE_SECONDS, 3)}
            key = remote_inference._key(user["id"], INFERENCE_KIND, model or "", INFERENCE_SYSTEM,
                                        prompt, INFERENCE_SCHEMA)
            with db.session() as conn:
                with conn.cursor() as cur:
                    job_id = remote_inference._enqueue(cur, user["id"], "TEXT_INFERENCE", key, body)
            f = {"state": "queued", "job_id": job_id, "fingerprint": fp, "day": today,
                 "calls": calls + 1, "asked_at": _now().isoformat(),
                 "deadline_epoch": body["deadline_epoch"], "facts": facts,
                 "prompt_bytes": len(prompt.encode())}
    _store_state(channel_id, user["id"], state["answers"], state["asked"], f)
    return persona_view(user["id"], channel_id)


# --- views ------------------------------------------------------------------------------

def binding(field: dict | None) -> bool:
    return bool(field) and field.get("status") in BINDING


def persona_view(user_id: str | None, channel_id: str, version_hint: int | None = None) -> dict:
    """The persona for the review screen. Settles a finished model call and
    stores a first version when there is none."""
    state = load_state(channel_id)
    if not state.get("migrated", True):
        return {"migrated": False, "fields": [], "version": None, "groups": [],
                "interview": {"questions": [], "known": [], "inference": {"state": "unavailable"}},
                "history": []}
    inf = state.get("inference") or {}
    if inf.get("state") in ("queued", "running"):
        inf, finished = _poll_inference(channel_id, inf)
        state["inference"] = inf
        if finished and inf.get("state") == "done":
            rebuild(channel_id, None, "model_inference", state)
    cur_p = current(channel_id)
    if cur_p is None:
        cur_p = rebuild(channel_id, user_id, "initial", state)
    inputs = gather_inputs(channel_id, state)
    fields = cur_p["fields"]
    items = []
    for key, group, label, kind in FIELDS:
        f = fields.get(key)
        items.append({"key": key, "group": group, "label": label, "kind": kind,
                      "present": bool(f), "binding": binding(f) and key not in META_FIELDS,
                      "read_only": key in META_FIELDS, **(f or {"status": "unknown",
                                                              "value": None, "evidence": []})})
    groups = list(dict.fromkeys(g for _, g, _, _ in FIELDS))
    counts = {s: sum(1 for f in fields.values() if f.get("status") == s) for s in STATUSES}
    brief = creative_brief(channel_id, persona=cur_p)
    return {"migrated": True, "version": cur_p["version"], "fields": items, "groups": groups,
            "counts": counts, "interview": interview_view(channel_id, inputs, fields, state),
            "history": history(channel_id, 15),
            "brief_bytes": len(json.dumps(brief, ensure_ascii=False).encode())}


# --- the brief (contract #1) -----------------------------------------------------------

def _val(fields: dict, key: str):
    f = fields.get(key)
    if not f or f.get("status") == "rejected":
        return None
    return f.get("value")


def creative_brief(channel_id: str, persona: dict | None = None) -> dict:
    """{identity, positioning, audience_segments[], personality[], humor_style,
    storytelling[], formats[], production_capabilities[], interests[], dislikes[],
    boundaries[], preferred_duration, language, narration_style,
    growth_objectives[], provenance, binding[], version} in <= 2 KB of JSON.
    Rejected fields are left out; inferred ones are hints (not in ``binding``)."""
    if persona is None:
        persona = current(channel_id)
        if persona is None:
            try:
                fields = derive(gather_inputs(channel_id))
            except Exception:  # noqa: BLE001 - before 0082/0088: nothing known
                fields = {}
            persona = {"version": 0, "fields": fields}
    fields = persona.get("fields") or {}

    def lst(key, n=4, width=70):
        v = _val(fields, key)
        if v is None:
            return []
        v = v if isinstance(v, list) else [v]
        return [_clean(x, width) for x in v][:n]

    def txt(key, width=140):
        v = _val(fields, key)
        if v is None:
            return None
        return _clean("; ".join(v) if isinstance(v, list) else v, width)

    formats = []
    try:
        from . import playbook

        pb = playbook.latest_channel_playbook(channel_id)
        if pb is None:
            from . import competitor_intel

            pb = playbook.channel_playbook(fields, competitor_intel.summary_for_playbook(
                competitor_intel.list_profiles(channel_id)), persona.get("version"))
        for f in (pb.get("signature_formats") or [])[:3]:
            formats.append({"name": _clean(f.get("name"), 40),
                            "mechanism": _words(f.get("mechanism"), 100),
                            "example_shape": _words(f.get("example_shape"), 110)})
    except Exception:  # noqa: BLE001 - no playbook yet: formats stay empty
        formats = []
    production = lst("production_capabilities", 5, 50)
    if txt("production_difficulty"):
        production.append("Effort: " + txt("production_difficulty", 50))
    boundaries = lst("boundaries", 4, 60)
    brief = {
        "identity": txt("identity"),
        "positioning": txt("positioning", 160),
        "audience_segments": lst("audience_segments", 3, 70),
        "personality": lst("personality", 8, 30),
        "humor_style": txt("humor_style", 100),
        "storytelling": lst("storytelling", 3, 60),
        "formats": formats,
        "production_capabilities": production,
        "interests": (lst("interests", 6, 40) + lst("explains_best", 2, 60))[:7],
        "dislikes": lst("dislikes", 5, 40),
        "boundaries": boundaries,
        "preferred_duration": txt("preferred_duration", 60),
        "language": txt("language", 40),
        "narration_style": txt("narration_style", 80),
        "growth_objectives": lst("growth_objectives", 3, 60),
    }
    source = {"identity": "identity", "positioning": "positioning",
              "audience_segments": "audience_segments", "personality": "personality",
              "humor_style": "humor_style", "storytelling": "storytelling",
              "production_capabilities": "production_capabilities", "interests": "interests",
              "dislikes": "dislikes", "boundaries": "boundaries",
              "preferred_duration": "preferred_duration", "language": "language",
              "narration_style": "narration_style", "growth_objectives": "growth_objectives",
              "formats": "signature_formats"}
    provenance, bound = {}, []
    for out_key, field_key in source.items():
        f = fields.get(field_key)
        if out_key == "formats":
            if formats:
                provenance["formats"] = f.get("status") if f and f.get("status") != "rejected" \
                    else "inferred"
                if f and binding(f):
                    bound.append("formats")
            continue
        if f and f.get("status") != "rejected" and brief.get(out_key) not in (None, [], ""):
            provenance[out_key] = f["status"]
            if binding(f):
                bound.append(out_key)
    brief["provenance"] = provenance
    brief["binding"] = bound
    brief["version"] = persona.get("version")
    return _fit(brief)


def binding_fields(brief: dict) -> list[str]:
    """The brief keys that are the creator's word. ``brief["binding"]`` when
    present; the 2 KB limit may drop that list, and provenance says the same."""
    if isinstance(brief.get("binding"), list):
        return list(brief["binding"])
    return [k for k, v in (brief.get("provenance") or {}).items() if v in BINDING]


def _words(text, limit: int) -> str:
    """Shorten at a word boundary, marking the cut."""
    text = _clean(text, 1000)
    if len(text) <= limit:
        return text
    cut = text[: limit - 1].rsplit(" ", 1)[0].rstrip(" ,;-")
    return cut + "…"


def _fit(brief: dict, limit: int = BRIEF_MAX_BYTES) -> dict:
    """Trim in stages until the JSON fits: hints and long tails first, the
    signature formats (what ideation most needs) last."""
    def size():
        return len(json.dumps(brief, ensure_ascii=False).encode())

    # (list, keep at least) in the order lists give up items.
    stages = (("interests", 5), ("personality", 6), ("production_capabilities", 4),
              ("dislikes", 3), ("boundaries", 3), ("growth_objectives", 2),
              ("storytelling", 2), ("audience_segments", 2), ("interests", 3),
              ("personality", 4), ("production_capabilities", 3), ("formats", 2), ("binding", None),
              ("dislikes", 1), ("boundaries", 1), ("growth_objectives", 1),
              ("storytelling", 1), ("audience_segments", 1), ("formats", 1))
    for key, keep in stages:
        if keep is None:
            # ``binding`` repeats what provenance says (confirmed/approved/edited);
            # it goes before a signature format does.
            if size() > limit:
                brief.pop(key, None)
            continue
        while size() > limit and len(brief.get(key) or []) > keep:
            brief[key] = brief[key][:-1]
        if size() <= limit:
            return brief
    guard = 0
    while size() > limit and guard < 40:
        guard += 1
        for k in ("positioning", "identity", "narration_style", "humor_style"):
            if brief.get(k) and len(brief[k]) > 60:
                brief[k] = brief[k][: max(60, len(brief[k]) - 40)]
                break
        else:
            break
    return brief
