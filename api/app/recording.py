"""Scene-by-scene recording workspace, editing assembly and production exports.

Round 4 contract #6 (owner: agent I)::

    GET  /me/scripts/{script_id}/recording
    POST /me/scripts/{script_id}/recording        {scene, action, note?, take_id?}

A "script" is the script stored on a video idea (``video_ideas.script`` and its
versions in ``video_idea_versions``), so ``script_id`` is the idea id.

Scene content is always read from the SAVED script version: contract #5
``scenes`` when the script carries them, otherwise the older ``narrative``
beats. Nothing here calls a model — not on read, not on export. Rewriting or
simplifying a scene is agent E's endpoint (POST /me/scripts/{id}/scenes/{n}/
rewrite|simplify), which writes a new script version; the workspace only says
whether that endpoint exists on this server.

Progress is stored per (script, scene) together with the fingerprint of the
recordable content it was set against. When a later version changes what is
said or shown in a scene, the old status is reported as stale and the scene
counts as still to record — progress is never carried onto different words.
"""
from __future__ import annotations

import datetime
import hashlib
import json
import pathlib
import re
import shutil
import tempfile
import uuid

from fastapi import APIRouter, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, Response
from starlette.background import BackgroundTask

from . import db, storage
from .users import audit

router = APIRouter()

STATUSES = ("todo", "recorded", "skipped")
ACTIONS = ("mark_recorded", "mark_todo", "skip", "note", "select_take")
NOTE_MAX = 2000
TAKE_SUFFIXES = (".mp4", ".mov", ".m4v", ".mkv", ".webm", ".wav", ".m4a", ".mp3", ".aac")
TAKES_PER_SCENE_MAX = 20
WORDS_PER_SECOND = 2.5  # ~150 wpm, used only when a scene stores no duration
PDF_KINDS = ("book", "recording", "editing")
UPLOAD_CHUNK = 1024 * 1024

# Agent E's per-scene endpoints. The workspace offers the buttons only when the
# route is registered on this server; the web client also degrades on 404.
_SCENE_ACTION_ROUTE = re.compile(r"^/me/scripts/\{[^}]+\}/scenes/\{[^}]+\}/(rewrite|simplify)$")


# =====================================================================
# Scenes from the saved script (pure)
# =====================================================================

def _s(value) -> str:
    return value.strip() if isinstance(value, str) else ""


def _strings(values) -> list[str]:
    out: list[str] = []
    if isinstance(values, str):
        values = [values]
    for v in values or []:
        if isinstance(v, dict):
            v = v.get("text") or v.get("item") or v.get("title") or v.get("description")
        v = _s(v)
        if v and v not in out:
            out.append(v)
    return out


_SENTENCE = re.compile(r"(?<=[.!?؟۔])\s+")


def sentences(text: str) -> list[str]:
    """Short spoken lines from a narration paragraph (English and Urdu stops)."""
    return [p.strip() for p in _SENTENCE.split(_s(text)) if p.strip()]


def _words(lines: list[str]) -> int:
    return sum(len(line.split()) for line in lines)


def scene_fingerprint(scene: dict) -> str:
    """Hash of what is recorded: the words said and what is shown/done.

    Edit notes, sound cues and B-roll are deliberately excluded — changing how
    a scene is cut does not make its recorded take wrong.
    """
    basis = json.dumps({
        "say": [" ".join(line.split()) for line in scene.get("say") or []],
        "show": " ".join(_s(scene.get("show")).split()),
        "action": " ".join(_s(scene.get("action")).split()),
    }, ensure_ascii=False, sort_keys=True)
    return hashlib.sha1(basis.encode("utf-8")).hexdigest()[:16]


def _match_shot(text: str, scene: dict) -> bool:
    from .pdf import match_shot_to_beat

    return match_shot_to_beat(text, [{"visual": scene.get("show")}]) == 0


def normalize_scenes(script: dict | None) -> tuple[str, list[dict]]:
    """(source, scenes) for one saved script. Pure; never invents content.

    ``source`` is ``"scenes"`` for a contract-#5 script and ``"narrative"`` for
    an older script whose beats are read as scenes. Missing fields stay empty.
    """
    script = script if isinstance(script, dict) else {}
    raw_scenes = [s for s in script.get("scenes") or [] if isinstance(s, dict)]
    shots = _strings(script.get("shot_list"))
    out: list[dict] = []
    if raw_scenes:
        source = "scenes"
        for i, raw in enumerate(raw_scenes, start=1):
            say = _strings(raw.get("say"))
            if not say and _s(raw.get("narration")):
                say = sentences(raw.get("narration"))
            out.append({
                "n": i,
                "purpose": _s(raw.get("purpose")) or _s(raw.get("beat")) or f"Scene {i}",
                "duration_s": raw.get("duration_s") or raw.get("duration_seconds"),
                "say": say,
                "show": _s(raw.get("show")) or _s(raw.get("visual")),
                "action": _s(raw.get("action")),
                "camera": _s(raw.get("camera")),
                "broll": _strings(raw.get("broll")),
                "edit": _s(raw.get("edit")),
                "sound_cue": _s(raw.get("sound_cue")),
                "humor_cue": _s(raw.get("humor_cue")),
                "transition": _s(raw.get("transition")),
                "on_screen": _s(raw.get("on_screen") or raw.get("on_screen_text")),
                "depends_on_real_result": bool(raw.get("depends_on_real_result")),
                "result_placeholder": _s(raw.get("result_placeholder")),
                "stored_n": raw.get("n"),
            })
    else:
        source = "narrative"
        beats = [b for b in script.get("narrative") or [] if isinstance(b, dict)]
        for i, beat in enumerate(beats, start=1):
            out.append({
                "n": i,
                "purpose": _s(beat.get("beat")) or f"Beat {i}",
                "duration_s": beat.get("duration_seconds"),
                "say": sentences(beat.get("narration")),
                "show": _s(beat.get("visual")),
                "action": "", "camera": "", "broll": [], "edit": "",
                "sound_cue": "", "humor_cue": "", "transition": "",
                "on_screen": _s(beat.get("on_screen") or beat.get("on_screen_text")),
                "depends_on_real_result": False, "result_placeholder": "",
                "stored_n": None,
            })
    start = 0
    for scene in out:
        try:
            dur = int(round(float(scene["duration_s"] or 0)))
        except (TypeError, ValueError):
            dur = 0
        scene["duration_estimated"] = dur <= 0
        if dur <= 0:
            dur = max(3, round(_words(scene["say"]) / WORDS_PER_SECOND)) if scene["say"] else 0
        scene["duration_s"] = dur
        scene["start_s"] = start
        start += dur
        scene["words"] = _words(scene["say"])
        scene["shots"] = [s for s in shots if _match_shot(s, scene)]
        scene["fingerprint"] = scene_fingerprint(scene)
    return source, out


def scene_brief(scene: dict) -> dict:
    """The things the creator needs for one scene, from the saved fields only.

    Script-wide preparation (recording prep, demo requirements) is shown once
    in the workspace's "Before you start" list rather than guessed onto a
    scene by keyword.
    """
    from .pdf import scene_assets

    record = [x for x in (scene.get("action"), scene.get("camera") and f"Camera: {scene['camera']}") if x]
    assets = scene_assets(scene)
    prepare: list[str] = []
    if scene.get("depends_on_real_result"):
        prepare.append("Run it for real first — this scene reports a result that must be "
                       "recorded, not scripted.")
    prepare += [f"Capture B-roll: {item}" for item in scene.get("broll") or []]
    editing = [f"{label}: {value}" for label, value in (
        ("Edit", scene.get("edit")), ("Sound", scene.get("sound_cue")),
        ("Humour", scene.get("humor_cue")), ("Transition", scene.get("transition")),
        ("On screen", scene.get("on_screen")),
    ) if value]
    return {
        "say": scene.get("say") or [],
        "show": scene.get("show") or "",
        "record": record,
        "prepare": prepare,
        "duration_s": scene.get("duration_s") or 0,
        "duration_estimated": bool(scene.get("duration_estimated")),
        "assets": assets,
        "editing": editing,
    }


# =====================================================================
# The workspace (pure assembly from stored rows)
# =====================================================================

def _iso(value) -> str | None:
    if isinstance(value, (datetime.datetime, datetime.date)):
        return value.isoformat()
    return value


def workspace(idea: dict, states: dict[int, dict], takes: list[dict], *,
              capabilities: dict | None = None) -> dict:
    """The recording workspace for the idea's saved script version."""
    from . import ideas as idea_store

    script = idea.get("script") if isinstance(idea.get("script"), dict) else {}
    source, scenes = normalize_scenes(script)
    by_scene: dict[int, list[dict]] = {}
    for take in takes:
        by_scene.setdefault(int(take["scene_n"]), []).append(take)
    rows = []
    counts = {"recorded": 0, "skipped": 0, "todo": 0, "stale": 0}
    recorded_seconds = 0
    for scene in scenes:
        state = states.get(scene["n"]) or {}
        stored = state.get("status") if state.get("status") in STATUSES else "todo"
        stale = bool(stored != "todo" and state.get("scene_fingerprint")
                     and state.get("scene_fingerprint") != scene["fingerprint"])
        status = "todo" if stale else stored
        counts[status] += 1
        counts["stale"] += int(stale)
        if status == "recorded":
            recorded_seconds += scene["duration_s"]
        scene_takes = [{
            **t,
            "stale": bool(t.get("scene_fingerprint")
                          and t.get("scene_fingerprint") != scene["fingerprint"]),
            "selected": bool(state.get("selected_take_id")
                             and state.get("selected_take_id") == t["id"]),
        } for t in by_scene.get(scene["n"], [])]
        rows.append({
            **{k: v for k, v in scene.items() if k != "stored_n"},
            "brief": scene_brief(scene),
            "progress": {
                "status": status,
                "stored_status": stored,
                "stale": stale,
                "note": state.get("note"),
                "selected_take_id": state.get("selected_take_id"),
                "updated_at": _iso(state.get("updated_at")),
                "set_on_version": state.get("script_version"),
                "takes": scene_takes,
            },
        })
    total = len(rows)
    done = counts["recorded"] + counts["skipped"]
    current = next((r["n"] for r in rows if r["progress"]["status"] == "todo"),
                   rows[-1]["n"] if rows else None)
    concept = idea.get("concept") if isinstance(idea.get("concept"), dict) else {}
    return {
        "script_id": idea.get("id"),
        "idea_id": idea.get("id"),
        "title": idea.get("title"),
        "language": idea.get("language"),
        "platform": idea.get("platform"),
        "channel_name": idea.get("channel_name"),
        "script_version": idea.get("current_version"),
        "script_fingerprint": idea_store.script_fingerprint(script) if script else "",
        "approved": idea_store.approval_is_current(idea),
        "source": source,
        "hook": _s(script.get("hook")),
        "payoff": _s(script.get("payoff")),
        "premise": _s(concept.get("premise_sentence") or concept.get("premise")),
        "prepare": {
            "recording_prep": _strings(script.get("recording_prep")),
            "demo_requirements": _strings(script.get("demo_requirements")),
            "broll_requirements": _strings(script.get("broll_requirements")),
            "required_resources": _strings(concept.get("required_resources")),
        },
        "scenes": rows,
        "current_scene": current,
        "progress": {
            "total": total, "done": done, **counts,
            "percent": round(100 * done / total) if total else 0,
            "takes": len(takes),
            "planned_seconds": sum(r["duration_s"] for r in rows),
            "recorded_seconds": recorded_seconds,
        },
        "capabilities": capabilities or {"rewrite": False, "simplify": False},
        "versions": [v.get("version") for v in idea.get("versions") or []
                     if isinstance(v, dict)],
    }


def validate_action(payload: dict, scenes: list[dict], take_ids: set[str]) -> dict:
    """Check one POST body against the saved scenes. Raises ValueError."""
    payload = payload or {}
    action = payload.get("action")
    if action not in ACTIONS:
        raise ValueError(f"action must be one of {', '.join(ACTIONS)}")
    try:
        n = int(payload.get("scene"))
    except (TypeError, ValueError):
        raise ValueError("scene must be a scene number")
    if not any(s["n"] == n for s in scenes):
        raise ValueError(f"scene {n} is not in this script version")
    out: dict = {"action": action, "scene": n}
    if action == "note":
        note = payload.get("note")
        if note is not None and not isinstance(note, str):
            raise ValueError("note must be text")
        out["note"] = (note or "").strip()[:NOTE_MAX] or None
    if action == "select_take":
        take_id = str(payload.get("take_id") or "")
        if take_id not in take_ids:
            raise ValueError("take_id is not a take of this scene")
        out["take_id"] = take_id
    return out


# =====================================================================
# Storage access
# =====================================================================

def _load(request: Request, script_id: str, version: int | None = None) -> tuple[dict, dict]:
    """(user, idea) for a viewer; with ``version`` the idea carries that saved
    version's script and claims instead of the current one."""
    from . import ideas as idea_store

    user, idea = idea_store.load_for_viewer(request, script_id)
    if version is not None and version != idea.get("current_version"):
        rows = db.read("SELECT script, claims FROM video_idea_versions "
                       "WHERE idea_id = %s AND version = %s", (script_id, version))
        if not rows:
            raise HTTPException(404, f"script version {version} not found")
        idea = {**idea, "script": rows[0][0], "claims": rows[0][1] or [],
                "current_version": version}
    return user, idea


def _states(idea_id: str) -> dict[int, dict]:
    try:
        rows = db.read(
            "SELECT scene_n, status, note, selected_take_id, script_version, "
            "scene_fingerprint, updated_at FROM recording_scene_state WHERE idea_id = %s",
            (idea_id,),
        )
    except Exception as exc:  # before 0100 is applied
        if "recording_scene_state" in str(exc):
            return {}
        raise
    return {int(r[0]): {"status": r[1], "note": r[2],
                        "selected_take_id": str(r[3]) if r[3] else None,
                        "script_version": r[4], "scene_fingerprint": r[5],
                        "updated_at": r[6]} for r in rows}


def _takes(idea_id: str) -> list[dict]:
    try:
        rows = db.read(
            "SELECT t.id, t.scene_n, t.recording_id, t.note, t.script_version, "
            "t.scene_fingerprint, t.created_at, r.filename, r.duration_seconds, "
            "r.width, r.height, r.storage_key IS NOT NULL "
            "FROM recording_takes t LEFT JOIN studio_recordings r ON r.id = t.recording_id "
            "WHERE t.idea_id = %s ORDER BY t.scene_n, t.created_at",
            (idea_id,),
        )
    except Exception as exc:
        if "recording_takes" in str(exc):
            return []
        raise
    out = []
    for r in rows:
        out.append({
            "id": str(r[0]), "scene_n": int(r[1]),
            "recording_id": str(r[2]) if r[2] else None,
            "file_ref": f"/me/scripts/{idea_id}/recording/takes/{r[0]}/file" if r[11] else None,
            "note": r[3], "script_version": r[4], "scene_fingerprint": r[5],
            "at": _iso(r[6]), "filename": r[7],
            "duration_seconds": r[8], "width": r[9], "height": r[10],
        })
    return out


def capabilities(request: Request) -> dict:
    found = {"rewrite": False, "simplify": False}
    for route in getattr(request.app, "routes", []):
        m = _SCENE_ACTION_ROUTE.match(getattr(route, "path", "") or "")
        if m and "POST" in (getattr(route, "methods", None) or set()):
            found[m.group(1)] = True
    return found


def _sync_checklist(cur, idea: dict, scene_n: int, done: bool) -> None:
    """Mirror the scene status onto the production checklist the board reads
    (narrative beat keys), so the board's "every scene ticked" gate agrees."""
    from .production import scene_key

    beats = [b for b in ((idea.get("script") or {}).get("narrative") or []) if isinstance(b, dict)]
    if 1 <= scene_n <= len(beats):
        cur.execute(
            "UPDATE video_ideas SET checklist = coalesce(checklist, '{}'::jsonb) || %s::jsonb "
            "WHERE id = %s",
            (json.dumps({scene_key(scene_n, beats[scene_n - 1]): done}), idea["id"]),
        )


# =====================================================================
# Routes: recording progress (contract #6)
# =====================================================================

@router.get("/me/scripts/{script_id}/recording")
def get_recording(script_id: str, request: Request):
    """Scene-by-scene recording workspace for the saved current version."""
    _user, idea = _load(request, script_id)
    return workspace(idea, _states(script_id), _takes(script_id),
                     capabilities=capabilities(request))


@router.post("/me/scripts/{script_id}/recording")
def post_recording(script_id: str, request: Request, payload: dict):
    """Mark recorded / to do / skipped, add a note, or choose a take."""
    from . import ideas as idea_store

    user, idea = _load(request, script_id)
    _source, scenes = normalize_scenes(idea.get("script"))
    if not scenes:
        raise HTTPException(409, "this script has no saved scenes to record yet")
    takes = _takes(script_id)
    n_hint = (payload or {}).get("scene")
    take_ids = {t["id"] for t in takes if str(t["scene_n"]) == str(n_hint)}
    try:
        act = validate_action(payload, scenes, take_ids)
    except ValueError as exc:
        raise HTTPException(422, str(exc))
    scene = next(s for s in scenes if s["n"] == act["scene"])
    status = {"mark_recorded": "recorded", "mark_todo": "todo", "skip": "skipped"}.get(act["action"])
    with db.session() as conn, conn.cursor() as cur:
        cur.execute(
            "INSERT INTO recording_scene_state (idea_id, scene_n, status, note, "
            "selected_take_id, script_version, scene_fingerprint, updated_by) "
            "VALUES (%s, %s, coalesce(%s, 'todo'), %s, %s, %s, %s, %s) "
            "ON CONFLICT (idea_id, scene_n) DO UPDATE SET "
            "status = CASE WHEN %s::text IS NULL THEN recording_scene_state.status ELSE %s END, "
            "note = CASE WHEN %s THEN %s ELSE recording_scene_state.note END, "
            "selected_take_id = CASE WHEN %s THEN %s::uuid "
            "  ELSE recording_scene_state.selected_take_id END, "
            "script_version = CASE WHEN %s::text IS NULL THEN recording_scene_state.script_version "
            "  ELSE %s END, "
            "scene_fingerprint = CASE WHEN %s::text IS NULL "
            "  THEN recording_scene_state.scene_fingerprint ELSE %s END, "
            "updated_by = %s, updated_at = now()",
            (
                script_id, act["scene"], status, act.get("note"), act.get("take_id"),
                idea.get("current_version"), scene["fingerprint"], user["id"],
                status, status,
                act["action"] == "note", act.get("note"),
                act["action"] == "select_take", act.get("take_id"),
                status, idea.get("current_version"),
                status, scene["fingerprint"],
                user["id"],
            ),
        )
        if status is not None:
            _sync_checklist(cur, idea, act["scene"], status != "todo")
    audit(user["id"], f"recording.{act['action']}", "video_idea", script_id,
          {"scene": act["scene"], "version": idea.get("current_version")})
    idea_store._invalidate_dashboard(user["id"], idea.get("owner_id"), idea.get("assignee_id"))
    fresh = idea_store.get_idea(script_id) or idea
    fresh.setdefault("channel_name", idea.get("channel_name"))
    fresh.setdefault("versions", idea.get("versions"))
    return workspace(fresh, _states(script_id), _takes(script_id),
                     capabilities=capabilities(request))


def _scene_or_404(idea: dict, n: int) -> dict:
    _source, scenes = normalize_scenes(idea.get("script"))
    scene = next((s for s in scenes if s["n"] == n), None)
    if scene is None:
        raise HTTPException(404, f"scene {n} is not in this script version")
    return scene


def _insert_take(cur, idea: dict, scene: dict, user_id: str, recording_id: str,
                 note: str | None) -> str:
    cur.execute("SELECT count(*) FROM recording_takes WHERE idea_id = %s AND scene_n = %s",
                (idea["id"], scene["n"]))
    if cur.fetchone()[0] >= TAKES_PER_SCENE_MAX:
        raise HTTPException(409, f"at most {TAKES_PER_SCENE_MAX} takes per scene")
    cur.execute(
        "INSERT INTO recording_takes (idea_id, scene_n, recording_id, user_id, note, "
        "script_version, scene_fingerprint) VALUES (%s, %s, %s, %s, %s, %s, %s) RETURNING id",
        (idea["id"], scene["n"], recording_id, user_id, (note or "").strip()[:NOTE_MAX] or None,
         idea.get("current_version"), scene["fingerprint"]),
    )
    return str(cur.fetchone()[0])


@router.post("/me/scripts/{script_id}/recording/scenes/{n}/takes")
async def upload_take(script_id: str, n: int, request: Request,
                      file: UploadFile = File(...), note: str | None = Form(None)):
    """Attach a new take: the file goes through the existing recording storage
    (studio_recordings, owned by the uploader) and must be a readable video or
    audio file — ffprobe checks it before anything is stored."""
    from .studio import _probe, require_disk

    user, idea = _load(request, script_id)
    scene = _scene_or_404(idea, n)
    suffix = pathlib.Path(file.filename or "take.mp4").suffix.lower() or ".mp4"
    if suffix not in TAKE_SUFFIXES:
        raise HTTPException(415, f"unsupported file type {suffix}; use one of "
                                 f"{', '.join(TAKE_SUFFIXES)}")
    recording_id = str(uuid.uuid4())
    key = f"recordings/{user['id']}/take-{recording_id}{suffix}"
    with tempfile.TemporaryDirectory(prefix="take-") as tmp:
        require_disk(tmp)
        local = pathlib.Path(tmp) / f"take{suffix}"
        with open(local, "wb") as out:
            while chunk := await file.read(UPLOAD_CHUNK):
                out.write(chunk)
        specs = _probe(str(local))
        storage.put_file(key, str(local))
    filename = (file.filename or f"take{suffix}")[:200]
    with db.session() as conn, conn.cursor() as cur:
        cur.execute(
            "INSERT INTO studio_recordings (id, user_id, filename, storage_key, "
            "duration_seconds, width, height) VALUES (%s, %s, %s, %s, %s, %s, %s)",
            (recording_id, user["id"], filename, key, specs["duration_seconds"],
             specs["width"], specs["height"]),
        )
        take_id = _insert_take(cur, idea, scene, user["id"], recording_id, note)
    audit(user["id"], "recording.take", "video_idea", script_id,
          {"scene": n, "take": take_id, "recording": recording_id})
    return {"take_id": take_id, "recording_id": recording_id, "scene": n,
            "filename": filename, **specs}


@router.post("/me/scripts/{script_id}/recording/scenes/{n}/takes/attach")
def attach_take(script_id: str, n: int, request: Request, payload: dict):
    """Attach a recording the caller already uploaded (owned rows only)."""
    from . import ideas as idea_store

    user, idea = _load(request, script_id)
    scene = _scene_or_404(idea, n)
    recording_id = str((payload or {}).get("recording_id") or "")
    if not idea_store._is_uuid(recording_id) or not idea_store._recording_owned(user["id"], recording_id):
        raise HTTPException(404, "recording not found")
    with db.session() as conn, conn.cursor() as cur:
        take_id = _insert_take(cur, idea, scene, user["id"], recording_id,
                               (payload or {}).get("note"))
    audit(user["id"], "recording.take", "video_idea", script_id,
          {"scene": n, "take": take_id, "recording": recording_id})
    return {"take_id": take_id, "recording_id": recording_id, "scene": n}


def _stream_key(key: str, filename: str, media_type: str) -> FileResponse:
    tmpdir = pathlib.Path(tempfile.mkdtemp(prefix="rec-dl-"))
    local = tmpdir / (pathlib.Path(key).name or "file")
    try:
        storage.get_file(key, str(local))
    except Exception:
        shutil.rmtree(tmpdir, ignore_errors=True)
        raise HTTPException(404, "file not found in storage")
    return FileResponse(local, media_type=media_type, filename=filename,
                        background=BackgroundTask(shutil.rmtree, tmpdir, True))


@router.get("/me/scripts/{script_id}/recording/takes/{take_id}/file")
def take_file(script_id: str, take_id: str, request: Request):
    from . import ideas as idea_store

    _user, idea = _load(request, script_id)
    if not idea_store._is_uuid(take_id):
        raise HTTPException(404, "take not found")
    rows = db.read(
        "SELECT r.storage_key, r.filename FROM recording_takes t "
        "JOIN studio_recordings r ON r.id = t.recording_id "
        "WHERE t.id = %s AND t.idea_id = %s", (take_id, idea["id"]))
    if not rows:
        raise HTTPException(404, "take not found")
    key, filename = rows[0]
    suffix = pathlib.Path(key).suffix.lower()
    media = "audio/mpeg" if suffix == ".mp3" else ("audio/wav" if suffix == ".wav" else
                                                   "audio/mp4" if suffix in (".m4a", ".aac") else "video/mp4")
    return _stream_key(key, filename or pathlib.Path(key).name, media)


# =====================================================================
# Production exports: PDFs and the publishing package
# =====================================================================

def recording_summary(idea: dict, states: dict[int, dict], takes: list[dict]) -> list[dict]:
    """Per-scene status + takes for the editing hand-off (stored rows only)."""
    ws = workspace(idea, states, takes)
    return [{"n": s["n"], "purpose": s["purpose"], "status": s["progress"]["status"],
             "stale": s["progress"]["stale"], "note": s["progress"]["note"],
             "takes": [{"filename": t.get("filename"), "duration_seconds": t.get("duration_seconds"),
                        "selected": t.get("selected"), "note": t.get("note")}
                       for t in s["progress"]["takes"]]}
            for s in ws["scenes"]]


def _latest_assembly(idea_id: str) -> dict | None:
    try:
        rows = db.read(
            "SELECT id, state, stage, result, error, script_version, created_at, updated_at, "
            "preview_key IS NOT NULL, export_key IS NOT NULL, captions_key IS NOT NULL "
            "FROM edit_assemblies WHERE idea_id = %s ORDER BY created_at DESC LIMIT 1",
            (idea_id,))
    except Exception as exc:
        if "edit_assemblies" in str(exc):
            return None
        raise
    return _assembly_row(idea_id, rows[0]) if rows else None


def _assembly_row(idea_id: str, r) -> dict:
    aid = str(r[0])
    base = f"/me/scripts/{idea_id}/edit/{aid}"
    return {
        "id": aid, "state": r[1], "stage": r[2], "result": r[3], "error": r[4],
        "script_version": r[5], "created_at": _iso(r[6]), "updated_at": _iso(r[7]),
        "files": {
            "preview": f"{base}/preview" if r[8] else None,
            "export": f"{base}/export" if r[9] else None,
            "captions": f"{base}/captions" if r[10] else None,
            "decisions": f"{base}/decisions" if r[3] else None,
        },
    }


def export_dossier(user: dict, idea: dict) -> tuple[dict, list[dict]]:
    """(dossier, records) for an export. Reads stored rows only; no model."""
    from . import dossier as dossier_store
    from . import ideas as idea_store

    channel, creator, records = idea_store._production_context(user, idea)
    doc = dossier_store.build(idea, channel=channel, creator=creator, records=records)
    doc["recording_progress"] = recording_summary(idea, _states(idea["id"]), _takes(idea["id"]))
    latest = _latest_assembly(idea["id"])
    if latest and latest.get("state") == "done" and latest.get("script_version") == idea.get("current_version"):
        doc["edit_decisions"] = (latest.get("result") or {}).get("decisions")
    return doc, records


def _slug(text: str | None) -> str:
    return re.sub(r"[^a-z0-9]+", "-", (text or "script").lower()).strip("-")[:60] or "script"


@router.get("/me/scripts/{script_id}/pdf")
def script_pdf(script_id: str, request: Request, kind: str = "book", version: int | None = None):
    """Production book (``book``), recording script (``recording``) or editing
    hand-off (``editing``) for the exact saved version. Never calls a model."""
    from . import pdf as pdf_store

    if kind not in PDF_KINDS:
        raise HTTPException(422, f"kind must be one of {', '.join(PDF_KINDS)}")
    user, idea = _load(request, script_id, version)
    if not idea.get("script"):
        raise HTTPException(409, "this idea has no saved script to export yet")
    doc, records = export_dossier(user, idea)
    try:
        data = pdf_store.render(doc, records=records, claims=idea.get("claims"), kind=kind)
    except RuntimeError as exc:
        raise HTTPException(503, str(exc))
    v = idea.get("current_version") or 1
    try:
        audit(user["id"], "idea.dossier.pdf", "video_idea", script_id,
              {"version": v, "kind": kind, "title": (idea.get("title") or "")[:200]})
    except Exception:
        pass
    name = {"book": "production-book", "recording": "recording-script",
            "editing": "editing-handoff"}[kind]
    return Response(content=data, media_type="application/pdf", headers={
        "Content-Disposition": f'attachment; filename="{_slug(idea.get("title"))}-{name}-v{v}.pdf"',
        "X-Clipdesk-Script-Version": str(v),
    })


def chapters_from_scenes(scenes: list[dict]) -> dict:
    """YouTube chapters from the saved scene timings (planned, not measured)."""
    from .production import chapters

    return chapters([{"beat": s["purpose"], "duration_seconds": s["duration_s"]} for s in scenes])


def publishing_package(idea: dict, dossier: dict) -> dict:
    """Title/description/metadata package from the saved script. No posting."""
    from .production import suggested_tags

    script = idea.get("script") if isinstance(idea.get("script"), dict) else {}
    concept = idea.get("concept") if isinstance(idea.get("concept"), dict) else {}
    packaging = dossier.get("packaging") or {}
    fact = dossier.get("fact_checking") or {}
    _source, scenes = normalize_scenes(script)
    chapters = chapters_from_scenes(scenes)
    alternatives = []
    for item in concept.get("packaging") or []:
        if isinstance(item, dict) and _s(item.get("title")):
            thumb = item.get("thumbnail") if isinstance(item.get("thumbnail"), dict) else {}
            alternatives.append({"title": _s(item["title"]), "thumbnail": thumb})
    description = _s(packaging.get("description_draft"))
    sources = [e for e in (dossier.get("why_this_video") or {}).get("evidence") or []
               if isinstance(e, dict) and e.get("url")]
    full_description = description
    if chapters["valid"]:
        full_description += "\n\nChapters\n" + chapters["text"]
    if sources:
        full_description += "\n\nSources\n" + "\n".join(
            f"- {e.get('title') or e['url']}: {e['url']}" for e in sources)
    open_claims = len(fact.get("unresolved_claims") or [])
    return {
        "script_id": idea.get("id"),
        "script_version": idea.get("current_version"),
        "approved": bool(dossier.get("approval_current")),
        "platform": idea.get("platform") or "youtube_long",
        "title": packaging.get("title") or idea.get("title"),
        "alternative_titles": packaging.get("alternative_titles") or [],
        "packaging_alternatives": alternatives,
        "thumbnails": packaging.get("thumbnails") or [],
        "description": description,
        "description_saved": bool(packaging.get("description_saved")),
        "description_with_chapters": full_description.strip(),
        "chapters": chapters,
        "tags": suggested_tags(idea, script, (dossier.get("preparation") or {}).get("software") or []),
        "shorts": packaging.get("shorts") or [],
        "language": idea.get("language"),
        "fact_check": {
            "unresolved": open_claims,
            "outcome_pending": bool(fact.get("outcome_pending")),
            "ready": open_claims == 0 and not fact.get("outcome_pending"),
            "note": fact.get("note"),
        },
        "sources": sources,
        "posting": "not performed — ClipDesk prepares the package; you publish it yourself",
    }


def publishing_text(pkg: dict) -> str:
    lines = [f"TITLE\n{pkg.get('title') or ''}", ""]
    if pkg.get("alternative_titles"):
        lines += ["ALTERNATIVE TITLES", *[f"- {t}" for t in pkg["alternative_titles"]], ""]
    lines += ["DESCRIPTION", pkg.get("description_with_chapters") or "(no saved description)", ""]
    if pkg.get("tags"):
        lines += ["TAGS", ", ".join(pkg["tags"]), ""]
    for i, short in enumerate(pkg.get("shorts") or [], start=1):
        lines += [f"SHORT {i}: {short.get('title') or ''}", short.get("script") or short.get("hook") or "", ""]
    fc = pkg.get("fact_check") or {}
    lines += ["FACT CHECK", "ready" if fc.get("ready") else
              f"NOT READY — {fc.get('unresolved', 0)} unresolved claim(s)"
              + ("; experiment outcome pending" if fc.get("outcome_pending") else ""), ""]
    lines.append(f"Script version v{pkg.get('script_version')} · {pkg.get('posting')}")
    return "\n".join(lines).strip() + "\n"


@router.get("/me/scripts/{script_id}/publishing")
def script_publishing(script_id: str, request: Request, format: str = "json",
                      version: int | None = None):
    user, idea = _load(request, script_id, version)
    if not idea.get("script"):
        raise HTTPException(409, "this idea has no saved script yet")
    doc, _records = export_dossier(user, idea)
    pkg = publishing_package(idea, doc)
    if format == "txt":
        v = idea.get("current_version") or 1
        return Response(content=publishing_text(pkg), media_type="text/plain; charset=utf-8",
                        headers={"Content-Disposition":
                                 f'attachment; filename="{_slug(idea.get("title"))}-publishing-v{v}.txt"'})
    if format != "json":
        raise HTTPException(422, "format must be json or txt")
    return pkg


# =====================================================================
# Editing assembly: queue + read back (the work runs in the media worker)
# =====================================================================

def assembly_plan(idea: dict, states: dict[int, dict], takes: list[dict]) -> dict:
    """Snapshot of the saved scenes and their takes for one editing run."""
    from . import ideas as idea_store

    script = idea.get("script") if isinstance(idea.get("script"), dict) else {}
    source, scenes = normalize_scenes(script)
    usable = [t for t in takes if t.get("recording_id")]
    if not usable:
        raise ValueError("attach at least one take before assembling the edit")
    rows = db.read("SELECT id, storage_key FROM studio_recordings WHERE id = ANY(%s::uuid[])",
                   ([t["recording_id"] for t in usable],))
    keys = {str(r[0]): r[1] for r in rows}
    beats = [b for b in script.get("narrative") or [] if isinstance(b, dict)]
    return {
        "idea_id": idea.get("id"),
        "title": idea.get("title"),
        "language": idea.get("language"),
        "script_version": idea.get("current_version"),
        "script_fingerprint": idea_store.script_fingerprint(script),
        "source": source,
        # `aliases`: the matching narrative beat name, which saved Shorts cite.
        "scenes": [{**{k: s[k] for k in ("n", "purpose", "duration_s", "say", "show", "broll",
                                         "edit", "sound_cue", "transition", "on_screen",
                                         "fingerprint")},
                    "aliases": [_s(beats[s["n"] - 1].get("beat"))] if s["n"] <= len(beats) else []}
                   for s in scenes],
        "takes": [{"id": t["id"], "scene_n": t["scene_n"], "filename": t.get("filename"),
                   "storage_key": keys.get(t["recording_id"]),
                   "duration_seconds": t.get("duration_seconds"),
                   "scene_fingerprint": t.get("scene_fingerprint")}
                  for t in usable if keys.get(t["recording_id"])],
        "selected": {str(n): s["selected_take_id"] for n, s in states.items()
                     if s.get("selected_take_id")},
        "skipped": [n for n, s in states.items() if s.get("status") == "skipped"],
        "shorts": [s for s in script.get("shorts") or [] if isinstance(s, dict)],
    }


@router.post("/me/scripts/{script_id}/edit")
def start_edit(script_id: str, request: Request):
    user, idea = _load(request, script_id)
    try:
        plan = assembly_plan(idea, _states(script_id), _takes(script_id))
    except ValueError as exc:
        raise HTTPException(409, str(exc))
    with db.session() as conn, conn.cursor() as cur:
        cur.execute(
            "SELECT id FROM edit_assemblies WHERE idea_id = %s AND state IN ('queued', 'running')",
            (script_id,))
        if cur.fetchone():
            raise HTTPException(409, "an edit assembly is already running for this script")
        cur.execute(
            "INSERT INTO edit_assemblies (idea_id, user_id, script_version, script_fingerprint, plan) "
            "VALUES (%s, %s, %s, %s, %s) RETURNING id",
            (script_id, user["id"], plan["script_version"], plan["script_fingerprint"],
             json.dumps(plan, ensure_ascii=False)))
        aid = str(cur.fetchone()[0])
        cur.execute("INSERT INTO jobs (kind, payload, idempotency_key) VALUES (%s, %s, %s)",
                    ("assemble_edit", json.dumps({"assembly_id": aid}), f"assemble:{aid}"))
    audit(user["id"], "recording.edit", "video_idea", script_id, {"assembly": aid})
    return _latest_assembly(script_id)


@router.get("/me/scripts/{script_id}/edit")
def get_edit(script_id: str, request: Request):
    _user, idea = _load(request, script_id)
    latest = _latest_assembly(script_id)
    return {"assembly": latest,
            "stale": bool(latest and latest.get("script_version") != idea.get("current_version"))}


_ARTIFACTS = {"preview": ("preview_key", "video/mp4", "preview.mp4"),
              "export": ("export_key", "video/mp4", "export.mp4"),
              "captions": ("captions_key", "application/x-subrip", "captions.srt")}


@router.get("/me/scripts/{script_id}/edit/{assembly_id}/{artifact}")
def edit_artifact(script_id: str, assembly_id: str, artifact: str, request: Request):
    from . import ideas as idea_store

    _user, idea = _load(request, script_id)
    if not idea_store._is_uuid(assembly_id):
        raise HTTPException(404, "assembly not found")
    rows = db.read("SELECT preview_key, export_key, captions_key, result FROM edit_assemblies "
                   "WHERE id = %s AND idea_id = %s", (assembly_id, idea["id"]))
    if not rows:
        raise HTTPException(404, "assembly not found")
    preview_key, export_key, captions_key, result = rows[0]
    slug = _slug(idea.get("title"))
    if artifact == "decisions":
        if not result:
            raise HTTPException(404, "no decisions yet")
        return Response(content=json.dumps(result, ensure_ascii=False, indent=2),
                        media_type="application/json", headers={
                            "Content-Disposition": f'attachment; filename="{slug}-edit-decisions.json"'})
    if artifact not in _ARTIFACTS:
        raise HTTPException(404, "unknown artifact")
    field, media, name = _ARTIFACTS[artifact]
    key = {"preview_key": preview_key, "export_key": export_key, "captions_key": captions_key}[field]
    if not key:
        raise HTTPException(404, f"{artifact} has not been rendered")
    return _stream_key(key, f"{slug}-{name}", media)
