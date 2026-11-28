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


def test_stub_never_invents_output():
    with pytest.raises(LLMError):
        StubLLM().complete_json("s", "u", kind="cards")
