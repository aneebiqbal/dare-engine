"""Creative memory is per channel and only its owner may read or steer it."""
import pathlib
import sys

import pytest
from fastapi import HTTPException

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "api"))
sys.path.insert(0, str(ROOT / "shared"))

from app import creative_memory, creators  # noqa: E402

OWNED = "11111111-1111-1111-1111-111111111111"
FOREIGN = "22222222-2222-2222-2222-222222222222"


@pytest.fixture
def ownership(monkeypatch):
    def owned(user, channel_id):
        if channel_id != OWNED:
            raise HTTPException(404, "channel not found")
        return channel_id
    monkeypatch.setattr(creators, "_owned_channel_id", owned)
    monkeypatch.setattr(creative_memory, "current_user", lambda request: {"id": "u1"})


def test_foreign_channel_memory_cannot_be_read(ownership, monkeypatch):
    monkeypatch.setattr(creative_memory, "retrieve", lambda *a, **k: pytest.fail("read a foreign channel"))
    with pytest.raises(HTTPException) as exc:
        creative_memory.get_memory(None, channel_id=FOREIGN)
    assert exc.value.status_code == 404


def test_foreign_channel_cannot_be_steered(ownership, monkeypatch):
    monkeypatch.setattr(creative_memory, "record_signal", lambda *a, **k: pytest.fail("wrote a foreign channel"))
    with pytest.raises(HTTPException) as exc:
        creative_memory.post_signal(None, {"signal": sorted(creative_memory.SIGNALS)[0],
                                           "channel_id": FOREIGN})
    assert exc.value.status_code == 404


def test_owner_still_reads_and_writes(ownership, monkeypatch):
    monkeypatch.setattr(creative_memory, "retrieve", lambda channel_id, *a, **k: [{"channel": channel_id}])
    assert creative_memory.get_memory(None, channel_id=OWNED)["items"] == [{"channel": OWNED}]
    seen = {}
    monkeypatch.setattr(creative_memory, "record_signal",
                        lambda user_id, channel_id, *a, **k: seen.update(channel=channel_id) or {"ok": True})
    creative_memory.post_signal(None, {"signal": sorted(creative_memory.SIGNALS)[0], "channel_id": OWNED})
    assert seen["channel"] == OWNED


def test_retrieve_never_falls_back_to_every_channel(monkeypatch):
    calls = []

    def read(sql, params):
        calls.append(sql)
        raise RuntimeError("column topic_id does not exist")
    monkeypatch.setattr(creative_memory.db, "read", read)
    assert creative_memory.retrieve(OWNED, "ideation") == []
    assert calls and all("channel_id = %s" in sql for sql in calls)
