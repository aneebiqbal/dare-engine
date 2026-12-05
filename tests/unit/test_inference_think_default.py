"""Inference defaults: reasoning off unless a caller asks for it.

Measured 2026-12-05 on qwen3:4b: thinking on cost 413.6 s and 10,289 completion
tokens for one ideation call; thinking off with a schema-constrained reply cost
35-39 s and ~1,100. A default of "model decides" is therefore a 10x latency and
token regression on every direct API path that does not pass `think`.
"""
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "api"))
sys.path.insert(0, str(ROOT / "local"))
sys.path.insert(0, str(ROOT / "shared"))

from app import ai  # noqa: E402
import research_local  # noqa: E402

UID = "00000000-0000-0000-0000-000000000001"


class _FakeLLM:
    def __init__(self):
        self.kwargs = None

    def complete_json(self, system, prompt, schema=None, **kwargs):
        self.kwargs = kwargs
        # `get_llm().complete_json` is the parsing client; run_ai expects a dict.
        return {"ok": True}


class _Cursor:
    def __enter__(self):
        return self

    def __exit__(self, *_exc):
        return False

    def execute(self, *_a, **_k):
        pass


class _Connection:
    def __enter__(self):
        return self

    def __exit__(self, *_exc):
        return False

    def cursor(self):
        return _Cursor()


class _QuietDB:
    """The usage row is bookkeeping; these tests assert the model request."""

    def session(self, *_a, **_k):
        return _Connection()

    def write_one(self, *_a, **_k):
        pass


def _no_real_worker(monkeypatch):
    monkeypatch.setattr("app.execution.is_remote", lambda: False)
    monkeypatch.setattr(ai, "_record_usage", lambda *a, **k: None)


def test_run_ai_defaults_to_thinking_off(monkeypatch):
    fake = _FakeLLM()
    monkeypatch.setattr(ai, "get_llm", lambda: fake)
    monkeypatch.setattr(ai, "db", _QuietDB())
    _no_real_worker(monkeypatch)

    result, fallback = ai.run_ai(
        {"id": UID}, "lab", "ideate", "system", "prompt", {"type": "object"})
    assert result == {"ok": True} and fallback is False
    assert fake.kwargs["think"] is False


def test_run_ai_honours_an_explicit_reasoning_request(monkeypatch):
    fake = _FakeLLM()
    monkeypatch.setattr(ai, "get_llm", lambda: fake)
    monkeypatch.setattr(ai, "db", _QuietDB())
    _no_real_worker(monkeypatch)

    ai.run_ai({"id": UID}, "lab", "ideate", "s", "p", None, think=True)
    assert fake.kwargs["think"] is True


def test_the_shared_client_module_is_not_duplicated():
    """A second copy of shared/llm.py means a second LLMError class, so an
    exception raised by one copy fails `except`/`pytest.raises` written against
    the other — the real cause of the intermittent provider-conformance failure."""
    import sys

    from app.llm.base import LLMError

    # The contract: an exception the client raises must be catchable as the
    # `LLMError` callers import. Two module copies would make it a different
    # class and break every `except` in the app.
    assert research_local.llm_shared.LLMError is LLMError
    assert sys.modules["llm_shared"].LLMError is LLMError


def test_the_direct_local_path_sends_thinking_off(monkeypatch):
    seen = {}

    class _Client:
        def __init__(self, *_a, **_k):
            pass

        def complete_json(self, system, prompt, schema=None, **kwargs):
            seen.update(kwargs)
            return {"ok": True}

    # research_local loads its own copy of the shared client, so patch that one.
    monkeypatch.setattr(research_local.llm_shared, "OpenAICompatibleLLM", _Client)
    result, fallback = research_local.local_ai(
        {"id": UID}, "lab", "ideate", "system", "prompt", {"type": "object"})
    assert result == {"ok": True} and fallback is False
    assert seen["think"] is False
