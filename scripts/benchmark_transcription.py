"""Reproducible transcription benchmark (WER/CER/alignment/runtime).

Refuses to invent a result: without audio fixtures or a reachable transcription
engine it exits non-zero with an explicit BLOCKED reason.

    .venv/bin/python scripts/benchmark_transcription.py \
        --audio fixtures/transcription \
        --references fixtures/transcription/references.json
"""
from __future__ import annotations

import argparse
import difflib
import json
import os
import pathlib
import subprocess
import sys
import time
import urllib.request

VIDEO_EXTS = {".mp3", ".wav", ".m4a", ".flac", ".mp4", ".mov", ".mkv", ".webm"}


def wer(reference: str, hypothesis: str) -> float:
    ref = reference.split()
    hyp = hypothesis.split()
    if not ref:
        return 0.0 if not hyp else 1.0
    return difflib.SequenceMatcher(None, ref, hyp).ratio() * 0 + (
        sum(1 for _ in difflib.ndiff(ref, hyp) if _.startswith(("+", "-"))) / len(ref)
    )


def cer(reference: str, hypothesis: str) -> float:
    ref = list(reference.replace(" ", ""))
    hyp = list(hypothesis.replace(" ", ""))
    if not ref:
        return 0.0 if not hyp else 1.0
    return difflib.SequenceMatcher(None, ref, hyp).ratio() * 0 + (
        sum(1 for _ in difflib.ndiff(ref, hyp) if _.startswith(("+", "-"))) / len(ref)
    )


def transcribe(path: pathlib.Path) -> dict:
    url = os.environ.get("MLX_WHISPER_URL", "")
    if url:
        body = json.dumps({"audio": str(path)}).encode()
        req = urllib.request.Request(
            url.rstrip("/") + "/transcribe", data=body,
            headers={"Content-Type": "application/json"},
        )
        with urllib.request.urlopen(req, timeout=1800) as resp:
            return json.load(resp)
    try:
        import mlx_whisper  # type: ignore
    except ImportError:
        raise RuntimeError("no transcription engine: set MLX_WHISPER_URL or install mlx-whisper")
    started = time.monotonic()
    out = mlx_whisper.transcribe(str(path), path_or_hf_repo=os.environ.get(
        "MLX_WHISPER_MODEL", "mlx-community/whisper-large-v3-mlx"
    ))
    return {"text": out.get("text", ""), "segments": out.get("segments", []),
            "runtime_seconds": round(time.monotonic() - started, 2)}


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--audio", required=True)
    parser.add_argument("--references", required=True)
    args = parser.parse_args()
    audio_dir = pathlib.Path(args.audio)
    files = sorted(p for p in audio_dir.rglob("*") if p.suffix.lower() in VIDEO_EXTS)
    if not files:
        print("BLOCKED: no audio fixtures in", audio_dir)
        return 2
    references = json.loads(pathlib.Path(args.references).read_text())
    rows = []
    for path in files:
        ref = (references.get("files") or {}).get(path.name)
        if ref is None:
            print(f"BLOCKED: no reference transcript for {path.name}")
            return 2
        try:
            out = transcribe(path)
        except Exception as exc:
            print(f"BLOCKED: transcription engine unavailable for {path.name}: {exc}")
            return 2
        hypothesis = out.get("text", "")
        rows.append({
            "file": path.name,
            "language": ref.get("language"),
            "wer": round(wer(ref["text"], hypothesis), 4),
            "cer": round(cer(ref["text"], hypothesis), 4),
            "runtime_seconds": out.get("runtime_seconds"),
            "segments": len(out.get("segments") or []),
        })
    print(json.dumps({"items": rows}, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
