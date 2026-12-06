"""Scene-based scripts (round 4 contract #5): the deterministic half.

A script is a list of scenes. Each scene separates what the creator SAYS
(short spoken lines) from how it is produced (show, action, camera, b-roll,
edit, sound, humor, transition). ``narrative`` beats are still written for
every scene (one beat per scene, narration = the spoken lines joined) because
older code in production reads them.

Nothing here calls a model. The model writes the plan and the lines
(``scripts.generate_full_script``); this module turns its reply into scenes
a creator can record, removes what would be dishonest (an invented result,
reaction, interview or personal experience) and records every removal where
the creator sees it, and measures quality deterministically:

    line length, paragraph length, scene completeness, AI-essay phrases,
    spoken-language naturalness, opening variety against the channel's
    recent scripts, promise/payoff match against the selected packaging,
    honesty placeholders, total duration.
"""
from __future__ import annotations

import re

SCENES_VERSION = "clipdesk-scenes-1"
QUALITY_VERSION = "clipdesk-script-quality-1"

# The progression a video is adapted from. The plan picks the stages this
# video needs (a short demo may skip the twist); the first scene always
# opens on curiosity and the last always pays off.
STAGES = ("hook", "setup", "first_discovery", "escalation", "surprise",
          "twist", "payoff")
STAGE_LABELS = {
    "hook": "Hook",
    "setup": "Setup",
    "first_discovery": "First discovery",
    "escalation": "Escalation",
    "surprise": "Humor / surprise",
    "twist": "Twist",
    "payoff": "Payoff",
}
_STAGE_ALIASES = {
    "curiosity": "hook", "cold_open": "hook", "opening": "hook", "intro": "hook",
    "immediate_curiosity": "hook", "set_up": "setup", "context": "setup",
    "problem": "setup", "discovery": "first_discovery", "first_test": "first_discovery",
    "build": "escalation", "escalate": "escalation", "raise_stakes": "escalation",
    "humor": "surprise", "humour": "surprise", "humor_surprise": "surprise",
    "reveal": "twist", "turn": "twist", "result": "payoff", "ending": "payoff",
    "conclusion": "payoff", "outro": "payoff", "satisfying_payoff": "payoff",
}

TARGET_SECONDS = 300          # the 5-minute standard long-form script
SCENE_MIN_SECONDS = 15
SCENE_MAX_SECONDS = 90
WORDS_PER_SECOND = 2.5        # conversational delivery
LINE_TARGET_WORDS = 9         # what one spoken line averages when asked for "short"
MAX_LINE_WORDS = 16           # a longer line is split (or flagged when it can't be)
MAX_PARAGRAPH_WORDS = 30      # no single spoken item longer than this survives
MIN_SCENE_LINES = 3
MAX_SCENE_LINES = 14
# Seconds a result scene reserves for what the creator says after recording;
# credited toward completeness at a conservative rate, capped.
RESULT_CREDIT_WORDS_PER_SECOND = 2.0
RESULT_CREDIT_MAX_WORDS = 120

PRODUCTION_FIELDS = ("show", "action", "camera", "edit", "sound_cue",
                     "humor_cue", "transition")

# Phrases that make a script read like an AI essay or a research report. The
# list is used three ways: in the prompt (never write these), to drop a line
# that is nothing but one of them, and to flag the rest in quality checks.
BANNED_PHRASES = (
    "in this video", "in today's video", "let's dive in", "let's dive into",
    "dive deep", "deep dive", "delve", "game-changer", "game changer",
    "revolutionize", "revolutionise", "in conclusion", "to sum up",
    "furthermore", "moreover", "additionally", "it's essential to",
    "it is essential to", "it's crucial to", "it is crucial to",
    "it's important to note", "it is important to note", "seamless",
    "seamlessly", "streamline", "unlock the power", "unleash", "harness the power",
    "ever-evolving", "in the world of", "landscape", "navigate the complexities",
    "whether you're a beginner or", "whether you are a beginner or",
    "imagine a world", "stay tuned", "without further ado", "buckle up",
    "elevate your", "look no further", "at the end of the day", "a testament to",
    "plays a crucial role", "plays a vital role", "robust", "leverage",
    "cutting-edge", "state-of-the-art", "hidden power", "secret weapon",
)
_FILLER_LINE = re.compile(
    r"^\s*(?:so,?\s+)?(?:let'?s|let us)\s+(?:dive\s+(?:right\s+)?in(?:to it)?|get\s+(?:started|into it)|"
    r"begin|jump\s+(?:right\s+)?in)\s*[.!]*\s*$|"
    r"^\s*(?:stay tuned|without further ado|buckle up|let'?s go)\s*[.!,]*\s*$",
    re.I,
)
_BANNED_RE = re.compile(
    r"(?<![\w-])(?:" + "|".join(re.escape(p) for p in BANNED_PHRASES) + r")(?![\w-])",
    re.I,
)

# English contractions, applied only before another word so an emphatic
# clause end ("that's what it is.") is left alone.
_CONTRACTIONS = (
    ("do not", "don't"), ("does not", "doesn't"), ("did not", "didn't"),
    ("is not", "isn't"), ("are not", "aren't"), ("was not", "wasn't"),
    ("were not", "weren't"), ("cannot", "can't"), ("can not", "can't"),
    ("will not", "won't"), ("would not", "wouldn't"), ("should not", "shouldn't"),
    ("could not", "couldn't"), ("have not", "haven't"), ("has not", "hasn't"),
    ("it is", "it's"), ("that is", "that's"), ("there is", "there's"),
    ("here is", "here's"), ("what is", "what's"), ("you are", "you're"),
    ("we are", "we're"), ("they are", "they're"), ("i am", "I'm"),
    ("i will", "I'll"), ("you will", "you'll"), ("we will", "we'll"),
    ("it will", "it'll"), ("that will", "that'll"), ("let us", "let's"),
    ("you have got", "you've got"), ("we have got", "we've got"),
)
_CONTRACTION_RES = [
    (re.compile(r"\b" + re.escape(a) + r"(?=\s+[A-Za-z])", re.I), b)
    for a, b in _CONTRACTIONS
]
_EXPANDED = re.compile(
    r"\b(?:do|does|did|is|are|was|were|will|would|should|could|have|has) not\b|"
    r"\bcannot\b|\b(?:it|that|there|here|what) is\b(?=\s+[a-z])|"
    r"\b(?:you|we|they) are\b(?=\s+[a-z])|\bI am\b|\b(?:I|you|we) will\b",
    re.I,
)
_CONTRACTED = re.compile(r"\b\w+'(?:s|t|re|ll|ve|m|d)\b", re.I)

# First-person past acts and found results ("I tested", "we found", "my
# export broke"): only honest when the concept says the creator did it.
_PERSONAL_OUTCOME = re.compile(
    r"\b(i|we|my|our)\b.{0,40}\b(tried|tested|timed|measured|built|broke|"
    r"fixed|compared|ran|caught|proved|disproved|won|lost|saved|cut|doubled|"
    r"halved|found|discovered|spent|earned|switched|replaced|migrated|"
    r"rebuilt|shipped|launched|was shocked|was surprised|couldn't believe|"
    r"blew my mind|freaked out|laughed)\b",
    re.I,
)
# A reaction the creator has not had yet ("I was shocked", "my jaw dropped").
_INVENTED_REACTION = re.compile(
    r"\b(?:i|we)\s+(?:was|were)\s+(?:shocked|stunned|amazed|blown away|speechless|"
    r"floored|surprised)\b|\bmy jaw (?:dropped|hit the floor)\b|"
    r"\b(?:i|we) (?:couldn't|could not) believe\b|\bblew my mind\b",
    re.I,
)

_SENTENCE_SPLIT = re.compile(r"(?<=[.!?…])[\"”’)]?\s+(?=[\"“'(]?[^\s])")
_SOFT_BREAKS = (re.compile(r",\s+(?=(?:but|and|so|because|which|while|then)\b)", re.I),
                re.compile(r";\s+|\s+[—–]\s+|:\s+"),
                re.compile(r",\s+"),
                re.compile(r"\s+(?=(?:but|because|so that|which|while)\b)", re.I))


def words(text: str) -> int:
    return len(str(text or "").split())


def stage_of(purpose: str | None) -> str:
    """The canonical stage for a free-text purpose, or the text itself."""
    key = re.sub(r"[^a-z]+", "_", str(purpose or "").lower()).strip("_")
    if key in STAGES:
        return key
    if key in _STAGE_ALIASES:
        return _STAGE_ALIASES[key]
    for alias, stage in list(_STAGE_ALIASES.items()) + [(s, s) for s in STAGES]:
        if alias in key:
            return stage
    return key or "scene"


def stage_label(purpose: str | None) -> str:
    stage = stage_of(purpose)
    return STAGE_LABELS.get(stage) or str(purpose or "Scene").strip()[:40] or "Scene"


def is_english(language: str | None) -> bool:
    return str(language or "en").lower().split("-")[0] in ("en", "english", "")


def language_instruction(language: str | None) -> str:
    """How the spoken lines must be written, from the persona's language."""
    lang = str(language or "en").strip().lower()
    if lang in ("ur", "urdu", "ur-pk"):
        return ("Write every spoken line in Urdu, the way a Pakistani creator speaks "
                "on camera (everyday Urdu, English tech terms kept in English).")
    if lang in ("mixed", "ur-en", "en-ur", "urdu-english", "roman_urdu", "roman-urdu"):
        return ("Write every spoken line in the natural Urdu-English mix the creator "
                "speaks (code-switching mid-sentence is fine), in Roman script.")
    if not is_english(lang):
        return f"Write every spoken line in the creator's language ({language})."
    return "Write every spoken line in casual spoken English."


# --- turning model text into short spoken lines -----------------------------

def contract(text: str) -> str:
    """Casual English contractions ("do not" -> "don't"), case-preserving."""
    out = text
    for pattern, repl in _CONTRACTION_RES:
        def _sub(m, repl=repl):
            got = m.group(0)
            if got[:1].isupper() and repl[:1].islower():
                return repl[:1].upper() + repl[1:]
            return repl
        out = pattern.sub(_sub, out)
    return out


def _split_long(line: str) -> list[str]:
    """Split a line over MAX_LINE_WORDS at the most natural break near the middle."""
    if words(line) <= MAX_LINE_WORDS:
        return [line]
    n = words(line)
    for index, pattern in enumerate(_SOFT_BREAKS):
        cuts = list(pattern.finditer(line))
        if not cuts:
            continue
        best = min(cuts, key=lambda m: abs(words(line[:m.start()]) - n / 2))
        # A comma break keeps its comma on the first line (spoken pause).
        head = line[:best.start()].rstrip() + ("," if index in (0, 2) else "")
        tail = line[best.end():].strip()
        if tail[:1].islower() and index == 1:
            tail = tail[:1].upper() + tail[1:]
        if words(head) >= 3 and words(tail) >= 3:
            return _split_long(head) + _split_long(tail)
    return [line]


def to_lines(items, language: str | None = "en") -> list[str]:
    """Spoken lines from the model's ``say`` items (or one narration string):
    one sentence per line, long sentences split at natural breaks, English
    contractions applied."""
    if isinstance(items, str):
        items = [items]
    out: list[str] = []
    for raw in items or []:
        text = " ".join(str(raw or "").split())
        if not text:
            continue
        for sentence in _SENTENCE_SPLIT.split(text):
            sentence = sentence.strip()
            if not sentence:
                continue
            if is_english(language):
                sentence = contract(sentence)
            out.extend(s for s in _split_long(sentence) if s.strip())
    return out


def _norm(text: str) -> str:
    return re.sub(r"[^\w\s']", "", str(text or "").lower()).strip()


def honesty_reason(line: str, outcome_supported: bool, topic_name: str = "") -> tuple[str, str] | None:
    """(kind, why) when a spoken line states something the creator has not
    produced: a test result, a reaction, an interview, a personal experience."""
    if outcome_supported:
        return None
    if _INVENTED_REACTION.search(line):
        return "invented_reaction", "a reaction the creator has not had yet"
    try:
        from . import claims as claim_plan

        kind, why = claim_plan.classify_sentence(line, False, topic_name)
    except Exception:  # noqa: BLE001 - the regex below still applies
        kind, why = "", ""
    if kind == "invented_outcome":
        return "invented_outcome", why
    if kind == "fabricated_interview":
        return "fabricated_interview", why
    if kind == "creator_experience":
        return "invented_experience", ("a personal habit or experience only the "
                                       "creator can supply")
    if _PERSONAL_OUTCOME.search(line) and not re.search(
            r"\b(?:will|'ll|going to|gonna|let's|if|whether)\b", line, re.I):
        return "invented_outcome", "narrates a test or result as already done"
    return None


def result_placeholder(scene: dict) -> str:
    point = " ".join(str(scene.get("point") or scene.get("show") or "").split())[:160]
    return ("[AFTER RECORDING] Say what actually happened"
            + (f": {point}" if point else "") + ". Use your real result and real reaction.")


def polish_scene(scene: dict, *, language: str | None, outcome_supported: bool,
                 topic_name: str = "", seen: set[str] | None = None) -> tuple[dict, list[dict]]:
    """One scene's lines made recordable. Returns (scene, fixes).

    Every removal is returned as a fix ({scene, line, kind, reason, action})
    and stored on the script, so the creator sees it; nothing is dropped
    silently. A removed result line turns the scene into a
    ``depends_on_real_result`` scene with a placeholder."""
    seen = seen if seen is not None else set()
    fixes: list[dict] = []
    n = scene.get("n")
    kept: list[str] = []
    for line in to_lines(scene.get("say") or [], language):
        if _FILLER_LINE.match(line):
            fixes.append({"scene": n, "line": line, "kind": "filler",
                          "reason": "an empty AI-essay transition", "action": "removed"})
            continue
        key = _norm(line)
        if key and key in seen and words(line) > 3:
            fixes.append({"scene": n, "line": line, "kind": "repeat",
                          "reason": "repeats an earlier line", "action": "removed"})
            continue
        honesty = honesty_reason(line, outcome_supported, topic_name)
        if honesty:
            kind, why = honesty
            moved = kind == "invented_outcome"
            fixes.append({"scene": n, "line": line, "kind": kind, "reason": why,
                          "action": "moved_to_result_placeholder" if moved else "removed"})
            if moved:
                scene["depends_on_real_result"] = True
            continue
        seen.add(key)
        kept.append(line)
    scene["say"] = kept
    if scene.get("depends_on_real_result") and not str(scene.get("result_placeholder") or "").strip():
        scene["result_placeholder"] = result_placeholder(scene)
    if not scene.get("depends_on_real_result"):
        scene["depends_on_real_result"] = False
        scene["result_placeholder"] = scene.get("result_placeholder") or ""
    return scene, fixes


def _text(value, limit: int = 220) -> str:
    return " ".join(str(value or "").split())[:limit]


def normalise_plan(raw_scenes: list[dict], *, target_seconds: int = TARGET_SECONDS,
                   outcome_supported: bool = False) -> list[dict]:
    """The outline's scenes in the contract shape, durations scaled to the
    target. Stage order is kept as planned; the first scene is the hook and
    the last the payoff whatever the model called them."""
    scenes: list[dict] = []
    for i, raw in enumerate(raw_scenes or []):
        if not isinstance(raw, dict):
            continue
        broll = raw.get("broll") or []
        if isinstance(broll, str):
            broll = [b.strip() for b in re.split(r";|\n", broll) if b.strip()]
        try:
            duration = float(raw.get("duration_s") or raw.get("duration_seconds") or 0)
        except (TypeError, ValueError):
            duration = 0.0
        scenes.append({
            "n": len(scenes) + 1,
            "purpose": stage_of(raw.get("purpose") or raw.get("stage")),
            "point": _text(raw.get("point"), 260),
            "duration_s": duration,
            "say": raw.get("say") or [],
            "show": _text(raw.get("show") or raw.get("visual")),
            "action": _text(raw.get("action")),
            "camera": _text(raw.get("camera")),
            "broll": [_text(b, 120) for b in broll if _text(b)][:4],
            "edit": _text(raw.get("edit")),
            "sound_cue": _text(raw.get("sound_cue") or raw.get("sound")),
            "humor_cue": _text(raw.get("humor_cue") or raw.get("humor")),
            "transition": _text(raw.get("transition"), 160),
            "fact_ids": [str(f) for f in raw.get("fact_ids") or [] if str(f).strip()],
            "depends_on_real_result": bool(raw.get("depends_on_real_result"))
            and not outcome_supported,
            "result_placeholder": _text(raw.get("result_placeholder"), 300),
        })
    if scenes:
        scenes[0]["purpose"] = "hook"
        scenes[-1]["purpose"] = "payoff" if len(scenes) > 1 else scenes[-1]["purpose"]
    # Durations: missing ones get an equal share, then everything is scaled to
    # the target and clamped to a recordable scene length.
    known = [s["duration_s"] for s in scenes if s["duration_s"] > 0]
    if known:
        default = sum(known) / len(known)
    else:
        default = (target_seconds / len(scenes)) if scenes else 0
    for s in scenes:
        if s["duration_s"] <= 0:
            s["duration_s"] = default
    total = sum(s["duration_s"] for s in scenes) or 1
    for s in scenes:
        s["duration_s"] = int(round(min(SCENE_MAX_SECONDS, max(
            SCENE_MIN_SECONDS, s["duration_s"] * target_seconds / total))))
    return scenes


def lines_for(scene: dict) -> int:
    """Spoken lines a scene is asked for, from its duration."""
    if scene.get("depends_on_real_result"):
        # Setup and the moment before the reveal only; the creator speaks the rest.
        seconds = scene.get("duration_s", 30) * 0.5
    else:
        seconds = scene.get("duration_s", 30)
    return int(min(MAX_SCENE_LINES, max(MIN_SCENE_LINES,
                                        round(seconds * WORDS_PER_SECOND / LINE_TARGET_WORDS))))


def spoken_words(scenes: list[dict]) -> int:
    return sum(words(line) for s in scenes or [] for line in s.get("say") or [])


def result_credit(scenes: list[dict]) -> int:
    """Words credited for result scenes (what the creator says after recording)."""
    credit = sum(min(60, int(s.get("duration_s", 0) * 0.5 * RESULT_CREDIT_WORDS_PER_SECOND))
                 for s in scenes or [] if s.get("depends_on_real_result"))
    return min(RESULT_CREDIT_MAX_WORDS, credit)


def narrative_from_scenes(scenes: list[dict]) -> list[dict]:
    """The backward-compatible beats: one per scene, narration = spoken lines."""
    return [
        {"beat": f"{s.get('n')}. {stage_label(s.get('purpose'))}",
         "narration": " ".join(s.get("say") or []),
         "visual": s.get("show") or "",
         "duration_seconds": max(1, min(300, int(s.get("duration_s") or 30)))}
        for s in scenes
    ]


def structure_from_scenes(scenes: list[dict]) -> list[dict]:
    return [{"beat": f"{s.get('n')}. {stage_label(s.get('purpose'))}",
             "point": s.get("point") or "", "fact_ids": list(s.get("fact_ids") or [])}
            for s in scenes]


def public_scene(scene: dict) -> dict:
    """The contract #5 shape (internal planning keys kept: point, fact_ids)."""
    return {
        "n": scene.get("n"), "purpose": scene.get("purpose"),
        "label": stage_label(scene.get("purpose")),
        "duration_s": scene.get("duration_s"),
        "say": list(scene.get("say") or []),
        "show": scene.get("show") or "", "action": scene.get("action") or "",
        "camera": scene.get("camera") or "", "broll": list(scene.get("broll") or []),
        "edit": scene.get("edit") or "", "sound_cue": scene.get("sound_cue") or "",
        "humor_cue": scene.get("humor_cue") or "",
        "transition": scene.get("transition") or "",
        "depends_on_real_result": bool(scene.get("depends_on_real_result")),
        "result_placeholder": scene.get("result_placeholder") or "",
        "point": scene.get("point") or "",
        "fact_ids": list(scene.get("fact_ids") or []),
    }


def scenes_from_narrative(script: dict, language: str | None = "en") -> list[dict]:
    """Scenes for a script written before scenes existed (read-only view):
    each beat becomes a scene, its narration split into short lines, its
    visual the ``show``; the production fields it never had stay empty."""
    out = []
    beats = (script or {}).get("narrative") or []
    structure = (script or {}).get("structure") or []
    for i, beat in enumerate(beats):
        point = (structure[i] or {}).get("point") if i < len(structure) else ""
        out.append(public_scene({
            "n": i + 1,
            "purpose": ("hook" if i == 0 else "payoff" if i == len(beats) - 1
                        else stage_of(beat.get("beat"))),
            "duration_s": int(beat.get("duration_seconds") or 30),
            "say": to_lines(beat.get("narration") or "", language),
            "show": beat.get("visual") or "", "point": point or "",
            "fact_ids": ((structure[i] or {}).get("fact_ids") if i < len(structure) else []) or [],
        }))
    return out


def current_scenes(script: dict, language: str | None = "en") -> tuple[list[dict], bool]:
    """(scenes, derived). Stored scenes, re-synced with ``narrative`` when a
    beat was edited through the older beat editor; otherwise derived."""
    script = script or {}
    stored = script.get("scenes")
    beats = script.get("narrative") or []
    if not isinstance(stored, list) or not stored:
        return scenes_from_narrative(script, language), True
    scenes = [public_scene(s) for s in stored if isinstance(s, dict)]
    if len(scenes) == len(beats):
        for scene, beat in zip(scenes, beats):
            narration = " ".join(str(beat.get("narration") or "").split())
            if narration != " ".join(" ".join(scene["say"]).split()):
                scene["say"] = to_lines(narration, language)
                scene["edited_in_beat_editor"] = True
    return scenes, False


# --- quality checks (deterministic) -------------------------------------------

_OPENER_CLASSES = (
    ("question_have_you", re.compile(r"^(?:have you ever|did you know|ever wondered|what if)\b", re.I)),
    ("you_told", re.compile(r"^you(?:'ve| have) (?:been told|heard)\b", re.I)),
    ("in_this_video", re.compile(r"^(?:in (?:this|today's) video|today we|today i)\b", re.I)),
    ("discover", re.compile(r"^(?:discover|learn|uncover|find out)\b", re.I)),
    ("imagine", re.compile(r"^imagine\b", re.I)),
    ("you_are", re.compile(r"^you(?:'re| are) (?:probably|likely|still)\b", re.I)),
)


def opener_class(text: str) -> str | None:
    for name, pattern in _OPENER_CLASSES:
        if pattern.search(str(text or "").strip()):
            return name
    return None


def _toks(text: str) -> list[str]:
    return re.findall(r"[^\W_]+", str(text or "").lower(), re.UNICODE)


def opening_similarity(a: str, b: str) -> float:
    """Jaccard of the first ten words of two openings."""
    ta, tb = set(_toks(a)[:10]), set(_toks(b)[:10])
    if not ta or not tb:
        return 0.0
    return len(ta & tb) / len(ta | tb)


def opening_repeats(opening: str, recent: list[str]) -> list[dict]:
    """Recent openings this one repeats: same first three words, the same
    stock opener pattern, or a heavy word overlap."""
    hits = []
    mine = _toks(opening)[:3]
    cls = opener_class(opening)
    for other in recent or []:
        if not str(other or "").strip():
            continue
        why = None
        if mine and len(mine) == 3 and _toks(other)[:3] == mine:
            why = "starts with the same three words"
        elif cls and opener_class(other) == cls:
            why = f"uses the same stock opener ({cls.replace('_', ' ')})"
        elif opening_similarity(opening, other) >= 0.5:
            why = "shares most of its opening words"
        if why:
            hits.append({"opening": str(other)[:160], "why": why})
    return hits


_PROMISE_STOP = {"the", "a", "an", "of", "to", "in", "on", "for", "and", "or", "is",
                 "are", "this", "that", "with", "you", "your", "i", "my", "it", "its",
                 "how", "why", "what", "we", "vs", "really", "actually", "just"}


def _content(text: str) -> set[str]:
    return {t[:6] for t in _toks(text) if len(t) > 2 and t not in _PROMISE_STOP}


def promise_match(scenes: list[dict], title: str, thumbnail: str = "",
                  payoff: str = "") -> dict:
    """Does the opening deliver the selected title/thumbnail promise, and does
    the last scene pay it off? Word-stem overlap, deterministic."""
    promise = _content(f"{title} {thumbnail}")
    opening = " ".join(" ".join(s.get("say") or []) + " " + (s.get("show") or "")
                       for s in scenes[:2])
    ending = " ".join(" ".join(s.get("say") or []) + " " + (s.get("show") or "")
                      + " " + (s.get("result_placeholder") or "") for s in scenes[-2:])
    opened = _content(opening)
    ended = _content(ending)
    open_cov = len(promise & opened) / len(promise) if promise else 1.0
    target = _content(f"{title} {payoff}") or promise
    end_cov = len(target & ended) / len(target) if target else 1.0
    return {"opening_coverage": round(open_cov, 2), "payoff_coverage": round(end_cov, 2),
            "missing_in_opening": sorted(promise - opened)[:8]}


def quality(script: dict, *, recent_openings: list[str] | None = None,
            language: str | None = "en", title: str = "", thumbnail: str = "") -> dict:
    """Deterministic script quality report. Each check: {id, label, ok, detail,
    scenes}. ``passed`` = every blocking check ok; advisory checks inform."""
    scenes, _derived = current_scenes(script, language)
    lines = [(s.get("n"), line) for s in scenes for line in s.get("say") or []]
    checks: list[dict] = []

    def add(cid, label, ok, detail, scene_ns=(), blocking=False):
        checks.append({"id": cid, "label": label, "ok": bool(ok), "detail": detail,
                       "scenes": sorted({n for n in scene_ns if n is not None}),
                       "blocking": blocking})

    long_lines = [(n, line) for n, line in lines if words(line) > MAX_LINE_WORDS]
    add("beat_length", "Short spoken lines", len(long_lines) <= max(1, len(lines) // 20),
        (f"{len(long_lines)} line(s) over {MAX_LINE_WORDS} words"
         if long_lines else f"every line is {MAX_LINE_WORDS} words or fewer"),
        [n for n, _ in long_lines])
    paragraphs = [(n, line) for n, line in lines if words(line) > MAX_PARAGRAPH_WORDS]
    add("no_paragraphs", "No paragraphs", not paragraphs,
        (f"{len(paragraphs)} spoken block(s) over {MAX_PARAGRAPH_WORDS} words"
         if paragraphs else f"no spoken block over {MAX_PARAGRAPH_WORDS} words"),
        [n for n, _ in paragraphs], blocking=True)
    incomplete = []
    for s in scenes:
        missing = []
        if not (s.get("say") or (s.get("depends_on_real_result") and s.get("result_placeholder"))):
            missing.append("say")
        if not str(s.get("show") or "").strip():
            missing.append("show")
        if not str(s.get("action") or s.get("camera") or "").strip():
            missing.append("action/camera")
        if missing:
            incomplete.append((s.get("n"), missing))
    add("scene_completeness", "Every scene has say + show + action",
        not [m for _, m in incomplete if "say" in m or "show" in m],
        ("; ".join(f"scene {n}: missing {', '.join(m)}" for n, m in incomplete[:4])
         if incomplete else "every scene says something and shows something"),
        [n for n, _ in incomplete], blocking=True)
    banned = []
    for n, line in lines:
        for m in _BANNED_RE.finditer(line):
            banned.append((n, m.group(0).lower()))
    for field in ("hook", "payoff"):
        for m in _BANNED_RE.finditer(str(script.get(field) or "")):
            banned.append((1 if field == "hook" else (scenes[-1]["n"] if scenes else None),
                           m.group(0).lower()))
    add("ai_phrases", "No AI-essay phrases", not banned,
        ("found: " + ", ".join(sorted({p for _, p in banned}))) if banned
        else "none of the banned phrases", [n for n, _ in banned])
    # Naturalness: spoken-language heuristics.
    text = " ".join(line for _, line in lines)
    total_words = max(1, words(text))
    avg = total_words / max(1, len(lines))
    english = is_english(language)
    expanded = len(_EXPANDED.findall(text)) if english else 0
    contracted = len(_CONTRACTED.findall(text)) if english else 0
    you = len(re.findall(r"\byou(?:'re|'ll|'ve|r)?\b", text, re.I)) if english else 0
    questions = sum(1 for _, line in lines if line.rstrip().endswith("?"))
    starters: dict[str, int] = {}
    for _, line in lines:
        first = (_toks(line) or [""])[0]
        starters[first] = starters.get(first, 0) + 1
    top_start, top_count = max(starters.items(), key=lambda kv: kv[1]) if starters else ("", 0)
    problems = []
    if avg > 13:
        problems.append(f"lines average {avg:.1f} words (aim for 6-12)")
    if english and expanded > max(2, contracted // 2):
        problems.append(f"{expanded} uncontracted form(s) like 'do not' / 'it is'")
    if english and you == 0:
        problems.append("never talks to the viewer ('you')")
    if lines and top_count / len(lines) > 0.3 and len(lines) >= 8:
        problems.append(f"{top_count} of {len(lines)} lines start with '{top_start}'")
    if lines and questions == 0:
        problems.append("no question to the viewer anywhere")
    add("naturalness", "Sounds spoken, not written", not problems,
        "; ".join(problems) if problems else
        f"avg {avg:.1f} words/line, {contracted} contractions, {questions} question(s)")
    opening = (scenes[0]["say"][0] if scenes and scenes[0].get("say") else
               str(script.get("hook") or ""))
    repeats = opening_repeats(opening, recent_openings or [])
    add("opening_variety", "Fresh opening for this channel", not repeats,
        ("repeats a recent opening: " + "; ".join(f"“{r['opening'][:70]}” ({r['why']})"
                                                  for r in repeats[:2]))
        if repeats else (f"different from the channel's {len(recent_openings or [])} "
                         "recent opening(s)" if recent_openings else
                         "no recent openings on this channel to compare"), [1] if repeats else [])
    match = promise_match(scenes, title or str(script.get("title") or ""), thumbnail,
                          str(script.get("payoff") or ""))
    add("promise_payoff", "Opening delivers the title/thumbnail promise",
        match["opening_coverage"] >= 0.4 and match["payoff_coverage"] >= 0.25,
        (f"opening covers {int(match['opening_coverage'] * 100)}% of the promise, "
         f"ending {int(match['payoff_coverage'] * 100)}%"
         + (f"; missing early: {', '.join(match['missing_in_opening'][:5])}"
            if match["opening_coverage"] < 0.4 else "")),
        [1] if match["opening_coverage"] < 0.4 else [])
    pending = [s for s in scenes if s.get("depends_on_real_result")]
    no_placeholder = [s.get("n") for s in pending if not s.get("result_placeholder")]
    fixes = script.get("honesty_fixes") or []
    add("honesty", "No invented results, reactions or stories", not no_placeholder,
        (f"{len(pending)} scene(s) wait for your real result"
         + (f"; {len(fixes)} invented line(s) removed and shown to you" if fixes else "")
         + (f"; scene(s) {no_placeholder} have no placeholder" if no_placeholder else "")),
        [s.get("n") for s in pending], blocking=True)
    funny = [s.get("n") for s in scenes if str(s.get("humor_cue") or "").strip()
             or s.get("purpose") == "surprise"]
    stages = [s.get("purpose") for s in scenes]
    add("progression", "Builds to a payoff with a surprise",
        bool(funny) and len(set(stages)) >= min(4, len(stages)),
        (f"humor/surprise in scene(s) {funny}; stages: "
         + " → ".join(stage_label(p) for p in stages)) if funny else
        "no humor cue or surprise moment anywhere", funny)
    seconds = sum(int(s.get("duration_s") or 0) for s in scenes)
    add("duration", "Fits the 5-minute target", 210 <= seconds <= 480,
        f"{seconds} s planned across {len(scenes)} scenes")
    blocking_failed = [c["id"] for c in checks if c["blocking"] and not c["ok"]]
    score = round(100 * sum(c["ok"] for c in checks) / max(1, len(checks)))
    return {"version": QUALITY_VERSION, "passed": not blocking_failed,
            "failed": [c["id"] for c in checks if not c["ok"]],
            "blocking_failed": blocking_failed, "score": score, "checks": checks,
            "stats": {"scenes": len(scenes), "lines": len(lines), "words": total_words
                      if lines else 0, "avg_words_per_line": round(avg, 1),
                      "questions": questions, "seconds": seconds,
                      "result_scenes": len(pending)}}


def claims_by_scene(claims: list[dict] | None) -> dict[int, list[dict]]:
    """Claim rows grouped by scene number (``beat:i`` is scene i+1; the hook
    belongs to scene 1, the payoff to the last scene)."""
    out: dict[int, list[dict]] = {}
    for claim in claims or []:
        loc = str(claim.get("location") or "")
        if loc.startswith("beat:"):
            try:
                n = int(loc.split(":", 1)[1]) + 1
            except ValueError:
                continue
        elif loc in ("hook", "why_now"):
            n = 1
        elif loc == "payoff":
            n = -1
        else:
            continue
        out.setdefault(n, []).append(claim)
    return out
