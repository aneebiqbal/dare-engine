"""Daily channel intelligence pipeline: bounded, resumable, never padded.
Hermetic: the database, the queue and the research runs are all faked."""
import contextlib
import datetime
import json
import pathlib
import sys

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "api"))
sys.path.insert(0, str(ROOT / "shared"))

from fastapi import HTTPException  # noqa: E402

from app import channel_context, daily_pipeline as dp  # noqa: E402
from app import golden_time, research_worker as rw  # noqa: E402

NOW = datetime.datetime(2026, 12, 3, 12, 0, tzinfo=datetime.timezone.utc)


# --- schedule, quiet hours, settings -------------------------------------------------

def test_quiet_hours_wrap_past_midnight():
    assert dp.in_quiet_hours(23, 22, 7) and dp.in_quiet_hours(3, 22, 7)
    assert not dp.in_quiet_hours(7, 22, 7) and not dp.in_quiet_hours(12, 22, 7)
    assert dp.in_quiet_hours(13, 12, 14) and not dp.in_quiet_hours(14, 12, 14)
    assert not dp.in_quiet_hours(3, None, 7) and not dp.in_quiet_hours(3, 5, 5)


def test_is_due_respects_opt_in_hour_timezone_quiet_hours_and_once_a_day():
    base = {**dp.DEFAULTS, "enabled": True, "run_hour": 9, "timezone": "Asia/Tokyo"}
    # 12:00 UTC is 21:00 in Tokyo: past 09:00.
    assert dp.is_due(base, False, NOW) == (True, "due")
    assert dp.is_due({**base, "enabled": False}, False, NOW)[0] is False
    assert dp.is_due(base, True, NOW) == (False, "today's pipeline already ran")
    assert dp.is_due({**base, "run_hour": 22}, False, NOW)[0] is False
    quiet = dp.is_due({**base, "quiet_start": 20, "quiet_end": 6}, False, NOW)
    assert quiet == (False, "inside the channel's quiet hours")


def test_settings_are_validated_never_silently_clamped():
    out = dp.clean_settings({"enabled": True, "max_ideas": 4, "timezone": "Europe/London",
                             "quiet_start": "22", "quiet_end": ""})
    assert out["enabled"] and out["max_ideas"] == 4 and out["quiet_start"] == 22
    assert out["quiet_end"] is None and out["deadline_minutes"] == 15
    for bad in ({"max_ideas": 9}, {"max_ideas": 6}, {"max_ideas": 2},
                {"deadline_minutes": 120},
                {"deadline_minutes": 5},  # cannot fit one MIN_RUN_SECONDS topic run
                {"timezone": "Mars/Base"}, {"quiet_start": 30}, {"run_hour": "x"}):
        with pytest.raises(HTTPException):
            dp.clean_settings(bad)
    # The smallest allowed deadline leaves room for the run it must start.
    assert dp.LIMITS["deadline_minutes"][0] * 60 > dp.MIN_RUN_SECONDS
    assert dp.clean_settings({"deadline_minutes": 6})["deadline_minutes"] == 6


# --- auditing interests ----------------------------------------------------------------

def _interest(i, **kw):
    return {"id": f"i{i}", "label": f"Topic {i}", "status": "active", "topic_id": f"t{i}",
            "last_researched_at": None, **kw}


def test_interest_audit_prefers_unresearched_reuses_today_and_honours_the_limit():
    old = (NOW - datetime.timedelta(days=5)).isoformat()
    fresh = (NOW - datetime.timedelta(hours=5)).isoformat()
    interests = [_interest(1, last_researched_at=fresh), _interest(2, last_researched_at=old),
                 _interest(3), _interest(4, status="paused"),
                 _interest(5, last_researched_at=old), _interest(6, last_researched_at=fresh)]
    stats = {"i5": {"rejected": 6, "approved": 0},
             "i6": {"run_today": {"id": "run-6", "status": "done"}}}
    out = dp.assess_interests(interests, stats, limit=3, now=NOW)
    by = {a["interest_id"]: a for a in out}
    assert by["i6"]["verdict"] == "reuse" and by["i6"]["run_id"] == "run-6"
    assert by["i3"]["verdict"] == "research" and by["i3"]["reason"] == "never researched"
    assert by["i2"]["verdict"] == "research"
    assert by["i4"]["verdict"] == "skip" and by["i4"]["reason"] == "paused"
    # Over the limit: the freshly researched and the mostly-rejected interests wait.
    assert by["i1"]["verdict"] == "skip" and "limit of 3" in by["i1"]["reason"]
    assert by["i5"]["verdict"] == "skip" and "rejected 6" in by["i5"]["reason"]
    assert sum(a["verdict"] in ("research", "reuse") for a in out) == 3
    assert all(a["reason"] for a in out)


def test_a_new_interest_is_researched_before_reusing_todays_results():
    """A channel that adds a topic after a research day must still research it:
    reusing today's finished runs must not fill the whole slate and skip the
    interest that has never been researched."""
    interests = [_interest(1), _interest(2), _interest(3), _interest(4)]
    stats = {f"i{n}": {"run_today": {"id": f"run-{n}", "status": "done"}}
             for n in (1, 2, 3)}
    out = dp.assess_interests(interests, stats, limit=3, now=NOW)
    by = {a["interest_id"]: a for a in out}
    assert by["i4"]["verdict"] == "research" and by["i4"]["reason"] == "never researched"
    assert sum(a["verdict"] == "reuse" for a in out) == 2
    assert sum(a["verdict"] == "research" for a in out) == 1


# --- selecting ideas ---------------------------------------------------------------------

def _idea(n, title, interest="i1", **kw):
    return {"id": f"d{n}", "title": title, "angle": kw.pop("angle", ""), "status": "candidate",
            "verdict": "VIABLE", "score": 60 - n, "evidence": 3, "gates": [],
            "editorial_rejected": False, "interest_id": interest, **kw}


def test_selection_keeps_only_qualified_differentiated_ideas_and_never_pads():
    candidates = [
        _idea(1, "How index fund fees eat your returns"),
        _idea(2, "How index fund fees eat returns"),                 # near-duplicate of 1
        _idea(3, "Pension auto-enrolment explained", evidence=0),    # no evidence
        _idea(4, "ISA allowance changes in April", interest="i2"),
        _idea(5, "Ten money apps", verdict="WEAK", interest="i2"),
        _idea(6, "Bond ladders for beginners", gates=["too_short"], interest="i3"),
        _idea(7, "Why your bank pays so little interest", interest="i3", status="rejected"),
        _idea(8, "Get rich with crypto quickly", interest="i3"),     # creator rejected it before
    ]
    prior = [{"title": "Get rich with crypto quickly"}]
    picked, dropped = dp.select_ideas(candidates, prior, limit=5)
    assert [p["id"] for p in picked] == ["d1", "d4"]                  # two qualified: two reported
    reasons = {d["idea_id"]: d["reason"] for d in dropped}
    assert reasons["d2"].startswith("repeats") and reasons["d8"].startswith("repeats")
    assert reasons["d3"] == "no evidence attached" and "WEAK" in reasons["d5"]
    assert "too_short" in reasons["d6"] and reasons["d7"] == "already rejected"


def test_selection_spreads_interests_and_caps_at_the_limit():
    titles = ["Alpha budgeting rules", "Bravo savings accounts", "Charlie pension drawdown",
              "Delta mortgage overpayments", "Echo emergency funds", "Foxtrot credit scores",
              "Golf student loans"]
    candidates = [_idea(i, t, interest="i1" if i < 4 else f"i{i}") for i, t in enumerate(titles)]
    picked, dropped = dp.select_ideas(candidates, [], limit=4)
    assert len(picked) == 4
    assert sum(p["interest_id"] == "i1" for p in picked) == 2       # at most two per interest
    assert any("ranked below" in d["reason"] for d in dropped)


def test_selection_refuses_an_unrepaired_off_channel_subject():
    """Mission 031.1: a relevance defect is repairable, but an edition may not
    ship it. The two Game Awards ideas the previous edition admitted to a
    developer-productivity channel are exactly this case; a "rescued"
    exploratory idea stays visible on Today and is still never selected."""
    off = _idea(1, "Game Awards 2026: every winner", interest="i1",
                qualification={"gates": [], "repairable": ["off_channel_subject"]})
    rescued = _idea(2, "Game Awards: the snub nobody expected", interest="i1",
                    qualification={"gates": [],
                                   "deferred_reasons": ["rescued_gate:off_channel_subject"]})
    on_channel = _idea(3, "Why your AI agent keeps hallucinating tool calls", interest="i2",
                       qualification={"gates": [], "repairable": []})
    picked, dropped = dp.select_ideas([off, rescued, on_channel], [], limit=5)
    assert [p["id"] for p in picked] == ["d3"]
    reasons = {d["idea_id"]: d["reason"] for d in dropped}
    assert reasons["d1"] == "off-channel subject is unresolved"
    assert reasons["d2"] == "off-channel subject is unresolved"


def test_selection_refuses_a_concept_a_viewer_would_not_watch():
    """Mission 031.1: the edition may not ship an explanation or a tutorial that
    the deterministic viewer critic already rejected."""
    unwatchable = _idea(1, "How to Configure OAuth2 in an Agent", interest="i1",
                        qualification={
                            "gates": [], "repairable": [],
                            "creative_quality": {"viewer_critic": {
                                "watchable": False, "critical": ["payoff"]}}})
    watchable = _idea(2, "The hidden tab that changes how you debug", interest="i2",
                      qualification={
                          "gates": [], "repairable": [],
                          "creative_quality": {"viewer_critic": {
                              "watchable": True, "critical": []}}})
    picked, dropped = dp.select_ideas([unwatchable, watchable], [], limit=3)
    assert [p["id"] for p in picked] == ["d2"]
    assert any(d["idea_id"] == "d1" and d["reason"].startswith("a viewer would not")
               for d in dropped)


def test_selection_spreads_creative_mechanisms_not_just_interests():
    """Mission 031.1 §6: five variations of one mechanism are one video. Two
    interests can both ask the same question with the same act."""
    def idea(n, title, interest, mechanism):
        return _idea(n, title, interest=interest,
                     concept={"premise": f"{title} — a specific premise.",
                              "demonstration": "Run the same prompt on screen.",
                              "mechanism": mechanism},
                     qualification={"gates": [], "repairable": []})
    candidates = [
        idea(1, "The local model that only runs when the terminal is visible", "i1", "myth_testing"),
        idea(2, "Why the free tier quietly stops after one request", "i2", "myth_testing"),
        idea(3, "A shortcut that deletes the project instead of the layer", "i3", "myth_testing"),
        idea(4, "The hidden camera setting that doubles export quality", "i4", "hidden_discovery"),
    ]
    picked, dropped = dp.select_ideas(candidates, [], limit=3)
    mechanisms = [p["concept"]["mechanism"] for p in picked]
    assert mechanisms.count("myth_testing") <= 2
    assert mechanisms == ["myth_testing", "myth_testing", "hidden_discovery"]
    assert any("same interest or mechanism" in d["reason"] for d in dropped)


# --- the job ----------------------------------------------------------------------------

class _World:
    """The report row, the queue and the research runs the pipeline sees."""

    def __init__(self, monkeypatch, *, deadline=NOW + datetime.timedelta(minutes=15),
                 settings=None, audit_states=("queued", "done")):
        self.rep = {"id": "rep1", "channel_id": "c1", "user_id": "u1", "report_date": NOW.date(),
                    "trigger": "manual", "state": "queued", "stage": "context", "detail": None,
                    "job_id": "job1", "cancel_requested": False,
                    "checkpoint": {"stage": "context",
                                   "settings": {**dp.DEFAULTS, **(settings or {})}},
                    "report": {}, "error": None, "deadline_at": deadline.isoformat(),
                    "created_at": NOW.isoformat(), "started_at": None, "finished_at": None}
        self.runs = {}              # run_id -> status
        self.delivered = {}         # run_id -> finalization marker
        self.started = []           # (topic_id, force)
        self.cancelled = []
        self.saves = 0
        self.audits = list(audit_states)
        self.ideas = []
        mp = monkeypatch
        mp.setattr(dp, "_now", lambda: NOW)
        mp.setattr(dp, "load_report", lambda rid: json.loads(json.dumps(self.rep, default=str)))
        mp.setattr(dp, "_save", self._save)
        mp.setattr(channel_context, "sync_memory", lambda c: 0)
        mp.setattr(channel_context, "start_audit",
                   lambda user, c, trigger: {"state": "queued", "job_id": "aj"})
        mp.setattr(channel_context, "_channel_row", lambda u, c: {"context_version": 7})
        mp.setattr(channel_context, "audit_state",
                   lambda c, row: {"state": self.audits.pop(0) if len(self.audits) > 1
                                   else self.audits[0], "model": "ok"})
        mp.setattr(dp, "_interests", lambda c: [_interest(1), _interest(2), _interest(3)])
        mp.setattr(dp, "_interest_stats", lambda c, i: {})
        mp.setattr(dp, "_run_states", lambda ids: {
            i: {"status": self.runs[i], "ideas": 1,
                "delivered": self.delivered.get(i, self.runs[i] not in dp._LIVE_RUN)}
            for i in ids if i in self.runs})
        mp.setattr(dp, "_queued_research_jobs", lambda: 0)
        mp.setattr(dp, "_runs_started_today", lambda c, d: sum(
            1 for r in self.rep["checkpoint"].get("runs") or [] if r.get("started_by_pipeline")))
        mp.setattr(dp, "_start_one", self._start_one)
        mp.setattr(dp, "_candidate_ideas", lambda c, run_ids, m: [
            i for i in self.ideas if i["run_id"] in run_ids])
        mp.setattr(dp, "_prior_ideas", lambda c, exclude: [])
        mp.setattr(rw, "CONCURRENCY", 1)
        from app import intelligence

        def cancel(run_id, user):
            self.cancelled.append(run_id)
            self.runs[run_id] = "cancelled"
        mp.setattr(intelligence, "cancel_topic_run", cancel)

    def _save(self, rep, **changes):
        rep.update(changes)
        if self.rep["state"] in dp.FINAL or self.rep.get("cancel_requested"):
            return False
        self.saves += 1
        self.rep = json.loads(json.dumps(rep, default=str))
        return True

    def _start_one(self, rep, slot, user):
        run_id = f"run-{slot['interest_id']}"
        self.started.append(slot["interest_id"])
        self.runs[run_id] = "running"
        slot.update(run_id=run_id, topic_id=f"t{slot['interest_id'][1:]}", status="running",
                    started_by_pipeline=True)

    def step(self):
        return dp.execute_job("job1", {"report_id": "rep1"})


def test_pipeline_runs_end_to_end_one_topic_at_a_time_and_reports(monkeypatch):
    w = _World(monkeypatch)
    assert w.step() == "park"                       # the context audit is still queued
    assert w.rep["checkpoint"]["stage"] == "await_context" and not w.started
    assert w.step() == "park"                       # audit done; first topic run started
    assert w.rep["checkpoint"]["audit"]["version"] == 7
    assert w.started == ["i1"]                      # parallel = min(2, CONCURRENCY=1)
    assert w.step() == "park" and w.started == ["i1"]   # still running: nothing new
    w.runs["run-i1"] = "done"
    assert w.step() == "park" and w.started == ["i1", "i2"]
    w.runs["run-i2"] = "budget_exhausted"
    w.step()
    w.runs["run-i3"] = "done"
    w.ideas = [_idea(1, "How index fund fees eat your returns", run_id="run-i1"),
               _idea(2, "ISA allowance changes in April", interest="i2", run_id="run-i2"),
               _idea(3, "Pension drawdown mistakes", interest="i3", run_id="run-i3"),
               _idea(4, "Bond ladders", interest="i3", run_id="run-i3", evidence=0)]
    assert w.step() == "done"
    assert w.rep["state"] == "done"
    report = w.rep["report"]
    assert [i["idea_id"] for i in report["ideas"]] == ["d1", "d2", "d3"]
    assert report["ideas"][0]["interest"] == "Topic 1"
    assert report["dropped"][0]["reason"] == "no evidence attached"
    assert report["limits"]["parallel"] == 1 and report["context"]["state"] == "done"
    assert w.step() == "done" and len(w.started) == 3   # a late claim changes nothing


def test_pipeline_waits_for_a_terminal_run_that_has_not_delivered(monkeypatch):
    """Mission 031.3: a terminal status is not finalization. A budget stop used
    to write `budget_exhausted` before it delivered the model's concepts, so the
    pipeline selected 0 candidates and a human had to re-select."""
    w = _World(monkeypatch, audit_states=("done",))
    monkeypatch.setattr(dp, "_interests", lambda c: [_interest(1)])
    w.step()
    w.step()
    assert w.started == ["i1"]
    w.runs["run-i1"] = "budget_exhausted"      # terminal, but not finalized
    w.delivered["run-i1"] = False
    assert w.step() == "park"                  # must not select before delivery
    assert w.rep["checkpoint"]["stage"] == "research"
    w.delivered["run-i1"] = True
    w.ideas = [_idea(1, "How index fund fees eat your returns", run_id="run-i1")]
    assert w.step() == "done"
    assert [i["idea_id"] for i in w.rep["report"]["ideas"]] == ["d1"]


def test_selection_recovers_a_late_device_reply_first(monkeypatch):
    """A reply that finished on the device after the run ended is recovered into
    an idea before the pipeline selects, not after the report is written."""
    w = _World(monkeypatch, audit_states=("done",))
    monkeypatch.setattr(dp, "_interests", lambda c: [_interest(1)])
    w.step()
    w.step()
    w.runs["run-i1"] = "budget_exhausted"
    w.delivered["run-i1"] = True
    from app import intelligence, response_recovery

    monkeypatch.setattr(intelligence, "reconcile_runs", lambda ids: 0)

    def late_reply(limit=20):
        w.ideas = [_idea(1, "The idea the device replied with after the run ended",
                        run_id="run-i1")]
        return {"recovered": 1, "ideas": 1}

    monkeypatch.setattr(response_recovery, "sweep", late_reply)
    assert w.step() == "done"
    assert [i["title"] for i in w.rep["report"]["ideas"]] == [
        "The idea the device replied with after the run ended"]


def test_pipeline_resume_never_starts_the_same_topic_twice(monkeypatch):
    w = _World(monkeypatch, audit_states=("done",))
    w.step()                                  # context requested
    w.step()                                  # first run started and checkpointed
    assert w.started == ["i1"]
    # The API restarts: the reaped job is claimed again from the saved checkpoint.
    w.step()
    assert w.started == ["i1"]
    assert [r["status"] for r in w.rep["checkpoint"]["runs"]] == ["running", "pending", "pending"]


def test_pipeline_two_concurrent_at_most_when_the_queue_allows(monkeypatch):
    w = _World(monkeypatch, audit_states=("done",))
    monkeypatch.setattr(rw, "CONCURRENCY", 4)
    w.step()
    w.step()
    assert w.started == ["i1", "i2"]          # capped at MAX_PARALLEL = 2, not 4


def test_pipeline_deadline_stops_its_runs_and_reports_partial(monkeypatch):
    w = _World(monkeypatch, audit_states=("done",))
    w.step()
    w.step()
    assert w.started == ["i1"]
    w.ideas = [_idea(1, "How index fund fees eat your returns", run_id="run-i1")]
    w.rep["deadline_at"] = (NOW - datetime.timedelta(seconds=1)).isoformat()
    assert w.step() == "done"
    assert w.cancelled == ["run-i1"] and w.rep["state"] == "partial"
    notes = " ".join(w.rep["report"]["notes"])
    assert "deadline was reached" in notes and "not padded" in notes
    assert len(w.rep["report"]["ideas"]) == 1      # what finished is kept, nothing invented


def test_pipeline_budget_queue_and_quiet_hours_skip_runs_with_reasons(monkeypatch):
    w = _World(monkeypatch, audit_states=("done",), settings={"daily_run_budget": 0})
    w.step()
    assert w.step() == "done"
    assert not w.started and w.rep["state"] == "partial"
    assert {r["reason"] for r in w.rep["report"]["runs"]} == {
        "today's budget of 0 topic runs is spent"}

    w = _World(monkeypatch, audit_states=("done",))
    monkeypatch.setattr(dp, "_queued_research_jobs", lambda: dp.QUEUE_LIMIT)
    w.step()
    w.step()
    assert not w.started and "research queue already holds" in w.rep["report"]["runs"][0]["reason"]

    w = _World(monkeypatch, audit_states=("done",), settings={"quiet_start": 11, "quiet_end": 14})
    w.rep["trigger"] = "scheduled"
    w.step()
    w.step()
    assert not w.started and w.rep["report"]["runs"][0]["reason"] == "quiet hours began"


def test_pipeline_waits_for_the_context_only_so_long(monkeypatch):
    w = _World(monkeypatch, audit_states=("running",))
    w.step()
    assert w.step() == "park" and not w.started
    later = NOW + datetime.timedelta(seconds=dp.AUDIT_WAIT_SECONDS + 1)
    monkeypatch.setattr(dp, "_now", lambda: later)
    w.step()
    assert w.started == ["i1"]
    assert "did not finish in time" in w.rep["checkpoint"]["audit"]["note"]


def test_a_cancelled_report_is_never_advanced(monkeypatch):
    w = _World(monkeypatch)
    w.rep["cancel_requested"] = True
    w.rep["state"] = "cancelled"
    assert w.step() == "done" and w.saves == 0 and not w.started


def test_deadline_sweep_writes_the_report_when_the_queue_is_busy(monkeypatch):
    w = _World(monkeypatch, audit_states=("done",))
    w.step()
    w.step()
    w.ideas = [_idea(1, "How index fund fees eat your returns", run_id="run-i1")]
    w.rep["deadline_at"] = (NOW - datetime.timedelta(minutes=5)).isoformat()
    monkeypatch.setattr(dp.db, "read", lambda sql, params=None: [("rep1", True)])
    writes = []
    monkeypatch.setattr(dp.db, "write_one", lambda sql, params=None: writes.append(sql))
    assert dp.enforce_deadlines() == 1
    assert w.cancelled == ["run-i1"] and w.rep["state"] == "partial"
    assert "written by the scheduler" in " ".join(w.rep["report"]["notes"])
    assert any("state = 'done'" in sql for sql in writes)


# --- starting, idempotency --------------------------------------------------------------

class _Cur:
    def __init__(self, active=None, manual_today=0, conflict=False):
        self.active, self.manual_today, self.conflict = active, manual_today, conflict
        self.sql, self._next, self.rowcount = [], None, 1

    @contextlib.contextmanager
    def session(self):
        yield self

    @contextlib.contextmanager
    def cursor(self):
        yield self

    def execute(self, sql, params=()):
        self.sql.append((sql, params))
        if "FROM channel_daily_reports" in sql and "state = ANY" in sql:
            self._next = self.active
        elif sql.startswith("SELECT count(*)"):
            self._next = (self.manual_today,)
        elif sql.startswith("INSERT INTO channel_daily_reports"):
            self._next = None if self.conflict else (params[0],)
        elif sql.startswith("INSERT INTO jobs"):
            self._next = ("job-9",)
        else:
            self._next = None

    def fetchone(self):
        return self._next


def _active_row():
    row = dict.fromkeys(dp._REPORT_COLS)
    row.update(id="r0", channel_id="c1", user_id="u1", trigger="manual", state="running",
               checkpoint="{}", report="{}", deadline_at=NOW)
    return tuple(row[c] for c in dp._REPORT_COLS)


def test_start_pipeline_is_idempotent_and_bounded(monkeypatch):
    settings = {**dp.DEFAULTS, "migrated": True}
    cur = _Cur(active=_active_row())
    monkeypatch.setattr(dp, "db", cur)
    out = dp.start_pipeline({"id": "u1"}, "c1", "manual", settings)
    assert out["already_running"] and out["id"] == "r0"
    assert not any(s.startswith("INSERT") for s, _ in cur.sql)

    monkeypatch.setattr(dp, "db", _Cur(manual_today=dp.MAX_MANUAL_PER_DAY))
    with pytest.raises(HTTPException) as caught:
        dp.start_pipeline({"id": "u1"}, "c1", "manual", settings)
    assert caught.value.status_code == 429

    monkeypatch.setattr(dp, "db", _Cur(conflict=True))
    assert dp.start_pipeline({"id": "u1"}, "c1", "scheduled", settings)["already_ran_today"]

    cur = _Cur()
    monkeypatch.setattr(dp, "db", cur)
    monkeypatch.setattr(dp, "load_report", lambda rid: None)
    out = dp.start_pipeline({"id": "u1"}, "c1", "manual", settings)
    insert = next(p for s, p in cur.sql if s.startswith("INSERT INTO jobs"))
    assert insert[0] == rw.KIND_DAILY == "channel_daily.v2" and insert[1] == rw.CAPABILITY
    assert json.loads(insert[2])["report_id"] == out["id"]

    with pytest.raises(HTTPException):
        dp.start_pipeline({"id": "u1"}, "c1", "manual", {**settings, "migrated": False})


# --- the research worker dispatches the new kinds ---------------------------------------

def test_research_worker_runs_parks_and_retries_channel_jobs(monkeypatch):
    from app.config import settings

    monkeypatch.setattr(settings, "deployment_id", "dev-a")
    stamp = {"deployment_id": "dev-a", "contract": 2, "user_id": "u1"}
    seen = []
    # park() is truthy when the job was re-queued under MAX_PARKS; a falsy
    # return would take the fail_now branch and hit the real database.
    for name in ("finish", "park"):
        monkeypatch.setattr(rw, name, lambda job_id, _n=name, **kw: seen.append(_n) or True)
    monkeypatch.setattr(rw, "fail", lambda job_id, err: seen.append(("fail", err)))
    outcomes = iter(["park", "done"])
    monkeypatch.setattr(dp, "execute_job", lambda job_id, payload: next(outcomes))
    monkeypatch.setattr(rw, "claim", lambda w: ("j", rw.KIND_DAILY, {**stamp, "report_id": "r"}))
    assert rw.run_once("api-research-0") and rw.run_once("api-research-0")
    assert seen == ["park", "finish"]

    def boom(job_id, payload):
        raise RuntimeError("db dropped")
    monkeypatch.setattr(channel_context, "execute_audit_job", boom)
    monkeypatch.setattr(rw, "claim", lambda w: ("j", rw.KIND_AUDIT, {**stamp, "channel_id": "c"}))
    assert rw.run_once("api-research-0")
    assert seen[-1] == ("fail", "RuntimeError: db dropped")   # retried with backoff, resumable
    # A foreign deployment's channel job is never executed.
    monkeypatch.setattr(rw, "claim", lambda w: ("j", rw.KIND_AUDIT,
                                                {**stamp, "deployment_id": "dev-b"}))
    released = []
    monkeypatch.setattr(rw, "release", released.append)
    assert rw.run_once("api-research-0") is False and released == ["j"]


def test_the_daily_parent_is_not_deferred_by_resources(monkeypatch):
    """The scheduler starts a daily edition with the lightweight class; the
    worker must not re-defer the job it just created (Mission 030.1).

    The parent is database-only, so a loaded or battery-powered machine still
    advances it. The expensive model calls inside its topic runs defer at their
    own stage boundary instead.
    """
    from app.config import settings

    monkeypatch.setattr(settings, "deployment_id", "dev-a")
    monkeypatch.setattr(golden_time, "mode", lambda: "balanced")
    monkeypatch.setattr(golden_time, "resource_blockers",
                        lambda sample=None: ["Load average is 18.5 (limit 12.0)"])
    stamp = {"deployment_id": "dev-a", "contract": 2, "user_id": "u1",
             "report_id": "r", "priority": 2}
    executed = []
    monkeypatch.setattr(rw, "claim", lambda w: ("j", rw.KIND_DAILY, stamp))
    monkeypatch.setattr(rw, "_execute_claimed",
                        lambda job_id, kind, payload: executed.append(kind) or True)
    assert rw.run_once("api-research-0") is True
    assert executed == [rw.KIND_DAILY]

    # The audit's single model call is genuinely heavy and still defers.
    deferred = []
    monkeypatch.setattr(rw, "claim", lambda w: ("j", rw.KIND_AUDIT, stamp))
    monkeypatch.setattr(golden_time, "defer", lambda job_id: deferred.append(job_id))
    assert rw.run_once("api-research-0") is False
    assert deferred == ["j"]


def test_the_daily_parent_is_not_parked_out_before_its_deadline(monkeypatch):
    """A 15-minute edition must not fail at 8 minutes.

    The parent parks while its own topic runs work. Its wait is bound by the
    report deadline (``enforce_deadlines`` wakes it there), not by the device
    park cap: 24 parks at 20 s is 8 min, which failed a 15-minute edition
    before its own deadline (Mission 030.1).
    """
    from app.config import settings

    assert rw.DAILY_PARK_LIMIT > rw.MAX_PARKS
    monkeypatch.setattr(settings, "deployment_id", "dev-a")
    stamp = {"deployment_id": "dev-a", "contract": 2, "user_id": "u1",
             "report_id": "r"}
    seen = []
    monkeypatch.setattr(rw, "claim", lambda w: ("j", rw.KIND_DAILY, stamp))
    monkeypatch.setattr(dp, "execute_job", lambda job_id, payload: "park")

    def fake_park(job_id, **kw):
        seen.append(kw)
        return bool(len(seen) < rw.DAILY_PARK_LIMIT)

    monkeypatch.setattr(rw, "park", fake_park)
    for _ in range(rw.MAX_PARKS + 1):
        rw.run_once("api-research-0")
    assert seen and seen[0].get("max_parks") == rw.DAILY_PARK_LIMIT


def test_a_resource_park_does_not_hit_the_device_cap(monkeypatch):
    """A run deferred by the machine's resources is executable later.

    Its resource parks must not count against the device cap: 24 parks at 20 s
    failed a run after 8 minutes on battery, so the deferral became permanent.
    """
    from app import intelligence
    from app.config import settings
    from app.remote_inference import RemotePending

    assert rw.RESOURCE_PARK_LIMIT > rw.MAX_PARKS
    monkeypatch.setattr(settings, "deployment_id", "dev-a")
    monkeypatch.setattr(golden_time, "admit", lambda *a, **k: (True, None))
    stamp = {"deployment_id": "dev-a", "contract": 2, "user_id": "u1",
             "run_id": "r", "topic_id": "t"}
    monkeypatch.setattr(rw, "claim", lambda w: ("j", rw.KIND_TOPIC, stamp))

    def raise_resources(*a, **k):
        raise RemotePending("j", reason="resources")

    monkeypatch.setattr(intelligence, "execute_topic_run", raise_resources)
    seen = []

    def fake_park(job_id, delay_seconds=None, **kw):
        seen.append(kw)
        return bool(len(seen) < rw.RESOURCE_PARK_LIMIT)

    monkeypatch.setattr(rw, "park", fake_park)
    for _ in range(rw.MAX_PARKS + 1):
        rw.run_once("api-research-0")
    assert seen and seen[0].get("max_parks") == rw.RESOURCE_PARK_LIMIT


# --- cross-interest originality ---------------------------------------------------------

def _experience(title, premise, demo, payoff, mechanism, interest):
    return _idea(1, title, interest=interest,
                 concept={"premise": premise, "demonstration": demo,
                          "visible_result": payoff, "mechanism": mechanism})


def test_two_interests_do_not_both_get_the_same_video_under_different_titles():
    """Measured 2026-12-17: one edition saved "Why Quantum Code Fails Without
    Debugging" and "Why Quantum Code Breaks Without a Debugger" from two
    interests. Different titles do not establish originality."""
    a = _experience("Why quantum code fails without debugging",
                    "Quantum error rates are too high to run a useful algorithm today.",
                    "Run the same small circuit on a simulator and a real device and compare error counts.",
                    "The real device's result diverges from the ideal one.",
                    "side_by_side_comparison", "i1")
    b = _experience("Why quantum code breaks without a debugger",
                    "Quantum error rates are too high to run a useful algorithm today.",
                    "Run the same small circuit on a simulator and a real device and compare error counts.",
                    "The real device's result diverges from the ideal one.",
                    "side_by_side_comparison", "i2")
    picked, dropped = dp.select_ideas([a, b], [], limit=5)
    assert len(picked) == 1
    assert dropped and dropped[0]["reason"].startswith("repeats")


def test_a_different_mechanism_on_the_same_subject_is_preserved():
    a = _experience("Why quantum code fails without debugging",
                    "Quantum error rates are too high to run a useful algorithm today.",
                    "Run the same small circuit on a simulator and a real device and compare error counts.",
                    "The real device's result diverges from the ideal one.",
                    "side_by_side_comparison", "i1")
    b = _experience("Watching a qubit lose its state in real time",
                    "Decoherence happens faster than most people expect.",
                    "Record a single qubit's survival probability as the environment temperature rises.",
                    "A curve that drops to zero on screen.",
                    "live_measurement", "i2")
    picked, dropped = dp.select_ideas([a, b], [], limit=5)
    assert [p["id"] for p in picked] == ["d1", "d1"] or len(picked) == 2
    assert not any("repeats" in d["reason"] for d in dropped)
