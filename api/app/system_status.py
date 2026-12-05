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

# Keep in sync with FastAPI(version=…) in main.py — diagnostics only.
API_VERSION = "0.6.0"


def _devices(user_id: str) -> tuple[int, int, dict | None]:
    """(paired devices, online count, primary device summary or None)."""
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
            cur.execute(
                "SELECT id::text, name, "
                "(last_seen_at > now() - make_interval(secs => %s)) AS online, "
                "last_seen_at "
                "FROM worker_devices "
                "WHERE user_id = %s AND status = 'paired' "
                "ORDER BY (last_seen_at > now() - make_interval(secs => %s)) DESC, "
                "last_seen_at DESC NULLS LAST LIMIT 1",
                (ONLINE_WINDOW_SECONDS, user_id, ONLINE_WINDOW_SECONDS),
            )
            primary = cur.fetchone()
    device = None
    if primary:
        device = {
            "id": primary[0],
            "name": primary[1],
            "status": "online" if primary[2] else "offline",
            "last_seen_at": primary[3].isoformat() if primary[3] else None,
        }
    return int(row[0] or 0), int(row[1] or 0), device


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


@router.get("/system/golden-time")
def golden_time_status(request: Request) -> dict:
    """The Autonomous controls: mode, real resources, what is admitted, queued."""
    current_user(request)
    from . import golden_time

    return golden_time.status()


@router.put("/system/golden-time")
def golden_time_set_mode(request: Request, payload: dict) -> dict:
    """Change the operating mode. Deployment-wide, so an admin action."""
    from .users import require_admin

    require_admin(request)
    from . import golden_time

    body = payload or {}
    chosen = golden_time.set_mode(body.get("mode"))
    return {"mode": chosen, "modes": list(golden_time.OPERATING_MODES),
            "status": golden_time.status()}


@router.post("/system/golden-time/recover")
def golden_time_recover(request: Request) -> dict:
    """Run the recovery lifecycle once: observe, release what we own, reassess.

    Refusal alone is not recovery. This is the operator-triggered half; the
    scheduler's own admission still prevents queueing work the machine cannot
    carry.
    """
    from .users import require_admin

    require_admin(request)
    from . import golden_time

    return golden_time.recover()


@router.get("/system/status")
def system_status(request: Request) -> dict:
    user = current_user(request)
    mode = execution.mode()
    paired = online = None
    device = None
    if mode == execution.REMOTE_WORKER:
        try:
            paired, online, device = _devices(user["id"])
        except Exception:  # noqa: BLE001 - status must never fail the page
            paired = online = None
            device = None
    else:
        try:
            paired, online, device = _devices(user["id"])
        except Exception:  # noqa: BLE001
            device = None
    return {
        "api_version": API_VERSION,
        "app_env": settings.app_env,
        "execution_mode": mode,
        "execution_mode_source": execution.source(),
        "deployment_id": settings.resolved_deployment_id,
        "job_contract_version": JOB_CONTRACT_VERSION,
        "database": settings.database_kind,
        "database_name": settings.database_name or None,
        "connected_device": device,
        "inference": inference_status(mode, paired, online),
    }
