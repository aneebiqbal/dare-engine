#!/usr/bin/env python3
"""Generate the original 47 s engineering footage for Mission 032.3.

One continuous take with four narrated scenes and one deliberate dead-time
hold (no speech, no motion) so the edit can exercise removing dead time. The
footage is synthetic and original to this mission — it is not the owner's
content and is labelled as engineering footage in the report.

    python3 docs/mission-032/make_long_footage.py [OUT_DIR]
"""
from __future__ import annotations

import pathlib
import subprocess
import sys

RATE = 30
W, H = 1280, 720

# (name, narration, background, accent, card, moving)
SCENES = [
    ("s1", "A drawer of tangled cables. Every drawer in this studio looks exactly the same.",
     "c1=0x1b1e2e:c2=0x2b1e3e", "0x7CFFB2", "THE PROBLEM", True),
    ("s2", "", "c1=0x151515:c2=0x1d1d1d", "0x555555", "HOLD", False),
    ("s3", "One loop at a time. A label on every connector, written before it goes in.",
     "c1=0x101826:c2=0x1d2431", "0x8FD0FF", "THE METHOD", True),
    ("s4", "The first label is the hardest. After that, the drawer starts to make sense.",
     "c1=0x141a2e:c2=0x1f2740", "0x9FB8FF", "THE FIRST LABEL", True),
    ("s5", "The label maker becomes the whole system. Forty labels, one drawer, no guesswork.",
     "c1=0x241a12:c2=0x33241a", "0xFFC98F", "THE SYSTEM", True),
    ("s6", "The middle is where most people quit. The cables go back in order, not in a pile.",
     "c1=0x201612:c2=0x2e2418", "0xFFB08F", "THE MIDDLE", True),
    ("s7", "The last connector is the one that always disappeared. It has a label now.",
     "c1=0x181f1a:c2=0x223028", "0xA8FFC0", "THE LAST ONE", True),
    ("s8", "Forty minutes later, the drawer closes with one finger.",
     "c1=0x14201a:c2=0x1a2b22", "0x9FFFB0", "THE RESULT", True),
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


def silence(seconds: float, out: pathlib.Path) -> None:
    subprocess.run(
        ["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi",
         "-i", f"anullsrc=r=16000:cl=mono", "-t", f"{seconds:.3f}", str(out)],
        check=True,
    )


def wav_seconds(wav: pathlib.Path) -> float:
    return float(subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration",
         "-of", "default=nw=1:nk=1", str(wav)],
        capture_output=True, text=True, check=True,
    ).stdout.strip())


def render_scene(name: str, narration: str, background: str, accent: str,
                 card: str, moving: bool, out_dir: pathlib.Path) -> pathlib.Path:
    if narration:
        wav = out_dir / f"{name}.wav"
        say(narration, wav)
        speak = wav_seconds(wav)
    else:
        wav = out_dir / f"{name}.wav"
        speak = 16.0  # the deliberate hold
        silence(speak, wav)
    duration = speak + 1.0

    c0 = background.split(":")[0].split("=")[1]
    c1 = background.split(":")[1].split("=")[1]
    filters = [
        f"gradients=s={W}x{H}:c0={c0}:c1={c1}:x0=0:y0=0:x1={W}:y1={H}:"
        f"duration={duration}:rate={RATE}",
    ]
    if moving:
        filters.append(
            f"drawbox=x=120+1040*mod(t\\,{duration})/{duration}:y=120:"
            f"w=8:h=480:color={accent}:t=fill"
        )
    else:
        # A frozen playhead: the frame holds, which is what makes this dead time.
        filters.append(f"drawbox=x=120:y=120:w=8:h=480:color={accent}:t=fill")
    filters.append(
        f"drawtext=text='{card}':x=(w-text_w)/2:y=h-160:fontsize=52:"
        f"fontcolor=white:borderw=3:bordercolor=black"
    )
    video = out_dir / f"{name}.mp4"
    subprocess.run(
        ["ffmpeg", "-y", "-loglevel", "error",
         "-f", "lavfi", "-i", ",".join(filters),
         "-i", str(wav), "-t", f"{duration:.3f}",
         "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p",
         "-c:a", "aac", "-b:a", "128k", str(video)],
        check=True,
    )
    wav.unlink(missing_ok=True)
    return video


def concat(clips: list[pathlib.Path], out: pathlib.Path) -> None:
    listfile = out.parent / "_concat.txt"
    listfile.write_text("".join(f"file '{p.resolve()}'\n" for p in clips))
    subprocess.run(
        ["ffmpeg", "-y", "-loglevel", "error", "-f", "concat", "-safe", "0",
         "-i", str(listfile), "-c", "copy", str(out)],
        check=True,
    )
    listfile.unlink(missing_ok=True)


def main() -> None:
    out_dir = pathlib.Path(sys.argv[1] if len(sys.argv) > 1
                           else "docs/mission-032/footage")
    out_dir.mkdir(parents=True, exist_ok=True)
    clips = [render_scene(*scene, out_dir) for scene in SCENES]
    final = out_dir / "m032_long_take.mp4"
    concat(clips, final)
    for clip in clips:
        clip.unlink(missing_ok=True)
    probe = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration",
         "-of", "default=nw=1:nk=1", str(final)],
        capture_output=True, text=True, check=True,
    ).stdout.strip()
    print(f"{final}\t{probe}s")


if __name__ == "__main__":
    main()
