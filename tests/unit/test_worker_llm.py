"""F1: the worker uses the shared AI client; the legacy Gemini path is gone."""
import importlib.util
import json
import sys
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "worker"))

# Reuse the copy conftest installed. A second copy of shared/llm.py means a
# second `LLMError` class, so an exception raised by one copy is not an
# instance of the other and provider tests fail only in some import orders.
llm_shared = sys.modules.get("llm_shared")
if llm_shared is None:
    _spec = importlib.util.spec_from_file_location("llm_shared", ROOT / "shared" / "llm.py")
    llm_shared = importlib.util.module_from_spec(_spec)
    _spec.loader.exec_module(llm_shared)
    sys.modules["llm_shared"] = llm_shared

from clip.llm import get_llm  # noqa: E402


def test_get_llm_is_none_without_a_key(monkeypatch):
    from worker_app.config import settings

    # The provider picker's stored values live in the DB; keep the test hermetic.
    monkeypatch.setattr("worker_app.settings_store.get", lambda key, default=None: default)
    monkeypatch.setattr("worker_app.keys._row", lambda name: None)
    monkeypatch.setattr(settings, "llm_api_key", "")
    assert get_llm() is None


def test_get_llm_returns_the_shared_client_with_a_key(monkeypatch):
    from worker_app.config import settings

    monkeypatch.setattr("worker_app.settings_store.get", lambda key, default=None: default)
    monkeypatch.setattr("worker_app.keys._row", lambda name: None)
    monkeypatch.setattr(settings, "llm_provider", "openai")
    monkeypatch.setattr(settings, "llm_api_key", "k")
    monkeypatch.setattr(settings, "llm_base_url", "http://example.invalid/v1")
    monkeypatch.setattr(settings, "llm_model", "model-x")
    llm = get_llm()
    assert llm is not None
    assert llm.model == "model-x"
    assert llm.provider == "openai"


def test_legacy_gemini_path_is_gone():
    source = (ROOT / "worker" / "clip" / "llm.py").read_text().lower()
    assert "generativelanguage" not in source
    assert "gemini" not in source


class _Handler(BaseHTTPRequestHandler):
    def do_POST(self):
        # Drain the request body, or the server's close can RST the client.
        self.rfile.read(int(self.headers.get("Content-Length", 0) or 0))
        body = json.dumps(
            {
                "choices": [{"message": {"content": '{"setup": [{"start": 1, "end": 4}]}'}}],
                "usage": {"prompt_tokens": 5, "completion_tokens": 2},
            }
        ).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


def test_shared_client_calls_the_provider_and_logs_usage():
    server = HTTPServer(("127.0.0.1", 0), _Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    usage = {}
    llm = llm_shared.OpenAICompatibleLLM(
        f"http://127.0.0.1:{server.server_port}",
        "key",
        "model",
        log_usage=lambda **kw: usage.update(kw),
    )
    schema = {
        "type": "object",
        "properties": {"setup": {"type": "array"}},
        "required": ["setup"],
    }
    result = llm.complete_json("system", "user", schema, kind="beats")
    server.shutdown()
    assert result == {"setup": [{"start": 1, "end": 4}]}
    assert usage["kind"] == "beats"
    assert usage["prompt_tokens"] == 5
    assert usage["completion_tokens"] == 2
    assert usage["fallback"] is False


def test_shared_client_retries_once_then_raises():
    class Bad(BaseHTTPRequestHandler):
        def do_POST(self):
            self.rfile.read(int(self.headers.get("Content-Length", 0) or 0))
            body = json.dumps({"choices": [{"message": {"content": "not json"}}]}).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):
            pass

    server = HTTPServer(("127.0.0.1", 0), Bad)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    llm = llm_shared.OpenAICompatibleLLM(f"http://127.0.0.1:{server.server_port}", "k", "m")
    with pytest.raises(llm_shared.LLMError):
        llm.complete_json("s", "u", None, kind="beats")
    server.shutdown()


def test_shared_client_bounds_a_trickling_response():
    """A provider that dribbles bytes must not hold a run past its timeout.

    The socket timeout resets on every chunk, so without a wall-clock bound a
    slow model can silently outlive the run's budget.
    """
    import time

    class Trickle(BaseHTTPRequestHandler):
        def do_POST(self):
            self.rfile.read(int(self.headers.get("Content-Length", 0)) or 0)
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", "100000")
            self.end_headers()
            for _ in range(1000):
                try:
                    self.wfile.write(b"{")
                    self.wfile.flush()
                except BrokenPipeError:
                    return
                time.sleep(0.05)

        def log_message(self, *args):
            pass

    server = HTTPServer(("127.0.0.1", 0), Trickle)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    llm = llm_shared.OpenAICompatibleLLM(
        f"http://127.0.0.1:{server.server_port}", "k", "m", timeout=1
    )
    started = time.monotonic()
    with pytest.raises(llm_shared.LLMError, match="timed out"):
        llm.complete_json("s", "u", None, kind="beats")
    elapsed = time.monotonic() - started
    server.shutdown()
    assert elapsed < 5, f"the call ran {elapsed:.1f}s; the deadline was not enforced"


def test_shared_client_refuses_an_unbounded_response():
    class Huge(BaseHTTPRequestHandler):
        def do_POST(self):
            self.rfile.read(int(self.headers.get("Content-Length", 0)) or 0)
            body = json.dumps({"choices": [{"message": {"content": "x" * (9 * 1024 * 1024)}}]}).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):
            pass

    server = HTTPServer(("127.0.0.1", 0), Huge)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    llm = llm_shared.OpenAICompatibleLLM(
        f"http://127.0.0.1:{server.server_port}", "k", "m", timeout=30
    )
    with pytest.raises(llm_shared.LLMError, match="too large"):
        llm.complete_json("s", "u", None, kind="beats")
    server.shutdown()


def test_the_retry_shares_one_budget_rather_than_restarts_it():
    """A stalled provider must not turn one bounded call into two.

    Measured 2026-12-05: a run waited 14+ minutes on a reply that never came,
    because each attempt got the full timeout again. The retry now spends only
    what is left of the single budget.
    """
    import time

    calls = {"n": 0}

    class FailThenTrickle(BaseHTTPRequestHandler):
        def do_POST(self):
            self.rfile.read(int(self.headers.get("Content-Length", 0)) or 0)
            calls["n"] += 1
            if calls["n"] == 1:
                body = json.dumps({"choices": [{"message": {"content": "not json"}}]}).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                return
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", "100000")
            self.end_headers()
            for _ in range(2000):
                try:
                    self.wfile.write(b"{")
                    self.wfile.flush()
                except BrokenPipeError:
                    return
                time.sleep(0.05)

        def log_message(self, *args):
            pass

    server = HTTPServer(("127.0.0.1", 0), FailThenTrickle)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    llm = llm_shared.OpenAICompatibleLLM(
        f"http://127.0.0.1:{server.server_port}", "k", "m", timeout=2
    )
    started = time.monotonic()
    with pytest.raises(llm_shared.LLMError):
        llm.complete_json("s", "u", None, kind="beats")
    elapsed = time.monotonic() - started
    server.shutdown()
    assert calls["n"] == 2, "the invalid first reply should have been retried"
    # Two independent 2 s timeouts would be ~4 s; one shared budget is ~2 s.
    assert elapsed < 3.5, f"the retry restarted the budget: {elapsed:.1f}s"


def test_native_ollama_sends_a_bounded_context_and_normalises_the_reply():
    """Ollama's OpenAI-compatible endpoint ignores `num_ctx` (measured: 8192
    requested, 65,536 allocated, 12.56 GB resident). Only /api/chat honours it
    (8,192 -> 3.88 GB), so the local client must use it."""
    import json as _json

    seen = {}

    class Native(BaseHTTPRequestHandler):
        def do_POST(self):
            seen["path"] = self.path
            raw = self.rfile.read(int(self.headers.get("Content-Length", 0)) or 0)
        # keep the body: re-read is impossible, so capture before consuming
            seen["body"] = _json.loads(raw or b"{}")
            body = _json.dumps({"message": {"content": "{\"ok\": true}"},
                                "prompt_eval_count": 11, "eval_count": 7,
                                "done": True}).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):
            pass

    server = HTTPServer(("127.0.0.1", 0), Native)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    llm = llm_shared.OpenAICompatibleLLM(
        f"http://127.0.0.1:{server.server_port}/v1", "k", "m",
        num_ctx=8192, native_ollama=True)
    out = llm.complete_json("s", "u", None, kind="k")
    server.shutdown()
    assert seen["path"] == "/api/chat", seen["path"]
    assert seen["body"]["options"]["num_ctx"] == 8192
    assert seen["body"]["stream"] is False and seen["body"]["format"] == "json"
    assert out == {"ok": True}
    assert llm.last_usage["prompt_tokens"] == 11
    assert llm.last_usage["completion_tokens"] == 7


def test_max_tokens_maps_to_num_predict_on_the_native_path():
    seen = {}

    class Native(BaseHTTPRequestHandler):
        def do_POST(self):
            raw = self.rfile.read(int(self.headers.get("Content-Length", 0)) or 0)
            seen["body"] = json.loads(raw or b"{}")
            body = json.dumps({"message": {"content": "{}"},
                               "prompt_eval_count": 1, "eval_count": 1}).encode()
            self.send_response(200)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):
            pass

    server = HTTPServer(("127.0.0.1", 0), Native)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    llm = llm_shared.OpenAICompatibleLLM(
        f"http://127.0.0.1:{server.server_port}/v1", "k", "m",
        num_ctx=4096, native_ollama=True)
    llm.complete_json("s", "u", None, max_tokens=2500)
    server.shutdown()
    assert seen["body"]["options"]["num_predict"] == 2500
    assert "max_tokens" not in seen["body"]


def test_the_openai_compatible_path_is_unchanged_when_not_native():
    seen = {}

    class Compat(BaseHTTPRequestHandler):
        def do_POST(self):
            seen["path"] = self.path
            raw = self.rfile.read(int(self.headers.get("Content-Length", 0)) or 0)
            seen["body"] = json.loads(raw or b"{}")
            body = json.dumps({"choices": [{"message": {"content": "{}"}}],
                               "usage": {"prompt_tokens": 1, "completion_tokens": 1}}).encode()
            self.send_response(200)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):
            pass

    server = HTTPServer(("127.0.0.1", 0), Compat)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    llm = llm_shared.OpenAICompatibleLLM(
        f"http://127.0.0.1:{server.server_port}/v1", "k", "m", num_ctx=8192)
    llm.complete_json("s", "u", None)
    server.shutdown()
    assert seen["path"] == "/v1/chat/completions"
    assert seen["body"]["response_format"] == {"type": "json_object"}


class _OllamaHandler(BaseHTTPRequestHandler):
    """Captures the native `/api/chat` request so the window can be asserted."""

    bodies: list = []

    def do_POST(self):
        size = int(self.headers.get("Content-Length", 0) or 0)
        type(self).bodies.append((self.path, json.loads(self.rfile.read(size) or b"{}")))
        body = json.dumps(
            {"message": {"content": '{"ok": true}'},
             "prompt_eval_count": 3, "eval_count": 2}
        ).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


def test_native_ollama_request_is_bounded_to_the_kind_window():
    _OllamaHandler.bodies = []
    server = HTTPServer(("127.0.0.1", 0), _OllamaHandler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        llm = llm_shared.OpenAICompatibleLLM(
            f"http://127.0.0.1:{server.server_port}", "", "m",
            native_ollama=True, num_ctx=16384)
        llm.complete_json("s", "u", {"type": "object"}, kind="ideate")
        path, body = _OllamaHandler.bodies[-1]
        assert path.endswith("/api/chat")
        assert body["options"]["num_ctx"] == llm_shared.CONTEXT_BUDGETS["ideate"]

        llm.complete_json("s", "u", {"type": "object"}, kind="unlisted-kind")
        assert _OllamaHandler.bodies[-1][1]["options"]["num_ctx"] == 16384
    finally:
        server.shutdown()
