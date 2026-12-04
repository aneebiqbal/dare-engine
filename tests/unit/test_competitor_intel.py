"""Competitor profiles: deterministic, evidence-linked, never invented analytics."""
import json
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "api"))
sys.path.insert(0, str(ROOT / "shared"))

from app import competitor_intel, research_worker  # noqa: E402


def _ref(ref_id="r1", name="Alpha Cooks", why="closest competitor", formats=None,
         observations=None):
    return {
        "id": ref_id, "display_name": name, "resolved_handle": "@alpha",
        "ref": "@alpha", "resolved_id": "UC1", "why_relevant": why,
        "content_pillars": [], "video_formats": formats or [],
        "observations": observations, "notes": None,
    }


def _video(title, url="https://youtu.be/abc"):
    return {"id": "v1", "source_url": url, "title": title}


def _evidence(fp, url, title, summary=None, provider="rss"):
    return {
        "provider": provider, "method": "feed.entry", "source_url": url,
        "external_id": None, "title": title, "summary": summary,
        "published_at": "2026-11-20T00:00:00+00:00",
        "retrieved_at": "2026-11-21T00:00:00+00:00", "fingerprint": fp,
        "authority": "video",
    }


def test_profiles_are_deterministic_and_evidence_linked():
    refs = [_ref()]
    videos = {"r1": [_video("How to bake bread at home")]}
    evidence = [_evidence("fp1", "https://youtu.be/abc", "How to bake bread at home",
                          "A long explanation of home ovens")]
    first = competitor_intel.build_profiles(refs, evidence, videos)
    second = competitor_intel.build_profiles(refs, evidence, videos)
    assert first == second
    profile = first[0]
    assert profile["creator_name"] == "Alpha Cooks"
    assert profile["why_relevant"] == "closest competitor"
    assert profile["evidence_ids"] == ["fp1"]
    assert any(p.startswith("how-to") for p in profile["title_patterns"])
    assert "tutorial" in profile["formats_observed"]
    assert profile["production_complexity"] is None


def test_analytics_are_never_invented_and_absent_fields_say_why():
    profile = competitor_intel.build_profiles([_ref(why=None)], [], {})[0]
    assert profile["audience_overlap"] is None
    assert profile["why_relevant"] is None
    assert any("CTR" in line for line in profile["uncertainty"])
    assert any("why_relevant" in line for line in profile["uncertainty"])
    assert not {"ctr", "views", "view_count", "retention", "revenue"} & set(profile)


def test_unmatched_reference_has_no_evidence_and_lower_confidence():
    refs = [_ref("r1"), _ref("r2", name="Beta Bakes", why=None)]
    videos = {"r1": [_video("How to bake bread at home")]}
    evidence = [_evidence("fp1", "https://youtu.be/abc", "How to bake bread at home")]
    matched, unmatched = competitor_intel.build_profiles(refs, evidence, videos)
    assert matched["evidence_ids"] == ["fp1"]
    assert unmatched["evidence_ids"] == []
    assert any("refresh" in line for line in unmatched["uncertainty"])
    assert unmatched["production_complexity"] is None
    assert unmatched["confidence"] < matched["confidence"]


def test_title_and_hook_patterns_are_counted():
    titles = ["How to bake bread?", "5 ways to bake bread", "I tried baking bread"]
    videos = {"r1": [_video(t, f"https://youtu.be/{i}") for i, t in enumerate(titles)]}
    profile = competitor_intel.build_profiles([_ref()], [], videos)[0]
    labels = {p.split(" ")[0] for p in profile["title_patterns"]}
    assert {"question", "how-to", "numbered", "first"} <= labels
    assert any(p.startswith("question opener") for p in profile["hook_patterns"])


def test_production_complexity_comes_from_observed_cues():
    ref = _ref(observations="Shot on a drone with motion graphics and color grading.")
    videos = {"r1": [_video("How to bake bread at home")]}
    profile = competitor_intel.build_profiles([ref], [], videos)[0]
    assert profile["production_complexity"] == "high"
    assert any("production_complexity" in line for line in profile["uncertainty"])


def test_enqueue_uses_the_research_queue_pattern():
    class Cur:
        def __init__(self):
            self.sql = None
            self.params = None

        def execute(self, sql, params):
            self.sql, self.params = sql, params

        def fetchone(self):
            return ("job-1",)

    cur = Cur()
    job_id = competitor_intel._enqueue(cur, "chan-1", "user-1", None)
    assert job_id == "job-1"
    assert "INSERT INTO jobs" in cur.sql
    kind, capability, payload_json, key = cur.params
    assert kind == competitor_intel.KIND
    assert kind.startswith("intel_competitors.v")
    assert capability == research_worker.CAPABILITY
    payload = json.loads(payload_json)
    assert payload["channel_id"] == "chan-1"
    assert payload["user_id"] == "user-1"
    assert payload["contract"] == research_worker.JOB_CONTRACT_VERSION
    assert payload["deployment_id"]
    assert key.startswith("intel_competitors:chan-1")


def test_evidence_records_strip_the_topic_scope_from_fingerprints():
    import datetime

    row = ("youtube", "search.list", "https://youtu.be/abc", "abc", "A title", None,
           datetime.datetime(2026, 11, 20, tzinfo=datetime.timezone.utc),
           datetime.datetime(2026, 11, 21, tzinfo=datetime.timezone.utc),
           "fp123@topic-9")
    out = competitor_intel.evidence_records([row])[0]
    assert out["fingerprint"] == "fp123"
    assert out["authority"] == "video"
