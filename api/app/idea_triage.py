"""Organize ideas into the creator-facing states, without deleting or promoting.

The brief asks for ideas to be organized as exploratory / needs improvement /
qualified / ready for production / creator approved. The last two belong to the
production and approval flows, which only a creator can enter. This module owns
the first three and never decides the last two:

* ``needs_improvement`` — a near-duplicate of another idea, a curiosity score of
  1 or less, or a title that asserts an outcome nobody ran ("10x faster",
  "90% of cases"). Nothing is deleted; the reason is recorded.
* ``qualified`` — a real editorial read (curiosity >= 2 and originality >= 2)
  with no blocking defect. Conservative on purpose: a weak signal stays
  exploratory rather than being talked up.
* ``exploratory`` — everything else, including every recovered concept.

Measured 2026-12-06 on 56 production ideas: 0 exact duplicate titles, but 29
pairs at token-Jaccard >= 0.6 forming 13 clusters that cover 35 ideas — one
formula ("your X is broken, here is the hidden fix") repeated across subjects.
"""
from __future__ import annotations

import re

EXPLORED = "exploratory"
NEEDS_IMPROVEMENT = "needs_improvement"
QUALIFIED = "qualified"

_STOP = {
    "a", "an", "the", "of", "for", "to", "in", "on", "and", "or", "is", "are",
    "why", "how", "what", "your", "you", "with", "without", "can", "cant",
    "cannot", "do", "does", "did", "my", "we", "it", "its", "as", "at", "by",
    "from", "that", "this", "be", "been", "still", "just", "now", "new",
}
# A title that claims a measured result nobody measured.
_OUTCOME = re.compile(
    r"\b\d+(?:\.\d+)?\s*(?:seconds?|secs?|minutes?|mins?|hours?|hrs?|days?|"
    r"weeks?|months?)\b"
    r"|\b\d+(?:\.\d+)?\s*%"
    r"|\b\d+(?:\.\d+)?\s*x\b"
    r"|\b\d+(?:\.\d+)?\s*(?:percent|faster|slower|cheaper)\b",
    re.IGNORECASE,
)


def tokens(text: str) -> set[str]:
    return {w for w in re.findall(r"[a-z0-9]+", (text or "").lower())
            if w not in _STOP and len(w) > 2}


def jaccard(a: set[str], b: set[str]) -> float:
    if not a or not b:
        return 0.0
    return len(a & b) / len(a | b)


def near_duplicates(titles: list[str], threshold: float = 0.6) -> dict[int, str]:
    """Map index -> the earlier title it too closely resembles."""
    seen: list[tuple[str, set[str]]] = []
    out: dict[int, str] = {}
    for i, title in enumerate(titles):
        toks = tokens(title)
        for other, other_toks in seen:
            if jaccard(toks, other_toks) >= threshold:
                out[i] = other
                break
        seen.append((title, toks))
    return out


def classify(idea: dict, duplicate_of: str | None = None) -> tuple[str, list[str]]:
    """(state, reasons) for one idea. Never returns a production/approval state."""
    reasons: list[str] = []
    title = idea.get("title") or ""
    qual = idea.get("qualification") or {}
    editorial = idea.get("editorial") or {}
    scores = editorial.get("quality_scores") or {}

    if duplicate_of:
        reasons.append(f"near-duplicate of “{duplicate_of}”")
    curiosity = scores.get("curiosity")
    if isinstance(curiosity, (int, float)) and curiosity <= 1:
        reasons.append(f"curiosity {curiosity:g}/4")
    if _OUTCOME.search(title):
        reasons.append("title asserts an outcome nobody ran")
    defects = qual.get("defects") or editorial.get("defects") or []
    blocking = [d for d in defects
                if d in ("IMPLAUSIBLE_PRODUCTION", "FORCED_COMPARISON",
                         "GENERIC_TUTORIAL")]
    if blocking:
        reasons.append("defect: " + ", ".join(blocking))
    if reasons:
        return NEEDS_IMPROVEMENT, reasons

    originality = scores.get("originality")
    if (isinstance(curiosity, (int, float)) and curiosity >= 2
            and isinstance(originality, (int, float)) and originality >= 2
            and not blocking):
        return QUALIFIED, [f"curiosity {curiosity:g}, originality {originality:g}"]
    return EXPLORED, []
