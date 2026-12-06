"""Creative Invention Lab (api/app/creative_lab.py): deterministic layers and
the orchestration, with a scripted model. No network, no database."""
import json
import re
import pathlib
import sys
import time
import types

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "api"))
sys.path.insert(0, str(ROOT / "shared"))

import pytest  # noqa: E402

from app import creative_lab as lab  # noqa: E402
from app import intelligence  # noqa: E402

EVIDENCE = [
    {"id": "e1", "authority": "social", "provider": "socialcrawl",
     "title": "why does my video export take forever on a laptop",
     "summary": "Reddit post in r/editors about slow exports and render times",
     "url": "https://www.reddit.com/r/editors/comments/1/why_does_my_video_export_take_forever",
     "published_at": "2026-11-30T00:00:00+00:00"},
    {"id": "e2", "authority": "video", "provider": "youtube",
     "title": "Editing my first vlog: the audio was a disaster",
     "summary": "A beginner editor struggles with echo and loud music in a vlog edit",
     "url": "https://www.youtube.com/watch?v=abc", "published_at": "2026-11-20T00:00:00+00:00"},
    {"id": "e3", "authority": "news", "provider": "exa",
     "title": "How a video editor timeline works",
     "summary": "The timeline, clips, cuts and tracks explained for people who edit video",
     "url": "https://example.com/timeline", "published_at": "2026-10-13T00:00:00+00:00"},
]
RECORDS = [{"provider": e["provider"], "method": "fixture", "source_url": e["url"],
            "title": e["title"], "summary": e["summary"], "published_at": e["published_at"],
            "fingerprint": e["url"]} for e in EVIDENCE]
TOPIC = {"id": "t1", "name": "Video editing", "keywords": []}

PREMISES = [
    ("role_reversal", "My laptop fan directs the edit: every time it gets loud, I have to cut to a new clip",
     "export and render take forever on a laptop", ["e1"]),
    ("absurd_constraint", "I edit a whole vlog using only the keyboard shortcuts my cat steps on",
     "beginners find the editing timeline confusing", ["e3"]),
    ("before_after", "Rescuing the echo-filled first vlog audio of a beginner into something you can actually listen to",
     "first vlog audio is full of echo and loud music", ["e2"]),
    ("funny_misunderstanding", "I ask an editing timeline to 'make it pop' and follow every literal suggestion",
     "the editing timeline confuses people", ["e3"]),
    ("simple_invention", "A cardboard export-progress dial that tells my family when the laptop render is done",
     "export and render waits on a laptop", ["e1"]),
    ("everyday_frustration", "That moment when the export bar sits at 99 percent, and what is actually happening on the laptop",
     "slow video export on a laptop", ["e1"]),
    ("hidden_discovery", "The tiny timeline button that turns messy vlog audio clean, hiding in plain sight",
     "vlog audio problems", ["e2"]),
    ("tech_misbehaves", "My editing timeline keeps snapping clips to the wrong place, so we chase the reason",
     "timeline snapping confuses editors", ["e3"]),
    ("playful_challenge", "Can my friend who never edited fix my vlog audio before the kettle boils?",
     "vlog audio echo", ["e2"]),
    ("surprising_explanation", "Why your laptop export slows down, explained with a kitchen sink and a straw",
     "export takes forever on a laptop", ["e1"]),
    ("unexpected_ending", "I set out to speed up my laptop export and end up with a better timeline habit instead",
     "slow export on a laptop", ["e1", "e3"]),
    ("role_reversal", "My laptop fan directs the edit: every time it gets loud, I must cut to a new clip again",
     "export and render take forever on a laptop", ["e1"]),
]


SEEDS = [{"id": "s1", "evidence_ids": ["e1"], "who": "laptop editors",
          "moment": "waiting forever for a laptop export"},
         {"id": "s2", "evidence_ids": ["e2"], "who": "first-time vloggers",
          "moment": "hearing the echo in a first vlog"},
         {"id": "s3", "evidence_ids": ["e3"], "who": "beginners",
          "moment": "getting lost in the editing timeline"},
         {"id": "s4", "evidence_ids": ["e1", "e3"], "who": "hobby editors",
          "moment": "a slow export after a messy timeline"}]
_SEED_OF = {("e1",): "s1", ("e2",): "s2", ("e3",): "s3", ("e1", "e3"): "s4"}


def room_reply(items=PREMISES):
    out = []
    for m, p, prob, ev in items:
        words = p.split()
        key = " ".join(words[1:6])
        out.append({
            "seed": _SEED_OF[tuple(ev)], "mechanism": m, "premise": p,
            "funny_moment": f"the moment {key} goes wrong in front of the camera",
            "twist": f"{key} might turn out better than the careful version",
            "payoff": f"the finished result of {key}, shown next to the start",
            "film": f"desk camera and screen recording while {key}",
            "effort": "easy"})
    return {"seeds": SEEDS, "premises": out}


def pool_of(reply, problems=()):
    seeds = lab.normalize_seeds(reply.get("seeds"), EVIDENCE)
    return lab.normalize_premises(reply["premises"], EVIDENCE, list(problems), seeds)


def ids_in(prompt):
    return [int(x) for x in re.search(r"ids \[([^\]]*)\]", prompt).group(1).split(",")]


def rows_in(prompt):
    line = next(x for x in prompt.splitlines() if x.startswith("[{"))
    return {row["id"]: row for row in json.loads(line)}


def develop_reply(ids, prompt=None):
    rows = rows_in(prompt) if prompt else {}
    out = []
    for n in ids:
        premise = (rows.get(n) or {}).get("premise") or (
            "Every time my laptop fan gets loud, I must cut to a new clip in my vlog edit")
        words = premise.rstrip(".").split()
        short = " ".join(words[:7])
        out.append({
            "id": n,
            "title": short[:55],
            "premise_sentence": premise,
            "hook": f"Here is my plan: {premise[:120].lower()}",
            "target_audience": "people who edit videos on a laptop, including total beginners",
            "reason_to_watch": f"a silly rule that turns {short.lower()} into a show",
            "original_contribution": f"turns {short.lower()} into the editor, live on screen",
            "humor_mechanism": f"the gag lands when {short.lower()} goes sideways on camera",
            "twist": f"{short} might pace the vlog better than my careful edit",
            "visual_direction": "split screen: timeline recording and a phone camera close-up",
            "viewer_payoff": f"the finished result of {short.lower()} side by side with the original",
            "effort": "easy", "effort_why": "one afternoon at the desk with a laptop and phone",
            "required_resources": ["laptop", "phone camera", "an old vlog project"],
            "packaging": [
                {"title": f"{short[:40]} (the rule)", "thumbnail": {
                    "composition": "laptop centre, creator to the side", "focal_point": "the laptop",
                    "contrast": "calm editor vs chaos", "text": "WHO EDITS?",
                    "curiosity": "how can this edit anything"}},
                {"title": f"What happens when {short[:36].lower()}", "thumbnail": {
                    "composition": "timeline full of cuts", "focal_point": "the cut marks",
                    "contrast": "chaos vs a clean timeline", "text": "",
                    "curiosity": "what does the result look like"}},
                {"title": f"{short[:40]}, side by side", "thumbnail": {
                    "composition": "before and after halves", "focal_point": "the after frame",
                    "contrast": "human vs machine", "text": "BEFORE / AFTER",
                    "curiosity": "is it better than mine"}},
            ],
            "checks": {k: {"ok": True, "why": "yes, plainly"} for k in lab.CHECK_KEYS},
        })
    return {"candidates": out}


def scripted_call(replies, log):
    def call(user, page, kind, system, prompt, schema, model=None, durable=False):
        log.append((kind, prompt))
        reply = replies[kind]
        value = reply(prompt) if callable(reply) else reply
        if value is None:
            return None, True
        return json.loads(json.dumps(value)), False
    return call


def session(call, **kw):
    return lab.LabSession({"id": "u"}, TOPIC, EVIDENCE, call=call,
                          deadline_epoch=time.time() + 600, **kw)


def passthrough_gate(developed):
    return list(developed), [], []


# --- deterministic layers ------------------------------------------------------

def test_jargon_terms_flags_versions_code_and_acronyms_but_not_plain_words():
    assert "19.1" in lab.jargon_terms("DaVinci Resolve 19.1 tricks")
    assert "API" in lab.jargon_terms("calling the API")
    assert lab.jargon_terms("My cat edits my AI vlog on a laptop") == []


def test_premise_findings_hard_rejects_news_and_invented_outcomes():
    news = {"premise": "Node.js 26.14.0 brings a new fs.mkstemp you should try today",
            "evidence_ids": ["e1"], "funny_moment": "x x x x", "payoff": "a thing you see"}
    codes = {f["code"] for f in lab.premise_findings(news) if f["hard"]}
    assert "NEWS_AS_PREMISE" in codes
    invented = {"premise": "I cut my export time in half with one setting nobody uses",
                "evidence_ids": ["e1"], "funny_moment": "the bar jumps", "payoff": "x"}
    assert "INVENTED_OUTCOME" in {f["code"] for f in lab.premise_findings(invented)}


def test_screen_pool_dedupes_at_the_premise_level_not_the_title():
    pool = pool_of(room_reply())
    kept, rejected = lab.screen_pool(pool, [], "Video editing")
    dup = [r for r in rejected if "near_duplicate_premise" in r["gates"]]
    assert len(dup) == 1 and "fan" in dup[0]["title"]
    assert len(kept) == len(PREMISES) - 1


def test_research_again_excludes_an_earlier_concept_by_premise():
    prior = [{"title": "Something else entirely", "concept": {
        "premise": "My laptop fan directs the edit: every time it gets loud, I cut to a new clip",
        "demonstration": "screen recording of the timeline plus a phone camera on my desk and laptop, "
                         "the fan roars mid-sentence and I have to cut away on camera",
        "audience_problem": "export and render take forever on a laptop",
        "mechanism": "role_reversal"}}]
    pool = pool_of({**room_reply(), "premises": room_reply()["premises"][:1]})
    kept, rejected = lab.screen_pool(pool, prior, "Video editing")
    assert not kept and rejected[0]["gates"] == ["already_covered"]
    assert lab.prior_mechanisms(prior) == ["role_reversal"]
    # The mechanism already used is listed last and marked in the next prompt.
    brief = lab.mechanism_brief(["role_reversal"])
    assert brief.splitlines()[-1].strip().startswith("role_reversal")
    assert "already used" in brief.splitlines()[-1]


def test_packaging_findings_keeps_only_honest_complete_distinct_options():
    thumb = {"composition": "a", "focal_point": "b", "contrast": "c",
             "text": "far too many words here", "curiosity": "d"}
    kept, codes, notes = lab.packaging_findings([
        {"title": "You won't believe this export trick", "thumbnail": thumb},
        {"title": "I cut my export time in half", "thumbnail": thumb},
        {"title": "My laptop fan edits my vlog", "thumbnail": thumb},
    ], "laptop fan vlog edit")
    assert [k["title"] for k in kept] == ["My laptop fan edits my vlog"]
    assert kept[0]["thumbnail"]["text"] is None  # over four words: left off
    assert "PACKAGING_INCOMPLETE" in codes
    assert any("sensational" in n for n in notes) and any("nobody filmed" in n for n in notes)


def test_to_candidate_fills_contract_four_and_legacy_concept_fields():
    pool = pool_of(room_reply())
    cand = lab.to_candidate(develop_reply([1])["candidates"][0], pool[0], [])
    concept = cand["concept"]
    for key in lab.ARTIFACT_KEYS:
        assert key in concept, key
    assert concept["mechanism"] == "role_reversal"
    assert len(concept["packaging"]) == 3
    assert concept["readiness"] == "concept_ready" and concept["exploratory"] is False
    assert concept["production_effort"] == {"level": "easy",
                                            "why": "one afternoon at the desk with a laptop and phone"}
    assert set(concept["quality_checks"]) == set(lab.CHECK_KEYS)
    # Legacy fields the gates and the script stage read.
    assert concept["premise"] and concept["demonstration"] and concept["visible_result"]
    assert concept["archetype"] == "ACCESSIBLE_DEMONSTRATION"
    assert cand["sources"] == [EVIDENCE[0]["url"]]
    assert not lab.lab_defects(cand)
    assert "recently" not in cand["why_now"].lower()


# --- orchestration --------------------------------------------------------------

def test_invent_runs_three_compact_calls_and_delivers_five_distinct_mechanisms():
    log = []

    def critic(prompt):
        return {"reviews": [{"id": i, "verdict": "strong" if i % 2 else "fixable",
                             "flaw": "none", "stranger_pitch": "a fan edits a vlog",
                             "note": "make the payoff visible"} for i in range(1, 13)]}

    def develop(prompt):
        ids = ids_in(prompt)
        return develop_reply(ids, prompt)

    s = session(scripted_call({"creative_lab_room": room_reply(),
                               "creative_lab_critic": critic,
                               "creative_lab_develop": develop}, log))
    out = lab.invent(s, passthrough_gate)
    assert [k for k, _p in log] == ["creative_lab_room", "creative_lab_critic",
                                    "creative_lab_develop"]
    assert len(out["candidates"]) == 5 and not out["exploratory"]
    mechanisms = [c["concept"]["mechanism"] for c in out["candidates"]]
    assert len(set(mechanisms)) == 5
    assert out["stats"]["pool"] == 12 and out["stats"]["pool_kept"] == 11
    # The critic's "strong" premises are developed first.
    assert all(c["concept"]["critic_notes"][0].startswith("critic: strong")
               for c in out["candidates"][:5])


def test_invent_falls_back_when_the_first_call_fails():
    s = session(scripted_call({"creative_lab_room": None}, []))
    out = lab.invent(s, passthrough_gate)
    assert out["fallback"] is True and out["candidates"] == []


def test_invent_labels_soft_gated_concepts_exploratory_and_never_qualified():
    log = []

    def gate(developed):
        return [], [{"title": c["title"], "gates": ["x"]} for c in developed], [
            {**c, "rescued": True, "creative_defects": [], "qualification": {
                "gates": [], "deferred_reasons": ["rescued_defect:WEAK_BREAKOUT"]}}
            for c in developed]

    s = session(scripted_call({
        "creative_lab_room": room_reply(),
        "creative_lab_critic": {"reviews": []},
        "creative_lab_develop": lambda p: develop_reply([1, 2, 3, 4, 5])}, log))
    out = lab.invent(s, gate)
    assert out["candidates"] == []
    assert out["exploratory"] and all(c["exploratory"] for c in out["exploratory"])
    assert all(c["concept"]["critic_notes"][0].startswith("EXPLORATORY")
               for c in out["exploratory"])
    # Bounded recovery ran (next premises), never a fabricated pass.
    assert out["stats"]["recovery"]
    assert sum(1 for k, _ in log if k == "creative_lab_develop") <= 4


def test_invent_respects_the_deadline():
    log = []
    s = lab.LabSession({"id": "u"}, TOPIC, EVIDENCE, deadline_epoch=time.time() + 60,
                       call=scripted_call({"creative_lab_room": room_reply()}, log))
    out = lab.invent(s, passthrough_gate)
    # 60 s cannot cover a critic + development: the lab stops after the room.
    assert [k for k, _p in log] == ["creative_lab_room"]
    assert out["candidates"] == [] and out["fallback"] is False


def test_contracts_are_consumed_when_present(monkeypatch):
    brief = {"identity": "Making technology unexpectedly entertaining",
             "humor_style": "playful", "personality": ["curious", "humorous"],
             "provenance": {"identity": "approved", "humor_style": "inferred"}}
    monkeypatch.setitem(sys.modules, "app.channel_profile", types.SimpleNamespace(
        creative_brief=lambda cid: brief))
    import app
    monkeypatch.setattr(app, "channel_profile", sys.modules["app.channel_profile"], raising=False)
    memory = types.SimpleNamespace(retrieve=lambda cid, purpose, topic=None, limit=8: [
        {"kind": "liked_pattern", "text": "absurd constraints with household props", "weight": 1,
         "source": "feedback"},
        {"kind": "rejected_pattern", "text": "news recaps", "weight": 1, "source": "feedback"}])
    monkeypatch.setitem(sys.modules, "app.creative_memory", memory)
    monkeypatch.setattr(app, "creative_memory", memory, raising=False)
    cache = {"audience_problems": [{"id": "p1", "problem": "exports take forever on laptops",
                                    "who": "hobby editors", "evidence_ids": ["e1"],
                                    "quote": "why does my export take forever", "kind": "slow_task",
                                    "signals": {"mentions": 4}}]}
    s = lab.LabSession({"id": "u"}, TOPIC, EVIDENCE, channel_id="c1", cache=cache,
                       call=scripted_call({}, []))
    prompt = s.room_prompt()
    assert "Channel identity: Making technology" in prompt
    assert "Humour style (hint): playful" in prompt
    assert "absurd constraints with household props" in prompt and "news recaps" in prompt
    assert "p1 [slow_task] exports take forever" in prompt and "evidence: e1" in prompt
    # A premise citing only the problem id is grounded on its evidence.
    p = lab.normalize_premises([{**room_reply()["premises"][0], "seed": "p1"}],
                               EVIDENCE, s.problems)[0]
    assert p["evidence_ids"] == ["e1"] and p["problem_id"] == "p1"


def test_contracts_absent_degrade_to_creator_context():
    s = lab.LabSession({"id": "u"}, TOPIC, EVIDENCE, channel_id="c1",
                       creator={"niche": "tech made fun", "audience": "curious people"},
                       call=scripted_call({}, []))
    assert s.problems == [] and s.persona_meta["source"] == "creator_context"
    assert "Channel niche: tech made fun" in s.room_prompt()
    assert "WHAT REAL PEOPLE POST, WATCH AND ASK" in s.room_prompt()


def test_artifact_of_reports_real_readiness():
    concept = {"lab_version": lab.LAB_VERSION, "premise_sentence": "x", "mechanism": "role_reversal"}
    assert lab.artifact_of({"concept": concept})["readiness"] == "concept_ready"
    ready = lab.artifact_of({"concept": concept, "script": {"narrative": [{"beat": "hook"}]}})
    assert ready["readiness"] == "script_ready" and ready["mechanism_name"] == "Role reversal"
    assert lab.artifact_of({"concept": {"premise": "older idea"}}) is None


# --- run integration ------------------------------------------------------------

def test_ideate_lab_passes_well_formed_concepts_through_the_real_gate_stack():
    log = []

    def develop(prompt):
        return develop_reply(ids_in(prompt), prompt)

    out = intelligence.ideate_lab(
        {"id": "u"}, TOPIC, RECORDS, creator={"niche": "tech"}, prior=[],
        record_rules=False, deadline_epoch=time.time() + 600,
        call=scripted_call({"creative_lab_room": room_reply(),
                            "creative_lab_critic": {"reviews": []},
                            "creative_lab_develop": develop}, log))
    assert out["fallback"] is False and out["lab"]["lab"] == lab.LAB_VERSION
    passed = [c for c in out["candidates"] if not c.get("exploratory")]
    assert passed, out["rejected"]
    for c in out["candidates"]:
        assert c["concept"]["lab_version"] == lab.LAB_VERSION
        assert c.get("qualification") is not None  # assessed by the real stack


def test_rank_qualified_keeps_lab_order_and_puts_exploratory_last():
    a = {"title": "a", "concept": {"lab_version": "x"}}
    b = {"title": "b", "concept": {"lab_version": "x"}, "exploratory": True}
    c = {"title": "c", "concept": {"lab_version": "x"}}
    assert [x["title"] for x in intelligence._rank_qualified([a, b, c], [], [], "t", lead=False)] \
        == ["a", "c", "b"]


def test_lab_deadline_keeps_a_script_reserve_and_a_stage_ceiling():
    now = 1000.0
    assert intelligence.lab_deadline(now + 540, now - 60) == pytest.approx(now + 360)
    assert intelligence.lab_deadline(now + 300, now - 60) == pytest.approx(now + 120)
    assert intelligence.creative_lab_enabled("quick") is False
    assert intelligence.creative_lab_enabled("daily") is True
