"""Mission 032.2: waveform peaks are real decoded audio, with no heavy dependency."""
import pathlib
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parents[2]
API = str(ROOT / "api")
if API not in sys.path:
    sys.path.insert(0, API)

from app import media_analysis  # noqa: E402


def _tone(path: pathlib.Path, seconds: float = 1.0) -> None:
    subprocess.run(
        ["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi",
         "-i", "sine=frequency=440:r=8000", "-t", str(seconds), "-ac", "1", str(path)],
        check=True,
    )


def test_audio_peaks_are_real_and_bounded(tmp_path):
    media = tmp_path / "tone.wav"
    _tone(media)
    peaks = media_analysis._audio_peaks(str(media), 20)
    assert len(peaks) == 20
    assert all(0.0 <= p <= 1.0 for p in peaks)
    # A 440 Hz tone must register, not silently return zeros.
    assert max(peaks) > 0.05


def test_audio_peaks_of_silence_are_zero(tmp_path):
    media = tmp_path / "silent.wav"
    subprocess.run(
        ["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi",
         "-i", "anullsrc=r=8000:cl=mono", "-t", "1", str(media)],
        check=True,
    )
    peaks = media_analysis._audio_peaks(str(media), 12)
    assert peaks == [0.0] * 12


def test_audio_peaks_of_an_unreadable_file_are_empty(tmp_path):
    bad = tmp_path / "not-media.txt"
    bad.write_text("this is not audio", encoding="utf-8")
    assert media_analysis._audio_peaks(str(bad), 8) == []
