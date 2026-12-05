"""Integration keys: masking, encryption and the live status mapping."""
import importlib.util
import os
import pathlib
import sys
import urllib.error

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "api"))


def _load(name: str, path: pathlib.Path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


key_crypto = _load("key_crypto", ROOT / "shared" / "key_crypto.py")
from app import keys  # noqa: E402


class _Resp:
    def __init__(self, status: int = 200):
        self.status = status

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def read(self):
        return b"{}"


def test_mask_never_returns_the_full_key():
    assert keys.mask("sk-abcdef4f2a") == "sk-...4f2a"
    assert keys.mask("abc") == "•••"
    assert keys.mask("") == ""


def test_encrypt_decrypt_roundtrip_and_fail_closed():
    token = key_crypto.encrypt("secret", "sk-abcdef4f2a")
    assert token != "sk-abcdef4f2a"
    assert key_crypto.decrypt("secret", token) == "sk-abcdef4f2a"
    assert key_crypto.decrypt("other-secret", token) == ""
    assert key_crypto.decrypt("secret", "not-a-token") == ""


def test_resolve_prefers_the_stored_key(monkeypatch):
    monkeypatch.setattr(keys, "_row", lambda name: ("token", "untested", None, None))
    monkeypatch.setattr(keys, "decrypt", lambda secret, token: "sk-stored")
    monkeypatch.setattr(keys.settings, "youtube_api_key", "env-key")
    assert keys.resolve("youtube") == "sk-stored"


def test_resolve_falls_back_to_the_environment(monkeypatch):
    monkeypatch.setattr(keys, "_row", lambda name: None)
    monkeypatch.setattr(keys.settings, "youtube_api_key", "env-key")
    assert keys.resolve("youtube") == "env-key"


def test_research_sources_configured(monkeypatch):
    monkeypatch.setattr(
        keys,
        "resolve",
        lambda name: {"youtube": "k", "reddit_client": "", "reddit_secret": ""}.get(name, ""),
    )
    assert keys.research_sources_configured() is True
    monkeypatch.setattr(keys, "resolve", lambda name: "")
    assert keys.research_sources_configured() is False


def test_youtube_status_mapping(monkeypatch):
    monkeypatch.setattr(keys.urllib.request, "urlopen", lambda *a, **k: _Resp(200))
    assert keys._test_youtube("k") == ("connected", "YouTube Data API v3 accepted the key.")

    def forbidden(*a, **k):
        raise urllib.error.HTTPError("u", 403, "Forbidden", {}, None)

    monkeypatch.setattr(keys.urllib.request, "urlopen", forbidden)
    status, detail = keys._test_youtube("k")
    assert status == "invalid" and "403" in detail

    def dns(*a, **k):
        raise OSError("dns")

    monkeypatch.setattr(keys.urllib.request, "urlopen", dns)
    assert keys._test_youtube("k")[0] == "unreachable"


def test_reddit_requires_both_parts(monkeypatch):
    assert keys._test_reddit("", "")[0] == "invalid"


def test_configured_many_reads_the_environment_before_the_database(monkeypatch):
    """A key in the environment is configured without a database round trip.

    Regression: the planning stage used a 0.2 s timeout on the stored-key read;
    on a managed database that read takes 1-3 s and every paid lane read as
    "no credentials".
    """
    import types

    monkeypatch.setattr(keys, "settings", types.SimpleNamespace(
        exa_api_key="env-key", tavily_api_key="env-key", firecrawl_api_key="env-key"))
    calls: list[int] = []
    monkeypatch.setattr(keys, "_rows", lambda: calls.append(1) or {})
    assert keys.configured_many(("exa", "tavily", "firecrawl")) == {
        "exa": True, "tavily": True, "firecrawl": True}
    assert calls == [], "an environment key must not require a database read"


def test_configured_many_falls_back_to_stored_keys(monkeypatch):
    import types

    monkeypatch.setattr(keys, "settings", types.SimpleNamespace(
        exa_api_key="", tavily_api_key=""))
    monkeypatch.setattr(keys, "_rows",
                        lambda: {"exa": ("exa", "blob", None, None, None)})
    assert keys.configured_many(("exa", "tavily")) == {
        "exa": True, "tavily": False}


def test_strict_keyless_mode_resolves_nothing(monkeypatch):
    """The certification must be able to *prove* the absence of credentials.

    A key in the process environment, in a dotenv file or already stored in the
    database cannot leak into a run that is supposed to be credential-free.
    """
    import types

    monkeypatch.setattr(keys, "settings", types.SimpleNamespace(
        keyless_mode=True, youtube_api_key="env-key", exa_api_key="env-key",
        tavily_api_key="env-key"))
    monkeypatch.setattr(keys, "_row", lambda name: ("blob",))
    monkeypatch.setattr(keys, "_rows",
                        lambda: {"exa": ("exa", "blob", None, None, None)})
    for name in ("youtube", "exa", "tavily"):
        assert keys.resolve(name) == ""
    assert keys.resolve_many(("youtube", "exa")) == {"youtube": "", "exa": ""}
    assert keys.configured_many(("youtube", "exa")) == {
        "youtube": False, "exa": False}
    assert keys.research_sources_configured() is False


def test_normal_mode_still_resolves_an_environment_key(monkeypatch):
    import types

    monkeypatch.setattr(keys, "settings", types.SimpleNamespace(
        keyless_mode=False, youtube_api_key="env-key", exa_api_key=""))
    monkeypatch.setattr(keys, "_row", lambda name: None)
    assert keys.resolve("youtube") == "env-key"


def test_the_dotenv_source_is_controllable():
    """`CLIPDESK_ENV_FILE` decides which dotenv file Pydantic reads, so a profile
    can deliberately avoid the default one. Without this the file silently
    restores every credential however the environment was scrubbed.

    Run in a subprocess: importing the settings module is what captures the
    source, and reloading it in-process would leak into every other test.
    """
    import subprocess

    root = pathlib.Path(__file__).resolve().parents[2]
    code = ("import os, sys;"
            f"sys.path.insert(0, {str(root / 'api')!r});"
            "from app.config import Settings;"
            "print(Settings.model_config['env_file'])")
    env = {k: v for k, v in os.environ.items() if k != "CLIPDESK_ENV_FILE"}
    env["CLIPDESK_ENV_FILE"] = "/tmp/clipdesk-profile.env"
    out = subprocess.run([sys.executable, "-c", code], capture_output=True,
                         text=True, env=env, cwd=str(root)).stdout.strip()
    assert out == "/tmp/clipdesk-profile.env"

    env.pop("CLIPDESK_ENV_FILE")
    out = subprocess.run([sys.executable, "-c", code], capture_output=True,
                         text=True, env=env, cwd=str(root)).stdout.strip()
    assert out == ".env"
