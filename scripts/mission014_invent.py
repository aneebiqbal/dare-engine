#!/usr/bin/env python3
"""Mission 014: three genuinely differentiated Breakthrough Pulse concepts.

Uses the authorized local creative model (Ollama, qwen3.6:35b-mlx by default)
through its HTTP API. Nothing here runs on the production server. The raw model
output is saved next to the shaped packages so the generation is auditable and
not mistaken for previously generated content.

    /Users/mac/Desktop/products/clipdesk/.venv/bin/python \
        scripts/mission014_invent.py --out docs/mission-014

The creator brief is the owner's real, documented constraint set: one solo
creator, a Mac, screen recording and voiceover, no face camera, free or owned
tools only, about 30 minutes of recording and a short first video.
"""
from __future__ import annotations

import argparse
import json
import pathlib
import sys
import urllib.request

ROOT = pathlib.Path(__file__).resolve().parents[1]
API = str(ROOT / "api")
if API not in sys.path:
    sys.path.insert(0, API)

# The API imports the shared helpers as top-level modules (the Docker images copy
# them next to the app). Load them under those names, exactly as the tests do.
import importlib.util as _ilu  # noqa: E402

sys.path.insert(0, str(ROOT / "shared"))
for _src, _name in ((ROOT / "shared" / "llm.py", "llm_shared"),
                    (ROOT / "shared" / "key_crypto.py", "key_crypto")):
    if _name not in sys.modules:
        _spec = _ilu.spec_from_file_location(_name, _src)
        _mod = _ilu.module_from_spec(_spec)
        _spec.loader.exec_module(_mod)
        sys.modules[_name] = _mod

from app import creative, invention_package  # noqa: E402
from app.creator_execution import MECHANISMS  # noqa: E402

MODEL = "qwen3.6:35b-mlx"
OLLAMA = "http://127.0.0.1:11434"

BRIEF = """
CHANNEL: Breakthrough Pulse — "Technology. Tested Differently."
AUDIENCE: curious non-engineers and experiment fans.
CREATOR: one solo creator, one Mac, screen recording and voiceover.
HARD CONSTRAINTS:
- No face camera required. No equipment purchase. Free or already-owned tools only.
- One video must be finishable in about 30 minutes of recording plus a short edit.
- Every idea must have something the viewer WATCHES happen on screen.
- No generic tutorial, no abstract technical explanation, no news summary.
- The outcome is never invented: the video answers a question, it does not claim a result.
""".strip()

MECHANISM_LINES = "\n".join(f"- {m['id']}: {m['label']}" for m in MECHANISMS)

SYSTEM = (
    "You are a small room of inventors for one creator. You invent tiny, "
    "entertaining, filmable experiences — not subjects to discuss. Every idea "
    "must have a clear demonstration, an interesting progression and a meaningful "
    "payoff. Reject ideas that are exciting only on paper. Return JSON only."
)

PROMPT = f"""
{BRIEF}

Invent exactly THREE genuinely differentiated video concepts for this creator.
They must use three DIFFERENT mechanisms from this list:
{MECHANISM_LINES}

The three must be three different kinds of video:
1. A SMALL SOFTWARE INVENTION: a ridiculous app, a tool that misbehaves, a
   machine that refuses to work — something you build as ONE self-contained web
   page and demonstrate live. Give it a "build" field describing exactly what the
   page does and what the button does.
2. A NO-BUILD EXPERIMENT: something you can do with software already on a Mac,
   no writing code, shown on screen.
3. AN UNEXPECTED COMPARISON OR TEST: two things people assume are different (or
   the same), tested on screen.

Do not give me three variations of "I tested a myth". At most one myth test.
Every concept must have a clear demonstration, an interesting progression and a
meaningful payoff, and must be finishable without extra research.

For each concept return:
- title: a specific, clickable title (not a generic guide)
- mechanism: exactly one id from the list
- kind: "invention" | "no_build" | "comparison"
- premise: one or two sentences, the idea itself
- demonstration: exactly what happens on screen, step by step
- visible_result: what the viewer sees at the end
- audience_problem: the itch this scratches
- reason_to_watch: one sentence a stranger would click
- twist: the moment it turns
- viewer_payoff: what the viewer gets
- effort: "quick" | "moderate" | "heavy"
- resources: the tools needed (must be free or owned)
- build: (invention only) the exact behaviour of the one-page demo
- narration: 3 to 5 short spoken lines, one thought each, everyday words
- editing_sequence: 3 to 5 clips, each a short plain-language instruction
- face_camera: "optional" or "not_needed"

JSON only, shape: {{"candidates": [ ... ]}}
"""

CRITIC_SYSTEM = (
    "You are an independent creative critic. You reject generic tutorials, "
    "abstract technical explanations and ideas that are exciting only on paper. "
    "You judge whether a real person would watch, whether this creator would "
    "enjoy making it, and whether it can be finished without extra research. "
    "Return JSON only."
)

CRITIC_PROMPT = """
Critically review these three video concepts for the creator described below.
For the invention concept, a working one-page demonstration is ALREADY PREPARED
for the creator, so do not reject it for needing coding skill. Judge whether the
creator would enjoy filming it and whether a viewer would watch.
For each, answer honestly:
- watch: would someone genuinely want to watch this? (yes/no + one reason)
- make: would this creator actually enjoy making it? (yes/no + one reason)
- explain: can the creator explain it naturally in short lines? (yes/no)
- visual: is the on-screen demonstration interesting? (yes/no + one reason)
- preparation: is the preparation unnecessarily difficult? (yes/no)
- payoff: is there a genuine payoff? (yes/no + one reason)
- finish: can it be finished without additional research? (yes/no)
- verdict: "keep" or "reject"
- note: one sentence

{CONCEPTS}

{BRIEF}
"""


def _chat(model: str, system: str, prompt: str) -> dict:
    body = json.dumps({
        "model": model,
        "system": system,
        "prompt": prompt,
        "stream": False,
        "think": False,
        "format": "json",
        "options": {"temperature": 0.8, "num_predict": 4000},
    }).encode()
    req = urllib.request.Request(
        f"{OLLAMA}/api/generate", data=body, method="POST",
        headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=900) as resp:
        return json.loads(resp.read().decode())


def _parse(raw: dict) -> dict:
    text = raw.get("response") or ""
    start, end = text.find("{"), text.rfind("}")
    if start < 0 or end <= start:
        raise SystemExit(f"model did not return JSON: {text[:400]}")
    return json.loads(text[start:end + 1])


def _gate(candidate: dict) -> list[str]:
    gates: list[str] = []
    title = str(candidate.get("title") or "")
    if len(title) < 12:
        gates.append("too_short")
    elif creative.title_specificity(title) < 2:
        gates.append("broad_subject")
    elif creative.GENERIC_TITLE.search(title):
        gates.append("generic_packaging")
    if not str(candidate.get("premise") or "").strip():
        gates.append("missing_premise")
    if not str(candidate.get("demonstration") or "").strip():
        gates.append("missing_demonstration")
    if len(str(candidate.get("twist") or "").strip()) < 15:
        gates.append("thin_twist")
    narration = candidate.get("narration")
    narration_text = " ".join(narration) if isinstance(narration, list) else str(narration or "")
    if len(narration_text.strip()) < 12:
        gates.append("thin_narration")
    if candidate.get("mechanism") not in {m["id"] for m in MECHANISMS}:
        gates.append("unknown_mechanism")
    return gates


def _package(candidate: dict) -> dict:
    idea = {
        "id": "mission-014",
        "title": candidate.get("title") or "",
        "concept": {
            "premise": candidate.get("premise") or "",
            "demonstration": candidate.get("demonstration") or "",
            "visible_result": candidate.get("visible_result") or "",
            "mechanism": candidate.get("mechanism") or "",
            "experiment_status": "PROPOSED_EXPERIMENT",
        },
        "script": {},
    }
    package = invention_package.invention_package(idea)
    package["kind"] = candidate.get("kind")
    package["candidate"] = candidate
    return package


def _avoid_block(avoid: str) -> str:
    titles = [t.strip() for t in (avoid or "").split("|") if t.strip()]
    if not titles:
        return ""
    return ("\n\nDo NOT propose anything like these already-rejected concepts "
            "(they failed an independent review):\n"
            + "\n".join(f"- {t}" for t in titles))


def _critic_reviews(model: str, drafts: list[dict]) -> tuple[dict, list[dict]]:
    critic_input = [{
        "title": p["title"],
        "kind": p.get("kind"),
        "premise": p["candidate"].get("premise"),
        "demonstration": p["candidate"].get("demonstration"),
        "prepared_invention": p["minimum_viable_invention"],
        "working_demo": p["demo"]["label"],
        "narration": p["candidate"].get("narration"),
    } for p in drafts]
    raw = _chat(model, CRITIC_SYSTEM,
                CRITIC_PROMPT.replace("{CONCEPTS}", json.dumps(critic_input, indent=2, ensure_ascii=False))
                .replace("{BRIEF}", BRIEF))
    try:
        critic = _parse(raw)
    except SystemExit:
        critic = {}
    reviews: list = []
    if isinstance(critic, list):
        reviews = critic
    elif isinstance(critic, dict):
        for key in ("reviews", "concepts", "results"):
            if isinstance(critic.get(key), list):
                reviews = critic[key]
                break
        else:
            reviews = [critic[k] for k in sorted(critic, key=lambda x: (len(x), x))
                       if str(k).startswith("concept_")]
    return raw, reviews or []


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="docs/mission-014")
    ap.add_argument("--model", default=MODEL)
    ap.add_argument("--avoid", default="")
    ap.add_argument("--attempts", type=int, default=4)
    args = ap.parse_args()
    out = ROOT / args.out
    (out / "evidence").mkdir(parents=True, exist_ok=True)
    (out / "packages").mkdir(parents=True, exist_ok=True)

    print(f"[mission014] model={args.model}", flush=True)
    avoid = [t.strip() for t in args.avoid.split("|") if t.strip()]
    selected: list[dict] = []
    seen: set[str] = set()
    attempts: list[dict] = []

    for attempt in range(1, args.attempts + 1):
        raw = _chat(args.model, SYSTEM, PROMPT + _avoid_block("|".join(avoid)))
        (out / "evidence" / f"attempt-{attempt}-generate.json").write_text(
            json.dumps(raw, indent=2, ensure_ascii=False), encoding="utf-8")
        candidates = (_parse(raw).get("candidates") or [])
        kept, rejected = [], []
        for candidate in candidates:
            gates = _gate(candidate)
            if gates:
                rejected.append({"title": candidate.get("title"), "gates": gates})
            else:
                kept.append(candidate)
        drafts = [_package(candidate) for candidate in kept]
        critic_raw, reviews = _critic_reviews(args.model, drafts)
        (out / "evidence" / f"attempt-{attempt}-critic.json").write_text(
            json.dumps(critic_raw, indent=2, ensure_ascii=False), encoding="utf-8")

        record = {"attempt": attempt, "generated": len(candidates),
                  "kept": len(kept), "rejected": rejected, "reviews": []}
        for i, package in enumerate(drafts):
            review = reviews[i] if i < len(reviews) else {}
            verdict = review.get("verdict") or "uncriticised"
            package["critic"] = review
            package["verdict"] = verdict
            record["reviews"].append({"title": package["title"], "verdict": verdict})
            if verdict == "keep" and package["title"] not in seen:
                selected.append(package)
                seen.add(package["title"])
            elif verdict == "reject":
                avoid.append(package["title"])
        attempts.append(record)
        print(f"[mission014] attempt {attempt}: generated={len(candidates)} "
              f"kept={len(kept)} selected={len(selected)}", flush=True)
        if len(selected) >= 3:
            break

    packages = selected[:3]
    if len(packages) < 3:
        raise SystemExit(
            f"only {len(packages)} concepts survived the independent critic after "
            f"{len(attempts)} attempts; not shipping a padded set")

    for i, package in enumerate(packages):
        (out / "packages" / f"concept-{i + 1}.json").write_text(
            json.dumps(package, indent=2, ensure_ascii=False), encoding="utf-8")

    summary = {
        "model": args.model,
        "attempts": attempts,
        "kinds": sorted({p.get("kind") for p in packages if p.get("kind")}),
        "invention_count": sum(1 for p in packages if p.get("kind") == "invention"),
        "demo_count": sum(1 for p in packages if p["demo"]["available"]),
        "packages": [{
            "title": p["title"],
            "mechanism": p["mechanism"],
            "demo": p["demo"],
            "verdict": p["verdict"],
            "critic": p["critic"],
        } for p in packages],
    }
    (out / "summary.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False),
                                      encoding="utf-8")
    print(json.dumps(summary, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
