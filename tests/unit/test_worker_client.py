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
    assert "CREATIVE_INFERENCE" in caps
    assert "VISION_INFERENCE" not in caps
    assert "VIDEO_RENDER" not in caps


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
    monkeypatch.setattr(worker_client, "local_inference",
                        lambda model, system, prompt, schema=None: calls.append(
                            ("infer", model)) or "{}")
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
