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
from . import creative, db, ideas, script_scenes, scripts
from .ai import run_ai, set_research_deadline, set_wait_callback
from .config import settings
from .users import audit, current_user

router = APIRouter()

# Hard ceiling for one studio action, end to end (queueing on the paired
# computer included). The device stops generating at the same moment.
STUDIO_DEADLINE_SECONDS = 180
# After the deadline, a "running" marker with no thread behind it is stale.
STALE_GRACE_SECONDS = 30
ACTIONS = ("improve_hook", "rewrite_beat", "verify_claims",
           "rewrite_scene", "simplify_scene", "critique_script")
ACTION_LABELS = {
    "improve_hook": "Improve hook",
    "rewrite_beat": "Rewrite beat",
    "verify_claims": "Verify claims",
    "rewrite_scene": "Rewrite scene",
    "simplify_scene": "Simplify instructions",
    "critique_script": "Script critic",
}
MAX_HOOKS = 5
MAX_INSTRUCTION = 300

# Inference kinds a full regeneration uses (ideas._write_in_background). Used
# only to point the page at the job that is writing the script right now.
SCRIPT_KINDS = ("evidence_plan", "video_script", "video_script_part",
                "production_package", "claim_verify")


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
    "the words the creator will say on camera. Write the beat's full spoken "
    "narration as `sentences`, one sentence per array item: complete, natural "
    "sentences of 12 to 22 words that a person can say out loud. Keep the "
    "beat's purpose and its place in the video; lead into the next beat. Do "
    "not greet the viewer again or repeat other beats. Factual statements may "
    "ONLY come from the validated facts: never add a number, date, quote, "
    "named person or source that is not in them, and never invent a personal "
    "experience or a result the creator has not produced. List the fact ids "
    "you used in fact_ids. Return JSON only."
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
    sentences_now = max(4, len(re.split(r"(?<=[.!?])\s+", old.strip())) if old else 6)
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
        f"Write about {sentences_now} sentences."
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
    narration = " ".join(kept)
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


# --- scene actions (round 4, contract #5) ------------------------------------
#
# rewrite-scene     the spoken lines of ONE scene, rewritten (optionally with a
#                   creator instruction); its production directions untouched.
# simplify-scene    the production directions of ONE scene made easier to
#                   record; its spoken lines untouched.
# critique-script   the model critic: per-scene naturalness and the
#                   promise/payoff read, beside the deterministic checks. It
#                   changes nothing and stores no version.
#
# Both edits store a NEW version (old versions are preserved by
# ideas._store_version, which also re-reviews the claims of the new text).

SCENE_REWRITE_SCHEMA = {
    "type": "object",
    "properties": {
        "say": {"type": "array", "minItems": 2, "maxItems": 18,
                "items": {"type": "string", "minLength": 1}},
        "fact_ids": {"type": "array", "items": {"type": "string"}},
    },
    "required": ["say"],
}

SIMPLIFY_SYSTEM = (
    "You are a producer simplifying the production directions of ONE scene so "
    "one creator alone can record it with a phone or webcam and a screen "
    "recorder. Keep what the scene must show; drop anything needing a crew, a "
    "location, a guest or special gear. One camera setup. At most one b-roll "
    "item. Plain words, each field at most 12 words; use \"\" for a field the "
    "scene does not need. Never add a fact, a result or a prop the scene does "
    "not already have. Return JSON only."
)

SIMPLIFY_SCHEMA = {
    "type": "object",
    "properties": {
        "show": {"type": "string", "minLength": 3},
        "action": {"type": "string"},
        "camera": {"type": "string"},
        "broll": {"type": "array", "maxItems": 2, "items": {"type": "string"}},
        "edit": {"type": "string"},
        "sound_cue": {"type": "string"},
        "humor_cue": {"type": "string"},
        "transition": {"type": "string"},
    },
    "required": ["show", "action", "camera"],
}

CRITIC_SYSTEM = (
    "You are a blunt script editor for a creator who wants to sound like a real, "
    "entertaining person, not an AI essay. Read the scenes and judge each one: "
    "does it sound spoken (short lines, contractions, reactions, a question or "
    "aside), is it entertaining, does it explain what the viewer can already "
    "see? Then judge whether scene 1 delivers the title's promise and whether "
    "the last scene pays it off. For each scene give `naturalness` 1-5, the "
    "single biggest `problem` (or \"\") and a concrete `fix` instruction a "
    "rewrite could follow. Never suggest inventing a result, reaction, "
    "interview or personal story. Return JSON only."
)

CRITIC_SCHEMA = {
    "type": "object",
    "properties": {
        "overall": {"type": "string"},
        "promise_kept": {"type": "boolean"},
        "payoff_satisfying": {"type": "boolean"},
        "scenes": {
            "type": "array", "maxItems": 10,
            "items": {
                "type": "object",
                "properties": {
                    "n": {"type": "integer"},
                    "naturalness": {"type": "integer", "minimum": 1, "maximum": 5},
                    "problem": {"type": "string"},
                    "fix": {"type": "string"},
                },
                "required": ["n", "naturalness"],
            },
        },
    },
    "required": ["overall", "scenes"],
}

_SCENE_FIELD_WORDS = 16


def _scene_language(idea: dict, ctx: dict) -> str:
    script = idea.get("script") or {}
    return (script.get("language") or idea.get("language")
            or ctx["topic"].get("language") or "en")


def _scene_state(idea: dict, ctx: dict) -> tuple[dict, list[dict], bool, str]:
    script = dict(idea.get("script") or {})
    language = _scene_language(idea, ctx)
    scenes, derived = script_scenes.current_scenes(script, language)
    return script, scenes, derived, language


def _save_scenes(idea: dict, user: dict, script: dict, scenes: list[dict],
                 index: int, note: str, fixes: list[dict] | None = None,
                 language: str = "en", derived: bool = False) -> tuple[int, dict]:
    """Store ``scenes`` as a new version; the edited scene's beat is synced."""
    beats = [dict(b) for b in script.get("narrative") or []]
    if len(beats) == len(scenes):
        beats[index] = {**beats[index],
                        "narration": " ".join(scenes[index].get("say") or []),
                        "visual": scenes[index].get("show") or beats[index].get("visual") or ""}
    else:
        beats = script_scenes.narrative_from_scenes(scenes)
    new_script = {
        **script, "narrative": beats,
        "scenes": [script_scenes.public_scene(s) for s in scenes],
        "scenes_version": script.get("scenes_version") or script_scenes.SCENES_VERSION,
        "honesty_fixes": list(script.get("honesty_fixes") or []) + list(fixes or []),
    }
    if derived:
        new_script["scenes_derived_from_beats"] = True
    new_script["word_count"] = scripts.word_count(new_script)
    new_script["quality"] = script_scenes.quality(
        new_script, recent_openings=scripts.recent_openings(idea.get("channel_id")),
        language=language, title=idea.get("title") or "",
        thumbnail=str(new_script.get("thumbnail_concept") or ""))
    version = _store(idea, _with_claims(idea, new_script), user["id"], note)
    return version, new_script


def _scene_index(params: dict, scenes: list[dict]) -> int:
    index = int(params["scene_index"])
    if not 0 <= index < len(scenes):
        raise StudioFailure("that scene no longer exists in the current version")
    return index


def rewrite_scene(user: dict, idea: dict, params: dict, ctx: dict,
                  tracker: _JobTracker, deadline: float) -> dict:
    script, scenes, derived, language = _scene_state(idea, ctx)
    index = _scene_index(params, scenes)
    scene = scenes[index]
    instruction = params.get("instruction") or ""
    old_lines = list(scene.get("say") or [])
    brief = scripts.persona_brief(idea.get("channel_id"))
    plan = [{"n": s["n"], "purpose": s["purpose"], "point": s.get("point"),
             **({"RESULT_PENDING": True} if s.get("depends_on_real_result") else {})}
            for s in scenes]
    previous = " / ".join((scenes[index - 1].get("say") or [])[-2:]) if index else ""
    following = " / ".join((scenes[index + 1].get("say") or [])[:2]) \
        if index + 1 < len(scenes) else ""
    count = max(script_scenes.MIN_SCENE_LINES, len(old_lines) or script_scenes.lines_for(scene))
    voice = scripts._voice_line(brief)
    prompt = (
        f"Title: {idea.get('title')}\n"
        f"Audience: {script.get('audience') or idea.get('audience')}\n"
        + script_scenes.language_instruction(language) + "\n"
        + (voice + "\n" if voice else "")
        + f"Hook: {script.get('hook')}\nPayoff: {script.get('payoff')}\n"
        + ("" if ctx["outcome_supported"] else scripts.UNRUN_TEST_RULE + "\n")
        + _prompt_facts(ctx["facts"]) + "\n\n"
        + f"Scene plan: {json.dumps(plan, ensure_ascii=False)}\n"
        + (f"The previous scene ends: “…{previous}”\n" if previous else "")
        + (f"The next scene starts: “{following}…”\n" if following else "")
        + f"\nREWRITE the `say` lines of scene {scene['n']} ({scene.get('label')}): "
        f"{scene.get('point') or ''}\nOn screen: {scene.get('show') or ''}\n"
        f"Current lines: {json.dumps(old_lines, ensure_ascii=False)}\n"
        f"Write exactly {count} lines."
        + (" RESULT PENDING: stop right before the reveal." if scene.get("depends_on_real_result") else "")
        + (f"\nCREATOR INSTRUCTION (a preference, never an override of factual "
           f"integrity): {instruction}" if instruction else "")
    )
    model = settings.script_model or None
    from .remote_inference import _key

    tracker.expect("studio_scene", _key(user["id"], "studio_scene", model,
                                        scripts.SCENE_LINES_SYSTEM, prompt,
                                        SCENE_REWRITE_SCHEMA))
    result, fallback = run_ai(user, "research", "studio_scene", scripts.SCENE_LINES_SYSTEM,
                              prompt, SCENE_REWRITE_SCHEMA, model=model)
    job_id = tracker.resolve()
    if fallback or not result:
        raise StudioFailure(_no_answer_reason("scene rewrite", job_id, deadline))
    dropped = []
    candidate_lines = []
    for line in script_scenes.to_lines(result.get("say") or [], language):
        reason = fabrication_reason(line, ctx["covered"], ctx["outcome_supported"])
        if reason:
            dropped.append({"text": line, "reason": reason})
        else:
            candidate_lines.append(line)
    work = {**scene, "say": candidate_lines}
    others = {script_scenes._norm(x) for i, s in enumerate(scenes) if i != index
              for x in s.get("say") or []}
    work, fixes = script_scenes.polish_scene(
        work, language=language, outcome_supported=ctx["outcome_supported"],
        topic_name=ctx["topic"].get("name") or "", seen=others)
    dropped += [{"text": f["line"], "reason": f["reason"]} for f in fixes]
    if len(work["say"]) < 2:
        raise StudioFailure(
            "the rewrite kept fewer than two lines after removing what the evidence "
            "does not support or what would be invented, so the scene was left unchanged")
    if [script_scenes._norm(x) for x in work["say"]] == [script_scenes._norm(x) for x in old_lines]:
        raise StudioFailure("the model returned the same lines; nothing changed")
    if time.time() > deadline + STALE_GRACE_SECONDS:
        raise StudioFailure("the rewrite arrived after the deadline; nothing was saved")
    scenes[index] = work
    version, new_script = _save_scenes(
        idea, user, script, scenes, index, f"studio: rewrote scene {scene['n']}",
        fixes, language, derived)
    complete, why = scripts.completeness(new_script)
    return {"version": version, "scene_index": index, "scene": scene["n"],
            "instruction": instruction or None, "before": old_lines,
            "after": work["say"], "dropped": dropped,
            "depends_on_real_result": bool(work.get("depends_on_real_result")),
            "script_complete": complete, "incomplete_reason": why,
            "quality_score": new_script["quality"]["score"]}


def _clip_words(text, limit: int = _SCENE_FIELD_WORDS) -> str:
    parts = str(text or "").split()
    return " ".join(parts[:limit])


def simplify_scene(user: dict, idea: dict, params: dict, ctx: dict,
                   tracker: _JobTracker, deadline: float) -> dict:
    script, scenes, derived, language = _scene_state(idea, ctx)
    index = _scene_index(params, scenes)
    scene = scenes[index]
    before = {k: scene.get(k) for k in (*script_scenes.PRODUCTION_FIELDS, "broll")}
    prompt = (
        f"Title: {idea.get('title')}\n"
        f"Scene {scene['n']} ({scene.get('label')}): {scene.get('point') or ''}\n"
        f"What the creator says: {json.dumps(scene.get('say') or [], ensure_ascii=False)}\n"
        f"Current directions: {json.dumps(before, ensure_ascii=False)}\n"
        + (f"Creator note: {params['instruction']}\n" if params.get("instruction") else "")
        + "Rewrite the directions, simpler."
    )
    model = settings.script_model or None
    from .remote_inference import _key

    tracker.expect("studio_simplify", _key(user["id"], "studio_simplify", model,
                                           SIMPLIFY_SYSTEM, prompt, SIMPLIFY_SCHEMA))
    result, fallback = run_ai(user, "research", "studio_simplify", SIMPLIFY_SYSTEM,
                              prompt, SIMPLIFY_SCHEMA, model=model)
    job_id = tracker.resolve()
    if fallback or not result:
        raise StudioFailure(_no_answer_reason("simplification", job_id, deadline))
    after = {k: _clip_words(result.get(k)) for k in script_scenes.PRODUCTION_FIELDS}
    after["broll"] = [_clip_words(b, 12) for b in (result.get("broll") or [])[:1] if str(b).strip()]
    if not after["show"]:
        after["show"] = before.get("show") or ""
    dropped = []
    for key, value in list(after.items()):
        text = " ".join(value) if isinstance(value, list) else value
        reason = fabrication_reason(text, ctx["covered"] + [json.dumps(before)],
                                    ctx["outcome_supported"]) if text else None
        if reason:
            dropped.append({"text": f"{key}: {text}", "reason": reason})
            after[key] = before.get(key) or ([] if key == "broll" else "")
    if {k: after[k] for k in after} == {k: before.get(k) or ([] if k == "broll" else "")
                                       for k in after}:
        raise StudioFailure("the model returned the same directions; nothing changed")
    if time.time() > deadline + STALE_GRACE_SECONDS:
        raise StudioFailure("the simplification arrived after the deadline; nothing was saved")
    scenes[index] = {**scene, **after, "simplified": True}
    version, new_script = _save_scenes(
        idea, user, script, scenes, index, f"studio: simplified scene {scene['n']}",
        None, language, derived)
    return {"version": version, "scene_index": index, "scene": scene["n"],
            "before": before, "after": after, "dropped": dropped,
            "quality_score": new_script["quality"]["score"]}


def critique_script(user: dict, idea: dict, params: dict, ctx: dict,
                    tracker: _JobTracker, deadline: float) -> dict:
    script, scenes, _derived, language = _scene_state(idea, ctx)
    deterministic = script_scenes.quality(
        script, recent_openings=scripts.recent_openings(idea.get("channel_id")),
        language=language, title=idea.get("title") or "",
        thumbnail=str(script.get("thumbnail_concept") or ""))
    compact = [{"n": s["n"], "purpose": s["purpose"], "say": (s.get("say") or [])[:14],
                "show": s.get("show"),
                **({"RESULT_PENDING": True} if s.get("depends_on_real_result") else {})}
               for s in scenes]
    prompt = (f"Title: {idea.get('title')}\n"
              f"Thumbnail: {script.get('thumbnail_concept') or ''}\n"
              f"Language: {language}\n"
              f"Scenes: {json.dumps(compact, ensure_ascii=False)}")
    model = settings.script_model or None
    from .remote_inference import _key

    tracker.expect("script_critic", _key(user["id"], "script_critic", model,
                                         CRITIC_SYSTEM, prompt, CRITIC_SCHEMA))
    result, fallback = run_ai(user, "research", "script_critic", CRITIC_SYSTEM,
                              prompt, CRITIC_SCHEMA, model=model)
    job_id = tracker.resolve()
    if fallback or not result:
        raise StudioFailure(_no_answer_reason("script critic", job_id, deadline)
                            + " (the deterministic checks still apply)")
    known = {s["n"] for s in scenes}
    per_scene = [
        {"n": int(c.get("n")), "naturalness": int(c.get("naturalness") or 0),
         "problem": " ".join(str(c.get("problem") or "").split())[:240],
         "fix": " ".join(str(c.get("fix") or "").split())[:240]}
        for c in result.get("scenes") or [] if isinstance(c, dict)
        and isinstance(c.get("n"), int) and c.get("n") in known
    ]
    return {"version": int(idea.get("current_version") or 0),
            "overall": " ".join(str(result.get("overall") or "").split())[:600],
            "promise_kept": result.get("promise_kept"),
            "payoff_satisfying": result.get("payoff_satisfying"),
            "scenes": per_scene, "deterministic": deterministic,
            "source": "model critic (advisory) + deterministic checks"}


HANDLERS = {
    "improve_hook": improve_hook,
    "rewrite_beat": rewrite_beat,
    "verify_claims": verify_claims,
    "rewrite_scene": rewrite_scene,
    "simplify_scene": simplify_scene,
    "critique_script": critique_script,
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


def _scene_params(idea: dict, payload: dict) -> dict:
    script = idea.get("script") or {}
    count = len(script.get("scenes") or []) or len(script.get("narrative") or [])
    raw = payload.get("scene_index")
    if isinstance(raw, bool) or not isinstance(raw, int):
        raise HTTPException(422, "scene_index must be an integer")
    if not 0 <= raw < count:
        raise HTTPException(422, f"scene_index must be between 0 and {max(0, count - 1)}")
    instruction = " ".join(str(payload.get("instruction") or "").split())
    if len(instruction) > MAX_INSTRUCTION:
        raise HTTPException(422, f"instruction is limited to {MAX_INSTRUCTION} characters")
    return {"scene_index": raw, "instruction": instruction}


@router.post("/ideas/{idea_id}/studio/rewrite-scene")
def studio_rewrite_scene(idea_id: str, request: Request, payload: dict):
    """Rewrite ONE scene's spoken lines (new version; old versions kept)."""
    _, idea = _load_owned(request, idea_id)
    return _start(request, idea_id, "rewrite_scene", _scene_params(idea, payload))


@router.post("/ideas/{idea_id}/studio/simplify-scene")
def studio_simplify_scene(idea_id: str, request: Request, payload: dict):
    """Simplify ONE scene's production directions (new version; old kept)."""
    _, idea = _load_owned(request, idea_id)
    return _start(request, idea_id, "simplify_scene", _scene_params(idea, payload))


@router.post("/ideas/{idea_id}/studio/critique-script")
def studio_critique_script(idea_id: str, request: Request):
    """The model critic over the current version (advisory, stores no version)."""
    return _start(request, idea_id, "critique_script", {})


@router.get("/ideas/{idea_id}/script/scenes")
def script_scene_view(idea_id: str, request: Request):
    """The current version as scenes (contract #5), read from the SAVED script:
    never regenerated on read. A pre-scene script is shown as derived scenes
    (``derived: true``). Includes the deterministic quality report, the
    honesty fixes and the claim rows per scene."""
    _user, idea = ideas.load_for_viewer(request, idea_id)
    script = idea.get("script") or {}
    if not script.get("narrative"):
        raise HTTPException(409, "this idea has no script yet")
    language = script.get("language") or idea.get("language") or "en"
    scenes, derived = script_scenes.current_scenes(script, language)
    try:
        openings = [o for o in scripts.recent_openings(idea.get("channel_id"), 9)
                    if script_scenes._norm(o) != script_scenes._norm(
                        (scenes[0]["say"] or [script.get("hook") or ""])[0] if scenes else "")]
    except Exception:  # noqa: BLE001
        openings = []
    report = script_scenes.quality(script, recent_openings=openings, language=language,
                                   title=idea.get("title") or "",
                                   thumbnail=str(script.get("thumbnail_concept") or ""))
    grouped = script_scenes.claims_by_scene(idea.get("claims") or [])
    last = scenes[-1]["n"] if scenes else None
    per_scene = {}
    for n, rows in grouped.items():
        key = last if n == -1 else n
        per_scene.setdefault(str(key), []).extend(
            {"id": c.get("id"), "status": c.get("status"),
             "sentence": c.get("sentence") or c.get("text"),
             "blocking": c.get("status") in ("UNSUPPORTED", "DISPUTED"),
             "correction": c.get("correction"), "explanation": c.get("explanation")}
            for c in rows)
    studio, _state, _err, _upd = _studio_row(idea_id)
    return {
        "idea_id": idea_id, "version": idea.get("current_version"),
        "title": idea.get("title"), "hook": script.get("hook"),
        "payoff": script.get("payoff"), "language": language,
        "thumbnail_concept": script.get("thumbnail_concept"),
        "derived": derived, "scenes_version": script.get("scenes_version"),
        "scenes": scenes, "quality": report,
        "honesty_fixes": script.get("honesty_fixes") or [],
        "claims_by_scene": per_scene,
        "studio": _public(studio),
    }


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


def _script_job(user_id: str, since_epoch: float | None) -> str | None:
    """The device job writing this idea's complete script right now, if any.

    A regeneration's jobs carry no research run id (a research run's do)."""
    try:
        rows = db.read(
            "SELECT id FROM jobs WHERE user_id = %s AND state IN ('queued', 'running') "
            "AND payload->>'kind' = ANY(%s) AND payload->>'run_id' IS NULL "
            "AND updated_at >= to_timestamp(%s) ORDER BY updated_at DESC LIMIT 1",
            (user_id, list(SCRIPT_KINDS), (since_epoch or time.time() - 600) - 5),
        )
    except Exception:  # noqa: BLE001
        return None
    return str(rows[0][0]) if rows else None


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
    if script.get("scenes"):
        # Scene scripts (contract #5): the deterministic quality report.
        try:
            report = script_scenes.quality(
                script, language=script.get("language") or "en",
                title=idea.get("title") or "",
                thumbnail=str(script.get("thumbnail_concept") or ""))
            bad = [c for c in report["checks"] if not c["ok"]]
            extra.append({
                "id": "scenes", "label": "Recordable scenes",
                "done": report["passed"],
                "detail": (f"quality {report['score']}; " + "; ".join(
                    f"{c['label']}: {c['detail']}" for c in bad[:2])) if bad else
                (f"{report['stats']['scenes']} scenes, "
                 f"{report['stats']['avg_words_per_line']} words per line, every check passed"),
            })
        except Exception:  # noqa: BLE001 - advisory only
            pass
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
    studio, script_state, script_error, script_updated = _studio_row(idea_id)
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
    script_job = None
    if script_state == "generating":
        # The live view only serves the caller's own jobs.
        script_job = _script_job(user["id"], script_updated)
    return {
        "idea_id": idea_id,
        "current_version": idea.get("current_version"),
        "deadline_seconds": STUDIO_DEADLINE_SECONDS,
        "studio": _public(studio),
        "script_state": script_state or ("ready" if script.get("narrative") else "none"),
        "script_error": script_error,
        "script_job_id": script_job,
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
