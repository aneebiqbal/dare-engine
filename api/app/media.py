"""Media tool resolution.

The packaged app ships its own FFmpeg/ffprobe and points ``CLIPDESK_FFMPEG`` /
``CLIPDESK_FFPROBE`` at them. A GUI launch has a minimal ``PATH``, so the tools
are prepended once, here, and every ``subprocess`` call in the API resolves the
app's own binaries instead of failing or silently picking a host build.

Import this module for its side effect before spawning ffmpeg.
"""
from __future__ import annotations

import os


def _prepend(env_var: str) -> None:
    tool = os.environ.get(env_var)
    if not tool:
        return
    directory = os.path.dirname(os.path.abspath(str(tool)))
    path = os.environ.get("PATH", "")
    if directory and directory not in path.split(os.pathsep):
        os.environ["PATH"] = directory + os.pathsep + path


def ensure_tools() -> None:
    """Prepend the app's own media tools to ``PATH`` (idempotent)."""
    _prepend("CLIPDESK_FFMPEG")
    _prepend("CLIPDESK_FFPROBE")


ensure_tools()
