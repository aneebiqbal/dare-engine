"""Reference channels: keyless resolution of an explicit channel id or URL."""
from __future__ import annotations

import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "api"))
sys.path.insert(0, str(ROOT / "shared"))

from app import references  # noqa: E402

CHANNEL = "UC" + "a" * 22


def test_a_bare_channel_id_resolves_without_any_api(monkeypatch):
    def boom(ref):
        raise AssertionError(f"the Data API must not be called for a channel id: {ref}")

    monkeypatch.setattr(references.creators, "_youtube_public", boom)
    got = references._resolve(CHANNEL)
    assert got and got["resolved_id"] == CHANNEL


def test_a_channel_url_resolves_without_any_api(monkeypatch):
    monkeypatch.setattr(references.creators, "_youtube_public",
                        lambda ref: (_ for _ in ()).throw(AssertionError("api called")))
    got = references._resolve(f"https://www.youtube.com/channel/{CHANNEL}")
    assert got and got["resolved_id"] == CHANNEL


def test_a_bare_handle_still_uses_the_permitted_api(monkeypatch):
    seen = []
    monkeypatch.setattr(references.creators, "_youtube_public",
                        lambda ref: seen.append(ref) or {"resolved_id": "UCxyz"})
    got = references._resolve("@somehandle")
    assert seen == ["@somehandle"]
    assert got == {"resolved_id": "UCxyz"}


def test_a_resolved_id_yields_a_public_upload_feed():
    from app import connectors

    assert connectors.reference_feed_url(CHANNEL) == (
        "https://www.youtube.com/feeds/videos.xml?channel_id=" + CHANNEL)
    assert connectors.reference_feed_url(None) is None
    assert connectors.reference_feed_url("not-a-channel") is None
