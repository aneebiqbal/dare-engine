"""Trend radar: settings CRUD, due-channel selection, and the staged
scan (A: cheap discovery, B: qualify, C/D: the existing pipeline, bounded).
"""
import contextlib
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "api"))
sys.path.insert(0, str(ROOT / "shared"))

from app import channel_research, intelligence, trend_radar  # noqa: E402


class _Cur:
    def __init__(self, state):
        self.state = state

    def execute(self, sql, params=()):
        self.state.setdefault("sql", []).append(sql)
        self.last = sql
        self.params = params

    def fetchone(self):
        if "channel_automation" in self.last and "SELECT enabled" in self.last:
            return self.state.get("settings_row")
        if "creator_channels c" in self.last and "p.user_id" in self.last:
            return self.state.get("owner_row")
        return None

    def fetchall(self):
        return self.state.get("due_rows", [])


def _fake_db(monkeypatch, state):
    class DB:
        @contextlib.contextmanager
        def session(self):
            yield self

        @contextlib.contextmanager
        def cursor(self):
            yield _Cur(state)

    monkeypatch.setattr(trend_radar, "db", DB())


# --- settings ---------------------------------------------------------------

def test_get_settings_defaults_when_never_configured(monkeypatch):
    _fake_db(monkeypatch, {"settings_row": None})
    out = trend_radar.get_settings("c1")
    assert out == {"enabled": False, "interval_minutes": 60, "max_new_opportunities": 1,
                   "last_checked_at": None, "last_signal_count": 0}


def test_get_settings_reports_a_stored_row():
    import datetime

    class DB:
        @contextlib.contextmanager
        def session(self):
            yield self

        @contextlib.contextmanager
        def cursor(self):
            yield self

        def execute(self, *a, **k):
            pass

        def fetchone(self):
            return (True, 45, 2, datetime.datetime(2026, 1, 1), 3)

    import unittest.mock as mock
    with mock.patch.object(trend_radar, "db", DB()):
        out = trend_radar.get_settings("c1")
    assert out["enabled"] is True and out["interval_minutes"] == 45
    assert out["max_new_opportunities"] == 2 and out["last_signal_count"] == 3


def test_save_settings_clamps_out_of_range_values(monkeypatch):
    captured = {}

    class DB:
        @contextlib.contextmanager
        def session(self):
            yield self

        @contextlib.contextmanager
        def cursor(self):
            yield self

        def execute(self, sql, params):
            if "INSERT INTO channel_automation" in sql:
                captured["params"] = params

        def fetchone(self):
            return None

    monkeypatch.setattr(trend_radar, "db", DB())
    trend_radar.save_settings("c1", enabled=True, interval_minutes=1, max_new_opportunities=99)
    _, _, interval, max_new = captured["params"]
    assert interval == trend_radar.MIN_INTERVAL_MINUTES
    assert max_new == trend_radar.MAX_OPPORTUNITIES_PER_SCAN


# --- due channels ------------------------------------------------------------

def test_due_channels_reads_rows(monkeypatch):
    _fake_db(monkeypatch, {"due_rows": [("c1", 1), ("c2", 2)]})
    due = trend_radar._due_channels()
    assert due == [{"channel_id": "c1", "max_new_opportunities": 1},
                   {"channel_id": "c2", "max_new_opportunities": 2}]


def test_due_channels_never_raises_pre_migration(monkeypatch):
    class DB:
        @contextlib.contextmanager
        def session(self):
            raise RuntimeError("relation \"channel_automation\" does not exist")

    monkeypatch.setattr(trend_radar, "db", DB())
    assert trend_radar._due_channels() == []


# --- scan_channel: stages A/B/C/D --------------------------------------------

def test_scan_channel_reports_channel_not_found(monkeypatch):
    _fake_db(monkeypatch, {"owner_row": None})
    out = trend_radar.scan_channel("missing", 1)
    assert out == {"channel_id": "missing", "signals": 0, "started": 0,
                   "reason": "channel not found"}


def test_scan_channel_reports_no_active_interest(monkeypatch):
    _fake_db(monkeypatch, {"owner_row": ("u1",)})
    monkeypatch.setattr(channel_research, "_list", lambda channel_id, only_active=False: [])
    out = trend_radar.scan_channel("c1", 1)
    assert out["signals"] == 0 and out["started"] == 0
    assert out["reason"] == "no active interest to monitor"


def _stub_pipeline(monkeypatch, new_count: int, started: list):
    """Stub everything scan_channel delegates to, below Stage A/B."""
    monkeypatch.setattr(channel_research, "_list",
                        lambda channel_id, only_active=False: [
                            {"id": "i1", "topic_id": "t1"},
                        ])
    monkeypatch.setattr(intelligence, "get_topic", lambda tid: {"id": tid, "name": "Topic"})
    monkeypatch.setattr(intelligence, "source_plan", lambda *a, **k: {"sources": [], "skipped": []})
    monkeypatch.setattr(intelligence, "collect_evidence", lambda *a, **k: (
        [{"fingerprint": f"fp{i}"} for i in range(new_count)], {},
    ))
    monkeypatch.setattr(intelligence, "record_usage", lambda counters: None)
    monkeypatch.setattr(intelligence, "_stored_records", lambda tid: [])
    monkeypatch.setattr(intelligence, "_channel_persona", lambda user, cid: {})
    monkeypatch.setattr(intelligence, "_channel_references", lambda cid: [])
    monkeypatch.setattr(intelligence, "start_topic_run",
                        lambda *a, **k: started.append(a) or {"run_id": "r1"})


def test_scan_channel_skips_when_not_enough_new_evidence(monkeypatch):
    _fake_db(monkeypatch, {"owner_row": ("u1",)})
    started = []
    _stub_pipeline(monkeypatch, new_count=trend_radar.NEW_EVIDENCE_THRESHOLD - 1, started=started)
    out = trend_radar.scan_channel("c1", max_new_opportunities=1)
    assert out["signals"] == 0 and out["started"] == 0
    assert started == []


def test_scan_channel_starts_research_on_a_real_signal(monkeypatch):
    _fake_db(monkeypatch, {"owner_row": ("u1",)})
    started = []
    _stub_pipeline(monkeypatch, new_count=trend_radar.NEW_EVIDENCE_THRESHOLD, started=started)
    out = trend_radar.scan_channel("c1", max_new_opportunities=1)
    assert out["signals"] == 1 and out["started"] == 1
    assert len(started) == 1
    topic_id, owner, channel_id, mode = started[0]
    assert topic_id == "t1" and owner == {"id": "u1"} and mode == "daily"


def test_scan_channel_respects_the_per_scan_opportunity_cap(monkeypatch):
    _fake_db(monkeypatch, {"owner_row": ("u1",)})
    monkeypatch.setattr(channel_research, "_list",
                        lambda channel_id, only_active=False: [
                            {"id": "i1", "topic_id": "t1"}, {"id": "i2", "topic_id": "t2"},
                        ])
    monkeypatch.setattr(intelligence, "get_topic", lambda tid: {"id": tid, "name": "Topic"})
    monkeypatch.setattr(intelligence, "source_plan", lambda *a, **k: {"sources": [], "skipped": []})
    monkeypatch.setattr(intelligence, "collect_evidence", lambda *a, **k: (
        [{"fingerprint": f"fp{i}"} for i in range(trend_radar.NEW_EVIDENCE_THRESHOLD)], {},
    ))
    monkeypatch.setattr(intelligence, "record_usage", lambda c: None)
    monkeypatch.setattr(intelligence, "_stored_records", lambda tid: [])
    monkeypatch.setattr(intelligence, "_channel_persona", lambda user, cid: {})
    monkeypatch.setattr(intelligence, "_channel_references", lambda cid: [])
    started = []
    monkeypatch.setattr(intelligence, "start_topic_run",
                        lambda *a, **k: started.append(a) or {"run_id": "r1"})
    out = trend_radar.scan_channel("c1", max_new_opportunities=1)
    assert out["started"] == 1, "the cap must stop a second qualifying topic from also starting"


def test_scan_channel_caps_paid_stage_a_fetches_and_attributes_them(monkeypatch):
    _fake_db(monkeypatch, {"owner_row": ("u1",)})
    monkeypatch.setattr(channel_research, "_list",
                        lambda channel_id, only_active=False: [
                            {"id": f"i{n}", "topic_id": f"t{n}"} for n in range(1, 6)])
    monkeypatch.setattr(intelligence, "get_topic", lambda tid: {"id": tid, "name": "Topic"})
    monkeypatch.setattr(intelligence, "source_plan", lambda *a, **k: {"sources": [], "skipped": []})
    fetched = []

    def collect(topic, plan):
        fetched.append(topic.get("channel_id"))
        return ([{"fingerprint": "fp"}] * trend_radar.NEW_EVIDENCE_THRESHOLD, {})

    monkeypatch.setattr(intelligence, "collect_evidence", collect)
    monkeypatch.setattr(intelligence, "record_usage", lambda c: None)
    monkeypatch.setattr(intelligence, "_stored_records", lambda tid: [])
    monkeypatch.setattr(intelligence, "_channel_persona", lambda user, cid: {})
    monkeypatch.setattr(intelligence, "_channel_references", lambda cid: [])
    monkeypatch.setattr(intelligence, "start_topic_run",
                        lambda *a, **k: {"run_id": "r1"})
    out = trend_radar.scan_channel("c1", max_new_opportunities=3)
    assert len(fetched) == trend_radar.MAX_STAGE_A_FETCHES
    assert all(c == "c1" for c in fetched), "paid scans must be attributed to the channel"


def test_scan_due_channels_one_failure_does_not_stop_the_others(monkeypatch):
    monkeypatch.setattr(trend_radar, "_due_channels", lambda: [
        {"channel_id": "bad", "max_new_opportunities": 1},
        {"channel_id": "good", "max_new_opportunities": 1},
    ])

    def fake_scan(channel_id, max_new_opportunities):
        if channel_id == "bad":
            raise RuntimeError("boom")
        return {"channel_id": channel_id, "signals": 0, "started": 0}

    monkeypatch.setattr(trend_radar, "scan_channel", fake_scan)
    results = trend_radar.scan_due_channels()
    assert len(results) == 2
    assert "error" in results[0]
    assert results[1]["channel_id"] == "good"
