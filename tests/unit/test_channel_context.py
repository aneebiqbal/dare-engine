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
        # A model's guess is not the creator's answer: it is still asked.
        "audience": {"value": "People new to money", "provenance": "AI_SUGGESTED"},
        "tone": "Calm",  # a plain value the creator saved in the editor
    }
    known = onboarding.known_answers(profile, persona, None)
    assert set(known) == {"experience", "language_region", "capacity", "goal", "tone"}
    assert known["capacity"]["values"] == ["3-5h"]
    assert known["language_region"]["values"] == ["en", "United Kingdom"]
    assert known["experience"]["source"] == "channel_persona"

    first = onboarding.next_questions("finance", ["Investing basics"], {}, known)
    assert _ids(first) == ["content_type"]  # the only core question left
    assert set(first["known"]) == set(known)
    answers = {"content_type": ["to-camera-explanations"]}
    second = onboarding.next_questions("finance", ["Investing basics"], answers, known)
    asked = set(_ids(second)) | set(second["unknown"])
    assert "audience" in asked                       # AI-suggested value is asked
    assert not asked & {"experience", "language_region", "capacity", "goal", "tone"}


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


def test_run_audit_writes_one_version_with_one_model_call(monkeypatch):
    fake = _FakeDB()
    monkeypatch.setattr(cc, "db", fake)
    row = {"id": "c1", "persona": PERSONA, "strategy": STRATEGY, "context": {},
           "connection_method": "manual", "resolved_id": None}
    monkeypatch.setattr(cc, "_channel_row", lambda u, c: row)
    monkeypatch.setattr(cc, "research_facts", lambda c: RESEARCH)
    from app import channel_research

    monkeypatch.setattr(channel_research, "suggest_topics", lambda c, limit=6: [])
    model_calls = []
    monkeypatch.setattr(cc, "model_insights",
                        lambda user, fields, unavailable: model_calls.append(1) or MODEL_OK)
    saved = []
    monkeypatch.setattr(cc, "save_context", lambda u, c, doc: saved.append(doc) or 4)
    out = cc.run_audit({"id": "u1"}, "c1", "onboarding")
    assert out["state"] == "done" and out["version"] == 4 and out["youtube"] == "not_connected"
    assert model_calls == [1] and len(saved) == 1
    assert out["timing"]["non_model_ms"] < cc.NON_MODEL_BUDGET_SECONDS * 1000
    doc = saved[0]
    assert all(f["provenance"] in cc.PROVENANCES for f in doc["fields"].values())
    assert cc.audit_state("c1", None)["state"] == "done"
    assert any("context_audit" in sql for sql, _ in fake.sql)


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
