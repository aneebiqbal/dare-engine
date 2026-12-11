"""End-to-end creator journey certification harness (round 4).

Drives the real API the way the creator's buttons do, over HTTP, and judges
the ACTUAL output: persona → strategy → topic → research → 4–5 concepts →
select → script → claims → recording → PDF → archive → research again →
feedback → adaptation → skills → execution metrics → pause/cancel/recovery.

Every step records PASS, PARTIAL, FAIL, UNAVAILABLE (the route is not in this
build's OpenAPI — never faked) or SKIPPED (an earlier step it needs failed),
with the evidence it judged. Nothing is simulated unless --device fake, and
then the report says SIMULATED on every model-produced artefact.

    # isolated stack (scripts/isolated_stack.sh up e2e 18090), real local model:
    .venv/bin/python scripts/e2e_creative_journey.py --api http://127.0.0.1:18090 --device real

    # simulated device (plumbing only; creative quality is NOT judged):
    .venv/bin/python scripts/e2e_creative_journey.py --api http://127.0.0.1:18090 --device fake

Refuses the shared stack (:8000) and production unless --allow-shared is given
together with --session-env NAME (the name of an environment variable holding
an authorised session cookie; the value is never printed or written).
Writes report.json, report.md and the exported PDFs to --out (not committed).
"""
from __future__ import annotations

import argparse
import json
import os
import pathlib
import re
import subprocess
import sys
import time
import uuid

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

TERMINAL = {"done", "partially_completed", "budget_exhausted", "failed",
            "cancelled", "interrupted"}
ARTIFACT_FIELDS = ("premise_sentence", "target_audience", "reason_to_watch",
                   "original_contribution", "humor_mechanism", "twist",
                   "visual_direction", "viewer_payoff", "production_effort",
                   "required_resources", "packaging", "readiness")
SCENE_FIELDS = ("purpose", "say", "show", "action", "camera", "edit", "transition")
# Words that make a premise read like documentation rather than a video.
JARGON = {"api", "sdk", "framework", "configuration", "parameter", "latency",
          "throughput", "architecture", "deployment", "pipeline", "benchmark",
          "integration", "implementation", "optimization", "optimisation",
          "algorithm", "runtime", "endpoint", "repository", "kubernetes",
          "inference", "codec", "bitrate", "workflow", "metadata", "plugin"}
ESSAY = ("in today's fast-paced", "in conclusion", "it is important to note",
         "delve", "furthermore", "moreover", "in the realm of", "game-changer",
         "unlock the power", "let's dive in", "in this video we will explore")


def log(msg: str) -> None:
    print(f"[{time.strftime('%H:%M:%S')}] {msg}", flush=True)


def words(text) -> list[str]:
    return re.findall(r"[a-z0-9']+", str(text or "").lower())


def jaccard(a: str, b: str) -> float:
    sa, sb = set(words(a)) - STOP, set(words(b)) - STOP
    return len(sa & sb) / len(sa | sb) if sa and sb else 0.0


STOP = {"the", "a", "an", "and", "or", "to", "of", "in", "on", "for", "with",
        "your", "you", "i", "my", "is", "it", "this", "that", "how", "what",
        "can", "be", "by", "at", "from", "into", "vs", "we", "our", "do"}


class Journey:
    def __init__(self, args):
        import qa_journeys as qa  # reuse the cookie/CSRF client and fake device

        self.qa = qa
        self.args = args
        self.out = pathlib.Path(args.out).resolve()
        self.out.mkdir(parents=True, exist_ok=True)
        self.c = qa.Client(f"E2E creator {uuid.uuid4().hex[:6]}", base=args.api)
        self.routes = self._routes()
        self.steps: list[dict] = []
        self.ctx: dict = {}
        self.device = None
        self.worker_proc = None

    # --- plumbing -----------------------------------------------------------
    def _routes(self) -> dict[str, set[str]]:
        st, spec = self.c.call("GET", "/openapi.json")
        if st != 200:
            raise SystemExit(f"cannot read /openapi.json: {st}")
        return {p: {m.upper() for m in v} for p, v in spec["paths"].items()}

    def has(self, method: str, path: str) -> bool:
        return method in self.routes.get(path, set())

    def find(self, method: str, *needles: str) -> list[str]:
        """Routes containing every needle (route discovery for new features)."""
        return sorted(p for p, ms in self.routes.items()
                      if method in ms and all(n in p for n in needles))

    def call(self, method, path, body=None, **kw):
        t0 = time.monotonic()
        st, res = self.c.call(method, path, body, **kw)[:2] if not kw.get("raw") \
            else self.c.call(method, path, body, **kw)
        return st, res, round(time.monotonic() - t0, 2)

    def step(self, n: int, name: str, fn, needs: tuple[str, ...] = ()):
        missing = [k for k in needs if not self.ctx.get(k)]
        rec = {"n": n, "step": name}
        if missing:
            rec.update(status="SKIPPED", evidence={"needs": missing})
        else:
            t0 = time.monotonic()
            try:
                status, evidence = fn()
            except Exception as exc:  # noqa: BLE001 - a crash is a FAIL with its reason
                status, evidence = "FAIL", {"error": f"{type(exc).__name__}: {exc}"}
            rec.update(status=status, evidence=evidence,
                       seconds=round(time.monotonic() - t0, 1))
        self.steps.append(rec)
        log(f"{n:>2}. {name}: {rec['status']}")
        return rec

    # --- device -------------------------------------------------------------
    def start_device(self):
        if self.args.device == "none":
            return
        if self.args.device == "fake":
            self.device = self.qa.FakeDevice(self.c, name="SIMULATED e2e device", delay=0.3)
            self.device.start()
            return
        st, body = self.c.call("POST", "/me/worker-devices", {"name": "e2e real device"})
        if st != 200:
            raise SystemExit(f"device pairing refused: {st}")
        anon = self.qa.Client(sign_in=False, base=self.args.api)
        st, res = anon.call("POST", "/worker/connect", {
            "code": body["pairing_code"], "fingerprint": f"e2e-{uuid.uuid4()}",
            "capabilities": ["TEXT_INFERENCE", "CREATIVE_INFERENCE"]})
        if st != 200:
            raise SystemExit(f"device connect refused: {st}")
        env = {**os.environ, "CLIPDESK_WORKER_TOKEN": res["token"],
               # macOS swap is sticky historical paging; on a 36 GB Mac that
               # has loaded a 23 GB model the swap ratio sits near 0.90 with
               # 80%+ memory free, and the conservative default stalled every
               # heavy claim. The certification host is not memory-bound.
               "CLIPDESK_SWAP_EMERGENCY_RATIO": "0.99",
               "CLIPDESK_SWAP_SATURATED_RATIO": "0.99",
               "CLIPDESK_TELEMETRY": "1"}
        log_file = open(self.out / "worker.log", "w")  # noqa: SIM115 - lives with the process
        self.worker_proc = subprocess.Popen(
            [sys.executable, str(ROOT / "local" / "worker_client.py"), "run",
             "--api", self.args.api, "--model", self.args.model, "--loop",
             "--interval", "2"],
            env=env, stdout=log_file, stderr=subprocess.STDOUT)

    def stop_device(self):
        if self.device:
            self.device.stop()
        if self.worker_proc:
            self.worker_proc.terminate()
            try:
                self.worker_proc.wait(timeout=20)
            except subprocess.TimeoutExpired:
                self.worker_proc.kill()

    # --- helpers ------------------------------------------------------------
    def run_status(self, run_id: str) -> dict:
        st, body, _ = self.call("GET", f"/me/channels/{self.ctx['channel_id']}/research?limit=50")
        for r in (body or {}).get("runs", []) if st == 200 else []:
            if r.get("id") == run_id or r.get("run_id") == run_id:
                return r
        return {}

    def wait_run(self, run_id: str, limit: float) -> dict:
        t0 = time.monotonic()
        last = None
        while time.monotonic() - t0 < limit:
            r = self.run_status(run_id)
            if (r.get("status"), r.get("stage")) != last:
                last = (r.get("status"), r.get("stage"))
                log(f"    run {run_id[:8]} {last[0]} · {last[1]}")
            if r.get("status") in TERMINAL:
                r["_waited"] = round(time.monotonic() - t0, 1)
                return r
            time.sleep(4)
        r = self.run_status(run_id)
        r["_waited"] = round(time.monotonic() - t0, 1)
        r["_timeout"] = True
        return r

    def start_research(self, body: dict) -> str | None:
        st, res, _ = self.call("POST", f"/me/channels/{self.ctx['channel_id']}/research", body)
        if st != 200:
            raise RuntimeError(f"research start {st}: {str(res)[:200]}")
        runs = res.get("runs") or []
        return runs[0].get("run_id") if runs else None

    def ideas(self, **query) -> list[dict]:
        qs = "&".join(f"{k}={v}" for k, v in query.items())
        st, body, _ = self.call("GET", f"/ideas?{qs}")
        if st != 200:
            return []
        return body.get("items", body) if isinstance(body, dict) else body

    def timeline(self, run_id: str) -> dict:
        st, body, _ = self.call("GET", f"/me/research-runs/{run_id}/events")
        items = (body or {}).get("items") or (body or {}).get("events") or [] \
            if st == 200 and isinstance(body, dict) else (body if isinstance(body, list) else [])
        first: dict[str, float] = {}
        t0 = None
        for e in items:
            ts = e.get("at") or e.get("created_at")
            kind = e.get("event_type") or e.get("type")
            if not ts or not kind:
                continue
            sec = _epoch(ts)
            t0 = sec if t0 is None else min(t0, sec)
            first.setdefault(kind, sec)
        return {k: round(v - t0, 1) for k, v in sorted(first.items(), key=lambda kv: kv[1])} \
            if t0 is not None else {}

    # --- judgements ---------------------------------------------------------
    @staticmethod
    def judge_concept(idea: dict) -> dict:
        present = [f for f in ARTIFACT_FIELDS if idea.get(f) not in (None, "", [], {})]
        pack = idea.get("packaging") or []
        titles = [p.get("title", "") for p in pack if isinstance(p, dict)]
        distinct = len({t.lower() for t in titles}) == len(titles)
        premise = idea.get("premise_sentence") or (idea.get("concept") or {}).get("premise") \
            or idea.get("title") or ""
        w = words(premise)
        return {
            "title": idea.get("title"), "premise": premise,
            "mechanism": idea.get("mechanism"),
            "exploratory": bool(idea.get("exploratory")),
            "readiness": idea.get("readiness"),
            "effort": (idea.get("production_effort") or {}).get("level")
            if isinstance(idea.get("production_effort"), dict) else idea.get("production_effort"),
            "artifact_fields": f"{len(present)}/{len(ARTIFACT_FIELDS)}",
            "missing": [f for f in ARTIFACT_FIELDS if f not in present],
            "packaging_options": len(pack), "packaging_distinct": distinct,
            "premise_words": len(w),
            "jargon_rate": round(sum(1 for x in w if x in JARGON) / max(1, len(w)), 3),
        }

    @staticmethod
    def judge_script(script: dict) -> dict:
        scenes = script.get("scenes") or []
        lines = []
        for s in scenes:
            say = s.get("say")
            lines += say if isinstance(say, list) else [say or ""]
        if not scenes:  # older shape: narrative beats
            lines = [b.get("narration", "") for b in script.get("narrative") or []]
        lw = [len(words(x)) for x in lines if x]
        text = " ".join(lines).lower()
        complete = [s for s in scenes if all(s.get(f) for f in ("say", "show"))]
        return {
            "shape": "scenes" if scenes else ("narrative" if lines else "none"),
            "scenes": len(scenes), "scenes_with_say_and_show": len(complete),
            "scene_field_coverage": {f: sum(1 for s in scenes if s.get(f)) for f in SCENE_FIELDS},
            "spoken_lines": len(lw), "spoken_words": sum(lw),
            "max_words_per_line": max(lw) if lw else 0,
            "lines_over_35_words": sum(1 for x in lw if x > 35),
            "essay_phrases": [p for p in ESSAY if p in text],
            "depends_on_real_result": sum(1 for s in scenes if s.get("depends_on_real_result")),
        }

    # --- the journey --------------------------------------------------------
    def run(self):
        a = self.args
        self.start_device()
        try:
            self.step(1, "Provide minimal creator information", self.s_minimal)
            self.step(2, "Evidence-backed channel persona", self.s_persona, ("channel_id",))
            self.step(3, "Review and approve strategy", self.s_strategy, ("channel_id",))
            self.step(4, f"Add topic '{a.topic}'", self.s_topic, ("channel_id",))
            self.step(5, "Investigate real audience frustrations", self.s_research, ("interest_id",))
            self.step(6, "4–5 differentiated concepts", self.s_concepts, ("run_id",))
            self.step(7, "Select the most entertaining feasible concept", self.s_select, ("concepts",))
            self.step(8, "Complete natural narration", self.s_script, ("idea_id",))
            self.step(9, "Humor, twist and visual direction", self.s_creative_direction, ("idea_id",))
            self.step(10, "Title/thumbnail alternatives", self.s_packaging, ("idea_id",))
            self.step(11, "Per-claim fact check", self.s_claims, ("idea_id",))
            self.step(12, "Scene-by-scene recording mode", self.s_recording, ("idea_id",))
            self.step(13, "Production PDF export", self.s_pdf, ("idea_id",))
            self.step(14, "Archive an unwanted idea", self.s_archive, ("concepts",))
            self.step(15, "Research again → different concepts", self.s_again, ("run_id",))
            self.step(16, "Creative feedback", self.s_feedback, ("concepts",))
            self.step(17, "Recommendations adapt", self.s_adapt, ("feedback_given",))
            self.step(18, "Skill improvement proposal + evaluation", self.s_skills)
            self.step(19, "Execution and hardware metrics", self.s_execution)
            self.step(20, "Refresh, pause/cancel and recovery", self.s_recovery, ("interest_id",))
        finally:
            self.stop_device()
        return self.write()

    def s_minimal(self):
        st, ch, sec = self.call("POST", "/me/channels", {
            "display_name": self.args.channel_name, "allow_draft": True,
            "category": self.args.category,
            "niches": [n.strip() for n in (self.args.niches or "").split(",") if n.strip()],
            "persona": {"niche": self.args.persona_niche,
                        "audience": self.args.audience}})
        if st != 200:
            return "FAIL", {"status": st, "body": str(ch)[:300]}
        self.ctx["channel_id"] = ch["id"]
        st, prof, _ = self.call("GET", f"/me/channels/{ch['id']}/profile")
        qs = (prof or {}).get("questions") or (prof or {}).get("questionnaire", {}).get("questions") or []
        answers = {}
        # Answer EVERY question, not just the first four: `time` is required too,
        # and completing only four left the persona unfinished and no strategy
        # draft (measured: profile/complete 422, strategy approve 409).
        for q in qs:
            opts = q.get("options") or []
            if opts:
                answers[q["id"]] = [opts[0]["id"]] if q.get("multi") else opts[0]["id"]
        st2, saved, _ = self.call("PUT", f"/me/channels/{ch['id']}/profile", {"answers": answers})
        st3, fu, _ = self.call("POST", f"/me/channels/{ch['id']}/profile/followups", {})
        return ("PASS" if st2 == 200 else "PARTIAL"), {
            "channel_id": ch["id"], "questions_offered": len(qs), "answered": len(answers),
            "save_status": st2, "followups_status": st3,
            "followups": str(fu)[:400]}

    def s_persona(self):
        cid = self.ctx["channel_id"]
        st, done, _ = self.call("POST", f"/me/channels/{cid}/profile/complete", {})
        routes = self.find("GET", "/me/channels/{channel_id}/persona")
        path = routes[0] if routes else "/me/channels/{channel_id}/profile"
        st2, persona, _ = self.call("GET", path.replace("{channel_id}", cid))
        blob = json.dumps(persona or {})
        provenance = any(k in blob for k in ('"inferred"', '"confirmed"', '"provenance"'))
        (self.out / "persona.json").write_text(json.dumps(persona, indent=2, default=str))
        status = "PASS" if st2 == 200 and provenance and routes else (
            "PARTIAL" if st2 == 200 else "FAIL")
        return status, {"complete_status": st, "route": path, "has_provenance": provenance,
                        "persona_bytes": len(blob)}

    def s_strategy(self):
        cid = self.ctx["channel_id"]
        st, gen, _ = self.call("POST", f"/me/channels/{cid}/strategy/generate", {})
        t0 = time.monotonic()
        strat = {}
        while time.monotonic() - t0 < self.args.strategy_limit:
            st, strat, _ = self.call("GET", f"/me/channels/{cid}/strategy")
            draft = (strat or {}).get("draft") or (strat or {}).get("proposed")
            if st == 200 and (draft or (strat or {}).get("status") in ("ready", "draft", "proposed")):
                break
            time.sleep(5)
        st2, appr, _ = self.call("POST", f"/me/channels/{cid}/strategy/approve", {})
        (self.out / "strategy.json").write_text(json.dumps(strat, indent=2, default=str))
        return ("PASS" if st2 == 200 else "FAIL"), {
            "generate_status": st, "approve_status": st2, "approve": str(appr)[:300],
            "waited_s": round(time.monotonic() - t0, 1)}

    def s_topic(self):
        cid = self.ctx["channel_id"]
        st, body, _ = self.call("POST", f"/me/channels/{cid}/interests",
                                {"label": self.args.topic, "source": "user"})
        st, its, _ = self.call("GET", f"/me/channels/{cid}/interests")
        match = [i for i in (its or {}).get("items", []) if i.get("label") == self.args.topic]
        if not match:
            return "FAIL", {"interests": str(its)[:300]}
        self.ctx["interest_id"] = match[0]["id"]
        return "PASS", {"interest_id": match[0]["id"]}

    def s_research(self):
        run_id = self.start_research({"interest_id": self.ctx["interest_id"], "mode": "daily"})
        if not run_id:
            return "FAIL", {"error": "no run started"}
        self.ctx["run_id"] = run_id
        r = self.wait_run(run_id, self.args.run_limit)
        tl = self.timeline(run_id)
        problems = None
        for path in self.find("GET", "audience") + self.find("GET", "problem"):
            p = path.replace("{run_id}", run_id).replace("{channel_id}", self.ctx["channel_id"])
            if "{" in p:
                continue
            st, body, _ = self.call("GET", p)
            if st == 200:
                problems = body
                break
        if problems is not None:
            (self.out / "audience_problems.json").write_text(json.dumps(problems, indent=2, default=str))
        n_problems = len(problems.get("items", problems.get("problems", [])) if isinstance(problems, dict)
                         else problems or [])
        ev = (r.get("evidence_by_source") or {})
        status = "PASS" if r.get("status") in ("done", "partially_completed") and n_problems else (
            "PARTIAL" if r.get("status") in ("done", "partially_completed") else "FAIL")
        return status, {"run_id": run_id, "status": r.get("status"), "stage": r.get("stage"),
                        "waited_s": r.get("_waited"), "timeout": r.get("_timeout", False),
                        "evidence_by_source": ev, "queried": r.get("queried"),
                        "audience_problems": n_problems if problems is not None else "UNAVAILABLE",
                        "timeline_first_seconds": tl, "error": r.get("error")}

    def s_concepts(self):
        items = self.ideas(run_id=self.ctx["run_id"])
        judged = [self.judge_concept(i) for i in items]
        self.ctx["concepts"] = items
        (self.out / "concepts.json").write_text(json.dumps(items, indent=2, default=str))
        dupes = [(a["title"], b["title"]) for i, a in enumerate(judged) for b in judged[i + 1:]
                 if jaccard(a["premise"], b["premise"]) >= 0.5]
        mechanisms = {j["mechanism"] for j in judged if j["mechanism"]}
        full = [j for j in judged if not j["missing"]]
        n = len(items)
        status = ("PASS" if 4 <= n <= 6 and not dupes and len(full) == n
                  else "PARTIAL" if n else "FAIL")
        return status, {"count": n, "complete_artifacts": len(full), "distinct_mechanisms": len(mechanisms),
                        "duplicate_premises": dupes, "concepts": judged}

    def s_select(self):
        judged = [(self.judge_concept(i), i) for i in self.ctx["concepts"]]
        rank = {"easy": 0, "moderate": 1, "hard": 2}
        def scripted(idea):
            s = idea.get("script") or {}
            return bool(s.get("scenes") or s.get("narrative"))

        judged.sort(key=lambda ji: (ji[0]["exploratory"], not scripted(ji[1]),
                                    ji[0]["readiness"] != "script_ready",
                                    rank.get(str(ji[0]["effort"]), 1), ji[0]["jargon_rate"]))
        pick = judged[0][1]
        self.ctx["idea_id"] = pick["id"]
        st, res, _ = self.call("PATCH", f"/ideas/{pick['id']}", {"status": "approved"})
        # Approval is gated on a complete script and checked claims (by design);
        # selecting is still done, approval is retried after the script step.
        self.ctx["approve_pending"] = st != 200
        gated = st == 409
        return ("PASS" if st == 200 or gated else "PARTIAL"), {
            "approval_gated_until_script": gated,
            "idea_id": pick["id"], "title": pick.get("title"), "approve_status": st,
            "approve_response": str(res)[:300] if st != 200 else "ok",
            "why": "first non-exploratory, script-ready, lowest effort, least jargon"}

    def _idea(self) -> dict:
        st, idea, _ = self.call("GET", f"/ideas/{self.ctx['idea_id']}")
        return idea if st == 200 else {}

    def s_script(self):
        t0 = time.monotonic()
        idea = self._idea()
        requested = None
        if not ((idea.get("script") or {}).get("scenes") or (idea.get("script") or {}).get("narrative")):
            # The pipeline scripts the strongest concepts first; this one needs
            # the creator's "write the script" action.
            requested = self.call("POST", f"/ideas/{self.ctx['idea_id']}/regenerate", {})[0]
        while time.monotonic() - t0 < self.args.script_limit:
            script = idea.get("script") or {}
            if script.get("scenes") or script.get("narrative"):
                break
            time.sleep(6)
            idea = self._idea()
        script = idea.get("script") or {}
        (self.out / "script.json").write_text(json.dumps(script, indent=2, default=str))
        j = self.judge_script(script)
        ok = (j["shape"] == "scenes" and j["scenes"] >= 4 and j["scenes_with_say_and_show"] == j["scenes"]
              and j["lines_over_35_words"] == 0 and not j["essay_phrases"])
        status = "PASS" if ok else ("PARTIAL" if j["spoken_words"] else "FAIL")
        if status == "PASS" and self.ctx.get("approve_pending"):
            self.call("PATCH", f"/ideas/{self.ctx['idea_id']}", {"status": "approved"})
        return status, {**j, "waited_s": round(time.monotonic() - t0, 1),
                        "script_requested_http": requested,
                        "script_state": script.get("_state") or script.get("state")}

    def s_creative_direction(self):
        idea = self._idea()
        script = idea.get("script") or {}
        have = {k: bool(idea.get(k)) for k in ("humor_mechanism", "twist", "visual_direction", "viewer_payoff")}
        scene_cues = sum(1 for s in script.get("scenes") or [] if s.get("humor_cue") or s.get("sound_cue"))
        status = "PASS" if all(have.values()) and scene_cues else ("PARTIAL" if any(have.values()) else "FAIL")
        return status, {**have, "scenes_with_humor_or_sound_cue": scene_cues,
                        "humor": idea.get("humor_mechanism"), "twist": idea.get("twist")}

    def s_packaging(self):
        idea = self._idea()
        pack = idea.get("packaging") or []
        thumbs_ok = [p for p in pack if isinstance(p.get("thumbnail"), dict)
                     and all(p["thumbnail"].get(k) for k in ("composition", "focal_point", "curiosity"))]
        caps = [t for t in (p.get("title", "") for p in pack) if re.search(r"[A-Z]{4,}|!!|\?\?", t)]
        status = "PASS" if len(pack) == 3 and len(thumbs_ok) == 3 and not caps else (
            "PARTIAL" if pack or idea.get("thumbnail_concept") else "FAIL")
        return status, {"options": len(pack), "complete_thumbnails": len(thumbs_ok),
                        "sensational_titles": caps, "packaging": pack[:3]}

    def s_claims(self):
        st, claims, _ = self.call("GET", f"/ideas/{self.ctx['idea_id']}/claims")
        items = (claims or {}).get("items") or (claims or {}).get("claims") or [] \
            if isinstance(claims, dict) else (claims or [])
        verdicts: dict[str, int] = {}
        for c in items:
            v = c.get("status") or c.get("verdict") or "unknown"
            verdicts[v] = verdicts.get(v, 0) + 1
        status = "PASS" if st == 200 and items else ("PARTIAL" if st == 200 else "FAIL")
        return status, {"http": st, "claims": len(items), "verdicts": verdicts}

    def s_recording(self):
        routes = [p for p in self.find("GET", "recording")
                  if "{idea_id}" in p or "{script_id}" in p]
        if not routes:
            return "UNAVAILABLE", {"searched": "GET routes containing 'recording'"}
        iid = self.ctx["idea_id"]
        script_id = (self._idea().get("script") or {}).get("id") or iid
        path = routes[0].replace("{idea_id}", iid).replace("{script_id}", script_id)
        st, rec, _ = self.call("GET", path)
        mark = None
        for p in self.find("POST", "recording"):
            mp = p.replace("{idea_id}", iid).replace("{script_id}", script_id)
            if "{" not in mp:
                mark = self.call("POST", mp, {"scene": 1, "status": "recorded", "note": "e2e"})[0]
                break
        return ("PASS" if st == 200 and mark == 200 else "PARTIAL" if st == 200 else "FAIL"), {
            "route": path, "http": st, "mark_recorded_http": mark,
            "scenes": len((rec or {}).get("scenes") or []) if isinstance(rec, dict) else None}

    def s_pdf(self):
        iid = self.ctx["idea_id"]
        out = {}
        paths = ["/ideas/{idea_id}/pdf"] + [p for p in self.find("GET", "pdf") + self.find("GET", "export")
                                           if "{idea_id}" in p and p != "/ideas/{idea_id}/pdf"]
        for p in paths:
            st, data, headers = self.c.call("GET", p.replace("{idea_id}", iid), raw=True, timeout=180)
            name = re.sub(r"[^a-z0-9]+", "-", p.lower()).strip("-") + ".pdf"
            ok = st == 200 and data[:4] == b"%PDF"
            if ok:
                (self.out / name).write_bytes(data)
            out[p] = {"http": st, "pdf": ok, "bytes": len(data),
                      "pages": len(re.findall(rb"/Type\s*/Page[^s]", data)) if ok else 0}
        main = out.get("/ideas/{idea_id}/pdf", {})
        separate = sum(1 for k, v in out.items() if v["pdf"] and k != "/ideas/{idea_id}/pdf")
        status = "PASS" if main.get("pdf") and separate >= 2 else ("PARTIAL" if main.get("pdf") else "FAIL")
        return status, {"exports": out, "separate_recording_and_editing_exports": separate}

    def s_archive(self):
        others = [i for i in self.ctx["concepts"] if i["id"] != self.ctx.get("idea_id")]
        if not others:
            return "SKIPPED", {"reason": "only one concept"}
        victim = others[-1]
        st, res, _ = self.call("PATCH", f"/ideas/{victim['id']}", {"status": "archived"})
        after = self._get_status(victim["id"])
        self.ctx["archived_id"] = victim["id"]
        return ("PASS" if st == 200 and after == "archived" else "FAIL"), {
            "idea_id": victim["id"], "http": st, "status_after": after}

    def _get_status(self, iid):
        st, idea, _ = self.call("GET", f"/ideas/{iid}")
        return (idea or {}).get("status") if st == 200 else None

    def s_again(self):
        run2 = self.start_research({"interest_id": self.ctx["interest_id"], "mode": "daily",
                                    "more": True})
        if not run2:
            return "FAIL", {"error": "no run started"}
        r = self.wait_run(run2, self.args.run_limit)
        new = self.ideas(run_id=run2)
        self.ctx["concepts_again"] = new
        (self.out / "concepts_again.json").write_text(json.dumps(new, indent=2, default=str))
        prev = [self.judge_concept(i)["premise"] for i in self.ctx["concepts"]]
        overlaps = [{"new": self.judge_concept(i)["title"],
                     "max_overlap": round(max((jaccard(self.judge_concept(i)["premise"], p) for p in prev),
                                              default=0), 2)} for i in new]
        repeats = [o for o in overlaps if o["max_overlap"] >= 0.5]
        status = "PASS" if new and not repeats else ("PARTIAL" if new else "FAIL")
        return status, {"run_id": run2, "status": r.get("status"), "waited_s": r.get("_waited"),
                        "new_concepts": len(new), "overlap_with_first_run": overlaps,
                        "no_new_reason": (r.get("result") or {}).get("no_new_reason")}

    def s_feedback(self):
        target = self.ctx["concepts"][0]["id"]
        st, res, _ = self.call("POST", f"/ideas/{target}/feedback",
                               {"reason": "too_generic", "note": "e2e: make it less technical"})
        # The Brain's creative memory is a separate, explicit store; its signal
        # route takes the channel in the body, not the path.
        sig = self.call("POST", "/creative-memory/signal",
                        {"channel_id": self.ctx["channel_id"], "idea_id": target,
                         "signal": "less_technical",
                         "note": "e2e: make it less technical"})[0]
        self.ctx["feedback_given"] = st == 200
        return ("PASS" if st == 200 and sig == 200 else "PARTIAL" if st == 200 else "FAIL"), {
            "feedback_http": st, "signal_http": sig}

    def s_adapt(self):
        cid = self.ctx["channel_id"]
        st, mem, _ = self.call("GET", f"/creative-memory?channel_id={cid}")
        blob = json.dumps(mem or {}).lower()
        remembered = "too_generic" in blob or "less_technical" in blob or "less technical" in blob
        evidence = {"memory_http": st, "feedback_in_memory": remembered}
        if self.args.adapt_run:
            run3 = self.start_research({"interest_id": self.ctx["interest_id"], "mode": "daily",
                                        "more": True, "feedback": ["too_generic"]})
            self.wait_run(run3, self.args.run_limit)
            before = [self.judge_concept(i)["jargon_rate"] for i in self.ctx["concepts"]]
            after = [self.judge_concept(i)["jargon_rate"] for i in self.ideas(run_id=run3)]
            evidence.update(jargon_before=round(sum(before) / max(1, len(before)), 3),
                            jargon_after=round(sum(after) / max(1, len(after)), 3) if after else None,
                            note="behavioural measurement; one run each is noisy, not a proof")
        return ("PASS" if remembered else "FAIL"), evidence

    def s_skills(self):
        listing = self.find("GET", "skill")
        propose = self.find("POST", "skill", "propos") + self.find("POST", "skill", "improv")
        if not listing:
            return "UNAVAILABLE", {"searched": "routes containing 'skill'"}
        st, body, _ = self.call("GET", listing[0]) if "{" not in listing[0] else (0, None, 0)
        skills = (body or {}).get("items") or (body or {}).get("skills") or [] if isinstance(body, dict) else []
        executed = [s for s in skills if (s.get("stats") or {}).get("executions") or s.get("executions")]
        return ("PASS" if skills and executed and propose else "PARTIAL" if skills else "FAIL"), {
            "route": listing[0], "skills": len(skills), "with_executions": len(executed),
            "proposal_routes": propose}

    def s_execution(self):
        st, ex, _ = self.call("GET", "/me/execution")
        blob = json.dumps(ex or {})
        keys = {k: (k in blob) for k in ("cpu", "memory", "gpu", "model", "elapsed", "remaining")}
        return ("PASS" if st == 200 and keys["model"] and keys["memory"] else "PARTIAL" if st == 200 else "FAIL"), {
            "http": st, "fields_present": keys}

    def s_recovery(self):
        run_id = self.start_research({"interest_id": self.ctx["interest_id"], "mode": "quick",
                                      "more": True})
        if not run_id:
            return "FAIL", {"error": "no run started"}
        time.sleep(3)
        p = self.call("POST", f"/me/research-runs/{run_id}/pause", {})[0]
        time.sleep(3)
        paused = self.run_status(run_id).get("status")
        r = self.call("POST", f"/me/research-runs/{run_id}/resume", {})[0]
        time.sleep(2)
        before_cancel = self.run_status(run_id).get("status")
        t0 = time.monotonic()
        c = self.call("POST", f"/me/research-runs/{run_id}/cancel", {})[0]
        final = self.wait_run(run_id, 90)
        stop_s = round(time.monotonic() - t0, 1)
        # "Refresh": a fresh read of the first run's concepts after everything else.
        persisted = len(self.ideas(run_id=self.ctx["run_id"])) if self.ctx.get("run_id") else None
        exercised = before_cancel not in TERMINAL
        ok = c == 200 and final.get("status") == "cancelled" and stop_s <= 60
        status = ("PASS" if ok and p == 200 and r == 200 and paused == "paused"
                  else "PARTIAL" if ok or not exercised else "FAIL")
        return status, {
            "pause_http": p, "status_while_paused": paused, "resume_http": r,
            "status_before_cancel": before_cancel, "cancel_exercised": exercised,
            "cancel_http": c, "final_status": final.get("status"), "cancel_to_stop_s": stop_s,
            "first_run_concepts_after_refresh": persisted}

    # --- report ------------------------------------------------------------
    def write(self) -> dict:
        counts: dict[str, int] = {}
        for s in self.steps:
            counts[s["status"]] = counts.get(s["status"], 0) + 1
        report = {"api": self.args.api, "device": self.args.device,
                  "simulated": self.args.device == "fake", "topic": self.args.topic,
                  "finished_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                  "summary": counts, "steps": self.steps}
        (self.out / "report.json").write_text(json.dumps(report, indent=2, default=str))
        md = [f"# Creator journey — {report['finished_at']}",
              f"API {self.args.api} · device {self.args.device}"
              + (" · **SIMULATED model output: creative quality not judged**" if report["simulated"] else ""),
              "", "| # | Step | Result | Seconds |", "|---|---|---|---|"]
        md += [f"| {s['n']} | {s['step']} | {s['status']} | {s.get('seconds', '')} |" for s in self.steps]
        md += ["", "Summary: " + ", ".join(f"{k} {v}" for k, v in sorted(counts.items()))]
        (self.out / "report.md").write_text("\n".join(md) + "\n")
        log(f"report: {self.out / 'report.md'}")
        return report


def _epoch(ts: str) -> float:
    import datetime as dt

    return dt.datetime.fromisoformat(str(ts).replace("Z", "+00:00")).timestamp()


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--api", required=True)
    ap.add_argument("--device", choices=["real", "fake", "none"], default="real",
                    help="real: start local/worker_client.py paired to this stack; "
                         "fake: SIMULATED device; none: a device is already serving this stack")
    ap.add_argument("--model", default="qwen2.5-coder:14b")
    ap.add_argument("--topic", default="Video editing")
    ap.add_argument("--channel-name", default="E2E · Breakthrough Pulse (test copy)")
    # Persona shape: a journey is only persona-specific if the channel's own
    # category, niches and audience promise differ, not just its name.
    ap.add_argument("--category", default="Science & Technology")
    ap.add_argument("--niches", default="technology")
    ap.add_argument("--persona-niche", default="Technology made entertaining")
    ap.add_argument("--audience", default="curious people who are not experts")
    ap.add_argument("--run-limit", type=float, default=900)
    ap.add_argument("--script-limit", type=float, default=600)
    ap.add_argument("--strategy-limit", type=float, default=240)
    ap.add_argument("--adapt-run", action="store_true",
                    help="run a third research after feedback and measure the change")
    ap.add_argument("--out", default=str(ROOT / "docs" / "screens" / "r4" / f"e2e-{time.strftime('%Y%m%d-%H%M%S')}"))
    ap.add_argument("--allow-shared", action="store_true")
    ap.add_argument("--session-env", default=None)
    args = ap.parse_args()
    shared = any(h in args.api for h in (":8000", "bpulse.dev")) or not re.search(r"127\.0\.0\.1|localhost", args.api)
    if shared and not (args.allow_shared and args.session_env):
        raise SystemExit("refusing a shared/production API without --allow-shared and --session-env")
    if shared:
        raise SystemExit("shared-stack mode needs owner authorisation per run; not enabled in this build")
    os.environ.setdefault("CLIPDESK_API_URL", args.api)
    report = Journey(args).run()
    print(json.dumps(report["summary"]))


if __name__ == "__main__":
    main()
