"""Provider adapter contract: one interface, no silent special cases.

The Cycle 5 `TypeError` on the router's `model` override showed what happens
when an adapter drifts from the shared contract. These tests are the conformance
gate for every provider the router may select.
"""
import inspect
import pathlib
import sys

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "api"))
sys.path.insert(0, str(ROOT / "shared"))

from app.llm.base import LLMError  # noqa: E402
from app.llm.openai_compat import OpenAICompatibleLLM  # noqa: E402
from app.llm.recorded import RecordedLLM  # noqa: E402
from app.llm.stub import StubLLM  # noqa: E402

PROVIDERS = (RecordedLLM, StubLLM, OpenAICompatibleLLM)
REQUIRED = {"system", "user", "schema", "kind", "model"}


@pytest.mark.parametrize("provider", PROVIDERS, ids=lambda c: c.__name__)
def test_adapter_accepts_the_router_contract(provider):
    params = set(inspect.signature(provider.complete_json).parameters)
    assert REQUIRED <= params, f"{provider.__name__} is missing {REQUIRED - params}"


def test_unreachable_provider_reports_llm_error_not_a_crash():
    client = OpenAICompatibleLLM("http://127.0.0.1:1/v1", "key", "model", timeout=2)
    with pytest.raises(LLMError):
        client.complete_json("s", "u", kind="research", model="override")


@pytest.mark.parametrize("error", [
    ConnectionResetError("reset by peer"),
    BrokenPipeError("pipe closed"),
    OSError("raw socket failure"),
    EOFError("closed mid-reply"),
], ids=lambda e: type(e).__name__)
def test_a_raw_socket_error_is_an_llm_error(monkeypatch, error):
    """A loaded host can surface a reset connection straight from the socket
    layer, bypassing urllib's URLError wrapper. Callers must still see one
    honest failure type (found intermittent 2026-12-05)."""

    def boom(*_a, **_k):
        raise error

    monkeypatch.setattr("urllib.request.urlopen", boom)
    client = OpenAICompatibleLLM("http://127.0.0.1:1/v1", "key", "model", timeout=2)
    with pytest.raises(LLMError):
        client.complete_json("s", "u", kind="research", model="override")


def test_a_non_json_reply_is_an_llm_error(monkeypatch):
    """A provider (or a captive portal) that answers with HTML used to raise
    JSONDecodeError out of the transport."""

    class _Reply:
        def __enter__(self):
            return self

        def __exit__(self, *_exc):
            return False

        def read1(self, _n):
            return b"<html>not json</html>" if not getattr(self, "sent", False) else b""

    reply = _Reply()

    def one_shot(*_a, **_k):
        reply.sent = True
        return reply

    monkeypatch.setattr("urllib.request.urlopen", one_shot)
    client = OpenAICompatibleLLM("http://127.0.0.1:1/v1", "key", "model", timeout=2)
    with pytest.raises(LLMError):
        client.complete_json("s", "u", kind="research", model="override")


def test_stub_never_invents_output():
    with pytest.raises(LLMError):
        StubLLM().complete_json("s", "u", kind="cards")


def test_a_call_budget_bounds_the_call_without_mutating_the_shared_client(monkeypatch):
    """Concurrent runs each have their own deadline, so the bound is a call
    parameter. A shared `timeout` field let one thread's budget cut another
    thread's call short (measured 2026-12-06: a 360 s treatment timed out at
    169 s because another run had written the field)."""
    client = OpenAICompatibleLLM("http://127.0.0.1:1/v1", "key", "model", timeout=600)
    seen = []

    def fake_post(messages, model=None, max_tokens=None, think=None, timeout=None,
                  kind=None):
        seen.append(timeout)
        return {"choices": [{"message": {"content": '{"ok": true}'}}], "usage": {}}

    monkeypatch.setattr(client, "_post", fake_post)
    out = client.complete_json(
        "s", "u", kind="story_treatment",
        schema={"type": "object", "properties": {"ok": {"type": "boolean"}},
                "required": ["ok"]},
        timeout=120)
    assert out == {"ok": True}
    assert seen == [120.0]
    assert client.timeout == 600
