"""A citation must actually bear on the claim it is attached to.

Measured 2026-12-07 on the golden research topic ("forgotten technology still
running the web"): the retrieved set included an Indonesian sales-system thesis,
a story about a Russian espionage charge and a tween gift guide, and the model
attached those URLs to concepts about school gradebooks and legacy tech. A URL
alone qualified an idea as evidence-backed.

`shape_candidates` now requires one shared specific term between the claim and
the cited source. A candidate whose citations all fail becomes uncited and drops
out, so an unsupported premise is rejected rather than presented as verified.
"""
from __future__ import annotations

import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "api"))
sys.path.insert(0, str(ROOT / "shared"))

from app import intelligence  # noqa: E402


def _item(id_, title, summary="", url="https://example.test/x"):
    return {"id": id_, "title": title, "summary": summary, "url": url,
            "provider": "searxng", "authority": "news", "published_at": None}


def test_an_unrelated_citation_cannot_qualify_a_concept():
    labelled = [_item("e1", "Russian national charged with spying on Silicon Valley",
                      "A former security researcher was indicted in California.")]
    raw = [{
        "title": "The 2017 Web System That Still Runs The School",
        "hook": "This 2017 web system is still running the school's gradebook.",
        "promise": "Viewers question the necessity of new tech.",
        "premise": "An old gradebook system still processes grades for a school.",
        "source_ids": ["e1"],
    }]
    assert intelligence.shape_candidates(raw, labelled) == []


def test_spam_citations_are_dropped_even_when_a_real_one_is_present():
    labelled = [
        _item("e1", "The 47 best gift ideas for tweens and teens in 2026"),
        _item("e2", "Legacy gradebook still processing at district school",
             "The 2017 gradebook application remains in daily use."),
    ]
    raw = [{
        "title": "The 2017 Gradebook That Never Logged Off",
        "hook": "A district still runs its 2017 gradebook every day.",
        "premise": "The district gradebook application is still in daily use.",
        "source_ids": ["e1", "e2"],
    }]
    out = intelligence.shape_candidates(raw, labelled)
    assert len(out) == 1
    # Only the source that bears on the claim survives.
    assert out[0]["sources"] == ["https://example.test/x"]
    assert [r["id"] for r in out[0]["evidence_refs"]] == ["e2"]


def test_a_missing_evidence_id_cannot_certify_a_claim():
    labelled = [_item("e1", "Legacy gradebook still processing at district school")]
    raw = [{"title": "The 2017 Gradebook", "hook": "still running",
            "premise": "gradebook in daily use", "source_ids": ["e99"]}]
    assert intelligence.shape_candidates(raw, labelled) == []


def test_a_source_that_bears_on_the_claim_is_kept():
    labelled = [_item("e1", "Legacy gradebook still processing at district school",
                      "The 2017 gradebook application remains in daily use.")]
    raw = [{"title": "The 2017 Gradebook That Never Logged Off",
            "hook": "A district still runs its 2017 gradebook every day.",
            "premise": "The district gradebook application is still in daily use.",
            "source_ids": ["e1"]}]
    out = intelligence.shape_candidates(raw, labelled)
    assert len(out) == 1 and out[0]["sources"] == ["https://example.test/x"]


def test_no_retrieved_records_means_no_invented_ideas():
    """With nothing stored, ideation returns an honest empty result rather than
    fabricating a brief; the caller labels that exploratory."""
    user = {"id": "u"}
    topic = {"id": "t", "name": "n", "region": None, "language": None}
    candidates, fallback = intelligence.generate_with_user(user, topic, [], None)
    assert candidates == [] and fallback is True
