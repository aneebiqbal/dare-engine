"""Remote inference helpers: stable job keys and honest output parsing."""
import pathlib
import sys

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "api"))
sys.path.insert(0, str(ROOT / "shared"))

from app import remote_inference  # noqa: E402


def test_key_is_stable_and_kind_sensitive():
    a = remote_inference._key("u1", "video_script", "m", "s", "p")
    assert a == remote_inference._key("u1", "video_script", "m", "s", "p")
    assert a != remote_inference._key("u1", "ideate", "m", "s", "p")
    assert a != remote_inference._key("u2", "video_script", "m", "s", "p")
    assert a.startswith("infer:")


def test_creative_kinds_use_the_creative_capability():
    assert remote_inference._capability("video_script") == "CREATIVE_INFERENCE"
    # topic_candidates is creative: routing it as text was what made the device
    # reload the 27B and 35B between stages of one research run.
    assert remote_inference._capability("topic_candidates") == "CREATIVE_INFERENCE"
    assert remote_inference._capability("classify") == "TEXT_INFERENCE"


def test_parse_output_accepts_fenced_json():
    out = remote_inference._parse_output('```json\n{"a": 1}\n```')
    assert out == {"a": 1}


def test_parse_output_rejects_prose():
    with pytest.raises(remote_inference.RemoteUnavailable):
        remote_inference._parse_output("I cannot answer that.")


def test_fetch_surfaces_device_usage_and_model():
    class _Cur:
        def execute(self, *a):
            pass

        def fetchone(self):
            return ("done", {
                "output": "{}", "model": "qwen2.5-coder:14b",
                "usage": {"prompt_tokens": 10, "completion_tokens": 5, "latency_ms": 42},
            }, None, "a1", "d1")

    job = remote_inference._fetch(_Cur(), "j1")
    assert job["usage"] == {"model": "qwen2.5-coder:14b", "prompt_tokens": 10,
                            "completion_tokens": 5, "latency_ms": 42}


def test_fetch_tolerates_a_result_without_usage():
    class _Cur:
        def execute(self, *a):
            pass

        def fetchone(self):
            return ("queued", {}, None, None, None)

    assert remote_inference._fetch(_Cur(), "j1")["usage"] is None


# --- the model stamped on a job for a local device ---------------------------

@pytest.fixture
def _cloud(monkeypatch):
    from app.config import settings

    monkeypatch.setattr(settings, "llm_base_url", "https://provider.example/v1")
    monkeypatch.setattr(settings, "llm_model", "cloud-model-id")
    monkeypatch.setattr(settings, "worker_text_model", "")
    monkeypatch.setattr(settings, "worker_creative_model", "")
    return settings


def test_cloud_model_id_is_never_sent_to_a_device(_cloud):
    # The adaptive router selects a local registry model; the cloud provider's
    # id never reaches a device, with or without a caller-supplied fallback.
    for kind, requested in (("topic_candidates", None),
                            ("original_angles", "cloud-model-id"),
                            ("video_script", None)):
        picked = remote_inference.worker_model(kind, requested)
        assert picked != "cloud-model-id"
        assert picked, "the router must select a local model"


def test_worker_models_route_by_capability(_cloud, monkeypatch):
    monkeypatch.setattr(_cloud, "worker_text_model", "small:8b")
    assert remote_inference.worker_model("classify") == "small:8b"
    monkeypatch.setattr(_cloud, "worker_creative_model", "big:27b")
    assert remote_inference.worker_model("video_script") == "big:27b"
    # Every creative kind routes as creative, so one model stays resident
    # instead of the device reloading between the 27B and 35B.
    assert remote_inference.worker_model("topic_candidates") == "big:27b"
    assert remote_inference.worker_model("story_treatment") == "big:27b"
    # An explicit local name from the caller (CREATIVE_MODEL etc.) still wins.
    assert remote_inference.worker_model("video_script", "pinned:14b") == "pinned:14b"
    # ...but the cloud id falls through to the worker setting.
    assert remote_inference.worker_model("ideate", "cloud-model-id") == "big:27b"


def test_adaptive_router_selects_a_model_when_a_profile_is_set(_cloud, monkeypatch):
    monkeypatch.setattr(_cloud, "model_profile", "automatic")
    monkeypatch.setattr(_cloud, "model_available_gb", 36.0)
    assert remote_inference.worker_model("video_script") == "qwen3.6:35b-mlx"
    # Mission 031 added a mid-tier creative model that fits an 8 GB machine
    # (qwen3:8b, measured 5.8 GB). Below that the router still says no model
    # rather than handing a creative script to a non-creative one.
    monkeypatch.setattr(_cloud, "model_available_gb", 8.0)
    assert remote_inference.worker_model("video_script") == "qwen3:8b"
    monkeypatch.setattr(_cloud, "model_available_gb", 4.0)
    assert remote_inference.worker_model("video_script") == ""


def test_local_endpoint_model_is_a_local_name_and_may_be_sent(_cloud, monkeypatch):
    monkeypatch.setattr(_cloud, "llm_base_url", "http://host.docker.internal:11434/v1")
    monkeypatch.setattr(_cloud, "llm_model", "qwen-local:14b")
    assert remote_inference.worker_model("topic_candidates") == "qwen-local:14b"
    assert remote_inference.worker_model("help", "qwen-local:14b") == "qwen-local:14b"


# --- deadline propagation and job reuse ---------------------------------------

class _QueueCur:
    """A cursor over one jobs row, keyed by idempotency key."""

    def __init__(self, existing_state=None):
        self.state = existing_state
        self.sql = []
        self._next = None

    def execute(self, sql, params=()):
        self.sql.append((sql, params))
        if sql.startswith("INSERT INTO jobs"):
            self._next = None if self.state else ("new-id",)
            if not self.state:
                self.state = "queued"
                self.payload = params[2]
        elif sql.startswith("UPDATE jobs SET payload"):
            if self.state in ("queued", "failed"):
                self.state, self.payload = "queued", params[0]
                self._next = ("old-id",)
            else:
                self._next = None
        elif sql.startswith("SELECT id FROM jobs"):
            self._next = ("old-id",)

    def fetchone(self):
        return self._next


@pytest.mark.parametrize("state, revived", [("failed", True), ("queued", True),
                                            ("running", False), ("done", False)])
def test_reuse_revives_failed_and_refreshes_queued_only(state, revived):
    cur = _QueueCur(existing_state=state)
    job_id = remote_inference._enqueue(cur, "u1", "TEXT_INFERENCE", "k", {"deadline_epoch": 5})
    assert job_id == "old-id"
    assert (cur.state == "queued") is (revived or state == "queued")
    updated = any(s.startswith("UPDATE jobs SET payload") for s, _ in cur.sql)
    assert updated  # always attempted; the WHERE clause decides
    if not revived:
        assert cur.state == state


def test_new_job_is_inserted_with_its_body():
    cur = _QueueCur()
    assert remote_inference._enqueue(cur, "u1", "TEXT_INFERENCE", "k", {"x": 1}) == "new-id"
    assert '"x": 1' in cur.payload


def test_job_body_carries_the_callers_deadline(monkeypatch):
    import json as _json
    import time as _time

    captured = {}

    def fake_enqueue(cur, user_id, capability, key, body):
        captured["body"] = body
        return "j1"

    class _Sess:
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def cursor(self):
            return self

        def fetchone(self):
            return None

    class _DB:
        def session(self):
            return _Sess()

    monkeypatch.setattr(remote_inference, "db", _DB())
    monkeypatch.setattr(remote_inference, "_enqueue", fake_enqueue)
    monkeypatch.setattr(remote_inference, "_fetch",
                        lambda cur, job_id: {"state": "done", "result": {"output": "{}"},
                                             "usage": None})
    before = _time.time()
    remote_inference.complete_json("u1", "video_script", "s", "p", wait_seconds=120)
    deadline = captured["body"]["deadline_epoch"]
    assert before + 119 <= deadline <= _time.time() + 121
    # An ideation call may finish a bounded grace past the caller's wait, so a
    # reply that is already being written is read back instead of discarded.
    monkeypatch.setattr(remote_inference.settings, "ideation_grace_seconds", 240)
    before = _time.time()
    remote_inference.complete_json("u1", "topic_candidates", "s", "p", wait_seconds=120)
    late = captured["body"]["deadline_epoch"]
    assert before + 359 <= late <= _time.time() + 361
    assert captured["body"]["budget_seconds"] == 360.0
    _json.dumps(captured["body"])  # must stay JSON-serialisable for the queue


def test_text_call_returns_the_artifact_verbatim(monkeypatch):
    """A schema-less call asks for an artifact (a demonstration page).

    Parsing the reply as JSON discards a real generation: the page's first `{`
    is CSS, so `_parse_output` raised and the workshop reported the model as
    unavailable. The local path always returned the artifact itself.
    """
    html = ('<!doctype html><html><body><h1>Paper bridge</h1>'
            '<style>#bridge{color:red}</style></body></html>')

    class _Sess:
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def cursor(self):
            return self

        def fetchone(self):
            return None

    class _DB:
        def session(self):
            return _Sess()

    monkeypatch.setattr(remote_inference, "db", _DB())
    monkeypatch.setattr(remote_inference, "_enqueue", lambda *a: "j1")
    monkeypatch.setattr(remote_inference, "_fetch",
                        lambda cur, job_id: {"state": "done", "result": {"output": html},
                                             "usage": None})
    out, _usage = remote_inference.complete_json("u1", "workshop_demo", "s", "p", text=True)
    assert out == html
