"""Admin command center: measured numbers only, and admin-only routes."""
from __future__ import annotations

import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "api"))
sys.path.insert(0, str(ROOT / "shared"))

from app import admin_command  # noqa: E402


def test_success_rate_is_none_until_a_run_has_finished():
    assert admin_command.success_rate({})["rate"] is None
    assert admin_command.success_rate({"running": 3, "waiting": 1})["rate"] is None


def test_success_rate_counts_only_terminal_runs():
    got = admin_command.success_rate(
        {"done": 3, "failed": 1, "interrupted": 1, "budget_exhausted": 1, "running": 9})
    assert got == {"succeeded": 3, "failed": 3, "finished": 6, "rate": 0.5}


def test_failure_causes_group_and_rank_recorded_errors():
    causes = admin_command.failure_causes([
        "worker went offline", "the device went offline", "something nobody classified"])
    assert causes[0]["count"] == 2
    assert sum(c["count"] for c in causes) == 3
    assert all(set(c) == {"key", "cause", "count"} for c in causes)


def test_failure_causes_of_nothing_is_empty():
    assert admin_command.failure_causes([]) == []
    assert admin_command.failure_causes(None) == []


def test_throughput_is_unmeasured_without_tokens_or_time():
    rows = [
        {"model": "a", "calls": 2, "errors": 0, "completion_tokens": 3000, "latency_ms": 100000},
        {"model": "b", "calls": 1, "errors": 1, "completion_tokens": 0, "latency_ms": 5000},
        {"model": "c", "calls": 1, "errors": 0, "completion_tokens": 50, "latency_ms": 0},
    ]
    got = {r["model"]: r for r in admin_command.throughput(rows)}
    assert got["a"]["tokens_per_second"] == 30.0
    assert got["b"]["tokens_per_second"] is None and got["b"]["errors"] == 1
    assert got["c"]["tokens_per_second"] is None


def test_readiness_names_what_is_missing():
    assert admin_command.readiness(1, 1, 2) == {"ready": True, "missing": []}
    assert admin_command.readiness(0, 0, 0)["missing"] == ["persona", "approved strategy", "topics"]
    assert admin_command.readiness(2, 0, 4) == {"ready": False, "missing": ["approved strategy"]}


def test_every_route_requires_the_platform_admin():
    from app.users import require_admin

    assert any(d.dependency is require_admin for d in admin_command.router.dependencies)
    assert {r.path for r in admin_command.router.routes} == {
        "/admin/command", "/admin/command/channels"}
    assert all(r.methods == {"GET"} for r in admin_command.router.routes)


def test_channel_roster_never_selects_creative_text():
    sql = admin_command._CHANNELS_SQL.lower()
    for column in ("c.persona,", "c.strategy,", "c.context", "access_token", "refresh_token",
                   "vi.script,", "vi.script ", "vi.hook", "vi.angle"):
        assert column not in sql
