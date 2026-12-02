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
    assert remote_inference._capability("topic_candidates") == "TEXT_INFERENCE"


def test_parse_output_accepts_fenced_json():
    out = remote_inference._parse_output('```json\n{"a": 1}\n```')
    assert out == {"a": 1}


def test_parse_output_rejects_prose():
    with pytest.raises(remote_inference.RemoteUnavailable):
        remote_inference._parse_output("I cannot answer that.")
