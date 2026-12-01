"""Channel verification: a reference only becomes a public channel when the
provider confirms it, identity is the canonical id, and ownership is never
set by a pasted link."""
import contextlib
import pathlib
import sys

import pytest
from fastapi import HTTPException

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "api"))
sys.path.insert(0, str(ROOT / "shared"))

from app import creators  # noqa: E402

CHANNEL = {
    "resolved_id": "UC" + "a" * 22, "resolved_handle": "@oldhandle",
    "display_name": "Example", "avatar_url": "https://img/a.jpg",
    "description": "About", "subscriber_count": 1200, "video_count": 40,
    "channel_published_at": "2019-01-02T03:04:05Z",
    "public_url": "https://www.youtube.com/channel/UC" + "a" * 22,
    "country": "GB", "default_language": "en",
}


class FakeDB:
    """Just enough of creator_channels to exercise attach and read."""

    def __init__(self):
        self.rows: dict[str, dict] = {}
        self.sql: list[str] = []
        self._result = None

    @contextlib.contextmanager
    def session(self):
        yield self

    @contextlib.contextmanager
    def cursor(self):
        yield self

    def execute(self, sql, params=()):
        self.sql.append(sql)
        self._result = None
        if "FROM creator_profiles WHERE user_id" in sql:
            self._result = ("p1",)
        elif sql.startswith("SELECT c.id FROM creator_channels"):
            hit = [r for r in self.rows.values() if r.get("resolved_id") == params[2]]
            self._result = (hit[0]["id"],) if hit else None
        elif sql.startswith("INSERT INTO creator_channels"):
            ref = params[2]
            row = next((r for r in self.rows.values() if r["channel_ref"] == ref), None)
            if row is None:
                manual = "'manual'" in sql.split("ON CONFLICT")[0]
                row = {"id": f"c{len(self.rows) + 1}", "channel_ref": ref,
                       "method": "manual" if manual else "public_reference",
                       "verified": False, "resolved_id": None, "handle": None,
                       "name": params[3] if manual else None,
                       "status": params[4] if manual else None}
                self.rows[row["id"]] = row
            self._result = (row["id"],)
        elif sql.startswith("UPDATE creator_channels SET resolved_handle"):
            row = self.rows[params[-1]]
            row.update(handle=params[0], resolved_id=params[1], name=params[2], status="ok")
            if "connection_method = CASE" in sql and row["method"] == "manual":
                row["method"] = "public_reference"
        elif sql.startswith("SELECT c.id, c.platform"):
            r = self.rows[params[1]]
            self._result = (
                r["id"], "youtube", r["channel_ref"], r["handle"], r["name"], None,
                r["method"], r["verified"], [], {}, {}, 0, 0, None,
                r["resolved_id"], None, None, None, None, None, None, None,
                r["status"], None, None, [],
            )

    def fetchone(self):
        return self._result


@pytest.fixture
def fake(monkeypatch):
    fake = FakeDB()
    monkeypatch.setattr(creators, "db", fake)
    monkeypatch.setattr(creators, "audit", lambda *a, **k: None)
    return fake


def test_nonexistent_handle_is_not_found_without_fuzzy_search(monkeypatch):
    calls = []
    monkeypatch.setattr(creators, "resolve", lambda name: "key")
    monkeypatch.setattr(creators, "_record_youtube_units", lambda units: None)

    def get_json(url):
        calls.append(url)
        return {"items": []}

    monkeypatch.setattr(creators, "_get_json", get_json)
    assert creators._youtube_lookup("@does-not-exist-xyz") == ("not_found", None)
    assert len(calls) == 1 and "forHandle=does-not-exist-xyz" in calls[0]
    assert "/search?" not in calls[0]


def test_missing_key_or_network_is_unavailable(monkeypatch):
    monkeypatch.setattr(creators, "resolve", lambda name: "")
    assert creators._youtube_lookup("@x") == ("unavailable", None)
    monkeypatch.setattr(creators, "resolve", lambda name: "key")
    monkeypatch.setattr(creators, "_get_json", lambda url: None)
    assert creators._youtube_lookup("@x") == ("unavailable", None)


def test_hidden_subscriber_count_stays_null():
    out = creators._channel_from_item({
        "id": "UC" + "b" * 22,
        "snippet": {"title": "T", "customUrl": "@t", "publishedAt": "2020-01-01T00:00:00Z"},
        "statistics": {"hiddenSubscriberCount": True, "subscriberCount": "0", "videoCount": "7"},
    })
    assert out["subscriber_count"] is None
    assert out["video_count"] == 7
    assert out["description"] is None and out["avatar_url"] is None


def test_nonexistent_handle_does_not_create_a_channel(fake, monkeypatch):
    monkeypatch.setattr(creators, "_youtube_lookup", lambda ref, **k: ("not_found", None))
    with pytest.raises(HTTPException) as err:
        creators.add_channel("u1", "@ghost", display_name="Ghost")
    assert err.value.status_code == 404
    assert fake.rows == {}
    out = creators.resolve_channel("u1", "@ghost")
    assert out == {"found": False, "provider_status": "not_found", "channel": None,
                   "already_attached": None}


def test_draft_of_unconfirmed_reference_is_planned_and_never_verified(fake, monkeypatch):
    monkeypatch.setattr(creators, "_youtube_lookup", lambda ref, **k: ("unavailable", None))
    with pytest.raises(HTTPException) as err:
        creators.add_channel("u1", "@ghost", display_name="Ghost")
    assert err.value.status_code == 503
    out = creators.add_channel("u1", "@ghost", display_name="Ghost", allow_draft=True)
    assert out["connection_type"] == "planned"
    assert out["ownership_state"] == "unverified" and out["verified_ownership"] is False
    assert out["provider_status"] == "pending" and out["freshness"] == "unknown"
    assert out["resolved_id"] is None and out["subscribers"] is None
    assert not any("verified_ownership = true" in s for s in fake.sql)


def test_public_reference_never_sets_ownership(fake, monkeypatch):
    monkeypatch.setattr(creators, "_youtube_lookup", lambda ref, **k: ("ok", dict(CHANNEL)))
    out = creators.add_channel("u1", "https://youtube.com/@oldhandle")
    assert out["connection_type"] == "public_reference"
    assert out["ownership_state"] == "unverified"
    assert not any("verified_ownership = true" in s or "ownership_state = 'verified'" in s
                   for s in fake.sql)


def test_duplicate_attach_by_resolved_id_returns_existing_row(fake, monkeypatch):
    monkeypatch.setattr(creators, "_youtube_lookup", lambda ref, **k: ("ok", dict(CHANNEL)))
    first = creators.add_channel("u1", "@oldhandle")
    assert first["already_attached"] is False
    renamed = dict(CHANNEL, resolved_handle="@newhandle")
    monkeypatch.setattr(creators, "_youtube_lookup", lambda ref, **k: ("ok", renamed))
    second = creators.add_channel("u1", "https://www.youtube.com/@newhandle")
    assert second["id"] == first["id"] and second["already_attached"] is True
    assert len(fake.rows) == 1
    assert second["handle"] == "@newhandle"
    assert second["channel_ref"] == "@oldhandle"  # the row key is stable
    assert creators.resolve_channel("u1", "@newhandle")["already_attached"] == first["id"]


def test_freshness_is_computed_from_stored_facts():
    import datetime

    now = datetime.datetime.now(datetime.timezone.utc)
    assert creators._freshness("manual", None, None) == ("n/a", "unknown")
    assert creators._freshness("public_reference", None, None) == ("pending", "unknown")
    assert creators._freshness("public_reference", now, "ok") == ("ok", "fresh")
    old = now - datetime.timedelta(hours=30)
    assert creators._freshness("public_reference", old, "ok") == ("stale", "stale")
    assert creators._freshness("oauth", now, "failed") == ("failed", "fresh")
