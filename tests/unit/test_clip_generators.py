"""Five deterministic moment generators and boundary repair."""
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "worker"))
sys.path.insert(0, str(ROOT / "shared"))

from clip.generators import (  # noqa: E402
    detect_moments,
    demonstration_moments,
    interaction_moments,
    repair_boundaries,
    semantic_moments,
)
from clip.select import Sentence  # noqa: E402


def s(start, end, text):
    return Sentence(start, end, text)


def test_question_answer_is_one_semantic_moment():
    sentences = [s(0, 2, "What is the key idea?"), s(2.2, 4, "It is practice.")]
    moments = semantic_moments(sentences)
    assert len(moments) == 1
    assert moments[0].generator == "semantic"
    assert moments[0].start == 0 and moments[0].end == 4


def test_instruction_plus_result_is_a_demonstration():
    sentences = [s(10, 12, "First, click the export button."),
                 s(12.2, 14, "There you go, the file is ready.")]
    moments = demonstration_moments(sentences)
    assert [m.generator for m in moments] == ["demonstration"]
    assert moments[0].end == 14


def test_reaction_exchange_is_an_interaction_moment():
    sentences = [s(20, 21, "That is crazy."), s(21.1, 22, "I know, right?")]
    assert [m.generator for m in interaction_moments(sentences)] == ["interaction"]


def test_boundary_repair_snaps_to_sentence_edges():
    sentences = [s(0, 3, "Here is the whole explanation."),
                 s(3.2, 6, "It ends with a result.")]
    repaired = repair_boundaries(
        type("M", (), {"start": 1.0, "end": 4.0, "generator": "narrative",
                       "label": "setup_outcome", "prior": 1.0})(),
        sentences, duration=10, min_seconds=2, max_seconds=8,
    )
    assert repaired is not None
    assert repaired.start == 0 and repaired.end == 6


def test_short_moment_expands_through_neighbouring_sentences():
    sentences = [s(0, 3, "First part of the explanation."),
                 s(3.2, 6, "Second part continues it."),
                 s(6.2, 9, "The result is clear now.")]
    short = type("M", (), {"start": 1.0, "end": 2.0, "generator": "semantic",
                           "label": "insight", "prior": 1.0})()
    repaired = repair_boundaries(short, sentences, duration=20,
                                 min_seconds=7, max_seconds=15)
    assert repaired is not None
    assert repaired.end - repaired.start >= 7
    assert repaired.start == 0 and repaired.end in (6, 9)


def test_boundary_repair_rejects_impossible_spans():
    sentences = [s(0, 1, "Short.")]
    base = type("M", (), {"start": 0, "end": 1, "generator": "semantic",
                          "label": "insight", "prior": 1.0})()
    assert repair_boundaries(base, sentences, duration=10, min_seconds=2,
                             max_seconds=8) is None
    late = type("M", (), {"start": 9, "end": 20, "generator": "semantic",
                          "label": "insight", "prior": 1.0})()
    assert repair_boundaries(late, sentences, duration=10, min_seconds=2,
                             max_seconds=8) is None


def test_detect_moments_are_sorted_and_labelled():
    sentences = [
        s(0, 2, "Why does this matter?"),
        s(2.1, 4, "Because it changes the workflow."),
        s(20, 22, "Watch this result."),
    ]
    moments = detect_moments(sentences)
    assert [m.start for m in moments] == sorted(m.start for m in moments)
    assert {m.generator for m in moments} >= {"semantic"}


def test_a_span_a_hair_under_the_floor_survives():
    """The last sentence can end 40 ms before the floor; that is still a
    complete thought, not a reason to drop the moment. Measured 2026-12-06: a
    real 45 s run expanded to 13.96 s against a 14 s floor and every AI
    candidate was discarded, leaving only the user's window."""
    sentences = [s(0, 5.5, "First part of the explanation."),
                 s(5.7, 9.0, "Second part continues it."),
                 s(9.2, 13.9, "The result is clear now.")]
    short = type("M", (), {"start": 1.0, "end": 2.0, "generator": "semantic",
                           "label": "insight", "prior": 1.0})()
    repaired = repair_boundaries(short, sentences, duration=45,
                                 min_seconds=14, max_seconds=60)
    assert repaired is not None
    assert repaired.end - repaired.start >= 14
