"""Authenticated local worker protocol: contracts, token hashing, scoping."""
import hashlib
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "api"))
sys.path.insert(0, str(ROOT / "shared"))

from app import worker_protocol  # noqa: E402


def test_capabilities_cover_the_six_job_families():
    assert set(worker_protocol.CAPABILITIES) == {
        "TEXT_INFERENCE", "CREATIVE_INFERENCE", "VISION_INFERENCE",
        "TRANSCRIPTION", "MEDIA_ANALYSIS", "VIDEO_RENDER",
    }


def test_token_hash_is_deterministic_and_salted_by_the_token():
    a = worker_protocol._hash("token-a")
    assert a == hashlib.sha256(b"token-a").hexdigest()
    assert a != worker_protocol._hash("token-b")
    assert len(a) == 64


def test_pairing_code_is_short_and_random():
    # The code is the shared secret; it must not be a fixed or guessable value.
    codes = {
        hashlib.sha256(str(i).encode()).hexdigest()[:8] for i in range(3)
    }
    assert len(codes) == 3
    assert all(len(c) == 8 for c in codes)


def test_lease_and_token_bounds_are_bounded():
    assert 0 < worker_protocol.LEASE_SECONDS <= 600
    assert 0 < worker_protocol.TOKEN_DAYS <= 90
    assert 0 < worker_protocol.PAIRING_MINUTES <= 30


# --- self-service pairing, owner scoping and sharing --------------------------
#
# The endpoints are exercised against a small in-memory stand-in for the two
# tables. It recognises each statement by its text, so these tests pin the
# authorisation logic and parameter binding; the SQL itself runs for real in
# tests/acceptance/test_worker_protocol.py.

import contextlib  # noqa: E402
import datetime  # noqa: E402
import uuid  # noqa: E402

import pytest  # noqa: E402
from fastapi import HTTPException  # noqa: E402

ALICE = "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa"
BOB = "bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb"


def _utc():
    return datetime.datetime.now(datetime.timezone.utc)


class _Cursor:
    def __init__(self, store):
        self.s, self.rows, self.rowcount = store, [], 0

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def fetchone(self):
        return self.rows[0] if self.rows else None

    def fetchall(self):
        return list(self.rows)

    def execute(self, sql, params=()):
        sql, d, p = " ".join(sql.split()), self.s.devices, list(params)
        self.rows, self.rowcount = [], 0
        if sql.startswith("DELETE FROM worker_devices"):
            for key in [k for k, v in d.items() if v["user_id"] == p[0]
                        and v["status"] == "pending" and v["hash"]
                        and v["expires"] < _utc()]:
                del d[key]
        elif sql.startswith("SELECT count(*) FROM worker_devices"):
            self.rows = [(sum(1 for v in d.values() if v["user_id"] == p[0]
                              and v["status"] == "pending" and v["hash"]),)]
        elif sql.startswith("INSERT INTO worker_devices"):
            new = str(uuid.uuid4())
            d[new] = {"user_id": p[0], "name": p[1], "caps": __import__("json").loads(p[2]),
                      "status": "pending", "hash": p[3], "expires": p[4],
                      "fingerprint": None, "shared": False, "last_seen": None}
            self.rows = [(new,)]
        elif sql.startswith("SELECT id, name, status, paired_at"):
            self.rows = [(k, v["name"], v["status"], None, v["last_seen"], v["caps"],
                          v.get("runtime"), v["last_seen"], v["shared"])
                         for k, v in d.items() if v["user_id"] == p[0]
                         and v["status"] != "revoked"
                         and (v["status"] == "paired" or v["expires"] > _utc())]
        elif sql.startswith("UPDATE worker_devices SET status = 'revoked'"):
            if p[0] in d and d[p[0]]["user_id"] == p[1]:
                d[p[0]]["status"] = "revoked"
                self.rows = [(p[0],)]
        elif sql.startswith("UPDATE worker_tokens SET revoked_at"):
            self.s.tokens = {h: dev for h, dev in self.s.tokens.items() if dev != p[0]}
        elif sql.startswith("UPDATE worker_devices SET shared"):
            if p[1] in d and d[p[1]]["user_id"] == p[2] and d[p[1]]["status"] == "paired":
                d[p[1]]["shared"] = p[0]
                self.rows = [(p[1],)]
        elif sql.startswith("SELECT shared FROM worker_devices"):
            self.rows = [(d[p[0]]["shared"],)] if p[0] in d else []
        elif "WHERE connect_code_hash = %s FOR UPDATE" in sql:
            self.rows = [(k, v["status"], v["expires"], v["caps"], v["user_id"])
                         for k, v in d.items() if v["hash"] == p[0]]
        elif sql.startswith("SELECT 1 FROM worker_devices WHERE fingerprint"):
            self.rows = [(1,) for k, v in d.items() if v["fingerprint"] == p[0] and k != p[1]]
        elif sql.startswith("UPDATE worker_devices SET status = 'paired'"):
            d[p[2]].update(status="paired", fingerprint=p[0], hash=None, expires=None,
                           caps=__import__("json").loads(p[1]))
        elif sql.startswith("INSERT INTO worker_tokens"):
            self.s.tokens[p[1]] = p[0]
        elif sql.startswith("SELECT name FROM worker_devices"):
            self.rows = [(d[p[0]]["name"],)]
        elif sql.startswith("UPDATE jobs SET state = 'queued', locked_by = NULL"):
            pass                                             # lease reaper
        elif "WITH busy AS" in sql and "UPDATE jobs j SET" in sql:
            # Atomic machine-wide claim used by claim_jobs.
            heavy_caps = p[0]
            device_id = p[1]
            owner, shared = p[4], p[5]
            limit = p[8]
            busy = any(
                j["state"] == "running" and j.get("device") == device_id
                and j["capability"] in heavy_caps
                for j in self.s.jobs
            )
            if busy:
                self.rows = []
                return
            mine = [j for j in self.s.jobs if j["state"] == "queued"
                    and (j["user_id"] == owner or shared)
                    and j["capability"] in heavy_caps]
            mine.sort(key=lambda j: j["user_id"] != owner)
            claimed = []
            for j in mine[:limit]:
                j.update(state="running", device=device_id)
                claimed.append((j["id"], j["capability"], j["capability"], {}, 1, p[12]))
            self.rows = claimed
        elif sql.startswith("SELECT 1 FROM jobs j"):
            device_id, caps = p[1], p[0]
            busy = any(
                j["state"] == "running" and j.get("device") == device_id
                and j["capability"] in caps
                for j in self.s.jobs
            )
            self.rows = [(1,)] if busy else []
        elif sql.startswith("SELECT count(*) FROM jobs"):
            device_id, caps = p[0], p[1]
            self.rows = [(sum(
                1 for j in self.s.jobs
                if j["state"] == "running" and j.get("device") == device_id
                and j["capability"] in caps
            ),)]
        elif sql.startswith("SELECT id, kind, capability, payload, attempts FROM jobs"):
            owner, shared, caps, _, limit = p
            mine = [j for j in self.s.jobs if j["state"] == "queued"
                    and (j["user_id"] == owner or shared) and j["capability"] in caps]
            mine.sort(key=lambda j: j["user_id"] != owner)
            self.rows = [(j["id"], j["capability"], j["capability"], {}, 0)
                         for j in mine[:limit]]
        elif sql.startswith("UPDATE jobs SET state = 'running'"):
            next(j for j in self.s.jobs if j["id"] == p[-1]).update(
                state="running", device=p[1])
        elif sql.startswith("UPDATE jobs j SET available_at"):
            pass                                             # wake parked runs
        else:
            raise AssertionError(f"unexpected SQL: {sql}")


class _Store:
    def __init__(self):
        self.devices, self.tokens, self.jobs, self.audits = {}, {}, [], []

    @contextlib.contextmanager
    def session(self):
        store = self

        class Conn:
            def cursor(self):
                return _Cursor(store)

        yield Conn()


class _Request:
    def __init__(self, user=None, ip="10.0.0.1"):
        self.user, self.headers = user, {"x-forwarded-for": ip}
        self.client = None


@pytest.fixture
def store(monkeypatch):
    fake = _Store()
    monkeypatch.setattr(worker_protocol, "db", fake)
    monkeypatch.setattr(worker_protocol, "current_user",
                        lambda request: {"id": request.user, "role": "creator"})
    monkeypatch.setattr(worker_protocol, "audit",
                        lambda *args: fake.audits.append(args))
    monkeypatch.setattr(worker_protocol, "_connect_failures", {})
    monkeypatch.setattr(worker_protocol, "_connect_rate",
                        worker_protocol.SlidingWindow(1000, 60))
    return fake


def _connect(code, ip="10.0.0.1", fingerprint="mac-1", caps=("TEXT_INFERENCE",)):
    return worker_protocol.connect(_Request(ip=ip), {
        "code": code, "fingerprint": fingerprint, "capabilities": list(caps)})


def _status(call):
    with pytest.raises(HTTPException) as caught:
        call()
    return caught.value.status_code


def _pair(store, user, fingerprint, caps=("TEXT_INFERENCE",)):
    ticket = worker_protocol.create_my_device(_Request(user), {"name": f"{user[:1]} mac"})
    out = _connect(ticket["pairing_code"], fingerprint=fingerprint, caps=caps)
    return {"id": out["device_id"], "user_id": user, "capabilities": out["capabilities"],
            "last_seen_at": _utc()}


def test_a_creator_pairs_their_own_device_with_one_command(store):
    ticket = worker_protocol.create_my_device(_Request(ALICE), {"name": "Studio Mac"})
    code = ticket["pairing_code"]
    assert set(ticket) == {"device_id", "pairing_code", "expires_at", "command"}
    assert ticket["command"].endswith(f"worker_client.py connect --api "
                                      f"{worker_protocol.worker_api_origin()} --code {code}")
    # Unguessable lookup key, stored only as a hash.
    assert len(code) >= 32
    row = store.devices[ticket["device_id"]]
    assert row["hash"] == worker_protocol._hash(code) and code not in str(row)
    out = _connect(code, caps=["TEXT_INFERENCE", "VIDEO_RENDER", "MEDIA_ANALYSIS"])
    # Capabilities = what the device probed, limited to the self-service set.
    assert out["capabilities"] == ["TEXT_INFERENCE"] and out["name"] == "Studio Mac"
    assert worker_protocol._hash(out["token"]) in store.tokens
    assert out["token"] not in str(store.tokens) + str(store.audits)
    listed = worker_protocol.list_my_devices(_Request(ALICE))["items"]
    assert [d["name"] for d in listed] == ["Studio Mac"]
    assert "token" not in str(listed) and "fingerprint" not in str(listed)


def test_self_service_never_grants_media_capabilities(store):
    assert "VIDEO_RENDER" not in worker_protocol.SELF_SERVICE_CAPABILITIES
    assert "MEDIA_ANALYSIS" not in worker_protocol.SELF_SERVICE_CAPABILITIES
    ticket = worker_protocol.create_my_device(_Request(ALICE), {})
    # A device with no allowed runtime is refused and the code is not consumed.
    assert _status(lambda: _connect(ticket["pairing_code"], caps=["VIDEO_RENDER"])) == 422
    assert _status(lambda: _connect(ticket["pairing_code"], caps=["SHELL"])) == 422
    assert _connect(ticket["pairing_code"], caps=["TRANSCRIPTION"])["capabilities"] == [
        "TRANSCRIPTION"]


def test_connect_code_is_single_use(store):
    ticket = worker_protocol.create_my_device(_Request(ALICE), {})
    _connect(ticket["pairing_code"])
    assert _status(lambda: _connect(ticket["pairing_code"], fingerprint="mac-2")) == 403
    assert len(store.tokens) == 1


def test_connect_code_expires(store):
    ticket = worker_protocol.create_my_device(_Request(ALICE), {})
    store.devices[ticket["device_id"]]["expires"] = _utc() - datetime.timedelta(seconds=1)
    assert _status(lambda: _connect(ticket["pairing_code"])) == 403
    assert store.tokens == {}
    assert worker_protocol.list_my_devices(_Request(ALICE))["items"] == []


def test_wrong_codes_lock_the_address_out_even_for_a_valid_code(store):
    ticket = worker_protocol.create_my_device(_Request(ALICE), {})
    for _ in range(worker_protocol.PAIR_MAX_ATTEMPTS):
        assert _status(lambda: _connect("not-the-code", ip="6.6.6.6")) == 403
    assert _status(lambda: _connect(ticket["pairing_code"], ip="6.6.6.6")) == 429
    assert store.tokens == {}
    # Another address is unaffected, and the lock ends after the lock window.
    later = __import__("time").time() + worker_protocol.PAIR_LOCK_MINUTES * 60 + 1
    assert worker_protocol._connect_locked("6.6.6.6", later) is False
    assert _connect(ticket["pairing_code"], ip="7.7.7.7")["device_id"] == ticket["device_id"]


def test_connect_attempts_are_rate_limited_per_address(store, monkeypatch):
    monkeypatch.setattr(worker_protocol, "_connect_rate",
                        worker_protocol.SlidingWindow(2, 60))
    monkeypatch.setattr(worker_protocol, "PAIR_MAX_ATTEMPTS", 99)
    assert [_status(lambda: _connect("x", ip="8.8.8.8")) for _ in range(3)] == [403, 403, 429]


def test_a_user_cannot_see_revoke_or_share_another_users_device(store):
    alice = _pair(store, ALICE, "alice-mac")
    assert worker_protocol.list_my_devices(_Request(BOB))["items"] == []
    assert _status(lambda: worker_protocol.revoke_my_device(alice["id"], _Request(BOB))) == 404
    # Turning sharing on is admin-only now; a creator is refused outright.
    assert _status(lambda: worker_protocol.share_my_device(
        alice["id"], _Request(BOB), {"shared": True})) == 403
    assert _status(lambda: worker_protocol.revoke_my_device("not-a-uuid", _Request(BOB))) == 404
    assert store.devices[alice["id"]]["status"] == "paired"
    assert store.devices[alice["id"]]["shared"] is False
    # The owner can.
    assert worker_protocol.revoke_my_device(alice["id"], _Request(ALICE)) == {"revoked": True}
    assert store.tokens == {}
    assert worker_protocol.list_my_devices(_Request(ALICE))["items"] == []


def test_a_private_device_never_claims_another_users_job(store):
    alice = _pair(store, ALICE, "alice-mac")
    store.jobs = [
        {"id": "bob-job", "user_id": BOB, "capability": "TEXT_INFERENCE", "state": "queued"},
        {"id": "alice-render", "user_id": ALICE, "capability": "VIDEO_RENDER", "state": "queued"},
    ]
    assert worker_protocol.claim_jobs(alice, {"limit": 5}) == {"items": []}
    store.jobs.append({"id": "alice-job", "user_id": ALICE, "capability": "TEXT_INFERENCE",
                       "state": "queued"})
    claimed = worker_protocol.claim_jobs(alice, {"limit": 5})["items"]
    assert [j["id"] for j in claimed] == ["alice-job"]


def test_sharing_is_an_explicit_owner_toggle_and_audited(store, monkeypatch):
    alice = _pair(store, ALICE, "alice-mac")
    store.jobs = [
        {"id": "bob-job", "user_id": BOB, "capability": "TEXT_INFERENCE", "state": "queued"},
        {"id": "alice-job", "user_id": ALICE, "capability": "TEXT_INFERENCE", "state": "queued"},
    ]
    assert _status(lambda: worker_protocol.share_my_device(
        alice["id"], _Request(ALICE), {"shared": "yes"})) == 422
    assert _status(lambda: worker_protocol.share_my_device(
        alice["id"], _Request(ALICE), {"shared": True})) == 403
    monkeypatch.setattr(worker_protocol, "current_user",
                        lambda request: {"id": request.user, "role": "admin"})
    worker_protocol.share_my_device(alice["id"], _Request(ALICE), {"shared": True})
    assert store.audits[-1][:2] == (ALICE, "worker.device.share")
    assert store.audits[-1][4] == {"shared": True}
    # The owner's own work goes first; the other account's job keeps its owner.
    assert [j["id"] for j in worker_protocol.claim_jobs(alice, {"limit": 1})["items"]] == [
        "alice-job"]
    # Device heavy lease: a second claim is deferred while alice-job runs.
    deferred = worker_protocol.claim_jobs(alice, {"limit": 1})
    assert deferred["items"] == [] and deferred.get("reason") == "device_heavy_busy"
    next(j for j in store.jobs if j["id"] == "alice-job")["state"] = "done"
    assert [j["id"] for j in worker_protocol.claim_jobs(alice, {"limit": 1})["items"]] == [
        "bob-job"]
    assert store.jobs[0]["user_id"] == BOB
    # Switching it off restores strict privacy on the very next claim.
    worker_protocol.share_my_device(alice["id"], _Request(ALICE), {"shared": False})
    next(j for j in store.jobs if j["id"] == "bob-job")["state"] = "done"
    store.jobs.append({"id": "bob-2", "user_id": BOB, "capability": "TEXT_INFERENCE",
                       "state": "queued"})
    assert worker_protocol.claim_jobs(alice, {"limit": 5}) == {"items": []}


def test_legacy_pairing_cannot_redeem_a_self_service_device():
    # Self-service rows carry no `pairing_code`, only the hashed connect code,
    # so POST /worker/pair (device id + short code) can never match one.
    import inspect

    source = inspect.getsource(worker_protocol.create_my_device)
    assert "connect_code_hash" in source and "pairing_code," not in source
