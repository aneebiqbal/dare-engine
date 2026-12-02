"""Execution modes and the production recorded-provider guard."""
import pathlib
import sys

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "api"))
sys.path.insert(0, str(ROOT / "shared"))

from app import execution  # noqa: E402
from app.config import settings  # noqa: E402


@pytest.fixture(autouse=True)
def _reset_mode(monkeypatch):
    monkeypatch.setattr(settings, "execution_mode", "")
    monkeypatch.setattr(settings, "app_env", "development")
    yield


def test_recorded_provider_is_unavailable_never_production():
    assert execution.mode() == execution.UNAVAILABLE
    assert not execution.can_infer()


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
