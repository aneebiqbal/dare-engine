"""The assistant: one chat surface that can actually do things.

Every message is parsed into an intent, the intent performs a real action
(create a topic, start a bounded research run, record a feedback signal) or a
bounded model answer grounded in the owner's own channel context, and both the
message and the action are stored so the owner can inspect what happened.

The assistant never claims an action it did not take: when it cannot act it
says so, and when a model answer is unavailable it says that too.
"""
from __future__ import annotations

import json
import re

from fastapi import APIRouter, HTTPException, Request

from . import db, intelligence, personalization, skill_registry
from .ai import run_ai
from .config import settings
from .users import audit, current_user

router = APIRouter(tags=["assistant"])

MAX_TEXT = 1200

# Codes the existing preference learner already understands, plus the ones the
# brief asks for. Recording an unknown code would silently teach nothing.
# Assistant code -> the rejection reason the preference learner understands.
CODE_TO_REASON = {
    "too_generic": "too_generic",
    "too_difficult": "too_difficult_to_produce",
    "easier_to_record": "too_difficult_to_produce",
    "not_my_audience": "not_relevant_to_my_audience",
    "more_surprising": "not_original_enough",
    "different_direction": "wrong_format",
}

_QUESTION_SYSTEM = (
    "You answer a creator's questions about their own channel. Use only the "
    "context supplied. Say when the context does not contain the answer. Never "
    "invent analytics, view counts, revenue or audience statistics. Be brief "
    "and concrete. Plain text, no headings."
)


def _text(value, limit: int = MAX_TEXT) -> str:
    return (value or "").strip()[:limit]


def _thread(cur, user_id: str) -> str:
    cur.execute(
        "SELECT id FROM assistant_threads WHERE user_id = %s "
        "ORDER BY updated_at DESC LIMIT 1",
        (user_id,),
    )
    row = cur.fetchone()
    if row:
        return str(row[0])
    cur.execute(
        "INSERT INTO assistant_threads (user_id) VALUES (%s) RETURNING id",
        (user_id,),
    )
    return str(cur.fetchone()[0])


def _remember(cur, thread_id: str, role: str, body: str,
              intent: str | None = None, action: dict | None = None) -> dict:
    cur.execute(
        "INSERT INTO assistant_messages (thread_id, role, body, intent, action) "
        "VALUES (%s, %s, %s, %s, %s) RETURNING id, created_at",
        (thread_id, role, body, intent, json.dumps(action or {})),
    )
    row = cur.fetchone()
    cur.execute(
        "UPDATE assistant_threads SET updated_at = now() WHERE id = %s",
        (thread_id,),
    )
    return {"id": str(row[0]), "created_at": row[1].isoformat()}


def _channels(user_id: str) -> list[dict]:
    from .creators import list_channels

    try:
        return list_channels(user_id)
    except Exception:
        return []


def _interests(channel_id: str) -> list[dict]:
    with db.session() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT id, label, question, topic_id FROM channel_interests "
                "WHERE channel_id = %s ORDER BY created_at",
                (channel_id,),
            )
            return [
                {"id": str(r[0]), "label": r[1], "question": r[2],
                 "topic_id": str(r[3]) if r[3] else None}
                for r in cur.fetchall()
            ]


def _owned_channel(user: dict, channel_id: str | None) -> dict | None:
    """The first channel the owner has, or the one they named."""
    channels = _channels(user["id"])
    if not channels:
        return None
    if channel_id:
        for channel in channels:
            if channel["id"] == channel_id:
                return channel
    return channels[0]


def _signal(code: str, user: dict, subject_id: str | None = None,
            topic_id: str | None = None, note: str | None = None,
            channel_id: str | None = None) -> None:
    channel = channel_id
    if not channel:
        owned = _owned_channel(user, None)
        channel = owned["id"] if owned else None
    if channel:
        try:
            from . import creative_memory
            if code in creative_memory.SIGNALS:
                creative_memory.record_signal(
                    user["id"], channel, subject_id, code,
                    note=note, topic_id=topic_id,
                )
                return
        except Exception:  # noqa: BLE001 - fall through to raw insert
            pass
    with db.session() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "INSERT INTO creative_signals "
                "(user_id, channel_id, kind, code, subject_type, subject_id, "
                "topic_id, note) "
                "VALUES (%s, %s, 'steer', %s, 'idea', %s, %s, %s)",
                (user["id"], channel, code, subject_id, topic_id, note),
            )


# --------------------------------------------------------------------- intents

_TOPIC_ADD = re.compile(
    r"^(?:add|create|new|start)\s+(?:a\s+)?(?:new\s+)?topic\s+(?:about\s+|on\s+|for\s+)?(.+)$",
    re.I,
)
_RESEARCH = re.compile(r"^(?:research|investigate|explore|look into)\s+(.+)$", re.I)
_SUGGEST = re.compile(r"(suggest|recommend|what should i (?:cover|make|do)|"
                      r"new topic|topic ideas|give me ideas)", re.I)
_FEEDBACK = (
    (re.compile(r"more like this|more of this", re.I), "more_like_this"),
    (re.compile(r"less technical|simpler|too technical|dumb it down", re.I), "less_technical"),
    (re.compile(r"funnier|funny|more humor|more humour", re.I), "funnier"),
    (re.compile(r"more surpris|twist|unexpected", re.I), "more_surprising"),
    (re.compile(r"easier|simpler to record|hard to record|too hard", re.I), "easier_to_record"),
    (re.compile(r"too generic|generic|boring|predictable", re.I), "too_generic"),
    (re.compile(r"too difficult|too much work|too expensive", re.I), "too_difficult"),
    (re.compile(r"different direction|other direction|something else", re.I), "different_direction"),
    (re.compile(r"not my audience|wrong audience", re.I), "not_my_audience"),
)


def _parse_intent(text: str) -> tuple[str, dict]:
    """Deterministic intent parse. Returns (intent, detail)."""
    stripped = text.strip()
    match = _TOPIC_ADD.match(stripped)
    if match:
        return "add_topic", {"name": _text(match.group(1), 90)}
    match = _RESEARCH.match(stripped)
    if match:
        name = _text(match.group(1), 90)
        if re.fullmatch(r"(more|again|this|it)", name, re.I):
            # "Research more" refers to the run in view, not a topic named "more".
            return "research", {"name": "", "more": True}
        return "research", {"name": name}
    for pattern, code in _FEEDBACK:
        if pattern.search(stripped):
            return "feedback", {"code": code}
    if _SUGGEST.search(stripped):
        return "suggest_topics", {}
    return "question", {}


def _ensure_interest(channel_id: str, name: str) -> tuple[dict, bool]:
    """The channel's interest row for `name`, creating it when absent."""
    wanted = (name or "").strip()
    for interest in _interests(channel_id):
        label = (interest.get("label") or "").lower()
        if wanted.lower() == label or (wanted and wanted.lower() in label):
            return interest, False
    with db.session() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "INSERT INTO channel_interests (channel_id, label, source) "
                "VALUES (%s, %s, 'assistant') RETURNING id, label, question, topic_id",
                (channel_id, name.strip()),
            )
            row = cur.fetchone()
    return {"id": str(row[0]), "label": row[1], "question": row[2],
            "topic_id": str(row[3]) if row[3] else None}, True


def _topic_for(interest: dict, channel_id: str, user: dict) -> str | None:
    """The interest's topic, creating the channel-scoped one when missing.

    `ensure_topic` owns topic creation here: creating a second global row would
    show the owner two identically named topics in the picker.
    """
    if interest.get("topic_id"):
        return interest["topic_id"]
    from .channel_research import ensure_topic

    try:
        return ensure_topic(interest, channel_id, user["id"])
    except Exception:
        return None


def _act_add_topic(user: dict, detail: dict, context: dict) -> tuple[str, dict]:
    channel = _owned_channel(user, context.get("channel_id"))
    if not channel:
        return ("Add a channel first — topics live inside a channel.", {"needs_channel": True})
    interest, created = _ensure_interest(channel["id"], detail["name"])
    topic_id = _topic_for(interest, channel["id"], user)
    if not topic_id:
        return (f"I could not create the topic “{detail['name']}”. Try again in a moment.",
                {"refused": True})
    audit(user["id"], "assistant.topic.add", "topic", topic_id, {"name": detail["name"]})
    return (f"Added “{interest['label']}” to {channel.get('display_name') or 'your channel'}. "
            f"Say “research {interest['label']}” and I will start a bounded run.", {
                "topic_id": topic_id, "channel_id": channel["id"], "created": created,
            })


def _act_research(user: dict, detail: dict, context: dict) -> tuple[str, dict]:
    from .user_limits import enforce

    channel = _owned_channel(user, context.get("channel_id"))
    if not channel:
        return ("Add a channel first — research runs per channel.", {"needs_channel": True})
    interests = _interests(channel["id"])
    if not interests:
        return ("This channel has no topics yet. Say “add topic <subject>” first.",
                {"needs_channel": False})
    name = detail.get("name") or ""
    if not name and context.get("topic_id"):
        # "Research more" acts on the topic already open in the app.
        with db.session() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT label FROM channel_interests WHERE topic_id = %s "
                    "ORDER BY created_at LIMIT 1",
                    (context["topic_id"],),
                )
                row = cur.fetchone()
        name = row[0] if row else ""
    interest = _find_interest(channel["id"], name) if name else None
    if not interest:
        # Fall back to the first active topic rather than refusing outright.
        interest = interests[0]
    try:
        enforce(user, "research")
    except HTTPException as exc:
        return (f"I could not start research: {exc.detail}.", {"refused": True})
    created = False
    if detail.get("name"):
        # "Research more" reuses the topic already open; nothing new is created.
        interest, created = _ensure_interest(channel["id"], detail["name"])
    topic_id = _topic_for(interest, channel["id"], user)
    if not topic_id:
        return (f"I could not set up the topic “{interest['label']}”. Try again in a moment.",
                {"refused": True})
    try:
        started = intelligence.start_topic_run(
            topic_id, user, channel["id"], "daily",
            force=bool(detail.get("more")),
            interest_id=interest["id"],
            feedback={"codes": [], "note": detail.get("note"), "more": False},
        )
    except ValueError as exc:
        return (f"I could not start that run: {exc}.", {"refused": True})
    audit(user["id"], "assistant.research.start", "creator_channel", channel["id"],
          {"topic_id": topic_id, "duplicate": bool(started.get("duplicate"))})
    if started.get("duplicate"):
        return ("That topic already has an active run — it will pick up where it stopped. "
                "Say “research more” to force a fresh one.", {"run_id": started.get("run_id")})
    return (f"Started a daily research run on “{interest['label']}”. "
            f"It runs on your computer; open Activity to watch it write.", {
                "run_id": started.get("run_id"), "job_id": started.get("job_id"),
                "topic_id": topic_id, "created_interest": created,
            })


def _act_suggest_topics(user: dict, detail: dict, context: dict) -> tuple[str, dict]:
    from .channel_research import suggest_topics

    channel = _owned_channel(user, context.get("channel_id"))
    if not channel:
        return ("Add a channel first and I will suggest topics from its persona.", {"needs_channel": True})
    existing = {i["label"].lower() for i in _interests(channel["id"])}
    try:
        suggestions = suggest_topics(channel["id"], limit=6)
    except Exception:
        suggestions = []
    fresh = [s for s in suggestions if (s.get("label") or "").lower() not in existing][:5]
    if not fresh:
        return ("You already cover every suggestion I have for this channel. "
                "Tell me a new subject and I will add it as a topic.", {"needs_channel": False})
    lines = "\n".join(f"• {s['label']}" + (f" — {s['question']}" if s.get("question") else "")
                     for s in fresh)
    return (f"Here are topics not on this channel yet:\n{lines}\n"
            "Reply “add topic <name>” and I will create it.", {
                "suggestions": fresh, "channel_id": channel["id"],
            })


def _act_feedback(user: dict, detail: dict, context: dict) -> tuple[str, dict]:
    code = detail["code"]
    idea_id = context.get("idea_id")
    topic_id = context.get("topic_id")
    reason = CODE_TO_REASON.get(code)
    applied = False
    if reason and idea_id:
        # Same bounded preference nudge the idea page uses; a missing idea is
        # not an error, the signal is still recorded.
        with db.session() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT preferences FROM creator_profiles WHERE user_id = %s",
                    (user["id"],),
                )
                row = cur.fetchone()
        prefs = personalization.apply_feedback((row[0] if row else None) or {},
                                               reason, context.get("pathname"))
        with db.session() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "INSERT INTO creator_profiles (user_id) VALUES (%s) "
                    "ON CONFLICT (user_id) DO NOTHING",
                    (user["id"],),
                )
                cur.execute(
                    "UPDATE creator_profiles SET preferences = %s WHERE user_id = %s",
                    (personalization.json_dumps(prefs), user["id"]),
                )
        applied = True
    _signal(code, user, idea_id, topic_id, note=context.get("pathname"))
    audit(user["id"], "assistant.feedback", "creative_signal", idea_id or "", {"code": code})
    return (f"Noted: {code.replace('_', ' ')}. It shapes the next concepts"
            + (" and is attached to that idea." if applied else "."), {
                "code": code, "idea_id": idea_id, "applied": applied,
            })


def _persona_brief(channel: dict | None) -> dict:
    """Only what the stored persona actually holds; never invented."""
    persona = (channel or {}).get("persona") or {}
    if not isinstance(persona, dict):
        return {}
    return {
        "identity": persona.get("identity") or persona.get("creator_identity"),
        "positioning": persona.get("positioning") or persona.get("channel_positioning"),
        "humor": persona.get("humor_style"),
        "topics": persona.get("topic_interests") or persona.get("interests"),
        "audience": persona.get("audience_segments"),
    }


def _act_question(user: dict, text: str, context: dict) -> tuple[str, dict]:
    channel = _owned_channel(user, context.get("channel_id"))
    interests = _interests(channel["id"]) if channel else []
    brief = {
        "channel": channel.get("display_name") if channel else None,
        "persona": _persona_brief(channel),
        "topics": [i["label"] for i in interests][:20],
        "path": context.get("pathname"),
    }
    prompt = (f"Channel context: {json.dumps(brief, ensure_ascii=False)}\n\n"
              f"Question: {text}\n\nAnswer in at most five sentences.")
    result, fallback = run_ai(
        user, "assistant", "chat_answer", _QUESTION_SYSTEM, prompt,
        schema=None, model=settings.script_model or None, durable=False,
    )
    if fallback or not result:
        # Honest degradation: say the model is unavailable rather than guess.
        return ("I cannot reach a model right now, so I do not want to answer from "
                "memory. Pair a computer or check the provider settings, then ask again.",
                {"fallback": True})
    answer = (result.get("answer") if isinstance(result, dict) else None) or str(result)
    return (_text(answer, 1200), {"channel_id": channel["id"] if channel else None})


def respond(user: dict, text: str, context: dict) -> tuple[str, dict, str]:
    """Return (reply, action, intent). Performs the action as a side effect."""
    intent, detail = _parse_intent(text)
    if intent == "add_topic":
        reply, action = _act_add_topic(user, detail, context)
    elif intent == "research":
        detail.setdefault("note", text if len(text) < 300 else None)
        reply, action = _act_research(user, detail, context)
    elif intent == "suggest_topics":
        reply, action = _act_suggest_topics(user, detail, context)
    elif intent == "feedback":
        reply, action = _act_feedback(user, detail, context)
    else:
        reply, action = _act_question(user, text, context)
    return reply, action, intent


@router.post("/assistant/chat")
def chat(request: Request, payload: dict):
    user = current_user(request)
    text = _text(payload.get("text"))
    if not text:
        raise HTTPException(422, "text required")
    context = payload.get("context") if isinstance(payload.get("context"), dict) else {}
    context = {k: v for k, v in context.items()
               if k in ("pathname", "channel_id", "topic_id", "idea_id", "categories")}
    with db.session() as conn:
        with conn.cursor() as cur:
            thread_id = _thread(cur, user["id"])
            _remember(cur, thread_id, "user", text)
    reply, action, intent = respond(user, text, context)
    with db.session() as conn:
        with conn.cursor() as cur:
            message = _remember(cur, thread_id, "assistant", reply, intent, action)
    return {"reply": reply, "intent": intent, "action": action, "message": message}


@router.get("/assistant/history")
def history(request: Request, limit: int = 30):
    user = current_user(request)
    limit = max(1, min(int(limit), 100))
    with db.session() as conn:
        with conn.cursor() as cur:
            thread_id = _thread(cur, user["id"])
            cur.execute(
                "SELECT id, role, body, intent, action, created_at "
                "FROM assistant_messages WHERE thread_id = %s "
                "ORDER BY created_at DESC LIMIT %s",
                (thread_id, limit),
            )
            rows = cur.fetchall()
    return {
        "thread_id": thread_id,
        "messages": [
            {"id": str(r[0]), "role": r[1], "body": r[2], "intent": r[3],
             "action": r[4] or {}, "created_at": r[5].isoformat()}
            for r in reversed(rows)
        ],
    }


@router.get("/assistant/overview")
def overview(request: Request):
    """What the assistant can act on right now, so the UI never offers a dead end."""
    user = current_user(request)
    channels = _channels(user["id"])
    skills = skill_registry.registry()
    return {
        "channels": [{"id": c["id"], "name": c.get("display_name")} for c in channels],
        "topics": [{"channel_id": c["id"], "label": i["label"]}
                   for c in channels for i in _interests(c["id"])[:25]],
        "skills_active": sum(1 for s in skills if s["status"] == "ACTIVE"),
        "skills_total": len(skills),
    }
