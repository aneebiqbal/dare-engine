#!/usr/bin/env python3
"""Mission 023 — a labelled engineering test take for the isolated audit.

This is not owner footage and it is never presented as such. It is a real video
file with a real audio track and real scene changes, so the durable analysis and
the moments detector have something genuine to read.

    /Users/mac/Desktop/products/clipdesk/.venv/bin/python \
        scripts/mission023_test_take.py docs/mission-023/evidence/test-take.mp4
"""
from __future__ import annotations

import pathlib
import subprocess
import sys

FFMPEG = "/opt/homebrew/bin/ffmpeg"


def main() -> int:
    out = pathlib.Path(sys.argv[1] if len(sys.argv) > 1
                       else "docs/mission-023/evidence/test-take.mp4")
    out.parent.mkdir(parents=True, exist_ok=True)
    # testsrc2 carries a moving pattern and a burned-in clock; the sine's volume
    # envelope gives the detector real energy changes to rank.
    cmd = [
        FFMPEG, "-y", "-loglevel", "error",
        "-f", "lavfi", "-i", "testsrc2=size=1280x720:rate=30:duration=24",
        "-f", "lavfi", "-i", "sine=frequency=440:sample_rate=44100:duration=24",
        "-af", "volume='0.15+0.85*abs(sin(2*PI*t/6))':eval=frame",
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "23",
        "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "96k",
        "-movflags", "+faststart", str(out),
    ]
    subprocess.run(cmd, check=True)
    print(out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())