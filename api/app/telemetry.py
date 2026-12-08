"""Live hardware telemetry from a paired device.

The device (local/worker_client.py) samples cheap, root-free probes every few
seconds and posts small batches to ``POST /worker/heartbeat/telemetry`` with
its worker token. The path sits under ``/worker/heartbeat`` on purpose: it
shares the device budget in the rate limiter, never the 60/min general one.

Storage is a bounded ring buffer: table ``worker_telemetry`` (migration 0078)
keeps ``HISTORY_SECONDS`` per device and prunes on every insert. Before the
migration exists (or if the write fails) an in-process ring of the same size
is used, so a fresh API still shows the last minutes it received.

Rules kept here, not in the browser:
- Only whitelisted numeric fields are stored; anything else is dropped.
- A metric the device could not measure stays ``None`` ("Unavailable"),
  never a guess or a zero.
- Whole-computer figures (``system``) and ClipDesk's own processes
  (``clipdesk``) are separate objects.
- Sample times are corrected for device clock skew with the device's
  ``sent_at``, then clamped to the receive time.
"""
from __future__ import annotations

import collections
import json
import math
import threading
import time
import uuid

from fastapi import APIRouter, Depends, HTTPException, Request

from . import db
from .users import current_user

router = APIRouter()

HISTORY_SECONDS = 15 * 60
# The worker samples every ~3 s; a sample older than this is stale.
STALE_SECONDS = 20
MAX_BATCH = 20
# A device posting faster than this is throttled (samples are dropped, not
# queued): the ring stays bounded even against a misbehaving client.
MIN_POST_INTERVAL = 1.5
SAMPLE_INTERVAL_HINT = 3

SYSTEM_FIELDS = {
    # name: (min, max)
    "cpu_pct": (0, 100),
    "gpu_pct": (0, 100),
    "mem_used_bytes": (0, 2**50),
    "mem_total_bytes": (0, 2**50),
    "swap_used_bytes": (0, 2**50),
    "swap_total_bytes": (0, 2**50),
    "disk_free_bytes": (0, 2**55),
    "disk_total_bytes": (0, 2**55),
    "gpu_mem_bytes": (0, 2**50),
    "temp_c": (-20, 150),
    "net_rx_bps": (0, 2**40),
    "net_tx_bps": (0, 2**40),
    "load_1m": (0, 10_000),
}
CLIPDESK_FIELDS = {
    "worker_cpu_pct": (0, 10_000),
    "worker_rss_bytes": (0, 2**50),
    "ollama_cpu_pct": (0, 10_000),
    "ollama_rss_bytes": (0, 2**50),
    "model_mem_bytes": (0, 2**50),
    "tokens_per_second": (0, 100_000),
    "last_tokens_per_second": (0, 100_000),
    "active_slots": (0, 64),
    "slots_total": (0, 64),
}
PRESSURE = ("normal", "warning", "critical")
THERMAL = ("nominal", "fair", "serious", "critical")
# Phase 6 scheduling: defer new heavy inference only under critical VM pressure
# (never kill apps or purge caches). Warning is expected while a large local
# model is resident; treating it as a hard gate left devices online but idle
# until run budgets expired. When pressure is unknown, swap >= 90% full is
# treated as elevated.
ELEVATED_MEM_PRESSURE = frozenset({"critical"})
SWAP_SATURATED_RATIO = 0.90
# Above this the machine is effectively out of memory regardless of the
# pressure label; heavy admission must wait even when it says "warning".
SWAP_EMERGENCY_RATIO = 0.95
MEM_PRESSURE_DEFER_REASON = "mem_pressure_elevated"

# In-process fallback ring: device_id -> deque of (epoch, sample).
_RING: dict[str, collections.deque] = {}
_LAST_POST: dict[str, float] = {}
_LOCK = threading.Lock()
_TABLE_OK: bool | None = None


def _num(value, lo: float, hi: float) -> float | int | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    if isinstance(value, float) and not math.isfinite(value):
        return None
    if value < lo or value > hi:
        return None
    return round(value, 2) if isinstance(value, float) else value


def _text(value, limit: int) -> str | None:
    if not isinstance(value, str):
        return None
    value = "".join(ch for ch in value if ch.isprintable()).strip()
    return value[:limit] or None


def sanitize_sample(raw, *, offset: float = 0.0, now: float | None = None) -> dict | None:
    """One device sample reduced to the whitelist, or None when unusable."""
    if not isinstance(raw, dict):
        return None
    now = time.time() if now is None else now
    at = raw.get("at")
    if isinstance(at, bool) or not isinstance(at, (int, float)) or not math.isfinite(at):
        return None
    at = float(at) + offset
    if at > now + 2 or at < now - HISTORY_SECONDS:
        return None
    at = min(at, now)
    system_in = raw.get("system") if isinstance(raw.get("system"), dict) else {}
    own_in = raw.get("clipdesk") if isinstance(raw.get("clipdesk"), dict) else {}
    system = {k: _num(system_in.get(k), *b) for k, b in SYSTEM_FIELDS.items()}
    pressure = system_in.get("mem_pressure")
    system["mem_pressure"] = pressure if pressure in PRESSURE else None
    thermal = system_in.get("thermal")
    system["thermal"] = thermal if thermal in THERMAL else None
    own = {k: _num(own_in.get(k), *b) for k, b in CLIPDESK_FIELDS.items()}
    models = []
    for m in (own_in.get("models_loaded") or [])[:4] if isinstance(own_in.get("models_loaded"), list) else []:
        if not isinstance(m, dict):
            continue
        name = _text(m.get("name"), 80)
        if name:
            models.append({
                "name": name,
                "size_bytes": _num(m.get("size_bytes"), 0, 2**50),
                "vram_bytes": _num(m.get("vram_bytes"), 0, 2**50),
            })
    own["models_loaded"] = models
    job = own_in.get("job") if isinstance(own_in.get("job"), dict) else None
    own["job"] = (
        {"id": _text(job.get("id"), 40), "task": _text(job.get("task"), 40),
         "model": _text(job.get("model"), 80)}
        if job else None
    )
    sources = raw.get("sources") if isinstance(raw.get("sources"), dict) else {}
    return {
        "at": round(at, 3),
        "system": system,
        "clipdesk": own,
        "sources": {str(k)[:24]: _text(v, 40) for k, v in list(sources.items())[:16]},
    }


def defer_heavy_for_memory(
    *,
    mem_pressure: str | None = None,
    swap_used_bytes: int | float | None = None,
    swap_total_bytes: int | float | None = None,
) -> bool:
    """True when new heavy inference admission should wait for memory to ease."""
    ratio = None
    if (
        swap_used_bytes is not None
        and swap_total_bytes is not None
        and swap_total_bytes > 0
    ):
        ratio = swap_used_bytes / swap_total_bytes
    if mem_pressure in ELEVATED_MEM_PRESSURE:
        return True
    # The OS pressure label outranks the swap counter, except when swap is
    # genuinely near full. macOS swap is sticky — it reports what was once paged
    # out, not what is needed now — so a fixed 0.95 emergency tier starved every
    # heavy claim forever: measured 2026-12-08, the Mac reported `normal` at
    # 96.1% swap and a run parked until its 900 s budget expired with four
    # creative jobs still queued. `warning` keeps the 0.95 tier, because that is
    # the measured thrash case (2026-12-06: a 6k-token ideation call ran 554 s).
    if mem_pressure in ("normal", "warning"):
        limit = 0.99 if mem_pressure == "normal" else SWAP_EMERGENCY_RATIO
        return ratio is not None and ratio >= limit
    # Pressure unknown: the swap heuristics stand on their own.
    if ratio is not None and ratio >= SWAP_EMERGENCY_RATIO:
        return True
    if ratio is not None and ratio >= SWAP_SATURATED_RATIO:
        return True
    return False


def latest_admission_memory(device_id: str) -> dict:
    """Latest fresh telemetry for admission gating, or unknowns when stale."""
    snap = summarize(_history(device_id, STALE_SECONDS + 5))
    if snap.get("stale") or not snap.get("latest"):
        return {"mem_pressure": None, "swap_used_bytes": None, "swap_total_bytes": None}
    system = snap["latest"].get("system") if isinstance(snap["latest"].get("system"), dict) else {}
    return {
        "mem_pressure": system.get("mem_pressure"),
        "swap_used_bytes": system.get("swap_used_bytes"),
        "swap_total_bytes": system.get("swap_total_bytes"),
    }


def device_defers_heavy_admission(device_id: str) -> bool:
    signals = latest_admission_memory(device_id)
    return defer_heavy_for_memory(**signals)


def _ring(device_id: str) -> collections.deque:
    ring = _RING.get(device_id)
    if ring is None:
        ring = _RING[device_id] = collections.deque(maxlen=int(HISTORY_SECONDS / 1.5))
    return ring


def _remember(device_id: str, samples: list[dict]) -> None:
    with _LOCK:
        ring = _ring(device_id)
        for s in samples:
            ring.append(s)
        cutoff = time.time() - HISTORY_SECONDS
        while ring and ring[0]["at"] < cutoff:
            ring.popleft()


def _store(device_id: str, samples: list[dict]) -> bool:
    """One autocommit statement: insert the batch and prune the ring."""
    global _TABLE_OK
    if _TABLE_OK is False:
        return False
    try:
        db.write_one(
            "WITH ins AS (INSERT INTO worker_telemetry (device_id, sampled_at, sample) "
            "  SELECT %s::uuid, to_timestamp((e->>'at')::float8), e "
            "  FROM jsonb_array_elements(%s::jsonb) e RETURNING 1) "
            "DELETE FROM worker_telemetry WHERE device_id = %s::uuid "
            "AND sampled_at < now() - make_interval(secs => %s)",
            (device_id, json.dumps(samples), device_id, HISTORY_SECONDS),
        )
        _TABLE_OK = True
        return True
    except Exception as exc:  # noqa: BLE001 - telemetry never breaks the device
        if "worker_telemetry" in str(exc) and "does not exist" in str(exc):
            _TABLE_OK = False  # pre-migration: memory only until restart
        return False


def _device(request: Request) -> dict:
    # Imported lazily: worker_protocol mounts this router at import time.
    from .worker_protocol import current_device

    return current_device(request)


@router.post("/worker/heartbeat/telemetry")
def post_telemetry(payload: dict, device: dict = Depends(_device)):
    """Accept up to MAX_BATCH samples. Returns how many were kept."""
    now = time.time()
    with _LOCK:
        last = _LAST_POST.get(device["id"], 0.0)
        if now - last < MIN_POST_INTERVAL:
            return {"ok": True, "accepted": 0, "throttled": True,
                    "interval_seconds": SAMPLE_INTERVAL_HINT}
        _LAST_POST[device["id"]] = now
    raw = payload.get("samples") if isinstance(payload, dict) else None
    if not isinstance(raw, list):
        raise HTTPException(422, "samples must be a list")
    sent_at = payload.get("sent_at")
    offset = 0.0
    if isinstance(sent_at, (int, float)) and not isinstance(sent_at, bool) and math.isfinite(sent_at):
        offset = now - float(sent_at)
        if abs(offset) < 1.0:
            offset = 0.0  # network latency, not skew
    samples = [s for s in (sanitize_sample(r, offset=offset, now=now) for r in raw[-MAX_BATCH:]) if s]
    if samples:
        _remember(device["id"], samples)
        stored = _store(device["id"], samples)
    else:
        stored = False
    return {"ok": True, "accepted": len(samples), "stored": stored,
            "interval_seconds": SAMPLE_INTERVAL_HINT}


def _devices_for(user: dict) -> list[dict]:
    rows = db.read(
        "SELECT id::text, name, last_seen_at, status, "
        "extract(epoch from now() - last_seen_at) "
        "FROM worker_devices WHERE user_id = %s AND status = 'paired' "
        "ORDER BY last_seen_at DESC NULLS LAST LIMIT 5",
        (user["id"],),
    )
    return [
        {"id": r[0], "name": r[1],
         "last_seen_at": r[2].isoformat() if r[2] else None,
         "online": r[4] is not None and float(r[4]) < 45}
        for r in rows
    ]


def _history(device_id: str, seconds: int) -> list[dict]:
    if _TABLE_OK is not False:
        try:
            rows = db.read(
                "SELECT sample FROM worker_telemetry WHERE device_id = %s::uuid "
                "AND sampled_at > now() - make_interval(secs => %s) "
                "ORDER BY sampled_at",
                (device_id, seconds),
            )
            if rows:
                return [r[0] for r in rows if isinstance(r[0], dict)]
        except Exception:  # noqa: BLE001 - fall back to this process's ring
            pass
    cutoff = time.time() - seconds
    with _LOCK:
        return [s for s in _RING.get(device_id, ()) if s["at"] >= cutoff]


def summarize(samples: list[dict], now: float | None = None) -> dict:
    """Latest sample plus freshness. Pure, for tests."""
    now = time.time() if now is None else now
    latest = samples[-1] if samples else None
    age = round(now - latest["at"], 1) if latest else None
    return {
        "latest": latest,
        "measured_at": latest["at"] if latest else None,
        "age_seconds": age,
        "stale": latest is None or age > STALE_SECONDS,
    }


@router.get("/me/telemetry")
def my_telemetry(request: Request, minutes: int = 15, device_id: str | None = None):
    """The caller's devices with up to 15 minutes of samples each."""
    user = current_user(request)
    seconds = max(60, min(int(minutes) * 60, HISTORY_SECONDS))
    devices = _devices_for(user)
    if device_id:
        try:
            device_id = str(uuid.UUID(device_id))
        except ValueError:
            raise HTTPException(404, "device not found")
        devices = [d for d in devices if d["id"] == device_id]
    now = time.time()
    out = []
    for d in devices:
        samples = _history(d["id"], seconds)
        out.append({**d, **summarize(samples, now), "samples": samples})
    return {
        "now": now, "window_seconds": seconds, "stale_after_seconds": STALE_SECONDS,
        "devices": out,
    }
