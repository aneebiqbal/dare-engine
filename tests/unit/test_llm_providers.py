"""Provider clients must accept the router's per-call model override."""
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


class _ArrayLLM(OpenAICompatibleLLM):
    def _post(self, messages, model=None, max_tokens=None, think=None,
              timeout=None, kind=None):
        return {"choices": [{"message": {"content":
                                          '[{"beat": "a", "point": "p"}]'}}],
                "usage": {"prompt_tokens": 1, "completion_tokens": 1}}


def test_recorded_provider_accepts_a_model_override(tmp_path):
    path = tmp_path / "recorded.json"
    path.write_text('{"research": {"ideas": []}, "cards": {"cards": []}}')
    llm = RecordedLLM(str(path))
    assert llm.complete_json("s", "u", kind="research", model="16k") == {"ideas": []}


def test_stub_provider_accepts_a_model_override():
    with pytest.raises(LLMError):
        StubLLM().complete_json("s", "u", kind="research", model="16k")


def test_a_bare_array_is_normalised_for_a_single_property_schema():
    """Local parity with the remote worker's outline normalisation.

    A chat model can answer an outline schema with a bare array; the local
    client discarded it as "no valid script outline" while the remote worker
    accepted it.
    """
    schema = {"type": "object", "required": ["beats"],
              "properties": {"beats": {"type": "array"}}}
    out = _ArrayLLM("http://127.0.0.1:1/v1", "k", "m").complete_json("s", "u", schema=schema)
    assert out == {"beats": [{"beat": "a", "point": "p"}]}


def test_a_non_object_without_a_schema_is_still_refused():
    with pytest.raises(LLMError):
        _ArrayLLM("http://127.0.0.1:1/v1", "k", "m").complete_json("s", "u")


class _TextLLM(OpenAICompatibleLLM):
    def _post(self, messages, model=None, max_tokens=None, think=None,
              timeout=None, kind=None, json_mode=True):
        self.last_json_mode = json_mode
        content = '{"ok": true}' if json_mode else '<!DOCTYPE html><script>1</script>'
        return {"choices": [{"message": {"content": content}}],
                "usage": {"prompt_tokens": 2, "completion_tokens": 3}}


def test_complete_text_is_not_forced_into_json():
    """A demonstration page is a raw artifact; JSON forcing broke every demo."""
    llm = _TextLLM("http://127.0.0.1:1/v1", "k", "m")
    out = llm.complete_text("s", "u")
    assert out.startswith("<!DOCTYPE")
    assert llm.last_json_mode is False


def test_complete_json_still_forces_json():
    llm = _TextLLM("http://127.0.0.1:1/v1", "k", "m")
    llm.complete_json("s", "u")
    assert llm.last_json_mode is True


def test_stub_text_is_refused():
    with pytest.raises(LLMError):
        StubLLM().complete_text("s", "u")
