"""Resolve the application-owned media tools.

The packaged desktop app passes CLIPDESK_FFMPEG / CLIPDESK_FFPROBE pointing at
its bundled FFmpeg; a source checkout falls back to whatever is on PATH.
"""
from __future__ import annotations

import os
import pathlib

FFMPEG = os.environ.get("CLIPDESK_FFMPEG", "ffmpeg").strip() or "ffmpeg"
_ffprobe_env = os.environ.get("CLIPDESK_FFPROBE", "").strip()
if _ffprobe_env:
    FFPROBE = _ffprobe_env
elif os.path.isabs(FFMPEG) or "/" in FFMPEG:
    candidate = pathlib.Path(FFMPEG).parent / "ffprobe"
    FFPROBE = str(candidate) if candidate.exists() else "ffprobe"
else:
    FFPROBE = "ffprobe"
