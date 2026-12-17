"""Local desktop onboarding policy (Mission 030).

A downloaded desktop copy must let its first account be created without a remote
invitation. Hosted Clipdesk must keep the administrator's invite policy.
"""
import pathlib
import sys

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "api"))
sys.path.insert(0, str(ROOT / "shared"))

from app import auth  # noqa: E402
from app.config import settings  # noqa: E402


@pytest.fixture
def _users(monkeypatch):
    """Control what `SELECT 1 FROM users LIMIT 1` reports."""
    state = {"rows": []}
    monkeypatch.setattr(auth.db, "read", lambda *a, **k: list(state["rows"]))
    return state


def test_desktop_distribution_opens_local_onboarding(_users, monkeypatch):
    monkeypatch.setattr(settings, "distribution", "desktop")
    _users["rows"] = []
    assert settings.local_onboarding_open is True
    assert auth.auth_policy() == {"signup_open": True, "invite_required": True}


def test_an_existing_install_never_opens_signup(_users, monkeypatch):
    """Only the machine's first account is the owner; later accounts need a code."""
    monkeypatch.setattr(settings, "distribution", "desktop")
    _users["rows"] = [1]
    assert auth.auth_policy()["signup_open"] is False


def test_hosted_never_opens_signup(_users, monkeypatch):
    """The cloud keeps its invite policy regardless of how many users exist."""
    monkeypatch.setattr(settings, "distribution", "hosted")
    _users["rows"] = []
    assert settings.local_onboarding_open is False
    assert auth.auth_policy() == {"signup_open": False, "invite_required": True}
