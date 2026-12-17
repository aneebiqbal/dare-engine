"""Recover model replies that arrived after their run stopped waiting.

Lifecycle of one AI request (the inference job row is its durable identity):

    queued -> running -> done | failed          (jobs.state, jobs.result)
                          \\-> recovered | nothing_usable | skipped_* | invalid_response
                                                 (ai_response_recovery.status)

A run that ran out of budget, lost its lease or crashed leaves the job to
finish on the device. This module reads those replies back, once each:

* only ideation replies (the tasks that produce concepts);
* only jobs that finished, belong to a research run, and are not in the ledger;
* never for a run the owner cancelled, and never for a deleted run or topic;
* the reply is validated candidate by candidate; one bad field never costs the
  rest;
* concepts are stored under the original run and topic, then delivered through
  ``candidate_recovery`` as exploratory ideas (fingerprints make that
  idempotent, so a reply the run did store is not duplicated).

A recovered concept cites nothing: the evidence ids in a reply are positions in
a prompt this module does not have, so they are kept as opaque ids and the idea
is labelled as not evidence-backed. Nothing is fetched and nothing is invented.
"""
from __future__ import annotations

import json

from . import db

# The model calls whose reply is a list of concepts.
IDEATION_TASKS = ("topic_candidates", "topic_candidates_legacy")
INFERENCE_KINDS = ("TEXT_INFERENCE", "CREATIVE_INFERENCE")
# A run in one of these states has stopped listening for good. `cancelled` is
# deliberately absent: a cancel is the owner's decision and is never revived.
ENDED = ("budget_exhausted", "failed", "interrupted", "partially_completed", "done")
CANCELLED = ("cancelled", "canceled")
MAX_CANDIDATES = 8
MAX_FIELD = 600

_CONCEPT_FIELDS = (
    "audience_problem", "premise", "demonstration", "visible_result",
    "viewer_transformation", "unique_contribution", "experiment_status",
    "archetype", "why_keep_watching", "effort", "humor_mechanism",
    "mechanism", "surprise", "creator_action", "experiment_class",
)


def _text(value, limit: int = MAX_FIELD) -> str:
    return value.strip()[:limit] if isinstance(value, str) else ""


def parse_output(output) -> list[dict]:
    """The reply's candidate list, or [] when it is not one. Never raises."""
    if isinstance(output, str):
        try:
            output = json.loads(output)
        except ValueError:
            return []
    if isinstance(output, dict):
        output = output.get("candidates")
    return [c for c in output if isinstance(c, dict)] if isinstance(output, list) else []


def shape(raw_candidates: list[dict]) -> list[dict]:
    """Each usable candidate, repaired field by field.

    A candidate needs a title and something that explains it. Any other field
    that is missing or the wrong type is dropped on its own; the candidate and
    its siblings survive.
    """
    out = []
    for raw in raw_candidates[:MAX_CANDIDATES]:
        title = _text(raw.get("title"), 200)
        concept_in = raw.get("concept") if isinstance(raw.get("concept"), dict) else raw
        concept = {k: _text(concept_in.get(k)) for k in _CONCEPT_FIELDS}
        concept = {k: v for k, v in concept.items() if v}
        premise = _text(raw.get("premise")) or concept.get("premise", "")
        hook = _text(raw.get("hook"))
        angle = _text(raw.get("angle")) or premise
        if not title or not (premise or hook):
            continue
        ids = [str(i)[:40] for i in (raw.get("source_ids") or []) if isinstance(i, (str, int))]
        out.append({"title": title, "angle": angle, "hook": hook, "premise": premise,
                    "concept": concept, "source_ids": ids[:12],
                    "archetype": concept.get("archetype"), "effort": concept.get("effort")})
    return out


def decide(*, run_status: str | None, cancel_requested: bool, topic_exists: bool,
           already_stored: int) -> tuple[bool, str, str | None]:
    """(recover?, ledger status, reason) for one finished job. Pure."""
    if run_status is None or not topic_exists:
        return False, "skipped_deleted", "the run or its topic no longer exists"
    if cancel_requested or run_status in CANCELLED:
        return False, "skipped_cancelled", "the owner cancelled this run"
    if run_status not in ENDED:
        # Still running or parked: the run will read its own reply.
        return False, "", None
    if already_stored > 0:
        return False, "skipped_already_stored", "the run stored this reply itself"
    return True, "recovered", None


_PENDING_SQL = """
SELECT j.id, j.payload->>'kind', COALESCE(j.result->'usage'->>'model', j.payload->>'model'),
       j.result->'output', j.updated_at, j.user_id,
       r.id, r.status, r.cancel_requested, r.finished_at, r.topic_id, r.channel_id,
       (t.id IS NOT NULL) AS topic_exists,
       (SELECT count(*) FROM creative_candidates c
          WHERE c.run_id = r.id AND c.stage = 'concept') AS stored
FROM jobs j
LEFT JOIN research_runs r ON r.id::text = j.payload->>'run_id'
LEFT JOIN topics t ON t.id = r.topic_id
WHERE j.kind = ANY(%s) AND j.state = 'done'
  AND j.payload->>'kind' = ANY(%s)
  AND j.payload->>'run_id' IS NOT NULL
  AND j.result ? 'output'
  AND j.updated_at > now() - make_interval(days => %s)
  AND NOT EXISTS (SELECT 1 FROM ai_response_recovery a WHERE a.job_id = j.id)
ORDER BY j.updated_at
LIMIT %s
"""


def _record(cur, job_id, *, run_id, topic_id, channel_id, owner_id, task, model, status,
            reason=None, stored=0, ideas=0, run_ended_at=None, replied_at=None) -> bool:
    """Claim the job in the ledger. False when another worker already did."""
    cur.execute(
        "INSERT INTO ai_response_recovery (job_id, run_id, topic_id, channel_id, owner_id, "
        "task, model, status, reason, candidates_stored, ideas_created, run_ended_at, "
        "replied_at) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) "
        "ON CONFLICT (job_id) DO NOTHING RETURNING job_id",
        (job_id, run_id, topic_id, channel_id, owner_id, task, model, status,
         (reason or None), stored, ideas, run_ended_at, replied_at))
    return cur.fetchone() is not None


def sweep(limit: int = 20, days: int = 7) -> dict:
    """Recover finished ideation replies no run is waiting for. Idempotent."""
    from . import candidate_recovery, intelligence

    out = {"examined": 0, "recovered": 0, "candidates": 0, "ideas": 0, "skipped": 0,
           "invalid": 0, "waiting": 0}
    with db.session() as conn:
        with conn.cursor() as cur:
            cur.execute(_PENDING_SQL, (list(INFERENCE_KINDS), list(IDEATION_TASKS), days, limit))
            rows = cur.fetchall()
    for (job_id, task, model, output, replied_at, owner_id, run_id, run_status,
         cancel_requested, run_ended_at, topic_id, channel_id, topic_exists, stored) in rows:
        out["examined"] += 1
        go, status, reason = decide(run_status=run_status,
                                    cancel_requested=bool(cancel_requested),
                                    topic_exists=bool(topic_exists),
                                    already_stored=int(stored or 0))
        common = dict(run_id=run_id, topic_id=topic_id, channel_id=channel_id,
                      owner_id=owner_id, task=task, model=model,
                      run_ended_at=run_ended_at, replied_at=replied_at)
        if not go:
            if not status:
                out["waiting"] += 1
                continue
            with db.session() as conn:
                with conn.cursor() as cur:
                    _record(cur, job_id, status=status, reason=reason, **common)
                conn.commit()
            out["skipped"] += 1
            continue
        candidates = shape(parse_output(output))
        if not candidates:
            with db.session() as conn:
                with conn.cursor() as cur:
                    _record(cur, job_id, status="invalid_response",
                            reason="the reply held no usable candidate", **common)
                conn.commit()
            out["invalid"] += 1
            continue
        # Claim first (fencing): only the worker that inserts the ledger row
        # goes on to store anything, so two sweeps cannot both write.
        with db.session() as conn:
            with conn.cursor() as cur:
                claimed = _record(cur, job_id, status="recovered", **common)
            conn.commit()
        if not claimed:
            continue
        n = intelligence.persist_creative(str(topic_id), "concept", candidates,
                                          run_id=str(run_id))
        delivered = candidate_recovery.deliver_for_run(str(run_id)) or {}
        ideas = int(delivered.get("created") or 0)
        db.write_one(
            "UPDATE ai_response_recovery SET candidates_stored = %s, ideas_created = %s, "
            "status = %s WHERE job_id = %s",
            (n, ideas, "recovered" if n else "nothing_usable", job_id))
        if ideas:
            db.write_one(
                "UPDATE research_runs SET ideas_count = COALESCE(ideas_count, 0) + %s, "
                "counters = COALESCE(counters, '{}'::jsonb) || %s::jsonb WHERE id = %s",
                (ideas, json.dumps({"late_reply_recovered": True, "rescued": ideas}), run_id))
        out["recovered"] += 1
        out["candidates"] += n
        out["ideas"] += ideas
    return out


def summary(days: int = 7) -> dict:
    """Ledger counts for the admin view."""
    rows = db.read(
        "SELECT status, count(*), COALESCE(sum(ideas_created), 0) FROM ai_response_recovery "
        "WHERE recovered_at > now() - make_interval(days => %s) GROUP BY status", (days,)) or []
    return {"days": days, "by_status": {r[0]: int(r[1]) for r in rows},
            "ideas_created": int(sum(r[2] for r in rows))}
