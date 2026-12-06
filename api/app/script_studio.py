"""Script Studio: bounded, evidence-grounded edits to an idea's script.

Every action that needs the model runs in a background thread under its own
hard deadline (stamped on the device job through ``set_research_deadline``),
so the request returns at once and the page follows the work live:

    improve-hook   3-5 alternative hooks, saved as a new version under
                   ``script["alternative_hooks"]``. The current hook is never
                   replaced until the creator picks one (``apply-hook``).
    rewrite-beat   one beat's narration rewritten; other beats untouched.
    verify-claims  the existing claim extraction and deterministic validation
                   re-run over the current script against stored evidence.

"Complete script" is the existing ``POST /ideas/{id}/regenerate``; it is not
duplicated here.

The per-idea status lives under ``video_ideas.editorial -> 'studio'`` (an
existing jsonb column, so no migration is needed). One action at a time per
idea: a second one is refused with 409. A thread always records how it ended;
a thread that died with its process is reported failed once its deadline has
passed (read-repair here, and ``fail_stranded_studio`` for a periodic sweep).
"""
from __future__ import annotations

import datetime
import json
import re
import threading
import time
import uuid

from fastapi import APIRouter, HTTPException, Request

from . import claims as claim_plan
from . import creative, db, ideas, scripts
from .ai import run_ai, set_research_deadline, set_wait_callback
from .config import settings
from .users import audit, current_user

router = APIRouter()

# Hard ceiling for one studio action, end to end (queueing on the paired
# computer included). The device stops generating at the same moment.
STUDIO_DEADLINE_SECONDS = 180
# After the deadline, a "running" marker with no thread behind it is stale.
STALE_GRACE_SECONDS = 30
ACTIONS = ("improve_hook", "rewrite_beat", "verify_claims")
ACTION_LABELS = {
    "improve_hook": "Improve hook",
    "rewrite_beat": "Rewrite beat",
    "verify_claims": "Verify claims",
}
MAX_HOOKS = 5
MAX_INSTRUCTION = 300

class StudioFailure(Exception):
    """A plain-language reason the action produced nothing."""


# --- prompts ---------------------------------------------------------------

# The same anti-fabrication contract as scripts.SYSTEM / NARRATION_SYSTEM and
# the creative critic: facts only from the validated list, never an invented
# experience, result, number, date, quote, person or source.
HOOK_SYSTEM = (
    "You are a senior video producer writing alternative opening hooks for a "
    "script that already exists. A hook is the first one or two sentences the "
    "creator says on camera. Factual statements may ONLY come from the "
    "supplied validated facts; list the fact ids each hook relies on in "
    "fact_ids. Never invent a personal experience, a test the creator has not "
    "run, a result, a statistic, a number, a date, a quote, a named person or "
    "a source. A hook may pose a question, name the viewer's problem or "
    "promise what the video shows without stating any fact. Every hook must "
    "stay true to what the script actually delivers. Return JSON only."
)

HOOK_SCHEMA = {
    "type": "object",
    "properties": {
        "hooks": {
            "type": "array", "minItems": 1, "maxItems": 8,
            "items": {
                "type": "object",
                "properties": {
                    "text": {"type": "string", "minLength": 8, "maxLength": 400},
                    "approach": {"type": "string"},
                    "fact_ids": {"type": "array", "items": {"type": "string"}},
                },
                "required": ["text"],
            },
        },
    },
    "required": ["hooks"],
}

BEAT_SYSTEM = (
    "You are a senior video producer rewriting ONE beat of a finished script: "
    "the words the creator will say on camera. Write `sentences`, one spoken "
    "line per array item, 8 to 18 words, one idea, the way the creator would "
    "say it. Not a paragraph. No camera or edit notes in the lines. Keep the "
    "beat's purpose and its place in the video. Do not greet the viewer again "
    "or repeat other beats. Factual statements may ONLY come from the "
    "validated facts: never add a number, date, quote, named person or source "
    "that is not in them, and never invent a personal experience or a result "
    "the creator has not produced. List the fact ids you used in fact_ids. "
    "Return JSON only."
)

BEAT_SCHEMA = {
    "type": "object",
    "properties": {
        "sentences": {
            "type": "array", "minItems": 2, "maxItems": 20,
            "items": {"type": "string", "minLength": 1},
        },
        "fact_ids": {"type": "array", "items": {"type": "string"}},
    },
    "required": ["sentences"],
}


# --- deterministic grounding checks -----------------------------------------

# A first-person past act or found result: "I tested", "we found", "my export
# broke". Only honest when the concept says the creator actually did it.
_PERSONAL_OUTCOME = re.compile(
    r"\b(i|we|my|our)\b.{0,40}\b(tried|tested|timed|measured|built|broke|"
    r"fixed|compared|ran|caught|proved|disproved|won|lost|saved|cut|doubled|"
    r"halved|found|discovered|spent|earned|switched|replaced|migrated|"
    r"rebuilt|shipped|launched)\b",
    re.I,
)
_QUOTE = re.compile(r"[“\"]([^”\"]{12,})[”\"]")


def _norm(text: str) -> str:
    return " ".join((text or "").lower().split())


def fabrication_reason(text: str, covered: list[str],
                       outcome_supported: bool = False) -> str | None:
    """Why ``text`` asserts something the evidence does not contain, or None.

    Deterministic and conservative, like ``claims.detect_uncited_specifics``,
    but without its framing-word exemption: a hook that starts with "But" may
    still not carry an invented number.
    """
    corpus = " ".join(covered)
    lowered = corpus.lower()
    if not outcome_supported and _PERSONAL_OUTCOME.search(text or ""):
        return "states a personal test or result the creator has not confirmed"
    numbers = scripts._numbers(text)
    if numbers and not numbers & scripts._numbers(corpus):
        return "contains a number that is not in the evidence"
    years = set(scripts._YEAR.findall(text or ""))
    if years and not years & set(scripts._YEAR.findall(corpus)):
        return "contains a date that is not in the evidence"
    for entity in claim_plan._ENTITY.findall(text or ""):
        if entity.lower() not in lowered:
            return f"names “{entity}”, which is not in the evidence"
    for quoted in _QUOTE.findall(text or ""):
        if _norm(quoted) not in _norm(corpus):
            return "quotes words that are not in the evidence"
    return None


# --- storage: editorial -> 'studio' -----------------------------------------

def _now_iso() -> str:
    return datetime.datetime.now(datetime.timezone.utc).isoformat()


_OBJ = ("CASE WHEN jsonb_typeof(v.editorial) = 'object' THEN v.editorial "
        "ELSE '{}'::jsonb END")


def _claim_slot(idea_id: str, entry: dict) -> tuple[bool, dict | None, str | None]:
    """Atomically mark this idea busy with ``entry``.

    Returns (claimed, current studio, script_state). Refused while another
    studio action is inside its deadline, or while a complete script is being
    written (both would race for the next version number).
    """
    with db.session() as conn:
        with conn.cursor() as cur:
            cur.execute(
                f"UPDATE video_ideas v SET editorial = {_OBJ} || "
                "jsonb_build_object('studio', %s::jsonb) "
                "WHERE v.id = %s "
                "AND NOT (COALESCE(v.editorial->'studio'->>'state', '') = 'running' "
                "  AND COALESCE((v.editorial->'studio'->>'deadline_epoch')::float8, 0) "
                "      + %s > extract(epoch from now())) "
                "AND COALESCE(to_jsonb(v)->>'script_state', '') <> 'generating' "
                "RETURNING v.id",
                (json.dumps(entry), idea_id, STALE_GRACE_SECONDS),
            )
            if cur.fetchone() is not None:
                return True, entry, None
            cur.execute(
                "SELECT v.editorial->'studio', to_jsonb(v)->>'script_state' "
                "FROM video_ideas v WHERE v.id = %s",
                (idea_id,),
            )
            row = cur.fetchone()
    if row is None:
        raise HTTPException(404, "idea not found")
    return False, row[0], row[1]


def _update_studio(idea_id: str, token: str, fields: dict) -> bool:
    """Merge ``fields`` into this action's status. A superseded action (its
    token replaced by a newer one) can never overwrite the newer status."""
    with db.session() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "UPDATE video_ideas v SET editorial = jsonb_set("
                f"{_OBJ}, '{{studio}}', "
                "COALESCE(v.editorial->'studio', '{}'::jsonb) || %s::jsonb, true) "
                "WHERE v.id = %s AND (v.editorial->'studio'->>'token' = %s "
                # A requalify/deepen rewrites `editorial` whole; the action
                # still reports how it ended instead of vanishing.
                "  OR v.editorial->'studio' IS NULL) "
                "RETURNING v.id",
                (json.dumps(fields), idea_id, token),
            )
            return cur.fetchone() is not None


def _studio_row(idea_id: str) -> tuple:
    """(studio, script_state, script_error, script_updated_at epoch)."""
    rows = db.read(
        "SELECT v.editorial->'studio', to_jsonb(v)->>'script_state', "
        "to_jsonb(v)->>'script_error', "
        "extract(epoch from (to_jsonb(v)->>'script_updated_at')::timestamptz) "
        "FROM video_ideas v WHERE v.id = %s",
        (idea_id,),
    )
    if not rows:
        return None, None, None, None
    return rows[0][0], rows[0][1], rows[0][2], rows[0][3]


STRANDED_REASON = (
    "the action stopped without reporting back (the server restarted or the "
    "work ran past its {seconds} s limit); nothing was saved, try again"
)


def is_stranded(studio: dict | None, now: float | None = None) -> bool:
    if not studio or studio.get("state") != "running":
        return False
    deadline = float(studio.get("deadline_epoch") or 0)
    return (now or time.time()) > deadline + STALE_GRACE_SECONDS


def fail_stranded_studio() -> int:
    """Fail every studio marker still "running" past its deadline. Never raises.

    Safe to call from the periodic research sweep; the status read below also
    repairs the one idea it is asked about.
    """
    try:
        with db.session() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "UPDATE video_ideas v SET editorial = jsonb_set(v.editorial, "
                    "'{studio}', (v.editorial->'studio') || jsonb_build_object("
                    "'state', 'failed', 'error', %s::text, 'finished_at', now())) "
                    "WHERE v.editorial->'studio'->>'state' = 'running' "
                    "AND COALESCE((v.editorial->'studio'->>'deadline_epoch')::float8, 0) "
                    "    + %s < extract(epoch from now())",
                    (STRANDED_REASON.format(seconds=STUDIO_DEADLINE_SECONDS),
                     STALE_GRACE_SECONDS),
                )
                return cur.rowcount
    except Exception:  # noqa: BLE001 - a sweep is best effort
        return 0


# --- inference job tracking ---------------------------------------------------

def _find_job(user_id: str, kind: str, since_epoch: float,
              key: str | None = None) -> str | None:
    """The device job this action created. Exact by idempotency key when the
    prompt is ours, otherwise the newest job of this kind for this user."""
    if key:
        rows = db.read(
            "SELECT id FROM jobs WHERE idempotency_key = %s AND user_id = %s",
            (key, user_id),
        )
        if rows:
            return str(rows[0][0])
    rows = db.read(
        "SELECT id FROM jobs WHERE user_id = %s AND payload->>'kind' = %s "
        "AND updated_at >= to_timestamp(%s) ORDER BY updated_at DESC LIMIT 1",
        (user_id, kind, since_epoch - 2),
    )
    return str(rows[0][0]) if rows else None


class _JobTracker:
    """Wait callback for ``run_ai``: records the job id on the studio status
    the first time the call polls, so the page can attach the live view."""

    def __init__(self, idea_id: str, token: str, user_id: str):
        self.idea_id, self.token, self.user_id = idea_id, token, user_id
        self.kind: str | None = None
        self.key: str | None = None
        self.since = time.time()
        self.job_id: str | None = None

    def expect(self, kind: str, key: str | None = None) -> None:
        self.kind, self.key, self.since, self.job_id = kind, key, time.time(), None

    def __call__(self, _elapsed: int) -> None:
        if self.job_id or not self.kind:
            return
        try:
            job_id = _find_job(self.user_id, self.kind, self.since, self.key)
        except Exception:  # noqa: BLE001 - tracking never breaks the action
            return
        if job_id:
            self.job_id = job_id
            try:
                _update_studio(self.idea_id, self.token,
                               {"job_id": job_id, "stage": "model_running"})
            except Exception:  # noqa: BLE001
                pass

    def resolve(self) -> str | None:
        """After the call: a job answered instantly never polled."""
        if not self.job_id and self.kind:
            self(0)
        return self.job_id


def _job_state(job_id: str | None) -> tuple[str | None, str | None]:
    if not job_id:
        return None, None
    try:
        rows = db.read("SELECT state, error FROM jobs WHERE id = %s", (job_id,))
    except Exception:  # noqa: BLE001
        return None, None
    return (rows[0][0], rows[0][1]) if rows else (None, None)


def _no_answer_reason(what: str, job_id: str | None, deadline: float) -> str:
    """A plain explanation of why the model gave nothing usable."""
    state, error = _job_state(job_id)
    if state == "queued":
        return (f"no paired computer picked up the {what} request within "
                f"{STUDIO_DEADLINE_SECONDS} s; check that the ClipDesk worker "
                "is running and try again")
    if state == "running":
        return (f"the model on your computer was still writing the {what} when "
                f"the {STUDIO_DEADLINE_SECONDS} s limit was reached")
    if state == "failed":
        return f"the {what} job failed on your computer: {(error or 'no reason given')[:200]}"
    if time.time() >= deadline - 1:
        return f"the {what} did not finish within {STUDIO_DEADLINE_SECONDS} s"
    return (f"the model returned no valid {what} (its answer did not match the "
            "required format)")


# --- context ----------------------------------------------------------------

def _context(idea: dict) -> dict:
    """Topic, ranked evidence (same e-ids as generation) and validated facts."""
    from . import intelligence  # late: intelligence imports ideas

    topic_id = idea.get("topic_id")
    if not topic_id:
        raise StudioFailure("this idea has no stored evidence to work from")
    rows = db.read(
        "SELECT id, slug, name, region, language FROM topics WHERE id = %s",
        (topic_id,),
    )
    if not rows:
        raise StudioFailure("the idea's topic no longer exists")
    r = rows[0]
    topic = {"id": str(r[0]), "slug": r[1], "name": r[2], "region": r[3],
             "language": r[4]}
    records = intelligence.rank_evidence(topic, ideas._records_for_topic(topic["id"]))
    if not records:
        raise StudioFailure("no stored evidence is left for this idea's topic")
    labelled = scripts._labelled(records)
    facts = [
        {"id": f"f{i + 1}", "text": c.get("text"),
         "source_ids": c.get("source_ids") or []}
        for i, c in enumerate(
            c for c in (idea.get("claims") or [])
            if c.get("status") in ("SUPPORTED", "PARTIALLY_SUPPORTED")
            and c.get("source_ids")
        )
    ]
    script = idea.get("script") or {}
    covered = [f"{x.get('title') or ''} {x.get('summary') or ''}" for x in labelled]
    covered += [f.get("text") or "" for f in facts]
    covered += [idea.get("title") or "", script.get("title") or "",
                script.get("hook") or "", script.get("payoff") or ""]
    covered += [(b or {}).get("narration") or "" for b in script.get("narrative") or []]
    concept = idea.get("concept") or {}
    return {
        "topic": topic, "records": records, "labelled": labelled,
        "facts": facts, "covered": covered,
        "outcome_supported": concept.get("experiment_status") in creative.OUTCOME_SUPPORTED,
    }


def _prompt_facts(facts: list[dict]) -> str:
    if not facts:
        return ("VALIDATED FACTS: none. Write framing only; state no specific "
                "fact, number, date or name.")
    return ("VALIDATED FACTS — the only factual statements you may use:\n"
            + json.dumps([{"id": f["id"], "text": f["text"]} for f in facts],
                         ensure_ascii=False))


def _with_claims(idea: dict, script: dict) -> dict:
    # Claim validation belongs to the idea, as in ideas.patch_idea.
    return {**script, "claims": idea.get("claims") or []}


def _store(idea: dict, script: dict, user_id: str, note: str,
           extra_sql: tuple[str, tuple] | None = None) -> int:
    with db.session() as conn:
        with conn.cursor() as cur:
            version = ideas._store_version(cur, idea, script, user_id, note)
            if extra_sql:
                cur.execute(*extra_sql)
    return version


# --- actions ------------------------------------------------------------------

def improve_hook(user: dict, idea: dict, params: dict, ctx: dict,
                 tracker: _JobTracker, deadline: float) -> dict:
    script = dict(idea.get("script") or {})
    beats = [(b or {}).get("beat") for b in script.get("narrative") or []]
    concept = idea.get("concept") or {}
    outcome_note = "" if ctx["outcome_supported"] else (
        "The demonstration has NOT been run yet: never state its outcome.\n")
    prompt = (
        f"Title: {idea.get('title')}\n"
        f"Angle: {script.get('angle') or idea.get('angle')}\n"
        f"Audience: {script.get('audience') or idea.get('audience')}\n"
        f"What the video delivers (payoff): {script.get('payoff') or idea.get('promise')}\n"
        f"Demonstration planned: {concept.get('demonstration') or 'unspecified'}\n"
        f"{outcome_note}"
        f"Beats of the script: {json.dumps(beats, ensure_ascii=False)}\n"
        f"Current hook (do not repeat it): {script.get('hook')}\n\n"
        + _prompt_facts(ctx["facts"])
        + "\n\nWrite 5 alternative hooks, each a different approach (a question, "
        "the viewer's problem, the stakes, a contrast, the promise). At most two "
        "sentences and 40 words each. Give `approach` in two or three words."
    )
    model = settings.script_model or None
    from .remote_inference import _key

    tracker.expect("studio_hooks", _key(user["id"], "studio_hooks", model,
                                        HOOK_SYSTEM, prompt, HOOK_SCHEMA))
    result, fallback = run_ai(user, "research", "studio_hooks", HOOK_SYSTEM,
                              prompt, HOOK_SCHEMA, model=model)
    job_id = tracker.resolve()
    if fallback or not result:
        raise StudioFailure(_no_answer_reason("hooks", job_id, deadline))
    known_facts = {f["id"] for f in ctx["facts"]}
    current = _norm(script.get("hook") or "")
    kept, dropped, seen = [], [], {current}
    for raw in result.get("hooks") or []:
        text = " ".join(str(raw.get("text") or "").split())
        if not text or _norm(text) in seen:
            continue
        seen.add(_norm(text))
        reason = fabrication_reason(text, ctx["covered"], ctx["outcome_supported"])
        if reason:
            dropped.append({"text": text, "reason": reason})
            continue
        kept.append({
            "text": text, "approach": str(raw.get("approach") or "")[:40],
            "fact_ids": [i for i in raw.get("fact_ids") or [] if i in known_facts],
        })
    kept = kept[:MAX_HOOKS]
    if not kept:
        raise StudioFailure(
            "every hook the model wrote stated something the evidence does not "
            "support, so none was saved"
            + (f" (e.g. {dropped[0]['reason']})" if dropped else "")
        )
    if time.time() > deadline + STALE_GRACE_SECONDS:
        raise StudioFailure("the hooks arrived after the deadline; nothing was saved")
    new_script = {
        **script,
        "alternative_hooks": [h["text"] for h in kept],
        "alternative_hooks_grounding": kept,
    }
    version = _store(idea, _with_claims(idea, new_script), user["id"],
                     "studio: alternative hooks")
    return {"version": version, "hooks": kept, "dropped": dropped,
            "current_hook": script.get("hook")}


def rewrite_beat(user: dict, idea: dict, params: dict, ctx: dict,
                 tracker: _JobTracker, deadline: float) -> dict:
    script = dict(idea.get("script") or {})
    beats = [dict(b) for b in script.get("narrative") or []]
    index = int(params["beat_index"])
    instruction = params.get("instruction") or ""
    target = beats[index]
    old = target.get("narration") or ""
    previous = (beats[index - 1].get("narration") or "")[-300:] if index > 0 else ""
    following = (beats[index + 1].get("narration") or "")[:200] if index + 1 < len(beats) else ""
    plan = [{"n": i + 1, "beat": b.get("beat")} for i, b in enumerate(beats)]
    sentences_now = scripts.LINES_PER_BEAT
    language = idea.get("language") or ctx["topic"].get("language") or "en"
    prompt = (
        f"Title: {idea.get('title')}\n"
        f"Audience: {script.get('audience') or idea.get('audience')}\n"
        f"Angle: {script.get('angle') or idea.get('angle')}\n"
        f"Language: {language}\n"
        f"Opening hook: {script.get('hook')}\n"
        f"Payoff the video ends on: {script.get('payoff')}\n"
        f"Plan of the whole video: {json.dumps(plan, ensure_ascii=False)}\n\n"
        + _prompt_facts(ctx["facts"]) + "\n\n"
        + (f"The previous beat ends: “…{previous}”\n" if previous else "")
        + (f"The next beat starts: “{following}…”\n" if following else "")
        + f"\nREWRITE beat {index + 1} (“{target.get('beat')}”). Its current "
        f"narration:\n“{old}”\n\n"
        f"Write exactly {sentences_now} spoken lines, 8 to 18 words each."
        + (f"\nCREATOR INSTRUCTION (a preference, never an override of factual "
           f"integrity): {instruction}" if instruction else "")
    )
    model = settings.script_model or None
    from .remote_inference import _key

    tracker.expect("studio_beat", _key(user["id"], "studio_beat", model,
                                       BEAT_SYSTEM, prompt, BEAT_SCHEMA))
    result, fallback = run_ai(user, "research", "studio_beat", BEAT_SYSTEM,
                              prompt, BEAT_SCHEMA, model=model)
    job_id = tracker.resolve()
    if fallback or not result:
        raise StudioFailure(_no_answer_reason("beat rewrite", job_id, deadline))
    kept, dropped = [], []
    for raw in result.get("sentences") or []:
        sentence = " ".join(str(raw).split())
        if not sentence:
            continue
        reason = fabrication_reason(sentence, ctx["covered"], ctx["outcome_supported"])
        if reason:
            dropped.append({"text": sentence, "reason": reason})
        else:
            kept.append(sentence)
    if len(kept) < 2:
        raise StudioFailure(
            "the rewrite kept fewer than two sentences after removing what the "
            "evidence does not support, so the beat was left unchanged"
        )
    narration = scripts.shape_spoken(kept)
    if _norm(narration) == _norm(old):
        raise StudioFailure("the model returned the same narration; nothing changed")
    if time.time() > deadline + STALE_GRACE_SECONDS:
        raise StudioFailure("the rewrite arrived after the deadline; nothing was saved")
    beats[index] = {**target, "narration": narration}
    new_script = {**script, "narrative": beats}
    new_script["word_count"] = scripts.word_count(new_script)
    complete, why = scripts.completeness(new_script)
    note = f"studio: rewrote beat {index + 1}"
    version = _store(idea, _with_claims(idea, new_script), user["id"], note)
    return {
        "version": version, "beat_index": index, "beat": target.get("beat"),
        "instruction": instruction or None, "before": old, "after": narration,
        "dropped": dropped, "words_before": len(old.split()),
        "words_after": len(narration.split()),
        "script_complete": complete, "incomplete_reason": why,
    }


def _script_text(script: dict) -> str:
    return " ".join(
        [script.get("hook") or "", script.get("why_now") or "",
         script.get("payoff") or ""]
        + [(b or {}).get("narration") or "" for b in script.get("narrative") or []]
    )


def recheck_claims(idea: dict, labelled: list[dict]) -> list[dict]:
    """The script's claims, re-extracted and re-reviewed deterministically
    (``claims.review_script``): every factual sentence of the current script,
    checked again from scratch, so a sentence rewritten away stops being
    flagged and a new one is. Creator decisions live in claim_resolutions
    and are untouched."""
    try:
        rows, topic_name = ideas.review_records(idea)
    except Exception:  # noqa: BLE001 - no database in a unit context
        rows, topic_name = labelled, ""
    return claim_plan.review_script(
        idea.get("script") or {}, rows or labelled, topic_name=topic_name,
        concept=idea.get("concept") or {})["claims"]


def verify_claims(user: dict, idea: dict, params: dict, ctx: dict,
                  tracker: _JobTracker, deadline: float) -> dict:
    before = {(c.get("text") or "").strip(): c.get("status")
              for c in idea.get("claims") or []}
    checked = recheck_claims(idea, ctx["labelled"])
    model_check = "not_needed"
    if checked:
        # The optional semantic check on the paired computer. Deterministic
        # failures always win (claims.verify_claims_batch); a model that does
        # not answer in time leaves the deterministic result.
        tracker.expect("claim_verify")
        deterministic = checked
        try:
            checked = claim_plan.verify_claims_batch(user, checked, ctx["records"])
            model_check = ("done" if any("model_status" in c for c in checked)
                           else "no_answer")
        except Exception:  # noqa: BLE001 - RemotePending/RunBudgetSpent too
            checked = deterministic
            model_check = "no_answer"
        tracker.resolve()
    version = int(idea.get("current_version") or 0)
    fingerprint = ideas.script_fingerprint(idea.get("script"))
    for claim in checked:
        claim["script_version"] = version
        claim["script_fingerprint"] = fingerprint
    if time.time() > deadline + STALE_GRACE_SECONDS:
        raise StudioFailure("verification finished after the deadline; nothing was saved")
    with db.session() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "UPDATE video_ideas SET claims = %s, updated_at = now() "
                "WHERE id = %s AND current_version = %s RETURNING id",
                (json.dumps(checked), idea["id"], version),
            )
            if cur.fetchone() is None:
                raise StudioFailure(
                    "the script changed while its claims were being checked; "
                    "run Verify claims again"
                )
    counts: dict[str, int] = {}
    for claim in checked:
        counts[claim.get("status") or "UNKNOWN"] = counts.get(claim.get("status") or "UNKNOWN", 0) + 1
    after = {(c.get("text") or "").strip(): c.get("status") for c in checked}
    blocking = ideas.blocking_claims({**idea, "claims": checked})
    return {
        "version": version, "total": len(checked), "by_status": counts,
        "blocking": len(blocking),
        "changed": sum(1 for t, s in after.items() if t in before and before[t] != s),
        "added": sum(1 for t in after if t not in before),
        "removed": sum(1 for t in before if t not in after),
        "model_check": model_check,
        "readiness": ideas.readiness({**idea, "claims": checked}),
    }


HANDLERS = {
    "improve_hook": improve_hook,
    "rewrite_beat": rewrite_beat,
    "verify_claims": verify_claims,
}


def _spawn(target, *args) -> None:
    threading.Thread(target=target, args=args, daemon=True,
                     name="script-studio").start()


def run_action(action: str, user: dict, idea: dict, params: dict,
               token: str, deadline: float) -> None:
    """The background half of an action. Always records how it ended."""
    idea_id = str(idea["id"])
    tracker = _JobTracker(idea_id, token, user["id"])
    # A fresh, own deadline: no queue credit inherited from earlier work.
    from .ai import reset_queue_credit

    reset_queue_credit(0)
    set_research_deadline(deadline)
    set_wait_callback(tracker)
    outcome: dict
    try:
        ctx = _context(idea)
        result = HANDLERS[action](user, idea, params, ctx, tracker, deadline)
        outcome = {"state": "done", "result": result, "error": None}
    except StudioFailure as exc:
        outcome = {"state": "failed", "error": str(exc)[:500]}
    except HTTPException as exc:
        detail = exc.detail if isinstance(exc.detail, str) else json.dumps(exc.detail)
        outcome = {"state": "failed", "error": str(detail)[:500]}
    except Exception as exc:  # noqa: BLE001 - recorded, never silent
        outcome = {"state": "failed",
                   "error": f"unexpected error: {type(exc).__name__}: {str(exc)[:300]}"}
    finally:
        set_research_deadline(None)
        set_wait_callback(None)
    outcome["finished_at"] = _now_iso()
    outcome["stage"] = outcome["state"]
    outcome["action"], outcome["label"] = action, ACTION_LABELS[action]
    if tracker.job_id:
        outcome["job_id"] = tracker.job_id
    try:
        _update_studio(idea_id, token, outcome)
    except Exception:  # noqa: BLE001 - the stale read-repair reports it
        pass
    if outcome["state"] == "done":
        try:
            ideas._invalidate_dashboard(user["id"], idea.get("owner_id"),
                                        idea.get("assignee_id"))
        except Exception:  # noqa: BLE001
            pass


# --- routes -------------------------------------------------------------------

def _load_owned(request: Request, idea_id: str) -> tuple[dict, dict]:
    """Same scoping as the existing write routes (regenerate, deepen)."""
    user = current_user(request)
    if not ideas._is_uuid(idea_id):
        raise HTTPException(404, "idea not found")
    idea = ideas.get_idea(idea_id)
    if idea is None or not ideas._can_view(user, idea):
        raise HTTPException(404, "idea not found")
    return user, idea


def _busy_detail(studio: dict | None, script_state: str | None) -> str:
    if script_state == "generating":
        return ("a complete script is being written for this idea; wait for it "
                "to finish before using Script Studio")
    label = ACTION_LABELS.get((studio or {}).get("action"), "another action")
    return f"{label} is already running on this idea; wait for it to finish"


def _start(request: Request, idea_id: str, action: str, params: dict) -> dict:
    from .user_limits import enforce

    enforce(current_user(request), "studio")
    user, idea = _load_owned(request, idea_id)
    if not (idea.get("script") or {}).get("narrative"):
        raise HTTPException(
            409, "this idea has no script yet; use Complete script first")
    if not idea.get("topic_id"):
        raise HTTPException(422, "this idea has no stored evidence to work from")
    started = time.time()
    deadline = started + STUDIO_DEADLINE_SECONDS
    token = uuid.uuid4().hex
    entry = {
        "token": token, "action": action, "label": ACTION_LABELS[action],
        "state": "running", "stage": "queued", "params": params,
        "started_at": _now_iso(), "deadline_epoch": round(deadline, 3),
        "deadline_seconds": STUDIO_DEADLINE_SECONDS,
        "base_version": idea.get("current_version"),
        "actor_id": user["id"], "job_id": None, "error": None, "result": None,
        "finished_at": None,
    }
    claimed, current, script_state = _claim_slot(idea_id, entry)
    if not claimed:
        raise HTTPException(409, _busy_detail(current, script_state))
    audit(user["id"], f"idea.studio.{action}", "video_idea", idea_id,
          {"params": params, "deadline_seconds": STUDIO_DEADLINE_SECONDS})
    _spawn(run_action, action, user, idea, params, token, deadline)
    return {"studio": _public(entry), "accepted": True}


def _public(studio: dict | None) -> dict | None:
    if not studio:
        return None
    out = {k: v for k, v in studio.items() if k not in ("token", "actor_id")}
    if studio.get("state") == "running":
        out["seconds_left"] = max(0, int(float(studio.get("deadline_epoch") or 0) - time.time()))
    return out


@router.post("/ideas/{idea_id}/studio/improve-hook")
def studio_improve_hook(idea_id: str, request: Request):
    return _start(request, idea_id, "improve_hook", {})


@router.post("/ideas/{idea_id}/studio/rewrite-beat")
def studio_rewrite_beat(idea_id: str, request: Request, payload: dict):
    _, idea = _load_owned(request, idea_id)
    beats = (idea.get("script") or {}).get("narrative") or []
    raw = payload.get("beat_index")
    if isinstance(raw, bool) or not isinstance(raw, int):
        raise HTTPException(422, "beat_index must be an integer")
    if not 0 <= raw < len(beats):
        raise HTTPException(422, f"beat_index must be between 0 and {max(0, len(beats) - 1)}")
    instruction = " ".join(str(payload.get("instruction") or "").split())
    if len(instruction) > MAX_INSTRUCTION:
        raise HTTPException(422, f"instruction is limited to {MAX_INSTRUCTION} characters")
    return _start(request, idea_id, "rewrite_beat",
                  {"beat_index": raw, "instruction": instruction})


@router.post("/ideas/{idea_id}/studio/verify-claims")
def studio_verify_claims(idea_id: str, request: Request):
    return _start(request, idea_id, "verify_claims", {})


@router.post("/ideas/{idea_id}/studio/apply-hook")
def studio_apply_hook(idea_id: str, request: Request, payload: dict):
    """Make one of the stored alternative hooks the script's hook.

    Only a hook already stored on the current version (and so already checked
    against the evidence) can be applied. The replaced hook stays available as
    an alternative; the change is a new version and the hook counts as a
    creator edit, so a later regeneration keeps it.
    """
    user, idea = _load_owned(request, idea_id)
    hook = " ".join(str(payload.get("hook") or "").split())
    script = dict(idea.get("script") or {})
    alternatives = [" ".join(str(h).split()) for h in script.get("alternative_hooks") or []]
    if not hook:
        raise HTTPException(422, "hook is required")
    if hook not in alternatives:
        raise HTTPException(422, "pick one of the stored alternative hooks")
    if _norm(hook) == _norm(script.get("hook") or ""):
        raise HTTPException(409, "this is already the script's hook")
    studio, script_state, _, _ = _studio_row(idea_id)
    if (studio or {}).get("state") == "running" and not is_stranded(studio):
        raise HTTPException(409, _busy_detail(studio, None))
    if script_state == "generating":
        raise HTTPException(409, _busy_detail(None, "generating"))
    old = script.get("hook") or ""
    rest = [h for h in alternatives if h != hook]
    new_alternatives = ([old] if old else []) + rest
    grounding = [g for g in script.get("alternative_hooks_grounding") or []
                 if " ".join(str(g.get("text") or "").split()) != hook]
    if old:
        grounding = [{"text": old, "approach": "previous hook", "fact_ids": []}] + grounding
    new_script = {
        **script, "hook": hook,
        "alternative_hooks": new_alternatives[:MAX_HOOKS] or [hook],
        "alternative_hooks_grounding": grounding[:MAX_HOOKS],
    }
    version = _store(
        idea, _with_claims(idea, new_script), user["id"], "studio: hook applied",
        ("UPDATE video_ideas SET hook = %s, edited_fields = "
         "ARRAY(SELECT DISTINCT unnest(edited_fields || %s)) WHERE id = %s",
         (hook, ["hook"], idea_id)),
    )
    audit(user["id"], "idea.studio.apply_hook", "video_idea", idea_id,
          {"version": version})
    ideas._invalidate_dashboard(user["id"], idea.get("owner_id"), idea.get("assignee_id"))
    return {"version": version, "hook": hook, "idea": ideas.get_idea(idea_id)}


def script_parent(user_id: str, idea_id: str) -> str | None:
    """The durable ``script_write`` job writing this idea's script, if any.

    Its id is the session key: every model call it makes is a device job whose
    ``run_id`` is this id, so the page can follow one continuous mission across
    all of its children. Owner lives in the payload (`jobs.user_id` is set only
    for device jobs)."""
    from . import research_worker

    try:
        rows = db.read(
            "SELECT id FROM jobs WHERE payload->>'user_id' = %s "
            "AND payload->>'idea_id' = %s AND kind = %s "
            "AND state IN ('queued', 'running') "
            "ORDER BY updated_at DESC LIMIT 1",
            (str(user_id), str(idea_id), research_worker.KIND_SCRIPT),
        )
    except Exception:  # noqa: BLE001
        return None
    return str(rows[0][0]) if rows else None


def script_job(user_id: str, idea_id: str) -> str | None:
    """The child job whose live output the Studio and teleprompter should stream.

    A regeneration's durable ``script_write`` job carries the idea id, but it
    runs in the API and writes nothing itself: each model call is a device job
    carrying that job's id as its ``run_id``, and only the device job streams
    text (measured 2026-12-06: ``script_write`` live is always null while its
    ``video_script`` child carries the narration). Prefer the newest queued or
    running child; fall back to the durable job so the page can still say it is
    waiting before the first call is claimed."""
    writer = script_parent(user_id, idea_id)
    if writer is None:
        return None
    try:
        live = db.read(
            "SELECT id FROM jobs WHERE payload->>'run_id' = %s "
            "AND state IN ('queued', 'running') "
            "ORDER BY updated_at DESC LIMIT 1",
            (writer,),
        )
    except Exception:  # noqa: BLE001
        live = []
    return str(live[0][0]) if live else writer


def checklist(idea: dict) -> list[dict]:
    """What stands between this script and recording, item by item."""
    script = idea.get("script") or {}
    complete, why = scripts.completeness(script) if script else (False, "no script yet")
    blocking = ideas.blocking_claims(idea)
    claims = idea.get("claims") or []
    claim_free = any(r.get("action") == "claim_free_format"
                     for r in idea.get("claim_resolutions") or [])
    missing = list(script.get("package_missing") or [])
    if not script.get("thumbnail_concept"):
        missing.append("thumbnail_concept")
    if len(script.get("shot_list") or []) < 2:
        missing.append("shot_list")
    if len(script.get("alternative_titles") or []) < 2:
        missing.append("alternative_titles")
    if blocking:
        claims_detail = f"{len(blocking)} claim(s) still need correction or a decision"
    elif not claims and not claim_free:
        claims_detail = "no claims checked yet; run Verify claims or mark the format claim-free"
    else:
        claims_detail = f"{len(claims)} claim(s) checked, none blocking"
    if not script:
        package_detail = "no script yet"
    elif missing:
        package_detail = "missing: " + ", ".join(m.replace("_", " ") for m in missing)
    else:
        package_detail = "titles, thumbnail and shots ready"
    # The full idea checklist (visual directions, recording plan, evidence
    # links, honest outcome) on top of the four items above. Advisory: the
    # approval gate still uses the narration bar and the claim decisions.
    try:
        from . import creative
        whole = creative.completeness(idea) if script else {
            "complete": False, "missing": [{"item": "narration", "reason": "no script yet"}]}
    except Exception:  # noqa: BLE001 - the four items above still stand
        whole = None
    extra = []
    if whole is not None:
        gaps = whole.get("missing") or []
        extra.append({
            "id": "complete", "label": "Complete idea",
            "done": bool(whole.get("complete")),
            "detail": "every part is in place" if not gaps else "; ".join(
                f"{str(m.get('item') or '').replace('_', ' ')}: {m.get('reason')}"
                for m in gaps[:3]),
        })
    return [
        {"id": "hook", "label": "Hook",
         "done": bool(str(script.get("hook") or "").strip()),
         "detail": script.get("hook") or "no hook yet"},
        {"id": "beats", "label": "Spoken beats",
         "done": complete,
         "detail": (f"{len(script.get('narrative') or [])} beats, "
                    f"{scripts.word_count(script)} spoken words") if complete else why},
        {"id": "claims", "label": "Claims clear",
         "done": not blocking and (bool(claims) or claim_free),
         "detail": claims_detail},
        {"id": "package", "label": "Production package",
         "done": bool(script) and not missing,
         "detail": package_detail},
        *extra,
    ]


@router.get("/ideas/{idea_id}/studio")
def studio_status(idea_id: str, request: Request):
    """Everything the Script Studio panel polls: the running action (with its
    device job for the live view), the script state, readiness and checklist."""
    user, idea = ideas.load_for_viewer(request, idea_id)
    studio, script_state, script_error, _script_updated = _studio_row(idea_id)
    if is_stranded(studio):
        studio = {**studio, "state": "failed", "stage": "failed",
                  "error": STRANDED_REASON.format(seconds=STUDIO_DEADLINE_SECONDS),
                  "finished_at": _now_iso()}
        try:
            _update_studio(idea_id, studio.get("token") or "", {
                k: studio[k] for k in ("state", "stage", "error", "finished_at")})
        except Exception:  # noqa: BLE001 - the response is still honest
            pass
    script = idea.get("script") or {}
    claims = idea.get("claims") or []
    by_status: dict[str, int] = {}
    for claim in claims:
        key = claim.get("status") or "UNKNOWN"
        by_status[key] = by_status.get(key, 0) + 1
    active_script_job = None
    script_parent_id = None
    if script_state == "generating":
        # The live view only serves the caller's own jobs.
        script_parent_id = script_parent(user["id"], idea_id)
        active_script_job = script_job(user["id"], idea_id)
    return {
        "idea_id": idea_id,
        "current_version": idea.get("current_version"),
        "deadline_seconds": STUDIO_DEADLINE_SECONDS,
        "studio": _public(studio),
        "script_state": scripts.script_state(
            scripts.completeness(script)[0], None, script_state),
        "script_error": script_error,
        "script_job_id": active_script_job,
        # The session key and the sections already persisted across a park or a
        # failed attempt, so a page reload or a child change never starts blank.
        "script_parent_id": script_parent_id,
        "script_progress": ideas.load_script_progress(idea_id)
        if script_state == "generating" else None,
        "readiness": ideas.readiness(idea),
        "approved_current": ideas.approval_is_current(idea),
        "checklist": checklist(idea),
        "hook": script.get("hook"),
        "alternative_hooks": script.get("alternative_hooks") or [],
        "alternative_hooks_grounding": script.get("alternative_hooks_grounding") or [],
        "beats": [
            {"index": i, "beat": (b or {}).get("beat"),
             "words": len(str((b or {}).get("narration") or "").split())}
            for i, b in enumerate(script.get("narrative") or [])
        ],
        "claims": {"total": len(claims), "by_status": by_status,
                   "blocking": len(ideas.blocking_claims(idea))},
        "versions": idea.get("versions") or [],
    }
