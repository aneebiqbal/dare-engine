import os
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from . import db, storage
from .account import router as account_router
from .assets import router as assets_router
from .assistant import router as assistant_router
from .audience_problems import router as audience_problems_router
from .competitor_intel import router as competitor_intel_router
from .creative_memory import router as creative_memory_router
from .creator_execution import router as creator_execution_router
from .draft import router as draft_router
from .invention_package import router as invention_package_router
from .workshop import router as workshop_router
from .interchange import router as interchange_router
from .recordings import router as recordings_router
from .voiceover import router as voiceover_router
from .cursor import router as cursor_router
from .webcam import router as webcam_router
from .reconcile import router as reconcile_router
from .research_gateway import router as research_gateway_router
from .directions import router as directions_router
from .references import router as references_router
from .admin import router as admin_router
from .admin_overview import router as admin_overview_router
from .admin_command import router as admin_command_router
from .candidate_recovery import router as candidate_recovery_router
from .ai import router as ai_router
from .auth import router as auth_router
from .calendar import router as calendar_router
from .channel_personas import router as channel_personas_router
from .channel_research import router as channel_research_router
from .clips import router as clips_router
from .community import router as community_router
from .config import settings
from .creators import router as creators_router
from .dashboard import router as dashboard_router
from .director import router as director_router
from .editorial import router as editorial_router
from .errors import router as errors_router
from .engine import router as engine_router
from .games import router as games_router
from .hooks import router as hooks_router
from .launch import router as launch_router
from .feedback import router as feedback_router
from .learning import router as learning_router
from .growth import router as growth_router
from .ideas import router as ideas_router
from .invention import router as invention_router
from .keys import router as keys_router
from .longform import router as longform_router
from .missions import router as missions_router
from .models import router as models_router
from .moments import router as moments_router
from .obs import router as obs_router
from .onboarding import router as onboarding_router
from .opportunities import router as opportunities_router
from .overview import router as overview_router
from .pipeline import router as pipeline_router
from .pipeline_catalog import router as pipeline_catalog_router
from .production_actions import router as production_actions_router
from .production_brain import router as production_brain_router
from .projects import router as projects_router
from .production import router as production_router
from .production_book import router as production_book_router
from .provider import router as provider_router
from .rules import router as rules_router
from .runtime_status import router as runtime_status_router
from .socialcrawl import router as socialcrawl_router
from .ratelimit import RateLimitMiddleware
from .script_studio import router as script_studio_router
from .skill_registry import router as skill_registry_router
from .ssd import router as ssd_router
from .storytelling import router as storytelling_router
from .studio import router as studio_router
from .system_status import router as system_status_router
from .topics import router as topics_router
from .tours import router as tours_router
from .ui_feeds import router as ui_feeds_router
from .users import csrf_protect
from .wizard import router as wizard_router
from .worker_protocol import router as worker_router


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings.assert_safe_for_production()
    # A bare `uvicorn app.main:app` reads .env too; fail before serving rather
    # than after the scheduler has already claimed another deployment's jobs.
    settings.assert_namespace_safe()
    from .execution import assert_production_safe, mode

    assert_production_safe()
    print(f"inference execution mode: {mode()}", flush=True)
    db.migrate()
    # A run still marked running at boot was interrupted; never report it done.
    try:
        from .research import recover_interrupted

        recover_interrupted()
    except Exception:
        pass
    try:
        from .intelligence import recover_interrupted as recover_topic_runs

        recover_topic_runs()
    except Exception:
        pass
    # Curated platform rules are idempotent; a stale rule is surfaced, not hidden.
    try:
        from .platform_rules import seed as seed_rules

        seed_rules()
    except Exception:
        pass
    storage.ensure_bucket()
    try:
        from .retention import sweep

        sweep()
    except Exception:
        pass  # retention must never block startup
    if settings.research_enabled:
        from .research import start_scheduler

        start_scheduler(autonomous=True)
        from .research_worker import start as start_research_worker

        start_research_worker(autonomous=True)
    else:
        # Maintenance is not autonomy. Lease reaping, checkpoint recovery,
        # device-stop resume, job reconciliation and interrupted package
        # recovery must keep running while autonomous missions are off.
        from .research import start_scheduler

        start_scheduler(autonomous=False)
        from .research_worker import start as start_research_worker

        start_research_worker(autonomous=False)
    # Lab runs are enqueued by POST /lab/invent; a restart must still drain the
    # queue instead of leaving them parked until the next request.
    try:
        from .invention import start as start_lab_worker

        start_lab_worker()
    except Exception:
        pass  # a lab worker must never block API startup
    try:
        from .competitor_intel import start_worker as start_intel_worker

        start_intel_worker()
    except Exception:
        pass  # same rule for the competitor refresh runner
    yield


app = FastAPI(title="Clipdesk Missions API", version="0.6.0", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=[os.environ.get("WEB_ORIGIN", "http://localhost:3100")],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
app.add_middleware(
    RateLimitMiddleware,
    limit=settings.rate_limit_requests,
    window_seconds=settings.rate_limit_window,
    auth_limit=settings.rate_limit_auth,
    poll_limit=settings.rate_limit_poll,
    # Agent A (D13): polls are budgeted per signed-in session; this is the
    # per-IP ceiling above those budgets.
    poll_ip_limit=settings.rate_limit_poll_ip,
)
# Agent A (D7): a daily-limit unit reserved by a request that fails is given back.
from .user_limits import LimitRefundMiddleware  # noqa: E402

app.add_middleware(LimitRefundMiddleware)


@app.exception_handler(HTTPException)
async def http_error_handler(request: Request, exc: HTTPException):
    # Consistent shape, with `detail` kept for older clients.
    return JSONResponse(
        status_code=exc.status_code,
        content={"detail": exc.detail, "error": {"status": exc.status_code, "message": exc.detail}},
    )


# A non-UUID path id against a uuid column raises this; without a handler it is
# an unhandled 500. Report it as the client error it is.
try:
    from psycopg.errors import InvalidTextRepresentation

    @app.exception_handler(InvalidTextRepresentation)
    async def invalid_id_handler(request: Request, exc: InvalidTextRepresentation):
        return JSONResponse(
            status_code=422,
            content={
                "detail": "invalid id",
                "error": {"status": 422, "message": "invalid id"},
            },
        )
except Exception:  # pragma: no cover - psycopg always present in the app
    pass


for router in (
    auth_router,
    assets_router,
    assistant_router,
    skill_registry_router,
    invention_router,
    storytelling_router,
    production_book_router,
    competitor_intel_router,
    audience_problems_router,
    creative_memory_router,
    creator_execution_router,
    invention_package_router,
    workshop_router,
    interchange_router,
    recordings_router,
    voiceover_router,
    cursor_router,
    webcam_router,
    draft_router,
    reconcile_router,
    # Registered before the ideas router so /ideas/feed and /ideas/seen are
    # not captured by /ideas/{idea_id}.
    dashboard_router,
    runtime_status_router,
    onboarding_router,
    channel_research_router,
    channel_personas_router,
    opportunities_router,
    calendar_router,
    longform_router,
    missions_router,
    models_router,
    clips_router,
    projects_router,
    production_router,
    community_router,
    account_router,
    admin_router,
    admin_overview_router,
    admin_command_router,
    candidate_recovery_router,
    creators_router,
    director_router,
    ai_router,
    editorial_router,
    errors_router,
    engine_router,
    games_router,
    ideas_router,
    script_studio_router,
    obs_router,
    keys_router,
    overview_router,
    pipeline_router,
    pipeline_catalog_router,
    production_brain_router,
    production_actions_router,
    moments_router,
    learning_router,
    feedback_router,
    provider_router,
    socialcrawl_router,
    references_router,
    rules_router,
    system_status_router,
    ssd_router,
    studio_router,
    topics_router,
    tours_router,
    ui_feeds_router,
    wizard_router,
    worker_router,
    research_gateway_router,
    directions_router,
):
    app.include_router(router, dependencies=[Depends(csrf_protect)])
app.include_router(hooks_router)
# Public landing page: anonymous visitors have no CSRF cookie and these routes carry no session privilege.
app.include_router(launch_router)
app.include_router(growth_router)


@app.get("/healthz")
def healthz():
    return {"status": "ok"}


@app.get("/healthz/ready")
def ready():
    db.check()
    return {"status": "ready"}


@app.get("/healthz/version")
def version():
    """The source digest this process loaded (api/app/build_info.py). Compare
    with ``python scripts/source_digest.py`` to prove a fix reached a host."""
    from . import build_info

    return build_info.info()


@app.get("/healthz/runtime")
def runtime():
    """Which code, database, scheduler and execution mode this process is.

    Two API processes on one database look identical from the outside, and a
    stale one will happily claim and execute the other's jobs. This is what
    tells them apart, and whether this process owns the scheduler lease.
    """
    from . import build_info, scheduler_lease
    from .config import settings
    from .execution import mode

    identity = scheduler_lease.process_identity()
    held = scheduler_lease.holder() or {}
    return {
        "pid": os.getpid(),
        "commit": build_info.info().get("build_label"),
        "source_digest": build_info.info().get("source_digest"),
        "database": {
            "host": settings.database_host,
            "name": settings.database_name,
            "kind": settings.database_kind,
        },
        "deployment_id": settings.resolved_deployment_id,
        "execution_mode": mode(),
        "scheduler": {
            "identity": identity,
            "lease_holder": held.get("identity"),
            "holds_lease": held.get("identity") == identity,
        },
    }
