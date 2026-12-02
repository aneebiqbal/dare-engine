#!/usr/bin/env python3
"""Product-reset Phase 2 browser certification journey (resumable).

    .venv/bin/python scripts/journey_phase2.py [--from-step N] [--to-step M]
        [--base http://localhost:3100] [--out docs/screens/product-reset/phase2]

Drives the real UI (dev sign-in button, no credentials typed) through:
 1 dashboard            2 channel wizard         3 interests + start research
 4 watch run on the dashboard (no reload)        5 channel runs list
 6 idea detail + export ideas                    7 Research more + watch
 8 approval             9 production PDF        10 dashboard recent work
11 /research feed

State (channel id, run ids, idea ids, timeline) persists in
<out>/journey-state.json so a later invocation can resume with --from-step.
Results merge into <out>/journey-report.json (a re-run step replaces its
earlier record). Read-only GETs made with the browser session are labelled
"api" in the report; everything else is what the screen showed.

NOTE: step 2 creates a channel and step 3 / step 7 each start one research
run. Never run those steps while another research run is active.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import pathlib
import re
import sys
import time
import traceback

from playwright.sync_api import sync_playwright

ROOT = pathlib.Path(__file__).resolve().parents[1]
CHANNEL_NAME = "Money Explained"
FREE_INTEREST = "Who controls the worldwide money?"
IDEAS_DIR = ROOT / "docs/product-reset/phase2-ideas"
NICHE_WORDS = ["central bank", "money", "bank", "monetary", "econom", "macro", "currency", "inflation", "interest rate", "financial system"]
ACTIVE_RUN = {"queued", "running", "waiting", "waiting_for_worker", "pending"}
FIELD_KEYS = {
    "hook": ["hook", "hooks", "opening_hook"],
    "audience_problem": ["audience", "problem", "audience_problem", "target_audience", "viewer_problem"],
    "original_angle": ["original_angle", "angle", "unique_angle"],
    "narrative_structure": ["narrative_structure", "structure", "narrative", "beats", "sections"],
    "visual_instructions": ["visual_instructions", "visuals", "visual_direction", "visual_plan"],
    "shot_list": ["shot_list", "shots"],
    "b_roll": ["b_roll", "broll", "b_roll_ideas"],
    "thumbnail_direction": ["thumbnail_direction", "thumbnail", "thumbnail_concepts", "thumbnails"],
    "alternative_titles": ["alternative_titles", "alt_titles", "title_options", "titles"],
    "shorts": ["shorts", "shorts_ideas", "short_ideas", "shorts_plan"],
    "recording_prep": ["recording_prep", "recording_preparation", "preparation", "prep", "recording_checklist"],
    "sources": ["sources", "evidence", "evidence_refs", "source_ids", "references"],
}


def now_iso() -> str:
    return dt.datetime.now().astimezone().isoformat(timespec="seconds")


def norm_title(t: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", (t or "").lower()).strip()


def find_keys(obj, names: list[str], depth: int = 0):
    """First non-empty value stored under any of `names` anywhere in obj."""
    if depth > 6:
        return None
    if isinstance(obj, dict):
        for k in names:
            v = obj.get(k)
            if v not in (None, "", [], {}):
                return v
        for v in obj.values():
            r = find_keys(v, names, depth + 1)
            if r not in (None, "", [], {}):
                return r
    elif isinstance(obj, list):
        for v in obj[:40]:
            r = find_keys(v, names, depth + 1)
            if r not in (None, "", [], {}):
                return r
    return None


def script_text(idea: dict) -> str:
    """Best-effort spoken script text from an idea detail payload."""
    sc = idea.get("script")
    if isinstance(sc, str):
        return sc
    if not isinstance(sc, dict):
        return ""
    for k in ("spoken_script", "full_script", "text", "spoken", "script", "body"):
        if isinstance(sc.get(k), str) and sc[k].strip():
            return sc[k]
    parts: list[str] = []
    nar = sc.get("narrative") or sc.get("sections") or sc.get("beats")
    if isinstance(nar, list):
        for sec in nar:
            if isinstance(sec, str):
                parts.append(sec)
            elif isinstance(sec, dict):
                head = sec.get("title") or sec.get("heading") or sec.get("label") or sec.get("section") or sec.get("beat")
                body = sec.get("spoken") or sec.get("script") or sec.get("text") or sec.get("narration") or sec.get("voiceover") or sec.get("content") or sec.get("lines")
                if isinstance(body, list):
                    body = "\n".join(str(x) for x in body)
                if head:
                    parts.append(f"## {head}")
                if body:
                    parts.append(str(body))
    return "\n\n".join(parts)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--base", default="http://localhost:3100")
    ap.add_argument("--out", default="docs/screens/product-reset/phase2")
    ap.add_argument("--from-step", type=int, default=1)
    ap.add_argument("--to-step", type=int, default=11)
    ap.add_argument("--width", type=int, default=1440)
    ap.add_argument("--run-stop-min", type=float, default=35.0, help="hard stop for the step 4 watch")
    ap.add_argument("--more-stop-min", type=float, default=30.0, help="hard stop for the step 7 watch")
    ap.add_argument("--approve-idea", default=None, help="idea id to try first in step 8")
    args = ap.parse_args()
    out = pathlib.Path(args.out)
    if not out.is_absolute():
        out = ROOT / out
    out.mkdir(parents=True, exist_ok=True)
    IDEAS_DIR.mkdir(parents=True, exist_ok=True)
    report_path = out / "journey-report.json"
    state_path = out / "journey-state.json"
    state: dict = json.loads(state_path.read_text()) if state_path.exists() else {}
    state.setdefault("channel_id", None)
    state.setdefault("runs", {})        # label -> {run_id, ...}
    state.setdefault("ideas", {})       # label -> [idea ids]
    state.setdefault("timeline", [])
    report: dict = json.loads(report_path.read_text()) if report_path.exists() else {}
    report.setdefault("steps", {})
    report.setdefault("console_errors", [])
    report.setdefault("bad_network", [])
    report.setdefault("invocations", [])
    report["invocations"].append({"at": now_iso(), "from": args.from_step, "to": args.to_step})

    current = {"step": "0"}
    seq = {"n": int(state.get("shot_seq", 0))}
    net: dict = {"activity": None, "dashboard": None, "started": None, "navs": 0}

    def save():
        state_path.write_text(json.dumps(state, indent=2, default=str) + "\n")
        report["channel_id"] = state.get("channel_id")
        report["runs"] = state.get("runs")
        report["ideas"] = state.get("ideas")
        report["timeline"] = state.get("timeline")
        report_path.write_text(json.dumps(report, indent=2, default=str) + "\n")

    def mark(event: str, **extra):
        rec = {"at": now_iso(), "step": current["step"], "event": event, **extra}
        state["timeline"].append(rec)
        print(f"  [{rec['at'][11:19]}] {event} {json.dumps(extra, default=str)[:260] if extra else ''}", flush=True)
        save()

    with sync_playwright() as p:
        browser = p.chromium.launch()
        ctx = browser.new_context(viewport={"width": args.width, "height": 900}, accept_downloads=True)
        page = ctx.new_page()

        def rel(u: str) -> str:
            return re.sub(r"^https?://[^/]+", "", u)

        def on_console(m):
            if m.type == "error":
                report["console_errors"].append({"at": now_iso(), "step": current["step"], "text": m.text[:300], "url": rel(page.url)})

        def on_response(r):
            req = r.request
            if req.resource_type not in ("xhr", "fetch"):
                return
            path = rel(r.url)
            if "_rsc=" in path or path.startswith("/_next"):
                return
            if r.status >= 400:
                entry = {"at": now_iso(), "step": current["step"], "method": req.method, "path": path[:160], "status": r.status}
                try:
                    entry["body"] = r.text()[:300]
                except Exception:
                    pass
                report["bad_network"].append(entry)
                return
            try:
                if req.method == "POST" and re.search(r"/me/channels/?$", path):
                    state["channel_id"] = r.json().get("id")
                elif req.method == "POST" and re.search(r"/me/channels/[^/]+/research$", path):
                    net["started"] = {"at": now_iso(), "body": r.json(), "request": req.post_data_json}
                elif req.method == "GET" and "/api/dashboard/activity" in path:
                    net["activity"] = r.json()
                elif req.method == "GET" and re.search(r"/api/dashboard/?(\?.*)?$", path):
                    net["dashboard"] = r.json()
            except Exception:
                pass

        page.on("console", on_console)
        page.on("pageerror", lambda e: report["console_errors"].append({"at": now_iso(), "step": current["step"], "text": "pageerror: " + str(e)[:300]}))
        page.on("response", on_response)
        page.on("requestfailed", lambda r: r.resource_type in ("xhr", "fetch") and "_rsc=" not in r.url and report["bad_network"].append(
            {"at": now_iso(), "step": current["step"], "method": r.method, "path": rel(r.url)[:160], "status": "FAILED " + str(r.failure)}))
        page.on("framenavigated", lambda f: f == page.main_frame and net.__setitem__("navs", net["navs"] + 1))

        def shot(name: str, full: bool = True) -> str:
            seq["n"] += 1
            state["shot_seq"] = seq["n"]
            fn = f"{int(current['step']):02d}-{seq['n']:03d}-{name}.png"
            try:
                page.screenshot(path=str(out / fn), full_page=full)
            except Exception as exc:
                print("  screenshot failed", fn, exc, flush=True)
            return fn

        def skip_tour():
            try:
                page.get_by_text("Skip tour", exact=True).first.click(timeout=1200)
            except Exception:
                pass

        def goto(route: str, settle: int = 3500):
            page.goto(args.base + route, wait_until="domcontentloaded", timeout=45000)
            skip_tour()
            page.wait_for_timeout(settle)

        def text() -> str:
            return re.sub(r"[\w.+-]+@[\w.-]+\.\w+", "<email>", page.inner_text("body"))

        def btn(name, exact=True):
            return page.get_by_role("button", name=name, exact=exact).first

        def api_get(path: str):
            """Read-only GET with the browser session (API-assisted evidence)."""
            r = page.request.get(args.base + "/api" + path, timeout=60000)
            if r.status >= 400:
                return {"__status": r.status, "__body": r.text()[:300]}
            try:
                return r.json()
            except Exception:
                return {"__status": r.status, "__body": r.text()[:300]}

        def section(title: str) -> str | None:
            return page.evaluate(
                """(t) => { const h = [...document.querySelectorAll('h2,h3')].find(x => x.innerText.trim().toLowerCase().startsWith(t.toLowerCase()));
                            const s = h && (h.closest('section') || h.parentElement.parentElement); return s ? s.innerText : null; }""", title)

        def section_ideas(title: str = "Latest ideas") -> list[dict]:
            return page.evaluate(
                """(t) => { const h = [...document.querySelectorAll('h2,h3')].find(x => x.innerText.trim().toLowerCase().startsWith(t.toLowerCase()));
                            const s = h && (h.closest('section') || h.parentElement.parentElement); if (!s) return [];
                            return [...s.querySelectorAll('a[href^="/research/ideas/"]')].map(a => ({ id: a.getAttribute('href').split('/').pop(),
                              text: a.innerText.replace(/\\n+/g, ' | '), is_new: /^new\\b/i.test(a.innerText.trim()) })); }""", title)

        def check(rec, cond, label):
            rec["notes"].append(("ok " if cond else "MISSING ") + label)
            if not cond:
                rec["status"] = "FAIL"
            return cond

        def run(step_no: int, title: str, fn):
            if not (args.from_step <= step_no <= args.to_step):
                return
            current["step"] = str(step_no)
            rec = {"step": step_no, "title": title, "status": "PASS", "notes": [], "started_at": now_iso()}
            try:
                fn(rec)
            except Exception as exc:
                rec["status"] = "FAIL"
                rec["notes"].append(f"{type(exc).__name__}: {str(exc)[:500]}")
                rec["trace"] = traceback.format_exc()[-900:]
                try:
                    rec["fail_screenshot"] = shot("zz-fail")
                    rec["page_text"] = text()[:1500]
                    rec["url"] = rel(page.url)
                except Exception:
                    pass
            rec["finished_at"] = now_iso()
            report["steps"][str(step_no)] = rec
            save()
            print(f"[{rec['status']}] {step_no} {title}: {' | '.join(rec['notes'])[:1500]}", flush=True)

        # ------------------------------------------------------------ sign in
        page.goto(f"{args.base}/signin", wait_until="networkidle", timeout=45000)
        page.click('[data-testid="signin-admin"]', timeout=15000)
        for _ in range(60):
            if any(c["name"] == "clipdesk_session" for c in ctx.cookies()):
                break
            page.wait_for_timeout(500)
        else:
            print("sign-in failed", file=sys.stderr)
            return 2
        page.wait_for_timeout(1500)

        def install_toast_watch():
            page.evaluate("""() => { if (window.__p2) return; window.__p2 = { since: Date.now(), toasts: [] };
                const seen = new WeakSet();
                const scan = () => document.querySelectorAll('.pointer-events-none.fixed [role="status"]').forEach(n => {
                    if (seen.has(n)) return; seen.add(n); window.__p2.toasts.push({ at: new Date().toISOString(), text: n.innerText.slice(0, 200) }); });
                new MutationObserver(scan).observe(document.body, { childList: true, subtree: true }); scan(); }""")

        def marker_alive() -> bool:
            try:
                return bool(page.evaluate("() => !!window.__p2"))
            except Exception:
                return False

        # -------------------------------------------------------- 1 dashboard
        def s1(rec):
            goto("/", 6000)
            t = text()
            rec["dashboard_text"] = t[:2500]
            first_run = "welcome to clipdesk" in t.lower()
            rec["first_run_welcome_state"] = first_run
            for label in ["create channel", "local ai"] + ([] if first_run else ["live execution", "latest ideas", "recent work"]):
                check(rec, label in t.lower(), label)
            if first_run:
                rec["notes"].append("NOTE first-run Welcome state (no channels yet): Live execution / Latest ideas / Recent work are not rendered")
            check(rec, "failed to load" not in t.lower(), "dashboard loaded without error banner")
            rt = api_get("/dashboard/runtime")
            devices = [{"name": d.get("name"), "status": d.get("status")} for d in rt.get("devices", [])]
            models = [{"name": m.get("name"), "state": m.get("state"), "runtime": m.get("runtime"), "loaded": m.get("loaded")} for m in rt.get("models", [])]
            rec["api_runtime"] = {"mode": rt.get("mode"), "devices": devices, "models": models}
            local = section("Local AI") or ""
            rec["local_ai_panel_text"] = local[:1500]
            check(rec, any(d["status"] == "online" and d["name"] and d["name"] in local for d in devices) and "Online" in local, f"paired device online in panel {devices}")
            shown = [m["name"] for m in models if m["name"] and m["name"] in local]
            check(rec, len(shown) >= 1, f"real models listed in panel: {shown}")
            rec["screenshot"] = shot("dashboard")

        run(1, "dashboard + local AI panel", s1)

        # ----------------------------------------------------------- 2 wizard
        def wait_personalised(rec, key: str, limit_s: int, before_name: str, after_name: str):
            """Wait (no reload) for the SourceLine to say 'Personalised by local AI'."""
            line = page.locator('p[role="status"]').first
            first = line.inner_text() if line.count() else "(no source line)"
            t0 = time.time()
            info = {"initial_label": first, "initial_at": now_iso(), "before_screenshot": shot(before_name), "arrived": False, "samples": []}
            last = first
            navs0 = net["navs"]
            while time.time() - t0 < limit_s:
                cur = line.inner_text() if line.count() else "(no source line)"
                if cur != last:
                    info["samples"].append({"t": round(time.time() - t0, 1), "label": cur})
                    last = cur
                if "personalised by local ai" in cur.lower():
                    info["arrived"] = True
                    break
                page.wait_for_timeout(2000)
            info["waited_s"] = round(time.time() - t0, 1)
            info["final_label"] = last
            info["reloaded_while_waiting"] = net["navs"] != navs0
            page.wait_for_timeout(800)
            info["after_screenshot"] = shot(after_name)
            rec[key] = info
            rec["notes"].append(f"{key}: initial={first!r} final={last!r} arrived={info['arrived']} after {info['waited_s']}s")
            return info

        def s2(rec):
            if state.get("channel_id"):
                raise RuntimeError(f"state already has channel {state['channel_id']}; refusing to create a second one (delete journey-state.json to force)")
            if "/channels/new" not in page.url:
                goto("/", 4000)
            page.evaluate("() => { try { for (const k of Object.keys(sessionStorage)) sessionStorage.removeItem(k) } catch (e) {} }")
            link = page.get_by_role("link", name=re.compile("create channel", re.I)).first
            if link.count() == 0:
                link = page.get_by_role("button", name=re.compile("create channel", re.I)).first
            link.click()
            page.wait_for_url("**/channels/new**", timeout=15000)
            skip_tour()
            page.get_by_text("Create a new channel plan", exact=True).click()
            shot("wizard-start")
            btn("Continue").click()
            page.get_by_text("What is the channel broadly about?").wait_for(timeout=15000)
            page.wait_for_timeout(800)
            shot("wizard-category")
            cat = page.locator("main button", has=page.get_by_text("Finance", exact=True)).first
            rec["category_card"] = cat.inner_text().replace("\n", " | ")[:200]
            cat.click()
            page.get_by_text("Which niches fit you?").wait_for(timeout=15000)
            cards = page.locator("main button:has(span.text-sm.font-medium)")
            cards.first.wait_for(timeout=30000)
            page.wait_for_timeout(500)
            rec["niches_curated"] = [cards.nth(i).inner_text().replace("\n", " | ")[:160] for i in range(min(cards.count(), 30))]
            info = wait_personalised(rec, "niches_ai", 190, "niches-before", "niches-after")
            check(rec, "curated starting points" in info["initial_label"].lower() or info["arrived"], f"niche source label shown ({info['initial_label']!r})")
            check(rec, info["arrived"], "niches: 'Personalised by local AI' label arrived without reload")
            n = cards.count()
            labels = [cards.nth(i).inner_text() for i in range(n)]
            rec["niches_final"] = [x.replace("\n", " | ")[:200] for x in labels[:40]]
            scored = []
            for i, lab in enumerate(labels):
                head = lab.split("\n")[0].lower()
                hit = lambda w, txt: re.search(r"\b" + re.escape(w), txt) is not None  # word-start match: "currency" must not match "cryptocurrency"
                score = sum(3 - min(j, 2) for j, w in enumerate(NICHE_WORDS) if hit(w, head)) * 2 + sum(1 for w in NICHE_WORDS if hit(w, lab.lower()))
                if "personalised" in lab.lower():
                    score += 1
                scored.append((score, -i, i))
            scored.sort(reverse=True)
            picks = [i for sc, _, i in scored[:2] if sc > 0]
            if len(picks) < 2:
                raise RuntimeError(f"fewer than two relevant niches offered: {labels[:20]}")
            rec["niches_selected"] = []
            for i in picks:
                rec["niches_selected"].append(labels[i].replace("\n", " | ")[:200])
                cards.nth(i).click()
                page.wait_for_timeout(250)
            shot("niches-selected")
            page.get_by_role("button", name=re.compile(r"^Continue with 2")).click()
            page.get_by_text("A few quick questions").wait_for(timeout=15000)
            asked = []
            for i in range(10):
                page.wait_for_timeout(900)
                if page.get_by_text("Pick a direction").count():
                    break
                grp = page.locator('main [role="group"]:not([aria-label="Steps"])').first
                try:
                    grp.wait_for(timeout=10000)
                except Exception:
                    break
                prompt = grp.get_attribute("aria-label") or "?"
                if i == 0:
                    shot("question")
                opts = grp.locator("button")
                names = [opts.nth(k).inner_text().split("\n")[0] for k in range(opts.count())]
                pick = 0
                for k, nm in enumerate(names):
                    if re.search(r"explain|beginner|curious|general|faceless|voice|document|essay|weekly|long", nm, re.I):
                        pick = k
                        break
                opts.nth(pick).click()
                asked.append(f"{prompt} -> {names[pick]}  (options: {names})")
                page.wait_for_timeout(300)
                if btn("Next").count() and btn("Next").is_visible():
                    btn("Next").click()
            rec["questions"] = asked
            rec["notes"].append(f"{len(asked)} questions answered with chips")
            page.get_by_text("Pick a direction").wait_for(timeout=20000)
            sc = page.locator("main button:has(span.text-base.font-semibold)")
            sc.first.wait_for(timeout=60000)
            page.wait_for_timeout(1000)
            rec["scenarios_initial"] = [sc.nth(i).inner_text().replace("\n", " | ")[:220] for i in range(sc.count())]
            info = wait_personalised(rec, "scenarios_ai", 250, "scenarios-before", "scenarios-after")
            check(rec, info["arrived"], "scenarios: 'Personalised by local AI' label arrived without reload")
            n = sc.count()
            cards_txt = [sc.nth(i).inner_text() for i in range(n)]
            rec["scenarios_final"] = [x.replace("\n", " | ")[:400] for x in cards_txt]
            check(rec, n >= 1, f"{n} scenarios offered")
            pick = next((i for i, x in enumerate(cards_txt) if "Personalised" in x.split("\n")[1:2] or "\nPersonalised" in x), 0)
            rec["scenario_selected"] = cards_txt[pick].replace("\n", " | ")[:400]
            sc.nth(pick).click()
            shot("scenario-selected")
            btn("Use this direction").click()
            page.get_by_text("Review the persona").wait_for(timeout=20000)
            save_btn = btn("Save channel")
            for _ in range(120):
                if save_btn.is_enabled():
                    break
                page.wait_for_timeout(500)
            # Give a persona AI job a chance to tag fields before the screenshot.
            t0 = time.time()
            while time.time() - t0 < 150 and "ai suggested" not in text().lower():
                page.wait_for_timeout(3000)
            rec["persona_ai_wait_s"] = round(time.time() - t0, 1)
            t = text()
            tags = {k: t.lower().count(k.lower()) for k in ["You selected", "You wrote", "AI suggested", "Observed"]}  # badges render uppercase
            rec["provenance_tags"] = tags
            rec["persona_source_line"] = page.locator('p[role="status"]').first.inner_text() if page.locator('p[role="status"]').count() else None
            check(rec, tags["You selected"] + tags["You wrote"] + tags["AI suggested"] > 0, f"provenance tags {tags}")
            rec["notes"].append(("ok " if tags["AI suggested"] else "NOTE no ") + f"AI-suggested persona fields ({tags['AI suggested']})")
            page.get_by_placeholder("Name your channel plan").fill(CHANNEL_NAME)
            rec["persona_text"] = page.locator("main").inner_text()[:3500]
            shot("persona-review")
            save_btn.click()
            page.get_by_text("What should we research for this channel?").wait_for(timeout=30000)
            check(rec, bool(state["channel_id"]), f"channel saved id={state['channel_id']}")
            mark("channel_saved", channel_id=state["channel_id"])

        run(2, "create channel wizard", s2)

        # ------------------------------------------------ 3 interests + start
        def s3(rec):
            if state["runs"].get("run1"):
                raise RuntimeError("run1 already started; refusing to start it again")
            page.get_by_text("What should we research for this channel?").wait_for(timeout=8000)
            sug = page.locator('[role="group"][aria-label="Suggested interests"] button')
            try:
                sug.first.wait_for(timeout=20000)
            except Exception:
                pass
            rec["suggested_interests"] = sug.all_inner_texts()[:20]
            pressed = [x for x in page.locator('[role="group"][aria-label="Suggested interests"] button[aria-pressed="true"]').all_inner_texts()]
            rec["suggested_preselected"] = pressed
            box = page.get_by_label("Add a topic or a question")
            box.fill(FREE_INTEREST)
            box.press("Enter")
            page.wait_for_timeout(600)
            check(rec, FREE_INTEREST in text(), "free-text interest chip added")
            check(rec, not pressed, f"no suggested interest preselected ({pressed})")
            shot("interests")
            net["started"] = None
            btn("Start research").click()
            mark("start_research_clicked")
            page.wait_for_url(re.compile(re.escape(args.base) + r"/?(\?.*)?$"), timeout=60000)
            skip_tour()
            started = net["started"] or {}
            runs = (started.get("body") or {}).get("runs", [])
            rec["start_response"] = started.get("body")
            check(rec, len(runs) == 1, f"exactly one run started: {[r.get('run_id') for r in runs]} waiting_for_worker={(started.get('body') or {}).get('waiting_for_worker')}")
            if runs:
                state["runs"]["run1"] = {"run_id": runs[0].get("run_id"), "job_id": runs[0].get("job_id"), "interest_id": runs[0].get("interest_id"), "started_at": started.get("at")}
                mark("run_started", label="run1", run_id=runs[0].get("run_id"))
            check(rec, rel(page.url).split("?")[0] in ("", "/"), f"redirected to dashboard ({rel(page.url)})")
            install_toast_watch()
            page.wait_for_timeout(5000)
            live = section("Live execution")
            rec["live_execution_text"] = live
            check(rec, bool(live) and CHANNEL_NAME in (live or ""), "run visible under Live execution")
            shot("dashboard-after-start")

        run(3, "interests + start research", s3)

        # ----------------------------------------------- watch (steps 4 and 7)
        def run_row(run_id: str):
            res = api_get(f"/me/channels/{state['channel_id']}/research")
            for r in res.get("runs", []) if isinstance(res, dict) else []:
                if r.get("id") == run_id or r.get("run_id") == run_id:
                    return r
            return None

        def watch(rec, label: str, stop_min: float, prior_ids: set[str]):
            run_id = state["runs"][label]["run_id"]
            on_dash = rel(page.url).split("?")[0] in ("", "/")
            if not on_dash or not marker_alive():
                rec["notes"].append("NOTE watch began with a fresh dashboard load (resumed invocation or navigation)")
                if not on_dash:
                    goto("/", 5000)
                install_toast_watch()
            navs0 = net["navs"]
            t_start = time.time()
            started_at = state["runs"][label].get("started_at")
            samples: list[dict] = []
            events: list[dict] = []
            prev = report["steps"].get(current["step"]) or {}
            if prev.get("run_id", run_id) == run_id and (prev.get("samples") or prev.get("events")):
                # an earlier invocation watched part of this run: keep what it recorded
                rec["earlier_segments"] = (prev.get("earlier_segments") or []) + [{"samples": prev.get("samples"), "events": prev.get("events"), "notes": prev.get("notes")}]
            seen = {"stage": None, "running_model": False, "first_idea": False, "counters": False, "finished_toast": False, "live_seen": False}
            idea_status: dict[str, str] = {}
            order_checks: list[dict] = []
            quiet = 0
            last_sample = 0.0
            last_live = None
            outcome = "hard_stop"
            toasts_seen = 0

            def event(name: str, shot_name: str | None = None, **extra):
                e = {"at": now_iso(), "t_s": round(time.time() - t_start), "event": name, **extra}
                if shot_name:
                    e["screenshot"] = shot(f"{label}-{shot_name}")
                events.append(e)
                mark(f"{label}:{name}", **{k: v for k, v in e.items() if k not in ("at", "event")})

            while True:
                elapsed = time.time() - t_start
                if elapsed > stop_min * 60:
                    break
                if not marker_alive():
                    event("PAGE_RELOAD_DETECTED", "reload")
                    install_toast_watch()
                live = section("Live execution") or ""
                local = section("Local AI") or ""
                ideas = section_ideas("Latest ideas")
                models = re.findall(r"^([\w./:-]+)\n(RUNNING|LOADING|IDLE|AVAILABLE|INSTALLED|OFFLINE|FAILED|UNKNOWN|NOT_INSTALLED)\b", local, re.M)
                model_states = {m: s for m, s in models}
                act = None
                for a in ((net.get("activity") or {}).get("active") or []):
                    if a.get("id") == run_id or a.get("channel_id") == state["channel_id"]:
                        act = a
                        break
                live_row = page.evaluate(
                    """(name) => { const h = [...document.querySelectorAll('h2,h3')].find(x => x.innerText.trim().toLowerCase().startsWith('live execution'));
                                   const s = h && (h.closest('section') || h.parentElement.parentElement); if (!s) return '';
                                   return [...s.querySelectorAll('li')].filter(li => li.innerText.includes(name)).map(li => li.innerText).join(' || '); }""", CHANNEL_NAME)
                live_row = re.sub(r"\s*\n+\s*", " | ", live_row.strip()).replace("| · |", "·")[:700]
                if CHANNEL_NAME in live:
                    seen["live_seen"] = True
                # ---- events
                if not seen["running_model"] and "RUNNING" in model_states.values():
                    seen["running_model"] = True
                    event("first_running_model", "model-running", models=model_states)
                stage = (act or {}).get("stage") or None
                if stage is None and live_row:
                    m = re.search(r"\|\s*([A-Z][a-z][^|·]{2,40})", live_row)
                    stage = m.group(1).strip() if m else None
                if stage and stage != seen["stage"]:
                    seen["stage"] = stage
                    event("stage_change", f"stage-{re.sub(r'[^a-z0-9]+', '-', stage.lower())[:30]}", stage=stage, live_row=live_row)
                if not seen["counters"] and re.search(r"\b[1-9]\d* (evidence|records?|results?|candidates?|items?|queried|requests)\b", live_row, re.I):
                    seen["counters"] = True
                    event("first_evidence_counters", "counters", live_row=live_row)
                new_run_ideas = [i for i in ideas if i["id"] not in prior_ids]
                if new_run_ideas and not seen["first_idea"]:
                    seen["first_idea"] = True
                    event("first_idea_visible", "first-idea", idea=new_run_ideas[0], position=ideas.index(new_run_ideas[0]))
                for pos, i in enumerate(ideas):
                    if i["id"] in prior_ids:
                        continue
                    low = i["text"].lower()  # badges render uppercase
                    st = next((s for s in ["Ready to review", "Needs fact-check", "Generating script", "Researching", "Approved", "Rejected"] if s.lower() in low), "?")
                    if "script failed" in low:
                        st += " (Script failed)"
                    if idea_status.get(i["id"]) != st:
                        first_time = i["id"] not in idea_status
                        idea_status[i["id"]] = st
                        if first_time:
                            order_checks.append({"at": now_iso(), "id": i["id"], "position_when_first_seen": pos, "is_new": i["is_new"],
                                                 "above_all_prior": all(ideas.index(x) > pos for x in ideas if x["id"] in prior_ids),
                                                 "order": [x["id"] for x in ideas]})
                        event("idea_new" if first_time else "idea_status", f"idea-{i['id'][:8]}-{re.sub(r'[^a-z]+', '-', st.lower())[:24]}",
                              id=i["id"], status=st, position=pos, is_new=i["is_new"], row=i["text"][:260])
                toasts = page.evaluate("() => (window.__p2 ? window.__p2.toasts : [])")
                for tst in toasts[toasts_seen:]:
                    fin = bool(re.search(r"finished|no new|failed|cancelled|ideas? (are )?ready|complete", tst["text"], re.I))
                    event("toast", f"toast-{len(events)}" if fin or tst["text"].startswith("New idea") else None, text=tst["text"], toast_at=tst["at"])
                    if fin:
                        seen["finished_toast"] = True
                toasts_seen = len(toasts)
                if live_row != last_live and last_live is not None and not live_row and seen["live_seen"]:
                    event("live_row_gone", "live-gone")
                last_live = live_row
                # ---- periodic sample (+ API-assisted run row)
                if time.time() - last_sample >= 20:
                    last_sample = time.time()
                    row = run_row(run_id) or {}
                    feed = api_get(f"/ideas/feed?channel_id={state['channel_id']}&filter=all&limit=50")
                    items = feed.get("items", []) if isinstance(feed, dict) else []
                    mine = [x for x in items if x.get("run_id") == run_id]
                    sample = {"at": now_iso(), "t_s": round(elapsed), "live_row": live_row or (re.sub(r"\n+", " | ", live.strip())[:200]),
                              "model_states": model_states, "latest_ideas": [{"id": i["id"][:8], "new": i["is_new"], "text": i["text"][:140]} for i in ideas[:8]],
                              "activity_item": {k: (act or {}).get(k) for k in ("status", "stage", "detail", "progress", "counters", "worker_name", "model", "partial", "child", "sources") if (act or {}).get(k) is not None},
                              "api_run": {k: row.get(k) for k in ("status", "stage", "counters", "source_counts", "ideas_count") if k in row},
                              "api_ideas": [{"id": x.get("id", "")[:8], "display_status": x.get("display_status"), "script_state": x.get("script_state")} for x in mine]}
                    samples.append(sample)
                    rec["samples"] = samples
                    rec["events"] = events
                    rec["run_id"] = run_id
                    report["steps"][current["step"]] = rec
                    save()
                    print(f"  ~{round(elapsed):>4}s live={sample['live_row'][:170]!r} models={ {k: v for k, v in model_states.items() if v in ('RUNNING', 'LOADING', 'IDLE')} } "
                          f"run={sample['api_run'].get('status')}/{sample['api_run'].get('stage')} ideas={[(x['id'], x['display_status'], x['script_state']) for x in sample['api_ideas']]}", flush=True)
                    status = row.get("status")
                    generating = [x for x in mine if x.get("script_state") == "generating" or x.get("display_status") in ("generating_script", "researching")]
                    if status and status not in ACTIVE_RUN and not generating and not live_row:
                        quiet += 1
                    else:
                        quiet = 0
                    if quiet >= 2:
                        outcome = "finished"
                        break
                page.wait_for_timeout(4000)

            final_row = run_row(run_id) or {}
            event("watch_end", "final", outcome=outcome, api_status=final_row.get("status"), api_stage=final_row.get("stage"))
            ideas = section_ideas("Latest ideas")
            feed = api_get(f"/ideas/feed?channel_id={state['channel_id']}&filter=all&limit=50")
            mine = [x for x in (feed.get("items", []) if isinstance(feed, dict) else []) if x.get("run_id") == run_id]
            state["ideas"][label] = [x["id"] for x in mine]
            rec.update({
                "run_id": run_id, "run_started_at": started_at, "outcome": outcome, "watch_seconds": round(time.time() - t_start),
                "reloads_during_watch": net["navs"] - navs0, "samples": samples, "events": events, "order_checks": order_checks,
                "final_api_run": final_row, "final_live_execution_text": section("Live execution"),
                "final_latest_ideas": ideas, "final_local_ai_text": (section("Local AI") or "")[:900],
                "toasts": page.evaluate("() => (window.__p2 ? window.__p2.toasts : [])"),
                "api_run_ideas": [{k: x.get(k) for k in ("id", "title", "created_at", "display_status", "script_state", "evidence_count", "is_new", "run_id")} for x in mine],
            })
            check(rec, outcome == "finished", f"run reached a terminal state inside {stop_min} min (outcome={outcome}, api status={final_row.get('status')})")
            check(rec, net["navs"] == navs0, f"no page reload/navigation during the watch ({net['navs'] - navs0})")
            check(rec, seen["live_seen"], "run appeared in Live execution")
            shown = [i for i in ideas if i["id"] not in prior_ids]
            if mine:
                check(rec, len(shown) > 0, f"{len(shown)} ideas of this run visible in Latest ideas (api says {len(mine)})")
                check(rec, all(o["above_all_prior"] for o in order_checks), "each new idea appeared above all earlier ideas")
                top = [i["id"] for i in ideas[:len(shown)]]
                api_order = [x["id"] for x in sorted(mine, key=lambda x: (x.get("created_at") or "", x.get("id")), reverse=True)]
                rec["dom_order"] = [i["id"] for i in ideas]
                rec["api_newest_first"] = api_order
                check(rec, [i for i in rec["dom_order"] if i in set(api_order)] == api_order[:len(shown)], "newest idea on top (DOM order == created_at DESC)")
            else:
                rec["notes"].append("NOTE run produced no ideas (api feed has none for this run)")
            return outcome

        def s4(rec):
            if not state["runs"].get("run1"):
                raise RuntimeError("no run1 in state; run step 3 first")
            outcome = watch(rec, "run1", args.run_stop_min, set())
            check(rec, len(state["ideas"].get("run1", [])) >= 1, f"run1 produced ideas: {len(state['ideas'].get('run1', []))}")

        run(4, "watch run 1 on dashboard", s4)

        # ---------------------------------------------------- 5 channel runs
        def s5(rec):
            if rel(page.url).split("?")[0] not in ("", "/"):
                goto("/", 5000)
            cid = state["channel_id"]
            a = page.locator(f'main a[href="/channels/{cid}"]').first
            if check(rec, a.count() > 0, "channel listed on the dashboard"):
                a.click()
                page.wait_for_url(f"**/channels/{cid}", timeout=20000)
            else:
                goto(f"/channels/{cid}")
            skip_tour()
            page.get_by_text("Recent research").first.wait_for(timeout=30000)
            page.wait_for_timeout(4000)
            runs_text = section("Recent research") or ""
            rec["recent_research_text"] = runs_text
            t = text()
            check(rec, bool(re.search(r"sources? selected", runs_text)), "sources selected shown")
            check(rec, "queried" in runs_text, "sources queried shown")
            check(rec, "coverage" in runs_text.lower(), "coverage shown")
            rec["notes"].append(("ok " if "Failed:" in runs_text else "NOTE no ") + "failed-sources line")
            hn_lines = [ln for ln in t.splitlines() if re.search(r"hacker ?news", ln, re.I)]
            rec["hacker_news_mentions"] = hn_lines
            queried_line = " ".join(ln for ln in runs_text.splitlines() if "queried" in ln or ln.startswith("Evidence by source"))
            check(rec, not re.search(r"hacker ?news", queried_line, re.I) and all(re.search(r"not used|disabled", ln, re.I) for ln in hn_lines),
                  f"Hacker News not queried; only mentioned as not used/disabled ({hn_lines})")
            res = api_get(f"/me/channels/{cid}/research")
            rec["api_runs"] = [{k: r.get(k) for k in ("id", "status", "stage", "mode", "interest_label", "source_counts", "source_plan", "failures", "sources", "counters", "ideas_count", "created_at", "finished_at", "error") if k in r}
                               for r in (res.get("runs", []) if isinstance(res, dict) else [])]
            check(rec, "hackernews" not in json.dumps(rec["api_runs"]).lower() or all("hackernews" not in json.dumps(r.get("source_counts", {})).lower() for r in rec["api_runs"]), "Hacker News not among queried sources (api)")
            rec["screenshot"] = shot("channel-runs")

        run(5, "channel detail: runs + sources", s5)

        # ------------------------------------------------- 6 idea detail/export
        def export_ideas(rec, label: str):
            rows = []
            for iid in state["ideas"].get(label, []):
                d = api_get(f"/ideas/{iid}")
                if "__status" in d:
                    rows.append({"id": iid, "error": d})
                    continue
                (IDEAS_DIR / f"{iid}.json").write_text(json.dumps(d, indent=2, default=str) + "\n")
                sc = script_text(d)
                (IDEAS_DIR / f"{iid}-script.md").write_text(f"# {d.get('title')}\n\n{sc}\n")
                claims = d.get("claims") or []
                flagged = [c for c in claims if str(c.get("status") or "UNCHECKED").upper() not in ("VERIFIED", "SUPPORTED", "CREATOR_SUPPLIED", "PERSONALLY_VERIFIED", "OPINION", "OPINION_HYPOTHESIS")]
                s_ = d.get("script") if isinstance(d.get("script"), dict) else {}
                ev = (d.get("qualification") or {}).get("evidence_refs") or []
                full = lambda *vals: any(v not in (None, "", [], {}) for v in vals)
                present = {
                    "hook": full(s_.get("hook"), d.get("hook")),
                    "audience_problem": full(s_.get("audience"), d.get("audience"), (d.get("concept") or {}).get("audience_problem")),
                    "original_angle": full(s_.get("angle"), d.get("angle"), d.get("angles")),
                    "narrative_structure": full(s_.get("structure")),
                    "visual_instructions": any(isinstance(b_, dict) and full(b_.get("visual")) for b_ in (s_.get("narrative") or [])),
                    "shot_list": full(s_.get("shot_list")),
                    "b_roll": full(s_.get("broll_requirements")),
                    "thumbnail_direction": full(s_.get("thumbnail_concept"), d.get("thumbnail_concept")),
                    "alternative_titles": full(s_.get("alternative_titles"), d.get("alternative_titles")),
                    "shorts": full(s_.get("shorts")),
                    "recording_prep": full(s_.get("recording_prep")),
                    "sources": full(d.get("sources")),
                }
                rows.append({"id": iid, "title": d.get("title"), "status": d.get("status"), "script_state": d.get("script_state"),
                             "readiness": d.get("readiness") or d.get("production_readiness"), "current_version": d.get("current_version"),
                             "script_words": len(sc.split()), "script_word_count_field": s_.get("word_count"), "spoken_words": sum(len(str(b_.get("narration") or "").split()) for b_ in (s_.get("narrative") or []) if isinstance(b_, dict)),
                             "sources_count": len(d.get("sources") or []), "claims": len(claims), "claim_statuses": sorted({str(c.get('status')) for c in claims}),
                             "flagged_claims": len(flagged), "blocking_claims": len(d.get("blocking_claims") or []),
                             "evidence_refs": len(ev) if isinstance(ev, (list, dict)) else None, "fields_present": present,
                             "top_level_keys": sorted(d.keys()), "script_keys": sorted(d["script"].keys()) if isinstance(d.get("script"), dict) else type(d.get("script")).__name__})
            rec[f"ideas_{label}"] = rows
            return rows

        def s6(rec):
            rows = export_ideas(rec, "run1")
            check(rec, bool(rows), f"{len(rows)} run1 ideas exported to {IDEAS_DIR.relative_to(ROOT)}")
            complete = [r for r in rows if r.get("script_words", 0) > 0]
            target = (complete or rows)[0]["id"] if rows else None
            if not target:
                raise RuntimeError("no idea to open")
            cid = state["channel_id"]
            if f"/channels/{cid}" not in page.url:
                goto(f"/channels/{cid}", 5000)
            link = page.locator(f'a[href="/research/ideas/{target}"]').first
            via = "channel page link"
            t0 = time.time()
            if link.count():
                link.click()
            else:
                via = "direct URL (no link on channel page)"
                page.goto(f"{args.base}/research/ideas/{target}", wait_until="commit")
            page.wait_for_url(f"**/research/ideas/{target}", timeout=30000)
            t_url = time.time() - t0
            # content = the idea's own body: its PDF button only renders once GET /ideas/{id} resolved
            page.get_by_role("button", name="Download production PDF").first.wait_for(timeout=60000)
            t_content = time.time() - t0
            rec["idea_opened"] = {"id": target, "via": via, "nav_to_url_s": round(t_url, 2), "nav_to_content_s": round(t_content, 2)}
            check(rec, True, f"idea {target} opened via {via}: content after {t_content:.2f}s")
            page.wait_for_timeout(1500)
            t = text()
            rec["idea_page_text"] = t[:6000]
            shot("idea-detail-full")
            for sel in ["Narrative", "Recording script", "Script"]:
                loc = page.get_by_text(sel, exact=True).first
                if loc.count():
                    loc.scroll_into_view_if_needed()
                    page.wait_for_timeout(400)
                    shot("idea-script-section", full=False)
                    rec["script_section_anchor"] = sel
                    break
            # cold direct-load timing as a second measurement
            t0 = time.time()
            page.goto(f"{args.base}/research/ideas/{target}", wait_until="commit")
            page.get_by_role("button", name="Download production PDF").first.wait_for(timeout=60000)
            rec["idea_opened"]["direct_load_to_content_s"] = round(time.time() - t0, 2)
            t0 = time.time()
            api_get(f"/ideas/{target}")
            rec["idea_opened"]["api_get_idea_s"] = round(time.time() - t0, 2)

        run(6, "idea detail + export run1 ideas", s6)

        # ------------------------------------------------------ 7 research more
        def s7(rec):
            cid = state["channel_id"]
            prior = set(state["ideas"].get("run1", []))
            if not state["runs"].get("run2"):
                act = api_get("/dashboard/activity")
                busy = [a for a in (act.get("active") or []) if a.get("kind") in ("research", "deep_research", "idea_generation", "script_generation")]
                if busy:
                    raise RuntimeError(f"another run is active, not starting Research more: {[(a.get('kind'), a.get('status')) for a in busy]}")
                goto(f"/channels/{cid}", 5000)
                btn("Research more").click()
                grp = page.locator('[role="group"][aria-label="Feedback on previous ideas"]')
                grp.wait_for(timeout=8000)
                grp.get_by_text("Too generic", exact=True).click()
                page.wait_for_timeout(300)
                shot("research-more-form")
                net["started"] = None
                submit = page.locator("main").get_by_role("button", name=re.compile(r"^(Start research|Start|Research more|Start new run|Start a new run)", re.I))
                names = submit.all_inner_texts()
                rec["submit_buttons"] = names
                # the submit button is the one right after the chip group
                grp.locator("xpath=following::button[1]").click()
                for _ in range(40):
                    if net["started"]:
                        break
                    page.wait_for_timeout(500)
                started = net["started"] or {}
                rec["start_request"] = started.get("request")
                rec["start_response"] = started.get("body")
                runs = (started.get("body") or {}).get("runs", [])
                check(rec, (started.get("request") or {}).get("feedback") == ["too_generic"] and (started.get("request") or {}).get("more") is True, f"request carried more:true + feedback too_generic ({started.get('request')})")
                if not check(rec, len(runs) == 1, f"one new run started {[r.get('run_id') for r in runs]}"):
                    raise RuntimeError("Research more did not start a run")
                state["runs"]["run2"] = {"run_id": runs[0].get("run_id"), "job_id": runs[0].get("job_id"), "started_at": started.get("at")}
                mark("run_started", label="run2", run_id=runs[0].get("run_id"))
                shot("research-more-started")
                page.locator('aside a, nav a').filter(has_text=re.compile(r"^\s*Dashboard\s*$")).first.click()
                page.wait_for_url(re.compile(re.escape(args.base) + r"/?(\?.*)?$"), timeout=30000)
                skip_tour()
                page.wait_for_timeout(4000)
                install_toast_watch()
            check(rec, state["runs"]["run2"]["run_id"] != state["runs"]["run1"]["run_id"], f"separate run id run2={state['runs']['run2']['run_id']} run1={state['runs']['run1']['run_id']}")
            watch(rec, "run2", args.more_stop_min, prior)
            row = rec.get("final_api_run") or {}
            rec["run2_counters"] = row.get("counters")
            rec["run2_result"] = row.get("result")
            rows2 = export_ideas(rec, "run2")
            t1 = {norm_title(json.loads((IDEAS_DIR / f"{i}.json").read_text()).get("title")): i for i in state["ideas"].get("run1", []) if (IDEAS_DIR / f"{i}.json").exists()}
            repeats = [{"run2": r["id"], "run1": t1[norm_title(r.get("title"))], "title": r.get("title")} for r in rows2 if norm_title(r.get("title")) in t1]
            rec["title_repeats"] = repeats
            rec["titles_run1"] = sorted(t1.keys())
            rec["titles_run2"] = [r.get("title") for r in rows2]
            if rows2:
                check(rec, not repeats, f"no run2 title repeats a run1 title ({len(rows2)} new vs {len(t1)} old)")
                ideas = rec.get("final_latest_ideas") or []
                ids = [i["id"] for i in ideas]
                new_pos = [ids.index(r["id"]) for r in rows2 if r["id"] in ids]
                old_pos = [ids.index(i) for i in prior if i in ids]
                check(rec, bool(new_pos) and (not old_pos or max(new_pos) < min(old_pos)), f"run2 ideas listed above run1 ideas (new at {new_pos}, old at {old_pos})")
                check(rec, all(i["is_new"] for i in ideas if i["id"] in {r['id'] for r in rows2}), "run2 ideas carry the New badge")
            else:
                honest = bool((row.get("result") or {}).get("no_new_opportunities")) or any(re.search(r"no new", t["text"], re.I) for t in rec.get("toasts", []))
                check(rec, honest, "no ideas: an honest 'no new qualified ideas' outcome was shown")

        run(7, "Research more (Too generic) + watch run 2", s7)

        # ----------------------------------------------------------- 8 approval
        def open_idea(iid: str):
            page.goto(f"{args.base}/research/ideas/{iid}", wait_until="domcontentloaded")
            page.get_by_role("button", name=re.compile("research more", re.I)).first.wait_for(timeout=60000)
            page.wait_for_timeout(1200)

        def s8(rec):
            cands = []
            for label in ("run1", "run2"):
                for iid in state["ideas"].get(label, []):
                    d = api_get(f"/ideas/{iid}")
                    if "__status" in d:
                        continue
                    cands.append({"id": iid, "title": d.get("title"), "status": d.get("status"), "claims": len(d.get("claims") or []),
                                  "blocking": len(d.get("blocking_claims") or []), "has_script": bool(script_text(d).strip()), "readiness": d.get("readiness")})
            cands.sort(key=lambda c: (not c["has_script"], c["blocking"], -c["claims"]))
            if args.approve_idea:
                cands.sort(key=lambda c: c["id"] != args.approve_idea)
            rec["candidates"] = cands
            attempts = []
            for c in cands:
                att = {"id": c["id"], "title": c["title"], "blocking_before": c["blocking"], "actions": []}
                attempts.append(att)
                rec["attempts"] = attempts
                open_idea(c["id"])
                d = api_get(f"/ideas/{c['id']}")
                att["version_before"] = d.get("current_version")
                att["blocking_claims"] = [{"text": b.get("text"), "status": b.get("status"), "reason": b.get("reason")} for b in (d.get("blocking_claims") or [])]
                att["repair_hints"] = (api_get(f"/ideas/{c['id']}/repair-hints") or {}).get("items")
                att["ui_main_text"] = page.locator("main").inner_text()[:200]
                att["ui_claims_text"] = page.evaluate("""() => { const t = document.querySelector('main').innerText; const i = t.search(/\\nCLAIMS\\n/i); return i < 0 ? null : t.slice(i, i + 2500); }""")
                # evidence review: scroll the evidence + claims into view and capture
                for anchor in ["Narrative", "Claims", "Production dossier"]:
                    loc = page.get_by_text(anchor, exact=True).first
                    if loc.count():
                        loc.scroll_into_view_if_needed()
                        page.wait_for_timeout(300)
                        shot(f"review-{anchor.lower()}-{c['id'][:8]}", full=False)
                if d.get("status") == "approved":
                    att["result"] = "already approved"
                else:
                    # genuine repair only: attach a source the system itself matched from this idea's evidence
                    for _ in range(12):
                        attach = page.get_by_role("button", name=re.compile(r"^Attach suggested source"))
                        if not attach.count():
                            break
                        name = attach.first.inner_text()
                        attach.first.click()
                        att["actions"].append(f"clicked '{name}'")
                        page.wait_for_timeout(2500)
                    # a sentence that is openly a hypothetical illustration ("Imagine Maria, who ...") is not a factual
                    # claim: classify it with the UI's own "Opinion / hypothesis" action. Nothing else is reclassified.
                    d = api_get(f"/ideas/{c['id']}")
                    for bc in (d.get("blocking_claims") or []):
                        txt = bc.get("text") or ""
                        if not re.match(r"\s*(imagine|suppose|picture this|let's say|consider a hypothetical)\b", txt, re.I):
                            continue
                        block = page.locator("div.rounded-md", has=page.get_by_text("resolve: " + txt[:60], exact=False)).last
                        hyp = block.get_by_role("button", name="Opinion / hypothesis", exact=True)
                        if hyp.count():
                            hyp.first.scroll_into_view_if_needed()
                            shot(f"claim-before-resolve-{c['id'][:8]}", full=False)
                            hyp.first.click()
                            att["actions"].append(f"clicked 'Opinion / hypothesis' for hypothetical illustration claim: {txt!r}")
                            page.wait_for_timeout(3000)
                            shot(f"claim-after-resolve-{c['id'][:8]}", full=False)
                    d = api_get(f"/ideas/{c['id']}")
                    att["claims_after_repairs"] = [{"text": x.get("text"), "status": x.get("status")} for x in (d.get("claims") or [])]
                    att["claim_resolutions"] = d.get("claim_resolutions")
                    att["blocking_after_repairs"] = len(d.get("blocking_claims") or [])
                    if att["blocking_after_repairs"]:
                        att["result"] = f"BLOCKED: {att['blocking_after_repairs']} unresolved claim(s) with no truthful UI repair; not acknowledged, not approved"
                        att["blocked_screenshot"] = shot(f"approval-blocked-{c['id'][:8]}")
                        notice = page.locator("main").get_by_text(re.compile(r"claim\(s\) still need")).first
                        att["ui_notice"] = notice.inner_text() if notice.count() else None
                        continue
                    ap_btn = btn("Approve for production")
                    if not ap_btn.count():
                        att["result"] = "no 'Approve for production' button"
                        continue
                    ap_btn.scroll_into_view_if_needed()
                    ap_btn.click()
                    att["actions"].append("clicked 'Approve for production'")
                    page.wait_for_timeout(4000)
                d = api_get(f"/ideas/{c['id']}")
                att["status_after"] = d.get("status")
                att["approved_version"] = d.get("approved_version")
                att["current_version"] = d.get("current_version")
                att["readiness_after"] = d.get("readiness")
                if d.get("status") == "approved":
                    att["result"] = att.get("result") or "approved through the UI"
                    page.evaluate("() => window.scrollTo(0, 0)")
                    page.wait_for_timeout(600)
                    att["page_header_text"] = page.locator("main").inner_text()[:500]
                    att["screenshot"] = shot(f"approved-{c['id'][:8]}", full=False)
                    shot(f"approved-full-{c['id'][:8]}")
                    state["approved_idea"] = c["id"]
                    mark("idea_approved", id=c["id"], version=d.get("approved_version"))
                    break
                att["result"] = att.get("result") or f"approval did not take effect (status={d.get('status')})"
                att["ui_text_after"] = page.locator("main").inner_text()[:800]
                shot(f"approval-not-applied-{c['id'][:8]}")
            check(rec, bool(state.get("approved_idea")), f"an idea was approved honestly: {state.get('approved_idea')} (attempts: {[(a['id'][:8], a.get('result')) for a in attempts]})")

        run(8, "approval", s8)

        # ---------------------------------------------------------------- 9 PDF
        def s9(rec):
            iid = state.get("approved_idea")
            note = "approved idea"
            if not iid:
                ids = state["ideas"].get("run1", []) + state["ideas"].get("run2", [])
                if not ids:
                    raise RuntimeError("no idea to download a PDF for")
                iid, note = ids[0], "NOT approved (draft dossier)"
            rec["idea"] = iid
            rec["notes"].append(f"PDF for {note} {iid}")
            if f"/research/ideas/{iid}" not in page.url:
                open_idea(iid)
            dest = IDEAS_DIR / f"{iid}-dossier.pdf"
            b = btn("Download production PDF")
            b.scroll_into_view_if_needed()
            shot("pdf-button", full=False)
            try:
                with page.expect_download(timeout=120000) as dl:
                    b.click()
                dl.value.save_as(str(dest))
                rec["method"] = "UI click -> browser download"
                rec["suggested_filename"] = dl.value.suggested_filename
            except Exception as exc:
                rec["notes"].append(f"NOTE UI download did not complete ({type(exc).__name__}: {str(exc)[:160]}); fetched the PDF link with the session instead")
                r = page.request.get(f"{args.base}/api/ideas/{iid}/pdf", timeout=120000)
                rec["method"] = f"session GET /api/ideas/{{id}}/pdf -> {r.status}"
                dest.write_bytes(r.body())
            data = dest.read_bytes()
            rec["path"] = str(dest.relative_to(ROOT))
            rec["bytes"] = len(data)
            rec["head"] = data[:8].decode("latin-1")
            rec["pages"] = len(re.findall(rb"/Type\s*/Page(?![s\w])", data)) or None
            check(rec, data.startswith(b"%PDF"), f"file starts with %PDF ({rec['head']!r}), {len(data)} bytes, pages={rec['pages']}")
            state["pdf"] = {"idea": iid, "path": rec["path"], "bytes": len(data)}

        run(9, "production PDF", s9)

        # ------------------------------------------------------ 10 recent work
        def s10(rec):
            if "/research" not in page.url and "/channels" not in page.url:
                goto("/research", 3000)
            page.locator('aside a, nav a').filter(has_text=re.compile(r"^\s*Dashboard\s*$")).first.click()
            page.wait_for_url(re.compile(re.escape(args.base) + r"/?(\?.*)?$"), timeout=30000)
            skip_tour()
            page.wait_for_timeout(6000)
            recent = section("Recent work") or ""
            rec["recent_work_text"] = recent
            ideas = section_ideas("Latest ideas")
            rec["latest_ideas"] = ideas
            low = recent.lower()
            check(rec, "research" in low, "Recent work lists a research run")
            check(rec, "script" in low, "Recent work lists a generated script")
            check(rec, "approved" in low, "Recent work lists the approval")
            check(rec, "dossier" in low, "Recent work lists the dossier PDF")
            dash = api_get("/dashboard")
            rec["api_recent"] = [{k: r.get(k) for k in ("kind", "title", "status", "at")} for r in (dash.get("recent") or [])] if isinstance(dash, dict) else dash
            opened = set(state.get("opened_ideas", [])) | {state.get("approved_idea")} | {(report["steps"].get("6", {}).get("idea_opened") or {}).get("id")}
            opened.discard(None)
            still_new = [i["id"] for i in ideas if i["id"] in opened and i["is_new"]]
            rec["opened_ideas"] = sorted(opened)
            check(rec, not still_new, f"New badge cleared for opened ideas (still new: {still_new})")
            rec["screenshot"] = shot("dashboard-recent-work")

        run(10, "dashboard recent work", s10)

        # ------------------------------------------------------ 11 research feed
        def s11(rec):
            page.locator('aside a, nav a').filter(has_text=re.compile(r"^\s*Research\s*$")).first.click()
            page.wait_for_url("**/research", timeout=30000)
            skip_tour()
            page.wait_for_timeout(5000)

            def feed_rows():
                return page.evaluate("""() => [...document.querySelectorAll('main a[href^="/research/ideas/"]')].filter(a => !/^top pick/i.test(a.innerText.trim())).map(a => ({ id: a.getAttribute('href').split('/').pop(), text: a.innerText.replace(/\\n+/g, ' | ').slice(0, 200) }))""")  # the "Top pick" banner is a separate card above the list

            rows = feed_rows()
            rec["top_pick_banner"] = page.evaluate("""() => { const a = [...document.querySelectorAll('main a[href^="/research/ideas/"]')].find(a => /^top pick/i.test(a.innerText.trim())); return a ? { id: a.getAttribute('href').split('/').pop(), text: a.innerText.replace(/\\n+/g, ' | ') } : null; }""")
            rec["feed_latest"] = rows
            api = api_get("/ideas/feed?filter=latest&limit=50")
            items = api.get("items", []) if isinstance(api, dict) else []
            created = {x["id"]: x.get("created_at") for x in items}
            run_of = {x["id"]: x.get("run_id") for x in items}
            seq_dates = [created.get(r["id"]) for r in rows if created.get(r["id"])]
            rec["feed_created_at"] = [{"id": r["id"][:8], "created_at": created.get(r["id"]), "run": (run_of.get(r["id"]) or "")[:8]} for r in rows]
            check(rec, len(rows) > 0, f"{len(rows)} ideas listed")
            check(rec, seq_dates == sorted(seq_dates, reverse=True), "newest-first ordering (created_at DESC) across runs")
            check(rec, len({run_of.get(r["id"]) for r in rows if run_of.get(r["id"])}) >= (2 if state["ideas"].get("run2") else 1), "feed spans the research runs")
            rec["screenshot_latest"] = shot("research-feed-latest")
            for f in ("Unread", "Approved"):
                tab = page.locator("main").get_by_role("tab", name=f, exact=True)
                if not tab.count():
                    tab = page.locator("main").get_by_role("button", name=f, exact=True)
                if not check(rec, tab.count() > 0, f"filter {f} present"):
                    continue
                tab.first.click()
                page.wait_for_timeout(3500)
                r = feed_rows()
                rec[f"feed_{f.lower()}"] = r
                rec[f"feed_{f.lower()}_text"] = page.locator("main").inner_text()[:600]
                shot(f"research-feed-{f.lower()}")
                if f == "Approved":
                    want = state.get("approved_idea")
                    check(rec, (not want and not r) or [x["id"] for x in r] == [want] or (want in [x["id"] for x in r]), f"Approved filter shows the approved idea ({[x['id'][:8] for x in r]})")
                else:
                    api_u = api_get("/ideas/feed?filter=unread&limit=50")
                    ids_u = [x["id"] for x in (api_u.get("items", []) if isinstance(api_u, dict) else [])]
                    check(rec, [x["id"] for x in r] == ids_u[:len(r)] and len(r) == len(ids_u), f"Unread filter matches api unread set ({len(r)} shown / {len(ids_u)} api)")

        run(11, "/research feed", s11)

        save()
        ctx.close()
        browser.close()

    ran = [s for k, s in report["steps"].items() if args.from_step <= int(k) <= args.to_step]
    print(f"channel_id={state.get('channel_id')} runs={state.get('runs')}")
    print(f"console errors: {len(report['console_errors'])}; non-2xx/failed api: {len(report['bad_network'])}; report: {report_path}")
    return 0 if all(s["status"] == "PASS" for s in ran) else 1


if __name__ == "__main__":
    sys.exit(main())
