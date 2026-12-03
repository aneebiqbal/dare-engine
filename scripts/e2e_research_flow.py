"""End-to-end research flow against a running API process, with timings.

Run INSIDE the API container (it needs the app's settings and stored provider
keys; nothing secret is printed):

    docker cp scripts/e2e_research_flow.py clipdesk-api-1:/tmp/e2e.py
    docker exec -w /app -e PYTHONPATH=/app clipdesk-api-1 \
        python /tmp/e2e.py --owner <user uuid> --runs 5

The API process in that container executes the research queue; a paired
device executes the model calls. This script only does what the creator's
buttons do — add a channel, find trending topics, add one, research it,
research again — then reads the database to report what happened and how
long every stage and model call took. It also proves a cancel stops a run.

It creates a clearly named test channel owned by ``--owner``; delete it from
the Channels page when done (``--keep`` leaves it, which is the default so the
results can be inspected in the app).
"""
from __future__ import annotations

import argparse
import json
import statistics
import time

from app import channel_research, creators, db, intelligence, trending

TERMINAL = {"done", "partially_completed", "budget_exhausted", "failed",
            "cancelled", "interrupted"}


def log(msg: str) -> None:
    print(f"[{time.strftime('%H:%M:%S')}] {msg}", flush=True)


def owner(user_id: str) -> dict:
    rows = db.read("SELECT id::text, role FROM users WHERE id = %s", (user_id,))
    if not rows:
        raise SystemExit("owner not found")
    return {"id": rows[0][0], "role": rows[0][1]}


def patch_user(user: dict) -> None:
    # Route functions read the session user; this script acts as the owner.
    channel_research.current_user = lambda request: user
    creators.current_user = lambda request: user


def wait_run(run_id: str, limit: float, cancel_after: float | None = None,
             user: dict | None = None) -> dict:
    started = time.monotonic()
    last_stage = None
    cancelled_at = None
    while True:
        try:
            rows = db.read(
                "SELECT status, stage, detail, extract(epoch from now()-created_at) "
                "FROM research_runs WHERE id = %s", (run_id,))
            # Never leave an expired job at the head of the device queue (an
            # older API re-queues them forever); harmless when nothing expired.
            from app.worker_protocol import expire_overdue_jobs

            expire_overdue_jobs()
        except Exception as exc:  # noqa: BLE001 - a dropped DB connection is retried
            log(f"  (database read failed: {type(exc).__name__}; retrying)")
            time.sleep(5)
            continue
        if not rows:
            # The run (or its channel) was deleted while it ran, e.g. from the app.
            log(f"  run {run_id[:8]} no longer exists (deleted while running)")
            return {"status": "deleted", "wall": round(time.monotonic() - started, 1)}
        status, stage, detail, age = rows[0]
        if stage != last_stage:
            log(f"  run {run_id[:8]} · {status} · {stage} · {(detail or '')[:90]}")
            last_stage = stage
        if status in TERMINAL:
            return {"status": status, "wall": round(float(age), 1),
                    "cancel_to_stop": (round(time.monotonic() - cancelled_at, 1)
                                       if cancelled_at else None)}
        if cancel_after is not None and cancelled_at is None \
                and time.monotonic() - started >= cancel_after:
            log(f"  cancelling run {run_id[:8]} at {stage}")
            intelligence.cancel_topic_run(run_id, user)
            cancelled_at = time.monotonic()
        if time.monotonic() - started > limit:
            return {"status": f"still {status} after {limit:.0f}s", "wall": round(float(age), 1)}
        time.sleep(3)


def report(run_id: str) -> dict:
    run = db.read(
        "SELECT status, counters, result->'idea_ids', result->>'no_new_reason', "
        "extract(epoch from coalesce(finished_at, now()) - created_at), error "
        "FROM research_runs WHERE id = %s", (run_id,))[0]
    status, counters, idea_ids, no_new, wall, error = run
    counters = counters or {}
    calls = db.read(
        "SELECT payload->>'kind', state, result->>'model', "
        "(result->'usage'->>'completion_tokens')::int, "
        "(result->'usage'->>'latency_ms')::int, (result->'usage'->>'wall_ms')::int, "
        "(result->'usage'->>'first_token_ms')::int, "
        "(result->'usage'->>'tokens_per_second')::float, "
        "extract(epoch from updated_at - created_at), left(coalesce(error,''), 80) "
        "FROM jobs WHERE kind IN ('TEXT_INFERENCE', 'CREATIVE_INFERENCE') "
        "AND payload->>'run_id' = %s ORDER BY created_at", (run_id,))
    ideas = db.read(
        "SELECT left(title, 110), script IS NOT NULL AND jsonb_typeof(script) = 'object' "
        "AND script <> '{}'::jsonb, COALESCE(script->>'_state', script->>'state', ''), "
        "jsonb_array_length(CASE WHEN jsonb_typeof(sources)='array' THEN sources ELSE '[]' END), "
        "(SELECT sum(array_length(regexp_split_to_array(coalesce(b->>'narration',''), '\\s+'), 1)) "
        "  FROM jsonb_array_elements(CASE WHEN jsonb_typeof(script->'narrative')='array' "
        "  THEN script->'narrative' ELSE '[]' END) b) "
        "FROM video_ideas WHERE run_id = %s ORDER BY created_at", (run_id,))
    events = db.read(
        "SELECT round(extract(epoch from e.created_at - r.created_at)), e.event_type, "
        "coalesce(e.stage,''), left(e.message, 100) FROM research_execution_events e "
        "JOIN research_runs r ON r.id = e.run_id WHERE e.run_id = %s "
        "AND e.event_type IN ('search_plan_created','stage_changed','idea_generated',"
        "'idea_saved','pipeline_failed','pipeline_completed','model_running','model_idle') "
        "ORDER BY e.created_at", (run_id,))
    first_script_at = None
    for t, kind, stage, msg in events:
        if stage == "save" or (kind == "idea_saved"):
            break
    stage_seconds = counters.get("stage_seconds") or {}
    return {
        "status": status, "wall_seconds": round(float(wall or 0), 1),
        "active_seconds": counters.get("active_seconds"),
        "queued_seconds": counters.get("queued_seconds"),
        "budget_seconds": counters.get("budget_seconds"),
        "error": error, "no_new_reason": no_new,
        "stage_seconds": stage_seconds,
        "ideas": [{"title": t, "has_script": bool(s), "script_state": st,
                   "sources": n, "spoken_words": int(w or 0)} for t, s, st, n, w in ideas],
        "calls": [{"kind": k, "state": st, "model": m, "tokens": tok,
                   "model_ms": lat, "wall_ms": wall_ms, "first_token_ms": ftk,
                   "tok_s": tps, "job_seconds": round(float(js or 0), 1), "error": err}
                  for k, st, m, tok, lat, wall_ms, ftk, tps, js, err in calls],
        "timeline": [{"t": int(t or 0), "event": k, "stage": s, "message": m}
                     for t, k, s, m in events],
    }


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--owner", required=True)
    ap.add_argument("--runs", type=int, default=5)
    ap.add_argument("--name", default="E2E test · AI tools for creators")
    ap.add_argument("--niche", default="AI tools for content creators")
    ap.add_argument("--run-limit", type=float, default=900)
    ap.add_argument("--skip-cancel", action="store_true")
    ap.add_argument("--daily", action="store_true",
                    help="also run the daily intelligence pipeline and time it")
    ap.add_argument("--daily-only", action="store_true",
                    help="skip single-topic runs; only time the daily pipeline")
    ap.add_argument("--start-worker", action="store_true",
                    help="execute the research queue in this process (no API needed)")
    ap.add_argument("--interests", default="",
                    help="comma-separated interests to research when trending finds none")
    args = ap.parse_args()

    user = owner(args.owner)
    patch_user(user)
    if args.start_worker:
        from app import research_worker

        research_worker.start()
        log(f"research worker started for deployment {research_worker.deployment_id()}")
    out: dict = {"runs": []}

    # 1. A new channel, planned (no public channel needed), with a real niche.
    t = time.monotonic()
    channel = creators.add_channel(
        user["id"], "", display_name=args.name, category="Technology",
        niches=[args.niche],
        persona={"niche": args.niche,
                 "audience": "Solo YouTubers and short-form creators who want to save editing and research time",
                 "content_pillars": ["AI video editing", "AI thumbnails and titles"],
                 "format": "talking head with screen recordings",
                 "point_of_view": "Tests every tool on a real video before recommending it"},
        allow_draft=True,
    )
    channel_id = channel["id"]
    out["channel"] = {"id": channel_id, "seconds": round(time.monotonic() - t, 2)}
    log(f"channel {channel_id[:8]} created in {out['channel']['seconds']}s")

    # 2. What is trending in this niche right now.
    t = time.monotonic()
    trend = channel_research.trending_interests(channel_id, None)
    out["trending"] = {"seconds": round(time.monotonic() - t, 2), "status": trend["status"],
                       "source": trend.get("source"), "detail": trend.get("detail"),
                       "videos_scanned": trend.get("videos_scanned"),
                       "items": [{"label": i["label"], "why_now": i["why_now"],
                                  "score": i["score"]} for i in trend["items"]]}
    log(f"trending: {trend['status']} ({trend.get('source')}) in {out['trending']['seconds']}s; "
        f"{trend.get('detail') or ''} — "
        f"{len(trend['items'])} topic(s) from {trend.get('videos_scanned')} videos")
    for item in trend["items"]:
        log(f"  · {item['label']} — {item['why_now'][:140]}")

    fallback = [x.strip() for x in args.interests.split(",") if x.strip()] or ["AI video editing"]
    picks = [i["label"] for i in trend["items"][:2]] or fallback
    channel_research.add_interests(channel_id, None, {"items": [
        {"label": label, "source": "trending"} for label in picks]})
    interests = {i["label"]: i for i in channel_research._list(channel_id)}
    log(f"interests: {', '.join(picks)}")

    # 3. Research, then research again: alternate the two topics.
    for n in range(0 if args.daily_only else args.runs):
        label = picks[n % len(picks)]
        interest = interests[label]
        more = n >= len(picks)
        t = time.monotonic()
        started = channel_research.start_research(
            channel_id, None, {"interest_id": interest["id"], "mode": "daily",
                               "more": more})
        run = started["runs"][0]
        if not run.get("run_id"):
            log(f"run {n + 1}: not started — {run.get('reason')}")
            continue
        log(f"run {n + 1}/{args.runs}: {label} ({'research again' if more else 'first'}) "
            f"run {run['run_id'][:8]}")
        end = wait_run(run["run_id"], args.run_limit)
        rep = report(run["run_id"])
        rep.update({"n": n + 1, "topic": label, "again": more,
                    "click_to_end": round(time.monotonic() - t, 1)})
        out["runs"].append(rep)
        scripts = [i for i in rep["ideas"] if i["has_script"] and i["script_state"] not in ("generating", "failed")]
        log(f"run {n + 1} → {rep['status']} in {rep['wall_seconds']}s "
            f"(active {rep['active_seconds']}s): {len(rep['ideas'])} idea(s), "
            f"{len(scripts)} script(s)")
        for c in rep["calls"]:
            log(f"    call {c['kind']:<26} {c['state']:<7} {c['model'] or '':<20} "
                f"tok={c['tokens']} model={c['model_ms']}ms wall={c['wall_ms']}ms "
                f"first={c['first_token_ms']}ms job={c['job_seconds']}s {c['error']}")
        for i in rep["ideas"]:
            log(f"    idea: {i['title']} · script={i['has_script']} {i['script_state']} "
                f"· {i['spoken_words']} words · {i['sources']} sources")

    # 3b. Daily intelligence: the whole channel, bounded (target 900 s).
    if args.daily or args.daily_only:
        t = time.monotonic()
        started = channel_research.daily_run_now(channel_id, None)
        rep = started["report"]
        log(f"daily pipeline: report {rep['id'][:8]} ({rep['state']})")
        last = None
        while True:
            try:
                cur = channel_research.daily_report(channel_id, rep["id"], None)["report"]
            except Exception as exc:  # noqa: BLE001
                log(f"  (report read failed: {type(exc).__name__}; retrying)")
                time.sleep(5)
                continue
            line = f"{cur['state']} · {cur.get('stage')} · {(cur.get('detail') or '')[:90]}"
            if line != last:
                log(f"  daily · {line}")
                last = line
            if cur["state"] in ("done", "partial", "failed", "cancelled"):
                break
            if time.monotonic() - t > 1500:
                log("  daily pipeline still running after 1500 s")
                break
            time.sleep(5)
        out["daily"] = {"seconds": round(time.monotonic() - t, 1), "state": cur["state"],
                        "report": cur.get("report"), "runs": cur.get("progress", {}).get("runs")}
        sel = (cur.get("report") or {}).get("selected") or (cur.get("report") or {}).get("ideas") or []
        log(f"daily → {cur['state']} in {out['daily']['seconds']}s; selected {len(sel)} idea(s)")
        for item in sel[:5]:
            log(f"    selected: {str(item.get('title') if isinstance(item, dict) else item)[:120]}")

    # 4. Cancel must stop a run within seconds.
    if not args.skip_cancel:
        interest = interests[picks[0]]
        started = channel_research.start_research(
            channel_id, None, {"interest_id": interest["id"], "mode": "daily", "more": True})
        run = started["runs"][0]
        if run.get("run_id"):
            log(f"cancel test: run {run['run_id'][:8]}")
            end = wait_run(run["run_id"], 300, cancel_after=45, user=user)
            out["cancel_test"] = end
            log(f"cancel test → {end}")

    walls = [r["wall_seconds"] for r in out["runs"]]
    if walls:
        out["summary"] = {
            "runs": len(walls), "median_wall": statistics.median(walls),
            "max_wall": max(walls),
            "scripts": sum(1 for r in out["runs"] for i in r["ideas"] if i["has_script"]),
            "ideas": sum(len(r["ideas"]) for r in out["runs"]),
        }
    print("E2E_JSON " + json.dumps(out, default=str), flush=True)


if __name__ == "__main__":
    main()
