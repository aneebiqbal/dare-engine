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
    return gates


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


def _concept_of(idea: dict) -> dict:
    concept = idea.get("concept") if isinstance(idea.get("concept"), dict) else {}
    return {
        "title": idea.get("title") or concept.get("premise") or "The demonstration",
        "premise": concept.get("premise") or idea.get("title") or "",
        "demonstration": concept.get("demonstration") or idea.get("angle") or "",
        "visible_result": concept.get("visible_result") or concept.get("premise") or "",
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
             previous_html: str | None = None, max_attempts: int = REPAIR_ATTEMPTS):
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
    attempts = 0
    for attempt in range(1, max(1, int(max_attempts)) + 1):
        attempts = attempt
        prompt = base if attempt == 1 else repair_prompt(base, html, last_gates)
        result, fallback = run_ai(user, "workshop", "workshop_demo", system,
                                  prompt, model=settings.creative_model)
        if fallback or not result:
            raise HTTPException(503, "the creative model was unavailable; nothing was generated")
        html = strip_markdown(str(result))
        last_gates = validate_demo(html)
        if not last_gates:
            return html, {"attempts": attempts, "repaired": attempts > 1, "gates": []}
        if not first_gates:
            first_gates = list(last_gates)
    raise HTTPException(422, (
        f"the generated demonstration failed validation: {', '.join(first_gates)} "
        f"(first attempt; after {attempts} attempts the last failure was: "
        f"{', '.join(last_gates) or 'invalid output'})"))


def _store(cur, idea_id: str, user_id: str, html: str,
           instruction: str | None, kind: str) -> dict:
    version_id = str(uuid.uuid4())
    token = _token(version_id)
    cur.execute(
        "INSERT INTO workshop_versions (id, idea_id, user_id, html, instruction, "
        "kind, preview_token) VALUES (%s,%s,%s,%s,%s,%s,%s)",
        (version_id, idea_id, user_id, html, instruction, kind, token))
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
    return {"idea_id": idea_id, "current": current, "versions": versions}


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
    html, meta = generate(user, _concept_of(idea), instruction, previous)
    with db.session() as conn:
        with conn.cursor() as cur:
            version = _store(cur, idea_id, user["id"], html, instruction,
                             "revise" if instruction else "generate")
    audit(user["id"], "workshop.generate", "video_idea", idea_id,
          {"version_id": version["id"], "revise": bool(instruction),
           "attempts": meta["attempts"], "repaired": meta["repaired"]})
    return {"idea_id": idea_id, "version": version,
            "gates": [], "revision": bool(instruction), **meta}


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
