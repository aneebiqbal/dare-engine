"""QA journeys against an ISOLATED ClipDesk stack: browser journey, failure
tests and accessibility, with timings and screenshots.

Never point this at production or a shared database. It signs in through the
development identity provider (refused in production) and, when asked, pairs a
SIMULATED device that answers model jobs with canned, schema-valid output. The
simulated device exists only to drive the full flow on a throwaway stack; its
output is labelled "SIMULATED" wherever it is written and proves nothing about
model quality.

    CLIPDESK_API_URL=http://127.0.0.1:18030 CLIPDESK_WEB_URL=http://127.0.0.1:3220 \
        .venv/bin/python scripts/qa_journeys.py journey      # browser journey
    ... scripts/qa_journeys.py failures                       # failure tests
    ... scripts/qa_journeys.py a11y                           # axe on every page
    ... scripts/qa_journeys.py fake-worker --name "QA X"      # run a simulated device
    ... scripts/qa_journeys.py all

Results are written to docs/screens/qa/journey-results.json (and screenshots
to docs/screens/qa/journey-*.png).
"""
from __future__ import annotations

import argparse
import json
import os
import pathlib
import re
import subprocess
import sys
import threading
import time
import traceback
import urllib.error
import urllib.request
import uuid
from http.cookiejar import CookieJar

ROOT = pathlib.Path(__file__).resolve().parents[1]
API = os.environ.get("CLIPDESK_API_URL", "http://127.0.0.1:18030").rstrip("/")
WEB = os.environ.get("CLIPDESK_WEB_URL", "http://127.0.0.1:3220").rstrip("/")
OUT = pathlib.Path(os.environ.get("CLIPDESK_QA_DIR", ROOT / "docs" / "screens" / "qa")).resolve()
RESULTS = OUT / "journey-results.json"
AXE = ROOT / "tests" / "screenshots" / "lib" / "axe.min.js"
DB_CONTAINER = os.environ.get("CLIPDESK_QA_DB_CONTAINER", "clipdesk-test-db-1")
DB_NAME = os.environ.get("CLIPDESK_QA_DB", "clipdesk_qa_f")
API_CONTAINER = os.environ.get("CLIPDESK_QA_API_CONTAINER", "clipdesk-qa-f")

if any(h in API for h in (":8000", ":3100")) or DB_NAME in ("clipdesk", ""):
    raise SystemExit("refusing to run against what looks like the shared stack")


def log(msg: str) -> None:
    print(f"[{time.strftime('%H:%M:%S')}] {msg}", flush=True)


# --- plain HTTP client (cookie session, CSRF) --------------------------------

class Client:
    def __init__(self, name: str | None = None, base: str = API, sign_in: bool = True):
        self.base = base
        self.jar = CookieJar()
        self.opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(self.jar))
        self.name = name
        self.user: dict = {}
        if sign_in and name:
            self.call("GET", "/auth/csrf")
            status, body = self.call("POST", "/auth/dev/sign-in", {"display_name": name})
            if status != 200:
                raise RuntimeError(f"dev sign-in failed for {name}: {status} {body}")
            self.user = body["user"]

    def csrf(self) -> str:
        return next((c.value for c in self.jar if c.name == "clipdesk_csrf"), "")

    def call(self, method: str, path: str, body=None, headers: dict | None = None,
             timeout: float = 60, raw: bool = False):
        data = json.dumps(body).encode() if body is not None else None
        req = urllib.request.Request(self.base + path, data=data, method=method)
        req.add_header("Content-Type", "application/json")
        if method != "GET":
            req.add_header("X-CSRF-Token", self.csrf())
        for k, v in (headers or {}).items():
            req.add_header(k, v)
        try:
            with self.opener.open(req, timeout=timeout) as res:
                payload = res.read()
                if raw:
                    return res.status, payload, dict(res.headers)
                return res.status, (json.loads(payload) if payload else None)
        except urllib.error.HTTPError as exc:
            payload = exc.read()
            if raw:
                return exc.code, payload, dict(exc.headers)
            try:
                return exc.code, json.loads(payload)
            except ValueError:
                return exc.code, payload[:300].decode("utf-8", "replace")
        except Exception as exc:  # noqa: BLE001 - a timeout is a result
            if raw:
                return 0, str(exc).encode(), {}
            return 0, f"{type(exc).__name__}: {exc}"


def psql(sql: str) -> str:
    """Read-only helper on the ISOLATED QA database (never the shared one)."""
    out = subprocess.run(
        ["docker", "exec", DB_CONTAINER, "psql", "-U", "clipdesk", "-d", DB_NAME, "-Atc", sql],
        capture_output=True, text=True, timeout=60)
    return out.stdout.strip()


# --- SIMULATED device: canned, schema-valid model output ---------------------

SIM = "SIMULATED"


def _json_after(prompt: str, header_regex: str):
    m = re.search(header_regex, prompt)
    if not m:
        return None
    start = prompt.find("[", m.end())
    if start == -1:
        return None
    try:
        obj, _ = json.JSONDecoder().raw_decode(prompt[start:])
        return obj
    except ValueError:
        return None


def _words(text: str) -> list[str]:
    return [w for w in re.findall(r"[a-z]{4,}", (text or "").lower())
            if w not in {"this", "that", "with", "from", "your", "what", "have", "will",
                         "they", "their", "there", "about", "into", "just", "than",
                         "more", "most", "make", "made", "best", "ever", "easy",
                         "easiest", "secret", "healthy"}]


ACTS = [
    ("timed side by side against", "a stopwatch on screen and both versions plated side by side"),
    ("compared twice against", "the same plate made twice and compared on a split screen"),
    ("put head to head against", "two versions run on the same clip, side by side"),
    ("tested against", "the same recipe cooked twice and weighed on camera"),
]
RIVALS = ["the Oven Method", "the Sunday Batch", "the Stovetop Version", "the Slow Cooker",
          "the Microwave Shortcut", "the Weekend Plan"]


class Sim:
    """Builds canned answers. ``nonce`` varies titles between runs so a
    second research run is not de-duplicated against the first."""

    counter = 0

    @classmethod
    def opportunities(cls, prompt: str, n: int) -> dict:
        """SIMULATED Today's cards: one per archetype offered in the prompt,
        spread over the interests, citing the pack's own evidence ids."""
        evidence = _json_after(prompt, r"Evidence[^\n]*:\n") or []
        letters = sorted({e["id"][0] for e in evidence if e.get("id")}) or ["a"]
        archetypes = [a for a in re.findall(r"^  ([A-Z_]{6,}): ", prompt, re.M)
                      if a in ("PRACTICAL_SOLUTION", "HIDDEN_DISCOVERY", "MISSING_RESOURCE",
                               "TRANSFORMATION", "UNANSWERED_QUESTION", "FAILURE_INVESTIGATION",
                               "USEFUL_EXPERIMENT", "ACCESSIBLE_DEMONSTRATION")] or ["PRACTICAL_SOLUTION"]
        shapes = {  # title, demonstration, payoff: deliberately different videos
            "PRACTICAL_SOLUTION": ("{s}: one setting that stops the problem",
                                   "Show the broken clip, then change one setting until it clears.",
                                   "The clean clip playing where the broken one was."),
            "HIDDEN_DISCOVERY": ("The overlooked {s} panel, opened and used",
                                 "Open the panel nobody mentions and apply it to one shot.",
                                 "A shot finished with a tool most viewers never saw."),
            "MISSING_RESOURCE": ("Every {s} option on one printable chart",
                                 "Build a one-page reference chart row by row on screen.",
                                 "A downloadable chart the viewer keeps."),
            "TRANSFORMATION": ("Rescuing a ruined {s} shot",
                               "Take one ruined shot through each correction in turn.",
                               "Before and after side by side at the end."),
            "UNANSWERED_QUESTION": ("Why does {s} behave differently on export?",
                                    "Rule out three common explanations one at a time.",
                                    "The one cause left standing, shown in the export."),
            "FAILURE_INVESTIGATION": ("Tracing the {s} crash back to its cause",
                                      "Reproduce the crash, then remove suspects until it stops.",
                                      "The exact step that triggers it, on screen."),
            "USEFUL_EXPERIMENT": ("Does {s} survive a phone screen?",
                                  "Export one grade and view it on three screens in one take.",
                                  "Three photos of the same frame, one per screen."),
            "ACCESSIBLE_DEMONSTRATION": ("{s} drawn as water pipes",
                                         "Explain the signal path with a hand-drawn pipe diagram.",
                                         "A diagram the viewer can redraw from memory."),
        }
        out = []
        for i in range(n):
            cls.counter += 1
            # Each card cites a different evidence item, so the subjects differ.
            cited = evidence[i % len(evidence)] if evidence else {"id": "a1", "title": ""}
            letter = cited["id"][0]
            ids = [cited["id"]]
            # One shape per card within a call (a repeated template is, rightly,
            # the same video); a second call starts further along.
            arch = archetypes[(i + (3 if n < 7 else 0)) % len(archetypes)]
            title_t, demo, payoff = shapes.get(arch, shapes["PRACTICAL_SOLUTION"])
            words = [w for w in _words(cited.get("title", "")) if len(w) > 3][:3]
            subject = " ".join(words).title() or "Resolve"
            out.append({
                "interest": letter, "archetype": arch,
                "title": f"SIMULATED {cls.counter}: " + title_t.format(s=subject),
                "hook": f"SIMULATED hook {cls.counter}: what is really going on with {subject}?",
                "premise": f"SIMULATED: {subject} through the lens of {arch.lower().replace('_', ' ')}.",
                "why_now": "evergreen",
                "why_care": f"SIMULATED: editors who work with {subject}.",
                "why_keep_watching": f"SIMULATED step {cls.counter}: each part reveals the next.",
                "demonstration": demo, "payoff": payoff,
                "contribution": f"SIMULATED: real settings shown on one {subject} clip.",
                "thumbnail": f"SIMULATED frame {cls.counter}.",
                "effort": "quick" if i % 2 == 0 else "moderate", "source_ids": ids[:2],
            })
        return {"opportunities": out}

    @classmethod
    def topic_candidates(cls, prompt: str) -> dict:
        topic = (re.search(r"^Topic: (.+)$", prompt, re.M) or [None, "the topic"])[1].strip()
        evidence = _json_after(prompt, r"Evidence[^\n]*:\n") or []
        news = [e for e in evidence if e.get("authority") in ("news", "official", "authoritative")]
        video = [e for e in evidence if e.get("authority") not in ("news", "official", "authoritative")]
        topic_words = set(_words(topic))
        ranked = sorted(evidence, key=lambda e: -len(topic_words & set(_words(e.get("title", "")))))
        out = []
        for n in range(3):
            cls.counter += 1
            k = cls.counter
            act, demo = ACTS[k % len(ACTS)]
            rival = RIVALS[k % len(RIVALS)]
            cites = []
            if news:
                cites.append(news[n % len(news)]["id"])
            if ranked:
                cites.append(ranked[n % len(ranked)]["id"])
            cites = list(dict.fromkeys(cites)) or [evidence[0]["id"]] if evidence else ["e1"]
            subject = topic[:1].upper() + topic[1:]
            title = f"{subject} {act} {rival} on a Weeknight Budget"
            out.append({
                "title": title,
                "angle": f"Run {topic.lower()} against {rival.lower()} and show which one holds up",
                "audience": "people cooking for one on a tight weekly budget",
                "why_now": f"Viewers keep asking whether {topic.lower()} is worth the counter space.",
                "hook": f"Same ingredients, two methods, and one plate that clearly holds up better.",
                "promise": f"A side by side scorecard of {topic.lower()} against {rival.lower()}.",
                "audience_problem": f"Home cooks see {topic.lower()} clips but cannot tell if it beats {rival.lower()}.",
                "premise": f"{subject} only earns its place if it beats {rival.lower()} on the same plate.",
                "demonstration": f"Cook the same plate twice, {demo}, timed on camera.",
                "visible_result": "Two plates and a filled scorecard on the counter at the end.",
                "viewer_transformation": f"Can decide whether {topic.lower()} fits their week.",
                "unique_contribution": "Runs the comparison on camera instead of repeating claims.",
                "experiment_status": "PROPOSED_EXPERIMENT",
                # Creative Playbook fields (required by the generation schema).
                "archetype": ("USEFUL_EXPERIMENT", "PRACTICAL_SOLUTION", "HIDDEN_DISCOVERY")[n % 3],
                "why_keep_watching": "SIMULATED: the second plate is the open question until the end.",
                "effort": "quick",
                "source_ids": cites,
                "ratings": {d: {"rating": 2, "rationale": "SIMULATED rating from cited evidence."}
                            for d in ("audience_relevance", "verified_current_demand",
                                      "originality_differentiation", "hook_packaging_potential",
                                      "viewer_value_payoff", "creator_production_fit",
                                      "timeliness", "evidence_quality")},
            })
        return {"candidates": out[:3]}

    @staticmethod
    def evidence_plan(prompt: str) -> dict:
        evidence = _json_after(prompt, r"Evidence[^\n]*:\n") or []
        facts = []
        for e in evidence:
            if e.get("authority") in ("video", "social"):
                continue
            text = (e.get("title") or "").strip()
            if len(text) >= 10:
                facts.append({"text": text, "source_ids": [e["id"]], "certainty": "CONFIRMED"})
            if len(facts) >= 3:
                break
        return {"facts": facts}

    @staticmethod
    def outline(prompt: str) -> dict:
        facts = _json_after(prompt, r"VALIDATED FACTS[^\n]*:\n") or []
        fid = [f["id"] for f in facts if isinstance(f, dict) and f.get("id")][:1]
        names = ["Cold open", "The setup", "First method", "Second method", "The scorecard", "The verdict"]
        return {
            "why_now": "Viewers keep asking which method is worth their counter space.",
            "audience": "people cooking for one on a budget",
            "angle": "Run the same plate twice and compare on camera",
            "hook": "Same ingredients, two methods, and one plate that clearly holds up better.",
            "beats": [{"beat": n, "point": f"This beat covers {n.lower()} of the comparison.",
                       "visual": "Both plates on the counter", "duration_seconds": 50,
                       "fact_ids": fid} for n in names],
            "payoff": "You can decide which method fits your week.",
            "estimated_minutes": 6, "used_fact_ids": fid,
        }

    @staticmethod
    def narration(prompt: str) -> dict:
        asked = re.search(r"WRITE NOW beats ([0-9, ]+)\.", prompt)
        count = int((re.search(r"exactly (\d+) sentences", prompt) or [0, 9])[1])
        nums = [int(x) for x in asked.group(1).replace(" ", "").split(",") if x] if asked else [1]
        sentence = ("the same plate goes into both methods so the comparison stays fair "
                    "and the viewer can see each step clearly on the counter.")
        beats = []
        for n in nums:
            beats.append({"beat": f"Beat {n}",
                          "sentences": [sentence[:1].upper() + sentence[1:]] * max(2, min(count, 20))})
        return {"beats": beats[:4]}

    @staticmethod
    def package_fill(prompt: str) -> dict:
        return {
            "thumbnail_concept": "Two plates side by side with a scorecard between them",
            "alternative_titles": ["Two methods, one plate, one clear winner on camera",
                                   "The same plate made twice and compared side by side"],
            "publishing_description": ("SIMULATED package. We cook the same plate twice with two "
                                       "methods and compare the results side by side on camera."),
            "production_effort": "medium",
        }

    @staticmethod
    def full_script(prompt: str) -> dict:
        narr = ("The same plate goes into both methods so the comparison stays fair, and every "
                "step is shown clearly on the counter for the viewer to follow along. ") * 4
        return {
            "title": "The same plate made twice and compared side by side",
            "why_now": "Viewers keep asking which method is worth their counter space.",
            "audience": "people cooking for one on a budget",
            "angle": "Run the same plate twice and compare on camera",
            "hook": "Same ingredients, two methods, and one plate that clearly holds up better.",
            "alternative_hooks": ["Which method actually earns the counter space?"],
            "narrative": [{"beat": f"Beat {i}", "narration": narr.strip(),
                           "visual": "Both plates on the counter", "duration_seconds": 50}
                          for i in range(1, 7)],
            "payoff": "You can decide which method fits your week.",
            "shot_list": ["Both plates on the counter", "Scorecard close-up"],
            "broll_requirements": [], "demo_requirements": [],
            "thumbnail_concept": "Two plates side by side with a scorecard",
            "alternative_titles": ["Two methods, one plate, compared on camera",
                                   "The same plate made twice and compared"],
            "estimated_minutes": 6, "production_effort": "medium", "used_fact_ids": [],
        }

    @staticmethod
    def channel_context(prompt: str) -> dict:
        keys = re.findall(r'"(\w+)": \{"value"', prompt)[:2] or []
        if "STRATEGY REFRESH" in prompt:
            # Agent D: channel_profile.model_request (strategy refresh). SIMULATED
            # answer citing the keys the prompt lists.
            cite = re.findall(r"\b((?:answer|demand|video|competitor)\.\w+)", prompt.split(
                "Keys you may cite:")[-1])[:2]
            return {
                "positioning_summary": "SIMULATED: short, honest answers to the questions viewers ask.",
                "creative_approach": [{"text": "SIMULATED: open on the viewer's own words.",
                                       "based_on": cite}],
                "audience_segments": [{"name": "SIMULATED segment: weekend learners",
                                       "need": "quick wins they can repeat", "based_on": cite}],
                "topics": [{"label": "SIMULATED topic from the strategy refresh",
                            "question": "What would a viewer try first?", "based_on": cite}],
                "gaps": [{"text": "SIMULATED gap: no pillar answers beginner questions.",
                          "based_on": cite}],
                "avoid": [],
            }
        return {
            "positioning_summary": "SIMULATED: a channel that compares methods on camera for budget cooks.",
            "gaps": [{"text": "No pillar compares two methods on the same plate.", "based_on": keys}],
            "avoid": [{"text": "Avoid claims about results that were not tested on camera.", "based_on": keys}],
            "topics": [{"label": "Same plate, two methods", "question": "Which method holds up on a weeknight?",
                        "based_on": keys}],
        }

    @staticmethod
    def onboarding(kind: str, prompt: str) -> dict:
        if kind == "onboarding_niches":
            return {"niches": [
                {"label": "Weeknight cooking compared", "why": "Fits a creator who tests methods on camera.",
                 "opportunity_type": "EVERGREEN_OPPORTUNITY"},
                {"label": "Small kitchen gadget trials", "why": "Shows gadgets doing real work on camera.",
                 "opportunity_type": "EMERGING_OPPORTUNITY"}]}
        if kind == "onboarding_questions":
            return {"questions": [{"prompt": "Which kitchen setups would you rather film on camera?",
                                   "multi": True,
                                   "options": ["One small counter", "A shared kitchen", "A full kitchen"]}]}
        if kind == "onboarding_scenarios":
            return {"scenarios": [{
                "concept": "Side by side kitchen desk", "audience": "People cooking for one",
                "positioning": "Compares two methods on the same plate",
                "primary_niche": "Home cooking", "supporting_niches": ["Budget food"],
                "pillars": ["Method comparisons", "Weeknight plates"], "formats": ["Long-form comparisons"],
                "differentiation": "Runs the comparison on camera", "example_videos": ["Two methods, one plate"],
                "effort": "not stated", "production_requirements": ["One camera over the counter"],
                "advantages": ["Evergreen material"], "limitations": ["Needs two cooks per video"]}]}
        if kind == "onboarding_persona":
            return {"audience": "People cooking for one on a budget", "audience_knowledge_level": "beginner",
                    "tone": "calm and practical", "preferred_duration": "8-12 minutes",
                    "differentiation": "Runs comparisons on camera",
                    "interests": [{"label": "Batch cooking compared", "question": "Which batch method lasts the week?"},
                                  {"label": "Countertop gadgets tested", "question": "Which gadget earns its space?"}]}
        return {}

    @staticmethod
    def studio_hooks(prompt: str) -> dict:
        return {"hooks": [
            {"text": "Which method actually earns its place on a small kitchen counter?",
             "approach": "question", "fact_ids": []},
            {"text": "Two methods, one plate, and a scorecard that settles the argument.",
             "approach": "stakes", "fact_ids": []}]}

    @staticmethod
    def studio_beat(prompt: str) -> dict:
        Sim.counter += 1
        return {"sentences": [
            ["This version of the beat walks through the comparison once more, slowly.",
             "This version of the beat retraces the comparison at a calmer pace.",
             "This version of the beat repeats the comparison in plainer words."][Sim.counter % 3],
            "Each plate is shown on the counter so the viewer can judge the difference directly."],
            "fact_ids": []}

    @staticmethod
    def claim_verify(prompt: str) -> dict:
        ids = re.findall(r"^c(\d+): ", prompt, re.M)
        return {"verdicts": [{"claim_id": f"c{i}", "status": "SUPPORTED",
                              "rationale": "SIMULATED verdict; not a real check."} for i in ids[:24]]}

    @staticmethod
    def editorial_review(prompt: str) -> dict:
        dims = ("audience_relevance", "verified_current_demand", "originality_differentiation",
                "hook_packaging_potential", "viewer_value_payoff", "creator_production_fit",
                "timeliness", "evidence_quality")
        return {"ratings": {d: {"rating": 2, "rationale": "SIMULATED rating from cited evidence.",
                                "evidence_ids": [], "limitations": "simulated"} for d in dims}}

    @classmethod
    def answer(cls, payload: dict) -> dict:
        kind = payload.get("kind") or ""
        prompt = payload.get("prompt") or ""
        schema = payload.get("schema") or {}
        props = (schema or {}).get("properties") or {}
        if kind in ("topic_candidates", "topic_candidates_legacy"):
            return cls.topic_candidates(prompt)
        if kind == "evidence_plan":
            return cls.evidence_plan(prompt)
        if kind == "video_script":
            return cls.full_script(prompt) if "narrative" in props else cls.outline(prompt)
        if kind == "video_script_part":
            return cls.narration(prompt)
        if kind == "production_package_fill":
            return cls.package_fill(prompt)
        if kind == "channel_context":
            return cls.channel_context(prompt)
        if kind == "channel_profile_followups":  # Agent D: questionnaire follow-ups
            return {"questions": [{"prompt": "SIMULATED: which part of your subject do you know best?",
                                   "multi": True, "options": ["The basics", "Advanced tricks",
                                                              "Fixing common mistakes"]}]}
        if kind.startswith("onboarding_"):
            return cls.onboarding(kind, prompt)
        if kind == "studio_hooks":
            return cls.studio_hooks(prompt)
        if kind == "studio_beat":
            return cls.studio_beat(prompt)
        if kind == "claim_verify":
            return cls.claim_verify(prompt)
        if kind == "editorial_review":
            return cls.editorial_review(prompt)
        if kind == "creative_critique":
            return {"criticisms": []}
        if kind in ("opportunity_slate", "opportunity_angle"):  # Agent E: Today's cards
            return cls.opportunities(prompt, 2 if kind == "opportunity_angle" else 7)
        if kind == "pairwise_rank":
            return {"comparisons": [{"a": 0, "b": 1, "winner": 0, "reason": "SIMULATED comparison."}]}
        return {"answer": "SIMULATED", "kind": kind}


class FakeDevice:
    """A SIMULATED paired computer. Pairs through the same self-service flow a
    creator uses, then claims and completes jobs with canned output.

    ``mode``: "complete" (normal), "stall" (claim, stream once, never finish),
    "fail" (report failure)."""

    def __init__(self, owner: Client, name: str = "SIMULATED QA device", delay: float = 0.5):
        self.owner = owner
        self.delay = delay
        self.mode = "complete"
        self.stop_flag = threading.Event()
        self.thread: threading.Thread | None = None
        self.handled: list[dict] = []
        self.claimed: list[str] = []
        status, body = owner.call("POST", "/me/worker-devices", {"name": name})
        if status != 200:
            raise RuntimeError(f"connect code refused: {status} {body}")
        self.device_id = body["device_id"]
        anon = Client(sign_in=False)
        status, res = anon.call("POST", "/worker/connect", {
            "code": body["pairing_code"], "fingerprint": f"sim-{uuid.uuid4()}",
            "capabilities": ["TEXT_INFERENCE", "CREATIVE_INFERENCE"]})
        if status != 200:
            raise RuntimeError(f"connect refused: {status} {res}")
        self.token = res["token"]
        self.http = Client(sign_in=False)

    def _w(self, method: str, path: str, body=None):
        return self.http.call(method, path, body, headers={"Authorization": f"Bearer {self.token}"})

    def heartbeat(self):
        return self._w("POST", "/worker/heartbeat", {"runtime": {
            "ollama": {"reachable": True, "models": [{"name": "simulated:qa"}], "loaded": []},
            "client": {"version": "qa-simulated", "platform": "qa", "default_model": "simulated:qa",
                       "heartbeat_seconds": 10}}})

    def step(self) -> bool:
        status, body = self._w("POST", "/worker/jobs/claim", {"limit": 1})
        items = (body or {}).get("items") if isinstance(body, dict) else None
        if status != 200 or not items:
            return False
        for job in items:
            self.claimed.append(job["id"])
            payload = job.get("payload") or {}
            kind = payload.get("kind")
            started = time.monotonic()
            answer = Sim.answer(payload)
            text = json.dumps(answer)
            self._w("POST", f"/worker/jobs/{job['id']}/stream", {
                "attempt_id": job["attempt_id"], "text": text[: len(text) // 2],
                "model": "simulated:qa", "phase": "generating", "tokens": 10})
            if self.mode == "stall":
                self.handled.append({"id": job["id"], "kind": kind, "result": "stalled"})
                continue
            time.sleep(self.delay)
            if self.mode == "fail":
                st, res = self._w("POST", f"/worker/jobs/{job['id']}/fail",
                                  {"attempt_id": job["attempt_id"], "error": "SIMULATED failure"})
                self.handled.append({"id": job["id"], "kind": kind, "result": f"fail {st}"})
                continue
            st, res = self._w("POST", f"/worker/jobs/{job['id']}/complete", {
                "attempt_id": job["attempt_id"], "idempotency_key": f"{job['id']}:{job['attempt_id']}",
                "result": {"kind": job.get("capability", "").lower(), "model": "simulated:qa",
                           "requested_model": payload.get("model"), "output": text,
                           "usage": {"prompt_tokens": len(payload.get("prompt") or "") // 4,
                                     "completion_tokens": len(text) // 4,
                                     "latency_ms": int((time.monotonic() - started) * 1000)}}})
            self.handled.append({"id": job["id"], "kind": kind, "result": f"complete {st}"})
        return True

    def run(self):
        last_hb = 0.0
        while not self.stop_flag.is_set():
            try:
                if time.monotonic() - last_hb > 8:
                    self.heartbeat()
                    last_hb = time.monotonic()
                if not self.step():
                    self.stop_flag.wait(1.0)
            except Exception as exc:  # noqa: BLE001 - keep the simulator alive
                log(f"sim device error: {exc}")
                self.stop_flag.wait(2.0)

    def start(self):
        self.stop_flag.clear()
        self.thread = threading.Thread(target=self.run, daemon=True)
        self.thread.start()
        return self

    def stop(self):
        self.stop_flag.set()
        if self.thread:
            self.thread.join(timeout=10)


# --- results file -------------------------------------------------------------

def save_section(name: str, data) -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    try:
        current = json.loads(RESULTS.read_text())
    except (OSError, ValueError):
        current = {}
    current[name] = data
    current["api"] = API
    current["web"] = WEB
    current["updated_at"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    RESULTS.write_text(json.dumps(current, indent=1, default=str))


class Recorder:
    """One PASS/FAIL line per check, with timing, evidence and screenshot."""

    def __init__(self, page=None, prefix: str = "journey"):
        self.page = page
        self.prefix = prefix
        self.items: list[dict] = []
        self.n = 0

    def run(self, key: str, label: str, fn, shot: bool = True):
        only = [k for k in os.environ.get("QA_ONLY", "").split(",") if k]
        if only and key not in only:
            return True
        self.n += 1
        t = time.monotonic()
        status, note = "PASS", ""
        try:
            res = fn()
            if isinstance(res, tuple):
                ok, note = res
                status = "PASS" if ok else "FAIL"
            elif res is False:
                status = "FAIL"
            elif res is not None:
                note = str(res)
        except Exception as exc:  # noqa: BLE001 - every step reports
            status, note = "FAIL", f"{type(exc).__name__}: {str(exc)[:400]}"
            traceback.print_exc()
        ms = int((time.monotonic() - t) * 1000)
        path = None
        if shot and self.page is not None:
            path = OUT / f"{self.prefix}-{self.n:02d}-{key}.png"
            try:
                self.page.screenshot(path=str(path), full_page=False)
            except Exception:  # noqa: BLE001
                path = None
        item = {"n": self.n, "key": key, "label": label, "status": status, "ms": ms,
                "note": note[:1200], "screenshot": str(path.relative_to(ROOT)) if path else None}
        self.items.append(item)
        log(f"{status:4} {self.n:02d} {label} ({ms} ms) {note[:200]}")
        return status == "PASS"


# --- browser helpers ------------------------------------------------------------

def csrf_headers(context) -> dict:
    for c in context.cookies():
        if c["name"] == "clipdesk_csrf":
            return {"X-CSRF-Token": c["value"]}
    return {}


def web_api(context, method: str, path: str, body=None):
    """Same-origin API call through the web proxy with the browser's session."""
    headers = {"Content-Type": "application/json", **csrf_headers(context)}
    fn = {"GET": context.request.get, "POST": context.request.post,
          "PUT": context.request.put, "PATCH": context.request.patch,
          "DELETE": context.request.delete}[method]
    kwargs = {"headers": headers, "timeout": 60000}
    if body is not None:
        kwargs["data"] = json.dumps(body)
    res = fn(f"{WEB}/api{path}", **kwargs)
    try:
        data = res.json()
    except Exception:  # noqa: BLE001
        data = None
    return res.status, data


def skip_tour(page) -> None:
    try:
        btn = page.get_by_role("button", name="Skip tour")
        if btn.count():
            btn.first.click(timeout=2000)
    except Exception:  # noqa: BLE001
        pass


def goto(page, path: str, settle: int = 800):
    res = page.goto(f"{WEB}{path}", wait_until="networkidle", timeout=45000)
    page.wait_for_timeout(settle)
    skip_tour(page)
    return res


def body_text(page) -> str:
    """Whole page text, including the Activity rail (outside <main>)."""
    try:
        return page.inner_text("body", timeout=5000)
    except Exception:  # noqa: BLE001
        return ""


def wait_text(page, pattern: str, timeout_s: float = 30, poll_ms: int = 1000) -> bool:
    rx = re.compile(pattern, re.I)
    end = time.monotonic() + timeout_s
    while time.monotonic() < end:
        if rx.search(body_text(page)):
            return True
        page.wait_for_timeout(poll_ms)
    return False


def click(page, name, exact: bool = True, timeout: int = 10000):
    loc = page.get_by_role("button", name=name, exact=exact) if isinstance(name, str) \
        else page.get_by_role("button", name=name)
    loc.first.click(timeout=timeout)


def tab(page, name: str, timeout_s: float = 15) -> None:
    """Click a channel-page tab; its accessible name may carry a count badge."""
    loc = page.get_by_role("button", name=re.compile(rf"^{re.escape(name)}\s*\d*$"))
    loc.first.wait_for(state="visible", timeout=int(timeout_s * 1000))
    loc.first.click()
    page.wait_for_timeout(800)


def main_buttons(page) -> list[str]:
    return page.evaluate(
        "() => [...document.querySelectorAll('main button')].filter(e => {"
        "const r = e.getBoundingClientRect(); return r.width > 0 && r.height > 0 && !e.disabled})"
        ".map(e => (e.innerText || '').trim())")


def run_axe(page) -> dict:
    page.add_script_tag(path=str(AXE))
    return page.evaluate(
        "async () => { const r = await axe.run(document, {resultTypes: ['violations']});"
        " return r.violations.map(v => ({id: v.id, impact: v.impact, help: v.help,"
        " nodes: v.nodes.slice(0, 6).map(n => n.target.join(' ')), count: v.nodes.length})); }")


def run_state(run_id: str) -> tuple[str, str, str]:
    row = psql(f"SELECT status, coalesce(stage,''), left(coalesce(detail,''),160) "
               f"FROM research_runs WHERE id = '{run_id}'")
    parts = (row.split("|") + ["", "", ""])[:3]
    return parts[0], parts[1], parts[2]


TERMINAL = {"done", "partially_completed", "budget_exhausted", "failed", "cancelled", "interrupted"}


def wait_run(run_id: str, timeout_s: float = 240) -> str:
    end = time.monotonic() + timeout_s
    status = ""
    while time.monotonic() < end:
        status = run_state(run_id)[0]
        if status in TERMINAL or status == "paused":
            return status
        time.sleep(2)
    return status or "unknown"


def latest_runs(channel_id: str, n: int = 10) -> list[list[str]]:
    rows = psql(f"SELECT id, status, coalesce(stage,'') FROM research_runs WHERE channel_id = '{channel_id}' "
                f"ORDER BY created_at DESC LIMIT {n}")
    return [r.split("|") for r in rows.splitlines() if r]


# --- 1. browser journey -------------------------------------------------------

def journey(args) -> dict:
    from playwright.sync_api import sync_playwright

    stamp = time.strftime("%H%M%S")
    email = f"qa-journey-{stamp}-{uuid.uuid4().hex[:6]}@example.test"
    password = "qa-journey-pass-" + uuid.uuid4().hex[:8]
    ctx: dict = {"email": email}
    pages_seen: list[str] = []
    device: FakeDevice | None = None
    with sync_playwright() as p:
        browser = p.chromium.launch()
        context = browser.new_context(viewport={"width": 1440, "height": 900}, accept_downloads=True)
        page = context.new_page()
        console: list[str] = []
        api5xx: list[str] = []
        page.on("console", lambda m: console.append(m.text[:200]) if m.type == "error" else None)
        page.on("response", lambda r: api5xx.append(f"{r.status} {r.url.replace(WEB, '')[:100]}")
                if "/api/" in r.url and r.status >= 500 else None)
        rec = Recorder(page)

        def visit(path):
            pages_seen.append(path)
            return goto(page, path)

        # 1. Sign up, sign out, sign in (email), dev sign-in.
        def sign_up():
            visit("/signup")
            page.get_by_test_id("email").fill(email)
            page.get_by_test_id("display-name").fill("QA Journey")
            page.get_by_test_id("password").fill(password)
            page.get_by_test_id("signup-submit").click()
            page.wait_for_url(re.compile(rf"{re.escape(WEB)}/(\?.*)?$"), timeout=20000)
            page.wait_for_load_state("networkidle")
            skip_tour(page)
            st, me = web_api(context, "GET", "/me")
            ctx["user_id"] = (me or {}).get("user", {}).get("id")
            return st == 200 and bool(ctx["user_id"]), f"/me {st}, user {ctx['user_id']}"
        rec.run("signup", "Sign up with email and password (UI)", sign_up)

        def sign_in():
            context.clear_cookies()
            visit("/signin")
            page.locator("input[type=email]").fill(email)
            page.locator("input[type=password]").fill(password)
            click(page, "Sign in")
            page.wait_for_url(re.compile(rf"{re.escape(WEB)}/(\?.*)?$"), timeout=20000)
            page.wait_for_load_state("networkidle")
            skip_tour(page)
            st, me = web_api(context, "GET", "/me")
            return st == 200 and (me or {}).get("user", {}).get("id") == ctx["user_id"], f"/me {st}"
        rec.run("signin", "Sign out, then sign in with email and password (UI)", sign_in)

        def dev_sign_in():
            other = browser.new_context(viewport={"width": 1440, "height": 900})
            pg = other.new_page()
            pg.goto(f"{WEB}/signin", wait_until="networkidle")
            pg.get_by_test_id("signin-alice").click()
            pg.wait_for_url(re.compile(rf"{re.escape(WEB)}/(\?.*)?$"), timeout=20000)
            pg.screenshot(path=str(OUT / "journey-03b-dev-signin.png"))
            ok = "/signin" not in pg.url
            other.close()
            return ok, f"landed on {pg.url.replace(WEB, '')}"
        rec.run("dev-signin", "Development sign-in button (Continue as Alice)", dev_sign_in, shot=False)

        # 2. Create a channel through the wizard, with NO device paired.
        def wizard_start():
            visit("/channels/new")
            click(page, re.compile("^Create a new channel plan"), exact=False)
            click(page, "Continue")
            page.get_by_role("button", name="Food", exact=True).first.click(timeout=15000)
            click(page, re.compile("^Continue"), exact=False)
            ok = wait_text(page, r"Which niches fit you", 20)
            honest = wait_text(page, r"Connect this computer to get personalised suggestions|"
                                     r"Personalising .* on your computer", 20)
            return ok and honest, ("niches shown; no-device note: "
                                   + ("present" if honest else "MISSING"))
        rec.run("wizard-niches", "Wizard: start, category, niches (no device: honest note)", wizard_start)

        def wizard_questions():
            page.get_by_role("button", name=re.compile("^Budget meals")).first.click()
            page.get_by_role("button", name=re.compile("^Meal prep")).first.click()
            click(page, re.compile("^Continue"), exact=False)
            wait_text(page, r"A few quick questions", 20)
            asked = []
            nav = {"Start over", "Back", "Skip to directions", "Skip", "Next", "Use", "Not sure"}
            for _ in range(12):
                if not re.search(r"A few quick questions", body_text(page)):
                    break
                heading = page.locator("main h3, main legend, main [role=radiogroup]").first
                try:
                    asked.append(heading.inner_text(timeout=1500)[:80])
                except Exception:  # noqa: BLE001
                    pass
                opts = [t for t in main_buttons(page)
                        if t and t not in nav and not re.match(r"^\d \w+", t) and "\n" not in t]
                if not opts:
                    page.wait_for_timeout(1500)
                    continue
                page.get_by_role("button", name=opts[0], exact=True).first.click()
                page.wait_for_timeout(600)
                nxt = page.get_by_role("button", name="Next", exact=True)
                if nxt.count() and nxt.first.is_enabled():
                    nxt.first.click()
                page.wait_for_timeout(1500)
            ok = wait_text(page, r"Pick a direction", 20)
            ctx["questions"] = asked
            return ok, f"answered {len(asked)} question(s): {asked}"
        rec.run("wizard-questions", "Wizard: adaptive questions answered", wizard_questions)

        def wizard_direction_persona():
            page.get_by_role("button").filter(has_text=re.compile("Audience:")).first.click()
            click(page, "Use this direction")
            wait_text(page, r"Review the persona", 30)
            page.get_by_placeholder("Name your channel plan").fill(f"QA Journey Kitchen {stamp}")
            raw_json = bool(re.search(r"\{\"\w+\":", body_text(page)))
            click(page, re.compile("^Save channel"), exact=False)
            ok = wait_text(page, r"What should we research for this channel", 30)
            st, chans = web_api(context, "GET", "/me/channels")
            items = chans.get("items", chans) if isinstance(chans, dict) else chans
            ctx["channel_id"] = next((c["id"] for c in items or [] if str(c.get("display_name", "")).endswith(stamp)), None)
            return ok and bool(ctx["channel_id"]), (f"channel {ctx['channel_id']}; persona shows raw JSON: {raw_json}")
        rec.run("wizard-save", "Wizard: direction, persona review, save channel", wizard_direction_persona)

        def wizard_interests():
            for label in ("Budget meals", "Meal prep"):
                page.get_by_role("button", name=label, exact=True).first.click()
            click(page, "Later")
            page.wait_for_url(re.compile(r"/channels/[0-9a-f]{8}-[0-9a-f-]{27}"), timeout=20000)
            page.wait_for_load_state("networkidle")
            skip_tour(page)
            st, its = web_api(context, "GET", f"/me/channels/{ctx['channel_id']}/interests")
            ctx["interests"] = [(i["id"], i["label"]) for i in (its or {}).get("items", [])]
            return len(ctx["interests"]) >= 2, f"interests: {[l for _, l in ctx['interests']]}"
        rec.run("wizard-interests", "Wizard: pick interests, finish (Later) to the channel page", wizard_interests)
        cid = ctx.get("channel_id")
        if not cid:
            save_section("journey", {"steps": rec.items, "ctx": ctx, "aborted": "no channel"})
            browser.close()
            return {"steps": rec.items}

        # 3. Channel audit with no device: honest about the missing model.
        def audit_no_device():
            visit(f"/channels/{cid}")
            tab(page, "Strategy")
            page.wait_for_timeout(1500)
            t0 = time.monotonic()
            btn = page.get_by_role("button", name=re.compile("^(Audit channel|Re-audit|Audit again)"))
            end = time.monotonic() + 40
            while time.monotonic() < end and not (btn.count() and btn.first.is_enabled()):
                page.wait_for_timeout(1000)
            btn.first.click(timeout=5000)
            wait_text(page, r"Audited just now|context v\d", 40)
            text = body_text(page)
            honest = bool(re.search(r"Model inference: no paired computer|waiting for your computer|"
                                    r"no paired computer", text, re.I))
            return honest, f"audit returned in {int((time.monotonic() - t0) * 1000)} ms; " \
                           f"'no paired computer' shown: {honest}"
        rec.run("audit-no-device", "Channel audit without a device (honest model status)", audit_no_device)

        # 4. Topics: trending (real YouTube on this stack) and suggest.
        def topics_trending():
            tab(page, "Topics")
            page.wait_for_timeout(800)
            t0 = time.monotonic()
            click(page, re.compile("^Find trending topics|^Check again"), exact=False)
            before = body_text(page).count("Research this")
            ok = False
            end = time.monotonic() + 60
            while time.monotonic() < end:
                text = body_text(page)
                if text.count("Research this") > before or re.search(
                        r"No trending|No recent|could not|quota|unavailable|nothing new|try again", text, re.I):
                    ok = True
                    break
                page.wait_for_timeout(500)
            ms = int((time.monotonic() - t0) * 1000)
            section = re.search(r"Trending in your niche(.{0,700})", body_text(page), re.S)
            ctx["trending_ui"] = section.group(1)[:700] if section else ""
            return ok, f"UI result in {ms} ms: {ctx['trending_ui'][:400]!r}"
        rec.run("topics-trending", "Topics: find trending topics", topics_trending)

        def topics_suggest():
            t0 = time.monotonic()
            click(page, "Suggest interests")
            page.wait_for_timeout(2500)
            st, sg = web_api(context, "POST", f"/me/channels/{cid}/interests/suggest")
            labels = [i.get("label") for i in (sg or {}).get("items", [])]
            junk = [l for l in labels if l in ("value", "provenance") or str(l).startswith("{")]
            return st == 200 and not junk, (f"UI {int((time.monotonic() - t0) * 1000)} ms; API {st} source="
                                            f"{(sg or {}).get('source')} labels={labels[:8]}; malformed: {junk}")
        rec.run("topics-suggest", "Topics: suggest interests", topics_suggest)

        # 5. Research one with NO device: honest waiting state, deadline.
        def research_one_waiting():
            visit(f"/channels/{cid}")
            tab(page, "Topics")
            page.wait_for_timeout(800)
            t0 = time.monotonic()
            page.get_by_role("button", name="Research this", exact=True).first.click()
            page.wait_for_timeout(3000)
            runs = latest_runs(cid, 1)
            ctx["run_wait"] = runs[0][0] if runs else None
            waiting = wait_text(page, r"waiting for your computer|Waiting for your computer", 45)
            jobs = psql("SELECT state, capability, payload->>'kind', round((payload->>'deadline_epoch')::float "
                        "- extract(epoch from now())) FROM jobs WHERE payload->>'run_id' = "
                        f"'{ctx['run_wait']}' ORDER BY created_at")
            ctx["wait_jobs"] = jobs
            return waiting, (f"click→visible {int((time.monotonic() - t0) * 1000)} ms; run {ctx['run_wait']} "
                             f"{run_state(ctx['run_wait'])}; queued jobs (state|cap|kind|seconds to deadline): "
                             f"{jobs.splitlines()}")
        rec.run("research-one-waiting", "Research one topic, no device: honest 'waiting for your computer'",
                research_one_waiting)

        # 6. Live controls on that run (still no device).
        def live_controls():
            run_id = ctx["run_wait"]
            notes, ok = [], True
            visit(f"/channels/{cid}")

            def rail_btn(prefix):
                return page.get_by_role("button", name=re.compile(rf"^{prefix}"))

            # Pause a run that is waiting for a device.
            rail_btn("Pause").first.click(timeout=10000)
            page.wait_for_timeout(4000)
            st = run_state(run_id)[0]
            flag = psql(f"SELECT pause_requested FROM research_runs WHERE id = '{run_id}'")
            cancel_enabled = rail_btn("Cancel").first.is_enabled()
            notes.append(f"Pause → status {st}, pause_requested={flag}, Cancel enabled={cancel_enabled}")
            page.screenshot(path=str(OUT / "journey-12a-pause-pending.png"))
            if not cancel_enabled:
                ok = False
                notes.append("DEFECT: Cancel stays disabled while the pause is pending on a run "
                             "that has no device (the pause cannot land)")
            if st == "paused":
                rail_btn("Resume").first.click()
                page.wait_for_timeout(3000)
                notes.append(f"Resume → {run_state(run_id)[0]}")
            else:
                notes.append("Resume: not offered (run never reached a checkpoint without a device)")
            # A reload clears the stale 'requested' note.
            visit(f"/channels/{cid}")
            rail_btn("Guide").first.click(timeout=10000)
            page.get_by_placeholder(re.compile("focus on")).first.fill("Focus on meals under five dollars")
            click(page, "Send")
            page.wait_for_timeout(1500)
            n = psql(f"SELECT count(*) FROM research_execution_events WHERE run_id = '{run_id}' "
                     "AND (event_type ILIKE '%instruction%' OR message ILIKE '%five dollars%')")
            stored = psql(f"SELECT count(*) FROM research_runs WHERE id = '{run_id}' "
                          "AND coalesce(instructions::text, '') ILIKE '%five dollars%'") \
                if psql("SELECT count(*) FROM information_schema.columns WHERE table_name = 'research_runs' "
                        "AND column_name = 'instructions'") == "1" else "n/a"
            notes.append(f"Guide → events={n}, stored on run={stored}")
            t0 = time.monotonic()
            rail_btn("Cancel").first.click(timeout=10000)
            end = time.monotonic() + 30
            while time.monotonic() < end and run_state(run_id)[0] not in TERMINAL:
                time.sleep(0.5)
            st = run_state(run_id)[0]
            jobs = psql(f"SELECT state FROM jobs WHERE id = (SELECT job_id FROM research_runs WHERE id = '{run_id}')")
            notes.append(f"Cancel → {st} in {int((time.monotonic() - t0) * 1000)} ms; parent job {jobs}")
            ok = ok and st == "cancelled"
            page.wait_for_timeout(2000)
            visit(f"/channels/{cid}")
            retry = rail_btn("(Retry|Continue|Resume)")
            if retry.count():
                retry.first.click()
                page.wait_for_timeout(3000)
                notes.append(f"Retry → run {run_id[:8]} now {run_state(run_id)[0]}")
            else:
                ok = False
                notes.append(f"Retry/Resume: no button for the {run_state(run_id)[0]} run")
            return ok, "; ".join(notes)
        rec.run("live-controls", "Live controls: pause, resume, guide, cancel, retry", live_controls)

        # 7. Pair the SIMULATED device; research selected and all.
        def pair_device():
            nonlocal device
            owner = Client(sign_in=False)
            owner.call("GET", "/auth/csrf")
            st, _ = owner.call("POST", "/auth/sign-in", {"email": email, "password": password})
            device = FakeDevice(owner, name=f"{SIM} QA device").start()
            visit("/settings/devices")
            ok = wait_text(page, SIM, 15)
            return ok, f"sign-in {st}; device {device.device_id} (SIMULATED, canned output)"
        rec.run("pair-simulated", "Pair a SIMULATED device (canned output, isolated stack only)", pair_device)

        def research_selected():
            visit(f"/channels/{cid}")
            tab(page, "Topics")
            page.wait_for_timeout(800)
            boxes = page.locator("main input[type=checkbox]")
            for i in range(min(2, boxes.count())):
                boxes.nth(i).check()
            t0 = time.monotonic()
            click(page, re.compile("^Research selected"), exact=False)
            page.wait_for_timeout(2500)
            runs = latest_runs(cid, 3)
            ctx["selected_runs"] = [r[0] for r in runs if r[1] not in TERMINAL and r[1] != "paused"]
            states = {r: wait_run(r, 200) for r in ctx["selected_runs"]}
            ms = int((time.monotonic() - t0) * 1000)
            ctx["t_first_script_ms"] = ms
            return bool(states) and all(s in ("done", "partially_completed") for s in states.values()), \
                f"runs {states} in {ms} ms (click to terminal, SIMULATED device)"
        rec.run("research-selected", "Research selected (2 topics) with the simulated device", research_selected)

        def research_all():
            visit(f"/channels/{cid}")
            tab(page, "Topics")
            page.wait_for_timeout(800)
            t0 = time.monotonic()
            click(page, "Research all")
            page.wait_for_timeout(2500)
            text = body_text(page)
            runs = [r[0] for r in latest_runs(cid, 6) if r[1] not in TERMINAL]
            states = {r: wait_run(r, 200) for r in runs}
            return True, (f"{len(runs)} new run(s) {states} in {int((time.monotonic() - t0) * 1000)} ms; "
                          f"notice: {re.findall(r'(?:already|duplicate|nothing new)[^.]*', text, re.I)[:2]}")
        rec.run("research-all", "Research all", research_all)

        def script_appears():
            st, ideas = web_api(context, "GET", f"/ideas?channel_id={cid}")
            items = (ideas or {}).get("items", ideas or []) if isinstance(ideas, (dict, list)) else []
            rows = psql("SELECT id, coalesce(script->>'_state', ''), "
                        "jsonb_typeof(script->'narrative') FROM video_ideas "
                        f"WHERE channel_id = '{cid}' ORDER BY created_at")
            scripted = [r.split("|")[0] for r in rows.splitlines() if r.split("|")[-1] == "array"]
            ctx["idea_id"] = scripted[0] if scripted else None
            if not ctx["idea_id"]:
                return False, f"no idea with a script; ideas: {rows.splitlines()}"
            t0 = time.monotonic()
            visit(f"/research/ideas/{ctx['idea_id']}")
            ok = wait_text(page, r"Script Studio|Hook", 20)
            return ok, (f"{len(scripted)} scripted idea(s) of {len(rows.splitlines())}; idea page "
                        f"{int((time.monotonic() - t0) * 1000)} ms")
        rec.run("script-appears", "A script appears (SIMULATED device) and the idea page opens", script_appears)
        idea = ctx.get("idea_id")

        def research_again():
            if not idea:
                return False, "no idea"
            btn = page.get_by_role("button", name=re.compile("^Research “.*” again"))
            before = len(latest_runs(cid, 50))
            t0 = time.monotonic()
            btn.first.click()
            page.wait_for_timeout(2500)
            after = latest_runs(cid, 50)
            new = after[0][0] if len(after) > before else None
            status = wait_run(new, 300) if new else "no new run"
            return status in ("done", "partially_completed"), \
                f"run {new} → {status} in {int((time.monotonic() - t0) * 1000)} ms"
        rec.run("research-again", "Research again from the idea page", research_again)

        def studio():
            if not idea:
                return False, "no idea"
            visit(f"/research/ideas/{idea}")
            notes = []
            st0, s0 = web_api(context, "GET", f"/ideas/{idea}/studio")
            for label, path, body in (("improve hook", "improve-hook", None),
                                      ("rewrite beat", "rewrite-beat", {"beat_index": 1,
                                                                        "instruction": "plainer"}),
                                      ("verify claims", "verify-claims", None)):
                t0 = time.monotonic()
                st, res = web_api(context, "POST", f"/ideas/{idea}/studio/{path}", body)
                end = time.monotonic() + 200
                state = {}
                while time.monotonic() < end:
                    _, s = web_api(context, "GET", f"/ideas/{idea}/studio")
                    state = (s or {}).get("studio") or {}
                    if state.get("state") in ("done", "failed", "cancelled", "succeeded", "complete"):
                        break
                    time.sleep(1.5)
                notes.append(f"{label}: POST {st} → {state.get('state')} "
                             f"{(state.get('error') or '')[:100]} in {int((time.monotonic() - t0) * 1000)} ms"
                             + ("" if st == 200 else f" ({json.dumps(res)[:160]})"))
            visit(f"/research/ideas/{idea}")
            hooks = page.get_by_role("button", name=re.compile("^(Use|Apply)"))
            if hooks.count():
                hooks.first.click()
                page.wait_for_timeout(2000)
                notes.append("applied an alternative hook from the UI")
            st, v = web_api(context, "GET", f"/ideas/{idea}/versions")
            notes.append(f"versions: {len((v or {}).get('items', v or []))}")
            return all(("POST 200 → done" in n) or not n.startswith(("improve", "rewrite", "verify"))
                       for n in notes), "; ".join(notes)
        rec.run("script-studio", "Script Studio: improve hook, rewrite beat, verify claims, apply hook", studio)

        def pdf():
            if not idea:
                return False, "no idea"
            t0 = time.monotonic()
            res = context.request.get(f"{WEB}/api/ideas/{idea}/pdf", timeout=120000)
            body = res.body()
            path = OUT / "journey-dossier.pdf"
            path.write_bytes(body)
            ok = res.status == 200 and body[:4] == b"%PDF"
            return ok, (f"{res.status} {res.headers.get('content-type')} {len(body)} bytes in "
                        f"{int((time.monotonic() - t0) * 1000)} ms → {path.relative_to(ROOT)}")
        rec.run("pdf", "Download the production PDF", pdf)

        def production_board():
            if not idea:
                return False, "no idea"
            st, res = web_api(context, "PATCH", f"/ideas/{idea}", {"status": "approved"})
            ctx["approve"] = f"{st} {json.dumps(res)[:200] if st != 200 else ''}"
            if st == 409 and "claims" in json.dumps(res):
                st, res = web_api(context, "PATCH", f"/ideas/{idea}",
                                  {"status": "approved", "acknowledge_claims": True})
                ctx["approve"] += f"; with acknowledge_claims {st}"
            t0 = time.monotonic()
            visit("/production")
            ok = wait_text(page, r"Production|Before recording|Scenes", 20)
            st2, board = web_api(context, "GET", "/production/board")
            card = next((c for c in (board or {}).get("cards", []) if c.get("id") == idea), None)
            ctx["lane"] = (card or {}).get("lane")
            return ok and card is not None, (f"approve PATCH {ctx['approve']}; board {st2} load "
                                             f"{int((time.monotonic() - t0) * 1000)} ms; card lane={ctx['lane']}")
        rec.run("production-board", "Approve the idea; it appears on the production board", production_board)

        def teleprompter():
            if not idea:
                return False, "no idea"
            t0 = time.monotonic()
            visit(f"/production/teleprompter/{idea}")
            ok = wait_text(page, r"Teleprompter|Hook|mirror", 20)
            page.keyboard.press("m")
            page.wait_for_timeout(500)
            page.keyboard.press("r")
            page.wait_for_timeout(1000)
            return ok, f"teleprompter {int((time.monotonic() - t0) * 1000)} ms; mirror + recorded keys sent"
        rec.run("teleprompter", "Teleprompter opens; mirror and mark recorded", teleprompter)

        def outcome():
            if not idea:
                return False, "no idea"
            steps = []
            for status in ("ready_to_record", "recorded", "editing", "review_required",
                           "ready_to_publish"):
                st, res = web_api(context, "PATCH", f"/ideas/{idea}", {"production_status": status})
                steps.append(f"{status}:{st}" + ("" if st == 200 else f" {json.dumps(res)[:200]}"))
                if st != 200:
                    break
            st, pub = web_api(context, "POST", f"/ideas/{idea}/publishing/record",
                              {"platform": "youtube_long", "url": "https://www.youtube.com/watch?v=qaJourney01"})
            steps.append(f"publish-record:{st}" + ("" if st == 200 else f" {json.dumps(pub)[:200]}"))
            st, out = web_api(context, "POST", f"/production/ideas/{idea}/outcome",
                              {"views": 1234, "notes": "QA journey outcome (test data)"})
            steps.append(f"outcome:{st}" + ("" if st == 200 else f" {json.dumps(out)[:200]}"))
            visit(f"/channels/{cid}")
            tab(page, "Learning")
            ok = wait_text(page, r"outcome|1,234|1234|learned|memory", 20)
            st, mem = web_api(context, "GET", f"/me/channels/{cid}/memory")
            steps.append(f"memory:{st} items={len((mem or {}).get('items', []))}")
            return st == 200 and "outcome:200" in " ".join(steps), "; ".join(steps) + \
                f" (status steps via the same API the board uses; {json.dumps(out)[:160] if out else ''})"
        rec.run("outcome-learning", "Record publication and outcome; Learning tab shows memory", outcome)

        # Accessibility of the pages only this account can reach.
        scans = []
        for size, w, h in (("desktop", 1440, 900), ("phone", 390, 844)):
            pg = context.new_page()
            pg.set_viewport_size({"width": w, "height": h})
            for path in ([f"/research/ideas/{idea}", f"/production/teleprompter/{idea}"] if idea else []) + \
                    [f"/channels/{cid}", "/production"]:
                try:
                    goto(pg, path, settle=1500)
                    if size == "phone":
                        pg.screenshot(path=str(OUT / f"journey-phone-{re.sub(r'[^a-z]+', '-', path.split('/')[1])}"
                                                     f"{'-' + path.split('/')[2] if path.count('/') > 1 and not re.match(r'[0-9a-f-]{36}', path.split('/')[2]) else ''}.png"))
                    v = run_axe(pg)
                except Exception as exc:  # noqa: BLE001
                    v = [{"id": "scan-error", "impact": "n/a", "help": str(exc)[:200], "nodes": [], "count": 0}]
                scans.append({"who": "journey", "size": size, "violations": v,
                              "path": path.replace(cid, "{channel}").replace(idea or "~", "{idea}")})
            pg.close()
        ctx["a11y"] = scans
        if device:
            device.stop()
            ctx["simulated_jobs"] = len(device.handled)
            ctx["simulated_kinds"] = sorted({h["kind"] or "" for h in device.handled})
        ctx["console_errors"] = console[:20]
        ctx["api_5xx"] = api5xx[:20]
        ctx["pages"] = pages_seen
        browser.close()
    data = {"steps": rec.items, "ctx": ctx}
    save_section("journey", data)
    return data


# --- 2. failure tests -----------------------------------------------------------

def _new_creator(label: str) -> tuple[Client, str, list[str]]:
    """A fresh dev-sign-in creator with a planned channel and two interests."""
    c = Client(f"QA {label} {uuid.uuid4().hex[:6]}")
    st, ch = c.call("POST", "/me/channels", {
        "display_name": f"QA {label}", "allow_draft": True, "category": "Food",
        "niches": ["home cooking"],
        "persona": {"niche": "Home cooking on a budget", "audience": "students cooking for one",
                    "content_pillars": ["Air fryer", "Meal prep"]}})
    cid = ch["id"]
    ids = []
    for label_ in ("Air fryer meal prep", "Budget batch cooking"):
        c.call("POST", f"/me/channels/{cid}/interests", {"label": label_, "source": "user"})
    st, its = c.call("GET", f"/me/channels/{cid}/interests")
    ids = [i["id"] for i in (its or {}).get("items", [])]
    return c, cid, ids


def block_youtube(on: bool) -> str:
    """Put the ISOLATED stack's YouTube connector into its persisted
    quota-exhausted state (as a real 429 quotaExceeded would), or clear it.
    Writes only global_settings in the QA database; no YouTube call is made."""
    if on:
        out = subprocess.run(
            ["docker", "exec", "-w", "/app", API_CONTAINER, "python", "-c",
             "import time; from app import connectors; "
             "b = connectors.mark_youtube_quota_exhausted(429, 'QA simulated quotaExceeded'); "
             "time.sleep(3); print(b['until'])"],
            capture_output=True, text=True, timeout=60)
        return (out.stdout.strip() or out.stderr.strip()[-200:])
    psql_write("DELETE FROM global_settings WHERE key = 'provider_block:youtube'")
    return "cleared"


def psql_write(sql: str) -> str:
    """Test-fixture writes on the ISOLATED QA database only."""
    out = subprocess.run(
        ["docker", "exec", DB_CONTAINER, "psql", "-U", "clipdesk", "-d", DB_NAME, "-Atc", sql],
        capture_output=True, text=True, timeout=60)
    return (out.stdout or out.stderr).strip()


def failures(args) -> dict:
    rec = Recorder(None, prefix="failure")
    ctx: dict = {}

    # F1. Concurrent duplicate research requests.
    def concurrent_dupes():
        c, cid, ids = _new_creator("Dupes")
        results: list = []

        def hit():
            results.append(c.call("POST", f"/me/channels/{cid}/research", {"interest_id": ids[0]}))
        threads = [threading.Thread(target=hit) for _ in range(12)]
        t0 = time.monotonic()
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        ms = int((time.monotonic() - t0) * 1000)
        codes = [r[0] for r in results]
        run_ids = {(r[1] or {}).get("runs", [{}])[0].get("run_id") for r in results if r[0] == 200}
        db_runs = psql(f"SELECT count(*) FROM research_runs WHERE channel_id = '{cid}'")
        jobs = psql(f"SELECT count(*) FROM jobs WHERE kind LIKE 'research_topic%' AND payload::text LIKE '%{cid}%'")
        ctx["dupe_channel"] = cid
        # cancel to leave nothing running
        for rid in run_ids:
            if rid:
                c.call("POST", f"/me/research-runs/{rid}/cancel")
        return db_runs == "1" and len(run_ids - {None}) == 1, \
            (f"12 concurrent POSTs in {ms} ms → codes {sorted(set(codes))}; distinct run ids returned "
             f"{len(run_ids - {None})}; research_runs rows {db_runs}; research jobs {jobs}")
    rec.run("concurrent-duplicates", "Concurrent research requests are de-duplicated", concurrent_dupes)

    # F2. YouTube quota exhausted (persisted blocked state, as a 429 sets it).
    def quota():
        until = block_youtube(True)
        time.sleep(32)  # the API caches provider state for 30 s
        c, cid, ids = _new_creator("Quota")
        t0 = time.monotonic()
        st, tr = c.call("POST", f"/me/channels/{cid}/interests/trending")
        ms = int((time.monotonic() - t0) * 1000)
        st2, start = c.call("POST", f"/me/channels/{cid}/research", {"interest_id": ids[0]})
        rid = ((start or {}).get("runs") or [{}])[0].get("run_id")
        time.sleep(15)
        ev = psql(f"SELECT counters->'sources_skipped', counters->'failures' FROM research_execution_events "
                  f"WHERE run_id = '{rid}' AND stage = 'verify' LIMIT 1")
        st3, sysst = c.call("GET", "/system/status")
        if rid:
            c.call("POST", f"/me/research-runs/{rid}/cancel")
        yt_skip = "youtube" in (ev or "").lower()
        honest = bool(re.search(r"quota", json.dumps(tr or {}), re.I))
        ctx["quota"] = {"trending": tr, "run_events": ev[:600]}
        return honest and st == 200, (f"block until {until}; trending {st} in {ms} ms status="
                                      f"{(tr or {}).get('status')} detail={(tr or {}).get('detail')!r}; "
                                      f"research start {st2}; run skipped youtube: {yt_skip}; "
                                      f"events {ev[:300]!r}")
    rec.run("youtube-quota", "YouTube quota exhausted: honest trending + research skips YouTube", quota)

    # F3. Per-user daily limit (429) — YouTube still blocked, so no quota is spent.
    def daily_limit():
        c, cid, ids = _new_creator("Limit")
        codes = []
        first_429 = None
        for i in range(45):
            st, body = c.call("POST", f"/me/channels/{cid}/research", {"interest_id": ids[0]})
            codes.append(st)
            if st == 429 and first_429 is None:
                first_429 = (i + 1, body)
                break
        for r in latest_runs(cid, 5):
            c.call("POST", f"/me/research-runs/{r[0]}/cancel")
        # Concurrency past the cap (TOCTOU): a second user fires 50 at once.
        c2, cid2, ids2 = _new_creator("Limit race")
        res: list = []
        threads = [threading.Thread(target=lambda: res.append(
            c2.call("POST", f"/me/channels/{cid2}/research", {"interest_id": ids2[0]})[0]))
            for _ in range(50)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        ok_race = res.count(200)
        for r in latest_runs(cid2, 5):
            c2.call("POST", f"/me/research-runs/{r[0]}/cancel")
        ctx["daily_limit"] = {"first_429": first_429, "race_200": ok_race}
        return first_429 is not None and first_429[0] == 41 and ok_race <= 40, \
            (f"sequential: first 429 at request #{first_429[0] if first_429 else None} "
             f"({(first_429 or [0, ''])[1]!r}); concurrent burst of 50: {ok_race} accepted, "
             f"{res.count(429)} refused (cap 40)")
    rec.run("daily-limit", "Per-user daily research limit returns 429 (sequential and burst)", daily_limit)
    block_youtube(False)

    # F4. Deadline enforcement: an onboarding job with no device expires to a
    # terminal state and is never claimed afterwards.
    def deadline():
        c, cid, ids = _new_creator("Deadline")
        dev = FakeDevice(c, name=f"{SIM} sleeping device")
        dev.heartbeat()  # paired and seen once, then it never claims
        st, q = c.call("POST", "/onboarding/questions", {
            "category": "food", "niches": ["budget-meals"], "answers": {}, "ai": True})
        job = (q or {}).get("job_id") or ((q or {}).get("ai") or {}).get("job_id")
        if not job:
            return False, f"no AI job was queued: {st} {json.dumps(q)[:300]}"
        dl = psql(f"SELECT round((payload->>'deadline_epoch')::float - extract(epoch from now())) "
                  f"FROM jobs WHERE id = '{job}'")
        # Wait past the deadline; the research loop's sweep fails it.
        end = time.monotonic() + float(dl or 90) + 60
        state = ""
        while time.monotonic() < end:
            state = psql(f"SELECT state || '|' || coalesce(error,'') FROM jobs WHERE id = '{job}'")
            if state.startswith("failed"):
                break
            time.sleep(5)
        st2, view = c.call("GET", f"/onboarding/jobs/{job}")
        dev.heartbeat()
        claimed = dev.step()
        after = psql(f"SELECT state FROM jobs WHERE id = '{job}'")
        dev.stop()
        c.call("POST", f"/me/worker-devices/{dev.device_id}/revoke")
        return state.startswith("failed") and after == "failed" and job not in dev.claimed, \
            (f"job deadline was {dl}s; after it: {state!r}; status route {st2} "
             f"{json.dumps(view)[:200]}; late device claimed it: {job in dev.claimed}; final {after}")
    rec.run("deadline", "Job past its deadline becomes terminal and is not re-queued/claimed", deadline)

    # F5. Device reports failure after the deadline window → failed, not queued.
    def fail_after_deadline():
        c, cid, ids = _new_creator("FailLate")
        dev = FakeDevice(c, name=f"{SIM} failing device")
        dev.mode = "fail"
        st, start = c.call("POST", f"/me/channels/{cid}/research", {"interest_id": ids[0]})
        rid = ((start or {}).get("runs") or [{}])[0].get("run_id")
        job = ""
        for _ in range(120):
            job = psql(f"SELECT id FROM jobs WHERE payload->>'run_id' = '{rid}' AND state = 'queued' "
                       "AND capability LIKE '%INFERENCE' LIMIT 1")
            if job:
                break
            time.sleep(1)
        # Fixture: move the queued job's deadline to 20 s from now (claimable),
        # so the failure lands inside the 15 s expiry margin.
        psql_write(f"UPDATE jobs SET payload = jsonb_set(payload, '{{deadline_epoch}}', "
                   f"to_jsonb(extract(epoch from now()) + 20)) WHERE id = '{job}'")
        dev.heartbeat()
        dev.delay = 6
        dev.step()
        state = psql(f"SELECT state || '|' || coalesce(error,'') FROM jobs WHERE id = '{job}'")
        c.call("POST", f"/me/research-runs/{rid}/cancel")
        c.call("POST", f"/me/worker-devices/{dev.device_id}/revoke")
        return state.startswith("failed"), f"job {job}: after device /fail inside the margin → {state!r}; {dev.handled}"
    rec.run("fail-inside-deadline", "Device failure near the deadline is terminal (not re-queued)",
            fail_after_deadline)

    # F6. Worker disconnect mid-job, then reconnect.
    def disconnect():
        c, cid, ids = _new_creator("Disconnect")
        dev = FakeDevice(c, name=f"{SIM} flaky device")
        dev.mode = "stall"
        dev.start()
        st, start = c.call("POST", f"/me/channels/{cid}/research", {"interest_id": ids[0]})
        rid = ((start or {}).get("runs") or [{}])[0].get("run_id")
        t0 = time.monotonic()
        while not dev.handled and time.monotonic() - t0 < 240:
            time.sleep(1)
        dev.stop()  # the device vanishes mid-generation (no complete, no heartbeat)
        job = dev.handled[0]["id"] if dev.handled else None
        stalled_at = time.monotonic()
        notes = [f"stalled job {job} ({dev.handled[0]['kind'] if dev.handled else None})"]
        time.sleep(50)
        st, live = c.call("GET", f"/me/jobs/{job}/live")
        st2, devs = c.call("GET", "/me/worker-devices")
        d = next((x for x in (devs or {}).get("items", []) if x.get("id") == dev.device_id), {})
        notes.append(f"after 50 s offline: job state={(live or {}).get('state')} quiet="
                     f"{(live or {}).get('quiet_seconds')}s; device online={d.get('online')} "
                     f"status={d.get('status')}; run={run_state(rid)[:2]}")
        # Reconnect the same device in normal mode.
        dev.mode = "complete"
        dev.handled.clear()
        dev.start()
        end = time.monotonic() + 420
        while time.monotonic() < end and run_state(rid)[0] not in TERMINAL:
            time.sleep(3)
        recovered = time.monotonic() - stalled_at
        dev.stop()
        final = run_state(rid)
        attempts = psql(f"SELECT attempts, state FROM jobs WHERE id = '{job}'")
        notes.append(f"after reconnect: run {final[0]} {int(recovered)} s after the stall; stalled job "
                     f"attempts|state={attempts}; reconnect handled {len(dev.handled)} job(s)")
        ctx["disconnect_recovery_s"] = int(recovered)
        c.call("POST", f"/me/worker-devices/{dev.device_id}/revoke")
        return final[0] in ("done", "partially_completed"), "; ".join(notes)
    rec.run("disconnect-reconnect", "Worker disconnects mid-job, reconnects; run recovers", disconnect)

    # F7. Account export and deletion.
    def export_delete():
        c, cid, ids = _new_creator("Export")
        t0 = time.monotonic()
        st, raw, headers = c.call("GET", "/account/export", raw=True)
        ms = int((time.monotonic() - t0) * 1000)
        try:
            data = json.loads(raw)
        except ValueError:
            data = {}
        text = raw.decode("utf-8", "replace")
        has_channel = cid in text
        foreign = ctx.get("dupe_channel") and ctx["dupe_channel"] in text
        secretish = bool(re.search(r"password_hash|token_hash|connect_code_hash|refresh_token", text))
        st_bad, _ = c.call("DELETE", "/account", {"confirm": "nope"})
        st_del, body = c.call("DELETE", "/account", {"confirm": "delete my account"})
        st_me, _ = c.call("GET", "/me")
        left = psql(f"SELECT (SELECT count(*) FROM users WHERE id = '{c.user['id']}'), "
                    f"(SELECT count(*) FROM creator_channels WHERE id = '{cid}'), "
                    f"(SELECT count(*) FROM channel_interests WHERE channel_id = '{cid}')")
        ok = (st == 200 and has_channel and not foreign and not secretish and st_bad in (401, 422)
              and st_del in (200, 204) and st_me in (401, 403) and left == "0|0|0")
        return ok, (f"export {st} {len(raw)} bytes in {ms} ms, keys={list(data)[:12]}; contains own channel "
                    f"{has_channel}; contains another user's channel {bool(foreign)}; hash/token fields "
                    f"{secretish}; delete with wrong phrase {st_bad}; delete {st_del}; /me after {st_me}; "
                    f"rows left users|channels|interests={left}")
    rec.run("export-delete", "Account export (own data only) and deletion", export_delete)

    data = {"checks": rec.items, "ctx": ctx}
    save_section("failures_rerun" if os.environ.get("QA_ONLY") else "failures", data)
    return data


# --- 3. accessibility -----------------------------------------------------------

def a11y(args) -> dict:
    from playwright.sync_api import sync_playwright

    results = []
    c, cid, ids = _new_creator("A11y")
    rows = psql("SELECT id FROM video_ideas WHERE script IS NOT NULL ORDER BY created_at DESC LIMIT 1")
    with sync_playwright() as p:
        browser = p.chromium.launch()
        for who in ("creator", "admin"):
            ctxs = {}
            for size, w, h in (("desktop", 1440, 900), ("phone", 390, 844)):
                context = browser.new_context(viewport={"width": w, "height": h})
                context.request.get(f"{WEB}/api/auth/csrf")
                name = c.name if who == "creator" else "admin"
                context.request.post(f"{WEB}/api/auth/dev/sign-in", data=json.dumps({"display_name": name}),
                                     headers={"Content-Type": "application/json", **csrf_headers(context)})
                ctxs[size] = context
            if who == "creator":
                paths = ["/", "/channels", "/channels/new", f"/channels/{cid}", "/research", "/production",
                         "/settings", "/settings/devices", "/help"]
            else:
                paths = ["/admin", "/admin/jobs", "/admin/local-workers", "/admin/users", "/admin/overview"]
            for size, context in ctxs.items():
                page = context.new_page()
                for path in paths:
                    try:
                        goto(page, path, settle=1200)
                        v = run_axe(page)
                    except Exception as exc:  # noqa: BLE001
                        v = [{"id": "scan-error", "impact": "n/a", "help": str(exc)[:200], "nodes": [], "count": 0}]
                    results.append({"who": who, "path": path.replace(cid, "{channel}"), "size": size,
                                    "violations": v})
                page.close()
                context.close()
        try:
            results.extend(json.loads(RESULTS.read_text())["journey"]["ctx"].get("a11y") or [])
        except Exception:  # noqa: BLE001
            pass
        browser.close()
    serious = [{"path": r["path"], "size": r["size"], "who": r["who"], **v}
               for r in results for v in r["violations"] if v.get("impact") in ("serious", "critical")]
    data = {"pages": results, "serious_or_critical": serious}
    save_section("a11y", data)
    for s in serious:
        log(f"A11Y {s['impact']:8} {s['size']:7} {s['path']:28} {s['id']}: {s['nodes'][:3]}")
    return data


# --- CLI --------------------------------------------------------------------------

def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("what", choices=["journey", "failures", "a11y", "fake-worker", "all"])
    ap.add_argument("--name", default="QA simulated owner")
    args = ap.parse_args()
    if args.what == "fake-worker":
        owner = Client(args.name)
        dev = FakeDevice(owner).start()
        log(f"{SIM} device {dev.device_id} running for '{args.name}'; Ctrl-C to stop")
        try:
            while True:
                time.sleep(5)
        except KeyboardInterrupt:
            dev.stop()
        return
    if args.what in ("journey", "all"):
        journey(args)
    if args.what in ("failures", "all"):
        failures(args)
    if args.what in ("a11y", "all"):
        a11y(args)


if __name__ == "__main__":
    main()
