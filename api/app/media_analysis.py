"""Real media analysis: decoded-audio waveforms for the editor timeline.

Mission 018.5. Waveforms come from the recording's own audio samples, never
from a decorative generator. Results are cached on disk under the idea's
storage namespace so scrubbing does not decode the source again.
"""
from __future__ import annotations

import json
import pathlib
import subprocess
import tempfile

from . import db, media, storage


def _audio_peaks(path: str, buckets: int = 240) -> list[float]:
    """Peak absolute amplitude per bucket from mono 8 kHz PCM.

    Pure standard library: the API image carries no numpy, and a peak per
    bucket is a max over samples, not a linear-algebra problem.
    """
    cmd = [
        "ffmpeg", "-v", "error", "-i", path, "-vn", "-ac", "1", "-ar", "8000",
        "-f", "s16le", "-",
    ]
    proc = subprocess.run(cmd, capture_output=True)
    if proc.returncode != 0 or not proc.stdout:
        return []
    import array

    samples = array.array("h")
    samples.frombytes(proc.stdout)
    if not samples:
        return []
    step = max(1, len(samples) // max(1, buckets))
    peaks = []
    for start in range(0, len(samples), step):
        chunk = samples[start:start + step]
        if not chunk:
            break
        low, high = min(chunk), max(chunk)
        peaks.append(round(max(abs(low), abs(high)) / 32768.0, 4))
        if len(peaks) >= buckets:
            break
    return peaks


def waveform(user_id: str, recording_id: str, buckets: int = 240) -> list[float]:
    """Cached waveform for one owned recording. Empty means 'no audio'."""
    cache_key = f"analysis/{user_id}/{recording_id}/waveform-{buckets}.json"
    try:
        with tempfile.TemporaryDirectory(prefix="waveform-") as tmp:
            tmpdir = pathlib.Path(tmp)
            cached = tmpdir / "cache.json"
            try:
                storage.get_file(cache_key, str(cached))
                data = json.loads(cached.read_text(encoding="utf-8"))
                if isinstance(data, list):
                    return data
            except Exception:  # noqa: BLE001 - a cache miss is normal
                pass
            rows = db.read(
                "SELECT user_id, storage_key FROM studio_recordings WHERE id = %s",
                (recording_id,))
            if not rows or str(rows[0][0]) != str(user_id):
                return []
            local = tmpdir / "media.mp4"
            storage.get_file(str(rows[0][1]), str(local))
            peaks = _audio_peaks(str(local), buckets)
            if peaks:
                storage.put_file(cache_key, str(_write_json(tmpdir / "out.json", peaks)))
            return peaks
    except Exception:  # noqa: BLE001 - analysis is best effort, never fatal
        return []


def _write_json(path: pathlib.Path, data: list[float]) -> str:
    path.write_text(json.dumps(data), encoding="utf-8")
    return str(path)
