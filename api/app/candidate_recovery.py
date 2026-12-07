"""Deliver stored creative candidates as exploratory ideas.

A research run writes every premise and concept to ``creative_candidates`` the
moment the model returns it, as ``unvalidated``. Nothing read them back: a run
that ran out of budget, lost its device or failed before its save step left
real, usable concepts that no creator could see.

This module is the missing reader. For each stored *concept* it:

1. rebuilds the candidate exactly as the model wrote it (no regeneration);
2. validates it on its own, deterministically (structure, then the creative
   defect checks the live pipeline uses);
3. records the verdict on the candidate row (``valid`` / ``rejected`` + reason);
4. saves a valid concept as an idea with ``qualification.state =
   "exploratory"`` and its provenance (candidate, run, topic, cited sources).

It never marks an idea as a qualified recommendation: that stays with the
pipeline's own evaluation. It never invents evidence: an idea keeps only the
sources its concept cited. It is idempotent: the idea fingerprint is unique, a
delivered candidate is flagged ``selected`` and a second pass creates nothing.

The background sweep (``auto=True``) only reads concepts whose run is still
active. Once a run is finished it has already had its one delivery pass; the
concepts it left stay held for the creator to ask for, so a finished mission
cannot keep producing new ideas behind the creator's back.
"""
from __future__ import annotations

import json
import re

from fastapi import APIRouter, HTTPException, Request

from . import db
from . import intelligence
from .users import current_user, require_admin

router = APIRouter()

DEFAULT_LIMIT = 6        # exploratory ideas delivered per topic in one pass
# An automatic pass stops adding to a topic that already has this many
# recovered ideas the creator has not decided on.
MAX_UNDECIDED_PER_TOPIC = 9
MAX_LIMIT = 25
# A run in one of these states has been presented to the creator as finished.
# The background sweep must not keep adding ideas from it afterwards: whatever
# it stored is either delivered as the run ends or held for the creator to ask
# for. Same set the dashboard treats as terminal.
TERMINAL_RUN_STATUSES = ("done", "partially_completed", "budget_exhausted",
                         "failed", "cancelled", "interrupted")
MIN_TITLE = 12
MIN_BODY = 40            # characters of premise + hook a concept needs to be usable
ORIGIN = "recovered_candidate"

_COLUMNS = ("c.id, c.topic_id, c.run_id, c.stage, c.title, c.premise, c.archetype, "
            "c.effort, c.angle, c.hook, c.source_ids, c.raw, c.validation, c.selected, "
            "c.created_at")


def rebuild(row: dict) -> dict:
    """The candidate as the model returned it, from the stored row."""
    raw = row.get("raw") or {}
    if isinstance(raw, str):
        try:
            raw = json.loads(raw)
        except ValueError:
            raw = {}
    concept = dict(raw.get("concept") or {})
    premise = (row.get("premise") or raw.get("premise") or concept.get("premise") or "").strip()
    if premise and not concept.get("premise"):
        concept["premise"] = premise
    for key in ("archetype", "effort"):
        if row.get(key) and not concept.get(key):
            concept[key] = row[key]
    refs = [r for r in (raw.get("evidence_refs") or []) if isinstance(r, dict)]
    sources = [s for s in (raw.get("sources") or []) if isinstance(s, str) and s.strip()]
    for ref in refs:
        url = ref.get("url")
        if isinstance(url, str) and url and url not in sources:
            sources.append(url)
    return {
        "title": (row.get("title") or "").strip(),
        "angle": (row.get("angle") or raw.get("angle") or premise or "").strip(),
        "hook": (row.get("hook") or raw.get("hook") or "").strip(),
        "premise": premise,
        "concept": concept,
        "sources": sources,
        "evidence_refs": refs,
    }


def structural_reason(candidate: dict) -> str | None:
    """Why a concept cannot be shown at all, or None when it is usable."""
    title = candidate.get("title") or ""
    if len(title) < MIN_TITLE:
        return "title too short to be a video idea"
    if not re.search(r"[A-Za-z]{3}", title):
        return "title has no readable words"
    body = f"{candidate.get('premise') or ''} {candidate.get('hook') or ''}".strip()
    if len(body) < MIN_BODY:
        return "no premise or hook to explain the idea"
    return None


def evaluate(candidate: dict) -> dict:
    """One candidate's verdict. Deterministic, and never an exception.

    ``state`` is ``rejected`` (unusable), or ``exploratory`` (shown to the
    creator, with any creative defects listed so they know what to improve).
    """
    reason = structural_reason(candidate)
    if reason:
        return {"state": "rejected", "reason": reason, "defects": [], "score": 0}
    defects: list[str] = []
    score = 0
    try:
        from . import creative

        defects = creative.defects(candidate, candidate.get("evidence_refs") or [])
        score = int(creative.concept_score(candidate))
    except Exception as exc:  # noqa: BLE001 - a check that cannot run is recorded, not fatal
        defects = [f"quality_check_unavailable:{type(exc).__name__}"]
    return {"state": "exploratory", "reason": None, "defects": defects, "score": score,
            "evidenced": bool(candidate.get("sources"))}


def idea_fields(candidate: dict, verdict: dict, row: dict) -> tuple[dict, dict, dict]:
    """(candidate-for-save, script, qualification) for ``ideas.save_idea``."""
    concept = candidate.get("concept") or {}
    refs = candidate.get("evidence_refs") or []
    dated = next((r for r in refs if r.get("title")), None)
    for_save = {
        "title": candidate["title"],
        "angle": candidate.get("angle") or candidate.get("premise") or "",
        "audience": (concept.get("audience_problem") or "").strip(),
        # Only what the concept cited: no source means no "why now" claim.
        "why_now": (f"Cited source: {dated['title']}" if dated else ""),
        "hook": candidate.get("hook") or "",
        "promise": (concept.get("viewer_transformation") or concept.get("visible_result") or "").strip(),
        "sources": candidate.get("sources") or [],
        "concept": concept,
    }
    # A recovered concept has no script. Storing a placeholder body here made
    # 64 ideas look "script ready" with an empty narrative (2026-12-06); the
    # idea carries the hook, and `attach_script` writes version 1 once a real
    # script is generated.
    script = {}
    qualification = {
        "state": "exploratory",
        "origin": ORIGIN,
        "candidate_id": str(row["id"]),
        "source_run_id": str(row["run_id"]) if row.get("run_id") else None,
        "defects": verdict.get("defects") or [],
        "concept_score": verdict.get("score"),
        "evidenced": bool(verdict.get("evidenced")),
        "note": "Written by the model during research and recovered as written. "
                "Not evaluated as a recommendation.",
    }
    return for_save, script, qualification


def _topic_row(topic_id: str) -> dict | None:
    with db.session() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT id, slug, name, region, language, channel_id "
                "FROM topics WHERE id = %s", (topic_id,))
            row = cur.fetchone()
    if row is None:
        return None
    return {"id": str(row[0]), "slug": row[1], "name": row[2], "region": row[3],
            "language": row[4],
            "channel_id": str(row[5]) if row[5] else None}


def _context_for(topic_id: str, channel_id: str | None,
                 owner_id: str | None) -> tuple:
    """Evidence, demand signals, creator and sibling titles for one verdict.

    The canonical evaluation reads the same inputs a live run reads; a recovered
    concept is judged on the evidence its topic actually holds, not on nothing.
    """
    from . import intelligence

    return (
        intelligence.evidence_for(topic_id),
        intelligence._signals_for(topic_id, channel_id),
        intelligence._creator_context({"id": owner_id}, channel_id),
        intelligence._existing_titles({"id": owner_id}, channel_id),
        _topic_row(topic_id),
    )


def _verdict(candidate: dict, context: tuple) -> dict:
    """The pipeline's own deterministic assessment of one candidate.

    ``intelligence.assess_candidates`` is the canonical mechanism: it scores the
    editorial dimensions, applies the hard gates and records the creative read.
    It calls no model, so a stored concept can be judged after the fact without
    regenerating or inventing anything.
    """
    from . import intelligence

    records, signals, creator, titles, topic = context
    if topic is None:
        return {}
    assessed = intelligence.assess_candidates(
        [candidate], records, signals, creator, list(titles or []),
        topic=topic, channel_id=topic.get("channel_id"))
    return assessed[0] if assessed else {}


def _with_canonical(provenance: dict, canonical: dict) -> dict:
    """Canonical quality read, with the recovery provenance kept on top."""
    block = dict((canonical.get("qualification") or {}))
    for key in ("state", "origin", "candidate_id", "source_run_id", "note"):
        if provenance.get(key) is not None:
            block[key] = provenance[key]
    return block


_REASSESS_COLUMNS = (
    "i.id, i.topic_id, i.channel_id, i.owner_id, i.title, i.angle, i.audience, "
    "i.why_now, i.hook, i.promise, i.platform, i.sources, i.concept, "
    "i.qualification, i.editorial, t.name, t.region, t.language"
)


def _candidate_from_idea(row: dict) -> dict:
    return {
        "title": row.get("title") or "",
        "angle": row.get("angle") or "",
        "audience": row.get("audience") or "",
        "why_now": row.get("why_now") or "",
        "hook": row.get("hook") or "",
        "promise": row.get("promise") or "",
        "platform": row.get("platform") or "youtube_long",
        "sources": row.get("sources") or [],
        "concept": row.get("concept") or {},
    }


def _refs_from_sources(sources: list, records: list) -> list:
    """Readable citation refs for the URLs an idea kept, from stored evidence."""
    by_url = {}
    for record in records or []:
        url = record.get("source_url") or record.get("url")
        if url:
            by_url[url] = record
    refs = []
    for url in sources or []:
        record = by_url.get(url)
        if record:
            refs.append({"id": record.get("external_id"), "title": record.get("title"),
                         "url": url, "provider": record.get("provider"),
                         "published_at": record.get("published_at"),
                         "summary": record.get("summary")})
    return refs


def reassess_ideas(*, channel_id: str | None = None, limit: int = 25,
                   dry_run: bool = False) -> dict:
    """Give every stored idea the canonical editorial verdict it is missing.

    Recovery used to save ``editorial = {}`` because it had no verdict, so a
    real stored concept read as "unrated" and could never be recommended. The
    canonical assessment is deterministic, so it runs here against the evidence
    the topic actually holds — nothing is regenerated or invented. Creator
    decisions (status, editorial review, rejection reason) are never touched,
    and an idea that already carries a verdict is left alone.
    """
    sql = (
        "SELECT " + _REASSESS_COLUMNS + " FROM video_ideas i "
        "JOIN topics t ON t.id = i.topic_id "
        "WHERE (i.editorial IS NULL OR i.editorial = '{}'::jsonb "
        "       OR i.editorial->>'verdict' IS NULL)")
    params: list = []
    if channel_id:
        sql += " AND i.channel_id = %s"
        params.append(channel_id)
    sql += " ORDER BY i.created_at LIMIT %s"
    params.append(max(1, int(limit)))
    out = {"examined": 0, "reassessed": 0, "skipped": 0, "ideas": [],
           "dry_run": dry_run}
    with db.session() as conn:
        with conn.cursor() as cur:
            cur.execute(sql, tuple(params))
            names = [d.name for d in cur.description]
            rows = [dict(zip(names, r)) for r in cur.fetchall()]
            for row in rows:
                out["examined"] += 1
                topic_id = str(row["topic_id"])
                channel = str(row["channel_id"]) if row.get("channel_id") else None
                owner = str(row["owner_id"]) if row.get("owner_id") else None
                candidate = _candidate_from_idea(row)
                context = _context_for(topic_id, channel, owner)
                candidate["evidence_refs"] = _refs_from_sources(
                    candidate["sources"], context[0])
                canonical = _verdict(candidate, context)
                if not canonical:
                    out["skipped"] += 1
                    continue
                editorial = canonical.get("editorial") or {}
                qualification = _with_canonical(
                    row.get("qualification") or {}, canonical)
                if not dry_run:
                    cur.execute(
                        "UPDATE video_ideas SET editorial = %s, "
                        "qualification = %s, rules_applied = %s, "
                        "updated_at = now() WHERE id = %s",
                        (json.dumps(editorial), json.dumps(qualification),
                         json.dumps(canonical.get("rules_applied") or []),
                         str(row["id"])))
                out["reassessed"] += 1
                out["ideas"].append({"id": str(row["id"]), "title": row.get("title"),
                                     "verdict": editorial.get("verdict")})
        if not dry_run:
            conn.commit()
    return out


def _rows(cur, where: str, params: tuple, include_held: bool = False,
          active_runs_only: bool = False) -> list[dict]:
    cur.execute(
        f"SELECT {_COLUMNS}, t.channel_id, p.user_id, r.status "
        "FROM creative_candidates c "
        "JOIN topics t ON t.id = c.topic_id "
        "LEFT JOIN creator_channels ch ON ch.id = t.channel_id "
        "LEFT JOIN creator_profiles p ON p.id = ch.profile_id "
        "LEFT JOIN research_runs r ON r.id = c.run_id "
        "WHERE c.stage = 'concept' AND NOT c.selected "
        + ("AND c.validation IN ('unvalidated', 'valid') " if include_held
           else "AND c.validation = 'unvalidated' ")
        + ("AND (r.status IS NULL OR r.status NOT IN "
           f"{TERMINAL_RUN_STATUSES}) " if active_runs_only else "")
        + f"AND {where} "
        "ORDER BY c.topic_id, c.rank NULLS LAST, c.created_at",
        params,
    )
    names = ("id", "topic_id", "run_id", "stage", "title", "premise", "archetype", "effort",
             "angle", "hook", "source_ids", "raw", "validation", "selected", "created_at",
             "channel_id", "owner_id", "run_status")
    return [dict(zip(names, r)) for r in cur.fetchall()]


def _norm(title: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", (title or "").lower()).strip()


_STOP = {"the", "a", "an", "your", "you", "why", "how", "what", "when", "it", "its", "is",
         "does", "do", "to", "of", "and", "in", "on", "for", "with", "that", "this"}


def _tokens(title: str) -> set[str]:
    return {w for w in _norm(title).split() if w not in _STOP and len(w) > 1}


def near_duplicate(title: str, seen: list[set[str]], threshold: float = 0.6) -> bool:
    """True when most of the title's content words already head another idea."""
    mine = _tokens(title)
    if not mine:
        return False
    return any(len(mine & other) / max(1, len(mine | other)) >= threshold for other in seen)


def recover(*, channel_id: str | None = None, topic_id: str | None = None,
            run_id: str | None = None, limit: int = DEFAULT_LIMIT,
            dry_run: bool = False, more: bool = False, auto: bool = False) -> dict:
    """Evaluate stored concepts and save the usable ones as exploratory ideas.

    At most ``limit`` ideas are created per topic per call, best concept first,
    so one prolific topic cannot flood a creator's desk. The rest stay stored
    and validated ("held"). A plain call only looks at concepts that have never
    been evaluated, so repeating it changes nothing; ``more=True`` is the
    creator asking for the next held concepts.
    """
    from . import ideas

    limit = max(1, min(int(limit or DEFAULT_LIMIT), MAX_LIMIT))
    where, params = "TRUE", ()
    if run_id:
        where, params = "c.run_id = %s", (run_id,)
    elif topic_id:
        where, params = "c.topic_id = %s", (topic_id,)
    elif channel_id:
        where, params = "t.channel_id = %s", (channel_id,)

    out = {"examined": 0, "created": 0, "already_ideas": 0, "rejected": 0, "held": 0,
           "near_duplicates": 0, "no_channel": 0, "ideas": [], "dry_run": dry_run}
    with db.session() as conn:
        with conn.cursor() as cur:
            rows = _rows(cur, where, params, include_held=more,
                         active_runs_only=auto)
            by_topic: dict[str, list[tuple[dict, dict, dict]]] = {}
            for row in rows:
                out["examined"] += 1
                candidate = rebuild(row)
                verdict = evaluate(candidate)
                if verdict["state"] == "rejected":
                    out["rejected"] += 1
                    if not dry_run:
                        cur.execute(
                            "UPDATE creative_candidates SET validation = 'rejected', "
                            "validation_reason = %s WHERE id = %s",
                            (verdict["reason"][:200], row["id"]))
                    continue
                if not row.get("channel_id") or not row.get("owner_id"):
                    # No channel means no owner to show it to: validated, never guessed.
                    out["no_channel"] += 1
                    if not dry_run:
                        cur.execute(
                            "UPDATE creative_candidates SET validation = 'valid', "
                            "validation_reason = 'no channel to deliver to' WHERE id = %s",
                            (row["id"],))
                    continue
                by_topic.setdefault(str(row["topic_id"]), []).append((row, candidate, verdict))

            for topic, items in by_topic.items():
                # Fewest defects first, then the most developed concept.
                items.sort(key=lambda it: (len(it[2]["defects"]), -int(it[2]["score"] or 0)))
                cur.execute("SELECT title FROM video_ideas WHERE topic_id = %s", (topic,))
                existing = [r[0] for r in cur.fetchall()]
                first = items[0][0]
                context = _context_for(topic, first.get("channel_id"), first.get("owner_id"))
                room = limit
                if auto:
                    cur.execute(
                        "SELECT count(*) FROM video_ideas WHERE topic_id = %s "
                        "AND status = 'candidate' AND qualification->>'origin' = %s",
                        (topic, ORIGIN))
                    room = max(0, min(limit, MAX_UNDECIDED_PER_TOPIC - int(cur.fetchone()[0])))
                seen = {_norm(t) for t in existing}
                seen_tokens = [_tokens(t) for t in existing]
                made = 0
                for row, candidate, verdict in items:
                    note = "; ".join(verdict["defects"])[:200] or None
                    key = _norm(candidate["title"])
                    if key in seen:
                        out["already_ideas"] += 1
                        if not dry_run:
                            cur.execute(
                                "UPDATE creative_candidates SET validation = 'valid', "
                                "validation_reason = 'already an idea', selected = TRUE "
                                "WHERE id = %s", (row["id"],))
                        continue
                    if near_duplicate(candidate["title"], seen_tokens):
                        out["near_duplicates"] += 1
                        if not dry_run:
                            cur.execute(
                                "UPDATE creative_candidates SET validation = 'rejected', "
                                "validation_reason = 'near duplicate of an existing idea' "
                                "WHERE id = %s", (row["id"],))
                        continue
                    if made >= room:
                        out["held"] += 1
                        if not dry_run:
                            cur.execute(
                                "UPDATE creative_candidates SET validation = 'valid', "
                                "validation_reason = %s WHERE id = %s", (note, row["id"]))
                        continue
                    seen.add(key)
                    seen_tokens.append(_tokens(candidate["title"]))
                    made += 1
                    if dry_run:
                        out["created"] += 1
                        out["ideas"].append({"id": None, "title": candidate["title"],
                                             "defects": verdict["defects"]})
                        continue
                    for_save, script, qualification = idea_fields(candidate, verdict, row)
                    canonical = _verdict(candidate, context)
                    idea_id, created = ideas.save_idea(
                        cur, topic_id=topic, run_id=row.get("run_id"), candidate=for_save,
                        script=script, claims=[],
                        editorial=canonical.get("editorial") or {},
                        rules_applied=canonical.get("rules_applied") or [],
                        owner_id=str(row["owner_id"]), channel_id=str(row["channel_id"]),
                        qualification=_with_canonical(qualification, canonical),
                        concept=for_save["concept"])
                    cur.execute(
                        "UPDATE creative_candidates SET validation = 'valid', "
                        "validation_reason = %s, selected = TRUE WHERE id = %s",
                        (note, row["id"]))
                    if created and idea_id:
                        cur.execute(
                            "UPDATE video_ideas SET script_state = 'none' WHERE id = %s",
                            (idea_id,))
                        out["created"] += 1
                        out["ideas"].append({"id": idea_id, "title": candidate["title"],
                                             "defects": verdict["defects"]})
                    else:
                        out["already_ideas"] += 1
        if not dry_run:
            conn.commit()
    return out


def _run_mode(run_id: str) -> str | None:
    """Best-effort mode lookup. Never raises — unit fixtures use non-uuid labels."""
    import uuid

    try:
        uuid.UUID(str(run_id))
    except (ValueError, TypeError, AttributeError):
        return None
    try:
        rows = db.read("SELECT mode FROM research_runs WHERE id = %s", (str(run_id),))
    except Exception:  # noqa: BLE001 - delivery path must stay closed
        return None
    if not rows or rows[0][0] is None:
        return None
    return str(rows[0][0])


def auto_deliver_enabled(mode: str | None) -> bool:
    """Whether a finished run may mint exploratory ideas from stored concepts.

    Script-first missions (standard, complete, deep, autonomous) keep the
    private premise/concept pool in ``creative_candidates``; only Quick still
    auto-delivers when nothing qualified for a creator-facing row.
    """
    return intelligence.normalise_mode(mode or "standard") == "quick"


def deliver_for_run(run_id: str | None, mode: str | None = None) -> dict | None:
    """Called when a run ends: whatever it wrote reaches the creator. Never raises.

    The result carries ``pending``: concepts the run stored that were not
    delivered, so the run can say recovery is still waiting rather than reading
    as the whole delivery. Pass ``mode`` when the caller already knows it so
    unit fixtures and interrupted DBs never open a lookup.
    """
    if not run_id:
        return None
    try:
        pending = pending_for_run(run_id)
        resolved = mode if mode is not None else _run_mode(str(run_id))
        if not auto_deliver_enabled(resolved):
            return {"created": 0, "skipped": "script_first", "pending": pending}
        out = recover(run_id=str(run_id)) or {}
        out["pending"] = pending_for_run(run_id)
        return out
    except Exception:  # noqa: BLE001 - delivery must never fail the run that called it
        return None


def pending_for_run(run_id: str | None) -> int:
    """Stored concepts a run never delivered, so a finished run can say honestly
    that recovery is still pending instead of reading as the whole delivery."""
    if not run_id:
        return 0
    import uuid

    try:
        uuid.UUID(str(run_id))
    except (ValueError, TypeError, AttributeError):
        # Callers in tests and older rows use a non-uuid label; there is nothing
        # to count rather than an error to raise.
        return 0
    rows = db.read(
        "SELECT count(*) FROM creative_candidates WHERE run_id = %s AND stage = 'concept' "
        "AND NOT selected AND validation <> 'rejected'", (str(run_id),))
    return int((rows or [(0,)])[0][0] or 0)


def pending_counts(channel_id: str | None = None) -> dict:
    """Stored concepts that have not been delivered, for the dashboards.

    Only concepts with a channel *and* an owner count: a stored concept whose
    topic has no channel can never reach a creator, and counting it kept the
    "waiting" number permanently inflated.
    """
    sql = ("SELECT count(*) FILTER (WHERE NOT c.selected AND c.validation <> 'rejected'), "
           "count(*) FILTER (WHERE c.selected), count(*) FILTER (WHERE c.validation = 'rejected') "
           "FROM creative_candidates c JOIN topics t ON t.id = c.topic_id "
           "JOIN creator_channels ch ON ch.id = t.channel_id "
           "JOIN creator_profiles p ON p.id = ch.profile_id "
           "WHERE c.stage = 'concept'")
    params: tuple = ()
    if channel_id:
        sql += " AND t.channel_id = %s"
        params = (channel_id,)
    rows = db.read(sql, params) or [(0, 0, 0)]
    return {"waiting": int(rows[0][0] or 0), "delivered": int(rows[0][1] or 0),
            "rejected": int(rows[0][2] or 0)}


def _load_candidate_ideas(channel_id: str | None = None,
                          topic_id: str | None = None,
                          limit: int = 25) -> list[dict]:
    """Stored candidate ideas with their concept and qualification, newest first."""
    sql = ("SELECT " + _REASSESS_COLUMNS + " FROM video_ideas i "
           "JOIN topics t ON t.id = i.topic_id WHERE i.status = 'candidate'")
    params: list = []
    if topic_id:
        sql += " AND i.topic_id = %s"
        params.append(topic_id)
    elif channel_id:
        sql += " AND i.channel_id = %s"
        params.append(channel_id)
    sql += " ORDER BY i.created_at DESC LIMIT %s"
    params.append(max(1, int(limit)))
    with db.session() as conn:
        with conn.cursor() as cur:
            cur.execute(sql, tuple(params))
            names = [d.name for d in cur.description]
            return [dict(zip(names, r)) for r in cur.fetchall()]


def _similarity(a: dict, b: dict) -> float:
    from . import creative

    sim = creative.concept_similarity(a, b)
    return float(sim.get("similarity") or 0) if isinstance(sim, dict) else float(sim or 0)


def pick_mechanisms(assessed: list[dict], limit: int = 3) -> list[dict]:
    """The strongest concept from each distinct creative mechanism.

    Duplicates are clustered by ``creative.concept_similarity`` so three near-
    copies of one idea cannot fill the whole development slot.
    """
    from . import creative

    picked: list[dict] = []
    for candidate in sorted(
        assessed,
        key=lambda c: (c.get("editorial") or {}).get("score") or 0,
        reverse=True,
    ):
        if any(_similarity(candidate, other) >= creative.SAME_DIRECTION
               for other in picked):
            continue
        picked.append(candidate)
        if len(picked) >= max(1, int(limit)):
            break
    return picked


def develop_ideas(*, channel_id: str | None = None, topic_id: str | None = None,
                  limit: int = 3, dry_run: bool = False) -> dict:
    """Develop the strongest stored concepts: cluster, refine once, reassess.

    This is the recovery path for concepts that were stored before the three-tier
    calibration. It never regenerates a batch: the strongest distinct mechanisms
    are rewritten once with the exact fixes the deterministic critic named, then
    reassessed. Only a concept that clears every hard gate and every repairable
    weakness is selected, and a selected concept is queued for a script write at
    once. Creator decisions (status, review) are never changed.
    """
    from . import calibration, ideas, intelligence

    rows = _load_candidate_ideas(channel_id, topic_id)
    out = {"examined": 0, "hard_blocked": 0, "promising": 0, "refined": 0,
           "selected": 0, "queued": 0, "ideas": [], "dry_run": dry_run}
    by_topic: dict[str, list[dict]] = {}
    for row in rows:
        by_topic.setdefault(str(row["topic_id"]), []).append(row)
    for topic_id, group in by_topic.items():
        topic = _topic_row(topic_id)
        if topic is None:
            continue
        first = group[0] or {}
        context = _context_for(topic_id, first.get("channel_id"), first.get("owner_id"))
        assessed: list[tuple[dict, dict]] = []
        for row in group:
            out["examined"] += 1
            candidate = _candidate_from_idea(row)
            candidate["evidence_refs"] = _refs_from_sources(
                candidate["sources"], context[0])
            canonical = _verdict(candidate, context)
            if not canonical:
                continue
            hard = calibration.hard_blockers(canonical)
            if hard["gates"] or hard["defects"]:
                out["hard_blocked"] += 1
                continue
            assessed.append((row, canonical))
        out["promising"] += len(assessed)
        if not assessed:
            continue
        picked = pick_mechanisms([c for _r, c in assessed], limit)
        owner = str((assessed[0][0] or {}).get("owner_id") or "")
        result = intelligence.refine_candidates(
            {"id": owner}, topic, picked, context[0],
            creator=intelligence._creator_context({"id": owner}, topic.get("channel_id")),
            limit=limit, existing_titles=[r.get("title") or "" for r, _c in assessed],
        )
        out["refined"] += int(result["stats"].get("refined") or 0)
        by_source = {c.get("title"): r for r, c in assessed}
        for refined in result["candidates"]:
            row = by_source.get(refined.get("_source_title"))
            if row is None:
                continue
            selectable = calibration.selectable(refined)
            if selectable:
                out["selected"] += 1
            if dry_run:
                out["ideas"].append({
                    "id": str(row["id"]), "title": refined.get("title"),
                    "selectable": selectable,
                    "plan": refined.get("refinement_plan") or [],
                })
                continue
            if not selectable:
                # Only a genuinely strong developed version replaces the stored
                # concept; a rewrite that still carries a weakness is reported,
                # never silently swapped in.
                out["ideas"].append({
                    "id": str(row["id"]), "title": refined.get("title"),
                    "selectable": False,
                    "plan": refined.get("refinement_plan") or [],
                })
                continue
            qualification = _with_canonical(
                row.get("qualification") or {}, refined)
            qualification["refined"] = True
            qualification["refinement_plan"] = refined.get("refinement_plan") or []
            with db.session() as conn:
                with conn.cursor() as cur:
                    cur.execute(
                        "UPDATE video_ideas SET title=%s, angle=%s, hook=%s, "
                        "promise=%s, concept=%s, editorial=%s, qualification=%s, "
                        "updated_at=now() WHERE id=%s",
                        (refined.get("title"), refined.get("angle"),
                         refined.get("hook"), refined.get("promise"),
                         json.dumps(refined.get("concept") or {}),
                         json.dumps(refined.get("editorial") or {}),
                         json.dumps(qualification), str(row["id"])),
                    )
                    _set_generating(cur, str(row["id"]), str(row["owner_id"]))
            if selectable:
                out["queued"] += 1
            out["ideas"].append({
                "id": str(row["id"]), "title": refined.get("title"),
                "selectable": selectable,
                "plan": refined.get("refinement_plan") or [],
            })
    return out


def _set_generating(cur, idea_id: str, owner_id: str) -> None:
    """Mark a selected idea generating and queue its durable script write."""
    from . import ideas

    if not owner_id:
        return
    try:
        ideas._set_script_state(cur, idea_id, "generating")
        cur.execute(
            "SELECT count(*) FROM jobs WHERE payload->>'idea_id' = %s AND kind = %s",
            (idea_id, research_worker_kind()))
        generation = int(cur.fetchone()[0])
        ideas.enqueue_script_job(cur, idea_id, owner_id, generation, "new")
    except Exception:  # noqa: BLE001 - a queue failure must not lose the refinement
        pass


def research_worker_kind() -> str:
    from . import research_worker

    return research_worker.KIND_SCRIPT


@router.get("/me/channels/{channel_id}/candidates/recovery")
def channel_recovery_status(channel_id: str, request: Request):
    from .creators import _owned_channel_id

    user = current_user(request)
    return pending_counts(_owned_channel_id(user, channel_id))


@router.post("/me/channels/{channel_id}/candidates/recover")
def channel_recover(channel_id: str, request: Request, payload: dict | None = None):
    """Turn this channel's stored concepts into exploratory ideas. Owner only."""
    from .creators import _owned_channel_id

    user = current_user(request)
    owned = _owned_channel_id(user, channel_id)
    body = payload or {}
    result = recover(channel_id=owned, limit=body.get("limit") or DEFAULT_LIMIT,
                     more=bool(body.get("more")))
    try:
        from . import dashboard

        dashboard.invalidate(str(user["id"]))
    except Exception:  # noqa: BLE001
        pass
    return result


@router.get("/admin/candidates/recovery")
def admin_recovery_status(request: Request):
    require_admin(request)
    return pending_counts()


@router.post("/admin/candidates/recover")
def admin_recover(request: Request, payload: dict | None = None):
    """Recover every channel's stored concepts for their own owners. Admin only."""
    require_admin(request)
    body = payload or {}
    if body.get("limit") is not None and not isinstance(body.get("limit"), int):
        raise HTTPException(422, "limit must be a number")
    return recover(limit=body.get("limit") or DEFAULT_LIMIT, dry_run=bool(body.get("dry_run")),
                   more=bool(body.get("more")))


@router.post("/admin/ideas/develop")
def auto_develop(*, limit: int = 1) -> dict:
    """One flagship per maintenance pass: develop and script the best concept.

    Selection stays with :func:`develop_ideas`, which only queues a script for a
    concept that clears every gate, so this can never manufacture a video out of
    a weak idea. Topics with a script queued, running or already generating are
    skipped, so one creator never gets a second video started while the first is
    in flight, and a pass stops at the first queue it makes.
    """
    from . import ideas as _ideas

    try:
        rows = _load_candidate_ideas(None, None)
    except Exception:  # noqa: BLE001 - a read failure is an empty pass
        return {"examined": 0, "selected": 0, "queued": 0, "busy_topics": 0}
    busy: set[str] = set()
    try:
        busy_rows = db.read(
            "SELECT DISTINCT i.topic_id::text FROM video_ideas i WHERE "
            "i.script_state = 'generating' OR EXISTS ("
            "  SELECT 1 FROM jobs j WHERE j.payload->>'idea_id' = i.id::text "
            "  AND j.kind = %s AND j.state IN ('queued', 'running'))",
            (_ideas._script_job_kind(),),
        ) or []
        busy = {str(r[0]) for r in busy_rows}
    except Exception:  # noqa: BLE001 - without the list we simply do not skip
        busy = set()
    topics: list[str] = []
    for row in rows:
        tid = str(row.get("topic_id"))
        if tid and tid not in topics:
            topics.append(tid)
    out = {"examined": 0, "selected": 0, "queued": 0, "busy_topics": len(busy)}
    for topic_id in topics:
        if topic_id in busy:
            continue
        result = develop_ideas(topic_id=topic_id, limit=max(1, int(limit)))
        out["examined"] += int(result.get("examined") or 0)
        out["selected"] += int(result.get("selected") or 0)
        out["queued"] += int(result.get("queued") or 0)
        if result.get("queued"):
            break                       # one new video per pass
    return out


def admin_develop_ideas(request: Request, payload: dict | None = None):
    """Develop the strongest stored concepts: cluster, refine once, reassess.

    Admin only, and deliberately not part of the minute sweep: it spends one
    bounded model pass per concept, so it runs in a dedicated inference window.
    """
    require_admin(request)
    body = payload or {}
    if body.get("limit") is not None and not isinstance(body.get("limit"), int):
        raise HTTPException(422, "limit must be a number")
    return develop_ideas(limit=body.get("limit") or 3,
                         topic_id=body.get("topic_id"),
                         dry_run=bool(body.get("dry_run")))
