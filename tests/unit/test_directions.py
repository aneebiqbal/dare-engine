"""Six research directions from the approved strategy: distinct, evidenced,
never padded. Pure builder tests (the DB sync is verified against Postgres)."""
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "api"))
sys.path.insert(0, str(ROOT / "shared"))

from app import directions as dr  # noqa: E402


def _item(label, kinds=("answer",), uncertainty="medium", **extra):
    return {"label": label, "uncertainty": uncertainty, "provenance": "research",
            "basis": [{"kind": k, "text": f"{k} basis", "ref": f"r-{k}"} for k in kinds], **extra}


def _strategy(opps=(), topics=(), pillars=()):
    return {"sections": {
        "positioning": {"value": "Surprising tech experiments for curious viewers."},
        "formats": {"items": [{"label": "Experiments", "feasible": True},
                              {"label": "Studio interviews", "feasible": False},
                              {"label": "Comparisons", "feasible": True}]},
        "production_constraints": {"items": [{"label": "No on-camera presenting"}]},
        "research_opportunities": {"items": list(opps)},
        "initial_topics": {"items": list(topics)},
        "content_pillars": {"items": list(pillars)},
    }}


RICH = _strategy(
    opps=[
        _item("Uncovered audience question: can a cheap microphone beat an expensive one",
              ("demand",), "high", topic="can a cheap microphone beat an expensive one"),
        _item("TechCo covers “open-source Mac apps”; you do not yet", ("competitor",),
              topic="open-source Mac apps"),
        _item("Avoid: crypto hype", ("model",)),
    ],
    topics=[_item("offline AI for developers"), _item("video editors compared"),
            _item("open source Mac apps")],          # near-duplicate of the competitor gap
    pillars=[_item("Home studio on a budget", pillar="Home studio on a budget"),
             _item("Hardware myths", pillar="Hardware myths"),
             _item("Retro computing", pillar="Retro computing")],
)


def test_exactly_six_distinct_directions_when_evidence_allows():
    out = dr.build_directions(RICH)
    labels = [d["label"] for d in out["directions"]]
    assert len(labels) == 6 and out["insufficient"] is None
    assert len({lbl.lower() for lbl in labels}) == 6
    assert "open source Mac apps" not in labels        # near duplicate dropped
    assert not any(lbl.lower().startswith("avoid") or "crypto" in lbl for lbl in labels)


def test_every_direction_has_the_required_fields_and_real_basis():
    for d in dr.build_directions(RICH)["directions"]:
        for field in ("opportunity", "fit", "audience_problem", "signals",
                      "research_questions", "formats", "feasibility", "confidence", "effort"):
            assert d[field], (d["label"], field)
        assert all(s["kind"] in ("demand", "competitor", "answer") for s in d["signals"])
        assert "Studio interviews" not in d["formats"]   # not producible


def test_evidence_first_ordering_and_honest_confidence():
    first = dr.build_directions(RICH)["directions"][0]
    assert first["label"] == "can a cheap microphone beat an expensive one"
    assert first["audience_problem"].startswith("Viewers are already asking")
    assert first["confidence"] == "low"          # strategy uncertainty "high"
    assert first["effort"].startswith("light")
    pillar = next(d for d in dr.build_directions(RICH)["directions"] if d["origin"] == "content_pillars")
    assert pillar["effort"].startswith("full") and pillar["fit"].startswith("One of the channel's content pillars")


def test_thin_strategy_is_not_padded():
    out = dr.build_directions(_strategy(topics=[_item("offline AI for developers"),
                                                _item("offline AI tools for developers")]))
    assert len(out["directions"]) == 1
    assert "never padded" in out["insufficient"]


def test_no_strategy_means_no_directions():
    out = dr.build_directions(None)
    assert out["directions"] == [] and out["insufficient"]


def test_existing_interests_are_flagged_not_duplicated():
    out = dr.build_directions(RICH, existing_labels=["Hardware myths"])
    flagged = [d["label"] for d in out["directions"] if d["already_an_interest"]]
    assert flagged == ["Hardware myths"]
