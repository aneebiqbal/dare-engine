"""Channel journey: adaptive interview selection and the bounded channel-context
audit. Hermetic: the model, YouTube and the database are all faked."""
import contextlib
import datetime
import io
import json
import pathlib
import sys
import time
import urllib.error

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "api"))
sys.path.insert(0, str(ROOT / "shared"))

from app import channel_context as cc  # noqa: E402
from app import onboarding  # noqa: E402

NOW = datetime.datetime(2026, 12, 3, 12, 0, tzinfo=datetime.timezone.utc)
PRO = onboarding._slug(onboarding.BANK["finance"]["experience"][0])


def _ids(out):
    return [q["id"] for q in out["questions"]]


# --- interview: questions come from what is still unknown -------------------

def test_known_profile_and_persona_answers_are_never_asked_again():
    profile = {"language": "English", "region": "United Kingdom",
               "weekly_recording_minutes": 240, "goals": ["Teach budgeting"]}
    persona = {
        "expertise": {"value": "I work in finance or accounting", "provenance": "USER_SELECTED"},
        # An AI guess is settled in persona review (approve/edit/reject), not
        # re-asked in the interview.
        "audience": {"value": "People new to money", "provenance": "AI_SUGGESTED"},
        "tone": "Calm",  # a plain value the creator saved in the editor
    }
    known = onboarding.known_answers(profile, persona, None)
    assert set(known) == {"experience", "language_region", "capacity", "goal",
                          "tone", "audience"}
    assert known["capacity"]["values"] == ["3-5h"]
    assert known["language_region"]["values"] == ["en", "United Kingdom"]
    assert known["experience"]["source"] == "channel_persona"
    assert known["audience"]["source"] == "inferred"

    first = onboarding.next_questions("finance", ["Investing basics"], {}, known)
    assert _ids(first) == ["content_type"]  # the only core question left
    assert set(first["known"]) == set(known)
    answers = {"content_type": ["to-camera-explanations"]}
    second = onboarding.next_questions("finance", ["Investing basics"], answers, known)
    asked = set(_ids(second)) | set(second["unknown"])
    assert "audience" not in asked
    assert not asked & {"experience", "language_region", "capacity", "goal", "tone",
                        "audience"}


def test_public_channel_language_settles_the_question_but_is_not_a_selection():
    known = onboarding.known_answers(None, None, {"default_language": "es-MX", "country": "MX"})
    assert known["language_region"] == {"values": ["es", "MX"], "source": "public_channel"}
    assert "language_region" not in _ids(onboarding.next_questions("food", [], {}, known))
    # Not merged into answers: the persona labels it as observed, not selected.
    assert onboarding.effective_answers({}, known) == {}
    persona = onboarding.build_persona("food", [], {}, None,
                                       {"default_language": "es-MX", "country": "MX"})["persona"]
    assert persona["language"]["provenance"] == "PUBLIC_CHANNEL_OBSERVED"


def test_followups_adapt_to_prior_answers_and_skips_are_respected():
    core = {"content_type": ["spreadsheet-and-calculation-walkthroughs"],
            "experience": [PRO], "capacity": ["up-to-2h"], "language_region": ["en"],
            "goal": ["improve-financial-literacy"]}
    out = onboarding.next_questions("finance", ["Investing basics", "Tax explainers"], core)
    assert out["round"] == "followup" and len(out["questions"]) <= onboarding.ROUND_SIZE
    assert "primary_focus" in _ids(out)          # several niches -> which one leads
    assert "expertise_areas" in out["unknown"]   # experienced creator -> first-hand areas
    for qid in ("language_strategy", "monetisation"):
        assert qid not in out["unknown"]         # not triggered yet
    by_id = {q["id"]: q for q in onboarding.build_followups("finance", ["x"], core)}
    equipment = [o["label"] for o in by_id["equipment"]["options"]]
    assert "Screen-recording software" in equipment and "Lights" not in equipment
    assert [o["id"] for o in by_id["preferred_duration"]["options"]] == ["shorts", "3-8min", "8-15min"]
    assert "several-weekly" not in [o["id"] for o in by_id["publishing_cadence"]["options"]]
    assert all(q["allow_custom"] for q in by_id.values())
    assert by_id["audience"]["multi"] and by_id["avoid_subjects"]["multi"]

    more = dict(core, language_region=["en", "es"],
                goal=["earn-income-from-the-channel-eventually"])
    unknown = onboarding.next_questions("finance", ["Investing basics"], more)["unknown"]
    assert "language_strategy" in unknown and "monetisation" in unknown
    learner = onboarding._slug(onboarding.BANK["finance"]["experience"][2])
    unknown = onboarding.next_questions("finance", ["x"], dict(core, experience=[learner]))["unknown"]
    assert "expertise_areas" not in unknown

    skipped = onboarding.next_questions("finance", ["Investing basics"], core,
                                        skipped=["audience", "audience_knowledge_level"])
    assert not {"audience", "audience_knowledge_level"} & set(_ids(skipped))


def test_adaptive_answers_reach_the_persona_with_creator_provenance():
    answers = {"experience": [PRO], "capacity": ["3-5h"],
               "audience": ["investors-with-some-experience", "My own audience"],
               "audience_knowledge_level": ["intermediate"],
               "publishing_cadence": ["weekly"], "equipment": ["an-external-microphone"]}
    out = onboarding.build_persona("finance", ["Investing basics"], answers)
    p = out["persona"]
    assert p["audience"] == {"value": "Investors with some experience; My own audience",
                             "provenance": "USER_SUPPLIED"}
    assert p["audience_knowledge_level"]["provenance"] == "USER_SELECTED"
    assert p["equipment"] == {"value": ["An external microphone"], "provenance": "USER_SELECTED"}
    assert out["strategy"]["cadence"] == {"weekly_time": "3 to 5 hours a week",
                                          "publishing": "Once a week"}


def test_ai_followup_task_lists_known_and_unknown_and_has_a_deadline(monkeypatch):
    task = onboarding.questions_task(["language_region", "capacity"], ["audience", "tone"],
                                     ["content_type", "audience"])
    assert "never ask again): language and region, weekly time" in task
    assert "Still unknown: who the videos are for, tone" in task
    seen = {}
    monkeypatch.setattr(onboarding.execution, "is_remote", lambda: True)

    class Cur:
        def execute(self, sql, params=()):
            self.sql = sql

        def fetchone(self):
            return ("queued", str(time.time() - 5))  # an expired identical job

    class DB:
        @contextlib.contextmanager
        def session(self):
            yield self

        @contextlib.contextmanager
        def cursor(self):
            yield Cur()

    monkeypatch.setattr(onboarding, "db", DB())

    def fake_enqueue(cur, user_id, capability, key, body):
        seen.setdefault("keys", []).append(key)
        seen["body"] = body
        return "job-%d" % len(seen["keys"])

    monkeypatch.setattr(onboarding.remote_inference, "_enqueue", fake_enqueue)
    job_id, _ = onboarding.enqueue_ai("u1", "onboarding_questions", "P")
    assert job_id == "job-2"  # the expired job is not reused
    assert 0 < seen["body"]["deadline_epoch"] - time.time() <= onboarding.AI_DEADLINE_SECONDS + 1


def test_a_job_past_its_deadline_reports_failed_not_waiting(monkeypatch):
    payload = {"kind": "onboarding_questions", "model": "m",
               "deadline_epoch": time.time() - 1}

    class Cur:
        def execute(self, sql, params=()):
            self.sql = sql

        def fetchone(self):
            return ("queued", None, None, payload) if "FROM jobs" in self.sql else (1,)

    class DB:
        @contextlib.contextmanager
        def session(self):
            yield self

        @contextlib.contextmanager
        def cursor(self):
            yield Cur()

    monkeypatch.setattr(onboarding, "db", DB())
    out = onboarding.job_status("u1", "j1")
    assert out["status"] == "failed" and "90 seconds" in out["error"]


# --- channel context: provenance on every field ---------------------------------

def _videos(views=True):
    out = []
    for i in range(6):
        published = NOW - datetime.timedelta(days=4 + 7 * i)
        out.append({"id": f"v{i}", "title": f"Video {i}", "url": f"https://youtu.be/v{i}",
                    "published_at": published.isoformat().replace("+00:00", "Z"),
                    "duration_seconds": 45 if i % 3 == 0 else 720,
                    "views": (1000 * (6 - i) if i != 2 else 90000) if views else None})
    return out


CHANNEL_ITEM = {"id": "UC1", "snippet": {"title": "Money Desk", "customUrl": "@moneydesk",
                                          "country": "GB", "publishedAt": "2020-01-01T00:00:00Z",
                                          "description": "Plain answers about money."},
                "statistics": {"subscriberCount": "1200", "videoCount": "40",
                               "hiddenSubscriberCount": False}}
PERSONA = {
    "niche": {"value": "Investing basics", "provenance": "USER_SELECTED"},
    "audience": {"value": "People opening a first account", "provenance": "AI_SUGGESTED"},
    "language": {"value": "en-GB", "provenance": "PUBLIC_CHANNEL_OBSERVED"},
    "formats": {"value": ["To-camera explanations"], "provenance": "USER_SELECTED"},
    "avoid_subjects": {"value": ["Crypto tips"], "provenance": "USER_SUPPLIED"},
    "tone": "Calm",
    "equipment": {"value": None, "provenance": None},
}
STRATEGY = {"pillars": ["Fees", "Accounts"], "positioning": "Plain answers with sources",
            "scenario_source": "curated", "cadence": {"weekly_time": "3 to 5 hours a week"}}
RESEARCH = {"interests": [{"label": "Index funds", "status": "active", "researched": True},
                          {"label": "ISAs", "status": "active", "researched": False}],
            "ideas": {"candidate": 3, "rejected": 2}, "covered": ["Why fees matter"],
            "rejections": {"too_generic": 2}, "runs": {"total": 2, "finished": 1,
                                                       "last_finished_at": "2026-12-01"}}
MODEL_OK = {"status": "ok", "detail": None, "output": cc.shape_model_output({
    "positioning_summary": "Calm, sourced answers for first-time investors.",
    "gaps": [{"text": "No series on pensions yet", "based_on": ["pillars", "made_up_key"]}],
    "avoid": [{"text": "Generic listicles", "based_on": ["rejection_reasons"]}],
    "topics": [{"label": "Pension fees", "question": "What do fees cost?", "based_on": ["pillars"]}],
}, ["pillars", "rejection_reasons"])}


def _doc(**overrides):
    args = dict(persona=PERSONA, strategy=STRATEGY,
                youtube={"status": "ok", "channel": CHANNEL_ITEM, "videos": _videos(), "units": 3},
                research=RESEARCH, model=MODEL_OK, mined=[{"label": "ETF tax rules"}],
                trigger="onboarding", now=NOW)
    args.update(overrides)
    return cc.build_document(**args)


def test_every_field_and_topic_carries_a_known_provenance():
    doc = _doc()
    assert doc["fields"]
    for key, item in doc["fields"].items():
        assert item["provenance"] in cc.PROVENANCES, key
        assert item.get("source"), key
        assert item["value"] not in (None, "", []), key
    for topic in doc["suggested_topics"]:
        assert topic["provenance"] in cc.PROVENANCES
    f = doc["fields"]
    assert f["niche"]["provenance"] == "creator_answer"
    assert f["audience"]["provenance"] == "model_inference"       # AI-suggested persona value
    assert f["languages"]["provenance"] == "youtube_public"
    assert f["tone"]["provenance"] == "creator_answer"
    assert f["avoid"]["provenance"] == "creator_answer"
    assert f["observed_cadence"]["provenance"] == "youtube_public"
    assert f["unresearched_topics"] == {**f["unresearched_topics"], "value": ["ISAs"],
                                        "provenance": "research"}
    assert f["gaps"]["provenance"] == "model_inference"
    assert f["gaps"]["items"][0]["based_on"] == ["pillars"]        # unknown keys dropped
    assert "equipment" in doc["unknown"] and "equipment" not in f  # empty stays empty
    labels = [t["label"] for t in doc["suggested_topics"]]
    assert labels[:2] == ["Fees", "Accounts"] and "ETF tax rules" in labels
    assert "Pension fees" in labels and "Index funds" not in labels
    with pytest.raises(ValueError):
        cc.field("x", "y", "guess", source="s")


def test_cadence_formats_and_performance_come_only_from_public_numbers():
    stats = cc.analyze_uploads(_videos(), NOW)
    assert stats["cadence"]["median_days_between"] == 7.0
    assert stats["cadence"]["days_since_latest"] == 4
    assert stats["formats"] == {"sampled": 6, "short_form": 2, "long_form": 4,
                                "median_minutes": 12.0}
    top = stats["performance"]["top"][0]
    assert top["title"] == "Video 2" and top["relative_to_median"] > 1
    assert cc.parse_duration("PT1H2M3S") == 3723 and cc.parse_duration("garbage") is None


# --- no fabricated analytics ---------------------------------------------------------

def test_no_analytics_are_invented_from_hidden_views_or_by_the_model():
    doc = _doc(youtube={"status": "ok", "channel": CHANNEL_ITEM, "videos": _videos(views=False)})
    assert "what_performs" not in doc["fields"]
    reasons = {u["field"]: u["reason"] for u in doc["unavailable"]}
    assert "what_performs" in reasons and "analytics" in reasons
    hidden = dict(CHANNEL_ITEM, statistics={"hiddenSubscriberCount": True, "videoCount": "4"})
    doc = _doc(youtube={"status": "ok", "channel": hidden, "videos": []})
    assert "Subscribers" not in json.dumps(doc["fields"])
    assert any(u["field"] == "subscribers" for u in doc["unavailable"])

    shaped = cc.shape_model_output({
        "positioning_summary": "Your retention is strong",
        "gaps": [{"text": "Raise CTR on thumbnails"}, {"text": "Improve watch time"},
                 {"text": "Grow 40% faster"}, {"text": "Audience aged 18-24 loves this"},
                 {"text": "Cover ISA allowances", "based_on": ["pillars"]}],
        "avoid": [{"text": "This niche is in high demand"}],
        "topics": [{"label": "Revenue tricks"}, {"label": "Pension basics"}],
    }, ["pillars"])
    assert shaped["positioning_summary"] is None
    assert [g["text"] for g in shaped["gaps"]] == ["Cover ISA allowances"]
    assert shaped["avoid"] == []
    assert [t["label"] for t in shaped["topics"]] == ["Pension basics"]
    blob = json.dumps(_doc()["fields"]).lower()
    for word in ("retention", "click-through rate", "watch time", "revenue"):
        assert word not in blob.replace("retention, click-through and watch time are not", "")


def test_an_empty_channel_gets_no_invented_fields():
    doc = cc.build_document(persona={}, strategy={}, youtube={"status": "not_connected",
                            "detail": "no public YouTube channel is attached"},
                            research={}, model={"status": "not_configured",
                                                "detail": "no model is configured"}, now=NOW)
    assert doc["fields"] == {} and doc["suggested_topics"] == []
    assert set(doc["unknown"]) == set(cc.INTERVIEW_FIELDS)
    assert doc["sources"]["youtube_public"]["status"] == "not_connected"


# --- YouTube quota and errors ------------------------------------------------------------

def _http_error(code, reason):
    body = json.dumps({"error": {"errors": [{"reason": reason}]}}).encode()
    return urllib.error.HTTPError("https://example.invalid", code, "x", {}, io.BytesIO(body))


@pytest.mark.parametrize("code,reason,status", [
    (403, "quotaExceeded", "quota_exhausted"),
    (429, "rateLimitExceeded", "quota_exhausted"),
    (403, "forbidden", "refused"),
])
def test_quota_and_refusals_are_reported_honestly(code, reason, status):
    def http(url, timeout):
        assert timeout <= cc.HTTP_TIMEOUT_SECONDS
        raise _http_error(code, reason)

    with pytest.raises(cc.YouTubeError) as caught:
        cc.fetch_youtube("UC1", "SECRET-KEY", time.monotonic() + 30, http=http)
    assert caught.value.status == status
    assert "SECRET-KEY" not in caught.value.detail


def test_quota_path_end_to_end_keeps_the_rest_of_the_context(monkeypatch):
    from app import creators, keys

    monkeypatch.setattr(keys, "resolve", lambda name: "K")
    monkeypatch.setattr(creators, "_youtube_units_today", lambda: 0)
    units = []
    monkeypatch.setattr(creators, "_record_youtube_units", units.append)

    def http(url, timeout):
        raise _http_error(403, "quotaExceeded")

    row = {"resolved_id": "UC1", "connection_method": "public_reference"}
    block = cc._youtube_block(row, "manual", time.monotonic() + 30, http=http)
    assert block["status"] == "quota_exhausted" and units == []
    doc = _doc(youtube=block)
    assert not {"public_profile", "recent_uploads", "observed_cadence", "what_performs"} & set(doc["fields"])
    reason = next(u["reason"] for u in doc["unavailable"] if u["field"] == "youtube_public")
    assert "quota" in reason
    assert doc["fields"]["niche"]["provenance"] == "creator_answer"
    # The routine budget guard stops an automatic audit before any request.
    monkeypatch.setattr(creators, "_youtube_units_today",
                        lambda: creators.YOUTUBE_REFRESH_BUDGET_UNITS)
    assert cc._youtube_block(row, "onboarding", time.monotonic() + 30,
                             http=http)["status"] == "quota_budget_reached"
    assert cc._youtube_block({"connection_method": "manual"}, "manual",
                             time.monotonic() + 30)["status"] == "not_connected"


def test_successful_fetch_spends_three_units_and_reads_uploads():
    pages = {
        "channels": {"items": [dict(CHANNEL_ITEM, contentDetails={
            "relatedPlaylists": {"uploads": "UU1"}})]},
        "playlistItems": {"items": [{"contentDetails": {"videoId": "a"}},
                                    {"contentDetails": {"videoId": "b"}}]},
        "videos": {"items": [
            {"id": "a", "snippet": {"title": "A", "publishedAt": "2026-11-20T00:00:00Z"},
             "statistics": {"viewCount": "500"}, "contentDetails": {"duration": "PT10M"}},
            {"id": "b", "snippet": {"title": "B", "publishedAt": "2026-11-27T00:00:00Z"},
             "statistics": {}, "contentDetails": {"duration": "PT40S"}}]},
    }
    spent = []

    def http(url, timeout):
        return pages[url.split("/v3/")[1].split("?")[0]]

    data = cc.fetch_youtube("UC1", "K", time.monotonic() + 30, http=http, on_units=spent.append)
    assert sum(spent) == 3
    assert [(v["title"], v["views"], v["duration_seconds"]) for v in data["videos"]] == [
        ("A", 500, 600), ("B", None, 40)]


# --- the audit is bounded ---------------------------------------------------------------

def test_model_call_is_skipped_without_a_model_and_cut_at_its_deadline(monkeypatch):
    from app import ai, execution

    calls = []
    monkeypatch.setattr(execution, "can_infer", lambda: False)
    monkeypatch.setattr(ai, "run_ai", lambda *a, **k: calls.append(a))
    assert cc.model_insights({"id": "u"}, {}, [])["status"] == "not_configured"
    assert calls == []

    monkeypatch.setattr(execution, "can_infer", lambda: True)
    monkeypatch.setattr(execution, "is_remote", lambda: False)
    monkeypatch.setattr(ai, "run_ai", lambda *a, **k: time.sleep(5))
    started = time.monotonic()
    out = cc.model_insights({"id": "u"}, {}, [], budget=0.2)
    assert out["status"] == "timed_out" and time.monotonic() - started < 4

    def one_call(user, page, kind, system, prompt, schema, **kw):
        calls.append(kind)
        assert "Not available (do not guess these)" in prompt
        return {"gaps": [{"text": "No beginner series", "based_on": ["niche"]}]}, False

    monkeypatch.setattr(ai, "run_ai", one_call)
    fields = {"niche": cc.field("Niche", "Investing", "creator_answer", source="s")}
    out = cc.model_insights({"id": "u"}, fields, [{"field": "analytics", "reason": "r"}])
    assert out["status"] == "ok" and calls == ["channel_context"]
    assert out["output"]["gaps"][0]["based_on"] == ["niche"]


class _FakeDB:
    def __init__(self):
        self.sql = []

    @contextlib.contextmanager
    def session(self):
        yield self

    @contextlib.contextmanager
    def cursor(self):
        yield self

    def execute(self, sql, params=()):
        self.sql.append((sql, params))

    def fetchone(self):
        return None


class _AuditStore:
    """The audit state as creator_channels.context_audit would hold it."""

    def __init__(self, state):
        self.state = json.loads(json.dumps(state))
        self.versions = []

    def load(self, channel_id):
        return json.loads(json.dumps(self.state))

    def store(self, channel_id, state, expect_job=None):
        if expect_job and (self.state.get("job_id") != expect_job
                           or self.state.get("state") in cc.AUDIT_FINAL):
            return False
        self.state = json.loads(json.dumps(state))
        return True

    def finish(self, user_id, channel_id, job_id, doc, final):
        if self.state.get("job_id") != job_id or self.state.get("state") in cc.AUDIT_FINAL:
            return None
        self.versions.append(doc)
        final["version"] = len(self.versions) + 3
        self.state = json.loads(json.dumps(final))
        return final["version"]

    def cancelled(self, channel_id, job_id):
        return (self.state.get("cancel_requested") is True or self.state.get("job_id") != job_id
                or self.state.get("state") in cc.AUDIT_FINAL)


def _audit_env(monkeypatch, state=None):
    store = _AuditStore(state or {"state": "queued", "job_id": "j1", "trigger": "onboarding",
                                  "started_at": NOW.isoformat(), "checkpoint": {}})
    monkeypatch.setattr(cc, "_load_audit", store.load)
    monkeypatch.setattr(cc, "_store_audit", store.store)
    monkeypatch.setattr(cc, "_finish_audit", store.finish)
    monkeypatch.setattr(cc, "_cancel_requested", store.cancelled)
    row = {"id": "c1", "persona": PERSONA, "strategy": STRATEGY, "context": {},
           "connection_method": "manual", "resolved_id": None}
    monkeypatch.setattr(cc, "_channel_row", lambda u, c: row)
    reads = {"facts": 0}

    def facts(channel_id):
        reads["facts"] += 1
        return RESEARCH
    monkeypatch.setattr(cc, "research_facts", facts)
    monkeypatch.setattr(cc, "sync_memory", lambda c: 0)
    monkeypatch.setattr(cc, "load_memory", lambda c: [])
    from app import channel_research

    monkeypatch.setattr(channel_research, "suggest_topics", lambda c, limit=6: [])
    return store, reads


def test_audit_job_writes_one_version_with_one_model_call(monkeypatch):
    store, reads = _audit_env(monkeypatch)
    calls = []
    monkeypatch.setattr(cc, "model_insights", lambda user, fields, unavailable, **kw:
                        calls.append(kw) or MODEL_OK)
    assert cc.execute_audit_job("j1", {"channel_id": "c1", "user_id": "u1"}) == "done"
    assert len(calls) == 1 and calls[0]["durable"] is True and len(store.versions) == 1
    assert store.state["state"] == "done" and store.state["version"] == 4
    assert store.state["youtube"] == "not_connected" and store.state["model"] == "ok"
    assert "checkpoint" not in store.state                # nothing internal leaks
    assert store.state["timing"]["non_model_ms"] < cc.NON_MODEL_BUDGET_SECONDS * 1000
    doc = store.versions[0]
    assert all(f["provenance"] in cc.PROVENANCES for f in doc["fields"].values())
    # A late duplicate claim of the same job is a no-op: no second version.
    assert cc.execute_audit_job("j1", {"channel_id": "c1", "user_id": "u1"}) == "done"
    assert len(store.versions) == 1 and reads["facts"] == 1


def test_audit_resumes_from_its_checkpoint_after_a_crash(monkeypatch):
    store, reads = _audit_env(monkeypatch)

    def crash(*a, **k):
        raise RuntimeError("worker restarted")
    monkeypatch.setattr(cc, "model_insights", crash)
    with pytest.raises(RuntimeError):
        cc.execute_audit_job("j1", {"channel_id": "c1", "user_id": "u1"})
    assert "facts" in store.state["checkpoint"] and store.state["state"] == "running"
    assert "RuntimeError" in store.state["error"]
    # The retry (same job, re-claimed) does not read the facts again: no
    # second YouTube spend, the prompt the model sees is the same.
    seen = []
    monkeypatch.setattr(cc, "model_insights", lambda user, fields, unavailable, **kw:
                        seen.append(sorted(fields)) or MODEL_OK)
    assert cc.execute_audit_job("j1", {"channel_id": "c1", "user_id": "u1"}) == "done"
    assert reads["facts"] == 1 and len(seen) == 1 and len(store.versions) == 1
    assert store.state["claims"] == 2


def test_audit_parks_while_the_device_is_busy_then_gives_up_honestly(monkeypatch):
    store, _ = _audit_env(monkeypatch)
    prompts = []
    monkeypatch.setattr(cc, "model_insights", lambda user, fields, unavailable, **kw:
                        prompts.append(cc.model_prompt(fields, unavailable))
                        or {"status": "pending", "output": {}})
    assert cc.execute_audit_job("j1", {"channel_id": "c1", "user_id": "u1"}) == "park"
    assert store.state["state"] == "waiting" and not store.versions
    assert cc.execute_audit_job("j1", {"channel_id": "c1", "user_id": "u1"}) == "park"
    # Each claim re-attaches to the SAME inference job: the prompt is identical.
    assert len(set(prompts)) == 1
    for _ in range(cc.MAX_MODEL_ATTEMPTS):
        cc.execute_audit_job("j1", {"channel_id": "c1", "user_id": "u1"})
    assert store.state["state"] == "done" and store.state["model"] == "timed_out"
    assert len(prompts) == cc.MAX_MODEL_ATTEMPTS and len(store.versions) == 1
    reason = next(u["reason"] for u in store.versions[0]["unavailable"]
                  if u["field"] == "model_inference")
    assert "without model suggestions" in reason


def test_audit_cancel_and_a_superseded_job_write_nothing(monkeypatch):
    store, reads = _audit_env(monkeypatch)
    store.state["cancel_requested"] = True
    assert cc.execute_audit_job("j1", {"channel_id": "c1", "user_id": "u1"}) == "done"
    assert store.state["state"] == "cancelled" and not store.versions and reads["facts"] == 0

    store, reads = _audit_env(monkeypatch, {"state": "queued", "job_id": "newer",
                                            "checkpoint": {}})
    assert cc.execute_audit_job("j1", {"channel_id": "c1", "user_id": "u1"}) == "done"
    assert store.state["job_id"] == "newer" and reads["facts"] == 0

    # Cancelled while the model call runs: the context is not saved.
    store, _ = _audit_env(monkeypatch)

    def cancel_during_call(user, fields, unavailable, **kw):
        store.state["cancel_requested"] = True
        return MODEL_OK
    monkeypatch.setattr(cc, "model_insights", cancel_during_call)
    assert cc.execute_audit_job("j1", {"channel_id": "c1", "user_id": "u1"}) == "done"
    assert store.state["state"] == "cancelled" and not store.versions


class _Cursor:
    """Answers the statements start_audit issues, in order."""

    def __init__(self, audit, job_state=None):
        self.audit, self.job_state, self.sql, self.rowcount = audit, job_state, [], 1
        self._next = None

    @contextlib.contextmanager
    def session(self):
        yield self

    @contextlib.contextmanager
    def cursor(self):
        yield self

    def execute(self, sql, params=()):
        self.sql.append((sql, params))
        if "FROM creator_channels" in sql and "FOR UPDATE" in sql:
            self._next = (json.dumps(self.audit),)
        elif sql.startswith("SELECT state FROM jobs"):
            self._next = (self.job_state,) if self.job_state else None
        elif sql.startswith("INSERT INTO jobs"):
            self._next = ("job-new",)
        else:
            self._next = None

    def fetchone(self):
        return self._next


def test_start_audit_is_idempotent_per_channel_per_day(monkeypatch):
    from app import research_worker

    today = cc._today()
    # An audit already queued is returned, not duplicated.
    cur = _Cursor({"state": "queued", "job_id": "j0", "date": today,
                   "trigger": "manual"}, job_state="queued")
    monkeypatch.setattr(cc, "db", cur)
    out = cc.start_audit({"id": "u1"}, "c1", "manual")
    assert out["already_running"] and not any("INSERT INTO jobs" in s for s, _ in cur.sql)
    # A creator's strategy request supersedes the automatic onboarding audit
    # that is still running; otherwise the questionnaire's answers are never
    # gathered and the creator sees no strategy draft.
    cur = _Cursor({"state": "running", "job_id": "j0", "date": today,
                   "trigger": "onboarding"}, job_state="running")
    monkeypatch.setattr(cc, "db", cur)
    out = cc.start_audit({"id": "u1"}, "c1", "strategy")
    assert not out.get("already_running") and out["state"] == "queued"
    # An automatic trigger reuses today's finished audit.
    cur = _Cursor({"state": "done", "job_id": "j0", "date": today, "version": 3})
    monkeypatch.setattr(cc, "db", cur)
    out = cc.start_audit({"id": "u1"}, "c1", "daily")
    assert out["reused"] and out["version"] == 3
    assert not any("INSERT INTO jobs" in s for s, _ in cur.sql)
    # A manual audit is queued on the research queue under the current contract.
    out = cc.start_audit({"id": "u1"}, "c1", "manual")
    insert = next(p for s, p in cur.sql if s.startswith("INSERT INTO jobs"))
    assert insert[0] == research_worker.KIND_AUDIT == "channel_audit.v2"
    body = json.loads(insert[2])
    assert body["channel_id"] == "c1" and body["contract"] == 2 and body["deployment_id"]
    assert out["state"] == "queued" and out["job_id"] == "job-new"
    saved = json.loads(next(p for s, p in cur.sql if s.startswith("UPDATE creator_channels"))[0])
    assert saved["counts"] == {"manual": 1} and saved["checkpoint"] == {}
    # ...at most MAX_MANUAL_AUDITS_PER_DAY times a day.
    cur = _Cursor({"state": "done", "date": today,
                   "counts": {"manual": cc.MAX_MANUAL_AUDITS_PER_DAY}})
    monkeypatch.setattr(cc, "db", cur)
    assert cc.start_audit({"id": "u1"}, "c1", "manual")["limited"]


def test_audit_state_follows_the_queue_job(monkeypatch):
    row = {"context_audit": {"state": "running", "job_id": "j1", "stage": "x",
                             "checkpoint": {"facts": {"youtube": {}}}}}
    monkeypatch.setattr(cc, "_job_state", lambda j: ("running", None, True))
    state = cc.audit_state("c1", row)
    assert state["state"] == "running" and "checkpoint" not in state
    monkeypatch.setattr(cc, "_job_state", lambda j: ("failed", "ValueError: boom", False))
    assert cc.audit_state("c1", row)["state"] == "failed"
    monkeypatch.setattr(cc, "_job_state", lambda j: ("missing", None, False))
    assert cc.audit_state("c1", row)["state"] == "interrupted"
    assert cc.audit_state("c1", {"context_audit": {}}) == {"state": "never_run"}


def test_durable_model_call_reports_pending_instead_of_failing(monkeypatch):
    from app import ai, execution

    monkeypatch.setattr(execution, "can_infer", lambda: True)
    monkeypatch.setattr(execution, "is_remote", lambda: False)
    RemotePending = type("RemotePending", (Exception,), {})

    def busy(*a, **k):
        raise RemotePending("job-1")
    monkeypatch.setattr(ai, "run_ai", busy)
    assert cc.model_insights({"id": "u"}, {}, [], durable=True)["status"] == "pending"
    assert cc.model_insights({"id": "u"}, {}, [])["status"] == "failed"


# --- channel memory ----------------------------------------------------------------------

RUN_TIME = datetime.datetime(2026, 12, 2, 9, 0, tzinfo=datetime.timezone.utc)


def _memory_rows():
    records = cc.memory_records(
        runs=[("r1", "Index funds", "done", 2, RUN_TIME, None, ["Why index funds win", "Fees"]),
              ("r2", "Crypto", "partially_completed", 0, RUN_TIME, "nothing new", [])],
        rejected=[("i1", "Get rich with crypto", "too_generic", RUN_TIME),
                  ("i2", "Top 10 apps", None, RUN_TIME)],
        approved=[("i3", "ISA allowance explained", RUN_TIME)],
        run_feedback=[("r1", "Index funds", {"codes": ["too_generic"], "note": "more UK"},
                       RUN_TIME), ("r3", "x", {"codes": []}, RUN_TIME)],
        outcomes=[("i3", "ISA allowance explained", "published", RUN_TIME)],
        reviews=[("i3", "ISA allowance explained",
                  {"platform": "youtube", "views": 1200, "notes": "  Good  comments ",
                   "recorded_at": RUN_TIME.isoformat(), "ctr": None})])
    return records


def test_memory_records_are_dated_sourced_and_idempotent_keys():
    records = _memory_rows()
    kinds = [r["kind"] for r in records]
    assert kinds.count("finding") == 2 and kinds.count("rejected_idea") == 2
    assert kinds.count("feedback") == 2 and kinds.count("outcome") == 2   # empty feedback dropped
    review = next(r for r in records if r["source_type"] == "production_feedback")
    assert review["detail"]["views"] == 1200 and "ctr" not in review["detail"]   # blank stays out
    assert review["detail"]["notes"] == "Good comments" and review["provenance"] == "production"
    for r in records:
        assert r["provenance"] == cc.MEMORY_PROVENANCE[r["kind"]]
        assert r["observed_at"].startswith("2026-12-02") and r["source_id"]
    assert len({(r["kind"], r["source_id"]) for r in records}) == len(records)
    rejected = next(r for r in records if r["source_id"] == "i2")
    assert rejected["detail"]["reason"] == "no reason given"


def test_memory_slice_returns_only_what_the_task_needs():
    rows = _memory_rows()
    ideation = cc.select_memory(rows, "ideation")
    assert ideation["text"].startswith("What this channel already learned")
    assert "rejected \"Get rich with crypto\" (too generic, 2026-12-02)" in ideation["text"]
    assert "approved \"ISA allowance explained\"" in ideation["text"]
    assert len(ideation["text"]) <= cc.MEMORY_TEXT_CHARS
    small = cc.select_memory(rows, "ideation", max_chars=150)
    assert len(small["text"]) <= 150 and len(small["items"]) < len(ideation["items"])
    topic = cc.select_memory(rows, "topic", topic="index funds for beginners")
    subjects = {r["subject"] for r in topic["items"]}
    assert "Index funds" in subjects and "Crypto" not in subjects        # unrelated finding
    assert "Get rich with crypto" in subjects                              # rejections always apply
    selection = cc.select_memory(rows, "selection")
    assert set(selection["titles"]) >= {"Get rich with crypto", "Top 10 apps",
                                        "ISA allowance explained"}
    assert "Index funds" not in selection["titles"]   # a run's topic is not an idea title


def test_memory_reaches_the_document_and_the_research_brief(monkeypatch):
    summary = cc.memory_summary(_memory_rows())
    assert summary["counts"] == {"finding": 2, "rejected_idea": 2, "feedback": 2, "outcome": 2}
    doc = _doc(memory=summary)
    assert doc["fields"]["recent_findings"]["provenance"] == "research"
    assert doc["fields"]["creator_feedback"]["provenance"] == "creator_answer"
    assert doc["fields"]["production_outcomes"]["items"][0]["observed_at"].startswith("2026-12-02")
    assert doc["sources"]["research"]["memory"]["outcome"] == 2
    assert any("1,200 views, youtube" in line
               for line in doc["fields"]["production_outcomes"]["value"])
    rows = _memory_rows()
    monkeypatch.setattr(cc, "load_memory", lambda channel_id: rows)
    out = cc.enrich_creator_context({"niche": "x"}, "c1", _doc())
    assert "What this channel already learned" in out["channel_context_brief"]
    assert out["channel_context_brief"].startswith("Channel context")
    # Memory alone (no audited document yet) still reaches the prompt.
    out = cc.enrich_creator_context({"niche": "x"}, "c1", {})
    assert out["channel_context_brief"].startswith("What this channel already learned")

    def broken(channel_id):
        raise RuntimeError("relation channel_memory does not exist")
    monkeypatch.setattr(cc, "load_memory", broken)
    assert cc.memory_slice("c1")["text"] == ""      # before 0070: empty, never an error


def test_creator_edits_win_and_observed_fields_are_not_editable(monkeypatch):
    previous = _doc()
    previous["fields"]["audience"] = {**previous["fields"]["audience"], "value": "My viewers",
                                      "provenance": "creator_answer", "edited": True}
    again = _doc(previous=previous)
    assert again["fields"]["audience"]["value"] == "My viewers"
    assert "audience" in again["edited_fields"]

    row = {"persona": PERSONA, "strategy": STRATEGY, "context": _doc()}
    monkeypatch.setattr(cc, "_channel_row", lambda u, c: row)
    saved = []
    monkeypatch.setattr(cc, "save_context", lambda u, c, doc: saved.append(doc) or 2)
    from fastapi import HTTPException

    with pytest.raises(HTTPException):
        cc.edit_context("u1", "c1", {"what_performs": "my best video"})
    cc.edit_context("u1", "c1", {"gaps": ["Shorts for each long video"], "tone": ""})
    edited = saved[-1]["fields"]
    assert edited["gaps"]["provenance"] == "creator_answer" and edited["gaps"]["edited"]
    assert "tone" not in edited and "tone" in saved[-1]["unknown"]


# --- the research brief -----------------------------------------------------------------

def test_brief_and_creator_enrichment_respect_provenance():
    doc = _doc()
    text = cc.brief_text(doc)
    assert text.startswith("Channel context")
    assert "- Niche: Investing basics [creator]" in text
    assert "[public YouTube data]" in text and "[model suggestion]" in text
    assert len(text) <= cc.BRIEF_MAX_CHARS
    creator = {"niche": "Set by profile", "avoid_topics": ["Politics"]}
    out = cc.enrich_creator_context(creator, None, doc)
    assert out["niche"] == "Set by profile"                       # existing values win
    assert out["avoid_topics"] == ["Politics", "Crypto tips"]     # creator avoid only
    assert "Generic listicles" not in out["avoid_topics"]         # model avoid never filters
    assert "audience" not in out                                  # model-inferred audience
    assert out["format"] == "To-camera explanations"
    assert out["content_pillars"] == ["Fees", "Accounts"]
    assert out["channel_context_brief"] == text
    assert cc.enrich_creator_context(creator, None, {}) is creator
