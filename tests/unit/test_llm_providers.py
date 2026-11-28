"""Provider clients must accept the router's per-call model override."""
import pathlib
import sys

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "api"))
sys.path.insert(0, str(ROOT / "shared"))

from app.llm.base import LLMError  # noqa: E402
from app.llm.recorded import RecordedLLM  # noqa: E402
from app.llm.stub import StubLLM  # noqa: E402


def test_recorded_provider_accepts_a_model_override(tmp_path):
    path = tmp_path / "recorded.json"
    path.write_text('{"research": {"ideas": []}, "cards": {"cards": []}}')
    llm = RecordedLLM(str(path))
    assert llm.complete_json("s", "u", kind="research", model="16k") == {"ideas": []}


def test_stub_provider_accepts_a_model_override():
    with pytest.raises(LLMError):
        StubLLM().complete_json("s", "u", kind="research", model="16k")
