"""Pointer telemetry and the cursor overlay contract (Mission 018.6).

The canonical editing plan carries a small, versioned ``cursor`` block. It
references a *recording* (never a file path) and describes how the recorded
pointer should be drawn: visibility, size, smoothing, click emphasis, ripple,
spotlight and style. Older plans without a block stay valid and draw nothing.

The telemetry itself is a recording sidecar in ``recording_cursor``. Only the
recording owner can read or replace it, and the upload is validated: monotone
timestamps, finite normalised coordinates, bounded counts. A browser can never
store an arbitrary path or an unbounded payload.
"""
from __future__ import annotations

import json
import math
import uuid

from fastapi import APIRouter, HTTPException, Request

from . import db
from .recordings import _owned_recording

router = APIRouter(tags=["cursor"])

STYLES = ("standard", "minimal", "high-contrast")
MAX_SAMPLES = 20000
MAX_CLICKS = 5000


class CursorError(ValueError):
    """A cursor payload is not a valid sidecar or plan block."""


def cursor_block(raw: dict | None) -> dict | None:
    """Validate and normalise a plan's ``cursor`` block.

    Returns ``None`` for an absent/empty block (no overlay), so a plan written
    before Mission 018.6 keeps rendering exactly as it did.
    """
    if not isinstance(raw, dict) or not raw:
        return None
    version = raw.get("version", 1)
    if version != 1:
        raise CursorError("unsupported cursor version")
    recording_id = raw.get("recording_id")
    if recording_id is not None:
        if not isinstance(recording_id, str) or not recording_id.strip():
            raise CursorError("cursor.recording_id must be a non-empty string")
        try:
            uuid.UUID(recording_id)
        except ValueError as exc:
            raise CursorError("cursor.recording_id must be a recording id") from exc
    try:
        size = float(raw.get("size", 1.0))
        smoothing = float(raw.get("smoothing", 0.45))
        ripple_ms = int(raw.get("ripple_ms", 450))
    except (TypeError, ValueError) as exc:
        raise CursorError("cursor size/smoothing/ripple_ms must be numbers") from exc
    # A pre-018.6 plan may carry ``enabled`` and a pixel ``size``. Keep it
    # working instead of refusing to open the draft.
    if "visible" not in raw and "enabled" in raw:
        visible = bool(raw.get("enabled"))
    else:
        visible = bool(raw.get("visible", True))
    if size > 3.0:
        size = size / 28.0
    if not 0.5 <= size <= 3.0:
        raise CursorError("cursor size must be between 0.5 and 3.0")
    if not 0.0 <= smoothing <= 1.0:
        raise CursorError("cursor smoothing must be between 0 and 1")
    if not 100 <= ripple_ms <= 1500:
        raise CursorError("cursor ripple_ms must be between 100 and 1500")
    style = str(raw.get("style") or "standard")
    if style not in STYLES:
        raise CursorError(f"cursor style must be one of {', '.join(STYLES)}")
    return {
        "version": 1,
        "recording_id": recording_id,
        "visible": visible,
        "size": round(size, 3),
        "smoothing": round(smoothing, 3),
        "click_emphasis": bool(raw.get("click_emphasis", True)),
        "click_ripple": bool(raw.get("click_ripple", True)),
        "ripple_ms": ripple_ms,
        "spotlight": bool(raw.get("spotlight", False)),
        "style": style,
        # A source that already shows a pointer must not get a second one drawn
        # on top; the editor says so instead of silently double-cursorring.
        "baked_in": bool(raw.get("baked_in", False)),
    }


def _finite(value, default=0.0) -> float:
    try:
        out = float(value)
    except (TypeError, ValueError) as exc:
        raise CursorError("cursor coordinates must be numbers") from exc
    if not math.isfinite(out):
        raise CursorError("cursor coordinates must be finite") from exc
    return out


def telemetry_from_payload(payload: dict | None) -> dict:
    """Validate a telemetry sidecar upload."""
    payload = payload or {}
    try:
        width = int(payload.get("source_width") or 0)
        height = int(payload.get("source_height") or 0)
    except (TypeError, ValueError) as exc:
        raise CursorError("source dimensions must be integers") from exc
    if not 0 < width <= 16384 or not 0 < height <= 16384:
        raise CursorError("source dimensions must be positive and bounded")

    raw_samples = payload.get("samples")
    raw_clicks = payload.get("clicks")
    if not isinstance(raw_samples, list) or not isinstance(raw_clicks, list):
        raise CursorError("samples and clicks must be arrays")
    if len(raw_samples) > MAX_SAMPLES or len(raw_clicks) > MAX_CLICKS:
        raise CursorError("telemetry is too large")

    samples: list[dict] = []
    last_t = -1.0
    for entry in raw_samples:
        if not isinstance(entry, dict):
            raise CursorError("each sample must be an object")
        t = _finite(entry.get("t"))
        if t < last_t:
            raise CursorError("sample timestamps must be non-decreasing")
        last_t = t
        samples.append({"t": round(t, 4), "x": round(_finite(entry.get("x")), 5),
                        "y": round(_finite(entry.get("y")), 5),
                        "v": bool(entry.get("v", True))})

    clicks: list[dict] = []
    for entry in raw_clicks:
        if not isinstance(entry, dict):
            raise CursorError("each click must be an object")
        clicks.append({"t": round(_finite(entry.get("t")), 4),
                       "x": round(_finite(entry.get("x")), 5),
                       "y": round(_finite(entry.get("y")), 5),
                       "button": str(entry.get("button") or "left")})

    return {"source_width": width, "source_height": height,
            "samples": samples, "clicks": clicks}


def fetch(user: dict, recording_id: str) -> dict | None:
    with db.session() as conn:
        with conn.cursor() as cur:
            _owned_recording(user, recording_id)
            cur.execute(
                "SELECT source_width, source_height, samples, clicks "
                "FROM recording_cursor WHERE recording_id = %s", (recording_id,))
            row = cur.fetchone()
    if not row:
        return None
    return {"recording_id": recording_id, "source_width": int(row[0]),
            "source_height": int(row[1]), "samples": row[2] or [],
            "clicks": row[3] or []}


@router.get("/execution/recordings/{recording_id}/cursor")
def recording_cursor_get(recording_id: str, request: Request):
    from .users import current_user

    user = current_user(request)
    return {"cursor": fetch(user, recording_id)}


@router.post("/execution/recordings/{recording_id}/cursor")
def recording_cursor_put(recording_id: str, request: Request, payload: dict | None = None):
    from .users import current_user

    user = current_user(request)
    data = telemetry_from_payload(payload)
    with db.session() as conn:
        with conn.cursor() as cur:
            _owned_recording(user, recording_id)
            cur.execute(
                "INSERT INTO recording_cursor (recording_id, user_id, source_width, "
                "source_height, samples, clicks) VALUES (%s,%s,%s,%s,%s,%s) "
                "ON CONFLICT (recording_id) DO UPDATE SET user_id=EXCLUDED.user_id, "
                "source_width=EXCLUDED.source_width, "
                "source_height=EXCLUDED.source_height, samples=EXCLUDED.samples, "
                "clicks=EXCLUDED.clicks",
                (recording_id, user["id"], data["source_width"], data["source_height"],
                 json.dumps(data["samples"]), json.dumps(data["clicks"])))
    return {"cursor": data}
