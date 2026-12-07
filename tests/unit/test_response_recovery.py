"""A model reply that outlives its run is read back once, and only when allowed."""
from __future__ import annotations

import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "api"))
sys.path.insert(0, str(ROOT / "shared"))

from app import autonomous_recovery, response_recovery as rr  # noqa: E402

GOOD = {"title": "Why your bread collapses at minute 23", "hook": "I will ruin this loaf.",
        "angle": "Oven spring is a race", "source_ids": ["e1", 4, {"bad": 1}],
        "premise": "A thermal camera shows the moment the crust sets.",
        "demonstration": "Two loaves, one opened early.", "effort": "moderate"}


def test_parse_output_accepts_the_shapes_a_reply_arrives_in():
    assert rr.parse_output({"candidates": [GOOD]}) == [GOOD]
    assert rr.parse_output('{"candidates": [{"title": "x"}]}') == [{"title": "x"}]
    assert rr.parse_output([GOOD, "noise", 3]) == [GOOD]
    for junk in (None, "not json", 7, {"candidates": "no"}, {"other": []}):
        assert rr.parse_output(junk) == []


def test_shape_repairs_fields_one_by_one_and_keeps_the_rest():
    broken = {**GOOD, "title": "A second idea that is fine", "effort": 12,
              "demonstration": ["wrong", "type"]}
    out = rr.shape([GOOD, broken, {"title": ""}, {"title": "No body at all"}])
    assert [c["title"] for c in out] == [GOOD["title"], "A second idea that is fine"]
    assert out[0]["concept"]["demonstration"] == "Two loaves, one opened early."
    assert "demonstration" not in out[1]["concept"] and "effort" not in out[1]["concept"]
    assert out[0]["source_ids"] == ["e1", "4"]


def test_shape_is_bounded():
    many = [{**GOOD, "title": f"Idea number {n} for the channel"} for n in range(30)]
    assert len(rr.shape(many)) == rr.MAX_CANDIDATES
    long = rr.shape([{**GOOD, "premise": "x" * 5000}])[0]
    assert len(long["premise"]) == rr.MAX_FIELD


def test_decide_recovers_only_a_finished_uncancelled_run_with_nothing_stored():
    ok = dict(cancel_requested=False, topic_exists=True, already_stored=0)
    for status in rr.ENDED:
        assert rr.decide(run_status=status, **ok)[:2] == (True, "recovered")
    # The owner's cancel is final, whichever way it was recorded.
    assert rr.decide(run_status="budget_exhausted", cancel_requested=True,
                     topic_exists=True, already_stored=0)[1] == "skipped_cancelled"
    assert rr.decide(run_status="cancelled", **ok)[1] == "skipped_cancelled"
    # Deleted work is not revived.
    assert rr.decide(run_status=None, **ok)[1] == "skipped_deleted"
    assert rr.decide(run_status="failed", cancel_requested=False, topic_exists=False,
                     already_stored=0)[1] == "skipped_deleted"
    # A reply the run stored itself is not stored again.
    assert rr.decide(run_status="done", cancel_requested=False, topic_exists=True,
                     already_stored=3)[1] == "skipped_already_stored"
    # A live run reads its own reply: no ledger row, try again later.
    for status in ("running", "waiting", "paused"):
        assert rr.decide(run_status=status, **ok) == (False, "", None)


def test_cancelled_is_never_among_the_states_that_are_recovered():
    assert not set(rr.CANCELLED) & set(rr.ENDED)


def test_the_ledger_copies_no_prompt_and_no_model_text():
    sql = (ROOT / "api/app/migrations/0101_ai_response_recovery.sql").read_text().lower()
    body = sql.split("create table", 1)[1].split(");", 1)[0]
    for column in ("prompt", "output", "response", "reasoning", "thinking", "system"):
        assert f"\n    {column}" not in body
    assert "job_id      uuid primary key" in body


def test_only_ideation_tasks_are_read_back_and_a_job_is_claimed_once():
    assert rr.IDEATION_TASKS == ("topic_candidates", "topic_candidates_legacy")
    assert "NOT EXISTS (SELECT 1 FROM ai_response_recovery" in rr._PENDING_SQL
    assert "j.state = 'done'" in rr._PENDING_SQL
    import inspect

    assert "ON CONFLICT (job_id) DO NOTHING" in inspect.getsource(rr._record)


def test_background_pass_respects_pause_and_its_interval(monkeypatch):
    calls = []
    monkeypatch.setattr(autonomous_recovery, "run_once", lambda: calls.append(1) or {"ok": 1})
    monkeypatch.setattr(autonomous_recovery, "_last", 0.0)
    monkeypatch.setattr(autonomous_recovery, "enabled", lambda: False)
    assert autonomous_recovery.tick(now=1000.0)["skipped"] == "automation is paused"
    assert calls == []
    monkeypatch.setattr(autonomous_recovery, "enabled", lambda: True)
    assert autonomous_recovery.tick(now=1000.0 + 10) is None, "inside the interval"
    assert autonomous_recovery.tick(now=1000.0 + autonomous_recovery.INTERVAL_SECONDS + 1) == {"ok": 1}
    assert calls == [1]


def test_background_pass_survives_a_failing_step(monkeypatch):
    def boom(*a, **k):
        raise RuntimeError("db down")

    monkeypatch.setattr(rr, "sweep", boom)
    from app import candidate_recovery

    # Script-first: the automatic sweep no longer mints exploratory ideas.
    # recover must not be required for the pass to succeed.
    called = []
    monkeypatch.setattr(candidate_recovery, "recover",
                        lambda **k: called.append(k) or {"created": 2, "ideas": []})
    out = autonomous_recovery.run_once()
    assert "db down" in out["replies_error"]
    assert out["concepts"] == {"skipped": "script_first", "delivered": 0}
    assert called == [], "auto exploratory recovery stays off"


def test_an_ideation_call_gets_a_bounded_grace_and_other_calls_get_none(monkeypatch):
    from app import ai, remote_inference
    from app.config import settings

    monkeypatch.setattr(settings, "ideation_grace_seconds", 240)
    assert remote_inference._late_grace("topic_candidates") == 240.0
    assert remote_inference._late_grace("video_script") == 0.0
    assert remote_inference._late_grace(None) == 0.0
    assert set(ai.LATE_REPLY_KINDS) == set(rr.IDEATION_TASKS)


def test_quick_is_one_compact_call_and_is_stored_at_once(monkeypatch):
    from app import intelligence as intel

    calls, stored = [], []

    def fake_run_ai(user, page, kind, system, prompt, schema, **kw):
        calls.append({"kind": kind, "schema": schema, "prompt": prompt, **kw})
        return {"candidates": [
            {"title": "Why your bread collapses at minute 23", "hook": "I will ruin this loaf.",
             "angle": "A race between gas and crust", "premise": "The crust sets early.",
             "demonstration": "Two loaves, one opened early.", "source_ids": ["e1"]},
            {"title": "An uncited idea is never shown", "hook": "h", "angle": "a",
             "premise": "p", "demonstration": "d", "source_ids": []},
        ]}, False

    monkeypatch.setattr(intel, "run_ai", fake_run_ai)
    monkeypatch.setattr(intel, "persist_creative", lambda t, stage, rows, **k: stored.append((stage, len(rows))) or len(rows))
    # citation_supports: a cited source must share a specific term ("bread").
    records = [{"id": f"r{n}", "title": f"Source {n} on bread crust", "source_url": f"https://example.test/{n}", "url": f"https://example.test/{n}",
                "provider": "rss", "authority": "news", "summary": "s",
                "published_at": "2026-11-01T00:00:00+00:00"} for n in range(12)]
    out, fallback = intel.generate_with_user({"id": "u"}, {"id": "t", "name": "Bread"}, records,
                                             compact=True)
    assert fallback is False and len(calls) == 1, "one call, no legacy retry"
    assert calls[0]["schema"] is intel.QUICK_CANDIDATE_SCHEMA
    assert calls[0]["max_tokens"] == intel.QUICK_MAX_TOKENS and calls[0]["think"] is False
    assert [c["title"] for c in out] == ["Why your bread collapses at minute 23"]
    assert out[0]["sources"], "a quick idea keeps the evidence it cited"
    assert stored == [("concept", 1)]
    # Bounded input as well as output.
    assert len(calls[0]["prompt"]) < 6000


def test_quick_contract_asks_for_few_short_fields():
    from app import intelligence as intel

    item = intel.QUICK_CANDIDATE_SCHEMA["properties"]["candidates"]["items"]
    assert len(item["properties"]) <= 7
    assert "source_ids" in item["required"] and "hook" in item["required"]
    assert intel.QUICK_CANDIDATE_SCHEMA["properties"]["candidates"]["minItems"] == 1
    full = intel.CANDIDATE_GENERATE_SCHEMA["properties"]["candidates"]["items"]["properties"]
    assert len(item["properties"]) < len(full) / 2


def test_context_only_ideas_cite_nothing_and_forbid_facts(monkeypatch):
    from app import intelligence as intel

    seen, stored = {}, []

    def fake_run_ai(user, page, kind, system, prompt, schema, **kw):
        seen.update(prompt=prompt, schema=schema, **kw)
        return {"candidates": [
            {"title": "Fix your desk light with what you own", "hook": "h", "angle": "a",
             "premise": "p", "demonstration": "d", "source_ids": ["e1"]},
            {"title": "", "hook": "dropped"}, "noise",
        ]}, False

    monkeypatch.setattr(intel, "run_ai", fake_run_ai)
    monkeypatch.setattr(intel, "persist_creative",
                        lambda t, stage, rows, **k: stored.extend(rows) or len(rows))
    n = intel.context_only_ideas({"id": "u"}, {"id": "t", "name": "DIY desk lighting"}, None,
                                 run_id="r1")
    assert n == 1 and stored[0]["sources"] == [] and stored[0]["evidence_refs"] == []
    assert "NO evidence" in seen["prompt"] and "Do not state statistics" in seen["prompt"]
    assert "source_ids" not in seen["schema"]["properties"]["candidates"]["items"]["properties"]
    assert seen["durable"] is False, "a fallback never parks or extends the run"


def test_context_only_ideas_fail_closed(monkeypatch):
    from app import intelligence as intel

    monkeypatch.setattr(intel, "run_ai", lambda *a, **k: (None, True))
    assert intel.context_only_ideas({"id": "u"}, {"id": "t", "name": "x"}, None) == 0

    def boom(*a, **k):
        raise RuntimeError("model down")

    monkeypatch.setattr(intel, "run_ai", boom)
    assert intel.context_only_ideas({"id": "u"}, {"id": "t", "name": "x"}, None) == 0
