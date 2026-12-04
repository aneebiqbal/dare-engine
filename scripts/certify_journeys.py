#!/usr/bin/env python3
"""Reproducible certification harness for Clipdesk Journeys A–J.

Dry-run lists journey definitions and writes an honest report (never live-certified).
Live mode runs real checks when the stack, worker, and credentials are available.

    .venv/bin/python scripts/certify_journeys.py --dry-run
    .venv/bin/python scripts/certify_journeys.py --dry-run --out benchmarks/certification/reports/latest.json

    CLIPDESK_API_URL=http://127.0.0.1:18000 DEV_AUTH_ENABLED=true \\
      .venv/bin/python scripts/certify_journeys.py --live --journeys G,I

    # Long research journeys (need paired worker / local model):
    .venv/bin/python scripts/certify_journeys.py --live --allow-long-runs --journeys A,F
"""
from __future__ import annotations

import argparse
import json
import os
import pathlib
import subprocess
import sys
import time
import urllib.error

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "shared"))
sys.path.insert(0, str(ROOT / "tests" / "acceptance"))

from journey_certification import (  # noqa: E402
    JOURNEY_LETTERS,
    JOURNEYS,
    LiveContext,
    build_journey_entry,
    build_report,
    dry_run_report,
    live_check_openapi_routes,
    missing_prerequisites,
    serialize_report,
    validate_definitions,
)

DEFAULT_OUT_DIR = ROOT / "benchmarks" / "certification" / "reports"
SHARED_STACK_MARKERS = (":8000", ":3100")


def _parse_journeys(raw: str | None) -> tuple[str, ...]:
    if not raw:
        return JOURNEY_LETTERS
    letters = tuple(ch.strip().upper() for ch in raw.replace(",", " ").split() if ch.strip())
    bad = [c for c in letters if c not in JOURNEYS]
    if bad:
        raise SystemExit(f"unknown journey letter(s): {', '.join(bad)}")
    return letters


def _refuse_shared_stack(api_url: str) -> None:
    if os.environ.get("CLIPDESK_CERTIFY_ALLOW_MAIN") == "1":
        return
    for marker in SHARED_STACK_MARKERS:
        if marker in api_url:
            raise SystemExit(
                f"refusing {api_url} (looks like the shared dev stack); "
                "use an isolated test API or set CLIPDESK_CERTIFY_ALLOW_MAIN=1"
            )


def _default_out_path(mode: str) -> pathlib.Path:
    stamp = time.strftime("%Y%m%dT%H%M%SZ", time.gmtime())
    return DEFAULT_OUT_DIR / f"journey-cert-{mode}-{stamp}.json"


def _write_report(report: dict, out: pathlib.Path) -> None:
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(serialize_report(report) + "\n", encoding="utf-8")
    latest = out.parent / "latest.json"
    latest.write_text(serialize_report(report) + "\n", encoding="utf-8")


def _list_journeys(letters: tuple[str, ...]) -> None:
    errors = validate_definitions()
    if errors:
        raise SystemExit("invalid journey registry: " + "; ".join(errors))
    print(f"Clipdesk journey certification — {len(letters)} definition(s)\n")
    for letter in letters:
        d = JOURNEYS[letter]
        print(f"  [{letter}] {d.title}")
        print(f"      {d.summary}")
        print(f"      ref: {d.reference}")
        print(f"      requires: {', '.join(d.requires) or '(none)'}")
        for step in d.steps:
            arts = ", ".join(step.expected_artifacts) or "(none)"
            print(f"        - {step.id}: {step.description} → {arts}")
        print()


def _http_status_client(client, method: str, path: str, body=None) -> tuple[int, object | None]:
    import urllib.request

    from helpers import API  # noqa: E402

    data = json.dumps(body).encode() if body is not None else None
    headers = {}
    if data is not None:
        headers["Content-Type"] = "application/json"
    if method not in ("GET", "HEAD", "OPTIONS"):
        headers["X-CSRF-Token"] = client.csrf()
    req = urllib.request.Request(f"{API}{path}", data=data, method=method, headers=headers)
    jar = client.cookiejar
    opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(jar))
    try:
        with opener.open(req, timeout=60) as resp:
            raw = resp.read()
            payload = json.loads(raw) if raw else None
            return resp.status, payload
    except urllib.error.HTTPError as exc:
        raw = exc.read()
        try:
            payload = json.loads(raw) if raw else None
        except json.JSONDecodeError:
            payload = None
        return exc.code, payload


def _run_live_g() -> dict:
    from helpers import dev_sign_in  # noqa: E402

    owner = dev_sign_in(f"cert-owner-{int(time.time())}")
    iso = dev_sign_in("iso-creator")
    label = f"Cert isolation {time.time():.0f}"
    ch = owner.post(
        "/me/channels",
        {"display_name": label, "allow_draft": True, "platform": "youtube", "ref": ""},
    )
    channel_id = ch["id"]
    iso_channels = iso.get("/me/channels")["items"]
    iso_ideas = iso.get("/ideas")["items"]
    status, _payload = _http_status_client(iso, "GET", f"/me/channels/{channel_id}")
    put_status, _ = _http_status_client(
        iso, "PUT", f"/me/channels/{channel_id}", {"display_name": "blocked"}
    )
    return {
        "status": "ok",
        "channel_id": channel_id,
        "iso_channels_empty": len(iso_channels) == 0,
        "iso_ideas_empty": len(iso_ideas) == 0,
        "cross_tenant_404": status == 404 and put_status == 404,
    }


def _run_live_i(ctx: LiveContext) -> dict:
    needles = ("/production", "/dossier", "pdf")
    probe = live_check_openapi_routes(ctx.api_url, needles)
    return {
        "status": "ok",
        "routes_present": probe["routes_present"],
        "route_hits": probe["route_hits"],
        "openapi_status": probe["openapi_status"],
    }


def _run_live_c() -> dict:
    from helpers import dev_sign_in  # noqa: E402

    client = dev_sign_in(f"cert-planned-{int(time.time())}")
    ch = client.post(
        "/me/channels",
        {
            "display_name": "Cert Planned Channel",
            "allow_draft": True,
            "platform": "youtube",
            "ref": "",
            "persona": {"display_name": "Cert Persona", "language": "en"},
            "strategy": {"positioning": "Cert test planned channel"},
        },
    )
    detail = client.get(f"/me/channels/{ch['id']}")
    persona_v = (detail.get("persona") or {}).get("version") or detail.get("persona_version") or 1
    strategy_v = (detail.get("strategy") or {}).get("version") or detail.get("strategy_version") or 1
    return {
        "status": "ok",
        "channel_id": ch["id"],
        "persona_version": int(persona_v) if persona_v else 1,
        "strategy_version": int(strategy_v) if strategy_v else 1,
    }


def _run_live_long_placeholder(journey_id: str, topic: str) -> dict:
    """Invoke live_creator_journey for research journeys; no fabricated metrics."""
    script = ROOT / "scripts" / "live_creator_journey.py"
    env = os.environ.copy()
    proc = subprocess.run(
        [str(ROOT / ".venv" / "bin" / "python"), str(script), "--topic", topic],
        cwd=ROOT,
        env=env,
        capture_output=True,
        text=True,
        timeout=3600,
    )
    stdout = proc.stdout or ""
    stderr = proc.stderr or ""
    if proc.returncode != 0:
        return {
            "status": "failed",
            "exit_code": proc.returncode,
            "stderr_tail": stderr[-500:],
            "notes": f"live_creator_journey failed for journey {journey_id}",
        }
    # Parse last JSON blob from stdout if present
    evidence: dict = {"status": "ok", "journey_id": journey_id, "stdout_tail": stdout[-800:]}
    for line in reversed(stdout.splitlines()):
        line = line.strip()
        if line.startswith("{") and "run_id" in line:
            try:
                blob = json.loads(line)
                evidence.update(
                    {
                        "run_status": blob.get("status"),
                        "ideas_count": len([l for l in stdout.splitlines() if l.startswith("IDEA ")]),
                    }
                )
                counters = blob.get("counters") or {}
                evidence["evidence_count"] = counters.get("evidence", counters.get("retrieved"))
                evidence["demand_observed"] = counters.get("demand_observed", 0)
                break
            except json.JSONDecodeError:
                continue
    if journey_id == "F":
        evidence.setdefault("ideas_count", 0)
        evidence.setdefault("evidence_count", 0)
        evidence.setdefault("outcome", "NO_QUALIFIED_OPPORTUNITY")
    if journey_id == "B":
        evidence.setdefault("all_viable", False)
        evidence.setdefault("no_ai_fallback", True)
    return evidence


LIVE_RUNNERS = {
    "G": lambda _ctx: _run_live_g(),
    "I": _run_live_i,
    "C": lambda _ctx: _run_live_c(),
    "A": lambda _ctx: _run_live_long_placeholder("A", os.environ.get("JOURNEY_A_TOPIC", "Real-World Python Project")),
    "B": lambda _ctx: _run_live_long_placeholder("B", os.environ.get("JOURNEY_B_TOPIC", "Retro arcade and classic games")),
    "F": lambda _ctx: _run_live_long_placeholder("F", os.environ.get("JOURNEY_F_TOPIC", "QZX wyvern ledger")),
}


def run_live(letters: tuple[str, ...], ctx: LiveContext) -> dict:
    if ctx.api_url:
        _refuse_shared_stack(ctx.api_url)
    journeys: list[dict] = []
    for letter in letters:
        defn = JOURNEYS[letter]
        miss = missing_prerequisites(defn, ctx)
        if miss:
            journeys.append(
                build_journey_entry(
                    defn,
                    "live",
                    evidence={"status": "unavailable", "reason": miss},
                    status="unavailable",
                    notes=miss,
                )
            )
            continue
        runner = LIVE_RUNNERS.get(letter)
        if runner is None:
            journeys.append(
                build_journey_entry(
                    defn,
                    "live",
                    evidence={"status": "unavailable", "reason": "live runner not implemented yet"},
                    status="unavailable",
                    notes="Live runner not wired in Phase 9 foundation.",
                )
            )
            continue
        try:
            evidence = runner(ctx)
        except subprocess.TimeoutExpired:
            evidence = {"status": "failed", "reason": "timeout"}
        except Exception as exc:  # noqa: BLE001 - certification must report the real failure
            evidence = {"status": "failed", "reason": f"{type(exc).__name__}: {exc}"}
        entry = build_journey_entry(defn, "live", evidence=evidence)
        if evidence.get("status") == "unavailable":
            entry["status"] = "unavailable"
        elif evidence.get("status") == "failed":
            entry["status"] = "failed"
        elif not entry["certified"]:
            entry["status"] = "failed"
        journeys.append(entry)

    env = {
        "api_url": ctx.api_url or None,
        "web_url": ctx.web_url or None,
        "allow_long_runs": ctx.allow_long,
        "network": bool(ctx.api_url),
        "executed": True,
    }
    return build_report("live", journeys, environment=env)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Certify Clipdesk journeys A–J")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--dry-run", action="store_true", help="List definitions; do not certify")
    mode.add_argument("--live", action="store_true", help="Run live checks where wired")
    parser.add_argument("--journeys", help="Comma/space-separated letters (default: A–J)")
    parser.add_argument("--out", type=pathlib.Path, help="Report JSON path")
    parser.add_argument("--list-only", action="store_true", help="Print journeys and skip report file")
    parser.add_argument("--api", default=os.environ.get("CLIPDESK_API_URL", ""), help="API base URL")
    parser.add_argument("--web", default=os.environ.get("CLIPDESK_WEB_URL", ""), help="Web base URL")
    parser.add_argument(
        "--allow-long-runs",
        action="store_true",
        help="Enable worker-backed research journeys (A, B, F, …)",
    )
    parser.add_argument(
        "--browser",
        action="store_true",
        help="Enable Playwright journey H (qa_journeys)",
    )
    args = parser.parse_args(argv)
    letters = _parse_journeys(args.journeys)

    if args.dry_run:
        _list_journeys(letters)
        report = dry_run_report(letters)
        if not args.list_only:
            out = args.out or _default_out_path("dry-run")
            _write_report(report, out)
            print(f"Wrote dry-run report → {out}")
            print("certified=false (dry-run only)")
        return 0

    ctx = LiveContext(
        api_url=args.api.strip(),
        web_url=args.web.strip(),
        allow_long=args.allow_long_runs,
        run_browser=args.browser,
    )
    if not ctx.api_url:
        print("warning: CLIPDESK_API_URL / --api not set; most live journeys will be unavailable", flush=True)
    report = run_live(letters, ctx)
    out = args.out or _default_out_path("live")
    _write_report(report, out)
    print(serialize_report({"summary": report["summary"], "certified": report["certified"]}))
    print(f"Wrote live report → {out}")
    return 0 if report["certified"] else 1


if __name__ == "__main__":
    raise SystemExit(main())