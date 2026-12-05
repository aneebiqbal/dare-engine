"""Environment and connection checks. Prints PASS/FAIL, never a value."""
from __future__ import annotations

import os
import shutil
import subprocess

from .config import settings


def _check(name: str, ok: bool, detail: str = "") -> dict:
    return {"name": name, "ok": bool(ok), "detail": detail}


def run_checks() -> list[dict]:
    checks = []

    checks.append(_check(
        "DATABASE_URL set",
        bool(settings.database_url),
        "pooled connection string",
    ))
    checks.append(_check(
        "DATABASE_URL_DIRECT set",
        bool(settings.database_url_direct),
        "direct connection string for migrations and the worker",
    ))

    from . import db

    try:
        db.check()
        checks.append(_check("pooled database connect", True))
    except Exception as exc:
        checks.append(_check("pooled database connect", False, type(exc).__name__))

    try:
        from contextlib import closing

        with closing(db.connect(direct=True)) as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT 1")
                cur.fetchone()
        checks.append(_check("direct database connect", True))
    except Exception as exc:
        checks.append(_check("direct database connect", False, type(exc).__name__))

    checks.append(_check(
        "SESSION_SECRET changed",
        bool(settings.session_secret) and settings.session_secret != "change-me",
        "generate one locally: openssl rand -hex 32",
    ))
    from .keys import resolve

    checks.append(_check(
        "LLM_BASE_URL set",
        bool(settings.llm_base_url),
        "OpenAI-compatible base URL",
    ))
    checks.append(_check(
        "LLM_API_KEY present",
        bool(resolve("llm")),
        "never printed",
    ))
    checks.append(_check(
        "LLM_MODEL set",
        bool(settings.llm_model),
        "model id from the provider",
    ))
    research_keys = bool(
        resolve("youtube")
        or (resolve("reddit_client") and resolve("reddit_secret"))
        or resolve("rawg")
    )
    checks.append(_check(
        "research sources (optional)",
        True,
        "live keys present"
        if research_keys
        else "no source keys — the daily brain runs on the saved sample feed",
    ))

    from . import storage

    try:
        store = storage.get_storage()
        store.ensure_bucket()
        checks.append(_check(f"storage ({settings.storage_driver})", True))
    except Exception as exc:
        checks.append(_check(f"storage ({settings.storage_driver})", False, type(exc).__name__))

    # The worker owns TTS; ask its readiness endpoint.
    try:
        import json
        import urllib.request

        with urllib.request.urlopen("http://worker:8001/healthz/ready", timeout=5) as resp:
            worker = json.load(resp)
        checks.append(_check("worker reachable", True))
        # Voice-over is an optional, GPL-licensed add-on; not installed is not a
        # failure of the default build.
        checks.append(_check(
            "local TTS command (optional)",
            True,
            settings.tts_command if worker.get("tts") else f"{settings.tts_command} not installed — run `make voice`",
        ))
        voice_model = os.path.join(settings.tts_model_dir, f"{settings.tts_voice}.onnx")
        checks.append(_check(
            "voice model (optional)",
            True,
            voice_model if worker.get("voice_model") else f"{voice_model} not downloaded — run `make voice`",
        ))
    except Exception as exc:
        checks.append(_check("worker reachable", False, type(exc).__name__))
        checks.append(_check("local TTS command", False, "worker unreachable"))
        checks.append(_check("voice model present", False, "worker unreachable"))

    checks.append(_check("WEB_ORIGIN set", bool(settings.web_origin)))
    checks.extend(runtime_checks())
    return checks


def runtime_checks() -> list[dict]:
    """Resolved runtime contract. Informational names and ids only, no values
    from a credential; a line fails only when nothing could ever run."""
    from . import execution
    from .research_worker import JOB_CONTRACT_VERSION, KINDS

    mode = execution.mode()
    checks = [_check(
        f"execution mode: {mode}",
        mode != execution.UNAVAILABLE or execution.source() == "explicit",
        {
            "explicit": "set by EXECUTION_MODE",
            "provider": "derived from the configured provider",
            "default": "development default (EXECUTION_MODE_DEFAULT)",
            "none": "nothing can run AI work — set EXECUTION_MODE=REMOTE_WORKER "
                    "and pair a computer",
        }[execution.source()],
    )]
    if mode == execution.REMOTE_WORKER:
        text = settings.worker_text_model or "the device chooses"
        creative = settings.worker_creative_model or "the device chooses"
        checks.append(_check(
            "worker models", True, f"text: {text}; creative: {creative}"))
        try:
            from . import db

            with db.session() as conn:
                with conn.cursor() as cur:
                    cur.execute(
                        "SELECT count(*), count(*) FILTER (WHERE last_seen_at > "
                        "now() - interval '2 minutes') FROM worker_devices "
                        "WHERE status = 'paired'"
                    )
                    paired, online = cur.fetchone()
            checks.append(_check(
                "local worker (optional)", True,
                f"{online} online of {paired} paired"
                + ("" if online else " — AI work waits until a paired "
                                     "computer starts the Clipdesk worker"),
            ))
        except Exception as exc:
            checks.append(_check("local worker (optional)", True,
                                 f"unknown ({type(exc).__name__})"))
    explicit_id = (settings.deployment_id or "").strip()
    if explicit_id and settings.app_env != "production" and explicit_id.startswith("production-"):
        # Measured 2026-12-06: the repository `.env` carried
        # DEPLOYMENT_ID=production-6d20f83f, so every dev stack that read it
        # shared one job namespace and a stale worktree claimed another stack's
        # jobs. A dev stack sets its own id (scripts/dev_stack.sh); a leftover
        # production id here is the hazard, not the norm.
        checks.append(_check(
            "deployment id", False,
            f"'{explicit_id[:32]}' is a production id in a {settings.app_env} "
            "environment: every process reading the same .env shares one job "
            "namespace, so one stack's scheduler executes another's jobs",
        ))
    else:
        checks.append(_check(
            f"deployment id: {settings.resolved_deployment_id}", True,
            f"job contract v{JOB_CONTRACT_VERSION}; research kinds {', '.join(KINDS)}",
        ))
    checks.append(_check(
        f"database: {settings.database_kind}", True,
        "local compose Postgres" if settings.database_kind == "local"
        else "managed database — make sure no other deployment shares it "
             "(docs/product-reset/competing-runtime.md)",
    ))
    return checks


def status_main() -> None:
    """`python -m app.doctor status`: only the runtime lines, never fails."""
    for check in runtime_checks():
        suffix = f" — {check['detail']}" if check["detail"] else ""
        print(f"{'OK  ' if check['ok'] else 'WARN'}  {check['name']}{suffix}")


def main() -> None:
    checks = run_checks()
    failed = sum(1 for check in checks if not check["ok"])
    for check in checks:
        status = "PASS" if check["ok"] else "FAIL"
        suffix = f" — {check['detail']}" if check["detail"] else ""
        print(f"{status}  {check['name']}{suffix}")
    print(f"\n{len(checks) - failed}/{len(checks)} checks passed")
    raise SystemExit(1 if failed else 0)


if __name__ == "__main__":
    import sys

    if sys.argv[1:] == ["status"]:
        status_main()
    else:
        main()
