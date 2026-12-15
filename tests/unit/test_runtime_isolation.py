"""Runtime isolation: an older application version attached to the same
database must never claim, reap or execute a current research job, and two
current deployments must not take each other's jobs.

The OLD_* statements are copied verbatim from the last runner released before
the versioned contract (`git show ac887dd^:api/app/research_worker.py`, the
`research-N` runner present in c54dfa1..ac887dd^) and from the media worker.
With ISOLATION_TEST_DSN set (a scratch Postgres) they are executed for real;
without it the same predicates are checked structurally.
"""
import json
import os
import pathlib
import re
import sys
import uuid

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "api"))
sys.path.insert(0, str(ROOT / "shared"))

from app import research_worker as rw  # noqa: E402
from app.config import Settings, settings  # noqa: E402

# --- copied from ac887dd^ (identical in c54dfa1) ---------------------------
OLD_KINDS = ("research_topic", "research_deepen")
OLD_CLAIM_SQL = """
                UPDATE jobs
                   SET state = 'running', locked_by = %s, attempts = attempts + 1,
                       heartbeat_at = now(), updated_at = now()
                 WHERE id = (
                     SELECT id FROM jobs
                      WHERE kind = ANY(%s) AND state = 'queued'
                         AND available_at <= now()
                      ORDER BY available_at, id
                      FOR UPDATE SKIP LOCKED LIMIT 1
                 )
                RETURNING id, kind, payload
"""
OLD_REAP_SQL = """
                    UPDATE jobs SET state = 'queued', locked_by = NULL
                     WHERE kind = ANY(%s) AND state = 'running'
                       AND (
                         (heartbeat_at IS NOT NULL
                          AND heartbeat_at < now() - make_interval(secs => %s))
                         OR (heartbeat_at IS NULL
                             AND updated_at < now() - interval '15 minutes')
                       )
"""
# Old API boot sweep (intelligence.recover_interrupted in ac887dd^).
OLD_BOOT_SQL = (
    "UPDATE jobs j SET state = 'queued', locked_by = NULL, "
    "available_at = now(), updated_at = now() "
    "WHERE j.kind = 'research_topic' AND j.state = 'running' "
    "AND (j.heartbeat_at IS NULL "
    "     OR j.heartbeat_at < now() - interval '15 minutes')"
)
# Media worker since the worker protocol (3c94ecb and the current tree).
MEDIA_CLAIM_SQL = """
                UPDATE jobs
                   SET state = 'running', locked_by = %s,
                       attempts = attempts + 1, updated_at = now()
                  WHERE id = (
                     SELECT id FROM jobs
                      WHERE state = 'queued' AND available_at <= now()
                         AND NOT (kind = ANY(%s))
                         AND capability IS NULL
                      ORDER BY available_at, id
                      FOR UPDATE SKIP LOCKED
                      LIMIT 1
                  )
                RETURNING id, kind, payload
"""


# --- structural proof (always runs) -----------------------------------------

def test_current_kinds_are_versioned_and_disjoint_from_every_old_predicate():
    assert rw.KINDS == ("research_topic.v2", "research_deepen.v2",
                        "script_write.v2", "script_package.v2",
                        "channel_audit.v2", "channel_daily.v2",
                        "production_action.v2")
    assert rw.JOB_CONTRACT_VERSION == 2
    assert not set(rw.KINDS) & set(OLD_KINDS)
    assert rw.LEGACY_KINDS == OLD_KINDS
    # `kind = ANY(old kinds)` and `kind = 'research_topic'` are exact matches.
    for kind in rw.KINDS:
        assert kind not in OLD_KINDS and kind != "research_topic"


def test_old_predicates_are_the_ones_this_proof_assumes():
    # If someone "fixes" the copied SQL the proof would be about nothing.
    assert "kind = ANY(%s) AND state = 'queued'" in OLD_CLAIM_SQL
    assert "kind = ANY(%s) AND state = 'running'" in OLD_REAP_SQL
    assert "capability IS NULL" in MEDIA_CLAIM_SQL


def test_new_claim_and_reap_are_scoped_to_kind_deployment_and_contract():
    for sql in (rw.CLAIM_SQL, rw.REAP_SQL):
        assert "kind = ANY(%s)" in sql
        assert "payload->>'deployment_id' = %s" in sql
        assert "payload->>'contract' = %s" in sql
    kinds, deployment, contract = rw._scope()
    assert kinds == list(rw.KINDS) and contract == "2"
    assert deployment == settings.resolved_deployment_id
    # The current runner never claims the legacy kinds either: those belong to
    # the old deployment, whose scheduler keeps creating them.
    assert not set(kinds) & set(rw.LEGACY_KINDS)


def test_current_media_worker_cannot_claim_research_jobs():
    source = (ROOT / "worker" / "worker_app" / "jobs.py").read_text()
    assert "capability IS NULL" in source
    assert rw.CAPABILITY and rw.CAPABILITY not in (
        "TEXT_INFERENCE", "CREATIVE_INFERENCE")


class _Cur:
    def __init__(self):
        self.calls = []

    def execute(self, sql, args=None):
        self.calls.append((sql, args))

    def fetchone(self):
        return ("11111111-1111-1111-1111-111111111111",)


def test_enqueue_stamps_kind_capability_deployment_and_contract(monkeypatch):
    monkeypatch.setattr(settings, "deployment_id", "dev-a")
    cur = _Cur()
    job_id = rw.enqueue(cur, rw.KIND_TOPIC, {"run_id": "r", "user_id": "u"}, "k")
    assert job_id.startswith("1111")
    sql, args = cur.calls[0]
    assert "capability" in sql
    assert args[0] == "research_topic.v2" and args[1] == rw.CAPABILITY
    body = json.loads(args[2])
    # priority 0: a job enqueued outside research_worker.background() is
    # work a creator is waiting for and claims first.
    assert body == {"run_id": "r", "user_id": "u", "priority": 0,
                    "deployment_id": "dev-a", "contract": 2}
    with rw.background():
        rw.enqueue(cur, rw.KIND_TOPIC, {"run_id": "r2", "user_id": "u"}, "k2")
    assert json.loads(cur.calls[-1][1][2])["priority"] == rw.PRIORITY_BACKGROUND


def test_enqueue_refuses_a_legacy_kind():
    with pytest.raises(ValueError):
        rw.enqueue(_Cur(), "research_topic", {}, "k")


class _ConflictCur:
    """The INSERT hits the unique key (no row), the fallback SELECT finds it."""

    def __init__(self):
        self.calls = []

    def execute(self, sql, args=None):
        self.calls.append((sql, args))

    def fetchone(self):
        return None if "ON CONFLICT" in self.calls[-1][0] else \
            ("22222222-2222-2222-2222-222222222222",)


def test_enqueue_is_idempotent_on_a_stable_key(monkeypatch):
    monkeypatch.setattr(settings, "deployment_id", "dev-a")
    cur = _ConflictCur()
    job_id = rw.enqueue(cur, rw.KIND_TOPIC, {"run_id": "r", "user_id": "u"},
                        "research:r")
    assert job_id.startswith("2222"), "a repeated dispatch reuses the job"
    assert "ON CONFLICT (idempotency_key) DO NOTHING" in cur.calls[0][0]
    assert any("SELECT id FROM jobs WHERE idempotency_key" in sql
               for sql, _ in cur.calls)


def test_research_enqueue_keys_are_stable_identities():
    src = (ROOT / "api" / "app" / "intelligence.py").read_text()
    assert 'f"research:{run_id}:{uuid.uuid4().hex}"' not in src
    assert 'f"deepen:{run_id}:{uuid.uuid4().hex}"' not in src
    assert 'f"research:{run_id}"' in src
    assert 'f"deepen:{run_id}"' in src
    assert 'f"research:{run_id}:resume:{generation}"' in src


def test_owns_rejects_other_deployments_and_other_contracts(monkeypatch):
    monkeypatch.setattr(settings, "deployment_id", "dev-a")
    assert rw.owns({"deployment_id": "dev-a", "contract": 2})
    assert not rw.owns({"deployment_id": "dev-b", "contract": 2})
    assert not rw.owns({"deployment_id": "dev-a", "contract": 1})
    assert not rw.owns({"run_id": "legacy"})      # an old job has no stamp
    assert not rw.owns(None)


def test_run_once_hands_back_a_foreign_job_without_executing_it(monkeypatch):
    """Second lock: even if a foreign row were claimed, nothing runs."""
    monkeypatch.setattr(settings, "deployment_id", "dev-a")
    released, executed = [], []
    foreign = ("j1", rw.KIND_TOPIC,
               {"deployment_id": "dev-b", "contract": 2, "user_id": "u",
                "run_id": "r", "topic_id": "t"})
    monkeypatch.setattr(rw, "claim", lambda worker_id: foreign)
    monkeypatch.setattr(rw, "release", released.append)
    for name in ("finish", "park"):
        monkeypatch.setattr(rw, name, lambda job_id, _n=name: executed.append(_n))
    monkeypatch.setattr(rw, "fail", lambda job_id, err: executed.append("fail"))
    import types

    fake = types.ModuleType("app.intelligence")
    fake.execute_topic_run = lambda *a, **k: executed.append("run")
    fake.deepen_idea_job = lambda *a, **k: executed.append("deepen")
    fake.RemotePending = type("RemotePending", (Exception,), {})
    monkeypatch.setitem(sys.modules, "app.intelligence", fake)
    import app

    monkeypatch.setattr(app, "intelligence", fake, raising=False)
    assert rw.run_once("api-research-0") is False
    assert released == ["j1"] and executed == []
    # A legacy-kind row is handed back the same way.
    legacy = ("j2", "research_topic", {"user_id": "u", "run_id": "r", "topic_id": "t"})
    monkeypatch.setattr(rw, "claim", lambda worker_id: legacy)
    assert rw.run_once("api-research-0") is False
    assert released == ["j1", "j2"] and executed == []


# --- deployment id ----------------------------------------------------------

def _settings(**kw) -> Settings:
    # `direct_url` prefers DATABASE_URL_DIRECT, which the ambient environment
    # sets; without this the assertions silently tested the host machine's
    # database instead of the URL each test passes.
    kw.setdefault("database_url_direct", kw.get("database_url"))
    return Settings(_env_file=None, **kw)


def test_deployment_id_default_is_env_plus_host_and_name_hash_never_a_secret():
    a = _settings(app_env="development",
                  database_url="postgresql://u1:pw-one@host-a.example/app?sslmode=require")
    b = _settings(app_env="development",
                  database_url="postgresql://u2:pw-two@host-a.example/app?token=zzz")
    assert a.resolved_deployment_id == b.resolved_deployment_id   # creds ignored
    assert re.fullmatch(r"development-[0-9a-f]{8}", a.resolved_deployment_id)
    for secret in ("pw-one", "u1", "zzz"):
        assert secret not in a.resolved_deployment_id
    other_db = _settings(app_env="development",
                         database_url="postgresql://u1:pw-one@host-a.example/other")
    prod = _settings(app_env="production", session_secret="x" * 40,
                     database_url="postgresql://u1:pw-one@host-a.example/app")
    assert other_db.resolved_deployment_id != a.resolved_deployment_id
    assert prod.resolved_deployment_id.startswith("production-")
    assert prod.resolved_deployment_id != a.resolved_deployment_id


def test_explicit_deployment_id_wins_and_database_kind():
    s = _settings(deployment_id="cert",
                  database_url="postgresql://clipdesk:clipdesk@db:5432/clipdesk_cert")
    assert s.resolved_deployment_id == "cert" and s.database_kind == "local"
    managed = _settings(database_url="postgresql://u:p@ep-x.example.tech/neondb")
    assert managed.database_kind == "managed"


# --- real Postgres proof (opt-in) -------------------------------------------

DSN = os.environ.get("ISOLATION_TEST_DSN", "")


@pytest.mark.skipif(not DSN, reason="set ISOLATION_TEST_DSN to a scratch Postgres")
def test_old_sql_against_new_rows_in_real_postgres(monkeypatch):
    import psycopg

    table = f"jobs_iso_{uuid.uuid4().hex[:8]}"

    def q(sql: str) -> str:
        return re.sub(r"\bjobs\b", table, sql)

    monkeypatch.setattr(settings, "deployment_id", "dev-a")
    with psycopg.connect(DSN, autocommit=True) as conn, conn.cursor() as cur:
        cur.execute(
            f"CREATE TABLE {table} (id uuid PRIMARY KEY DEFAULT gen_random_uuid(), "
            "kind text NOT NULL, capability text, payload jsonb, "
            "state text NOT NULL DEFAULT 'queued', attempts int NOT NULL DEFAULT 0, "
            "available_at timestamptz NOT NULL DEFAULT now(), locked_by text, "
            "created_at timestamptz NOT NULL DEFAULT now(), "
            "updated_at timestamptz NOT NULL DEFAULT now(), "
            "heartbeat_at timestamptz, idempotency_key text UNIQUE)"
        )
        try:
            class Cur:
                def execute(self, sql, args=None):
                    cur.execute(q(sql), args)

                def fetchone(self):
                    return cur.fetchone()

            mine = rw.enqueue(Cur(), rw.KIND_TOPIC, {"user_id": "u"}, "a")
            mine_deepen = rw.enqueue(Cur(), rw.KIND_DEEPEN, {"user_id": "u"}, "b")
            monkeypatch.setattr(settings, "deployment_id", "dev-b")
            theirs = rw.enqueue(Cur(), rw.KIND_TOPIC, {"user_id": "u"}, "c")
            monkeypatch.setattr(settings, "deployment_id", "dev-a")
            # A stale `running` current job: the old reaper must not touch it.
            cur.execute(
                f"INSERT INTO {table} (kind, capability, payload, state, heartbeat_at, "
                "updated_at) VALUES (%s, %s, %s, 'running', now() - interval '2 hours', "
                "now() - interval '2 hours') RETURNING id",
                (rw.KIND_TOPIC, rw.CAPABILITY,
                 json.dumps(rw.stamp({"user_id": "u"}))),
            )
            stale = str(cur.fetchone()[0])

            # 1. Old research runner: claims nothing, reaps nothing.
            cur.execute(q(OLD_CLAIM_SQL), ("research-0", list(OLD_KINDS)))
            assert cur.fetchone() is None
            cur.execute(q(OLD_REAP_SQL), (list(OLD_KINDS), 600))
            assert cur.rowcount == 0
            cur.execute(q(OLD_BOOT_SQL))
            assert cur.rowcount == 0
            # 2. Media worker (old API_ONLY_KINDS list, capability fence).
            cur.execute(q(MEDIA_CLAIM_SQL), ("worker-x-0", list(OLD_KINDS)))
            assert cur.fetchone() is None
            cur.execute(f"SELECT state FROM {table} WHERE id = %s", (stale,))
            assert cur.fetchone()[0] == "running"

            # 3. Current runner, deployment dev-a: takes only its own two jobs.
            scope = rw._scope()
            got = []
            for _ in range(4):
                cur.execute(q(rw.CLAIM_SQL), ("api-research-0", *scope, *scope,
                                             rw.LIVE_SECONDS, 2))
                row = cur.fetchone()
                if row:
                    got.append(str(row[0]))
            assert sorted(got) == sorted([mine, mine_deepen])
            cur.execute(f"SELECT state FROM {table} WHERE id = %s", (theirs,))
            assert cur.fetchone()[0] == "queued"

            # 4. A legacy job stays the old deployment's: the current runner
            #    skips it, the old runner takes it.
            cur.execute(
                f"INSERT INTO {table} (kind, payload) VALUES ('research_topic', %s) "
                "RETURNING id", (json.dumps({"user_id": "u"}),))
            legacy = str(cur.fetchone()[0])
            cur.execute(q(rw.CLAIM_SQL), ("api-research-0", *scope, *scope,
                                             rw.LIVE_SECONDS, 2))
            assert cur.fetchone() is None
            cur.execute(q(OLD_CLAIM_SQL), ("research-0", list(OLD_KINDS)))
            assert str(cur.fetchone()[0]) == legacy

            # 5. Current reaper: own stale lease only.
            cur.execute(
                f"UPDATE {table} SET heartbeat_at = now() - interval '2 hours' "
                "WHERE id = %s", (legacy,))
            cur.execute(q(rw.REAP_SQL), (*scope, 600))
            assert cur.rowcount == 1
            cur.execute(f"SELECT state FROM {table} WHERE id = %s", (stale,))
            assert cur.fetchone()[0] == "queued"
            cur.execute(f"SELECT state FROM {table} WHERE id = %s", (legacy,))
            assert cur.fetchone()[0] == "running"
        finally:
            cur.execute(f"DROP TABLE IF EXISTS {table}")


# --- production namespace fence ---------------------------------------------

def test_a_non_production_runtime_cannot_own_a_production_namespace(monkeypatch):
    """The measured hazard: .env carried a production id with APP_ENV=development,
    so a dev stack claimed production jobs. Startup refuses and ownership refuses."""
    monkeypatch.setattr(settings, "deployment_id", "production-6d20f83f")
    monkeypatch.setattr(settings, "app_env", "development")
    assert settings.namespace_is_safe is False
    assert not rw.owns({"deployment_id": "production-6d20f83f", "contract": 2})
    with pytest.raises(RuntimeError, match="production job namespace"):
        settings.assert_namespace_safe()


def test_a_production_runtime_may_own_its_namespace(monkeypatch):
    monkeypatch.setattr(settings, "deployment_id", "production-6d20f83f")
    monkeypatch.setattr(settings, "app_env", "production")
    assert settings.namespace_is_safe is True
    settings.assert_namespace_safe()
    assert rw.owns({"deployment_id": "production-6d20f83f", "contract": 2})


def test_a_per_stack_dev_id_is_safe(monkeypatch):
    monkeypatch.setattr(settings, "deployment_id", "dev-8013-clipdesk_ctx")
    monkeypatch.setattr(settings, "app_env", "development")
    assert settings.namespace_is_safe is True
    settings.assert_namespace_safe()


def test_the_api_refuses_to_start_in_a_foreign_production_namespace():
    src = (ROOT / "api" / "app" / "main.py").read_text()
    assert "settings.assert_namespace_safe()" in src
