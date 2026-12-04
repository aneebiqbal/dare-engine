"""Channel personas: list, create, activate, version stamping. Hermetic in-memory DB."""
import contextlib
import json
import pathlib
import sys
import uuid

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "api"))
sys.path.insert(0, str(ROOT / "shared"))

from app import channel_personas as cp  # noqa: E402
from app import creators  # noqa: E402
from fastapi import HTTPException  # noqa: E402

CHANNEL = "11111111-1111-1111-1111-111111111111"
USER = "u1"
PROFILE = "p1"


class MemoryDB:
    def __init__(self):
        self.channels = {
            CHANNEL: {
                "profile_id": PROFILE,
                "persona": {"tone": "calm"},
                "strategy": {"pillars": ["tech"]},
                "persona_version": 2,
                "strategy_version": 3,
                "active_persona_id": None,
            }
        }
        self.profiles = {PROFILE: {"user_id": USER}}
        self.personas: dict[str, dict] = {}
        self.versions: list[dict] = []

    def add_default_persona(self):
        pid = str(uuid.uuid4())
        ch = self.channels[CHANNEL]
        self.personas[pid] = {
            "id": pid,
            "channel_id": CHANNEL,
            "name": "Default",
            "persona": dict(ch["persona"]),
            "strategy": dict(ch["strategy"]),
            "persona_version": ch["persona_version"],
            "strategy_version": ch["strategy_version"],
            "is_active": True,
        }
        ch["active_persona_id"] = pid
        return pid

    @contextlib.contextmanager
    def session(self):
        yield self

    def cursor(self):
        return self

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def execute(self, sql, params=()):
        self._last = None
        self._all = []
        s = " ".join(sql.split())
        if "FROM creator_channels WHERE id = %s AND profile_id IN" in s:
            ch = self.channels.get(params[0])
            if ch and self.profiles.get(ch["profile_id"], {}).get("user_id") == params[1]:
                self._last = (params[0],)
            else:
                self._last = None
        elif s.startswith("SELECT active_persona_id FROM creator_channels"):
            self._last = (self.channels[params[0]]["active_persona_id"],)
        elif "FROM channel_personas WHERE channel_id = %s AND is_active" in s:
            for p in self.personas.values():
                if p["channel_id"] == params[0] and p["is_active"]:
                    self._last = self._persona_row(p)
                    return
            self._last = None
        elif "FROM creator_channels WHERE id = %s FOR UPDATE" in s:
            ch = self.channels.get(params[0])
            self._last = (ch["active_persona_id"],) if ch else None
        elif "SELECT persona, strategy, COALESCE(persona_version" in s and "FROM creator_channels" in s:
            ch = self.channels[params[0]]
            self._last = (ch["persona"], ch["strategy"], ch["persona_version"], ch["strategy_version"])
        elif s.startswith("INSERT INTO channel_personas") and "RETURNING id" in s:
            def _j(v):
                return json.loads(v) if isinstance(v, str) else (v or {})

            pid = str(uuid.uuid4())
            # Default ensure: (channel_id, persona, strategy, pv, sv) + name 'Default'
            if "'Default'" in s and len(params) == 5:
                self.personas[pid] = {
                    "id": pid, "channel_id": params[0], "name": "Default",
                    "persona": _j(params[1]), "strategy": _j(params[2]),
                    "persona_version": params[3], "strategy_version": params[4],
                    "is_active": True,
                }
                self.channels[params[0]]["active_persona_id"] = pid
            else:
                # create_persona: (channel_id, name, persona, strategy, pv, sv)
                self.personas[pid] = {
                    "id": pid, "channel_id": params[0], "name": params[1],
                    "persona": _j(params[2]), "strategy": _j(params[3]),
                    "persona_version": params[4], "strategy_version": params[5],
                    "is_active": False,
                }
            self._last = (pid,)
        elif "UPDATE creator_channels SET active_persona_id" in s:
            self.channels[params[1]]["active_persona_id"] = params[0]
        elif "FROM channel_personas WHERE channel_id = %s ORDER BY" in s:
            rows = [p for p in self.personas.values() if p["channel_id"] == params[0]]
            rows.sort(key=lambda p: (not p["is_active"], p["name"]))
            self._all = [self._persona_row(p) for p in rows]
        elif "SELECT channel_id, persona, strategy, persona_version, strategy_version FROM channel_personas WHERE id" in s:
            p = self.personas.get(str(params[0]))
            self._last = (
                (p["channel_id"], p["persona"], p["strategy"],
                 p["persona_version"], p["strategy_version"]) if p else None
            )
        elif "SELECT persona, strategy, persona_version, strategy_version FROM channel_personas WHERE id" in s:
            p = self.personas.get(str(params[0]))
            self._last = (
                (p["persona"], p["strategy"], p["persona_version"], p["strategy_version"])
                if p else None
            )
        elif "id, channel_id, name, persona, strategy, persona_version" in s and "FROM channel_personas WHERE id" in s:
            p = self.personas.get(str(params[0]))
            self._last = self._persona_row(p) if p else None
        elif "SELECT is_active FROM channel_personas WHERE id" in s:
            p = self.personas.get(str(params[0]))
            self._last = (p["is_active"],) if p and p["channel_id"] == params[1] else None
        elif "SELECT id FROM channel_personas WHERE id" in s and "AND channel_id" in s:
            p = self.personas.get(str(params[0]))
            self._last = (p["id"],) if p and p["channel_id"] == params[1] else None
        elif "UPDATE channel_personas SET is_active = false" in s:
            for p in self.personas.values():
                if p["channel_id"] == params[0]:
                    p["is_active"] = False
        elif "UPDATE channel_personas SET is_active = true" in s:
            self.personas[str(params[0])]["is_active"] = True
        elif "UPDATE channel_personas SET name" in s:
            self.personas[str(params[1])]["name"] = params[0]
        elif "FROM channel_personas WHERE id = %s" in s and "is_active" in s and "ORDER BY" not in s:
            p = self.personas.get(str(params[0]))
            col = "strategy_version" if "strategy_version" in s else "persona_version"
            self._last = (p[col], p["is_active"]) if p else None
        elif "UPDATE channel_personas SET persona" in s or "UPDATE channel_personas SET strategy" in s:
            p = self.personas.get(str(params[2]))
            def _j(v):
                return json.loads(v) if isinstance(v, str) else v
            if "persona" in s and "strategy" not in s.split("SET", 1)[-1][:40]:
                p["persona"] = _j(params[0])
                p["persona_version"] = params[1]
            elif "SET strategy" in s or "strategy =" in s:
                p["strategy"] = _j(params[0])
                p["strategy_version"] = params[1]
            else:
                p["persona"] = _j(params[0])
                p["persona_version"] = params[1]
        elif "UPDATE creator_channels SET persona" in s and "active_persona_id" in s:
            ch = self.channels[str(params[5])]
            def _j(v):
                return json.loads(v) if isinstance(v, str) else v
            ch["persona"] = _j(params[0])
            ch["strategy"] = _j(params[1])
            ch["persona_version"] = params[2]
            ch["strategy_version"] = params[3]
            ch["active_persona_id"] = str(params[4])
        elif "UPDATE creator_channels SET persona" in s:
            ch = self.channels[str(params[-1])]
            def _j(v):
                return json.loads(v) if isinstance(v, str) else v
            ch["persona"] = _j(params[0])
            ch["persona_version"] = params[1]
            if len(params) >= 4:
                # optional strategy fields depending on SQL shape
                pass
        elif "UPDATE creator_channels SET strategy" in s:
            ch = self.channels[str(params[-1])]
            def _j(v):
                return json.loads(v) if isinstance(v, str) else v
            ch["strategy"] = _j(params[0])
            ch["strategy_version"] = params[1]
        elif "INSERT INTO creator_channel_versions" in s:
            payload = params[4] if len(params) > 4 else params[-1]
            self.versions.append({
                "channel_id": str(params[0]),
                "persona_id": str(params[1]) if len(params) > 4 else None,
                "kind": params[2] if len(params) > 4 else params[1],
                "version": params[3] if len(params) > 4 else params[2],
                "payload": json.loads(payload) if isinstance(payload, str) else payload,
            })
    def _persona_row(self, p):
        return (
            uuid.UUID(p["id"]),
            uuid.UUID(p["channel_id"]),
            p["name"],
            p["persona"],
            p["strategy"],
            p["persona_version"],
            p["strategy_version"],
            p["is_active"],
            None,
            None,
        )

    def fetchone(self):
        return self._last

    def fetchall(self):
        return self._all


@pytest.fixture
def mem(monkeypatch):
    db = MemoryDB()
    pid = db.add_default_persona()
    monkeypatch.setattr(cp, "db", db)
    monkeypatch.setattr(creators, "db", db)
    monkeypatch.setattr(cp, "audit", lambda *a, **k: None)
    monkeypatch.setattr(creators, "dashboard", type("D", (), {"invalidate": staticmethod(lambda *a: None)})())
    return db, pid


def test_list_creates_default_when_missing(mem):
    db, pid = mem
    db.personas.clear()
    db.channels[CHANNEL]["active_persona_id"] = None
    out = cp.list_personas(USER, CHANNEL)
    assert out["active_persona_id"]
    assert len(out["items"]) == 1
    assert out["items"][0]["name"] == "Default"
    assert out["items"][0]["persona_version"] == 2


def test_create_and_activate_second_persona(mem):
    db, default_id = mem
    alt = cp.create_persona(USER, CHANNEL, {"name": "Experimental", "copy_active": False,
                                            "persona": {"tone": "bold"}, "strategy": {}})
    assert alt["name"] == "Experimental"
    assert alt["persona_version"] == 0
    assert not alt["is_active"]
    activated = cp.activate_persona(USER, CHANNEL, alt["id"])
    assert activated["is_active"]
    ch = db.channels[CHANNEL]
    assert ch["persona"] == {"tone": "bold"}
    assert ch["active_persona_id"] == alt["id"]
    # Switching back restores the default persona snapshot on the channel.
    restored = cp.activate_persona(USER, CHANNEL, default_id)
    assert restored["persona"] == {"tone": "calm"}


def test_save_version_stamps_active_persona_and_channel(mem):
    db, pid = mem
    with db.session() as conn:
        with conn.cursor() as cur:
            v = creators._save_version(cur, CHANNEL, "persona", {"tone": "warm"}, USER)
    assert v == 3
    assert db.personas[pid]["persona_version"] == 3
    assert db.channels[CHANNEL]["persona_version"] == 3
    assert db.versions[-1]["persona_id"] == pid


def test_update_inactive_persona_does_not_touch_channel(mem):
    db, pid = mem
    alt = cp.create_persona(USER, CHANNEL, {"name": "Side", "copy_active": False,
                                            "persona": {}, "strategy": {}})
    before = dict(db.channels[CHANNEL]["persona"])
    out = cp.update_persona(USER, CHANNEL, alt["id"], {"persona": {"tone": "edgy"}})
    assert out["persona"]["tone"] == "edgy"
    assert db.channels[CHANNEL]["persona"] == before


def test_unknown_channel_is_404(mem):
    with pytest.raises(HTTPException) as exc:
        cp.list_personas(USER, "22222222-2222-2222-2222-222222222222")
    assert exc.value.status_code == 404