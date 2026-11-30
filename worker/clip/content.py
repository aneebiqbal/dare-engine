"""Content-type awareness for clip discovery.

The pipeline was built on gaming footage. A tutorial, podcast or review is
valuable for different reasons, so the cheap detector stays generic and the
editorial prompts say what kind of moment to look for. Detection is a labelled
keyword heuristic: it never claims to know the creator's intent.
"""
from __future__ import annotations

CONTENT_TYPES = (
    "podcast", "interview", "education", "tutorial", "commentary", "review",
    "storytelling", "comedy", "live_stream", "gaming", "mixed",
)

# Keyword signals are deliberately broad; a single mention is not enough, and a
# tie falls through to the more general type rather than guessing.
SIGNALS: dict[str, tuple[str, ...]] = {
    "gaming": ("gameplay", "boss fight", "level up", "headshot", "spawn",
               "no scope", "lets play", "let's play", "minecraft", "fortnite"),
    "podcast": ("podcast", "episode", "my guest", "we talk about", "host"),
    "interview": ("interview", "tell us", "my guest", "question", "answer"),
    "education": ("learn", "lesson", "explain", "study", "course", "concept"),
    "tutorial": ("tutorial", "how to", "step by step", "install", "settings",
                 "follow along"),
    "commentary": ("commentary", "react", "reaction", "my thoughts", "take"),
    "review": ("review", "verdict", "rating", "worth buying", "score out of"),
    "storytelling": ("story", "when i was", "then suddenly", "twist"),
    "comedy": ("joke", "laugh", "funny", "hilarious", "skit"),
    "live_stream": ("live", "chat", "subscribers", "donate", "stream"),
}

GUIDANCE: dict[str, str] = {
    "gaming": "A valuable gaming moment may be a surprising play, a discovery, "
              "a mistake corrected, or a genuine reaction.",
    "podcast": "A valuable podcast moment may be an unexpected argument, a "
               "personal revelation, or an exchange that changes direction.",
    "interview": "A valuable interview moment may be a direct answer, a "
                 "disagreement, or a question that reframes the subject.",
    "education": "A valuable educational moment explains a difficult concept "
                 "or corrects a common misunderstanding.",
    "tutorial": "A valuable tutorial moment demonstrates a result, shows the "
                "exact steps, or fixes a mistake.",
    "commentary": "A valuable commentary moment states a strong opinion or a "
                  "surprising interpretation with support.",
    "review": "A valuable review moment gives a verdict, a comparison, or a "
              "concrete reason to buy or avoid.",
    "storytelling": "A valuable story moment contains a turning point, a "
                    "reveal, or a complete mini-arc.",
    "comedy": "A valuable comedy moment lands a punchline or a genuinely "
              "unexpected reaction.",
    "live_stream": "A valuable live moment is an unplanned event, a viewer "
                   "interaction, or a turning point in the session.",
    "mixed": "Judge the window on its own: hook, payoff and standalone clarity.",
}


def detect_content_type(transcript: str) -> str:
    """Return one labelled content type, or `mixed` when nothing is clear."""
    text = (transcript or "").lower()
    scores = {
        name: sum(1 for needle in needles if needle in text)
        for name, needles in SIGNALS.items()
    }
    best = max(scores, key=lambda name: (scores[name], -list(SIGNALS).index(name)))
    if scores[best] < 2:
        return "mixed"
    # A tie between education and tutorial resolves to the broader type.
    top = [name for name, value in scores.items() if value == scores[best]]
    if len(top) > 1 and "education" in top:
        return "education"
    return best


def guidance(content_type: str | None) -> str:
    return GUIDANCE.get(content_type or "", GUIDANCE["mixed"])
