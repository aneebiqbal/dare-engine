"""DaVinci Resolve interchange: a portable editing package (Mission 016 §32).

The strongest practical interchange that does not depend on a proprietary SDK is
an edit decision list plus the real source media and captions. This module builds
a CM3600 EDL from the persisted editing plan, an SRT from the same plan, copies
the original source recording, and zips them with a README.

It does not claim application-level Resolve import: that is classified PARTIAL
unless it is actually imported. The EDL is the portable, inspectable contract.
"""
from __future__ import annotations

import html
import pathlib
import shutil
import tempfile
import zipfile

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import FileResponse
from starlette.background import BackgroundTask

from . import db, draft, storage
from .users import current_user

router = APIRouter(tags=["interchange"])


def _tc(seconds: float, fps: int = 30) -> str:
    """SMPTE timecode, drop-frame friendly enough for a 30 fps EDL."""
    total = max(0, int(round(seconds * fps)))
    f = total % fps
    total //= fps
    s = total % 60
    total //= 60
    m = total % 60
    h = total // 60
    return f"{h:02d}:{m:02d}:{s:02d}:{f:02d}"


def edl(plan: dict) -> str:
    """CM3600 EDL: one event per clip, from the real source windows."""
    title = str(plan.get("title") or "Clipdesk draft")[:60]
    lines = [f"TITLE: {title}", "FCM: NON-DROP FRAME"]
    src = (plan.get("source") or {}).get("filename") or "source.mp4"
    for item in plan.get("items") or []:
        if not isinstance(item, dict):
            continue
        n = int(item.get("index") or 1)
        start = float(item.get("source_start") or 0)
        end = float(item.get("source_end") or 0)
        tl_start = float(item.get("timeline_start") or 0)
        tl_end = float(item.get("timeline_end") or (tl_start + (end - start)))
        caption = str(item.get("caption") or "").replace("\n", " ")[:60]
        lines.append("")
        lines.append(f"{n:03d}  {html.escape(src, quote=True)} V     C        "
                     f"{_tc(start)} {_tc(end)} {_tc(tl_start)} {_tc(tl_end)}")
        if caption:
            lines.append(f"* FROM CLIP NAME: {caption}")
    return "\n".join(lines) + "\n"


def build_package(idea_id: str, user: dict) -> pathlib.Path:
    """Zip the EDL, SRT, original source and a README into a portable package."""
    with db.session() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT plan FROM drafts WHERE idea_id = %s AND state = 'ready' "
                "ORDER BY created_at DESC LIMIT 1", (idea_id,))
            plan_row = cur.fetchone()
            plan = plan_row[0] if plan_row and isinstance(plan_row[0], dict) else None
            cur.execute("SELECT recording_id FROM video_ideas WHERE id = %s", (idea_id,))
            row = cur.fetchone()
            rec = draft._recording_for_idea(cur, {"id": idea_id,
                                                  "recording_id": row[0] if row else None})
    if not plan:
        raise HTTPException(409, "no rendered draft to export yet")
    if not rec:
        raise HTTPException(409, "the draft has no source recording")
    if str(rec[1]) != str(user["id"]):
        raise HTTPException(404, "recording not found")

    tmp = pathlib.Path(tempfile.mkdtemp(prefix="interchange-"))
    folder = tmp / "clipdesk-draft"
    folder.mkdir()
    (folder / "timeline.edl").write_text(edl(plan), encoding="utf-8")
    (folder / "captions.srt").write_text(draft._srt(plan.get("items") or []), encoding="utf-8")
    media = folder / "media"
    media.mkdir()
    local = media / (rec[2] or "source.mp4")
    storage.get_file(rec[3], str(local))
    (folder / "README.txt").write_text(
        "Clipdesk portable editing package\n"
        "=================================\n"
        "timeline.edl   CM3600 edit decision list, one event per clip, real source windows\n"
        "captions.srt   the burned captions, as a sidecar\n"
        "media/         the original source recording\n\n"
        "Import timeline.edl into DaVinci Resolve's Edit page (File > Import AAF/EDL).\n"
        "Relink media/ if Resolve does not find it automatically.\n"
        "Compatibility: the EDL is portable and inspectable; application-level import\n"
        "was not verified here, so treat this as a partial interchange.\n",
        encoding="utf-8")
    zip_path = tmp / "clipdesk-draft.zip"
    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as zf:
        for path in sorted(folder.rglob("*")):
            zf.write(path, path.relative_to(tmp))
    return zip_path


@router.get("/execution/ideas/{idea_id}/interchange")
def idea_interchange(idea_id: str, request: Request):
    """Download a portable DaVinci-compatible editing package for a rendered draft."""
    from .ideas import load_for_viewer

    user, _idea = load_for_viewer(request, idea_id)
    zip_path = build_package(idea_id, user)
    return FileResponse(zip_path, media_type="application/zip",
                        filename=f"clipdesk-draft-{idea_id[:8]}.zip",
                        background=BackgroundTask(shutil.rmtree, zip_path.parent))
