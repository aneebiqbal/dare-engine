"""Unit tests are hermetic: never inherit a host bridge from .env, and never
wait on the network for a model that is already cached."""
import os
import tempfile as _tempfile

# Never share the computer's model lock (~/.clipdesk/heavy.lock) with a running
# worker: a direct-mode test would wait for a production job to finish.
os.environ.setdefault("CLIPDESK_HEAVY_LOCK",
                      os.path.join(_tempfile.mkdtemp(prefix="clipdesk-lock-"), "heavy.lock"))
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[2]
# The API and worker import the shared crypto helpers as top-level modules
# (the Docker images copy them next to the app). Tests load them the same way.
sys.path.insert(0, str(ROOT / "shared"))

# `shared/llm.py` and `shared/key_crypto.py` are copied as `llm_shared.py` and
# `key_crypto.py` into the image. Load them under those names for every test.
import importlib.util as _ilu

for _src, _name in ((ROOT / "shared" / "llm.py", "llm_shared"),
                    (ROOT / "shared" / "key_crypto.py", "key_crypto")):
    if _name not in sys.modules:
        _spec = _ilu.spec_from_file_location(_name, _src)
        _mod = _ilu.module_from_spec(_spec)
        _spec.loader.exec_module(_mod)
        sys.modules[_name] = _mod

# A private database per session, so two suites never share rows. No-op unless
# CLIPDESK_TEST_ISOLATE=1 (see tests/isolated_db.py). Provisioning imports the
# app to migrate, which constructs `settings` once — so it must run only after
# the hermetic environment below is scrubbed, or a real provider key from .env
# would be frozen into every test.
_iso_spec = _ilu.spec_from_file_location("isolated_db", ROOT / "tests" / "isolated_db.py")
_iso_mod = _ilu.module_from_spec(_iso_spec)
_iso_spec.loader.exec_module(_iso_mod)

# pydantic-settings gives the environment precedence over .env, so an empty
# value here keeps the worker's MLX bridge off unless a test opts in.
os.environ["MLX_WHISPER_URL"] = ""
# Research keys from the host .env must not leak into the hermetic unit suite:
# a real key would make a "no network" test place live Exa/Firecrawl/SocialCrawl
# calls. Empty environment values override the .env file.
for _key in ("YOUTUBE_API_KEY", "TAVILY_API_KEY", "EXA_API_KEY",
             "FIRECRAWL_API_KEY", "SOCIALCRAWL_API_KEY", "BRAVE_API_KEY",
             "REDDIT_CLIENT_ID", "REDDIT_CLIENT_SECRET", "RAWG_API_KEY"):
    os.environ[_key] = ""
# faster-whisper would otherwise phone home to check the hub even when the
# model is cached; that turns a slow CPU test into a hung one.
os.environ["HF_HUB_OFFLINE"] = "1"
os.environ["TRANSFORMERS_OFFLINE"] = "1"

_iso_mod.provision()


import pytest as _pytest


@_pytest.fixture(autouse=True)
def _no_shared_provider_state(monkeypatch):
    """Provider status, the YouTube quota block and the paid-request reuse
    cache persist in `global_settings`. The host config can point at a shared
    database, so a unit test must never read or write that state: writes go
    nowhere and reads find nothing. Tests that exercise persistence stub
    these themselves (see test_provider_routing.py)."""
    api = str(ROOT / "api")
    if api not in sys.path:
        sys.path.insert(0, api)
    try:
        from app import connectors
    except Exception:  # noqa: BLE001 - a test that never imports the API
        yield
        return
    monkeypatch.setattr(connectors, "BACKGROUND_SYNC", True)
    monkeypatch.setattr(connectors, "_db_write", lambda sql, params: None)
    monkeypatch.setattr(connectors, "bounded_read", lambda sql, params, timeout=0.8: None)
    # Hacker News is a planned keyless lane again (owner decision 2026-12-07).
    # Unit tests must never reach the live Algolia API: it answers nothing
    # here unless a test stubs it to observe the lane.
    monkeypatch.setattr(connectors, "hackernews_search", lambda *a, **k: [])
    connectors._youtube_block_mem.clear()
    connectors._read_cache.clear()
    connectors._persist_memo.clear()
    # Cross-run provider circuits (Agent C) are process state too.
    getattr(connectors, "_circuits", {}).clear()
    getattr(connectors, "_circuit_strikes", {}).clear()
    try:
        from app import trending
    except Exception:  # noqa: BLE001
        trending = None
    if trending is not None:  # each test fetches afresh with its own mocks
        trending._fetch_cache.clear()
        trending._spend.clear()
        trending._user_last.clear()
    yield
    connectors._youtube_block_mem.clear()
    connectors._read_cache.clear()
    getattr(connectors, "_circuits", {}).clear()
    getattr(connectors, "_circuit_strikes", {}).clear()
    if trending is not None:
        trending._fetch_cache.clear()



_KEY_STORAGE_TESTS = ("test_keys", "test_worker_llm", "test_reddit_brave_connectors")


@_pytest.fixture(autouse=True)
def _chunked_script_path(monkeypatch):
    """Exercise the proven chunked script path by default.

    `generate_full_script` tries a one-call fast path first (2026-12-06). The
    tests that assert the chunked behaviour — bounded parts, targeted repair,
    top-up — predate it and their fake model returns an outline with no
    narration, so the fast path falls back and adds a call. The fast path is
    tested directly in `test_single_pass_script.py`.
    """
    api = str(ROOT / "api")
    if api not in sys.path:
        sys.path.insert(0, api)
    try:
        from app import scripts
    except Exception:  # noqa: BLE001
        yield
        return
    monkeypatch.setattr(scripts.settings, "script_single_pass", False)
    yield


@_pytest.fixture(autouse=True)
def _no_page_extraction(request, monkeypatch):
    """Research reads its top pages with Trafilatura over the network. Unit
    tests must not fetch the live web; only the extraction module's own tests
    (which stub the fetch) run the real function."""
    if request.module.__name__.endswith("test_knowledge_extraction"):
        yield
        return
    api = str(ROOT / "api")
    if api not in sys.path:
        sys.path.insert(0, api)
    try:
        from app import knowledge
    except Exception:  # noqa: BLE001 - a test that never imports the API
        yield
        return
    monkeypatch.setattr(knowledge, "enrich_records", lambda *a, **k: 0)
    yield


@_pytest.fixture(autouse=True)
def _no_shared_key_reads(request, monkeypatch):
    """`keys.resolve` reads encrypted keys from the database first. Pointed at
    a shared database, every unit test that asked "is a key configured?" made
    a real network round trip (and timing tests failed on it). Stored keys
    read as absent here; the environment fallback still applies. Modules that
    test key storage itself keep the real readers."""
    if request.module.__name__.rsplit(".", 1)[-1] in _KEY_STORAGE_TESTS:
        yield
        return
    api = str(ROOT / "api")
    if api not in sys.path:
        sys.path.insert(0, api)
    try:
        from app import keys
    except Exception:  # noqa: BLE001
        yield
        return
    monkeypatch.setattr(keys, "_row", lambda name: None)
    if hasattr(keys, "_rows"):
        monkeypatch.setattr(keys, "_rows", lambda: {})
    yield


# Modules that exercise plan resolution themselves (with their own fakes).
_PLAN_STATE_TESTS = ("test_entitlements", "test_orgs", "test_auth_tokens")


@_pytest.fixture(autouse=True)
def _no_shared_plan_reads(request, monkeypatch):
    """`user_limits.plan_state` reads the caller's organization plan from the
    database on every metered action. Unit tests that only stub `used_today`
    must not make that round trip to whatever database the host config names:
    the plan reads as "no plan" (deployment settings apply), exactly the state
    of an account before plans existed."""
    if request.module.__name__.rsplit(".", 1)[-1] in _PLAN_STATE_TESTS:
        yield
        return
    api = str(ROOT / "api")
    if api not in sys.path:
        sys.path.insert(0, api)
    try:
        from app import user_limits
    except Exception:  # noqa: BLE001
        yield
        return
    monkeypatch.setattr(user_limits, "plan_state", lambda user_id: {
        "role": None, "email_verified": True, "organization_id": None,
        "plan": None, "status": None, "source": "settings", "limits": {}})
    yield


@_pytest.fixture(autouse=True)
def _no_research_worker_db(monkeypatch):
    """`research_worker` opens its own direct connection: row locks do not
    survive PgBouncer transaction pooling, so it cannot use `db.session`. A
    unit test that forgets to patch `_session` therefore ran its CLAIM /
    finish / fail UPDATE against whatever database the host `.env` names —
    measured on 2026-12-04: the managed Neon instance over the internet, with
    a fake job id, which surfaced as `invalid input syntax for type uuid`.
    Fail fast instead. Tests that exercise the real SQL patch `_session`
    themselves (see test_scheduler.py)."""
    api = str(ROOT / "api")
    if api not in sys.path:
        sys.path.insert(0, api)
    try:
        from app import research_worker
    except Exception:  # noqa: BLE001 - a test that never imports the API
        yield
        return

    def _blocked():
        raise RuntimeError(
            "unit test opened a real research-worker database connection; "
            "patch research_worker._session in the test")

    monkeypatch.setattr(research_worker, "_connect", _blocked)
    research_worker._local.conn = None
    yield
    research_worker._local.conn = None


@_pytest.fixture(autouse=True)
def _no_leaked_run_context():
    """The run budget lives in contextvars (ai._queue_credit, the research
    deadline, wait/partial callbacks). A test that sets one and never resets it
    used to leak into later tests on the same thread: an earlier run's 900 s
    queue-credit box turned test_scheduler's 1-second model wait into a
    15-minute one, which looked like a suite hang at ~75%. Every test starts
    with no run context."""
    try:
        from app import ai
    except Exception:  # noqa: BLE001 - a test that never imports the API
        yield
        return
    names = ("_on_wait", "_research_run_id", "_research_deadline", "_on_partial",
             "_queue_credit")
    tokens = [(var, var.set(None)) for var in
              (getattr(ai, n, None) for n in names) if var is not None]
    yield
    for var, token in reversed(tokens):
        try:
            var.reset(token)
        except ValueError:  # the test switched context; the default is fine
            var.set(None)
