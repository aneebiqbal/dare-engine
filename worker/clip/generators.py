"""Clip candidate generation: five labelled, deterministic moment detectors.

The cheap scan stays cheap. Each detector looks for a different kind of value —
semantic explanation, narrative resolution, demonstration, interaction — plus the
existing sentence-window generator. Nothing here calls a model; the expensive
rubric scoring only sees the merged, de-duplicated candidate pool.

Detectors were designed against the techniques documented in
`worker/clip/select.py` (sentence-aligned windows, speech-edge snapping,
self-contained micro-stories) and extended with the moment taxonomy required for
non-gaming footage (tutorials, interviews, demos, conversations).
"""
from __future__ import annotations

import dataclasses
import re

from .select import Sentence

QUESTION = re.compile(r"\?\s*$")
INSIGHT = re.compile(
    r"\b(the reason|because|what this means|means that|important|key point|"
    r"in other words|so what)\b", re.I)
OUTCOME = re.compile(
    r"\b(turned out|ended up|finally|in the end|the result|result was|"
    r"that'?s why|it worked|didn'?t work)\b", re.I)
DEMO = re.compile(
    r"\b(first,? |now (i|we|you)|step \d|click|type |run |install|setup|"
    r"let'?s|you (should|can)|here'?s how|watch this|there you go|done)\b", re.I)
REACTION = re.compile(
    r"\b(lol|haha|laugh|wow|no way|oh my|that'?s crazy|insane|joke|funny)\b",
    re.I,
)


@dataclasses.dataclass
class Moment:
    start: float
    end: float
    generator: str
    label: str
    prior: float


def _clamp_span(start: float, end: float, lo: float, hi: float,
                min_seconds: float, max_seconds: float) -> tuple[float, float] | None:
    start = max(lo, start)
    end = min(hi, end)
    if end - start < min_seconds:
        return None
    return start, min(end, start + max_seconds)


def semantic_moments(sentences: list[Sentence]) -> list[Moment]:
    """Questions plus their answers, and explicit insight statements."""
    out: list[Moment] = []
    for i, s in enumerate(sentences):
        text = s.text.strip()
        if not text:
            continue
        if QUESTION.search(text):
            end = sentences[i + 1].end if i + 1 < len(sentences) else s.end
            out.append(Moment(s.start, end, "semantic", "question_answer", 1.5))
        elif INSIGHT.search(text):
            out.append(Moment(s.start, s.end, "semantic", "insight", 1.3))
    return out


def narrative_moments(sentences: list[Sentence]) -> list[Moment]:
    """Setup-to-outcome runs and pause-delimited arcs."""
    out: list[Moment] = []
    for i, s in enumerate(sentences):
        run = [s]
        for nxt in sentences[i + 1 : i + 5]:
            if nxt.start - run[-1].end > 1.6:
                break
            run.append(nxt)
            if OUTCOME.search(nxt.text):
                out.append(Moment(
                    run[0].start, run[-1].end, "narrative", "setup_outcome", 1.4,
                ))
                break
    return out


def demonstration_moments(sentences: list[Sentence]) -> list[Moment]:
    """Instruction followed by its visible result."""
    out: list[Moment] = []
    for i, s in enumerate(sentences):
        if DEMO.search(s.text) and i + 1 < len(sentences):
            nxt = sentences[i + 1]
            if nxt.start - s.end <= 1.2:
                out.append(Moment(
                    s.start, nxt.end, "demonstration", "instruction_result", 1.35,
                ))
    return out


def interaction_moments(sentences: list[Sentence]) -> list[Moment]:
    """Short exchanges and reactions: the interview/podcast/comedy signal."""
    out: list[Moment] = []
    for i, s in enumerate(sentences[:-1]):
        nxt = sentences[i + 1]
        short = len(s.text.split()) <= 8 and len(nxt.text.split()) <= 8
        reactive = bool(REACTION.search(s.text) or REACTION.search(nxt.text))
        if (short and nxt.start - s.end <= 0.9) or reactive:
            out.append(Moment(
                s.start, nxt.end, "interaction", "exchange_reaction", 1.2,
            ))
    return out


def detect_moments(sentences: list[Sentence]) -> list[Moment]:
    moments: list[Moment] = []
    moments += semantic_moments(sentences)
    moments += narrative_moments(sentences)
    moments += demonstration_moments(sentences)
    moments += interaction_moments(sentences)
    return sorted(moments, key=lambda m: m.start)


def repair_boundaries(moment: Moment, sentences: list[Sentence], duration: float,
                      min_seconds: float, max_seconds: float) -> Moment | None:
    """Snap a moment to real sentence edges; reject impossible intervals.

    Expansion only consumes neighbouring transcript sentences — it never
    invents words or bridges unrelated statements.
    """
    if duration <= 0 or moment.end <= moment.start:
        return None
    start = moment.start
    end = moment.end
    # Start: pull back to the sentence edge immediately before/at the moment.
    covering = [s for s in sentences if s.start <= start < s.end]
    if covering:
        start = covering[0].start
    else:
        before = [s for s in sentences if s.end <= start]
        start = (
            before[-1].start
            if before and start - before[-1].end <= 1.6
            else max(0.0, start)
        )
    # End: extend through any sentence the moment cuts mid-way.
    tail = [s for s in sentences if s.start < end < s.end]
    if tail:
        end = tail[0].end
    # Bounded expansion: only real neighbouring sentences, never invented text.
    guard = 0
    while end - start < min_seconds and guard < len(sentences) + 2:
        guard += 1
        following = [
            s for s in sentences
            if s.start >= end - 1e-6 and s.start - end <= 1.6
        ]
        if following and following[0].end <= duration + 1e-6:
            end = following[0].end
            continue
        preceding = [
            s for s in sentences
            if s.end <= start + 1e-6 and start - s.end <= 1.6
        ]
        if preceding:
            start = preceding[-1].start
            continue
        break
    # A span that lands a hair under the floor is still a complete thought: the
    # last sentence can end 40 ms early. Extend to the floor instead of dropping
    # the moment (measured 2026-12-06: 13.96 s against a 14 s floor threw away
    # every AI candidate for a real 45 s run, leaving only the user's window).
    if end - start < min_seconds and min_seconds - (end - start) <= 0.5:
        end = min(start + min_seconds, duration)
    span = _clamp_span(start, end, 0.0, duration, min_seconds, max_seconds)
    if span is None:
        return None
    start, end = span
    if end <= start or end > duration + 1e-6:
        return None
    return Moment(start, end, moment.generator, moment.label, moment.prior)
