"""Optional strategy re-evaluation when creators give meaningful feedback.

After enough explicit signals on a channel that already has an approved
strategy, queue ``channel_context.start_audit(..., trigger='strategy')`` so
the intelligence job proposes a **draft** only. Approved strategy is never
changed here.

Guards (all must pass before enqueue):
- an approved strategy exists and there is no open draft yet;
- no audit is already active for the channel;
- at most one feedback-driven strategy audit per channel per calendar day;
- at least ``FEEDBACK_EVENTS_THRESHOLD`` meaningful events since the last
  queued audit (or since tracking began).
"""
from __future__ import annotations

import datetime
import json

from . import db

FEEDBACK_EVENTS_THRESHOLD = 3

# Creative signals that count toward a strategy refresh (steer / like / dislike).
MEANINGFUL_SIGNALS = frozenset({
    "more_like_this", "less_technical", "funnier", "more_surprising",
    "easier_to_record", "too_generic", "too_difficult", "different_direction",
    "not_my_audience", "liked", "rejected", "archived",
})


def _today() -> str:
    return datetime.datetime.now(datetime.timezone.utc).date().isoformat()


def _as_dict(value) -> dict:
    if isinstance(value, str):
        try:
            value = json.loads(value)
        except ValueError:
            return {}
    return value if isinstance(value, dict) else {}


def meaningful_reason(reason: str) -> bool:
    from . import personalization

    return reason in personalization.REASONS and reason != "other"


def meaningful_signal(signal: str) -> bool:
    return signal in MEANINGFUL_SIGNALS


def meaningful_idea_status(status: str | None) -> bool:
    return status in ("approved", "rejected")


def _load_state(channel_id: str) -> dict:
    try:
        rows = db.read(
            "SELECT strategy_feedback_state FROM creator_channels WHERE id = %s",
            (channel_id,),
        )
    except Exception:  # noqa: BLE001 - column missing before migration 0096
        return {}
    if not rows:
        return {}
    return _as_dict(rows[0][0])


def _save_state(channel_id: str, state: dict) -> None:
    try:
        with db.session() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "UPDATE creator_channels SET strategy_feedback_state = %s "
                    "WHERE id = %s",
                    (json.dumps(state), channel_id),
                )
    except Exception:  # noqa: BLE001 - migration not applied; feedback still counts in-process only
        pass


def _approved_strategy(channel_id: str) -> bool:
    from . import channel_profile

    try:
        return channel_profile.current_proposals(channel_id)["approved"] is not None
    except Exception:  # noqa: BLE001 - before migration 0082
        return False


def _open_draft(channel_id: str) -> bool:
    from . import channel_profile

    try:
        return channel_profile.current_proposals(channel_id)["draft"] is not None
    except Exception:  # noqa: BLE001
        return False


def _audit_active(channel_id: str) -> bool:
    from . import channel_context

    audit = channel_context._load_audit(channel_id)
    return audit.get("state") in channel_context.AUDIT_ACTIVE and bool(audit.get("job_id"))


def record_feedback_event(user: dict, channel_id: str | None) -> dict:
    """Increment the channel counter and maybe queue a strategy audit."""
    if not channel_id:
        return {"recorded": False, "reason": "no_channel"}
    today = _today()
    state = _load_state(channel_id)
    if state.get("last_queued_date") == today:
        pending = int(state.get("pending_events") or 0) + 1
        state["pending_events"] = pending
        state["last_event_at"] = _now_iso()
        _save_state(channel_id, state)
        return {
            "recorded": True,
            "pending_events": pending,
            "queued": False,
            "reason": "already_queued_today",
        }
    pending = int(state.get("pending_events") or 0) + 1
    state["pending_events"] = pending
    state["last_event_at"] = _now_iso()
    out = {"recorded": True, "pending_events": pending, "queued": False}
    if pending < FEEDBACK_EVENTS_THRESHOLD:
        _save_state(channel_id, state)
        out["reason"] = "below_threshold"
        return out
    if not _approved_strategy(channel_id):
        _save_state(channel_id, state)
        out["reason"] = "no_approved_strategy"
        return out
    if _open_draft(channel_id):
        _save_state(channel_id, state)
        out["reason"] = "draft_pending"
        return out
    if _audit_active(channel_id):
        _save_state(channel_id, state)
        out["reason"] = "audit_active"
        return out
    from . import channel_context

    audit = channel_context.start_audit(user, channel_id, "strategy")
    out["audit"] = audit
    if audit.get("already_running") or audit.get("limited"):
        _save_state(channel_id, state)
        out["reason"] = "audit_blocked"
        return out
    if audit.get("state") == "failed":
        _save_state(channel_id, state)
        out["reason"] = "audit_failed"
        return out
    state["pending_events"] = 0
    state["last_queued_date"] = today
    state["last_queued_at"] = _now_iso()
    _save_state(channel_id, state)
    out["queued"] = True
    out["reason"] = "queued"
    return out


def _now_iso() -> str:
    return datetime.datetime.now(datetime.timezone.utc).isoformat()