"""Channel workspace aggregates (api/app/ui_feeds.py) and grouped incidents
(api/app/dashboard.py): pure functions, no database."""
import datetime
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "api"))
sys.path.insert(0, str(ROOT / "shared"))

from app import dashboard, ui_feeds  # noqa: E402


def _t(minutes: float) -> datetime.datetime:
    return datetime.datetime(2026, 12, 3, 12, 0, tzinfo=datetime.timezone.utc) + \
        datetime.timedelta(minutes=minutes)


def _run(rid, minutes, status="done", resumed_from=None, label="Gold", **kw):
    created = _t(minutes)
    return {"id": rid, "status": status, "stage": None, "detail": None, "mode": "daily",
            "created_at": created.isoformat(), "finished_at": None, "error": kw.get("error"),
            "resumed_from": resumed_from, "interest_id": kw.get("interest_id", label),
            "label": label, "topic_name": label, "ideas": kw.get("ideas", 0),
            "evidence": kw.get("evidence"), "sources": kw.get("sources"), "no_new": False,
            "_created": created}


def test_classify_failure_orders_specific_causes_first():
    assert dashboard.classify_failure("JSON parse error from worker")["key"] == "model"
    assert dashboard.classify_failure("worker lease expired")["key"] == "device"
    assert dashboard.classify_failure("YouTube API key not configured")["key"] == \
        "provider_credentials"
    assert dashboard.classify_failure("HTTP 429 Too Many Requests")["key"] == "provider_limits"
    assert dashboard.classify_failure("timed out after 900 s")["key"] == "timeout"
    other = dashboard.classify_failure("something odd\nsecond line")
    assert other["key"] == "other" and other["cause"] == "something odd"
    assert dashboard.classify_failure(None)["key"] == "other"


def test_group_failures_makes_one_incident_per_cause():
    out = dashboard.group_failures([
        {"id": "a", "topic_name": "AI", "channel_id": "c", "error": "timed out"},
        {"id": "b", "topic_name": "Gold", "channel_id": "c", "error": "deadline reached"},
        {"id": "x", "topic_name": "X", "channel_id": "c", "error": "boom"},
    ])
    assert len(out) == 2
    timeout = next(i for i in out if i["cause"] == "timeout")
    assert timeout["count"] == 2 and timeout["fix"]["run_ids"] == ["a", "b"]
    assert timeout["title"].startswith("2 research runs failed")
    assert timeout["href"] == "/channels/c#research"
    single = next(i for i in out if i["cause"] == "other")
    assert single["title"] == "Research failed: X" and single["detail"] == "boom"


def test_investigations_group_daily_batch_single_and_fold_retries():
    runs = [  # newest first, as the query returns them
        _run("r5", 60, label="Solo"),
        _run("r4b", 31, status="done", resumed_from="r4", label="Inflation", ideas=2),
        _run("r4", 30, status="failed", label="Inflation", error="timed out"),
        _run("r3", 0.1, label="Gold", ideas=1),  # 6 s later: started together
        _run("r2", 0, label="IMF", status="failed", error="boom"),
        _run("r1", 0, label="Wages"),
    ]
    runs[1]["_created"] = _t(31)
    daily = [{"id": "d1", "state": "done", "stage": "done", "trigger": "manual",
              "created_at": _t(29).isoformat(), "finished_at": None, "error": None,
              "run_ids": ["r4"], "reused": 1, "picked": 2}]
    out = ui_feeds.group_investigations(runs, daily)
    kinds = {g["id"]: g for g in out}
    d = kinds["daily:d1"]
    assert d["kind"] == "daily" and d["counts"]["topics"] == 1
    assert d["topics"][0]["run_id"] == "r4b" and len(d["topics"][0]["attempts"]) == 2
    assert d["counts"]["retries"] == 1 and d["state"] == "done" and d["reused"] == 1
    batch = next(g for g in out if g["kind"] == "batch")
    assert {t["label"] for t in batch["topics"]} == {"IMF", "Wages", "Gold"}
    assert batch["state"] == "partial" and batch["counts"]["failed"] == 1
    assert batch["topics"][0]["label"] == "IMF"  # failed first
    assert any(g["kind"] == "single" and g["label"] == "Solo" for g in out)


def test_bucket_ideas_puts_each_idea_in_one_bucket_best_first():
    ideas = [
        {"id": "1", "status": "candidate", "recommended": True, "script_state": "ready", "score": 7},
        {"id": "2", "status": "candidate", "recommended": True, "script_state": "ready", "score": 9},
        {"id": "3", "status": "candidate", "recommended": True, "script_state": "generating"},
        {"id": "4", "status": "candidate", "script_state": "failed"},
        {"id": "5", "status": "approved", "script_state": "ready"},
        {"id": "6", "status": "rejected", "script_state": "ready"},
    ]
    b = ui_feeds.bucket_ideas(ideas)
    assert [i["id"] for i in b["recommended"]] == ["2", "1"]
    assert [i["id"] for i in b["candidates"]] == ["3"]
    assert [i["id"] for i in b["failed"]] == ["4"]
    assert [i["id"] for i in b["approved"]] == ["5"]
    assert [i["id"] for i in b["rejected"]] == ["6"]


def test_provider_health_collapses_feeds_and_flags_missing_keys():
    runs = [{"sources": {"selected": ["youtube", "rss"], "queried": ["youtube", "rss"],
                         "failed": [{"source": "youtube", "reason": "circuit_open", "count": 2}],
                         "skipped": [{"source": "exa", "reason": "no credentials"}],
                         "missing_credentials": ["exa"]},
             "_evidence_by_source": {"rss:a.example/feed": 3, "rss:b.example/feed": 4}}]
    out = {p["source"]: p for p in ui_feeds.provider_health(runs)}
    assert out["exa"]["status"] == "missing_credentials"
    assert out["youtube"]["status"] == "failing" and out["youtube"]["failures"] == 2
    assert out["rss"]["evidence"] == 7 and out["rss"]["members"] == 2
    assert out["rss"]["status"] == "ok"


def test_completions_show_one_line_per_topic():
    now = datetime.datetime.now(datetime.timezone.utc)
    runs = []
    for n, rid in enumerate(["a", "b"]):
        r = _run(rid, 0, label="Gold", ideas=1)
        r["finished_at"] = (now - datetime.timedelta(minutes=n)).isoformat()
        runs.append(r)
    ideas = [{"id": "i1", "title": "T", "script_state": "ready", "status": "candidate",
              "updated_at": now.isoformat()}]
    out = ui_feeds._completions(runs, ideas, [])
    gold = [c for c in out if c["kind"] == "run"]
    assert len(gold) == 1 and gold[0]["detail"] == "2 ideas · 2 passes"
    assert any(c["kind"] == "script" for c in out)
