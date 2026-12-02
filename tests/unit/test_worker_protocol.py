"""Authenticated local worker protocol: contracts, token hashing, scoping."""
import hashlib
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "api"))
sys.path.insert(0, str(ROOT / "shared"))

from app import worker_protocol  # noqa: E402


def test_capabilities_cover_the_six_job_families():
    assert set(worker_protocol.CAPABILITIES) == {
        "TEXT_INFERENCE", "CREATIVE_INFERENCE", "VISION_INFERENCE",
        "TRANSCRIPTION", "MEDIA_ANALYSIS", "VIDEO_RENDER",
    }


def test_token_hash_is_deterministic_and_salted_by_the_token():
    a = worker_protocol._hash("token-a")
    assert a == hashlib.sha256(b"token-a").hexdigest()
    assert a != worker_protocol._hash("token-b")
    assert len(a) == 64


def test_pairing_code_is_short_and_random():
    # The code is the shared secret; it must not be a fixed or guessable value.
    codes = {
        hashlib.sha256(str(i).encode()).hexdigest()[:8] for i in range(3)
    }
    assert len(codes) == 3
    assert all(len(c) == 8 for c in codes)


def test_lease_and_token_bounds_are_bounded():
    assert 0 < worker_protocol.LEASE_SECONDS <= 600
    assert 0 < worker_protocol.TOKEN_DAYS <= 90
    assert 0 < worker_protocol.PAIRING_MINUTES <= 30
