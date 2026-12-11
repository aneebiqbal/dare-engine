"""Script reliability, claim-level review and production integrity (Agent F).

Root causes from the 15 failed scripts of 2026-12-02/03 (managed database):
11 deadline exhaustion, 3 "the script has no hook" although the concept had
one, 1 model failure. Claim review is measured on 129 real labelled claims
(fixtures/claim_eval/real_labelled_v1.json)."""
import contextlib
import importlib.util
import json
import pathlib
import re
import sys
import time
import uuid

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "api"))
sys.path.insert(0, str(ROOT / "shared"))
sys.path.insert(0, str(ROOT / "scripts"))

from fastapi import HTTPException  # noqa: E402

from app import claims, ideas, intelligence, production, scripts  # noqa: E402


# ----------------------------------------------------------------- helpers

def _outline(hook="", beats=6):
    out = {
        "why_now": "Resolve 21.2.1 shipped this week.",
        "audience": "solo editors", "angle": "time one change",
        "beats": [{"beat": f"Beat {i}", "point": "One point.", "visual": "Timeline on screen",
                   "duration_seconds": 40, "fact_ids": ["f1"] if i == 1 else []}
                  for i in range(beats)],
        "payoff": "You know which setting to change.", "estimated_minutes": 6,
        "used_fact_ids": ["f1"],
    }
    if hook:
        out["hook"] = hook
    return out


def _fake_ai(outline, calls, prompts=None, fail_part_after=None):
    def run_ai(user, page, kind, system, prompt, schema, model=None, durable=False):
        calls.append(kind)
        if prompts is not None:
            prompts.append((kind, prompt))
        if kind == "video_script":
            return outline, False
        if kind == "video_script_part":
            if fail_part_after is not None and calls.count("video_script_part") > fail_part_after:
                raise intelligence.RunBudgetSpent("deadline")
            asked = re.search(r"WRITE NOW beats ([0-9, ]+)\.", prompt).group(1)
            count = int(re.search(r"exactly (\d+) sentences", prompt).group(1))
            sentence = " ".join(["word"] * 11) + "."
            return {"beats": [{"beat": f"Beat {int(n) - 1}", "sentences": [sentence] * count}
                              for n in asked.split(",")]}, False
        if kind == "production_package_fill":
            return {"thumbnail_concept": "A timeline with one node lit up",
                    "alternative_titles": ["One setting, two minutes", "The node that matters"],
                    "publishing_description": "We change one setting and time the export "
                                              "before and after on the same project.",
                    "production_effort": "low"}, False
        raise AssertionError(kind)
    return run_ai


TOPIC = {"name": "DaVinci Resolve", "language": "en"}
CANDIDATE = {"title": "One Resolve setting timed on a real export", "angle": "time it",
             "audience": "solo editors", "hook": "One setting decides your export time.",
             "promise": "know which setting to change", "platform": "youtube_long",
             "concept": {"premise": "Time one export setting on the same project",
                         "demonstration": "Export the same timeline twice",
                         "experiment_status": "PROPOSED_EXPERIMENT"}}
RECORDS = [{"provider": "rss", "source_url": "https://www.blackmagicdesign.com/support/notes",
            "title": "DaVinci Resolve 21.2.1 release notes",
            "summary": "DaVinci Resolve 21.2.1 adds faster proxy generation on Apple silicon.",
            "published_at": "2026-12-02T00:00:00+00:00"}]
PLAN = {"facts": [{"text": "DaVinci Resolve 21.2.1 adds faster proxy generation on Apple silicon.",
                   "source_ids": ["e1"], "certainty": "CONFIRMED", "status": "SUPPORTED"}]}


# ------------------------------------------------- missing hook: repaired

def test_outline_without_hook_uses_the_concept_hook_instead_of_failing(monkeypatch):
    calls = []
    monkeypatch.setattr(scripts, "run_ai", _fake_ai(_outline(hook=""), calls))
    script, error = scripts.generate_full_script(
        {"id": "u"}, TOPIC, CANDIDATE, RECORDS, None, PLAN, defer_package=True)
    assert error is None, error
    assert script["hook"] == CANDIDATE["hook"]
    assert "hook:concept_hook" in script["repaired_sections"]


def test_no_hook_anywhere_is_repaired_from_the_first_spoken_sentence(monkeypatch):
    calls = []
    monkeypatch.setattr(scripts, "run_ai", _fake_ai(_outline(hook=""), calls))
    script, error = scripts.generate_full_script(
        {"id": "u"}, TOPIC, {**CANDIDATE, "hook": ""}, RECORDS, None, PLAN,
        defer_package=True)
    assert error is None and script["hook"].startswith("word word")
    assert "hook:first_sentence" in script["repaired_sections"]


# ------------------------------------- targeted repair, fewer model calls

def test_a_complete_script_makes_no_top_up_call(monkeypatch):
    calls = []
    monkeypatch.setattr(scripts, "run_ai", _fake_ai(_outline("Hook here."), calls))
    script, error = scripts.generate_full_script(
        {"id": "u"}, TOPIC, CANDIDATE, RECORDS, None, PLAN, defer_package=True)
    assert error is None
    # 6 beats x 3 lines x 11 words clears the word floor, so there is no top-up.
    assert calls == ["video_script", "video_script_part", "video_script_part"]
    assert script["model_calls"] == 3


def test_interrupted_script_keeps_its_parts_and_resume_writes_only_what_is_missing(monkeypatch):
    calls = []
    progress = {}
    monkeypatch.setattr(scripts, "run_ai",
                        _fake_ai(_outline("Hook here."), calls, fail_part_after=1))
    with pytest.raises(intelligence.RunBudgetSpent):
        scripts.generate_full_script({"id": "u"}, TOPIC, CANDIDATE, RECORDS, None, PLAN,
                                     defer_package=True, progress=progress)
    assert progress["outline"]["beats"]
    narrated = [b for b in progress["beats"] if b.get("narration")]
    assert len(narrated) == 3, "the first part landed before the deadline"
    calls2 = []
    monkeypatch.setattr(scripts, "run_ai", _fake_ai(_outline("Other."), calls2))
    script, error = scripts.generate_full_script(
        {"id": "u"}, TOPIC, CANDIDATE, RECORDS, None, PLAN, defer_package=True,
        resume={"outline": progress["outline"], "beats": progress["beats"]})
    assert error is None
    assert calls2 == ["video_script_part"], "no new outline, one part for 3 missing beats"
    assert script["hook"] == "Hook here." and "resumed" in script["repaired_sections"]


def test_progress_sink_receives_parts_without_a_signature_change(monkeypatch):
    calls, sink = [], {}
    monkeypatch.setattr(scripts, "run_ai",
                        _fake_ai(_outline("Hook here."), calls, fail_part_after=0))
    token = scripts.set_progress_sink(sink)
    try:
        with pytest.raises(intelligence.RunBudgetSpent):
            scripts.generate_full_script({"id": "u"}, TOPIC, CANDIDATE, RECORDS, None, PLAN)
    finally:
        scripts.reset_progress_sink(token)
    assert sink["outline"]["beats"]


def _estimate_tokens(text: str) -> int:
    # ~4 characters per token for English prose; a relative measure.
    return len(re.findall(r"\w+|[^\w\s]", text))


def test_compact_packets_are_smaller_and_parts_get_only_their_facts(monkeypatch):
    creator = {"expertise": ["editing"], "interests": [], "audience": "solo editors",
               "language": "en", "production_resources": {}, "avoid_topics": []}
    plan = {"facts": PLAN["facts"] * 6}
    old = scripts.build_prompt(TOPIC, CANDIDATE, RECORDS, creator, plan)
    new = scripts.compact_prompt(TOPIC, CANDIDATE, creator, plan)
    assert _estimate_tokens(new) < _estimate_tokens(old) * 0.8
    for fact in plan["facts"]:
        assert fact["text"][:40] in new, "every validated fact is still offered"
    outline = _outline("Hook.")
    beats = [dict(b) for b in outline["beats"]]
    facts = [{"id": f"f{i + 1}", "text": f["text"]} for i, f in enumerate(plan["facts"])]
    monkeypatch.setenv("SCRIPT_COMPACT_PROMPT", "1")
    _s, first = scripts.narration_request(TOPIC, CANDIDATE, outline, beats, [0, 1, 2], 10,
                                          facts, None)
    _s, second = scripts.narration_request(TOPIC, CANDIDATE, outline, beats, [3, 4, 5], 10,
                                           facts, None)
    assert "f1: " in first and "f2: " not in first
    assert "No validated facts for these beats" in second


# ------------------------------------------- budget reserved at the start

def test_a_script_starts_only_with_its_reserve_left(monkeypatch):
    monkeypatch.setattr(intelligence, "_effective", lambda d: d)
    now = time.time()
    assert intelligence.script_can_start(now + 400, {})[0]
    assert not intelligence.script_can_start(now + 10, {})[0], "10 s left: never started"
    slow = {"stage_seconds": {"script:0": 300}}
    assert intelligence.script_reserve_seconds(slow) == pytest.approx(330)
    assert not intelligence.script_can_start(now + 250, slow)[0]


class _Cur:
    def __init__(self):
        self.sql = []
        self._row = ("x",)

    def execute(self, sql, params=()):
        self.sql.append((" ".join(sql.split()), params))

    def fetchone(self):
        return self._row

    @property
    def rowcount(self):
        return 1


@contextlib.contextmanager
def _session(cur):
    class Conn:
        def cursor(self):
            return contextlib.nullcontext(cur)
    yield Conn()


def test_continuation_writes_each_script_under_its_own_deadline(monkeypatch):
    cur = _Cur()
    monkeypatch.setattr(intelligence.db, "session", lambda *a, **k: _session(cur))
    monkeypatch.setattr(ideas.db, "read", lambda *a, **k: [])
    deadlines, seen = [], []

    def fake_write(user, topic, candidate, records, creator, plan, instructions,
                   progress=None, resume=None, on_progress=None):
        from app.ai import current_research_deadline
        deadlines.append(current_research_deadline() - time.time())
        seen.append((candidate["title"], resume))
        assert set(ideas.continuing_ids()) == {"i1", "i2"}, "protected from fail_pending"
        # The real writer hands each finished stage to the callback; exercise it
        # so a broken wiring (a missing helper, a bad import) fails here.
        if on_progress:
            on_progress({"outline": {"beats": [1, 2, 3, 4]}, "beats": []})
        if candidate["title"] == "B":
            return {"error": "the model returned no valid script outline"}
        return {"script": {"hook": "h"}, "claims": [], "error": None, "words": 600}

    monkeypatch.setattr(intelligence, "write_script", fake_write)
    attached = []
    monkeypatch.setattr(ideas, "attach_script", lambda cur, i, s, c, cr=None: attached.append(i) or True)
    partial = {"outline": {"beats": [1, 2, 3, 4]}, "beats": []}
    ids = intelligence.continue_scripts(
        {"id": "u"}, TOPIC, [
            {"idea_id": "i1", "candidate": {"title": "A"}, "plan": None, "partial": partial},
            {"idea_id": "i2", "candidate": {"title": "B"}, "plan": None, "partial": None},
        ], RECORDS, background=False, deadline_seconds=300)
    assert ids == ["i1", "i2"] and attached == ["i1"]
    assert all(290 < d <= 300 for d in deadlines), "each script gets its own full deadline"
    assert seen[0][1] is partial, "the interrupted script resumes from its parts"
    failed = [p for s, p in cur.sql if "script_state = %s" in s and p[0] == "failed"]
    assert failed and "no valid script outline" in failed[0][1]
    assert ideas.continuing_ids() == []


def test_fail_pending_scripts_spares_continuing_ideas(monkeypatch):
    cur = _Cur()
    monkeypatch.setattr(ideas.db, "session", lambda *a, **k: _session(cur))
    ideas.mark_continuing(["i9"])
    try:
        ideas.fail_pending_scripts("run", "budget")
    finally:
        ideas.mark_continuing(["i9"], on=False)
    sql, params = cur.sql[-1]
    assert "NOT (id::text = ANY(%s))" in sql and params[2] == ["i9"]


# ------------------------------------------------------- claim review

@pytest.mark.parametrize("sentence,kind", [
    ("Is video editing still worth pursuing as a career in 2026?", "question"),
    ("The AI-graded version shows improved contrast and saturation.", "invented_outcome"),
    ("You walk away with a two-column mapping of every complaint.", "creative_direction"),
    ("I'll take a raw GTA 6 clip and run it through three AI editing tools.",
     "proposed_experiment"),
    ("The Channel Booleans node is a game-changer for beginners and pros alike.", "opinion"),
    ("I interviewed three colorists and all of them agreed.", "fabricated_interview"),
    ("The old workflow took me 15 minutes to complete.", "invented_outcome"),
    ("A paid editing software like Adobe Premiere Pro might cost around $20 per month.",
     "factual"),
    ("The AI title performed better in this specific test, but your mileage may vary.",
     "invented_outcome"),
    # Free-prose results with no recognisable arm noun (Mission 012).
    ("It worked on the first try.", "invented_outcome"),
    ("The old phone still works as a doorbell camera.", "invented_outcome"),
    ("The numbers do not lie.", "invented_outcome"),
    ("The old phone will work as a doorbell.", "framing"),
    ("The tool works with DaVinci Resolve 21.2.", "factual"),
])
def test_sentence_classification(sentence, kind):
    assert claims.classify_sentence(sentence)[0] == kind


def test_supported_partial_disputed_unsupported_and_irrelevant_sources():
    records = [
        {"id": "e1", "title": "DaVinci Resolve 21.2.1 release notes",
         "summary": "DaVinci Resolve 21.2.1 adds faster proxy generation on Apple silicon.",
         "url": "https://www.blackmagicdesign.com/support", "authority": "official",
         "published_at": "2026-12-02T00:00:00+00:00"},
        {"id": "e2", "title": "Princeton scientists build a computer with living brain cells",
         "summary": "Researchers fused living brain cells with electronics.",
         "url": "https://www.sciencedaily.com/x", "authority": "authoritative"},
    ]
    row = claims.review_sentence(
        "DaVinci Resolve 21.2.1 adds faster proxy generation on Apple silicon.", records,
        topic_name="DaVinci Resolve")
    assert row["status"] == "SUPPORTED" and row["source"]["id"] == "e1" and row["excerpt"]
    row = claims.review_sentence("DaVinci Resolve 21.2 adds faster proxy generation.",
                                 records, topic_name="DaVinci Resolve")
    assert row["status"] == "DISPUTED" and row["source"]["relation"] == "contradicts"
    row = claims.review_sentence("DaVinci Resolve 21.2.1 cuts proxy generation time by 40%.",
                                 records, topic_name="DaVinci Resolve")
    assert row["status"] == "UNSUPPORTED" and "40" in row["explanation"]
    row = claims.review_sentence("Brain cells now render DaVinci proxies twice as fast.",
                                 [records[1]], topic_name="DaVinci Resolve")
    assert row["status"] == "UNSUPPORTED", "an irrelevant source is never a support"
    for row in (claims.review_sentence(s, records) for s in (
            "The AI-graded version shows improved contrast and saturation.",)):
        assert row["status"] == "UNSUPPORTED" and row["correction"].startswith("Say what")


def test_scene_durations_plan_the_narrated_runtime():
    from app.scripts import declared_seconds, fit_beat_durations
    script = {"estimated_minutes": 6, "experiment_status": "PROPOSED_EXPERIMENT",
              "narrative": [
                  {"beat": "one", "narration": "word " * 30, "duration_seconds": 7},
                  {"beat": "two", "narration": "word " * 30, "duration_seconds": 7},
                  {"beat": "three", "narration": "word " * 30, "duration_seconds": 7},
                  {"beat": "four", "narration": "word " * 30, "duration_seconds": 7},
                  {"beat": "five", "narration": "word " * 30, "duration_seconds": 7},
                  {"beat": "six", "narration": "word " * 30, "duration_seconds": 7},
                  {"beat": "seven", "narration": "word " * 30, "duration_seconds": 7},
                  {"beat": "eight", "narration": "word " * 30, "duration_seconds": 7},
                  {"beat": "nine", "narration": "word " * 30, "duration_seconds": 7},
              ]}
    assert declared_seconds(script) == 63
    fitted = fit_beat_durations(script, 360)
    assert declared_seconds(fitted) == 360


def test_a_verbatim_claim_is_not_disputed_by_an_unrelated_negation():
    """A "not" elsewhere in a long source must not flip an exact-match claim.

    Measured on a real run: a sentence quoted verbatim from the source was
    marked DISPUTED because the same article contained an unrelated "not".
    """
    records = [
        {"id": "e1", "title": "The People Who Keep Old Software Running",
         "summary": ("At 11:47 on the night of Thursday, September 24, a program "
                     "called PEN0417 stopped running, and a small green square on "
                     "the operations console turned amber. " + ("The engineers "
                     "kept notes. " * 12) + "The fix was not required."),
         "url": "https://example.test/old-software", "authority": "news",
         "published_at": "2026-10-14T00:00:00+00:00"},
    ]
    row = claims.review_sentence(
        "At 11:47 on the night of Thursday, September 24, a program called "
        "PEN0417 stopped running.", records, topic_name="Old software")
    assert row["status"] == "SUPPORTED", row
    assert row["source"]["id"] == "e1"


def test_one_claim_is_corrected_and_revalidated_alone():
    records = [{"id": "e1", "title": "MotionVFX Officially Ends It With DaVinci Resolve",
                "summary": "MotionVFX is ending support for all of their DaVinci Resolve "
                           "products in 90 days.",
                "url": "https://www.youtube.com/watch?v=x", "authority": "news"}]
    bad = claims.review_sentence("MotionVFX is ending support for Resolve products in 30 days.",
                                 records, topic_name="DaVinci Resolve")
    assert bad["status"] == "UNSUPPORTED"
    fixed = claims.revalidate_claim(
        bad, records, text="MotionVFX is ending support for all of their DaVinci Resolve "
                           "products in 90 days.", topic_name="DaVinci Resolve")
    assert fixed["status"] == "SUPPORTED" and fixed["id"] == bad["id"]
    opinion = claims.revalidate_claim(bad, records, text="I think MotionVFX made a mistake?")
    assert opinion["not_a_claim"] is True


def test_script_review_lists_only_factual_sentences():
    script = {"hook": "Is this the end of MotionVFX on Resolve?",
              "payoff": "You walk away with three native rebuilds.",
              "narrative": [{"beat": "b", "narration":
                             "MotionVFX is ending support for all of their DaVinci Resolve "
                             "products in 90 days. Let's rebuild three transitions. "
                             "The native rebuild took me 12 minutes."}]}
    records = [{"id": "e1", "title": "MotionVFX ends it", "summary":
                "MotionVFX is ending support for all of their DaVinci Resolve products in 90 days.",
                "url": "https://news.example.com/a", "authority": "news"}]
    review = claims.review_script(script, records, topic_name="DaVinci Resolve",
                                  concept={"experiment_status": "PROPOSED_EXPERIMENT"})
    statuses = {r["sentence"][:20]: r["status"] for r in review["claims"]}
    assert statuses == {"MotionVFX is ending ": "SUPPORTED",
                        "The native rebuild t": "UNSUPPORTED"}
    assert review["excluded"] == {"question": 1, "proposed_experiment": 1,
                                  "creative_direction": 1}


def test_real_labelled_set_meets_its_measured_rates():
    spec = importlib.util.spec_from_file_location(
        "evaluate_claim_review", ROOT / "scripts" / "evaluate_claim_review.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    result = module.evaluate()
    assert result["n"] >= 60
    assert result["after"]["false_positives"] <= 6
    assert result["after"]["false_negatives"] <= 2
    assert result["after"]["false_positives"] < result["before"]["false_positives"]
    assert result["non_claims_listed_after"] == 0


# ------------------------------------------- recommendation completeness

def test_recommendation_state_names_every_missing_part():
    empty = ideas.recommendation({"title": "A title that is long enough"})
    assert empty["state"] == "incomplete"
    missing = {m["item"] for m in empty["missing"]}
    assert {"spoken_script", "shorts", "publishing_description", "evidence"} <= missing
    line = " ".join(["word"] * 12) + "."
    script = {
        "hook": "A real hook line here.", "audience": "solo editors",
        "narrative": [{"beat": f"b{i}", "narration": "\n".join([line] * 4),
                       "visual": "Timeline on screen"} for i in range(5)],
        "structure": [{"beat": f"b{i}", "point": "p"} for i in range(5)],
        "shot_list": ["a", "b"], "recording_prep": ["prep one", "prep two"],
        "thumbnail_concept": "A timeline with one node lit", "shorts": [{"title": "s"}],
        "publishing_description": "We time one export setting on the same project twice.",
    }
    full = ideas.recommendation({
        "title": "A title that is long enough", "sources": ["https://x"],
        "concept": {"premise": "Time one export setting", "demonstration": "Export twice on camera"},
        "script": script})
    assert full["state"] == "complete", full["missing"]
    pending = ideas.recommendation({**{"title": "A title that is long enough",
                                       "sources": ["https://x"], "concept": {
                                           "premise": "Time one export setting",
                                           "demonstration": "Export twice on camera"}},
                                    "script": {**script, "package_pending": ["thumbnail_concept"]}})
    assert pending["state"] == "incomplete"


# ------------------------------------------------- D11 and the approval gate

def _patch_env(monkeypatch, idea):
    cur = _Cur()
    monkeypatch.setattr(ideas, "current_user", lambda r: {"id": "u1", "role": "creator"})
    monkeypatch.setattr(ideas, "get_idea", lambda i: dict(idea))
    monkeypatch.setattr(ideas, "_can_view", lambda u, i: True)
    monkeypatch.setattr(ideas, "_labelled_records", lambda i: [{"id": "e1", "title": "t", "summary": "x"}])
    monkeypatch.setattr(ideas, "audit", lambda *a, **k: None)
    monkeypatch.setattr(ideas, "_invalidate_dashboard", lambda *a: None)
    monkeypatch.setattr(ideas.db, "session", lambda *a, **k: _session(cur))
    return cur


def _approvable(**kw):
    line = " ".join(["word"] * 12) + "."
    return {"id": "i1", "status": "candidate", "production_status": "idea",
            "current_version": 1, "claims": [{"text": "x", "status": "SUPPORTED",
                                              "source_ids": ["e1"]}],
            "claim_resolutions": [], "qualification": {}, "sources": [],
            "script": {"hook": "h", "narrative": [{"beat": f"b{i}", "narration":
                                                   "\n".join([line] * 4)} for i in range(5)]},
            **kw}


def test_approving_moves_production_out_of_idea(monkeypatch):
    cur = _patch_env(monkeypatch, _approvable())
    ideas.patch_idea("i1", None, {"status": "approved"})
    update = [s for s, _p in cur.sql if s.startswith("UPDATE video_ideas SET")][-1]
    assert "production_status = 'approved'" in update and "approved_version = %s" in update


def test_approve_and_ready_to_record_in_one_request(monkeypatch):
    _patch_env(monkeypatch, _approvable())
    ideas.patch_idea("i1", None, {"status": "approved", "production_status": "ready_to_record"})


def test_an_unsupported_script_is_never_approved_even_when_acknowledged(monkeypatch):
    idea = _approvable(claims=[{"text": "Premiere costs $20.", "status": "UNSUPPORTED"}])
    _patch_env(monkeypatch, idea)
    with pytest.raises(HTTPException) as exc:
        ideas.patch_idea("i1", None, {"status": "approved", "acknowledge_claims": True})
    assert exc.value.status_code == 409 and "unsupported" in exc.value.detail


def test_production_surfaces_carry_the_exact_script_and_evidence():
    script = {"hook": "h", "narrative": [{"beat": "b", "narration": "n"}]}
    fp = ideas.script_fingerprint(script)
    idea = {"id": "i1", "current_version": 2, "approved_version": 2,
            "approval_fingerprint": fp, "script": script,
            "claims": [{"id": "c1", "status": "SUPPORTED", "script_fingerprint": fp,
                        "source": {"id": "e1", "title": "t", "url": "https://u"}}]}
    block = production.integrity(idea)
    assert block["approval_current"] and block["script_fingerprint"] == fp
    assert block["claims_reviewed_against_this_text"] and block["evidence"][0]["id"] == "e1"
    plan = production.recording_plan(idea)
    assert plan["integrity"]["script_fingerprint"] == fp
    edited = {**idea, "script": {**script, "hook": "edited"}}
    block = production.integrity(edited)
    assert not block["approval_current"] and block["stale_claims"] == ["c1"]


def test_a_part_lost_to_the_deadline_hands_off_instead_of_failing(monkeypatch):
    from app import ai

    calls = []
    outline = _outline("Hook here.")

    def run_ai(user, page, kind, system, prompt, schema, model=None, durable=False):
        calls.append(kind)
        if kind == "video_script":
            return outline, False
        return None, True  # the device's answer was lost when the deadline hit

    monkeypatch.setattr(scripts, "run_ai", run_ai)
    progress = {}
    ai.set_research_deadline(time.time() - 5)
    try:
        with pytest.raises(intelligence.RunBudgetSpent):
            scripts.generate_full_script({"id": "u"}, TOPIC, CANDIDATE, RECORDS, None, PLAN,
                                         progress=progress)
    finally:
        ai.set_research_deadline(None)
    assert calls == ["video_script", "video_script_part"], "no repair calls with no time left"
    assert progress["outline"] is outline


def test_concepts_saved_before_the_deadline_are_continued_not_failed(monkeypatch):
    handed = {}
    monkeypatch.setattr(intelligence, "continue_scripts",
                        lambda user, topic, items, records, **kw: handed.setdefault(
                            "items", items) and [i["idea_id"] for i in items])
    cache = {
        "candidates": [{"title": "A", "angle": "a"}, {"title": "B", "angle": "b"},
                       {"title": "C", "angle": "c"}],
        "idea_rows": {"0": {"idea_id": "i0", "script_state": "ready"},
                      "1": {"idea_id": "i1", "script_state": "generating"},
                      "2": {"idea_id": "i2", "script_state": "none"}},
    }
    ids = intelligence._handoff_pending_scripts("run", {"id": "u"}, {"id": "t"}, cache,
                                                RECORDS, None)
    assert ids == ["i1"] and handed["items"][0]["candidate"]["title"] == "B"
    assert intelligence._handoff_pending_scripts("run", {"id": "u"}, {"id": "t"}, cache,
                                                 [], None) == []


def test_continuation_fills_the_package_of_a_saved_script(monkeypatch):
    """A run that timed out used to leave its saved script package_pending
    forever: the inline path packaged after the save, the continuation path did
    not."""
    cur = _Cur()
    monkeypatch.setattr(intelligence.db, "session", lambda *a, **k: _session(cur))
    monkeypatch.setattr(ideas.db, "read", lambda *a, **k: [])
    monkeypatch.setattr(ideas, "load_script_progress", lambda idea_id: None)
    monkeypatch.setattr(intelligence, "write_script",
                        lambda *a, **k: {"script": {"hook": "h",
                                                    "package_pending": ["thumbnail_concept"]},
                                         "claims": [], "error": None, "words": 600})
    monkeypatch.setattr(ideas, "attach_script", lambda *a, **k: True)
    filled = []
    monkeypatch.setattr(intelligence, "fill_saved_package",
                        lambda user, topic, candidate, idea_id, script: (
                            filled.append(idea_id) or {"state": "ready", "error": None}))
    intelligence._continue_one({"id": "u"}, TOPIC,
                               {"idea_id": "i1", "candidate": {"title": "A"},
                                "plan": None, "partial": None},
                               RECORDS, None, None, None, 300)
    assert filled == ["i1"]


def test_continuation_does_not_package_a_script_that_is_complete(monkeypatch):
    cur = _Cur()
    monkeypatch.setattr(intelligence.db, "session", lambda *a, **k: _session(cur))
    monkeypatch.setattr(ideas.db, "read", lambda *a, **k: [])
    monkeypatch.setattr(ideas, "load_script_progress", lambda idea_id: None)
    monkeypatch.setattr(intelligence, "write_script",
                        lambda *a, **k: {"script": {"hook": "h", "package_pending": []},
                                         "claims": [], "error": None, "words": 600})
    monkeypatch.setattr(ideas, "attach_script", lambda *a, **k: True)
    monkeypatch.setattr(intelligence, "fill_saved_package",
                        lambda *a, **k: (_ for _ in ()).throw(AssertionError("must not package")))
    intelligence._continue_one({"id": "u"}, TOPIC,
                               {"idea_id": "i1", "candidate": {"title": "A"},
                                "plan": None, "partial": None},
                               RECORDS, None, None, None, 300)


def _complete_script():
    line = ("I will show you what happens here.\n"
            "You will see the result appear.\n"
            "This is the real test on camera.\n"
            "You can repeat every single step yourself at home.")
    narrative = [
        {"beat": str(i + 1), "narration": line,
         "visual": "Screen recording", "duration_seconds": 15}
        for i in range(7)
    ]
    return {"hook": "I will run one test on camera.", "narrative": narrative,
            "payoff": "You can repeat it.", "title": "T"}


def test_a_duplicate_write_marks_a_complete_script_ready_instead_of_409(monkeypatch):
    """A resumed/duplicate write finds a complete script already stored.

    Failing the job made the reconciler re-queue a finished idea forever
    (measured: one idea looping 409s for six hours with its script complete).
    """
    idea_id, user_id, topic_id = str(uuid.uuid4()), str(uuid.uuid4()), str(uuid.uuid4())
    cur = _Cur()
    cur._row = (topic_id, "slug", "Name", None, "en")
    monkeypatch.setattr(ideas.db, "session", lambda *a, **k: _session(cur))
    monkeypatch.setattr(ideas, "get_idea", lambda _id: {
        "id": idea_id, "topic_id": topic_id, "title": "T",
        "script": {"narrative": [{"narration": "already written"}]},
        "current_version": 3})
    monkeypatch.setattr(ideas, "_records_for_topic", lambda _t: [])
    monkeypatch.setattr(intelligence, "rank_evidence", lambda *a: [])
    monkeypatch.setattr(intelligence, "write_script",
                        lambda *a, **k: {"script": _complete_script(), "claims": []})
    monkeypatch.setattr(ideas, "load_script_progress", lambda _id: None)
    monkeypatch.setattr(ideas, "attach_script", lambda *a, **k: False)
    monkeypatch.setattr(ideas, "_complete_package", lambda *a, **k: None)
    out = ideas.execute_script_job("job", {"idea_id": idea_id, "user_id": user_id,
                                           "mode": "rewrite"})
    assert out["id"] == idea_id
    assert any("video_ideas" in s and "'ready'" in str(p) for s, p in cur.sql)


def test_the_reconciler_does_not_requeue_a_generating_idea_with_a_script(monkeypatch):
    seen = []
    monkeypatch.setattr(ideas.db, "read", lambda sql, params: seen.append(sql) or [])
    ideas.reconcile_stranded_scripts()
    assert "jsonb_array_length(i.script->'narrative')" in seen[0]
