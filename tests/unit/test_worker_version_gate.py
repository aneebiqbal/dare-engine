"""An incompatible local worker gets an actionable 426, never mismatched jobs."""
import pathlib
import sys

import pytest
from fastapi import HTTPException

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "api"))
sys.path.insert(0, str(ROOT / "shared"))

from app import worker_protocol as wp  # noqa: E402


@pytest.mark.parametrize("payload,stored,refused", [
    ({"client_version": "3"}, None, False),
    ({"client_version": "4"}, "2", False),        # the claim's own version wins
    ({}, "2", True),                               # old client known from its runtime report
    ({"client_version": "2"}, None, True),
    ({}, None, False),                             # unknown: not proven old
    ({"client_version": "garbage"}, None, False),
])
def test_version_gate(monkeypatch, payload, stored, refused):
    monkeypatch.setattr(wp, "MIN_CLIENT_VERSION", 3)
    reason = wp.client_version_refusal({"client_version": stored}, payload)
    assert (reason is not None) is refused
    if refused:
        assert "Update the Clipdesk" in reason


def test_claim_refuses_before_touching_the_queue(monkeypatch):
    monkeypatch.setattr(wp, "MIN_CLIENT_VERSION", 3)
    monkeypatch.setattr(wp, "_reap_expired_leases",
                        lambda *a: pytest.fail("an old client must not reach the queue"))
    with pytest.raises(HTTPException) as exc:
        wp.claim_jobs({"id": "d1", "client_version": "1", "capabilities": [],
                       "last_seen_at": None}, {"limit": 1})
    assert exc.value.status_code == 426


def test_current_client_sends_its_version():
    text = (ROOT / "local" / "worker_client.py").read_text()
    assert '"client_version": CLIENT_VERSION' in text
    assert int(wp.MIN_CLIENT_VERSION) <= 3   # today's client is never refused by default
