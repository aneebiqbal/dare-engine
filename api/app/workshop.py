"""Creative workshop: a validated, self-contained demonstration per concept.

The model call itself is the authorized local execution path
(``scripts/mission015_workshop.py`` through the local Ollama endpoint). This
module owns the product side: the prompt and the deterministic gates that decide
whether a generated page is a real demonstration.

A candidate is accepted only when it is one file, carries its own control and
script, shows a visible result, and reaches nothing outside itself. A page that
claims a result it does not compute is exactly what the gates reject.
"""
from __future__ import annotations

import re

import hashlib
import hmac
import json

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import HTMLResponse

from . import db
from .config import settings
from .users import current_user

router = APIRouter(tags=["workshop"])

MAX_BYTES = 200_000

PROMPT = """Write ONE self-contained HTML file that IS the demonstration for a short video.

TITLE: {title}
PREMISE: {premise}
DEMONSTRATION: {demonstration}
THE VIEWER SHOULD SEE: {visible_result}

Hard requirements:
- Exactly one HTML file. NO external scripts, styles, fonts, images, CDNs or network calls. Inline CSS and inline JavaScript only.
- ONE large control the presenter presses on camera. It MUST be a real <button id="clipdesk-control"> ... </button> (or <input id="clipdesk-control">). Do NOT use a <div> or an onclick attribute as the main control.
- ONE large visible result that changes when the control is pressed. Its element MUST carry an id or class containing one of these words: result, out, status, count, log, message. Use exactly <div id="clipdesk-result"> ... </div> unless the concept needs a different result element.
- The result must be COMPUTED by the page. If the concept says the reels spin, they spin; if it says a counter counts, it counts; if it says the cursor jitters, it jitters. Never fake a result with static text.
- HONESTY: if the concept measures, compares or judges the creator's own input or actions, every number MUST be computed from that real input or event. Never use Math.random() or a pre-written value to stand in for a result, a count or a measurement. Randomness is allowed only for genuine chance (a slot machine, a shuffle), never to fake something the page claims to have measured.
- The visible result MUST be the exact payoff the concept describes, reachable by the control and observable on screen. Do not wipe an accumulating result on a later press, and do not leave the promised payoff unreachable.
- The page must work when opened straight from disk with no internet.
- Dark background #151515, high-contrast accent #D4ff45, system sans-serif, large readable type for a phone screen.
- Under 200 lines.
- A visible counter or status that proves something happened.

Return the HTML only, no markdown fences, no commentary."""

# The gates a repair attempt is allowed. Validation itself is never relaxed:
# a repair may only ask the model to satisfy the same contract more literally.
REPAIR_ATTEMPTS = 3


def repair_prompt(base_prompt: str, failed_html: str, gates: list[str]) -> str:
    """A bounded repair request that names the exact contract the page broke."""
    reasons = ", ".join(gates)
    return (
        base_prompt
        + "\n\nThe previous attempt failed validation for these reasons: "
        + reasons
        + ".\nFix ONLY those problems and return the FULL corrected HTML. Keep the same "
          "concept, the same one-file/no-network rule and the same computed-result rule.\n"
          "Remember: the control must be <button id=\"clipdesk-control\"> and the visible "
          "result element must have an id or class containing result, out, status, count, "
          "log or message."
          + ("\n\nThe page must demonstrate THIS concept, not a generic widget: "
             "its visible result must be the concept's visible_result."
             if "off_concept" in gates else "")
          + ("\n\nHere is the previous attempt:\n" + failed_html if failed_html else "")
    )


def prompt_for(concept: dict) -> str:
    return PROMPT.format(
        title=concept.get("title") or "",
        premise=concept.get("premise") or "",
        demonstration=concept.get("demonstration") or "",
        visible_result=concept.get("visible_result") or "",
    )


def strip_markdown(text: str) -> str:
    text = str(text or "").strip()
    match = re.search(r"```(?:html)?\s*(.*?)```", text, re.S | re.I)
    return match.group(1).strip() if match else text


_HTML_DOC = re.compile(r"(?:<!DOCTYPE\s+html\s*>|<html\b).*?</html\s*>", re.S | re.I)


def extract_html(text: str) -> str:
    """The HTML document inside a model reply, or the reply unchanged.

    A small local model often answers with its reasoning first and the page
    after a "Final code:" line. Storing the whole reply made the Workshop accept
    prose: the quoted requirements contain ``<button`` and ``id="…"``, so every
    markup gate passed while the stored artifact was not a page at all
    (measured 2026-12-17 on qwen3:4b). The first complete document is the
    demonstration; anything outside it is commentary.
    """
    raw = strip_markdown(text)
    match = _HTML_DOC.search(raw)
    return match.group(0).strip() if match else raw


_ID_ATTR = re.compile(r"(id\s*=\s*)(['\"])([^'\"]+)\2", re.I)
_FOR_ATTR = re.compile(r"(\bfor\s*=\s*)(['\"])([^'\"]+)\2", re.I)


def dedupe_ids(html: str) -> str:
    """Rename repeated ids so a page has one target per id.

    A generated page that repeats an id makes its visible result ambiguous: the
    script's ``getElementById`` can only ever address the first one, so the
    validation gate rejects it and a bounded model repair rarely fixes it
    (measured 2026-12-17 on qwen3:4b: three attempts, ``duplicate_id`` every
    time). The first occurrence keeps its name — which is the element the script
    already resolves — and later copies get a numeric suffix. ``for=``
    attributes follow, so a label still points at its control.
    """
    counts: dict[str, int] = {}

    def repl(match: re.Match) -> str:
        name = match.group(3)
        counts[name] = counts.get(name, 0) + 1
        if counts[name] == 1:
            return match.group(0)
        return f"{match.group(1)}{match.group(2)}{name}-{counts[name]}{match.group(2)}"

    deduped = _ID_ATTR.sub(repl, html or "")
    renamed = {name for name, n in counts.items() if n > 1}

    def follow(match: re.Match) -> str:
        name = match.group(3)
        if name not in renamed:
            return match.group(0)
        return f"{match.group(1)}{match.group(2)}{name}-2{match.group(2)}"

    return _FOR_ATTR.sub(follow, deduped)


def outcome_contract(concept: dict) -> dict:
    """What the demonstration must actually do, in the creator's words.

    Markup gates cannot tell a page that reaches its payoff from one that only
    contains a button. This contract is the difference, derived from the stored
    concept: the initial state, the creator's action, the observable change, the
    progression, the payoff, the stop and the reset.
    """
    concept = concept or {}
    premise = str(concept.get("premise") or "").strip()
    demonstration = str(concept.get("demonstration") or "").strip()
    visible = str(concept.get("visible_result") or "").strip()
    progression = "Each further press advances the demonstration."
    if re.search(r"\b(again|every|until|each|multiply|round|level)\b", demonstration, re.I):
        progression = "Each further press visibly advances the demonstration."
    return {
        "initial": premise or "The demonstration opens with its control visible.",
        "action": "The creator presses the single control.",
        "expected": visible or "The visible result changes.",
        "progression": progression,
        "payoff": visible or "The promised result is on screen.",
        "stop": "The demonstration stops when the result is complete.",
        "reset": "The control can be pressed again to restart the demonstration.",
    }


def validate_outcome(html: str, contract: dict | None = None) -> list[str]:
    """Static half of the outcome contract; the browser run is the other half.

    These gates catch a page that has a control but no reset, or whose payoff
    text never appears. They do not replace driving the page: the certification
    runner does that and stores the evidence.
    """
    gates: list[str] = []
    contract = contract or {}
    if not re.search(r"id\s*=\s*['\"]clipdesk-control['\"]", html or "", re.I):
        gates.append("no_contract_control")
    if not re.search(
            r"(?:id|class)\s*=\s*['\"][^'\"]*(?:result|out|status|count|log|message)[^'\"]*['\"]",
            html or "", re.I):
        gates.append("no_contract_result")
    if not re.search(r"\b(reset|again|repeat|restart|play again)\b", html or "", re.I):
        gates.append("no_reset_path")
    payoff = str(contract.get("payoff") or "")
    words = [w for w in re.findall(r"[A-Za-z]{4,}", payoff)][:6]
    if words and not any(w.lower() in (html or "").lower() for w in words):
        gates.append("payoff_text_absent")
    return gates


def validate_demo(html: str) -> list[str]:
    """Deterministic gates. An empty list means the page is a real demo."""
    gates: list[str] = []
    if not html:
        return ["empty"]
    if len(html) > MAX_BYTES:
        gates.append("too_large")
    if not re.search(r"<button\b", html, re.I) and not re.search(r"<input\b", html, re.I):
        gates.append("no_control")
    if "<script" not in html.lower():
        gates.append("no_script")
    if re.search(r"(?:src|href)\s*=\s*['\"]?(?:https?:)?//", html, re.I):
        gates.append("external_resource")
    if re.search(r"<link\b", html, re.I):
        gates.append("external_stylesheet")
    if not re.search(
            r"(?:id|class)\s*=\s*['\"][^'\"]*(?:result|out|status|count|log|message)[^'\"]*['\"]",
            html, re.I):
        gates.append("no_visible_result")
    # A page that reads an element it never created looks fine to the markup
    # gates and then does nothing when pressed (a real generated demo used
    # #count while its result element was #clipdesk-result).
    defined = set(re.findall(r"id\s*=\s*['\"]([^'\"]+)['\"]", html, re.I))
    used = set(re.findall(r"getElementById\(\s*['\"]([^'\"]+)['\"]\s*\)", html, re.I))
    if used - defined:
        gates.append("dangling_element_reference")
    # Duplicate ids make getElementById return the first match, so the visible
    # result can silently be a different element than the script updates.
    ids = re.findall(r"id\s*=\s*['\"]([^'\"]+)['\"]", html, re.I)
    if len(ids) != len(set(ids)):
        gates.append("duplicate_id")
    # A JSON wrapper is not a demonstration page. The plain-text completion path
    # fixed the forced-JSON failure; this catches a provider that still answers
    # JSON, so a wrapper is never stored as if it were the artifact.
    if html.lstrip()[:1] in "{[":
        gates.append("json_not_html")
    # A page that ships a literal placeholder ("... our CSS ...") is a sketch,
    # not a demonstration. Measured 2026-12-17 on qwen3:4b: the extracted page
    # had a <style> block containing only an ellipsis and a crash counter, so
    # every structural gate passed on an artifact that was never built.
    if re.search(r"<style\b[^>]*>\s*(?:\.\.\.|…)\s*</style>", html, re.I | re.S) \
            or re.search(r"\bour CSS\b", html, re.I):
        gates.append("placeholder_content")
    # The result element must be reachable from the script: a control that does
    # not update the result is exactly the "press does nothing" failure.
    scripts = " ".join(re.findall(r"<script\b[^>]*>(.*?)</script>", html, re.I | re.S))
    result_ids = [i for i in ids if re.search(r"result|out|status|count|log|message", i, re.I)]
    if result_ids and scripts and not any(i in scripts for i in result_ids):
        gates.append("unreachable_outcome")
    # A page that promises a timer or a measured time but has no clock cannot
    # keep that promise; the browser run would catch it, this catches it sooner.
    if (re.search(r"\b(timer|countdown|seconds?|elapsed|reaction)\b", html, re.I)
            and not re.search(r"setTimeout|setInterval|requestAnimationFrame|"
                             r"Date\.now|performance\.now", html, re.I)):
        gates.append("broken_timer")
    # A result element that only receives identical boxes and no words is a
    # sketch, not a demonstration. Measured 2026-12-18: a generated "AI game"
    # cleared its result div and appended nine identical 60px tiles. The page
    # passed every structural gate. Require the result to carry words or a
    # canvas/svg the script actually creates.
    if result_ids and scripts:
        names = set(result_ids)
        for rid in result_ids:
            names.update(re.findall(
                rf"(?:const|let|var)\s+(\w+)\s*=\s*document\.getElementById\(\s*"
                rf"['\"]{re.escape(rid)}['\"]\s*\)", scripts))
        writes_text = any(
            re.search(rf"\b{re.escape(name)}\s*\.\s*(?:textContent|innerText)\s*=", scripts)
            or re.search(rf"getElementById\(\s*['\"]{re.escape(name)}['\"]\s*\)\s*\.\s*"
                         r"(?:textContent|innerText)", scripts)
            for name in names)
        # innerHTML composes a rich result, but assigning an empty string is a
        # clear, not content: the nine-identical-tiles sketch relies on it.
        writes_html = any(
            re.search(rf"\b{re.escape(name)}\s*\.\s*innerHTML\s*=\s*"
                      rf"(?!\s*['\"]\s*['\"])", scripts)
            or re.search(rf"getElementById\(\s*['\"]{re.escape(name)}['\"]\s*\)\s*\.\s*"
                         rf"innerHTML\s*=\s*(?!\s*['\"]\s*['\"])", scripts)
            for name in names)
        draws = re.search(r"createElement\(\s*['\"](?:canvas|svg)['\"]", scripts, re.I)
        if not (writes_text or writes_html or draws):
            gates.append("skeletal_result")
    # A fake progress bar is not a demonstration. Measured 2026-12-18: the 8B
    # answered "use AI to design a game" with "Step 1 of 10: Building game
    # prototype..." and a timer. It computed nothing and showed no artifact.
    if (re.search(r"step\s*\d+\s*of\s*\d+", html, re.I)
            or re.search(r"['\"`]\s*step\s+[^'\"`]*['\"`]\s*\+", scripts, re.I)) \
            and not re.search(r"createElement\(\s*['\"](?:canvas|svg)['\"]", scripts, re.I):
        gates.append("fake_progress")
    # A result that only cycles a fixed list of status words ("Concept
    # Generated", "Prototype Built", "Game Running") is placeholder
    # functionality, not a demonstration. Measured 2026-12-18.
    if re.search(r"(?:actions|labels|lines)\s*=\s*\[[^\]]*"
                 r"(?:generated|built|running|done|complete)", scripts, re.I) \
            and not re.search(r"createElement\(\s*['\"](?:canvas|svg)['\"]", scripts, re.I):
        gates.append("status_only_result")
    return gates


# Words every demonstration shares; sharing them says nothing about the concept.
_CONCEPT_STOP = frozenset("""
this that with from your you are will have has been being about into over under
then than when what which while where how why can could should would make made
using uses user users show shows shown press press button click clicks screen
result results count counts value values page demo demonstration concept
""".split())


def _concept_terms(concept: dict, title: str | None = None) -> set[str]:
    text = " ".join(str(x) for x in (
        title, (concept or {}).get("title"), (concept or {}).get("premise"),
        (concept or {}).get("demonstration"), (concept or {}).get("visible_result"),
        (concept or {}).get("audience_problem")) if x)
    return {w for w in re.findall(r"[a-z0-9]{4,}", text.lower())
            if w not in _CONCEPT_STOP}


def _page_terms(html: str) -> set[str]:
    body = re.sub(r"<(script|style)\b.*?</\1>", " ", html or "", flags=re.I | re.S)
    body = re.sub(r"<[^>]+>", " ", body)
    return {w for w in re.findall(r"[a-z0-9]{4,}", body.lower())
            if w not in _CONCEPT_STOP}


def validate_concept_demo(html: str, concept: dict, title: str | None = None) -> list[str]:
    """The page must demonstrate THIS concept, not a generic widget.

    Measured 2026-12-18: the 4B answered an AI-game-design concept with a
    "Press to Count" counter. Every structural gate passed; the page shared no
    term with the concept. A demonstration that cannot be recognised as the
    concept is a sketch, so it is repaired or refused.
    """
    terms = _concept_terms(concept, title)
    if not terms:
        return []
    return [] if terms & _page_terms(html) else ["off_concept"]


# ---------------------------------------------------------------------------
# Product routes: generate, revise, preview, approve
# ---------------------------------------------------------------------------
import uuid  # noqa: E402

from .users import audit  # noqa: E402

_PREVIEW_HEADERS = {
    "Content-Type": "text/html; charset=utf-8",
    "Cache-Control": "no-store",
    "X-Content-Type-Options": "nosniff",
    # Untrusted generated code runs only here, behind a strict CSP: no network,
    # no frames, no external anything.
    "Content-Security-Policy": (
        "default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; "
        "img-src data:; connect-src 'none'; frame-ancestors 'self'; base-uri 'none'"
    ),
}


def _token(version_id: str) -> str:
    secret = (settings.session_secret or "").encode()
    return hmac.new(secret, f"workshop:{version_id}".encode(), hashlib.sha256).hexdigest()[:32]


def concept_of(idea: dict) -> dict:
    """The workshop prompt fields for an idea.

    A creator's own idea carries its brief in `angle` and an empty `concept`
    until a preparation run deepens it; the demonstration must still be about
    the creator's idea, so the brief is the fallback for every concept field.
    """
    concept = idea.get("concept") if isinstance(idea.get("concept"), dict) else {}
    brief = idea.get("angle") or ""
    return {
        "title": idea.get("title") or concept.get("premise") or "The demonstration",
        "premise": concept.get("premise") or idea.get("title") or brief,
        "demonstration": concept.get("demonstration") or brief,
        "visible_result": concept.get("visible_result") or concept.get("premise") or brief,
    }


def build_prompt(concept: dict, instruction: str | None = None,
                 previous_html: str | None = None) -> str:
    base = prompt_for(concept)
    if not instruction:
        return base
    return (
        base
        + "\n\nThe creator asked for a revision:\n" + instruction
        + "\n\nHere is the current working version:\n" + (previous_html or "")
        + "\n\nReturn the FULL revised HTML only. Keep the same one-file, "
          "no-network, computed-result constraints. Never fake a result."
    )


def generate(user: dict, concept: dict, instruction: str | None = None,
             previous_html: str | None = None, max_attempts: int = REPAIR_ATTEMPTS,
             title: str | None = None):
    """Call the authorized model, validate, and repair a bounded number of times.

    Returns ``(html, meta)``. The first attempt's failure reasons are preserved
    verbatim in the raised error, so a creator can see what the model actually
    broke instead of a generic "invalid" message. Validation is never relaxed.
    """
    from .ai import run_ai

    system = ("You write tiny, self-contained, entertaining web demonstrations. "
              "Return HTML only, no markdown.")
    base = build_prompt(concept, instruction, previous_html)
    first_gates: list[str] = []
    last_gates: list[str] = []
    html = ""
    id_repaired = False
    attempts = 0
    for attempt in range(1, max(1, int(max_attempts)) + 1):
        attempts = attempt
        prompt = base if attempt == 1 else repair_prompt(base, html, last_gates)
        result, fallback = run_ai(user, "workshop", "workshop_demo", system,
                                  prompt, model=settings.creative_model,
                                  text=True, fallback_provider="longcat")
        if fallback or not result:
            raise HTTPException(503, "the creative model was unavailable; nothing was generated")
        html = extract_html(str(result))
        last_gates = validate_demo(html) + validate_concept_demo(html, concept, title)
        if "duplicate_id" in last_gates:
            # A repeated id is a mechanical defect, not a design problem: rename
            # the later copies deterministically instead of spending the repair
            # budget asking the model to try again.
            deduped = dedupe_ids(html)
            deduped_gates = (validate_demo(deduped)
                             + validate_concept_demo(deduped, concept, title))
            if len(deduped_gates) < len(last_gates):
                html, last_gates, id_repaired = deduped, deduped_gates, True
        if not last_gates:
            meta_out = {"attempts": attempts, "repaired": attempts > 1, "gates": []}
            if id_repaired:
                meta_out["id_repaired"] = True
            return html, meta_out
        if not first_gates:
            first_gates = list(last_gates)
    raise HTTPException(422, (
        f"the generated demonstration failed validation: {', '.join(first_gates)} "
        f"(first attempt; after {attempts} attempts the last failure was: "
        f"{', '.join(last_gates) or 'invalid output'})"))


def _store(cur, idea_id: str, user_id: str, html: str,
           instruction: str | None, kind: str, contract: dict | None = None) -> dict:
    version_id = str(uuid.uuid4())
    token = _token(version_id)
    cur.execute(
        "INSERT INTO workshop_versions (id, idea_id, user_id, html, instruction, "
        "kind, preview_token, outcome_contract) VALUES (%s,%s,%s,%s,%s,%s,%s,%s)",
        (version_id, idea_id, user_id, html, instruction, kind, token,
         json.dumps(contract) if contract else None))
    return {"id": version_id, "preview_path": f"/api/execution/workshop-preview/{token}"}


def _versions(cur, idea_id: str) -> list[dict]:
    cur.execute(
        "SELECT id, instruction, kind, approved, created_at, preview_token "
        "FROM workshop_versions WHERE idea_id = %s ORDER BY created_at DESC LIMIT 20",
        (idea_id,))
    return [{"id": str(r[0]), "instruction": r[1], "kind": r[2],
             "approved": bool(r[3]),
             "created_at": r[4].isoformat() if hasattr(r[4], "isoformat") else r[4],
             "preview_path": f"/api/execution/workshop-preview/{r[5]}"}
            for r in cur.fetchall()]


def _owned_idea(request: Request, idea_id: str) -> dict:
    from .ideas import load_for_viewer

    user, idea = load_for_viewer(request, idea_id)
    return {"user": user, "idea": idea}


@router.get("/execution/ideas/{idea_id}/workshop-demo")
def workshop_status(idea_id: str, request: Request):
    held = _owned_idea(request, idea_id)
    with db.session() as conn:
        with conn.cursor() as cur:
            versions = _versions(cur, idea_id)
            cur.execute("SELECT html FROM workshop_versions WHERE idea_id = %s "
                        "AND approved ORDER BY created_at DESC LIMIT 1", (idea_id,))
            row = cur.fetchone()
    current = None
    if row:
        current = {"html": row[0]}
    with db.session() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT outcome_contract, certification FROM workshop_versions "
                        "WHERE idea_id = %s AND approved ORDER BY created_at DESC LIMIT 1",
                        (idea_id,))
            approved = cur.fetchone()
    return {"idea_id": idea_id, "current": current, "versions": versions,
            "outcome_contract": (approved[0] if approved else None),
            "certification": (approved[1] if approved else None)}


@router.post("/execution/ideas/{idea_id}/workshop-demo")
def workshop_generate(idea_id: str, request: Request, payload: dict | None = None):
    """Generate the first demonstration, or a revision when an instruction is given."""
    held = _owned_idea(request, idea_id)
    user, idea = held["user"], held["idea"]
    instruction = str((payload or {}).get("instruction") or "").strip() or None
    with db.session() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT html FROM workshop_versions WHERE idea_id = %s "
                        "ORDER BY created_at DESC LIMIT 1", (idea_id,))
            row = cur.fetchone()
            previous = row[0] if row else None
    contract = outcome_contract(concept_of(idea))
    html, meta = generate(user, concept_of(idea), instruction, previous,
                          title=idea.get("title"))
    outcome_gates = validate_outcome(html, contract)
    with db.session() as conn:
        with conn.cursor() as cur:
            version = _store(cur, idea_id, user["id"], html, instruction,
                             "revise" if instruction else "generate", contract)
    audit(user["id"], "workshop.generate", "video_idea", idea_id,
          {"version_id": version["id"], "revise": bool(instruction),
           "attempts": meta["attempts"], "repaired": meta["repaired"]})
    return {"idea_id": idea_id, "version": version,
            "gates": [], "outcome_gates": outcome_gates,
            "outcome_contract": contract, "revision": bool(instruction), **meta}


@router.post("/execution/ideas/{idea_id}/workshop-demo/certify")
def workshop_certify(idea_id: str, request: Request, payload: dict | None = None):
    """Store the bounded browser certification of one version.

    The runner drives the real page and reports what it observed. This route
    never invents a pass: a missing or failed observation is stored as such.
    """
    held = _owned_idea(request, idea_id)
    user = held["user"]
    version_id = str((payload or {}).get("version_id") or "")
    evidence = (payload or {}).get("evidence")
    ok = bool((payload or {}).get("ok"))
    if not version_id or not isinstance(evidence, dict):
        raise HTTPException(422, "version_id and evidence are required")
    with db.session() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "UPDATE workshop_versions SET certification = %s "
                "WHERE id = %s AND idea_id = %s AND user_id = %s",
                (json.dumps({"ok": ok, "evidence": evidence,
                             "certified_at": __import__("datetime").datetime.now(
                                 __import__("datetime").timezone.utc).isoformat()}),
                 version_id, idea_id, user["id"]))
            if cur.rowcount == 0:
                raise HTTPException(404, "version not found")
    return {"idea_id": idea_id, "version_id": version_id, "ok": ok}


def _approve_version(idea_id: str, user: dict, version_id: str, action: str) -> dict:
    if not version_id:
        raise HTTPException(422, "version_id is required")
    with db.session() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT id FROM workshop_versions WHERE id = %s AND idea_id = %s",
                        (version_id, idea_id))
            if not cur.fetchone():
                raise HTTPException(404, "version not found")
            cur.execute("UPDATE workshop_versions SET approved = false WHERE idea_id = %s",
                        (idea_id,))
            cur.execute("UPDATE workshop_versions SET approved = true WHERE id = %s",
                        (version_id,))
    audit(user["id"], action, "video_idea", idea_id, {"version_id": version_id})
    return {"idea_id": idea_id, "approved_id": version_id}


@router.post("/execution/ideas/{idea_id}/workshop-demo/approve")
def workshop_approve(idea_id: str, request: Request, payload: dict | None = None):
    held = _owned_idea(request, idea_id)
    version_id = str((payload or {}).get("version_id") or "").strip()
    return _approve_version(idea_id, held["user"], version_id, "workshop.approve")


@router.post("/execution/ideas/{idea_id}/workshop-demo/rollback")
def workshop_rollback(idea_id: str, request: Request, payload: dict | None = None):
    """Restore an earlier working version after a bad revision.

    Versions are append-only, so the approved version moves and nothing is lost:
    rolling back is itself reversible by approving any other version.
    """
    held = _owned_idea(request, idea_id)
    version_id = str((payload or {}).get("version_id") or "").strip()
    return _approve_version(idea_id, held["user"], version_id, "workshop.rollback")


@router.get("/execution/workshop-preview/{token}", response_class=HTMLResponse)
def workshop_preview(token: str):
    if not re.fullmatch(r"[0-9a-f]{32}", token or ""):
        raise HTTPException(404, "not found")
    rows = db.read("SELECT html FROM workshop_versions WHERE preview_token = %s", (token,))
    if not rows:
        raise HTTPException(404, "not found")
    return HTMLResponse(str(rows[0][0]), headers=_PREVIEW_HEADERS)
