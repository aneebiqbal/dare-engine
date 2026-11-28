"""Transcription benchmark metrics and Urdu normalisation rules."""
import importlib.util
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[2]
SPEC = importlib.util.spec_from_file_location(
    "benchmark_transcription", ROOT / "scripts" / "benchmark_transcription.py"
)
bench = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(bench)


def test_wer_and_cer_count_edits():
    assert bench.wer("a b c", "a b c") == 0.0
    assert bench.wer("a b c", "a x c") > 0
    assert bench.cer("abc", "abd") > 0


def test_urdu_normalisation_removes_diacritics_and_unifies_letter_forms():
    plain = "زر"
    with_kasra = "زِر"  # z + kasra + r
    assert bench.normalize(with_kasra, "ur") == bench.normalize(plain, "ur")
    assert bench.normalize("ي", "ur") == bench.normalize("ی", "ur")
    assert bench.normalize("ك", "ur") == bench.normalize("ک", "ur")


def test_normalisation_never_merges_distinct_words():
    assert bench.normalize("کتاب", "ur") != bench.normalize("کتابیں", "ur")
