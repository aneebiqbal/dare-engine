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
import re
import subprocess
import sys
import time
import unicodedata
import urllib.request

VIDEO_EXTS = {".mp3", ".wav", ".m4a", ".flac", ".mp4", ".mov", ".mkv", ".webm"}

# Arabic-script diacritics and tatweel are presentation, not lexical content;
# transliteration differences are not factual transcription errors.
_DIACRITICS = re.compile(r"[\u064b-\u0652\u0670\u0640]")
_URDU_LANGUAGES = {"ur", "arabic", "ar", "fa", "ps", "sd"}


def normalize(text: str, language: str | None = None) -> str:
    value = unicodedata.normalize("NFKC", text or "")
    if (language or "").lower() in _URDU_LANGUAGES:
        value = _DIACRITICS.sub("", value)
        value = re.sub(r"[\u0622\u0623\u0625]", "\u0627", value)
        value = value.replace("\u0649", "\u06cc")
        value = value.replace("\u064a", "\u06cc").replace("\u0643", "\u06a9")
    return " ".join(value.split())


def wer(reference: str, hypothesis: str, language: str | None = None) -> float:
    ref = normalize(reference, language).split()
    hyp = normalize(hypothesis, language).split()
    if not ref:
        return 0.0 if not hyp else 1.0
    return sum(1 for _ in difflib.ndiff(ref, hyp) if _.startswith(("+", "-"))) / len(ref)


def cer(reference: str, hypothesis: str, language: str | None = None) -> float:
    ref = list(normalize(reference, language).replace(" ", ""))
    hyp = list(normalize(hypothesis, language).replace(" ", ""))
    if not ref:
        return 0.0 if not hyp else 1.0
    return sum(1 for _ in difflib.ndiff(ref, hyp) if _.startswith(("+", "-"))) / len(ref)


def transcribe(path: pathlib.Path, language: str | None = None) -> dict:
    url = os.environ.get("MLX_WHISPER_URL", "")
    if url:
        # The host bridge accepts raw audio bytes plus filename/language headers,
        # exactly like the worker client.
        headers = {
            "Content-Type": "application/octet-stream",
            "X-Filename": path.name,
        }
        if language:
            headers["X-Language"] = language
        req = urllib.request.Request(
            url.rstrip("/") + "/transcribe", data=path.read_bytes(),
            headers=headers, method="POST",
        )
        with urllib.request.urlopen(req, timeout=1800) as resp:
            data = json.load(resp)
        if data.get("error"):
            raise RuntimeError(data["error"])
        words = data.get("words") or []
        text = data.get("text")
        if text is None:
            text = " ".join(w.get("text", "") for w in words).strip()
        return {
            "text": text,
            # The bridge returns word timestamps, not segments; keep the key the
            # benchmark expects and report one segment per continuous utterance.
            "segments": data.get("segments") or ([{"words": words}] if words else []),
            "runtime_seconds": data.get("elapsed_s"),
        }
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
            out = transcribe(path, ref.get("language"))
        except Exception as exc:
            print(f"BLOCKED: transcription engine unavailable for {path.name}: {exc}")
            return 2
        hypothesis = out.get("text", "")
        rows.append({
            "file": path.name,
            "language": ref.get("language"),
            "wer": round(wer(ref["text"], hypothesis, ref.get("language")), 4),
            "cer": round(cer(ref["text"], hypothesis, ref.get("language")), 4),
            "runtime_seconds": out.get("runtime_seconds"),
            "segments": len(out.get("segments") or []),
        })
    print(json.dumps({"items": rows}, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
