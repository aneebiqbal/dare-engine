"""The device client advertises only runtimes that are actually present."""
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "local"))

import worker_client  # noqa: E402


def test_no_runtimes_advertises_nothing(monkeypatch):
    monkeypatch.setattr(worker_client, "_ollama_models", lambda: [])
    monkeypatch.setattr(worker_client, "_reachable", lambda url: False)
    monkeypatch.setattr(worker_client, "_which", lambda name: False)
    monkeypatch.setattr(worker_client, "_whisper_available", lambda: False)
    assert worker_client.detect_capabilities() == []


def test_ollama_without_vision_or_ffmpeg(monkeypatch):
    monkeypatch.setattr(worker_client, "_ollama_models", lambda: ["qwen2.5-coder:14b"])
    monkeypatch.setattr(worker_client, "_reachable", lambda url: False)
    monkeypatch.setattr(worker_client, "_which", lambda name: False)
    monkeypatch.setattr(worker_client, "_whisper_available", lambda: False)
    caps = worker_client.detect_capabilities()
    assert "TEXT_INFERENCE" in caps
    # The 14B declares no creative capability. Advertising it let the device
    # claim creative jobs and fail them after taking the heavy lock.
    assert "CREATIVE_INFERENCE" not in caps
    assert "VISION_INFERENCE" not in caps
    assert "VIDEO_RENDER" not in caps


def test_a_creative_model_is_advertised(monkeypatch):
    monkeypatch.setattr(worker_client, "_ollama_models",
                        lambda: ["qwen3.6:35b-mlx"])
    monkeypatch.setattr(worker_client, "_reachable", lambda url: False)
    monkeypatch.setattr(worker_client, "_which", lambda name: False)
    monkeypatch.setattr(worker_client, "_whisper_available", lambda: False)
    assert "CREATIVE_INFERENCE" in worker_client.detect_capabilities()


def test_vision_model_is_detected(monkeypatch):
    monkeypatch.setattr(
        worker_client, "_ollama_models",
        lambda: ["qwen2.5-coder:14b", "qwen2.5vl:7b"],
    )
    monkeypatch.setattr(worker_client, "_reachable", lambda url: False)
    monkeypatch.setattr(worker_client, "_which", lambda name: True)
    monkeypatch.setattr(worker_client, "_whisper_available", lambda: True)
    caps = worker_client.detect_capabilities()
    assert "VISION_INFERENCE" in caps
    assert "TRANSCRIPTION" in caps
    assert "MEDIA_ANALYSIS" in caps
    assert "VIDEO_RENDER" in caps


# --- model choice -------------------------------------------------------------

INSTALLED = ["qwen2.5-coder:14b", "qwen2.5vl:7b", "qwen3.8:27b-mlx",
             "qwen2.5-coder-16k:latest", "big-model:cloud", "nomic-embed-text:latest"]


def test_payload_model_wins_when_installed():
    assert worker_client.choose_model("qwen3.8:27b-mlx", "qwen2.5-coder:14b",
                                      INSTALLED) == "qwen3.8:27b-mlx"
    # An untagged name means :latest, as in Ollama.
    assert worker_client.choose_model("qwen2.5-coder-16k", None,
                                      INSTALLED) == "qwen2.5-coder-16k:latest"


def test_cli_model_is_used_when_the_payload_model_is_missing_here():
    assert worker_client.choose_model("some-cloud-llm", "qwen3.8:27b-mlx",
                                      INSTALLED) == "qwen3.8:27b-mlx"
    assert worker_client.choose_model(None, "qwen3.8:27b-mlx",
                                      INSTALLED) == "qwen3.8:27b-mlx"


def test_fallback_is_the_best_installed_local_text_model():
    assert worker_client.choose_model("absent", "also-absent",
                                      INSTALLED) == "qwen2.5-coder:14b"
    assert worker_client.choose_model(None, None, ["mistral:7b", "llava:13b"]) == "mistral:7b"
    assert worker_client.choose_model(None, None, ["unheard-of:1b"]) == "unheard-of:1b"


def test_a_cloud_alias_is_never_chosen():
    assert worker_client.choose_model("big-model:cloud", "big-model:cloud",
                                      INSTALLED) == "qwen2.5-coder:14b"
    assert worker_client.choose_model("big-model:cloud", None, ["big-model:cloud"]) is None
    # Vision and embedding models are not text fallbacks either.
    assert worker_client.choose_model(None, None,
                                      ["qwen2.5vl:7b", "nomic-embed-text:latest"]) is None


def _job_harness(monkeypatch, installed):
    calls = []
    monkeypatch.setattr(worker_client, "_get_json",
                        lambda url, timeout=4: {"models": [{"name": n} for n in installed]})
    monkeypatch.setattr(worker_client, "_report_now",
                        lambda api, token, model: calls.append(("report", dict(
                            worker_client._current_job or {}))))
    monkeypatch.setattr(worker_client, "progress",
                        lambda api, token, job, attempt, stage: calls.append(("progress", stage)))
    monkeypatch.setattr(worker_client, "fail",
                        lambda api, token, job, attempt, error: calls.append(("fail", error)))
    monkeypatch.setattr(worker_client, "renew", lambda *a: {})
    # The "running on" progress call is sent alongside the model; inline here
    # so the order is deterministic (see test_progress_does_not_delay_the_model).
    monkeypatch.setattr(worker_client, "_in_background", lambda fn, *a: fn(*a))
    monkeypatch.setattr(worker_client, "local_inference",
                        lambda model, system, prompt, schema=None, timeout=None, live=None: calls.append(
                            ("infer", model, timeout)) or ("{}", {}))
    monkeypatch.setattr(worker_client, "complete",
                        lambda api, token, job, attempt, key, result: calls.append(
                            ("complete", result)) or {"id": job, "status": "done"})
    return calls


JOB = {"id": "j1", "attempt_id": "a1", "capability": "TEXT_INFERENCE",
       "payload": {"model": "cloud-llm", "kind": "research_angles", "stage": "angles",
                   "system": "s", "prompt": "p"}}


def test_job_runs_on_the_resolved_model_and_reports_it(monkeypatch):
    calls = _job_harness(monkeypatch, INSTALLED)
    worker_client._run_job("http://api", "tok", JOB, None)
    kinds = [c[0] for c in calls]
    # Runtime report immediately at start (with the job) and again at the end.
    assert kinds == ["report", "progress", "infer", "report", "complete"]
    assert calls[0][1] == {"id": "j1", "kind": "TEXT_INFERENCE",
                           "model": "qwen2.5-coder:14b", "task": "research_angles",
                           "stage": "angles"}
    assert calls[1][1] == "running on qwen2.5-coder:14b"
    assert calls[2][1] == "qwen2.5-coder:14b"
    assert calls[3][1] == {}
    assert calls[4][1]["model"] == "qwen2.5-coder:14b"
    assert calls[4][1]["requested_model"] == "cloud-llm"
    assert calls[4][1]["usage"] == {}


def test_ollama_usage_maps_counts_and_duration():
    usage = worker_client._ollama_usage({
        "prompt_eval_count": 1200, "eval_count": 340, "total_duration": 2_500_000_000,
        "load_duration": 400_000_000, "eval_duration": 2_000_000_000,
    })
    assert usage == {"prompt_tokens": 1200, "completion_tokens": 340,
                     "latency_ms": 2500, "load_ms": 400, "prompt_eval_ms": 0,
                     "eval_ms": 2000, "tokens_per_second": 170.0}
    assert worker_client._ollama_usage({}) == {
        "prompt_tokens": 0, "completion_tokens": 0, "latency_ms": 0, "load_ms": 0,
        "prompt_eval_ms": 0, "eval_ms": 0, "tokens_per_second": None}


# --- native Ollama call: controls, think blocks, deadline --------------------

def _capture_chat(monkeypatch, responses):
    sent = []

    def fake_post(body, timeout):
        import copy

        sent.append((copy.deepcopy(body), timeout))
        reply = responses.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return reply

    monkeypatch.setattr(worker_client, "_post_chat", fake_post)
    return sent


def _set_controls(monkeypatch, think="", fmt="", ctx=0, keep=""):
    monkeypatch.setattr(worker_client, "OLLAMA_THINK", think)
    monkeypatch.setattr(worker_client, "OLLAMA_FORMAT", fmt)
    monkeypatch.setattr(worker_client, "OLLAMA_NUM_CTX", ctx)
    monkeypatch.setattr(worker_client, "OLLAMA_KEEP_ALIVE", keep)
    monkeypatch.setattr(worker_client, "_NO_THINK", set())
    monkeypatch.setattr(worker_client, "_NO_FORMAT", set())


def test_measured_defaults_turn_thinking_off_and_constrain_to_the_schema():
    # Defaults chosen from the owner-Mac benchmark (see worker_client.py).
    import importlib
    import os

    saved = {k: os.environ.pop(k, None)
             for k in ("CLIPDESK_OLLAMA_THINK", "CLIPDESK_OLLAMA_FORMAT")}
    try:
        fresh = importlib.reload(worker_client)
        assert fresh.OLLAMA_THINK == "false"
        assert fresh.OLLAMA_FORMAT == "schema"
    finally:
        for k, v in saved.items():
            if v is not None:
                os.environ[k] = v
        importlib.reload(worker_client)


def test_default_call_sends_no_optional_controls(monkeypatch):
    _set_controls(monkeypatch)
    sent = _capture_chat(monkeypatch, [{"message": {"content": '{"a": 1}'},
                                        "eval_count": 5}])
    text, usage = worker_client.local_inference("m", "s", "p", {"type": "object"}, timeout=42)
    body, timeout = sent[0]
    assert timeout == 42
    assert "think" not in body and "format" not in body and "keep_alive" not in body
    assert body["options"] == {"temperature": 0}
    assert text == '{"a": 1}' and usage["completion_tokens"] == 5


def test_configured_controls_are_sent(monkeypatch):
    _set_controls(monkeypatch, think="false", fmt="schema", ctx=16384, keep="30m")
    schema = {"type": "object", "properties": {"a": {"type": "integer"}}}
    sent = _capture_chat(monkeypatch, [{"message": {"content": '{"a": 1}'}}])
    worker_client.local_inference("m", "s", "p", schema)
    body = sent[0][0]
    assert body["think"] is False and body["format"] == schema
    assert body["options"]["num_ctx"] == 16384 and body["keep_alive"] == "30m"


def test_inline_think_block_is_never_handed_to_the_json_parser(monkeypatch):
    _set_controls(monkeypatch)
    _capture_chat(monkeypatch, [{"message": {
        "content": '<think>maybe {"x": 0} first</think>\n{"a": 1}', "thinking": ""}}])
    text, usage = worker_client.local_inference("m", "s", "p")
    assert text == '{"a": 1}'
    assert usage["thinking_chars"] == 0


def _http_400():
    import io
    import urllib.error

    return urllib.error.HTTPError("u", 400, "rejected", {}, io.BytesIO(b""))


def test_a_rejected_think_flag_drops_only_think_and_keeps_the_schema(monkeypatch):
    _set_controls(monkeypatch, think="false", fmt="schema")
    sent = _capture_chat(monkeypatch, [_http_400(), {"message": {"content": "{}"}}])
    worker_client.local_inference("m", "s", "p", {"type": "object"})
    assert "think" in sent[0][0] and "format" in sent[0][0]
    assert "think" not in sent[1][0] and sent[1][0]["format"] == {"type": "object"}
    # remembered: the next call to the same model does not send it again
    sent2 = _capture_chat(monkeypatch, [{"message": {"content": "{}"}}])
    worker_client.local_inference("m", "s", "p", {"type": "object"})
    assert "think" not in sent2[0][0] and "format" in sent2[0][0]


def test_a_rejected_schema_falls_back_to_unconstrained_output(monkeypatch):
    _set_controls(monkeypatch, fmt="schema")
    sent = _capture_chat(monkeypatch, [_http_400(), {"message": {"content": "{}"}}])
    worker_client.local_inference("m", "s", "p", {"type": "object"})
    assert "format" in sent[0][0] and "format" not in sent[1][0]


def test_a_400_with_no_optional_control_is_a_real_failure(monkeypatch):
    import pytest
    import urllib.error

    _set_controls(monkeypatch)
    _capture_chat(monkeypatch, [_http_400()])
    with pytest.raises(urllib.error.HTTPError):
        worker_client.local_inference("m", "s", "p")


def test_job_timeout_honours_the_cloud_deadline():
    t = worker_client._job_timeout
    assert t({}) == worker_client.INFERENCE_TIMEOUT          # older cloud: ceiling
    assert t({"deadline_epoch": 1000.0}, now=900.0) == 100.0
    assert t({"deadline_epoch": 1000.0}, now=990.0) is None  # < MIN_START_SECONDS
    assert t({"deadline_epoch": 99999.0}, now=0.0) == worker_client.INFERENCE_TIMEOUT


def test_job_past_its_deadline_is_failed_not_started(monkeypatch):
    calls = _job_harness(monkeypatch, INSTALLED)
    job = {**JOB, "payload": {**JOB["payload"], "deadline_epoch": 1.0}}
    import pytest

    with pytest.raises(RuntimeError, match="deadline passed"):
        worker_client._run_job("http://api", "tok", job, None)
    kinds = [c[0] for c in calls]
    assert "infer" not in kinds and kinds[-1] == "fail"


def test_job_inference_is_bounded_by_its_deadline(monkeypatch):
    import time as _time

    calls = _job_harness(monkeypatch, INSTALLED)
    job = {**JOB, "payload": {**JOB["payload"], "deadline_epoch": _time.time() + 120}}
    worker_client._run_job("http://api", "tok", job, None)
    infer = next(c for c in calls if c[0] == "infer")
    assert 100 < infer[2] <= 120


def test_job_without_a_usable_model_fails_with_an_actionable_error(monkeypatch):
    calls = _job_harness(monkeypatch, ["big-model:cloud"])
    try:
        worker_client._run_job("http://api", "tok", JOB, None)
    except RuntimeError as exc:
        assert "ollama pull" in str(exc)
    else:
        raise AssertionError("expected a failure")
    assert calls == [("fail", "no local text model installed; "
                              "run `ollama pull qwen2.5-coder:14b`")]


# --- token profiles -----------------------------------------------------------

class _Security:
    """Stands in for the macOS `security` tool; records every invocation."""

    def __init__(self, items=None):
        self.items = dict(items or {})
        self.calls = []

    def __call__(self, argv, **kwargs):
        self.calls.append(list(argv))
        assert argv[0] == "security", argv
        account = argv[argv.index("-a") + 1]

        class Out:
            stdout = ""

        if argv[1] == "add-generic-password":
            self.items[account] = argv[argv.index("-w") + 1]
        elif account in self.items:
            Out.stdout = self.items[account] + "\n"
        else:
            raise RuntimeError("not found")
        return Out


def _mac(monkeypatch, tmp_path, items=None):
    security = _Security(items)
    monkeypatch.setattr(worker_client.subprocess, "run", security)
    monkeypatch.setattr(worker_client.sys, "platform", "darwin")
    monkeypatch.setattr(worker_client, "TOKEN_FILE", tmp_path / "home" / "worker-token")
    monkeypatch.delenv("CLIPDESK_WORKER_TOKEN", raising=False)
    return security


def test_token_file_pairing_never_touches_the_keychain(monkeypatch, tmp_path, capsys):
    security = _mac(monkeypatch, tmp_path, {worker_client.KEYCHAIN_SERVICE: "owner-token"})
    monkeypatch.setattr(worker_client, "connect",
                        lambda api, code, fingerprint=None: {
                            "token": "cert-token", "name": "Cert Mac", "device_id": "d"})
    target = tmp_path / "profiles" / "cert.token"
    monkeypatch.setattr(sys, "argv", [
        "worker_client.py", "connect", "--api", "http://127.0.0.1:8000/", "--code", "c0de",
        "--token-file", str(target), "--no-run"])
    worker_client.main()
    assert security.calls == []                      # no keychain read or write
    assert security.items == {worker_client.KEYCHAIN_SERVICE: "owner-token"}
    assert target.read_text() == "cert-token"
    assert (target.stat().st_mode & 0o777) == 0o600
    printed = capsys.readouterr().out
    assert "cert-token" not in printed and "Cert Mac" in printed
    # Loading with the same file also bypasses the keychain entirely.
    assert worker_client.load_token(None, "http://127.0.0.1:8000", str(target)) == "cert-token"
    assert security.calls == []


def test_tokens_are_stored_per_api_and_the_legacy_item_is_preserved(monkeypatch, tmp_path):
    legacy = worker_client.KEYCHAIN_SERVICE
    security = _mac(monkeypatch, tmp_path, {legacy: "owner-token"})
    a, b = "https://app.example.com", "http://127.0.0.1:8000"
    assert worker_client.api_profile(a) != worker_client.api_profile(b)
    assert worker_client.api_profile(b) == worker_client.api_profile(b.upper() + "/")
    assert worker_client.save_token("token-b", b) == "system keychain"
    assert security.items[legacy] == "owner-token"
    assert worker_client.load_token(None, b) == "token-b"
    # An API without its own profile still falls back to the original item.
    assert worker_client.load_token(None, a) == "owner-token"
    worker_client.save_token("token-a", a)
    assert worker_client.load_token(None, a) == "token-a"
    assert worker_client.load_token(None, b) == "token-b"
    assert security.items[legacy] == "owner-token"
    assert not any(c[1] == "add-generic-password" and c[c.index("-a") + 1] == legacy
                   for c in security.calls)


def test_without_a_keychain_the_profile_file_is_private(monkeypatch, tmp_path):
    monkeypatch.setattr(worker_client.sys, "platform", "linux")
    monkeypatch.setattr(worker_client, "TOKEN_FILE", tmp_path / "worker-token")
    monkeypatch.delenv("CLIPDESK_WORKER_TOKEN", raising=False)
    (tmp_path / "worker-token").write_text("legacy")
    where = worker_client.save_token("fresh", "http://127.0.0.1:8000")
    path = tmp_path / f"worker-token-{worker_client.api_profile('http://127.0.0.1:8000')}"
    assert where == f"file {path}" and path.read_text() == "fresh"
    assert (path.stat().st_mode & 0o777) == 0o600
    assert (tmp_path / "worker-token").read_text() == "legacy"
    assert worker_client.load_token(None, "http://127.0.0.1:8000") == "fresh"
    assert worker_client.load_token(None, "http://other:1") == "legacy"


def test_connect_derives_a_unique_fingerprint_and_sends_only_the_code(monkeypatch):
    sent = {}
    monkeypatch.setattr(worker_client, "_request",
                        lambda method, url, body=None, token=None, timeout=120:
                        sent.update(url=url, body=body, token=token) or {"token": "t"})
    monkeypatch.setattr(worker_client, "detect_capabilities", lambda: ["TEXT_INFERENCE"])
    worker_client.connect("http://api", "the-code")
    first = sent["body"]["fingerprint"]
    worker_client.connect("http://api", "the-code")
    assert sent["url"] == "http://api/worker/connect" and sent["token"] is None
    assert set(sent["body"]) == {"code", "fingerprint", "capabilities"}
    assert first != sent["body"]["fingerprint"] and len(first) > 12


class _Resp:
    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def read(self):
        return b""


def test_unload_idle_models_releases_every_resident_model(monkeypatch):
    posts = []
    monkeypatch.setattr(worker_client, "_get_json", lambda url, timeout=4: {
        "models": [{"name": "qwen3.6:35b-mlx"}, {"name": "qwen3:4b"}]})
    monkeypatch.setattr(worker_client.urllib.request, "urlopen",
                        lambda req, timeout=0: posts.append(req.full_url) or _Resp())
    assert worker_client.unload_idle_models() == 2
    assert len(posts) == 2 and all(u.endswith("/api/generate") for u in posts)


def test_unload_idle_models_survives_ollama_being_down(monkeypatch):
    def boom(url, timeout=4):
        raise OSError("ollama down")

    monkeypatch.setattr(worker_client, "_get_json", boom)
    assert worker_client.unload_idle_models() == 0


def test_drain_stops_claiming_without_touching_a_running_request(monkeypatch):
    """A draining worker must finish what it owns, persist it, then stop. The
    loop only checks at the top of an iteration, so a claimed job always runs to
    completion first; with no job owned it exits before claiming another."""
    claimed = []
    monkeypatch.setattr(worker_client, "claim", lambda *a, **k: claimed.append(1))
    worker_client.run("http://api.test", "token", None, loop=False, drain=True)
    assert claimed == []
