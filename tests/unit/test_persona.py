"""Creator persona engine (api/app/persona.py), the per-channel Creative
Playbook (playbook.channel_playbook) and competitor intelligence
(api/app/competitor_intel.py). Pure functions only; no database, no network."""
import datetime
import json
import pathlib
import sys

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "api"))

from app import competitor_intel as ci  # noqa: E402
from app import persona as ps  # noqa: E402
from app import playbook as pb  # noqa: E402

NOW = datetime.datetime(2026, 12, 4, 12, 0, tzinfo=datetime.timezone.utc)

# Answers shaped like a tech-humour channel (the owner's Breakthrough Pulse):
# nothing in the engine names it; the identity must come out of these.
TECH_FUN = {"interests": ["AI", "Video editing", "Tech experiments", "Creative tools"],
            "expertise": ["experienced"], "content": ["experiments", "explainers"],
            "recording": ["screen", "voice"], "time": ["2to5"], "languages": ["en"],
            "goals": ["grow", "teach"], "tone": ["humorous", "energetic"]}
INTERVIEW = {"p_laugh": ["twist", "absurd"], "p_difficulty": ["easy"],
             "p_story": ["diary", "reveal"]}


def _inputs(answers=None, persona_answers=None, **over):
    base = {"channel": {"display_name": "Test", "description": "", "language": "en"},
            "answers": dict(TECH_FUN if answers is None else answers),
            "persona_answers": dict(INTERVIEW if persona_answers is None else persona_answers),
            "videos": [], "strategy": None, "model": {}}
    base.update(over)
    return base


# --- derive -------------------------------------------------------------------------

def test_identity_is_proposed_from_answers_not_hard_coded():
    fields = ps.derive(_inputs())
    ident = fields["identity"]
    assert ident["value"] == "Making technology unexpectedly entertaining"
    assert ident["status"] == "inferred" and 0 < ident["confidence"] < 1
    assert any(e["ref"] == "interests" for e in ident["evidence"])
    traits = fields["personality"]["value"]
    for t in ("curious", "humorous", "playful", "inventive", "surprising",
              "intelligent but accessible", "visual"):
        assert t in traits
    assert fields["personality"]["status"] == "inferred"
    assert all(fields["personality"]["per_item"][t] for t in traits)


def test_a_different_channel_gets_a_different_identity():
    cooking = dict(TECH_FUN, interests=["Baking", "Recipes"], tone=["calm"],
                   content=["tutorials"])
    fields = ps.derive(_inputs(cooking, {}))
    assert fields["identity"]["value"] == "Making cooking easy to understand"
    assert "humorous" not in fields["personality"]["value"]


def test_without_humour_signals_no_entertainment_identity():
    fields = ps.derive(_inputs(dict(TECH_FUN, tone=["analytical"], content=["explainers"]), {}))
    assert "entertaining" not in fields["identity"]["value"]


def test_confirmed_vs_inferred_provenance():
    fields = ps.derive(_inputs())
    assert fields["interests"]["status"] == "confirmed"
    assert fields["interests"]["confidence"] is None
    assert fields["humor_style"]["status"] == "confirmed"
    assert "Unexpected twists" in fields["humor_style"]["value"]
    assert fields["production_difficulty"]["status"] == "confirmed"
    assert fields["narration_style"]["status"] == "inferred"
    assert fields["boundaries"]["value"] == ["No on-camera presenting"]
    assert fields["boundaries"]["status"] == "inferred"
    assert fields["evidence_uncertainty"]["value"][-1].startswith("Nothing here uses analytics")


def test_language_from_channel_metadata_is_inferred_not_asked():
    a = {k: v for k, v in TECH_FUN.items() if k != "languages"}
    inputs = _inputs(a, {}, channel={"language": "en-GB", "description": ""})
    fields = ps.derive(inputs)
    assert fields["language"]["status"] == "inferred"
    assert fields["language"]["evidence"][0]["kind"] == "channel"
    ids = [q["id"] for q in ps.question_bank(inputs, fields, "c1", 0)]
    assert "languages" not in ids


def test_duration_inferred_from_stored_uploads():
    vids = [{"title": f"v{i}", "duration_seconds": 300 + i} for i in range(4)]
    fields = ps.derive(_inputs(videos=vids))
    assert fields["preferred_duration"]["status"] == "inferred"
    assert fields["preferred_duration"]["value"] == "3 to 8 minutes"


def test_model_items_only_with_real_citations():
    facts = {"A:interests": "AI; Video editing", "V1": "I broke my render"}
    raw = {"identity": {"text": "Turning tech mishaps into comedy", "based_on": ["A:interests"]},
           "personality": [{"trait": "mischievous", "based_on": ["V1"]},
                           {"trait": "made up", "based_on": ["X9"]}],
           "humor_style": {"text": "Slapstick", "based_on": []},
           "questions": [{"prompt": "Which tool do you break most often?",
                          "options": ["Premiere", "Resolve"], "field": "humor_style"}]}
    shaped = ps.shape_inference(raw, facts)
    assert shaped["identity"]["evidence"][0]["ref"] == "A:interests"
    assert [t["trait"] for t in shaped["personality"]] == ["mischievous"]
    assert "humor_style" not in shaped
    assert shaped["questions"][0]["id"] == "model_1"
    fields = ps.derive(_inputs(model=shaped))
    alt = fields["identity"]["alternatives"][0]
    assert alt["value"] == "Turning tech mishaps into comedy" and alt["source"] == "model"
    assert "mischievous" in fields["personality"]["value"]


# --- merge: creator decisions win, rejections stick -----------------------------------

def test_merge_keeps_approved_and_edited_and_attaches_suggestions():
    derived = ps.derive(_inputs())
    prev = {"identity": {**derived["identity"], "value": "My own words", "status": "edited"},
            "personality": {**derived["personality"], "status": "approved"}}
    newer = ps.derive(_inputs(dict(TECH_FUN, tone=["calm"]), INTERVIEW))
    merged = ps.merge(prev, newer)
    assert merged["identity"]["value"] == "My own words"
    assert merged["identity"]["status"] == "edited"
    assert merged["identity"]["suggestion"]["value"] == newer["identity"]["value"]
    assert merged["personality"]["status"] == "approved"


def test_rejected_value_is_never_proposed_again():
    derived = ps.derive(_inputs())
    prev = {"identity": {**derived["identity"], "status": "rejected"}}
    merged = ps.merge(prev, ps.derive(_inputs()))
    assert merged["identity"]["status"] == "rejected"
    other = ps.derive(_inputs(dict(TECH_FUN, tone=["analytical"], content=["tutorials"]), {}))
    merged2 = ps.merge(merged, other)
    assert merged2["identity"]["status"] == "inferred"
    assert merged2["identity"]["rejected_values"] == ["Making technology unexpectedly entertaining"]


def test_a_new_creator_answer_replaces_an_earlier_edit():
    derived = ps.derive(_inputs())
    prev = {"humor_style": {**derived["humor_style"], "value": "dry", "status": "edited"}}
    newer = ps.derive(_inputs(persona_answers=dict(INTERVIEW, p_laugh=["wordplay"])))
    merged = ps.merge(prev, newer)
    assert merged["humor_style"]["status"] == "confirmed"
    assert merged["humor_style"]["value"] == "Clever wordplay"


# --- interview ---------------------------------------------------------------------------

def test_quick_start_first_and_only_what_is_missing():
    inputs = _inputs({}, {}, channel={"description": "", "niches": ["AI"]})
    qs = ps.next_questions(inputs, ps.derive(inputs), {"asked": []}, "c1")
    assert [q["id"] for q in qs] == ["interests", "tone", "recording"]
    inputs = _inputs({"interests": ["AI"]}, {})
    qs = ps.next_questions(inputs, ps.derive(inputs), {"asked": []}, "c1")
    assert [q["id"] for q in qs] == ["tone", "recording"]


def test_follow_ups_adapt_and_never_repeat_known_facts():
    inputs = _inputs(persona_answers={})
    fields = ps.derive(inputs)
    bank = ps.question_bank(inputs, fields, "c1", 0)
    ids = [q["id"] for q in bank]
    assert ids[0] == "p_laugh" and len(ps.next_questions(inputs, fields, {"asked": []}, "c1")) == 3
    laugh = bank[0]
    assert "serious" not in [o["id"] for o in laugh["options"]]  # they chose humour
    assert laugh["why"] == "you want your videos to be funny"
    gear = next(q for q in bank if q["id"] == "p_gear")
    assert not any("camera" in o["label"].lower() for o in gear["options"])
    explain = next(q for q in bank if q["id"] == "p_explain")
    assert any("AI" in o["label"] for o in explain["options"])
    # Answered facets disappear; the next round asks something else.
    inputs2 = _inputs(persona_answers=INTERVIEW)
    ids2 = [q["id"] for q in ps.question_bank(inputs2, ps.derive(inputs2), "c1", 3)]
    assert "p_laugh" not in ids2 and "p_difficulty" not in ids2 and "p_story" not in ids2


def test_known_software_is_not_offered_again():
    a = dict(TECH_FUN, interests=["DaVinci Resolve", "Blender"])
    inputs = _inputs(a, {})
    sw = next(q for q in ps.question_bank(inputs, ps.derive(inputs), "c1", 0)
              if q["id"] == "p_software")
    labels = [o["label"] for o in sw["options"]]
    assert "DaVinci Resolve" not in labels and "Blender" not in labels
    assert "DaVinci Resolve" in sw["known"]


def test_wording_varies_between_rounds():
    inputs = _inputs(persona_answers={})
    fields = ps.derive(inputs)
    prompts = {next(q for q in ps.question_bank(inputs, fields, "chan", r)
                    if q["id"] == "p_laugh")["prompt"] for r in range(12)}
    assert len(prompts) >= 2


# --- brief (contract #1) ----------------------------------------------------------------

def test_creative_brief_contract_and_size(monkeypatch):
    fields = ps.derive(_inputs())
    fields["identity"]["status"] = "approved"
    fields["dislikes"] = ps.record("dislikes", ["x" * 60] * 10, "confirmed")
    monkeypatch.setattr(pb, "latest_channel_playbook",
                        lambda cid: pb.channel_playbook(fields, []))
    brief = ps.creative_brief("c1", persona={"version": 7, "fields": fields})
    for key in ("identity", "positioning", "audience_segments", "personality", "humor_style",
                "storytelling", "formats", "production_capabilities", "interests", "dislikes",
                "boundaries", "preferred_duration", "language", "narration_style",
                "growth_objectives", "provenance", "version"):
        assert key in brief
    assert len(json.dumps(brief, ensure_ascii=False).encode()) <= ps.BRIEF_MAX_BYTES
    assert brief["identity"] == "Making technology unexpectedly entertaining"
    assert "identity" in ps.binding_fields(brief) and "personality" not in ps.binding_fields(brief)
    assert brief["provenance"]["personality"] == "inferred"
    assert brief["formats"] and set(brief["formats"][0]) == {"name", "mechanism", "example_shape"}
    # Long hint lists give way before the signature formats do.
    assert len(brief["formats"]) >= 2 and len(brief["dislikes"]) < 10
    assert brief["version"] == 7


def test_channel_profile_contract_entry_point_never_raises(monkeypatch):
    from app import channel_profile as cp

    def boom(_cid, persona=None):
        raise RuntimeError("db down")

    monkeypatch.setattr(ps, "creative_brief", boom)
    brief = cp.creative_brief("c1")
    assert brief["binding"] == [] and brief["formats"] == [] and "provenance" in brief


def test_rejected_fields_leave_the_brief(monkeypatch):
    fields = ps.derive(_inputs())
    fields["humor_style"]["status"] = "rejected"
    monkeypatch.setattr(pb, "latest_channel_playbook", lambda cid: {"signature_formats": []})
    brief = ps.creative_brief("c1", persona={"version": 1, "fields": fields})
    assert brief["humor_style"] is None and "humor_style" not in brief["provenance"]


# --- playbook --------------------------------------------------------------------------

def test_channel_playbook_fits_persona_and_cites_principles():
    fields = ps.derive(_inputs())
    principles = [{"principle": "Let things go wrong on purpose: the mishap is part of the payoff",
                   "creator": "Fixture: Circuit Comedy Lab", "origin": "fixture",
                   "evidence": [{"url": "https://www.youtube.com/watch?v=fx000"}]}]
    book = pb.channel_playbook(fields, principles, 3)
    names = [f["name"] for f in book["signature_formats"]]
    assert "The Wrong Tool for the Job" in names
    wrong = next(f for f in book["signature_formats"] if f["name"] == "The Wrong Tool for the Job")
    assert wrong["learned_from"][0]["creator"] == "Fixture: Circuit Comedy Lab"
    assert "AI" in wrong["mechanism"] or "Video editing" in wrong["mechanism"]
    # Screen + voice only: nothing that needs hands or a camera alone.
    for f in book["signature_formats"]:
        assert set(next(m for m in pb.MECHANISMS if m["id"] == f["id"])["needs"]) & {"screen", "voice"}
    assert any("paraphrased" in p["basis"] for p in book["presentation"])
    assert book["exploratory"] is False


def test_channel_playbook_without_persona_is_exploratory():
    book = pb.channel_playbook({}, [])
    assert book["exploratory"] is True and book["signature_formats"]


# --- competitor intelligence -------------------------------------------------------------

def test_queries_cover_adjacent_lenses_and_lead_with_entertainment_for_humour():
    qs = ci.discovery_queries(["AI", "Video editing"], ["humorous"])
    assert qs[0]["lens"] == "entertainment"
    assert {q["lens"] for q in qs} >= {"entertainment", "tech", "education", "gaming"}


def test_fixture_discovery_respects_the_unit_cap_and_excludes_own_channel():
    fx = ci.load_fixtures()
    budget = ci.Budget()
    out = ci.fetch_references(ci.discovery_queries(["AI"]), ci.fixture_http(fx), budget,
                              exclude={"UCfixtureExplainDesk0002"})
    ids = [c["external_id"] for c in out["creators"]]
    assert "UCfixtureExplainDesk0002" not in ids and len(ids) == 2
    assert budget.spent <= ci.RUN_UNIT_CAP and budget.calls == 1 + 1 + 2 * len(ids)
    assert all(c["videos"] for c in out["creators"])


def test_budget_stops_before_overspending():
    budget = ci.Budget(cap=50)
    out = ci.fetch_references(ci.discovery_queries(["AI"]), ci.fixture_http(ci.load_fixtures()),
                              budget)
    assert out["creators"] == [] and budget.spent == 0
    assert out["steps"][0]["status"] == "skipped"


def test_refused_youtube_step_is_recorded_not_raised():
    from app.channel_context import YouTubeError

    def http(endpoint, params):
        raise YouTubeError("quota_exhausted", "quota used up")

    out = ci.fetch_references(ci.discovery_queries(["AI"]), http, ci.Budget())
    assert out["creators"] == [] and out["steps"][0]["status"] == "quota_exhausted"


def _fixture_creator(cid="UCfixtureCircuitLab0001"):
    fx = ci.load_fixtures()
    out = ci.fetch_references([{"q": "x", "lens": "tech", "subject": "AI"}], ci.fixture_http(fx),
                              ci.Budget())
    return next(c for c in out["creators"] if c["external_id"] == cid)


def test_editorial_profile_claims_are_tied_to_videos_and_honest():
    prof = ci.editorial_profile(_fixture_creator(), now=NOW, persona_terms={"ai"})
    claims = prof["claims"]
    for section in ("topic_selection", "premise_patterns", "humor", "formats", "title_patterns",
                    "hooks", "thumbnail_composition", "production_complexity"):
        assert claims[section], section
        for c in claims[section]:
            assert c["evidence"] and all(e["url"].startswith("https://www.youtube.com/watch?v=")
                                         for e in c["evidence"])
    assert claims["humor"][0]["signal"] is True
    assert claims["thumbnail_composition"][0]["analysed"] is False
    perf = prof["performance_context"]
    assert perf["below_median"] and perf["above_median"] and "ordinary" in perf
    assert "not why" in perf["note"]
    text = json.dumps(prof).lower()
    for banned in ("ctr\"", "retention rate", "revenue:", "audience overlap:"):
        assert banned not in text
    assert any("causation" in c or "not why" in c for c in prof["caveats"])
    assert prof["principles"] and all(p["evidence"] for p in prof["principles"])


def test_principles_paraphrase_never_copy_titles():
    creator = _fixture_creator()
    prof = ci.editorial_profile(creator, now=NOW)
    titles = {v["title"].lower() for v in creator["videos"]}
    for p in prof["principles"]:
        assert p["principle"].lower() not in titles
        assert not any(t in p["principle"].lower() for t in titles)


def test_empty_channel_profile_is_exploratory():
    prof = ci.editorial_profile({"videos": []}, now=NOW)
    assert prof["exploratory"] is True and "unavailable" in prof


@pytest.mark.parametrize("mode", ["bogus"])
def test_discover_rejects_unknown_mode(mode):
    from fastapi import HTTPException

    with pytest.raises(HTTPException):
        ci.discover({"id": "u"}, "c", mode)


def test_signature_formats_are_inferred_then_offered_for_confirmation():
    inputs = _inputs()
    fields = ps.derive(inputs)
    sig = fields["signature_formats"]
    assert sig["status"] == "inferred" and sig["source"] == "playbook" and sig["value"]
    q = next(q for q in ps.question_bank(inputs, fields, "c1", 0) if q["id"] == "p_signature")
    assert [o["label"] for o in q["options"]][: len(sig["value"])] == sig["value"]
    picked = ps.derive(_inputs(persona_answers=dict(INTERVIEW, p_signature=["Myth Court"])))
    assert picked["signature_formats"]["status"] == "confirmed"
