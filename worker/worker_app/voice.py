"""Download a Piper voice model into the shared voices volume.

Usage: python -m worker_app.voice en_US-amy-medium

The upstream repository is pinned to one immutable revision and every artifact
is verified against a recorded SHA-256 before it replaces any existing file.
An interrupted download leaves only a `.part` file and never a fake model.
"""
from __future__ import annotations

import hashlib
import os
import pathlib
import urllib.request

BASE = "https://huggingface.co/rhasspy/piper-voices/resolve"
REVISION = "7d1912925c997866f80a3948d2122926c87a6058"
# voice -> (repository path, {file: sha256})
VOICES = {
    "en_US-amy-medium": (
        "en/en_US/amy/medium",
        {
            "en_US-amy-medium.onnx": (
                "cf9ccdec59f05adee47173f6fb4d89e8b0c5f30c178748d2572fe4efd1d2724c"
            ),
            "en_US-amy-medium.onnx.json": (
                "27490c2197e3e7b566b051fc0b1dae21200e72b44c209731419effdbbe0789e5"
            ),
        },
    ),
}
LICENSE = "MIT (rhasspy/piper-voices)"


def _sha256(path: pathlib.Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def download(voice: str, model_dir: str) -> list[str]:
    if voice not in VOICES:
        raise ValueError(
            f"no pinned integrity record for voice {voice!r}; refusing to download "
            "an unverified artifact"
        )
    rel, expected = VOICES[voice]
    dest = pathlib.Path(model_dir)
    dest.mkdir(parents=True, exist_ok=True)
    written = []
    for name, want in expected.items():
        target = dest / name
        if target.exists() and _sha256(target) == want:
            written.append(str(target))
            continue
        url = f"{BASE}/{REVISION}/{rel}/{name}"
        part = target.with_suffix(target.suffix + ".part")
        part.unlink(missing_ok=True)
        print(f"downloading {url}")
        urllib.request.urlretrieve(url, part)
        got = _sha256(part)
        if got != want:
            part.unlink(missing_ok=True)
            raise RuntimeError(
                f"integrity check failed for {name}: expected {want}, got {got}"
            )
        os.replace(part, target)
        written.append(str(target))
    return written


def main() -> None:
    import sys

    from .config import settings

    voice = sys.argv[1] if len(sys.argv) > 1 else settings.tts_voice
    for path in download(voice, settings.tts_model_dir):
        print(path)


if __name__ == "__main__":
    main()
