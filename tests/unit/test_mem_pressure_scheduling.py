"""Phase 6: memory-pressure-aware heavy inference admission."""
import collections
import pathlib
import sys
import time

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "api"))
sys.path.insert(0, str(ROOT / "local"))
sys.path.insert(0, str(ROOT / "shared"))

from app import telemetry  # noqa: E402
import worker_client  # noqa: E402


def test_defer_policy_respects_pressure_and_swap_thresholds():
    assert telemetry.defer_heavy_for_memory(mem_pressure=None) is False
    assert telemetry.defer_heavy_for_memory(mem_pressure="normal") is False
    # Warning is expected with a resident local model; do not starve claims.
    assert telemetry.defer_heavy_for_memory(mem_pressure="warning") is False
    assert telemetry.defer_heavy_for_memory(mem_pressure="critical") is True
    total = 10 * 1024**3
    assert telemetry.defer_heavy_for_memory(
        mem_pressure=None, swap_used_bytes=int(0.89 * total), swap_total_bytes=total,
    ) is False
    assert telemetry.defer_heavy_for_memory(
        mem_pressure=None, swap_used_bytes=int(0.91 * total), swap_total_bytes=total,
    ) is True
    # Explicit normal/warning win over merely-saturated swap.
    assert telemetry.defer_heavy_for_memory(
        mem_pressure="normal", swap_used_bytes=int(0.92 * total), swap_total_bytes=total,
    ) is False
    assert telemetry.defer_heavy_for_memory(
        mem_pressure="warning", swap_used_bytes=int(0.92 * total), swap_total_bytes=total,
    ) is False
    # A ~full swap file is an emergency the label cannot override: this Mac
    # reports "warning" at 96.9% swap and heavy calls thrashed (554 s).
    assert telemetry.defer_heavy_for_memory(
        mem_pressure="warning", swap_used_bytes=int(0.96 * total), swap_total_bytes=total,
    ) is True
    assert telemetry.defer_heavy_for_memory(
        mem_pressure="normal", swap_used_bytes=total, swap_total_bytes=total,
    ) is True
    # 2026-12-08: this Mac reports `normal` while sticky swap sits at 96.1%.
    # The fixed 0.95 emergency tier deferred every heavy claim forever — a run
    # parked to its 900 s budget with four creative jobs still queued.
    assert telemetry.defer_heavy_for_memory(
        mem_pressure="normal", swap_used_bytes=int(0.961 * total),
        swap_total_bytes=total,
    ) is False


def test_client_policy_matches_api():
    total = 8 * 1024**3
    cases = [
        ({"mem_pressure": None}, False),
        ({"mem_pressure": "warning"}, False),
        ({"mem_pressure": "critical"}, True),
        ({"mem_pressure": None, "swap_used_bytes": total, "swap_total_bytes": total}, True),
        ({"mem_pressure": "normal", "swap_used_bytes": int(0.961 * total),
          "swap_total_bytes": total}, False),
    ]
    for kwargs, expected in cases:
        assert telemetry.defer_heavy_for_memory(**kwargs) is expected
        assert worker_client.defer_heavy_for_memory(**kwargs) is expected


def test_device_defers_only_on_fresh_elevated_telemetry(monkeypatch):
    device = "dddddddd-dddd-dddd-dddd-dddddddddddd"
    now = time.time()
    sample = {
        "at": now - 2,
        "system": {"mem_pressure": "critical", "swap_used_bytes": 1, "swap_total_bytes": 10},
        "clipdesk": {},
    }
    monkeypatch.setattr(telemetry, "_RING", {device: collections.deque([sample])})
    monkeypatch.setattr(telemetry, "_TABLE_OK", False)
    assert telemetry.device_defers_heavy_admission(device) is True
    stale = {**sample, "at": now - telemetry.STALE_SECONDS - 5}
    monkeypatch.setattr(telemetry, "_RING", {device: collections.deque([stale])})
    assert telemetry.device_defers_heavy_admission(device) is False


def test_local_defer_uses_pressure_signals(monkeypatch):
    monkeypatch.setattr(
        worker_client, "local_memory_admission_signals",
        lambda: ("critical", None, None),
    )
    assert worker_client.local_defer_heavy_admission() is True