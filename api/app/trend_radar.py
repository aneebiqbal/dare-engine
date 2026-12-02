"""Continuous trend radar: opt-in, per-channel, staged monitoring.

One scheduler only — ``scan_due_channels()`` is called from the existing
daemon loop in ``research.py``, never a second cron system. Stage A
(discovery) and Stage B (qualify) are cheap and run on the channel's own
interval; Stage C/D is the existing, already-checkpointed research pipeline
(the exact path ``POST /me/channels/{id}/research`` already uses through
``channel_research.start_research`` → ``intelligence.start_topic_run``),
never a second executor, and only runs when a signal actually qualifies and
the channel's own per-scan budget allows it.

When SocialCrawl is enabled, Stage A uses the same ``source_plan`` /
``collect_evidence`` path (``/v1/search/multi`` + credit budgets). There is
no separate paid SocialCrawl monitor; channel automation stays disabled
until the owner opts in after budgets are configured.

Deliberately leaner than the full mandate ask: there is no daily
request/inference ledger here yet (only a per-scan cap on how many new
research runs one scan may start) and no quiet-hours/spending-limit
settings. See ``docs/creator-intelligence-v3-report.md`` for what that gap
is and why it was left for a future pass rather than shipped half-tested
against infrastructure (the scheduler, the single-worker lease) this build
could not integration-test against a live database.
"""
from __future__ import annotations

from . import db, intelligence

MIN_INTERVAL_MINUTES = 30
MAX_INTERVAL_MINUTES = 24 * 60
MAX_OPPORTUNITIES_PER_SCAN = 3
# Stage A is a paid sweep (SocialCrawl credits, YouTube units, feeds). Cap how
# many interests one scan may fetch, independently of how many runs it may
# start: a channel with many active interests must not spend its whole daily
# provider budget on one scheduled tick.
MAX_STAGE_A_FETCHES = 3
# Stage B's qualification bar: at least this many genuinely new evidence
# records (not already stored for this topic) before a scan counts as a
# real signal worth spending a research run on.
NEW_EVIDENCE_THRESHOLD = 3


def get_settings(channel_id: str) -> dict:
    try:
        with db.session() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT enabled, interval_minutes, max_new_opportunities, "
                    "last_checked_at, last_signal_count FROM channel_automation "
                    "WHERE channel_id = %s", (channel_id,),
                )
                row = cur.fetchone()
    except Exception:
        row = None  # pre-migration: report the honest default, never fail the page
    if row is None:
        return {"enabled": False, "interval_minutes": 60, "max_new_opportunities": 1,
                "last_checked_at": None, "last_signal_count": 0}
    return {
        "enabled": bool(row[0]), "interval_minutes": row[1],
        "max_new_opportunities": row[2],
        "last_checked_at": row[3].isoformat() if row[3] else None,
        "last_signal_count": row[4] or 0,
    }


def save_settings(channel_id: str, *, enabled: bool, interval_minutes: int = 60,
                  max_new_opportunities: int = 1) -> dict:
    interval_minutes = max(MIN_INTERVAL_MINUTES,
                           min(MAX_INTERVAL_MINUTES, int(interval_minutes)))
    max_new_opportunities = max(0, min(MAX_OPPORTUNITIES_PER_SCAN, int(max_new_opportunities)))
    with db.session() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "INSERT INTO channel_automation "
                "(channel_id, enabled, interval_minutes, max_new_opportunities, updated_at) "
                "VALUES (%s, %s, %s, %s, now()) "
                "ON CONFLICT (channel_id) DO UPDATE SET "
                "enabled = EXCLUDED.enabled, interval_minutes = EXCLUDED.interval_minutes, "
                "max_new_opportunities = EXCLUDED.max_new_opportunities, updated_at = now()",
                (channel_id, bool(enabled), interval_minutes, max_new_opportunities),
            )
    return get_settings(channel_id)


def _due_channels() -> list[dict]:
    """Enabled channels whose own interval has elapsed. One cheap query;
    never raises — a pre-migration database or a brief outage just means
    this tick finds nothing due, not a scheduler crash."""
    try:
        with db.session() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT channel_id, max_new_opportunities FROM channel_automation "
                    "WHERE enabled = true AND (last_checked_at IS NULL OR "
                    "last_checked_at < now() - (interval_minutes || ' minutes')::interval)"
                )
                rows = cur.fetchall()
    except Exception:
        return []
    return [{"channel_id": str(r[0]), "max_new_opportunities": r[1]} for r in rows]


def _mark_checked(channel_id: str, signal_count: int) -> None:
    with db.session() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "UPDATE channel_automation SET last_checked_at = now(), "
                "last_signal_count = %s WHERE channel_id = %s",
                (signal_count, channel_id),
            )


def _channel_owner(channel_id: str) -> dict | None:
    with db.session() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT p.user_id FROM creator_channels c "
                "JOIN creator_profiles p ON p.id = c.profile_id WHERE c.id = %s",
                (channel_id,),
            )
            row = cur.fetchone()
    return {"id": str(row[0])} if row else None


def scan_channel(channel_id: str, max_new_opportunities: int) -> dict:
    """Stage A (cheap discovery) + B (qualify) for one channel's active
    interests; Stage C/D (a real research run) only for a signal that
    actually qualifies, bounded by ``max_new_opportunities``."""
    from . import channel_research  # local: avoid a module-load cycle

    owner = _channel_owner(channel_id)
    if owner is None:
        _mark_checked(channel_id, 0)
        return {"channel_id": channel_id, "signals": 0, "started": 0,
                "reason": "channel not found"}
    interests = channel_research._list(channel_id, only_active=True)
    if not interests:
        _mark_checked(channel_id, 0)
        return {"channel_id": channel_id, "signals": 0, "started": 0,
                "reason": "no active interest to monitor"}
    started = 0
    signals = 0
    fetches = 0
    for interest in interests:
        if started >= max_new_opportunities or fetches >= MAX_STAGE_A_FETCHES:
            break
        topic_id = interest.get("topic_id")
        if not topic_id:
            continue
        topic = intelligence.get_topic(topic_id)
        if topic is None:
            continue
        # Stage A: the same bounded, circuit-broken fetch a manual run uses
        # (its own deadline, not a new fetch path) — not a full pipeline.
        # channel_id is attached so SocialCrawl spend is attributed to this
        # channel instead of a NULL run, and the usage ledger is written.
        plan = intelligence.source_plan(
            topic, intelligence._channel_persona(owner, channel_id),
            intelligence._channel_references(channel_id),
        )
        run_topic = {**topic, "channel_id": channel_id, "_run_id": None}
        records, counters = intelligence.collect_evidence(run_topic, plan)
        intelligence.record_usage(counters)
        fetches += 1
        stored_fps = {r["fingerprint"] for r in intelligence._stored_records(topic_id)}
        new_records = [r for r in records if r["fingerprint"] not in stored_fps]
        # Stage B: qualify. A lone new item is noise; several genuinely new,
        # on-topic records are a real signal.
        if len(new_records) < NEW_EVIDENCE_THRESHOLD:
            continue
        signals += 1
        # Stage C/D: the existing, already-checkpointed pipeline — the exact
        # path a manual "Start research" click already uses.
        try:
            intelligence.start_topic_run(topic_id, owner, channel_id, "daily",
                                         interest_id=interest["id"])
            started += 1
        except ValueError:
            continue  # e.g. a run is already active for this channel/topic
    _mark_checked(channel_id, signals)
    return {"channel_id": channel_id, "signals": signals, "started": started}


def scan_due_channels() -> list[dict]:
    """Called from the existing scheduler loop (``research.py``). Never
    raises into it — one channel's failure must not stop the others'."""
    results = []
    for due in _due_channels():
        try:
            results.append(scan_channel(due["channel_id"], due["max_new_opportunities"]))
        except Exception as exc:
            results.append({"channel_id": due["channel_id"], "error": str(exc)[:200]})
    return results
