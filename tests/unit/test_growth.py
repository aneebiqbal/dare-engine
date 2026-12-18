"""Growth summary: admin-gated, counts only, no identifiers."""
import json
import pathlib
import sys
import types

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "api"))
sys.path.insert(0, str(ROOT / "shared"))

from fastapi import HTTPException  # noqa: E402

from app import growth  # noqa: E402


def test_route_is_admin_gated(monkeypatch):
    paths = {(r.path, tuple(sorted(r.methods))) for r in growth.router.routes}
    assert ("/admin/growth/summary", ("GET",)) in paths

    anon = types.SimpleNamespace(cookies={}, headers={}, client=None)
    with pytest.raises(HTTPException) as e:
        growth.summary(anon)
    assert e.value.status_code == 401

    def not_admin(request):
        raise HTTPException(status_code=403, detail="admin role required")

    monkeypatch.setattr(growth, "require_admin", not_admin)
    with pytest.raises(HTTPException) as e:
        growth.summary(anon)
    assert e.value.status_code == 403


def test_summary_reads_canonical_tables_and_returns_counts(monkeypatch):
    monkeypatch.setattr(growth, "require_admin", lambda request: {"role": "admin"})

    def read(sql, params=None):
        if sql == "SELECT count(*) FROM launch_signups":
            return [(12,)]
        if sql == growth._SIGNUPS_PER_DAY:
            return [("2026-12-05", 2), ("2026-12-04", 1)]
        if sql == growth._USERS_PER_DAY:
            return [("2026-12-05", 1)]
        if sql == growth._ACTIVE_PER_DAY:
            return [("2026-12-05", 4)]
        if sql == growth._ACTIVATION:
            return [(20, 8)]
        if sql == growth._BILLING:
            return [("checkout_succeeded", 3), ("subscription_cancelled", 1)]
        if sql == growth._EVENTS:
            return [("2026-12-05", "hero_get", 7)]
        raise AssertionError(f"unexpected SQL: {sql}")

    monkeypatch.setattr(growth.db, "read", read)
    out = growth.summary(types.SimpleNamespace())

    assert out["signups"]["total"] == 12
    assert out["signups"]["per_day"] == [
        {"day": "2026-12-05", "count": 2},
        {"day": "2026-12-04", "count": 1},
    ]
    assert out["activation"] == {"active_users": 8, "rate": 40.0}
    assert out["retention"] == [{"day": "2026-12-05", "active_users": 4}]
    assert out["revenue"]["billing_events"] == 4
    assert out["revenue"]["by_type"] == {"checkout_succeeded": 3, "subscription_cancelled": 1}
    assert out["landing_events"] == [{"day": "2026-12-05", "name": "hero_get", "count": 7}]

    # No email address or free-text identifier may ever leave the endpoint.
    assert "@" not in json.dumps(out)


def test_activation_rate_is_null_without_accounts(monkeypatch):
    monkeypatch.setattr(growth, "require_admin", lambda request: {"role": "admin"})

    def read(sql, params=None):
        if sql == "SELECT count(*) FROM launch_signups":
            return [(0,)]
        if sql == growth._ACTIVATION:
            return [(0, 0)]
        return []

    monkeypatch.setattr(growth.db, "read", read)
    out = growth.summary(types.SimpleNamespace())
    assert out["activation"]["rate"] is None
    assert out["revenue"]["billing_events"] == 0
