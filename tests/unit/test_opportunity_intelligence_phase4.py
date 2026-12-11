"""Phase 4 opportunity intelligence: semantic dupes, demand/diff gates, entertainment bar."""
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "api"))
sys.path.insert(0, str(ROOT / "shared"))

from app import creative, playbook, qualification, semantic  # noqa: E402

BP_CREATOR = {
    "name": "Breakthrough Pulse",
    "creative_dna": playbook.creative_dna({"name": "Breakthrough Pulse"}),
}

QUESTION = {"id": "e1", "authority": "social", "provider": "reddit",
            "title": "Why does my export crash when I enable optical flow?",
            "url": "https://reddit.test/q1", "summary": "Export fails with optical flow on."}


def _cand(title, *, premise=None, demo=None, contrib=None, refs=()):
    concept = {
        "premise": premise or "A viewer's export dies when optical flow is on.",
        "demonstration": demo or "Rebuild the same timeline with and without optical flow on screen.",
        "visible_result": "Two export attempts side by side.",
        "unique_contribution": contrib or "Show the failure on camera instead of describing settings.",
        "experiment_status": "PROPOSED_EXPERIMENT",
    }
    return {
        "title": title, "angle": "test", "hook": "Can optical flow break your export?",
        "promise": "You see which setting triggers the crash.", "audience": "solo editors",
        "concept": concept, "evidence_refs": list(refs),
        "sources": [r["url"] for r in refs],
    }


def test_semantic_near_duplicate_catches_paraphrase():
    prior = _cand("Optical flow export crash on a real DaVinci timeline")
    paraphrase = _cand(
        "When optical flow makes your DaVinci export fail on a real edit",
        premise=prior["concept"]["premise"],
        demo=prior["concept"]["demonstration"],
        contrib=prior["concept"]["unique_contribution"],
    )
    score, basis = semantic.near_duplicate_score(paraphrase, prior)
    # With the embedder reachable the paraphrase is caught by embedding; without
    # it the deterministic token overlap still catches it.
    assert basis in ("tokens", "embedding") and score >= semantic.SEMANTIC_NEAR_THRESHOLD
    dupes = creative.near_duplicates(paraphrase, [prior])
    # Concept overlap is preferred when both sides carry full premises;
    # semantic_* is the fallback for paraphrases without shared concept fields.
    assert dupes and (
        dupes[0]["basis"].startswith("semantic_") or dupes[0]["basis"] == "concept"
    )


def test_lab_style_prior_in_memory_patterns_gates_semantic_repeat():
    prior_title = "Three AI caption tools timed on one noisy podcast clip"
    memory = [
        "Rejected pattern: timed comparison of AI caption tools on the same podcast clip."
    ]
    again = _cand(
        "AI caption apps compared on an identical podcast clip with a stopwatch",
        premise="Find which caption tool finishes first on the same audio.",
        demo="Run three apps on one clip and time each pass.",
        contrib="Stopwatch on screen instead of feature lists.",
        refs=(QUESTION,),
    )
    again["sources"] = [QUESTION["url"]]
    signals = [{"id": "s1", "classification": "OBSERVED_DEMAND",
                "subject": "ai caption tools podcast"}]
    _ed, block = qualification.score(
        again, [QUESTION], signals, None, [prior_title], memory_patterns=memory)
    assert "near_duplicate_premise" in block["gates"]


def test_no_evidenced_demand_without_signals_or_lens():
    video_only = {"id": "e9", "authority": "video", "provider": "youtube",
                  "title": "Optical flow export tips", "url": "https://youtube.test/v9"}
    bare = _cand("Optical flow export test on a real timeline", refs=(video_only,))
    bare["sources"] = [video_only["url"]]
    _ed, block = qualification.score(bare, [video_only], [], None, [])
    # Unproven demand is uncertainty, recorded — it does not refuse an original
    # experiment outright.
    assert "no_evidenced_demand" in block["uncertainty"]


def test_a_factual_news_citation_is_not_a_demand_signal():
    """A release article is a new capability, not evidence anyone asked."""
    news = {"id": "e2", "authority": "news", "provider": "gdelt",
            "title": "A new model was released", "url": "https://news.test/1",
            "summary": "A new model was released."}
    cand = _cand("A new model was released", refs=(news,))
    cand["sources"] = [news["url"]]
    _ed, block = qualification.score(cand, [news], [], None, [])
    assert "no_evidenced_demand" in block["uncertainty"]


def test_observed_demand_and_contribution_clear_integrity_gates():
    good = _cand(
        "Optical flow export crash test on a real DaVinci timeline",
        refs=(QUESTION,),
    )
    good["sources"] = [QUESTION["url"]]
    signals = [{
        "id": "s1", "classification": "OBSERVED_DEMAND",
        "subject": "optical flow export crash",
    }]
    _ed, block = qualification.score(good, [QUESTION], signals, None, [])
    assert "no_evidenced_demand" not in block["uncertainty"]
    assert "weak_differentiation" not in block["uncertainty"]


def test_boring_tech_explainer_gets_boring_gate():
    explain = _cand(
        "How the PostgreSQL WAL replay pipeline works under the hood",
        premise="A technical explanation of write-ahead log replay.",
        demo="Slide through architecture diagrams.",
        contrib="",
        refs=(QUESTION,),
    )
    explain["sources"] = [QUESTION["url"]]
    gates = qualification.hard_gates(explain, BP_CREATOR, [QUESTION])
    assert "boring_tech_entertainment" not in gates and "technical_explanation" not in gates
    _ed, block = qualification.score(explain, [QUESTION], [], BP_CREATOR, [])
    assert ("boring_tech_entertainment" in block["repairable"]
            or "technical_explanation" in block["repairable"])


def test_breakthrough_pulse_listicle_gets_generic_entertainment_gate():
    listicle = _cand(
        "Top 5 AI video tools every editor should try this week",
        premise="A roundup of AI tools.",
        demo="Walk through each tool's marketing page.",
        contrib="",
        refs=(QUESTION,),
    )
    listicle["sources"] = [QUESTION["url"]]
    signals = [{"id": "s1", "classification": "OBSERVED_DEMAND", "subject": "ai video tools"}]
    gates = qualification.hard_gates(listicle, BP_CREATOR, [QUESTION])
    assert "generic_entertainment_packaging" not in gates
    _ed, block = qualification.score(listicle, [QUESTION], signals, BP_CREATOR, [])
    assert "generic_entertainment_packaging" in block["repairable"]


def test_entertainment_format_penalty_downranks_generic_archetype():
    newsy = _cand(
        "The new AI chip breakthrough everyone is talking about",
        premise="Summarize the announcement.",
        demo="Read the press release highlights.",
        contrib="",
    )
    assert playbook.entertainment_format_penalty(newsy, BP_CREATOR) >= 2
    experiment = _cand(
        "Two AI denoise plugins benchmarked on the same grainy night clip",
        demo="Benchmark each plugin on the same grainy clip and time each export on screen.",
        contrib="Side-by-side timing instead of spec sheets.",
        refs=(QUESTION,),
    )
    assert playbook.entertainment_format_penalty(experiment, BP_CREATOR) == 0