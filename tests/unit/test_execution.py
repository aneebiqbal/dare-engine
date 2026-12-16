"""Execution modes and the production recorded-provider guard."""
import pathlib
import sys

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "api"))
sys.path.insert(0, str(ROOT / "shared"))

from app import execution  # noqa: E402
from app.config import is_local_base_url, settings  # noqa: E402


@pytest.fixture(autouse=True)
def _reset_mode(monkeypatch):
    monkeypatch.setattr(settings, "execution_mode", "")
    monkeypatch.setattr(settings, "execution_mode_default", "")
    monkeypatch.setattr(settings, "llm_provider", "recorded")
    monkeypatch.setattr(settings, "app_env", "development")
    yield


def test_recorded_provider_is_unavailable_never_production():
    assert execution.mode() == execution.UNAVAILABLE
    assert not execution.can_infer()


def test_local_base_url_needs_no_key():
    assert is_local_base_url("http://host.docker.internal:11434/v1")
    assert is_local_base_url("http://localhost:11434/v1")
    assert not is_local_base_url("https://opencode.ai/zen/v1")
    assert not is_local_base_url("")


def test_default_provider_is_not_a_recorded_fixture():
    """A public install with no model must refuse honestly, not load a dev fixture.

    The packaged app runs without LLM_PROVIDER when no local model is reachable.
    Defaulting to `recorded` sent it looking for /app/app/llm_recorded.json, a
    container path that does not exist in the bundle, so the first AI call died
    with FileNotFoundError instead of "no provider configured".
    """
    from app.config import Settings

    assert Settings.model_fields["llm_provider"].default != "recorded"


def test_explicit_remote_worker_mode(monkeypatch):
    monkeypatch.setattr(settings, "execution_mode", "remote_worker")
    assert execution.mode() == execution.REMOTE_WORKER
    assert execution.is_remote()
    assert execution.can_infer()


def test_authorized_cloud_provider_requires_configuration(monkeypatch):
    monkeypatch.setattr(settings, "llm_provider", "openai")
    monkeypatch.setattr(settings, "llm_base_url", "https://example.invalid/v1")
    monkeypatch.setattr(settings, "llm_api_key", "k")
    monkeypatch.setattr(settings, "llm_model", "m")
    assert execution.mode() == execution.AUTHORIZED_CLOUD_PROVIDER


def test_production_refuses_recorded_provider(monkeypatch):
    monkeypatch.setattr(settings, "app_env", "production")
    monkeypatch.setattr(settings, "llm_provider", "recorded")
    with pytest.raises(RuntimeError):
        execution.assert_production_safe()


def test_production_allows_explicit_unavailable(monkeypatch):
    # An owner may deliberately run with no inference while workers are offline.
    monkeypatch.setattr(settings, "app_env", "production")
    monkeypatch.setattr(settings, "execution_mode", "UNAVAILABLE")
    execution.assert_production_safe()


def test_production_allows_remote_worker(monkeypatch):
    monkeypatch.setattr(settings, "app_env", "production")
    monkeypatch.setattr(settings, "execution_mode", "REMOTE_WORKER")
    execution.assert_production_safe()


# --- development default (EXECUTION_MODE_DEFAULT, set by docker-compose.yml) ---

def test_development_default_selects_remote_worker_for_a_recorded_provider(monkeypatch):
    monkeypatch.setattr(settings, "execution_mode_default", "REMOTE_WORKER")
    assert execution.mode() == execution.REMOTE_WORKER
    assert execution.source() == "default"
    # Remote routing never reaches the recorded provider, so it produces nothing.
    assert execution.is_remote()


def test_development_default_also_covers_a_half_configured_provider(monkeypatch):
    monkeypatch.setattr(settings, "execution_mode_default", "REMOTE_WORKER")
    monkeypatch.setattr(settings, "llm_provider", "openai")
    monkeypatch.setattr(settings, "llm_api_key", "")
    assert execution.mode() == execution.REMOTE_WORKER


def test_default_never_overrides_an_explicit_mode_or_a_configured_provider(monkeypatch):
    monkeypatch.setattr(settings, "execution_mode_default", "REMOTE_WORKER")
    monkeypatch.setattr(settings, "execution_mode", "UNAVAILABLE")
    assert execution.mode() == execution.UNAVAILABLE
    assert execution.source() == "explicit"
    monkeypatch.setattr(settings, "execution_mode", "")
    monkeypatch.setattr(settings, "llm_provider", "openai")
    monkeypatch.setattr(settings, "llm_base_url", "https://example.invalid/v1")
    monkeypatch.setattr(settings, "llm_api_key", "k")
    monkeypatch.setattr(settings, "llm_model", "m")
    assert execution.mode() == execution.AUTHORIZED_CLOUD_PROVIDER
    assert execution.source() == "provider"


def test_production_ignores_the_default_and_still_refuses_to_boot(monkeypatch):
    monkeypatch.setattr(settings, "app_env", "production")
    monkeypatch.setattr(settings, "execution_mode_default", "REMOTE_WORKER")
    assert execution.mode() == execution.UNAVAILABLE
    with pytest.raises(RuntimeError):
        execution.assert_production_safe()
    monkeypatch.setattr(settings, "llm_provider", "openai")
    monkeypatch.setattr(settings, "llm_api_key", "")
    with pytest.raises(RuntimeError):
        execution.assert_production_safe()


def test_a_garbage_default_is_ignored(monkeypatch):
    monkeypatch.setattr(settings, "execution_mode_default", "whatever")
    assert execution.mode() == execution.UNAVAILABLE
    assert execution.source() == "none"


# --- /system/status mapping (pure) -------------------------------------------

def test_system_status_messages_are_actionable():
    from app import system_status as ss

    assert ss.inference_status(execution.REMOTE_WORKER, 1, 1)["ready"] is True
    offline = ss.inference_status(execution.REMOTE_WORKER, 1, 0)
    assert offline["ready"] is False and "offline" in offline["reason"]
    assert "worker" in offline["action"]
    unpaired = ss.inference_status(execution.REMOTE_WORKER, 0, 0)
    assert unpaired["ready"] is False and "Pair" in unpaired["action"]
    unknown = ss.inference_status(execution.REMOTE_WORKER, None, None)
    assert unknown["ready"] is False
    none = ss.inference_status(execution.UNAVAILABLE, None, None)
    assert none["ready"] is False and "EXECUTION_MODE" in none["action"]
    assert ss.inference_status(execution.AUTHORIZED_CLOUD_PROVIDER, None, None)["ready"]
