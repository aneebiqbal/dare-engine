#!/usr/bin/env python3
"""Generate the original engineering footage used to certify Mission 032.2.

These are not the owner's content. They are synthetic, original clips rendered
for this mission so the import -> analyse -> edit -> export pipeline can be
exercised with real decodable media and real speech (macOS ``say``), then
labelled honestly as engineering footage in the report.

    python3 docs/mission-032/make_footage.py OUT_DIR
"""
from __future__ import annotations

import pathlib
import subprocess
import sys

RATE = 30
W, H = 1280, 720

# (name, narration, background, accent, panels)
CLIPS = [
    (
        "m032_a_invention",
        "This is a tiny machine that sorts light. Watch what happens when I change one rule.",
        "c1=0x1b1e2e:c2=0x2b1e3e",
        "0x7CFFB2",
        [("ONE RULE", 0.00, 0.34), ("A DIFFERENT RULE", 0.34, 0.67), ("THE RESULT", 0.67, 1.00)],
    ),
    (
        "m032_b_comparison",
        "Two editors, one clip. The left keeps every frame. The right cuts the dead time.",
        "c1=0x101826:c2=0x1d2431",
        "0x8FD0FF",
        [("EDITOR ONE · EVERY FRAME", 0.00, 0.50), ("EDITOR TWO · DEAD TIME CUT", 0.50, 1.00)],
    ),
    (
        "m032_c_spontaneous",
        "I just recorded this in one take. No script, no second chance. Let's see what we got.",
        "c1=0x241a12:c2=0x33241a",
        "0xFFC98F",
        [("ONE TAKE", 0.00, 0.50), ("WHAT WE GOT", 0.50, 1.00)],
    ),
]


def say(text: str, out: pathlib.Path) -> None:
    aiff = out.with_suffix(".aiff")
    subprocess.run(["say", "-v", "Samantha", "-o", str(aiff), text], check=True)
    subprocess.run(
        ["ffmpeg", "-y", "-loglevel", "error", "-i", str(aiff),
         "-ar", "16000", "-ac", "1", str(out)],
        check=True,
    )
    aiff.unlink(missing_ok=True)


def narration_duration(wav: pathlib.Path) -> float:
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration",
         "-of", "default=nw=1:nk=1", str(wav)],
        capture_output=True, text=True, check=True,
    ).stdout.strip()
    return float(out)


def render(name: str, narration: str, background: str, accent: str,
           panels: list[tuple[str, float, float]], out_dir: pathlib.Path) -> pathlib.Path:
    wav = out_dir / f"{name}.wav"
    say(narration, wav)
    speak = narration_duration(wav)
    # The picture runs a little past the speech so the last card can land.
    duration = speak + 1.5

    # A moving playhead and labelled cards: real, decodable motion.
    box_x = f"120+1040*mod(t\\,{duration})/{duration}"
    filters = [
        f"gradients=s={W}x{H}:c0={background.split(':')[0].split('=')[1]}:"
        f"c1={background.split(':')[1].split('=')[1]}:x0=0:y0=0:x1={W}:y1={H}:"
        f"duration={duration}:rate={RATE}",
        f"drawbox=x={box_x}:y=120:w=8:h=480:color={accent}:t=fill",
    ]
    for label, start_f, end_f in panels:
        filters.append(
            f"drawtext=text='{label}':x=(w-text_w)/2:y=h-160:"
            f"fontsize=52:fontcolor=white:borderw=3:bordercolor=black:"
            f"enable='between(t\\,{start_f * duration:.3f}\\,{end_f * duration:.3f})'"
        )
    video = out_dir / f"{name}.mp4"
    subprocess.run(
        ["ffmpeg", "-y", "-loglevel", "error",
         "-f", "lavfi", "-i", ",".join(filters),
         "-i", str(wav),
         "-t", f"{duration:.3f}",
         "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p",
         "-c:a", "aac", "-b:a", "128k", str(video)],
        check=True,
    )
    wav.unlink(missing_ok=True)
    return video


def main() -> None:
    out_dir = pathlib.Path(sys.argv[1] if len(sys.argv) > 1 else "docs/mission-032/footage")
    out_dir.mkdir(parents=True, exist_ok=True)
    for name, narration, background, accent, panels in CLIPS:
        path = render(name, narration, background, accent, panels, out_dir)
        probe = subprocess.run(
            ["ffprobe", "-v", "error", "-show_entries", "format=duration",
             "-of", "default=nw=1:nk=1", str(path)],
            capture_output=True, text=True, check=True,
        ).stdout.strip()
        print(f"{path}\t{probe}s")


if __name__ == "__main__":
    main()
