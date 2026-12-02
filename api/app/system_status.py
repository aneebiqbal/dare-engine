"""Read-only system status for the signed-in user.

Answers one question for the UI: can this account run AI work right now, and
if not, what is the one thing to do about it. It is built from configuration
and one local database read; it never calls a device, a model or a provider,
and it never returns a credential, a URL or a host name.
"""
from __future__ import annotations

from fastapi import APIRouter, Request

from . import db, execution
from .config import settings
from .research_worker import JOB_CONTRACT_VERSION
from .users import current_user

router = APIRouter()


def _devices(user_id: str) -> tuple[int, int]:
    """(paired devices, of which seen inside the online window)."""
    from .worker_protocol import ONLINE_WINDOW_SECONDS

    with db.session() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT count(*), count(*) FILTER (WHERE last_seen_at > now() "
                "- make_interval(secs => %s)) FROM worker_devices "
                "WHERE user_id = %s AND status = 'paired'",
                (ONLINE_WINDOW_SECONDS, user_id),
            )
            row = cur.fetchone()
    return int(row[0] or 0), int(row[1] or 0)


def inference_status(mode: str, paired: int | None, online: int | None) -> dict:
    """Pure: map a mode and device counts to ready / reason / action."""
    if mode == execution.REMOTE_WORKER:
        if paired is None or online is None:
            return {"ready": False, "reason": "The worker status could not be read.",
                    "action": "Reload the page; if it persists, run `make doctor`."}
        if online > 0:
            return {"ready": True, "reason": "A paired computer is online.",
                    "action": None}
        if paired > 0:
            return {"ready": False, "reason": "Your paired computer is offline.",
                    "action": "Start the Clipdesk worker on that computer. "
                              "Work already queued will resume by itself."}
        return {"ready": False, "reason": "No computer is paired with this account.",
                "action": "Pair this computer under Local workers, then start "
                          "the Clipdesk worker."}
    if mode == execution.AUTHORIZED_CLOUD_PROVIDER:
        return {"ready": True, "reason": "An authorized provider is configured "
                                         "(not probed).", "action": None}
    if mode == execution.LOCAL_DIRECT:
        if settings.llm_base_url and settings.llm_model:
            return {"ready": True, "reason": "This server runs the model itself "
                                             "(not probed).", "action": None}
        return {"ready": False, "reason": "LOCAL_DIRECT is selected but no model "
                                          "endpoint is configured.",
                "action": "Set LLM_BASE_URL and LLM_MODEL to the local model "
                          "server, then restart."}
    return {"ready": False, "reason": "No inference mode is configured.",
            "action": "Set EXECUTION_MODE=REMOTE_WORKER and pair a computer, or "
                      "configure an authorized provider, then restart."}


@router.get("/system/status")
def system_status(request: Request) -> dict:
    user = current_user(request)
    mode = execution.mode()
    paired = online = None
    if mode == execution.REMOTE_WORKER:
        try:
            paired, online = _devices(user["id"])
        except Exception:  # noqa: BLE001 - status must never fail the page
            paired = online = None
    return {
        "execution_mode": mode,
        "execution_mode_source": execution.source(),
        "deployment_id": settings.resolved_deployment_id,
        "job_contract_version": JOB_CONTRACT_VERSION,
        "database": settings.database_kind,
        "inference": inference_status(mode, paired, online),
    }
