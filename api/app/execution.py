"""Inference execution modes.

Four logical modes, resolved once from configuration:

- ``LOCAL_DIRECT``              this process runs the model itself (standalone).
- ``REMOTE_WORKER``             the cloud enqueues typed jobs for an authorized
                                local device and waits durably for the result.
- ``AUTHORIZED_CLOUD_PROVIDER`` a paid/provider endpoint the owner authorized.
- ``UNAVAILABLE``               no inference can run; the app stays usable and
                                every AI surface reports an honest fallback.

A recorded or stub provider is never a valid production mode: it is a test
stand-in, so it resolves to ``UNAVAILABLE`` and the production guard refuses to
boot. Nothing here fabricates a result.
"""
from __future__ import annotations

from .config import settings

LOCAL_DIRECT = "LOCAL_DIRECT"
REMOTE_WORKER = "REMOTE_WORKER"
AUTHORIZED_CLOUD_PROVIDER = "AUTHORIZED_CLOUD_PROVIDER"
UNAVAILABLE = "UNAVAILABLE"
MODES = (LOCAL_DIRECT, REMOTE_WORKER, AUTHORIZED_CLOUD_PROVIDER, UNAVAILABLE)

# Providers that replay or invent output. They are test-only.
NON_PRODUCTION_PROVIDERS = ("recorded", "stub")


def mode() -> str:
    raw = (settings.execution_mode or "").strip().upper()
    if raw in MODES:
        return raw
    provider = (settings.llm_provider or "").lower()
    if provider in NON_PRODUCTION_PROVIDERS:
        return UNAVAILABLE
    if provider == "openai" and settings.ai_configured:
        return AUTHORIZED_CLOUD_PROVIDER
    return UNAVAILABLE


def is_remote() -> bool:
    return mode() == REMOTE_WORKER


def can_infer() -> bool:
    return mode() in (LOCAL_DIRECT, REMOTE_WORKER, AUTHORIZED_CLOUD_PROVIDER)


def assert_production_safe() -> None:
    """Refuse a configuration that would silently fake production inference."""
    if settings.app_env != "production":
        return
    provider = (settings.llm_provider or "").lower()
    if provider in NON_PRODUCTION_PROVIDERS and not (settings.execution_mode or "").strip():
        raise RuntimeError(
            "LLM_PROVIDER is 'recorded' or 'stub'; recorded providers are "
            "test-only and must never serve production recommendations or scripts"
        )
    if mode() == UNAVAILABLE and not (settings.execution_mode or "").strip():
        # UNAVAILABLE is an honest state only when it is an explicit choice
        # (remote worker offline). An accidental missing key must not boot.
        if not settings.ai_configured:
            raise RuntimeError(
                "no inference execution mode is configured; set EXECUTION_MODE "
                "(LOCAL_DIRECT, REMOTE_WORKER or AUTHORIZED_CLOUD_PROVIDER) "
                "or provide a provider"
            )
