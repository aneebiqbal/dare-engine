"""Performance of the research run: round trips, bounded enrichment, the
critical path to the first complete script, and section-level repair.

Hermetic: no network, no database, no model. Database work is counted with a
fake session that records every statement and whether it ran in autocommit
(one round trip) or inside a transaction (BEGIN + statements + COMMIT)."""
import json
import pathlib
import re
import sys
import threading
import time
import urllib.error

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "api"))
sys.path.insert(0, str(ROOT / "shared"))

from app import connectors, creative, gaps, ideas, intelligence, scripts  # noqa: E402
from app.remote_inference import RemotePending  # noqa: E402


# --- a counting database ------------------------------------------------------

class _Cur:
    def __init__(self, db):
        self.db = db
        self.rowcount = 1
        self._one = None
        self._all = []

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def execute(self, sql, params=None):
        sql = " ".join(str(sql).split())
        self.db.statements.append((sql, params, self.db.conn_autocommit))
        if self.db.fail and self.db.fail in sql:
            raise RuntimeError("relation does not exist")
        answer = self.db.answer(sql, params) if self.db.answer else None
        self._one = answer if not isinstance(answer, list) else (answer[0] if answer else None)
        self._all = answer if isinstance(answer, list) else ([answer] if answer else [])

    def fetchone(self):
        return self._one

    def fetchall(self):
        return self._all


class _Conn:
    def __init__(self, db):
        self.db = db
        self._autocommit = False
        self.closed = False

    @property
    def autocommit(self):
        return self._autocommit

    @autocommit.setter
    def autocommit(self, value):
        self._autocommit = value
        self.db.conn_autocommit = value

    def cursor(self):
        return _Cur(self.db)

    def __enter__(self):
        self.db.sessions += 1
        return self

    def __exit__(self, *exc):
        return False


class CountingDB:
    def __init__(self, answer=None, fail=None):
        self.statements: list[tuple] = []
        self.sessions = 0
        self.conn_autocommit = False
        self.answer = answer
        self.fail = fail

    def session(self):
        return _Conn(self)

    def round_trips(self) -> int:
        """Autocommit statements cost one trip; a transaction adds BEGIN+COMMIT."""
        trips = 0
        in_tx = False
        for _sql, _params, autocommit in self.statements:
            if autocommit:
                trips += 1
                in_tx = False
            else:
                trips += 1 if in_tx else 2
                in_tx = True
        return trips


@pytest.fixture
def counting(monkeypatch):
    def make(answer=None, fail=None):
        fake = CountingDB(answer, fail)
        monkeypatch.setattr(intelligence.db, "session", fake.session)
        return fake
    return make


# --- progress, heartbeat, control: one round trip each --------------------------

def test_progress_is_one_autocommit_statement(counting):
    db = counting(answer=lambda sql, p: (1,))
    intelligence._progress("run-1", stage="gap", detail="2 follow-ups",
                           counters={"evidence": 3}, checkpoint="gap",
                           job_id="00000000-0000-0000-0000-000000000009",
                           ideas_count=2)
    assert len(db.statements) == 1 and db.round_trips() == 1
    sql, params, autocommit = db.statements[0]
    assert autocommit is True
    # progress, lease heartbeat, audit row and timeline event move together
    for table in ("UPDATE research_runs", "UPDATE jobs", "INSERT INTO audit_log",
                  "INSERT INTO research_execution_events"):
        assert table in sql
    assert params["event_type"] == "evidence_verified"
    assert params["ideas_count"] == 2 and json.loads(params["counters"]) == {"evidence": 3}


def test_progress_falls_back_to_separate_writes_when_the_combined_one_fails(
        counting, monkeypatch):
    db = counting(answer=lambda sql, p: None, fail="WITH r AS")
    audited, emitted = [], []
    monkeypatch.setattr(intelligence, "audit", lambda *a, **k: audited.append(a))
    from app import research_events
    monkeypatch.setattr(research_events, "emit", lambda *a, **k: emitted.append(a))
    intelligence._progress("run-1", stage="plan", detail="d", checkpoint="plan",
                           job_id="j")
    assert [s for s, _p, _a in db.statements if s.startswith("UPDATE research_runs")]
    assert audited and emitted, "nothing is lost when the optimisation cannot run"


def test_heartbeat_is_one_trip_and_the_wait_callback_is_throttled(counting, monkeypatch):
    db = counting()
    beat = intelligence._wait_heartbeat("job-1")
    clock = [1000.0]
    monkeypatch.setattr(intelligence.time, "monotonic", lambda: clock[0])
    for _ in range(5):          # five polls inside one window
        beat(3)
        clock[0] += 3
    assert db.round_trips() == 1
    clock[0] += intelligence.WAIT_HEARTBEAT_SECONDS
    beat(30)
    assert db.round_trips() == 2
    assert all(a for _s, _p, a in db.statements), "autocommit, one trip each"


def test_control_check_and_reads_are_single_trips(counting):
    db = counting(answer=lambda sql, p: None if "instructions" in sql else (False, False))
    intelligence._check_control("run", time.time() + 60)
    intelligence._cancelled("run")
    intelligence._run_extras("run")
    intelligence._creator_preferences("u")
    intelligence._pending_instructions("run")
    assert db.round_trips() == len(db.statements) == 5


def test_creator_context_is_one_statement_plus_the_channel_context(counting, monkeypatch):
    profile = {"expertise": ["colour grading"], "interests": [], "audience": "editors",
               "language": "en", "region": None, "goals": [], "preferred_formats": [],
               "production_resources": {}, "avoid_topics": ["crypto"]}
    channel = {"persona": {"niche": {"value": "DaVinci Resolve",
                                     "provenance": "USER_SELECTED"}},
               "strategy": {"positioning": "fast, honest tests"}}
    db = counting(answer=lambda sql, p: (profile, channel))
    from app import channel_context
    monkeypatch.setattr(channel_context, "enrich_creator_context",
                        lambda merged, cid: {**merged, "channel_context_brief": "brief"})
    out = intelligence._creator_context({"id": "u"}, "chan")
    assert len(db.statements) == 1 and db.round_trips() == 1
    assert out["niche"] == "DaVinci Resolve" and out["avoid_topics"] == ["crypto"]
    assert out["strategy"]["positioning"] == "fast, honest tests"
    assert out["channel_context_brief"] == "brief"


def test_creator_context_adds_the_channels_declared_niches(monkeypatch):
    """A channel that said "technology, ai" must not reject every AI concept.

    The questionnaire stores one interest ("technology"); without the channel's
    own niches the channel-fit gate saw no subject overlap and refused every
    AI concept a technology channel would obviously accept.
    """
    profile = {"interests": ["technology"]}
    channel = {"persona": {}, "niches": ["technology", "ai"]}
    monkeypatch.setattr(intelligence, "_one_trip", lambda *a, **k: (profile, channel))
    from app import channel_context

    monkeypatch.setattr(channel_context, "enrich_creator_context", lambda m, cid: m)
    out = intelligence._creator_context({"id": "u"}, "chan")
    assert out["interests"] == ["technology", "ai"]


def test_qualify_reads_history_and_fresh_counts_in_one_statement(counting):
    db = counting(answer=lambda sql, p: (12, 3, [["2026-12-01", "30"], ["2026-12-02", "34"]]))
    out = intelligence.qualify("topic")
    assert db.round_trips() == 1
    assert out["fresh_evidence"] == 12 and out["fresh_providers"] == 3
    assert out["lifecycle"] != "INSUFFICIENT_EVIDENCE" or "missing_observations" in out


# --- demand and gap: skipped when useless, bounded when they run ----------------

YOUTUBE_QUOTA = {"failures": {"youtube": {"reason": "unauthorized", "count": 3,
                                          "detail": "HTTP Error 403: quotaExceeded"}},
                 "sources_queried": [{"source": "youtube", "successful": 0}]}


def test_failed_providers_need_a_hard_failure_and_no_success():
    assert intelligence.failed_providers(YOUTUBE_QUOTA) == {"youtube"}
    partly = {**YOUTUBE_QUOTA, "sources_queried": [{"source": "youtube", "successful": 2}]}
    assert intelligence.failed_providers(partly) == set()
    assert intelligence.failed_providers({}) == set()


def test_followups_are_skipped_on_reused_evidence_or_a_failed_source():
    assert intelligence.followup_skip_reason({"evidence_reused": 40}) is not None
    reason = intelligence.followup_skip_reason(YOUTUBE_QUOTA, ["youtube"])
    assert "youtube" in reason and "unauthorized" in reason
    assert intelligence.followup_skip_reason(YOUTUBE_QUOTA, ["gdelt"]) is None
    assert intelligence.followup_skip_reason({}, ["youtube"]) is None


def test_gap_is_not_searched_when_its_source_already_failed(monkeypatch):
    monkeypatch.setattr(gaps, "followup_sources", lambda: ["youtube"])
    monkeypatch.setattr(gaps, "run_rounds", lambda *a, **k: pytest.fail("searched"))
    records = [{"source_url": "https://a/1"}]
    out, trace = intelligence._bounded_gap({"name": "T"}, records, [], "run",
                                           {"id": "u"}, None, YOUTUBE_QUOTA)
    assert out is records and trace[0]["skipped"] and trace[0]["added"] == 0


def test_gap_is_bounded_and_a_late_answer_is_discarded(monkeypatch):
    monkeypatch.setattr(gaps, "followup_sources", lambda: ["youtube"])
    release = threading.Event()

    def slow(topic, records, *a, **k):
        release.wait(5)
        records.append({"source_url": "late"})
        return records, [{"round": 1, "added": 1}]

    monkeypatch.setattr(gaps, "run_rounds", slow)
    records = [{"source_url": "https://a/1"}]
    started = time.monotonic()
    out, trace = intelligence._bounded_gap({"name": "T"}, records, [], "run",
                                           {"id": "u"}, None, {}, budget_seconds=0.3)
    release.set()
    assert time.monotonic() - started < 1.5
    assert out == [{"source_url": "https://a/1"}], "the caller's records are untouched"
    assert "no answer within" in trace[0]["skipped"]


def test_demand_searches_run_side_by_side_inside_their_budget(monkeypatch):
    monkeypatch.setattr(intelligence, "_youtube_configured", lambda: True)
    asked = []

    def search(query, timeout=10, **k):
        asked.append(query)
        time.sleep(0.4)
        return []

    monkeypatch.setattr(connectors, "youtube_search", search)
    started = time.monotonic()
    assert intelligence._demand_signals({"name": "DaVinci Resolve"}) == []
    assert len(asked) == len(intelligence.DEMAND_QUERIES)
    assert time.monotonic() - started < 1.0, "three searches, not three in a row"
    # a hanging search does not hold the run past the budget
    monkeypatch.setattr(connectors, "youtube_search",
                        lambda q, timeout=10, **k: time.sleep(3) or [])
    started = time.monotonic()
    intelligence._demand_signals({"name": "DaVinci Resolve"}, budget_seconds=0.3)
    assert time.monotonic() - started < 1.5
    # a skip asks nothing
    monkeypatch.setattr(connectors, "youtube_search", lambda *a, **k: pytest.fail("asked"))
    assert intelligence._demand_signals({"name": "X"}, skip_reason="quota") == []


def test_demand_signals_are_stored_in_one_statement_in_input_order(counting):
    signals = [{"provider": "youtube", "method": "search", "source_url": f"https://y/{i}",
                "subject": "s", "question": "q?", "classification": "OBSERVED_DEMAND",
                "fingerprint": f"fp{i}"} for i in range(4)]
    # the database may return rows in any order
    db = counting(answer=lambda sql, p: [(f"id{i}", f"fp{i}") for i in (3, 1, 0, 2)])
    ids = intelligence._store_signals("t", None, signals)
    assert db.round_trips() == 1
    assert ids == ["id0", "id1", "id2", "id3"]


def test_rule_evaluations_for_every_candidate_are_one_insert(counting, monkeypatch):
    from app import platform_rules
    reads = []
    monkeypatch.setattr(platform_rules, "applicable_versions", lambda **k: reads.append(1) or [
        {"rule_id": "00000000-0000-0000-0000-000000000001", "version": 2,
         "slug": "no-clickbait", "enforcement_type": "advisory"}])
    monkeypatch.setattr(platform_rules, "evaluate", lambda *a, **k: pytest.fail("per-candidate"))
    db = counting()
    candidates = [{"title": f"Resolve 20 proxies test {i}", "angle": "a" * 30,
                   "evidence_refs": [{"id": "e1", "authority": "official"}]}
                  for i in range(3)]
    out = intelligence.assess_candidates(candidates, [], [], None, [], record_rules=True)
    assert reads == [1]
    assert len(db.statements) == 1 and "platform_rule_evaluations" in db.statements[0][0]
    rows = json.loads(db.statements[0][1][0])
    assert len(rows) == 3
    assert all(c["rules_applied"] == [{"slug": "no-clickbait", "version": 2}] for c in out)


# --- the ideation prompt ----------------------------------------------------------

def _rec(provider, url, title, summary="x" * 400, published="2026-11-28T00:00:00+00:00"):
    return connectors._record(provider, "test", url, title, summary=summary,
                              published_at=published)


def _evidence():
    official = [_rec("rss", f"https://www.blackmagicdesign.com/notes/{i}",
                     f"DaVinci Resolve 20.{i} release notes") for i in range(6)]
    videos = [_rec("youtube", f"https://www.youtube.com/watch?v={i}",
                   f"Resolve 20 colour page tutorial {i}") for i in range(6)]
    news = [_rec("gdelt", f"https://news{i}.example.com/a", f"Resolve update {i}")
            for i in range(3)]
    return intelligence.rank_evidence({"name": "DaVinci Resolve"},
                                      official + videos + news)


def test_ideation_evidence_is_capped_ranked_and_keeps_positional_ids():
    records = _evidence()
    shown = intelligence.ideation_evidence(records)
    assert len(shown) <= intelligence.IDEATION_EVIDENCE_ITEMS
    assert sum(1 for s in shown if s["authority"] in ("video", "social")) \
        <= intelligence.IDEATION_AUDIENCE_ITEMS
    for item in shown:
        n = int(item["id"][1:])
        assert records[n - 1]["source_url"] == item["url"], "e<n> is records[n-1]"
        cap = (intelligence.IDEATION_AUDIENCE_SUMMARY_CHARS
               if item["authority"] == "video"
               else intelligence.IDEATION_SUMMARY_CHARS)
        assert len(item["summary"]) <= cap
    # the same ids the script stage uses
    labelled = {i["id"]: i["url"] for i in scripts._labelled(records)}
    assert all(labelled[i["id"]] == i["url"] for i in shown)


def test_ideation_prompt_sends_no_urls_and_citations_still_resolve(monkeypatch):
    records = _evidence()
    seen = {}

    def fake_run_ai(user, page, kind, system, prompt, schema, model=None, durable=False, **kwargs):
        seen["prompt"], seen["schema"] = prompt, schema
        return {"candidates": [{"title": "Resolve 20 proxy menu timed on one clip",
                                "angle": "a" * 30, "source_ids": ["e1", "e99"]}]}, False

    monkeypatch.setattr(intelligence, "run_ai", fake_run_ai)
    out, fallback = intelligence.generate_with_user(
        {"id": "u"}, {"name": "DaVinci Resolve"}, records, None)
    assert fallback is False
    assert "https://" not in seen["prompt"] and '"provider"' not in seen["prompt"]
    assert out[0]["sources"] == [records[0]["source_url"]], "e99 was never shown"
    # A spare slot over the asked-for winner must not invalidate the reply.
    assert (seen["schema"]["properties"]["candidates"]["maxItems"]
            == max(4, intelligence.TARGET_CANDIDATES + 2))


def test_ideation_instructions_are_compact_and_keep_every_rule():
    text = creative.CONCEPT_INSTRUCTION + intelligence.steer_prompt({"wanted": 3})
    # was ~4,820 characters (CONCEPT_INSTRUCTION 3,563 + TITLE_CHECK and the
    # closing request 1,255) before 2026-12-03
    # 2026-12-03 (Creative Playbook): the twelve archetypes replace the
    # side-by-side worked example; ~3,800 characters, ~60 tokens more than
    # before. 2026-12-04: steer adds audience/evidence ranking cues (~4,035
    # total). 2026-12-05: the mechanism set grows from 12 to 16 (myth testing,
    # free-vs-paid, internet investigation, personal experience), adding
    # ~440 characters of prompt contract (CONCEPT_INSTRUCTION 4,479 + steer
    # 521). Bound stays a soft ceiling so the packet cannot grow unnoticed.
    # 2026-12-05 (owner direction): curiosity and million-view *potential*
    # became product requirements, adding two rules (~195 characters). The
    # ceiling moved once, deliberately and here, rather than silently; the
    # packet is ~30 prompt tokens larger, which does not move latency.
    # 2026-12-11: the proposed-experiment tense rule (~185 characters) — a
    # past-tense hook reported an experience the creator never had. Moved
    # deliberately again, with the rule present below.
    # 2026-12-17 (Mission 031): the seven-question viewer-experience contract and
    # the two new concept fields (~740 characters). Moved deliberately for the
    # same reason: a requirement the generation contract now enforces.
    # 2026-12-18 (Mission 031.1): the six experiment classes and the
    # judge-as-a-viewer rule (~520 characters), then the anti-walkthrough rule
    # (~280 characters) after the real edition produced three "I walk through
    # the steps" tutorials. Measured 6,931 total; the ceiling moved once here
    # for the same reason — a requirement the contract enforces.
    assert len(text) < 7050, len(text)
    flat_new = " ".join(creative.CONCEPT_INSTRUCTION.split())
    for phrase in ("what will viewers SEE", "what actually HAPPENS",
                   "what CHANGES", "SURPRISING", "PAYOFF", "physically",
                   "no visual payoff", "experiment_class", "REAL_TOOL_EXPERIMENT",
                   "ILLUSTRATIVE_SIMULATION", "simulation is never proof",
                   "walk through the steps"):
        assert phrase in flat_new, phrase
    # Whitespace-normalised: the instruction is wrapped across lines, and its
    # wording has been revised several times; the guard is that each rule is
    # still present, not that a particular phrasing survives.
    flat = " ".join(text.split())
    for rule in ("PROPOSED_EXPERIMENT", "EXPECT", "Never present a proposed result",
                 "FUTURE or conditional", "version number", "I tried", "Do not copy an evidence title",
                 "explained", "step-by-step", "the truth about", "Understanding",
                 "you'll learn", "last 7 days", "source of a fact",
                 "PRACTICAL_SOLUTION", "never do a long task twice",
                 "never states the conclusion", "Never pad",
                 "Curiosity first", "a scale anyone can feel", "never a promise",
                 "never claim, predict or imply"):
        assert rule in flat, rule


def test_creator_brief_sends_known_fields_once_and_always_sends_filters():
    creator = {
        "niche": "DaVinci Resolve editing", "audience": "freelance editors",
        "expertise": [], "interests": [], "point_of_view": None,
        "avoid_topics": ["crypto"], "exclusions": ["sponsored reviews"],
        "channel_context_brief": ("Channel context (source in brackets):\n"
                                  "- Niche: DaVinci Resolve editing [creator]\n"
                                  "- Avoid: crypto [creator]"),
    }
    text = intelligence.creator_brief(creator, {"name": "DaVinci Resolve"})
    assert "unspecified" not in text
    assert "Channel niche:" not in text, "the context already states the niche"
    assert "Audience: freelance editors" in text
    assert "Topics to avoid: crypto" in text and "Exclusions: sponsored reviews" in text
    assert text.count("Channel context") == 1
    assert intelligence.creator_brief(None, {"name": "x"}) == ""


# --- the production package -------------------------------------------------------

def _body(words=12):
    sentence = " ".join(["proxy"] * (words - 1)) + "."
    beats = [{"beat": f"Beat {i}", "point": f"Point {i}: the proxy menu moved in Resolve 20",
              "visual": f"Screen recording of menu step {i}", "fact_ids": ["f1"] if i == 2 else [],
              "narration": " ".join([sentence] * 10)} for i in range(6)]
    return {"hook": "Resolve 20 moved the proxy button.", "payoff": "You can set proxies.",
            "angle": "Time it on one real clip", "narrative": beats}


def _cand():
    return {"title": "Resolve 20 proxy generation timed against Resolve 19",
            "hook": "The proxy button moved.", "promise": "A proxy checklist you can copy.",
            "concept": {"demonstration": "Generate proxies for one 4K clip in both versions",
                        "visible_result": "Two timers side by side on screen"}}


def test_deterministic_package_comes_from_the_script_with_no_model_call(monkeypatch):
    monkeypatch.setattr(scripts, "run_ai", lambda *a, **k: pytest.fail("model called"))
    body = _body()
    package = scripts.deterministic_package(body, _cand())
    assert len(package["shot_list"]) == 6 and "menu step 0" in package["shot_list"][0]
    assert package["broll_requirements"][0] == "Screen recording of menu step 0"
    assert package["demo_requirements"] == ["Generate proxies for one 4K clip in both versions"]
    assert any("Generate proxies" in p for p in package["recording_prep"])
    spoken = " ".join(b["narration"] for b in body["narrative"])
    assert package["shorts"] and all(s["script"] in spoken for s in package["shorts"])
    assert all(scripts.SHORT_MIN_WORDS <= len(s["script"].split()) <= scripts.SHORT_MAX_WORDS
               for s in package["shorts"])
    assert package["shorts"][0]["from_beat"] == "Beat 2", "the fact-carrying beat leads"
    assert set(package["package_pending"]) == set(scripts.PACKAGE_FILL_FIELDS)
    assert set(scripts.PACKAGE_FILL_FIELDS) <= set(package["package_missing"])
    assert len(package["alternative_titles"]) >= 2 and package["thumbnail_concept"]


def test_fill_is_one_call_and_is_not_started_without_the_time(monkeypatch):
    calls = []

    def fake(user, page, kind, system, prompt, schema, model=None, durable=False):
        calls.append((kind, len(prompt)))
        return {"thumbnail_concept": "Two stopwatches over the Resolve 20 proxy menu",
                "alternative_titles": ["Resolve 20 proxies against 19, timed",
                                       "Where Resolve 20 put the proxy button"],
                "publishing_description": "We time proxy generation on one 4K clip in "
                                          "Resolve 19 and 20.",
                "production_effort": "low"}, False

    monkeypatch.setattr(scripts, "run_ai", fake)
    script = {**_body(), **scripts.deterministic_package(_body(), _cand())}
    fields, error = scripts.fill_package({"id": "u"}, {"name": "T"}, _cand(), script)
    assert error is None and [c[0] for c in calls] == ["production_package_fill"]
    assert calls[0][1] < 2500, "a small prompt: the beat points, not the narration"
    patch = scripts.package_patch(script, fields)
    assert patch["package_pending"] == [] and "thumbnail_concept" not in patch["package_missing"]
    # less than PACKAGE_FILL_MIN_SECONDS left: no call, fields stay pending
    from app import ai
    calls.clear()
    monkeypatch.setattr(ai, "current_research_deadline", lambda: time.time() + 10)
    fields, error = scripts.fill_package({"id": "u"}, {"name": "T"}, _cand(), script)
    assert fields is None and "pending" in error and calls == []


# --- narration repair -------------------------------------------------------------

def _outline():
    return {"why_now": "w", "audience": "editors", "angle": "a", "hook": "The proxy button moved.",
            "beats": [{"beat": f"Beat {i}", "point": "The proxy menu moved.",
                       "visual": f"Menu step {i}", "duration_seconds": 40} for i in range(6)],
            "payoff": "You can set proxies.", "estimated_minutes": 6, "used_fact_ids": []}


def _writer(fail_first_part=0, drop_beat=None, always_fail=False):
    calls = []

    def fake(user, page, kind, system, prompt, schema, model=None, durable=False):
        if kind == "video_script":
            calls.append(kind)
            return _outline(), False
        if kind == "video_script_part":
            asked = [int(n) for n in re.search(r"WRITE NOW beats ([0-9, ]+)\.", prompt)
                     .group(1).split(",")]
            calls.append(("part", tuple(asked)))
            if always_fail or (asked[0] == 1 and fail_first_part > 0):
                if not always_fail:
                    _writer.failures += 1
                if always_fail or _writer.failures <= fail_first_part:
                    return None, True
            count = int(re.search(r"exactly (\d+) sentences", prompt).group(1))
            sentence = "The proxy menu in this release now sits under media pool options."
            beats = [{"beat": f"Beat {n - 1}", "sentences": [sentence] * count}
                     for n in asked if n - 1 != drop_beat or len(calls) > 3]
            return {"beats": beats}, False
        if kind == "production_package_fill":
            calls.append(kind)
            return None, True
        raise AssertionError(kind)
    _writer.failures = 0
    return fake, calls


def _write(monkeypatch, fake, defer=None):
    monkeypatch.setattr(scripts, "run_ai", fake)
    records = [_rec("rss", "https://www.blackmagicdesign.com/notes/1", "Resolve 20 notes")]
    return scripts.generate_full_script({"id": "u"}, {"name": "T"}, _cand(), records,
                                        None, {"facts": []}, defer_package=defer)


def test_a_failed_narration_part_is_repaired_on_its_own(monkeypatch):
    fake, calls = _writer(fail_first_part=1)
    script, error = _write(monkeypatch, fake, defer=True)
    assert error is None, error
    assert calls == ["video_script", ("part", (1, 2, 3)), ("part", (4, 5, 6)),
                     ("part", (1, 2, 3))], "only the failed part is written again"
    assert script["repaired_beats"] == ["Beat 0", "Beat 1", "Beat 2"]
    assert script["package_pending"], "deferred: the caller fills it after saving"


def test_a_dropped_beat_is_repaired_without_rewriting_its_neighbours(monkeypatch):
    fake, calls = _writer(drop_beat=5)
    script, error = _write(monkeypatch, fake, defer=True)
    assert error is None, error
    assert calls[3] == ("part", (6,)), "just the missing beat"
    assert script["repaired_beats"] == ["Beat 5"]
    assert all(b["narration"] for b in script["narrative"])


def test_repair_is_bounded_and_a_script_that_cannot_be_repaired_fails_with_why(monkeypatch):
    fake, calls = _writer(always_fail=True)
    script, error = _write(monkeypatch, fake, defer=True)
    assert script is None and "after 2 repair call(s)" in error
    parts = [c for c in calls if isinstance(c, tuple)]
    assert len(parts) == 2 + scripts.MAX_EXTRA_NARRATION_CALLS


def test_inline_fill_failure_keeps_the_script(monkeypatch):
    fake, calls = _writer()
    script, error = _write(monkeypatch, fake, defer=False)
    assert error is None and calls[-1] == "production_package_fill"
    assert script["package_error"] and "thumbnail_concept" in script["package_pending"]


# --- the run: first script first, packaging after the save ----------------------

class _Null:
    rowcount = 0

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def cursor(self):
        return self

    def execute(self, *a, **k):
        return None

    def fetchone(self):
        return None

    def fetchall(self):
        return []


def _wire(monkeypatch, retrieval_counters=None, fill_raises=None):
    events: list[tuple] = []
    intel = intelligence
    records = [_rec("rss", "https://www.blackmagicdesign.com/notes/1", "Resolve 20 notes")]
    qualified = [dict(_cand(), title=f"Resolve 20 proxy test number {i}", angle="a" * 30,
                      editorial={"score": 90 - i}, qualification={"gates": []},
                      rules_applied=[], creative_defects=[]) for i in range(2)]
    monkeypatch.setattr(intel.db, "session", lambda: _Null())
    monkeypatch.setattr(intel, "audit", lambda *a, **k: None)
    monkeypatch.setattr(intel, "get_topic", lambda tid: {"id": tid, "name": "DaVinci Resolve"})
    monkeypatch.setattr(intel, "_run_row", lambda rid: {
        "id": rid, "channel_id": "chan", "mode": "daily", "counters": {},
        "result": {}, "checkpoints": []})
    monkeypatch.setattr(intel, "source_plan", lambda *a, **k: {"sources": [], "skipped": []})
    monkeypatch.setattr(intel, "collect_evidence", lambda topic, plan, **k: (
        list(records), {"evidence": 1, "providers": {"rss": 1}, "duplicates_removed": 0,
                        "requests_by_provider": {}, **(retrieval_counters or {})}))
    monkeypatch.setattr(intel, "store_evidence", lambda cur, tid, recs: len(recs))
    monkeypatch.setattr(intel, "_persist_discovered", lambda *a, **k: 0)
    monkeypatch.setattr(intel, "_demand_signals",
                        lambda topic: events.append(("demand_search",)) or [])
    # Audience discovery can hit GitHub/network; keep the perf suite hermetic.
    monkeypatch.setattr(intel.demand, "discover",
                        lambda *a, **k: {"signals": [], "sources": []})
    monkeypatch.setattr(gaps, "followup_sources", lambda: ["youtube"])
    monkeypatch.setattr(intel.gaps, "run_rounds",
                        lambda t, recs, *a, **k: events.append(("gap_search",)) or (recs, []))
    monkeypatch.setattr(intel, "_existing_concepts", lambda *a: [])
    monkeypatch.setattr(intel, "_rejected_ideas", lambda *a: [])
    monkeypatch.setattr(intel, "_creator_context",
                        lambda *a: events.append(("creator_read",)) or None)
    monkeypatch.setattr(intel, "_signals_for", lambda *a: [])
    monkeypatch.setattr(intel, "set_wait_callback", lambda cb: None, raising=False)
    monkeypatch.setattr(intel, "_progress", lambda rid, **kw: events.append(
        ("progress", kw.get("stage"), kw.get("checkpoint"))))
    monkeypatch.setattr(intel, "ideate", lambda *a, **k: {
        "candidates": [dict(c) for c in qualified], "rejected": [],
        "stats": {"generated": 2, "rounds": 1, "rejected_generic": 0,
                  "rejected_duplicate": 0, "rejected_already_covered": 0,
                  "rejected_gates": 0}, "fallback": False})
    monkeypatch.setattr(intel, "persist_creative", lambda *a, **k: 0)
    monkeypatch.setattr(intel, "generate_angles", lambda *a, **k: pytest.fail("model angles"))
    monkeypatch.setattr(intel.claim_plan, "plan_evidence", lambda *a, **k: ({"facts": []}, False))

    def write(user, topic, candidate, recs, creator, plan, instructions=None,
              on_progress=None):
        events.append(("write_script", scripts._package_deferred.get()))
        return {"script": {"hook": "h", "package_pending": ["thumbnail_concept"]},
                "claims": [], "plan": {}, "plan_fallback": False, "error": None,
                "words": 640, "flagged": 0}

    monkeypatch.setattr(intel, "write_script", write)
    monkeypatch.setattr(intel.ideas, "save_concept", lambda cur, **kw: (
        events.append(("save_concept",)) or f"idea-{kw['candidate']['title'][-1]}", True))
    monkeypatch.setattr(intel.ideas, "attach_script", lambda cur, iid, *a: events.append(
        ("attach_script", iid)) or True)
    monkeypatch.setattr(intel.ideas, "set_idea_angles", lambda cur, iid, a: events.append(
        ("set_angles", iid)))
    monkeypatch.setattr(intel.ideas, "fail_pending_scripts", lambda *a: 0)
    monkeypatch.setattr(intel.ideas, "count_for_run", lambda rid: 2)
    # ``kickoff_early_script`` (258ad16) reads the idea row, hands the early
    # concept to ``continue_scripts`` and later awaits it. Stub all three so the
    # perf suite stays hermetic, no background script thread outlives the test,
    # and ``await_early_script`` sees a terminal state instead of polling.
    monkeypatch.setattr(intel.ideas, "continuing_ids", lambda: [])
    early_row = {"script_state": "generating"}
    monkeypatch.setattr(intel.ideas, "get_idea", lambda iid: dict(early_row))

    def _continue_scripts(*a, **k):
        items = a[2]
        events.append(("write_script", None))   # the early script is written
        early_row["script_state"] = "ready"
        return [i["idea_id"] for i in items if i.get("idea_id")]

    monkeypatch.setattr(intel, "continue_scripts", _continue_scripts)

    def fill(user, topic, candidate, script):
        events.append(("fill", candidate["title"]))
        if fill_raises:
            raise fill_raises
        return {"thumbnail_concept": "Two timers", "alternative_titles": ["a" * 12, "b" * 12],
                "publishing_description": "d" * 50, "production_effort": "low"}, None

    monkeypatch.setattr(intel.scripts, "fill_package", fill)
    monkeypatch.setattr(intel, "patch_saved_script", lambda iid, script, patch: events.append(
        ("patch", iid, tuple(sorted(patch)))) or True)
    return events


def test_the_first_script_is_saved_before_its_package_and_angles_are_deterministic(monkeypatch):
    events = _wire(monkeypatch)
    result = intelligence.execute_topic_run("run", "topic", {"id": "u"}, mode="complete")
    kinds = [e[0] for e in events]
    first_attach = kinds.index("attach_script")
    first_fill = kinds.index("fill")
    assert first_attach < first_fill, "script ready before any packaging call"
    # the script checkpoint is written between the save and the fill call, so a
    # resumed run never rewrites a saved script because packaging was pending
    assert ("progress", "script", "script:0") in events[first_attach:first_fill]
    assert [e[1] for e in events if e[0] == "write_script"] == [True], \
        "the one flagship script inside a run defers its packaging"
    assert scripts._package_deferred.get() is False, "reset after the run"
    assert kinds.count("set_angles") == 2 and "creator_read" in kinds
    assert kinds.count("creator_read") == 1, "creator context read once per run"
    counters = result["counters"]
    assert counters["angles_modelled"] == 0 and counters["angles_source"] == "deterministic"
    assert counters["first_script_seconds"] >= 0 and counters["first_idea_seconds"] >= 0
    for stage in ("plan", "retrieve", "demand", "cluster", "gap", "qualify", "ideate",
                  "critique", "gate", "script:0", "package:0", "angle", "validate", "save"):
        assert stage in counters["stage_seconds"], stage
    # Top-N: two qualified concepts are visible; only the strongest is scripted.
    assert [r.get("package") for r in counters["idea_progress"]] == ["ready", None]


def test_a_packaging_call_that_cannot_run_never_parks_or_fails_the_run(monkeypatch):
    events = _wire(monkeypatch, fill_raises=RemotePending("job-1"))
    result = intelligence.execute_topic_run("run", "topic", {"id": "u"}, mode="complete")
    assert result["counters"]["scripts"] == 1 and not result.get("budget_exhausted")
    rows = result["counters"]["idea_progress"]
    assert [r.get("package") for r in rows] == ["pending", None]
    assert "still pending" in rows[0]["package_error"]
    patches = [e for e in events if e[0] == "patch"]
    assert patches and all(p[2] == ("package_error",) for p in patches), \
        "the reason is written on the saved script"


def test_a_spent_youtube_quota_skips_demand_and_gap_searches(monkeypatch):
    events = _wire(monkeypatch, retrieval_counters=YOUTUBE_QUOTA)
    stored = []
    monkeypatch.setattr(intelligence, "_store_signals",
                        lambda tid, cid, signals: stored.append(list(signals)) or [])
    # The demand search starts alongside retrieval (it needs only the topic);
    # when retrieval shows YouTube failing, whatever it found is discarded.
    monkeypatch.setattr(intelligence, "_demand_signals", lambda topic: events.append(
        ("demand_search",)) or [{"fingerprint": "q1", "classification": "OBSERVED_DEMAND"}])
    result = intelligence.execute_topic_run("run", "topic", {"id": "u"}, mode="complete")
    kinds = [e[0] for e in events]
    assert "gap_search" not in kinds
    assert stored and all(s.get("fingerprint") != "q1" for s in stored[0]), \
        "a prestarted search's answer is not used after YouTube failed"
    counters = result["counters"]
    assert "youtube" in counters["demand_search_skipped"]
    assert "youtube" in counters["gap_skipped"] and counters["gap_rounds"] == 0


def test_retrieval_counters_are_merged_so_the_deadline_survives(monkeypatch):
    _wire(monkeypatch)
    result = intelligence.execute_topic_run("run", "topic", {"id": "u"}, mode="complete")
    assert result["counters"]["deadline_epoch"] and result["counters"]["budget_seconds"]


# --- the saved-script patch ---------------------------------------------------------

def test_patch_saved_script_is_one_statement_with_the_new_fingerprint(counting):
    db = counting(answer=lambda sql, p: (1,))
    script = {"hook": "h", "package_pending": ["thumbnail_concept"]}
    patch = {"thumbnail_concept": "Two timers", "package_pending": []}
    assert intelligence.patch_saved_script("idea-1", script, patch) is True
    assert db.round_trips() == 1
    sql, params, _a = db.statements[0]
    assert "video_idea_versions" in sql and "edited_fields" in sql
    assert "approved_version IS NULL" in sql
    # Any unapproved generated version: a regeneration is version 2+ and its
    # package fill must still land (the old `= 1` gate left it pending forever).
    assert "current_version >= 1" in sql and "current_version = 1" not in sql
    assert "w.version = u.current_version" in sql
    assert params["fp"] == ideas.script_fingerprint(
        {"hook": "h", "package_pending": [], "thumbnail_concept": "Two timers"})
    assert script["thumbnail_concept"] == "Two timers", "the caller's copy is updated"
    db2 = counting(answer=lambda sql, p: (0,))
    assert intelligence.patch_saved_script("idea-1", {"hook": "h"}, patch) is False
    assert db2.round_trips() == 1


def test_fill_saved_package_reports_budget_and_worker_problems_as_pending(monkeypatch):
    monkeypatch.setattr(intelligence.scripts, "fill_package", lambda *a: (_ for _ in ()).throw(
        intelligence.RunBudgetSpent("the run's execution budget ran out")))
    written = []
    monkeypatch.setattr(intelligence, "patch_saved_script",
                        lambda iid, s, p: written.append(p) or True)
    out = intelligence.fill_saved_package({"id": "u"}, {"name": "T"}, _cand(), "idea-1",
                                          {"package_pending": ["thumbnail_concept"]},
                                          enqueue=False)
    assert out["state"] == "pending" and "budget ran out" in out["error"]
    assert written == [{"package_error": out["error"]}]
    # nothing pending: nothing to call
    out = intelligence.fill_saved_package({"id": "u"}, {"name": "T"}, _cand(), "idea-1",
                                          {"hook": "h"}, enqueue=False)
    assert out == {"state": "ready", "error": None}


def test_fill_saved_package_enqueues_one_durable_job_when_the_device_is_busy(monkeypatch):
    """A busy device queues the fill instead of swallowing it; a creator's edit
    wins, so no job is queued to overwrite it."""
    from app import ideas, research_worker

    monkeypatch.setattr(intelligence.scripts, "fill_package", lambda *a: (_ for _ in ()).throw(
        intelligence.RemotePending("job-1", reason="device_busy")))
    monkeypatch.setattr(intelligence, "patch_saved_script", lambda *a: True)
    queued = []
    monkeypatch.setattr(ideas, "enqueue_package_job",
                        lambda cur, iid, uid: queued.append((iid, uid)) or "job-9")
    out = intelligence.fill_saved_package({"id": "u"}, {"name": "T"}, _cand(), "idea-1",
                                           {"package_pending": ["thumbnail_concept"]})
    assert out["state"] == "pending" and queued == [("idea-1", "u")]
    monkeypatch.setattr(intelligence, "patch_saved_script", lambda *a: False)
    monkeypatch.setattr(intelligence.scripts, "fill_package",
                        lambda *a: ({"thumbnail_concept": "t",
                                     "alternative_titles": ["a", "b"],
                                     "publishing_description": "d",
                                     "production_effort": "low"}, None))
    queued.clear()
    out = intelligence.fill_saved_package({"id": "u"}, {"name": "T"}, _cand(), "idea-1",
                                           {"package_pending": ["thumbnail_concept"]})
    assert out["state"] == "kept" and queued == []
    assert research_worker.KIND_PACKAGE.startswith("script_package.v")


def test_package_enrichment_preserves_the_narration_and_is_idempotent(monkeypatch):
    """The fill merges only packaging keys: a finished narration is never
    rewritten, and a script with nothing pending is a no-op."""
    narration = [{"beat": "b", "narration": "the spoken words", "visual": "v"}]
    script = {"hook": "h", "narrative": narration,
              "package_pending": ["thumbnail_concept", "alternative_titles"]}
    fields = {"thumbnail_concept": "A thumb", "alternative_titles": ["a", "b"],
              "publishing_description": "d", "production_effort": "low"}
    patch = intelligence.scripts.package_patch(script, fields)
    assert "narrative" not in patch and "hook" not in patch, "only packaging keys"
    assert patch["package_pending"] == [] and patch["package_error"] is None
    monkeypatch.setattr(intelligence.scripts, "fill_package", lambda *a: (fields, None))
    applied = []
    monkeypatch.setattr(intelligence, "patch_saved_script",
                        lambda iid, s, p: applied.append(p) or True)
    out = intelligence.fill_saved_package({"id": "u"}, {"name": "T"}, _cand(),
                                           "idea-1", script, enqueue=False)
    assert out["state"] == "ready" and applied == [patch]
    assert script["narrative"] == narration, "the saved script is untouched"
    # Nothing pending: no model call, no write, the same answer.
    applied.clear()
    out = intelligence.fill_saved_package({"id": "u"}, {"name": "T"}, _cand(),
                                           "idea-1", {**script, "package_pending": []},
                                           enqueue=False)
    assert out == {"state": "ready", "error": None} and applied == []


def test_quota_failure_detail_reads_as_a_hard_failure():
    detail = intelligence._failure_detail(
        urllib.error.HTTPError("https://youtube", 403, "quotaExceeded", None, None))
    assert detail["reason"] in intelligence._HARD_FAILURES


# --- 2026-12-03 critical-path pass: device calls, the plan, prompts, prestart ------

from app import ai as ai_module  # noqa: E402
from app import remote_inference  # noqa: E402
from app.config import settings  # noqa: E402

sys.path.insert(0, str(ROOT / "local"))
import worker_client  # noqa: E402


def _remote_db(monkeypatch, states, cancel=False):
    """A counting database for remote_inference: INSERT returns a job id, each
    poll answers the next state from ``states``."""
    seq = list(states)

    def answer(sql, params):
        if sql.startswith("INSERT INTO jobs"):
            return ("job-1",)
        if sql.startswith("SELECT count(*)"):
            return (0,)          # backpressure head-room
        if sql.startswith("SELECT state"):
            state = seq.pop(0) if len(seq) > 1 else seq[0]
            result = {"output": '{"ok": true}', "usage": {"completion_tokens": 3}} \
                if state == "done" else {}
            return (state, result, None, "a1", "dev", cancel)
        return None

    fake = CountingDB(answer)
    monkeypatch.setattr(remote_inference.db, "session", fake.session)
    monkeypatch.setattr(remote_inference, "_run_state", lambda run_id: (False, 1000.0))
    monkeypatch.setattr(remote_inference.time, "sleep", lambda s: None)
    later = []
    monkeypatch.setattr(remote_inference, "later",
                        lambda fn, *a, **k: later.append(fn))
    return fake, later


def test_a_model_call_polls_in_one_autocommit_statement_and_writes_events_off_path(
        monkeypatch):
    fake, later = _remote_db(monkeypatch, ["queued", "running", "running", "done"])
    from app import research_events
    monkeypatch.setattr(research_events, "emit", lambda *a, **k: pytest.fail("inline event"))
    out, usage = remote_inference.complete_json(
        "u1", "video_script", "s", "p", {"type": "object"}, wait_seconds=60, run_id="r1")
    assert out == {"ok": True} and usage == {"completion_tokens": 3}
    assert all(autocommit for _s, _p, autocommit in fake.statements), "one trip each"
    polls = [s for s, _p, _a in fake.statements if s.startswith("SELECT state")]
    assert len(polls) == 4 and all("cancel_requested" in s for s in polls), \
        "job state and the run's cancel flag in ONE statement per poll"
    assert fake.round_trips() == len(fake.statements) == 6   # head-room SELECT + enqueue + 4 polls
    # model_loading, model_running, device_lease_acquired, model_idle: queued
    # on the ordered background writer, never paid inline
    assert len(later) == 4


def test_a_cancel_seen_in_the_poll_stops_the_call(monkeypatch):
    fake, _later = _remote_db(monkeypatch, ["running"], cancel=True)
    with pytest.raises(remote_inference.RunCancelled):
        remote_inference.complete_json("u1", "video_script", "s", "p", wait_seconds=60,
                                       run_id="r1")
    assert any("state = 'failed'" in s for s, _p, _a in fake.statements), \
        "the job is failed so the device stops generating"


def test_poll_interval_defaults_to_one_second():
    assert settings.remote_worker_poll_seconds <= 1.0


def test_usage_rows_are_written_off_the_path(monkeypatch):
    queued = []
    monkeypatch.setattr(remote_inference, "later", lambda fn, *a: queued.append((fn, a)))
    monkeypatch.setattr(remote_inference, "complete_json",
                        lambda *a, **k: ({"ok": True}, {"prompt_tokens": 5}))
    from app import execution
    monkeypatch.setattr(execution, "is_remote", lambda: True)
    monkeypatch.setattr(ai_module.db, "session", lambda: pytest.fail("inline usage session"))
    result, fallback = ai_module.run_ai({"id": "u"}, "research", "video_script", "s", "p",
                                        {"type": "object"})
    assert result == {"ok": True} and fallback is False
    assert queued and queued[0][0] is ai_module._record_usage
    assert queued[0][1][0][5] == 5   # prompt tokens


def test_the_background_writer_keeps_order_and_swallows_errors():
    # Drain anything earlier tests left on the single ordered writer, so the
    # timing window below measures this test's three callbacks and not a queue
    # of someone else's bookkeeping.
    drained = threading.Event()
    remote_inference.later(drained.set)
    assert drained.wait(10), "the background writer did not run a sentinel"
    seen = []
    done = threading.Event()
    remote_inference.later(lambda: seen.append(1))
    remote_inference.later(lambda: (_ for _ in ()).throw(RuntimeError("db down")))
    remote_inference.later(lambda: seen.append(2) or done.set())
    assert done.wait(5) and seen == [1, 2]


def test_prewarm_queues_one_tiny_warm_job_and_never_raises(monkeypatch):
    def answer(sql, _params):
        # no existing warm-up, then the INSERT's RETURNING id
        return None if sql.lstrip().startswith("SELECT") else ("warm-1",)

    fake = CountingDB(answer)
    monkeypatch.setattr(remote_inference.db, "session", fake.session)
    monkeypatch.setattr(remote_inference, "_run_state", lambda run_id: (False, 1000.0))
    job = remote_inference.prewarm("u1", "topic_candidates", "qwen3.8:27b-mlx", "r1",
                                   prefix=("SYSTEM", "Channel niche: editing\n"))
    assert job == "warm-1" and len(fake.statements) == 2, \
        "one dedup SELECT then one INSERT"
    select_sql, _sel_params, _s = fake.statements[0]
    assert "payload->>'warm' = 'true'" in select_sql and "state IN" in select_sql
    sql, params, _a = fake.statements[1]
    assert "ON CONFLICT (idempotency_key) DO NOTHING" in sql
    body = json.loads(params[2])
    assert body["warm"] is True and body["model"] == "qwen3.8:27b-mlx"
    assert body["schema"] == remote_inference.WARM_SCHEMA, "an old worker answers in tokens"
    assert body["prefix"] == {"system": "SYSTEM", "prompt": "Channel niche: editing\n"}
    assert body["deadline_epoch"] - time.time() <= remote_inference.WARM_SECONDS + 1
    # a cancelled run or a database error queues nothing and raises nothing
    monkeypatch.setattr(remote_inference, "_run_state", lambda run_id: (True, 1.0))
    assert remote_inference.prewarm("u1", "topic_candidates", None, "r1") is None
    monkeypatch.setattr(remote_inference, "_run_state", lambda run_id: 1 / 0)
    assert remote_inference.prewarm("u1", "topic_candidates", None, "r1") is None


def test_prewarm_reuses_a_queued_or_running_warm_job(monkeypatch):
    """The golden period: never stack a second identical model load."""
    inserts: list[str] = []

    def answer(sql, _params):
        if sql.lstrip().startswith("SELECT"):
            return ("warm-existing",)   # already queued/running
        inserts.append(sql)
        return ("warm-new",)

    fake = CountingDB(answer)
    monkeypatch.setattr(remote_inference.db, "session", fake.session)
    monkeypatch.setattr(remote_inference, "_run_state", lambda run_id: (False, 1.0))
    assert remote_inference.prewarm("u1", "topic_candidates", "qwen3.8:27b-mlx", "r2") \
        == "warm-existing"
    assert inserts == [], "a queued warm-up is reused, not duplicated"


def test_prewarm_ideation_loads_the_ideation_model_and_only_runs_remote(monkeypatch):
    calls = []
    monkeypatch.setattr(remote_inference, "prewarm", lambda *a, **k: calls.append((a, k)))
    from app import execution
    monkeypatch.setattr(execution, "is_remote", lambda: False)
    assert intelligence._prewarm_ideation({"id": "u"}, {"name": "T"}, "r1") is None
    assert calls == []
    monkeypatch.setattr(execution, "is_remote", lambda: True)
    monkeypatch.setattr(settings, "creative_model", "qwen3.8:27b-mlx")
    intelligence._prewarm_ideation({"id": "u"}, {"name": "T"}, "r1")
    (args, kwargs), = calls
    assert args == ("u", "topic_candidates", "qwen3.8:27b-mlx", "r1")
    assert "prefix" not in kwargs, "the 27B runner does not reuse a warmed head"
    monkeypatch.setattr(settings, "prewarm_models", False)
    assert intelligence._prewarm_ideation({"id": "u"}, {"name": "T"}, "r1") is None


# --- the evidence plan ---------------------------------------------------------------

def _plan_records():
    official = _rec(
        "rss", "https://www.blackmagicdesign.com/notes/20", "DaVinci Resolve 20 notes",
        summary=("DaVinci Resolve 20 adds an AI IntelliScript tool to the edit page. "
                 "The update also moves proxy generation into the media pool menu "
                 "for every project. Subscribe to our newsletter for more updates. "
                 "It works on macOS and Windows with a free licence available. "
                 "The release is available as a free download for all users on the "
                 "official site today, with a separate studio version on sale in st"))
    video = _rec("youtube", "https://www.youtube.com/watch?v=1",
                 "Resolve 20 proxy tutorial",
                 summary="In this video I show the new proxy menu step by step for everyone.")
    bare = _rec("rss", "https://www.reddit.com/r/davinciresolve/1", "https://reddit/1",
                summary="")
    return [video, official, bare]


def test_fact_sentences_keep_complete_self_contained_statements_only():
    text = _plan_records()[1]["summary"]
    facts = scripts.fact_sentences(text)
    assert facts == [
        "DaVinci Resolve 20 adds an AI IntelliScript tool to the edit page.",
        "The update also moves proxy generation into the media pool menu for every project.",
    ], "promotion, a dangling 'It …' and the truncated tail are left out"


def test_verbatim_plan_quotes_usable_sources_with_the_runs_positional_ids():
    records = _plan_records()
    plan = scripts.verbatim_plan({"evidence_refs": [{"id": "e2"}]}, records)
    assert [f["source_ids"] for f in plan["facts"]] == [["e2"], ["e2"]]
    assert all(f["status"] == "SUPPORTED" and f["certainty"] == "CONFIRMED"
               for f in plan["facts"])
    assert plan["usable_sources"] == 1, "a video and a bare link are not sources"
    assert plan["unquoted_sources"] == []
    assert scripts.verbatim_plan_is_enough(plan), "every usable source was quoted"
    # nothing a fact may come from: the plan is (honestly) empty and complete
    empty = scripts.verbatim_plan({}, [records[0], records[2]])
    assert empty["facts"] == [] and scripts.verbatim_plan_is_enough(empty)


def test_script_plan_skips_the_model_call_when_the_sources_are_quoted(monkeypatch):
    monkeypatch.setattr(intelligence.claim_plan, "plan_evidence",
                        lambda *a, **k: pytest.fail("model plan called"))
    plan, fallback = intelligence.script_plan({"id": "u"}, {"name": "T"},
                                              {"title": "t"}, _plan_records())
    assert fallback is False and len(plan["facts"]) == 2
    assert plan["plan_source"] == scripts.VERBATIM_PLAN_VERSION


def test_script_plan_asks_the_model_about_usable_sources_only(monkeypatch):
    records = _plan_records()
    # a source with text but no quotable sentence: the model is asked about it
    records.append(_rec("gdelt", "https://news.example.com/a", "Resolve 20 review",
                        summary="resolve 20 review roundup proxies colour page fusion " * 2))
    seen = {}

    def plan_evidence(user, topic, candidate, recs, creator=None):
        seen["titles"] = [r["title"] for r in recs]
        return {"facts": [
            {"text": "Resolve 20 review roundup covers proxies and the colour page.",
             "source_ids": ["e2"], "certainty": "CONFIRMED"},
            {"text": "A fact citing an id that was never shown.",
             "source_ids": ["e9"], "certainty": "CONFIRMED"}]}, False

    monkeypatch.setattr(intelligence.claim_plan, "plan_evidence", plan_evidence)
    plan, fallback = intelligence.script_plan({"id": "u"}, {"name": "T"}, {"title": "t"},
                                              records)
    assert fallback is False
    assert seen["titles"] == ["DaVinci Resolve 20 notes", "Resolve 20 review"], \
        "only sources a fact may come from: no video, no bare link"
    by_text = {f["text"]: f for f in plan["facts"]}
    model_fact = by_text["Resolve 20 review roundup covers proxies and the colour page."]
    assert model_fact["source_ids"] == ["e4"], "the model's e2 is the run's e4"
    assert model_fact["status"] == "SUPPORTED"
    assert "A fact citing an id that was never shown." not in by_text
    assert plan["plan_source"] == "verbatim+model" and len(plan["facts"]) == 3


def test_script_plan_model_mode_is_the_single_whole_pack_call(monkeypatch):
    calls = []
    monkeypatch.setattr(intelligence.claim_plan, "plan_evidence",
                        lambda u, t, c, recs, cr=None: calls.append(len(recs))
                        or ({"facts": []}, False))
    monkeypatch.setattr(settings, "script_plan_mode", "model")
    intelligence.script_plan({"id": "u"}, {"name": "T"}, {"title": "t"}, _plan_records())
    assert calls == [3]


# --- outline and narration share their prompt head ------------------------------

def test_narration_opens_with_the_outline_calls_system_prompt_and_context(monkeypatch):
    prompts = []

    def fake(user, page, kind, system, prompt, schema, model=None, durable=False):
        prompts.append((kind, system, prompt))
        if kind == "video_script":
            return _outline(), False
        if kind == "video_script_part":
            asked = [int(n) for n in re.search(r"WRITE NOW beats ([0-9, ]+)\.", prompt)
                     .group(1).split(",")]
            sentence = "The proxy menu in this release now sits under media pool options."
            return {"beats": [{"beat": f"Beat {n - 1}", "sentences": [sentence] * 12}
                              for n in asked]}, False
        return None, True

    monkeypatch.setattr(scripts, "run_ai", fake)
    monkeypatch.setattr(settings, "script_shared_prefix", True)
    records = [_rec("rss", "https://www.blackmagicdesign.com/notes/1", "Resolve 20 notes")]
    plan = {"facts": [{"text": "Resolve 20 moves the proxy menu.", "source_ids": ["e1"],
                       "status": "SUPPORTED", "certainty": "CONFIRMED"}]}
    script, error = scripts.generate_full_script({"id": "u"}, {"name": "T"}, _cand(),
                                                 records, None, plan, defer_package=True)
    assert error is None, error
    (_k, outline_system, outline_prompt), *parts = prompts
    context = outline_prompt[: outline_prompt.index(scripts.OUTLINE_INSTRUCTION)]
    assert parts and all(k == "video_script_part" for k, _s, _p in parts)
    for _k, system, prompt in parts:
        assert system == outline_system == scripts.SYSTEM
        assert prompt.startswith(context), "the device's prompt cache serves this head"
        assert "Resolve 20 moves the proxy menu." in context
        assert scripts.NARRATION_SYSTEM in prompt, "the narration rules still apply"


def test_without_the_shared_prefix_the_narration_prompt_is_unchanged(monkeypatch):
    # The legacy (non-compact) packet; the compact one is covered in
    # test_script_reliability.py.
    monkeypatch.setenv("SCRIPT_COMPACT_PROMPT", "0")
    outline = _outline()
    beats = [dict(b) for b in outline["beats"]]
    system, prompt = scripts.narration_request(
        {"name": "T", "language": "en"}, _cand(), outline, beats, [0, 1, 2], 10,
        [{"id": "f1", "text": "x"}], None, None)
    assert system == scripts.NARRATION_SYSTEM
    assert prompt.startswith(f"Title: {_cand()['title']}\nAudience: editors\nAngle: a\n"
                             "Language: en\nOpening line (already written): ")
    assert 'Validated facts: [{"id": "f1", "text": "x"}]\n\nPlan of the whole video:' in prompt


# --- pre-ideation: what does not need retrieval starts with it -------------------

def test_gap_followups_are_skipped_when_the_pack_already_has_enough_videos(monkeypatch):
    monkeypatch.setattr(gaps, "followup_sources", lambda: ["youtube"])
    monkeypatch.setattr(gaps, "run_rounds", lambda *a, **k: pytest.fail("searched"))
    videos = [_rec("youtube", f"https://www.youtube.com/watch?v={i}", f"Clip {i}")
              for i in range(intelligence.GAP_AUDIENCE_ENOUGH)]
    out, trace = intelligence._bounded_gap({"name": "T"}, videos, [], "run",
                                           {"id": "u"}, None, {})
    assert out is videos and "audience videos" in trace[0]["skipped"]
    # fewer videos, or a source that can add facts: the follow-up still runs
    assert intelligence.audience_saturated(videos[:2], ["youtube"]) is None
    assert intelligence.audience_saturated(videos, ["gdelt"]) is None


def test_demand_search_and_warm_up_start_while_retrieval_runs(monkeypatch):
    events = _wire(monkeypatch)
    started = threading.Event()
    monkeypatch.setattr(intelligence, "_demand_signals",
                        lambda topic: started.set() or events.append(("demand_search",)) or [])
    monkeypatch.setattr(intelligence, "_prewarm_ideation",
                        lambda *a, **k: events.append(("prewarm",)))
    original = intelligence.collect_evidence

    def retrieval(topic, plan, **k):
        assert started.wait(5), "the demand search did not start alongside retrieval"
        events.append(("retrieved",))
        return original(topic, plan, **k)

    monkeypatch.setattr(intelligence, "collect_evidence", retrieval)
    intelligence.execute_topic_run("run", "topic", {"id": "u"}, mode="complete")
    kinds = [e[0] for e in events]
    assert kinds.index("demand_search") < kinds.index("retrieved")
    assert kinds.count("demand_search") == 1, "not asked again at the demand stage"
    assert "prewarm" in kinds


# --- the device client ----------------------------------------------------------------

def test_an_idle_worker_polls_fast_right_after_a_job():
    now = 1000.0
    assert worker_client.idle_delay(3.0, None, now) == 3.0
    assert worker_client.idle_delay(3.0, now - 5, now) == worker_client.HOT_POLL_SECONDS
    assert worker_client.idle_delay(
        3.0, now - worker_client.HOT_WINDOW_SECONDS - 1, now) == 3.0


def test_progress_does_not_delay_the_model(monkeypatch):
    order = []
    release = threading.Event()
    monkeypatch.setattr(worker_client, "_get_json",
                        lambda url, timeout=4: {"models": [{"name": "qwen2.5-coder:14b"}]})
    monkeypatch.setattr(worker_client, "_report_now", lambda *a: None)
    monkeypatch.setattr(worker_client, "renew", lambda *a: {})
    monkeypatch.setattr(worker_client, "stream_update", lambda *a, **k: {})
    monkeypatch.setattr(worker_client, "progress",
                        lambda *a: release.wait(2) or order.append("progress"))
    monkeypatch.setattr(worker_client, "local_inference",
                        lambda *a, **k: order.append("infer") or ("{}", {}))
    monkeypatch.setattr(worker_client, "complete",
                        lambda *a: release.set() or {"id": "j1", "status": "done"})
    worker_client._run_job("http://api", "tok", {
        "id": "j1", "attempt_id": "a1", "capability": "TEXT_INFERENCE",
        "payload": {"model": "qwen2.5-coder:14b", "system": "s", "prompt": "p"}}, None)
    assert order[0] == "infer", "the model started before the progress round trip ended"


def test_a_warm_job_only_loads_the_model_and_answers_the_tiny_contract(monkeypatch):
    calls = []
    monkeypatch.setattr(worker_client, "_get_json",
                        lambda url, timeout=4: {"models": [{"name": "qwen3.8:27b-mlx"}]})
    monkeypatch.setattr(worker_client, "_report_now", lambda *a: None)
    monkeypatch.setattr(worker_client, "local_inference",
                        lambda *a, **k: pytest.fail("a warm-up never generates"))
    monkeypatch.setattr(worker_client, "warm_model",
                        lambda model, prefix=None, timeout=120: calls.append(
                            (model, prefix)) or {"load_ms": 7700, "warm": True})
    monkeypatch.setattr(worker_client, "complete",
                        lambda api, tok, job, att, key, result: calls.append(result)
                        or {"id": job, "status": "done"})
    # Memory-pressure admission is a different feature (test_mem_pressure_
    # scheduling); this test is about the warm contract and must not depend on
    # the machine happening to be under pressure.
    monkeypatch.setattr(worker_client, "local_defer_heavy_admission", lambda: False)
    worker_client._run_job("http://api", "tok", {
        "id": "w1", "attempt_id": "a1", "capability": "TEXT_INFERENCE",
        "payload": {"model": "qwen3.8:27b-mlx", "warm": True,
                    "prefix": {"system": "S", "prompt": "Channel niche: x\n"},
                    "deadline_epoch": time.time() + 120}}, None)
    assert calls[0] == ("qwen3.8:27b-mlx", {"system": "S", "prompt": "Channel niche: x\n"})
    assert calls[1]["output"] == '{"ok": true}' and calls[1]["usage"]["warm"] is True


def test_warm_model_with_a_prefix_evaluates_it_and_generates_one_token(monkeypatch):
    sent = []
    monkeypatch.setattr(worker_client, "_post_chat",
                        lambda body, timeout: sent.append(body) or {"load_duration": 5})
    usage = worker_client.warm_model("m", {"system": "S", "prompt": "head"})
    body, = sent
    assert body["messages"] == [{"role": "system", "content": "S"},
                                {"role": "user", "content": "head"}]
    assert body["options"]["num_predict"] == 1 and "format" not in body
    assert usage["warm"] is True


# --- the first idea while the model is still writing ------------------------------

def test_partial_candidates_returns_only_finished_objects():
    text = ('{"candidates": [{"title": "A", "source_ids": ["e1"]}, '
            '{"title": "B", "nested": {"x": [1, 2]}}, {"title": "C", "ho')
    assert intelligence.partial_candidates(text) == [
        {"title": "A", "source_ids": ["e1"]}, {"title": "B", "nested": {"x": [1, 2]}}]
    assert intelligence.partial_candidates('{"candid') == []
    assert intelligence.partial_candidates("") == []


def test_partial_output_reaches_the_reader_while_the_device_writes(monkeypatch):
    seen = []
    seq = [("running", {"live": {"text": '{"candidates": [', "chars": 16}}),
           ("running", {"live": {"text": '{"candidates": [{"t": 1}', "chars": 24}}),
           ("running", {"live": {"text": 'tail only', "chars": 9000}}),   # head cut off
           ("done", {"output": '{"candidates": []}'})]

    def answer(sql, params):
        if sql.startswith("INSERT INTO jobs"):
            return ("job-1",)
        if sql.startswith("SELECT count(*)"):
            return (0,)
        state, result = seq.pop(0) if len(seq) > 1 else seq[0]
        return (state, result, None, "a1", "dev", False)

    fake = CountingDB(answer)
    monkeypatch.setattr(remote_inference.db, "session", fake.session)
    monkeypatch.setattr(remote_inference, "_run_state", lambda run_id: (False, 1.0))
    monkeypatch.setattr(remote_inference.time, "sleep", lambda s: None)
    monkeypatch.setattr(remote_inference, "later", lambda *a, **k: None)
    remote_inference.complete_json("u1", "topic_candidates", "s", "p", wait_seconds=60,
                                   run_id="r1", on_partial=seen.append)
    assert seen == ['{"candidates": [', '{"candidates": [{"t": 1}'], \
        "new text only, never a tail without its head"


def test_run_ai_hands_partial_output_to_the_runs_reader_with_the_call_kind(monkeypatch):
    from app import execution
    monkeypatch.setattr(execution, "is_remote", lambda: True)
    monkeypatch.setattr(remote_inference, "later", lambda *a, **k: None)

    def complete(user_id, kind, system, prompt, schema=None, on_partial=None, **k):
        on_partial('{"candidates": [')
        return {"candidates": []}, {}

    monkeypatch.setattr(remote_inference, "complete_json", complete)
    got = []
    token = ai_module.set_partial_callback(lambda kind, text: got.append((kind, text)))
    try:
        ai_module.run_ai({"id": "u"}, "topics", "topic_candidates", "s", "p", {})
    finally:
        ai_module.reset_partial_callback(token)
    assert got == [("topic_candidates", '{"candidates": [')]


def test_the_first_qualified_idea_is_saved_before_ideation_ends_and_scripted_first(
        monkeypatch):
    events = _wire(monkeypatch)
    from app import ai as ai_ctx
    finished = [dict(_cand(), title=f"Resolve 20 proxy test number {i}", angle="a" * 30,
                     editorial={"score": 90 - i}, qualification={"gates": []},
                     rules_applied=[], creative_defects=[]) for i in range(2)]
    # the reader's gates are tested on their own; here the second-ranked
    # concept is the one that finished first in the stream
    monkeypatch.setattr(intelligence, "early_qualified",
                        lambda shaped, *a, **k: dict(finished[1]))

    def ideate(*a, **k):
        reader = ai_ctx._on_partial.get()
        reader("topic_candidates", '{"candidates": [{"title": "x"}, {"tit')
        events.append(("ideation_finished",))
        return {"candidates": [dict(c) for c in finished], "rejected": [],
                "stats": {"generated": 2, "rounds": 1, "rejected_generic": 0,
                          "rejected_duplicate": 0, "rejected_already_covered": 0,
                          "rejected_gates": 0}, "fallback": False}

    monkeypatch.setattr(intelligence, "ideate", ideate)
    result = intelligence.execute_topic_run("run", "topic", {"id": "u"}, mode="complete")
    kinds = [e[0] for e in events]
    assert kinds.index("save_concept") < kinds.index("ideation_finished")
    counters = result["counters"]
    assert counters["first_idea_early"] is True
    assert counters["first_idea_seconds"] <= counters["stage_seconds"]["ideate"] + 1
    writes = [e for e in events if e[0] == "write_script"]
    assert len(writes) == 1, "script-first writes one flagship"
    assert result["candidates"][0]["title"] == "Resolve 20 proxy test number 1", \
        "the idea already shown is scripted first"


def test_early_first_keeps_the_published_idea_even_if_the_reply_lost_it():
    early = {"fingerprint": scripts.idea_fingerprint("t", "Early", "a"), "topic_id": "t",
             "candidate": {"title": "Early", "angle": "a"}}
    later = [{"title": "Other", "angle": "b"}, {"title": "Early", "angle": "a", "x": 1}]
    assert [c["title"] for c in intelligence._early_first(later, early)] == ["Early", "Other"]
    assert intelligence._early_first(later, early)[0].get("x") == 1, "the finished copy wins"
    assert intelligence._early_first([later[0]], early)[0] == early["candidate"]
    assert intelligence._early_first(later, None) == later


def test_kickoff_early_script_starts_background_continuation(monkeypatch):
    calls = []
    monkeypatch.setattr(intelligence.settings, "creative_critique", False)
    monkeypatch.setattr(intelligence.ideas, "continuing_ids", lambda: [])
    monkeypatch.setattr(intelligence.ideas, "get_idea",
                        lambda iid: {"id": iid, "script_state": "generating"})
    monkeypatch.setattr(
        intelligence, "continue_scripts",
        lambda *a, **k: calls.append({"args": a, "kwargs": k}) or ["idea-1"])
    counters = {}
    early = {"idea_id": "idea-1", "candidate": {"title": "T", "angle": "a"}}
    assert intelligence.kickoff_early_script(
        {"id": "u"}, {"id": "t", "name": "T"}, early, [],
        creator=None, run_id="run-1", counters=counters) is True
    assert counters["early_script_started"] is True
    assert counters["early_script_idea_id"] == "idea-1"
    assert calls and calls[0]["kwargs"].get("background") is True
    # No early idea → no kickoff
    assert intelligence.kickoff_early_script(
        {"id": "u"}, {"id": "t"}, {}, [],
        creator=None, run_id="run-1", counters={}) is False


def test_await_early_script_returns_when_ready(monkeypatch):
    states = iter([
        {"script_state": "generating"},
        {"script_state": "generating"},
        {"script_state": "ready"},
    ])
    monkeypatch.setattr(intelligence.ideas, "get_idea",
                        lambda iid: next(states))
    monkeypatch.setattr(intelligence.time, "sleep", lambda *_: None)
    assert intelligence.await_early_script("idea-1", timeout=5, poll=0.01) == "ready"


def test_early_gates_are_the_finished_replys_gates(monkeypatch):
    from app import platform_rules
    monkeypatch.setattr(platform_rules, "applicable_versions", lambda **k: [])
    records = _evidence()
    labelled = intelligence.ideation_evidence(records)
    generic = {"title": "A Guide to DaVinci Resolve",
               "hook": "Resolve matters a lot to everyone.",
               "angle": "general overview", "source_ids": [labelled[0]["id"]]}
    shaped = intelligence.shape_candidates([generic], labelled)
    assert shaped and shaped[0]["evidence_refs"][0]["id"] == labelled[0]["id"]
    assert intelligence.early_qualified(shaped, records, [], None, [], {}, {"name": "T"}) \
        is None, "a concept the finished reply would reject is never published early"
    # and the verdict matches ideate's own pipeline on the same reply
    kept, rejected = intelligence.explain_quality(shaped)
    assert not kept and rejected
