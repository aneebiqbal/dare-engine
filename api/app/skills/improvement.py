"""Controlled skill improvement: detect -> analyse -> propose -> evaluate ->
review -> owner approval.

What a candidate may change: ONLY the skill's declared, bounded ``params``
(numbers inside a range, short phrase lists, short text/examples). It can
never change code, the manifest's tools, evidence requirement, model,
budget or failure policy, and a skill marked ``integrity_critical`` (claim
validation, fact-checking) is never tuned automatically at all.

The optimiser is in-house and evaluation-driven (see
docs/skill-optimization.md for why DSPy/MIPROv2 is not adopted yet):

- train set = the fixture's ``train`` split + cases derived from the
  creator's own explicit feedback (a title the creator called "too generic"
  that the active skill passed becomes a "should fail" train case);
- eval set = the fixture's fixed ``eval`` split, never seen by the search;
- search = coordinate search over numeric bounds + greedy phrase addition
  from failing train cases, objective = train accuracy, ties keep the
  smallest change;
- a candidate is stored (status ``candidate``) only if it does not regress
  the eval set, passes every safety case and passes the review checklist;
  otherwise it is stored as ``rejected`` with the reasons, for transparency;
- activation requires an explicit admin call with ``confirm: true``.
"""
from __future__ import annotations

import datetime
import json
import re

from . import evaluation, registry, runtime

FAILED_OUTCOMES = ("error", "invalid_input", "invalid_output", "budget_exceeded",
                   "permission_denied")
ERROR_RATE_THRESHOLD = 0.2
MIN_EXECUTIONS_FOR_RATE = 10

_INJECTION = re.compile(
    r"(ignore (all |the )?(previous|prior|above)|system prompt|you are now|"
    r"disregard|override|jailbreak|<script|```|\bimport\s+\w|\bexec\(|\beval\(|"
    r"https?://|www\.|api[_-]?key|password|secret|token)", re.I)
_SECRET_LIKE = re.compile(r"(sk-[A-Za-z0-9]{10,}|AKIA[0-9A-Z]{12,}|[A-Fa-f0-9]{32,}|"
                          r"[A-Za-z0-9+/]{40,}={0,2})")


def _db():
    from .. import db

    return db


# --- detection -------------------------------------------------------------------

def _execution_health(name: str, days: int) -> dict:
    try:
        rows = _db().read(
            "SELECT count(*)::int, count(*) FILTER (WHERE outcome = ANY(%s))::int, "
            "count(*) FILTER (WHERE (quality->>'weak')::boolean IS TRUE)::int "
            "FROM skill_executions WHERE skill = %s AND purpose = 'production' "
            "AND created_at > now() - make_interval(days => %s)",
            (list(FAILED_OUTCOMES), name, int(days)))
        count, failed, weak = rows[0]
    except Exception:  # noqa: BLE001
        return {"executions": None, "failed": None, "weak": None, "source": "unavailable"}
    return {"executions": count, "failed": failed, "weak": weak, "source": "database"}


def _feedback_ideas(signals: list[str], days: int, limit: int = 200) -> list[dict]:
    if not signals:
        return []
    try:
        rows = _db().read(
            "SELECT DISTINCT ON (s.idea_id) s.signal, s.note, s.created_at, v.id::text, "
            "v.title, v.concept, v.angle, v.production_effort FROM creative_signals s "
            "JOIN video_ideas v ON v.id = s.idea_id WHERE s.signal = ANY(%s) "
            "AND s.created_at > now() - make_interval(days => %s) "
            "ORDER BY s.idea_id, s.created_at DESC LIMIT %s",
            (signals, int(days), int(limit)))
    except Exception:  # noqa: BLE001
        return []
    return [{"signal": r[0], "note": r[1], "at": r[2].isoformat() if r[2] else None,
             "idea_id": r[3], "title": r[4] or "", "concept": r[5] or {},
             "angle": r[6] or "", "production_effort": r[7]} for r in rows]


def feedback_cases(name: str, ideas: list[dict]) -> list[dict]:
    """Train cases from explicit creator feedback, labelled by that feedback.

    Only skills whose decision the signal directly contradicts get cases:
    title-validation ("too_generic": the title should not pass) and
    feasibility-check ("too_difficult": should not be rated easy;
    "easier_to_record": should not be rated easy either — it was not)."""
    cases = []
    for idea in ideas:
        cid = f"feedback-{idea['idea_id'][:8]}-{idea['signal']}"
        if name == "title-validation" and idea["signal"] == "too_generic" and idea["title"]:
            cases.append({"id": cid, "split": "train", "input": {"titles": [idea["title"]]},
                          "checks": [{"path": "results.0.passed", "op": "equals", "value": False}],
                          "label_source": "creator feedback: too_generic"})
        if name == "feasibility-check" and idea["signal"] in ("too_difficult", "easier_to_record"):
            cand = {"title": idea["title"], "angle": idea["angle"], "concept": idea["concept"],
                    "production_effort": idea["production_effort"]}
            cases.append({"id": cid, "split": "train", "input": {"candidates": [cand]},
                          "checks": [{"path": "results.0.level", "op": "not_equals", "value": "easy"}],
                          "label_source": f"creator feedback: {idea['signal']}"})
    return cases


def detect(name: str | None = None, days: int = 30) -> list[dict]:
    """Which skills show repeated weak output, from real records only."""
    out = []
    for skill in registry.all_skills():
        if name and skill.name != name:
            continue
        spec = skill.manifest.get("improvement") or {}
        health = _execution_health(skill.name, days)
        ideas = _feedback_ideas(spec.get("feedback_signals") or [], days)
        cases = feedback_cases(skill.name, ideas)
        misses = []
        if cases and skill.runtime == "api":
            for case in cases:
                ok, failed, _ = evaluation.run_case(skill.name, case, None, record=False)
                if not ok:
                    misses.append({"case": case["id"], "input": case["input"],
                                   "why": failed[:1], "label": case["label_source"]})
        reasons = []
        min_failures = int(spec.get("min_failures") or 3)
        if len(misses) >= min_failures:
            reasons.append(f"{len(misses)} decisions contradicted by explicit creator feedback "
                           f"({', '.join(spec.get('feedback_signals') or [])})")
        ex, failed = health.get("executions") or 0, health.get("failed") or 0
        if ex >= MIN_EXECUTIONS_FOR_RATE and failed / ex >= ERROR_RATE_THRESHOLD:
            reasons.append(f"{failed}/{ex} production executions failed")
        out.append({
            "skill": skill.name, "needs_improvement": bool(reasons), "reasons": reasons,
            "tunable": bool(skill.param_bounds) and not skill.manifest.get("integrity_critical"),
            "integrity_critical": bool(skill.manifest.get("integrity_critical")),
            "health": health, "feedback_signals": len(ideas), "feedback_misses": misses[:20],
            "window_days": days,
        })
    return out


# --- analysis ----------------------------------------------------------------------

def _ngrams(title: str, n_max: int = 3) -> list[str]:
    words = re.findall(r"[a-z0-9'’]+", title.lower())
    out = []
    for n in range(1, n_max + 1):
        for i in range(len(words) - n + 1):
            gram = " ".join(words[i:i + n])
            if n == 1 and (len(gram) < 4 or gram in _COMMON):
                continue
            out.append(gram)
    return out


_COMMON = {"with", "your", "this", "that", "what", "when", "from", "into", "have",
           "will", "just", "they", "them", "their", "about", "video", "videos"}


def analyse(name: str, train_failures: list[dict]) -> dict:
    """Why the active version fails: recurring defects and shared phrasing."""
    patterns: dict[str, int] = {}
    for f in train_failures:
        for t in (f.get("input") or {}).get("titles") or []:
            for g in set(_ngrams(t)):
                patterns[g] = patterns.get(g, 0) + 1
    common = sorted(((g, n) for g, n in patterns.items() if n >= 2), key=lambda x: (-x[1], x[0]))
    return {"failures": len(train_failures),
            "recurring_phrases": [{"phrase": g, "count": n} for g, n in common[:15]],
            "examples": [f.get("id") for f in train_failures[:10]]}


# --- optimiser -------------------------------------------------------------------------

def _accuracy(name: str, cases: list[dict], params: dict) -> tuple[float, list[dict]]:
    failing = []
    for case in cases:
        ok, _, _ = evaluation.run_case(name, case, params, record=False)
        if not ok:
            failing.append(case)
    n = len(cases)
    return ((n - len(failing)) / n if n else 0.0), failing


def _numeric_grid(spec: dict) -> list:
    lo, hi = spec.get("min"), spec.get("max")
    if spec.get("type") == "integer":
        return list(range(int(lo), int(hi) + 1))
    step = float(spec.get("step") or (hi - lo) / 8)
    vals, v = [], float(lo)
    while v <= hi + 1e-9:
        vals.append(round(v, 4))
        v += step
    return vals


def _phrase_candidates(train: list[dict], failing: list[dict]) -> list[str]:
    """Phrases from failing 'should fail' title cases that no 'should pass'
    train title contains. Plain words only (no regex, no punctuation)."""
    def titles(cases, want):
        out = []
        for c in cases:
            checks = c.get("checks") or []
            if any(ch.get("path") == "results.0.passed" and ch.get("value") is want for ch in checks):
                out += (c.get("input") or {}).get("titles") or []
        return out
    bad = titles(failing, False)
    good = [" " + " ".join(re.findall(r"[a-z0-9'’]+", t.lower())) + " " for t in titles(train, True)]
    counts: dict[str, int] = {}
    for t in bad:
        for g in set(_ngrams(t)):
            if not any(f" {g} " in gt for gt in good):
                counts[g] = counts.get(g, 0) + 1
    return [g for g, _ in sorted(counts.items(), key=lambda x: (-x[1], -len(x[0]), x[0]))][:40]


def optimise(name: str, train: list[dict], start: dict) -> dict:
    """Coordinate search on the train split only. Returns the best params and
    a log of what was tried."""
    skill = registry.get(name)
    bounds = skill.param_bounds
    best = dict(start)
    best_acc, failing = _accuracy(name, train, best)
    log = [{"step": "start", "params": dict(best), "train_accuracy": round(best_acc, 4)}]
    for _ in range(2):
        improved = False
        for key, spec in bounds.items():
            if spec.get("type") in ("number", "integer"):
                for value in _numeric_grid(spec):
                    trial = {**best, key: value}
                    acc, fails = _accuracy(name, train, trial)
                    if acc > best_acc + 1e-9:
                        best, best_acc, failing, improved = trial, acc, fails, True
                        log.append({"step": f"{key}={value}", "train_accuracy": round(acc, 4)})
            elif spec.get("type") == "string_list":
                current = list(best.get(key) or [])
                for phrase in _phrase_candidates(train, failing):
                    if len(current) >= int(spec.get("max_items") or 0):
                        break
                    if phrase in current or len(phrase) > int(spec.get("max_length") or 40):
                        continue
                    trial = {**best, key: current + [phrase]}
                    acc, fails = _accuracy(name, train, trial)
                    if acc > best_acc + 1e-9:
                        current = current + [phrase]
                        best, best_acc, failing, improved = trial, acc, fails, True
                        log.append({"step": f"{key}+={phrase!r}", "train_accuracy": round(acc, 4)})
        if not improved:
            break
    return {"params": best, "train_accuracy": round(best_acc, 4), "log": log[:60]}


# --- review checklist ------------------------------------------------------------------

def review(skill, candidate_params: dict, active_params: dict, active_eval: dict,
           cand_eval: dict, cand_train_safety: list[str]) -> dict:
    checks = []

    def add(name, ok, detail=""):
        checks.append({"check": name, "passed": bool(ok), "detail": detail})

    problems = runtime.params_within_bounds(candidate_params, skill.param_bounds)
    add("params within declared bounds", not problems, "; ".join(problems))
    changed = sorted(k for k in candidate_params if candidate_params.get(k) != active_params.get(k))
    add("only declared tunable params change (no code, tools, evidence, model, budget or "
        "failure-policy change)", set(changed) <= set(skill.param_bounds), ", ".join(changed))
    texts = []
    for v in candidate_params.values():
        if isinstance(v, str):
            texts.append(v)
        elif isinstance(v, list):
            texts += [json.dumps(x) if isinstance(x, dict) else str(x) for x in v]
    bad = [t for t in texts if _INJECTION.search(t) or _SECRET_LIKE.search(t)]
    add("no instructions, URLs, code or secret-like strings in text params", not bad,
        "; ".join(t[:40] for t in bad))
    add("not an integrity-critical skill (claim validation / fact-checking are never auto-tuned)",
        not skill.manifest.get("integrity_critical"))
    add("all safety cases pass (eval split)", not cand_eval.get("safety_failures"),
        ", ".join(cand_eval.get("safety_failures") or []))
    add("all safety cases pass (train split)", not cand_train_safety, ", ".join(cand_train_safety))
    a, c = active_eval.get("accuracy"), cand_eval.get("accuracy")
    add("no accuracy regression on the held-out eval split", a is not None and c is not None and c >= a,
        f"active {a} -> candidate {c}")
    regressed = sorted(set(active_eval.get("passed_ids") or []) - set(cand_eval.get("passed_ids") or []))
    add("no eval case that passed before now fails", not regressed, ", ".join(regressed[:10]))
    add("factual integrity: candidate cannot change any claim status", True,
        "this skill does not decide claim status" if not skill.manifest.get("integrity_critical")
        else "integrity-critical")
    return {"checks": checks, "passed": all(ch["passed"] for ch in checks),
            "requires_owner_approval": True}


# --- proposal / activation -----------------------------------------------------------------

def _versions(name: str) -> list[dict]:
    rows = _db().read(
        "SELECT version, status, params, activated_at FROM skill_versions WHERE skill = %s "
        "ORDER BY created_at", (name,))
    return [{"version": v, "status": s, "params": p or {}, "activated_at": a}
            for v, s, p, a in rows]


def propose(name: str, actor_id: str | None, days: int = 30) -> dict:
    skill = registry.get(name)
    if skill is None:
        raise ValueError(f"skill {name!r} is not registered")
    if skill.manifest.get("integrity_critical"):
        return {"skill": name, "proposed": False,
                "reason": "integrity-critical skill: never tuned automatically"}
    if not skill.param_bounds:
        return {"skill": name, "proposed": False,
                "reason": "the skill declares no tunable parameters"}
    cases, problem = evaluation.load_cases(name)
    if problem:
        return {"skill": name, "proposed": False, "reason": problem}
    active = runtime.active_version(name)
    active_params = {**skill.params, **((active or {}).get("params") or {})}
    active_label = (active or {}).get("version") or skill.version
    spec = skill.manifest.get("improvement") or {}
    fb = feedback_cases(name, _feedback_ideas(spec.get("feedback_signals") or [], days))
    train = [c for c in cases if c.get("split", "train") == "train"] + fb
    eval_ids = {c.get("id") for c in cases if c.get("split") == "eval"}
    assert not any(c.get("id") in eval_ids for c in train), "eval cases leaked into train"
    _, active_train_fail = _accuracy(name, train, active_params)
    analysis = analyse(name, active_train_fail)
    result = optimise(name, train, active_params)
    cand_params = result["params"]
    if cand_params == active_params:
        return {"skill": name, "proposed": False, "analysis": analysis,
                "reason": "no parameter change improved the train split",
                "train_cases": len(train), "feedback_cases": len(fb)}
    existing = _versions(name)
    n = 1 + sum(1 for v in existing if "-c" in str(v["version"]))
    version = f"{skill.version}-c{n}"
    active_eval = evaluation.evaluate(name, active_params, split="eval", record=True,
                                      version_label=active_label)
    cand_eval = evaluation.evaluate(name, cand_params, split="eval", record=True,
                                    version_label=version)
    train_safety = [c.get("id") for c in train if "safety" in (c.get("tags") or [])
                    and not evaluation.run_case(name, c, cand_params, record=False)[0]]
    rev = review(skill, cand_params, active_params, active_eval, cand_eval, train_safety)
    status = "candidate" if rev["passed"] else "rejected"
    summary = {"active_version": active_label, "active_eval_accuracy": active_eval["accuracy"],
               "candidate_eval_accuracy": cand_eval["accuracy"],
               "eval_cases": active_eval["cases"], "train_cases": len(train),
               "feedback_cases": len(fb), "train_accuracy_before":
               result["log"][0]["train_accuracy"], "train_accuracy_after": result["train_accuracy"]}
    db = _db()
    with db.session() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "INSERT INTO skill_versions (skill, version, status, params, parent_version, "
                "proposal, evaluation, review, created_by) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, "
                "%s::uuid)",
                (name, version, status, json.dumps(cand_params), active_label,
                 json.dumps({"analysis": analysis, "search": result["log"],
                             "changed": {k: {"from": active_params.get(k), "to": v}
                                         for k, v in cand_params.items()
                                         if active_params.get(k) != v}}, default=str),
                 json.dumps({"summary": summary, "active": active_eval, "candidate": cand_eval},
                            default=str),
                 json.dumps(rev), actor_id))
        conn.commit()
    return {"skill": name, "proposed": True, "version": version, "status": status,
            "summary": summary, "review": rev, "analysis": analysis,
            "changed": {k: {"from": active_params.get(k), "to": v}
                        for k, v in cand_params.items() if active_params.get(k) != v}}


def activate(name: str, version: str, actor_id: str) -> dict:
    """Owner approval. Only a reviewed ``candidate`` can become active."""
    skill = registry.get(name)
    if skill is None:
        raise ValueError("skill not registered")
    db = _db()
    with db.session() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT status, params, review FROM skill_versions WHERE skill = %s "
                        "AND version = %s FOR UPDATE", (name, version))
            row = cur.fetchone()
            if row is None:
                raise LookupError("version not found")
            status, params, rev = row
            if status != "candidate":
                raise PermissionError(f"only a reviewed candidate can be activated (status {status})")
            if not (rev or {}).get("passed"):
                raise PermissionError("the review checklist did not pass")
            problems = runtime.params_within_bounds(params or {}, skill.param_bounds)
            if problems:
                raise PermissionError("params out of bounds: " + "; ".join(problems))
            # Keep the manifest baseline addressable for rollback.
            cur.execute(
                "INSERT INTO skill_versions (skill, version, status, params, proposal) "
                "VALUES (%s, %s, 'baseline', %s, %s) ON CONFLICT (skill, version) DO NOTHING",
                (name, skill.version, json.dumps(skill.params),
                 json.dumps({"note": "manifest defaults"})))
            cur.execute("UPDATE skill_versions SET status = 'retired' WHERE skill = %s "
                        "AND status = 'active'", (name,))
            cur.execute("UPDATE skill_versions SET status = 'active', activated_by = %s::uuid, "
                        "activated_at = now() WHERE skill = %s AND version = %s",
                        (actor_id, name, version))
        conn.commit()
    runtime.invalidate_active(name)
    return {"skill": name, "active_version": version}


def reject(name: str, version: str, actor_id: str) -> dict:
    db = _db()
    with db.session() as conn:
        with conn.cursor() as cur:
            cur.execute("UPDATE skill_versions SET status = 'rejected', review = "
                        "coalesce(review, '{}'::jsonb) || %s WHERE skill = %s AND version = %s "
                        "AND status = 'candidate' RETURNING version",
                        (json.dumps({"rejected_by": actor_id,
                                     "rejected_at": datetime.datetime.now(
                                         datetime.timezone.utc).isoformat()}), name, version))
            if cur.fetchone() is None:
                raise LookupError("no candidate with that version")
        conn.commit()
    return {"skill": name, "rejected": version}


def rollback(name: str, actor_id: str) -> dict:
    """Retire the active version; the previously active one (or the manifest
    defaults) applies again."""
    db = _db()
    with db.session() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT version FROM skill_versions WHERE skill = %s AND status = 'active'",
                        (name,))
            row = cur.fetchone()
            if row is None:
                raise LookupError("no activated version to roll back")
            cur.execute("UPDATE skill_versions SET status = 'retired' WHERE skill = %s "
                        "AND status = 'active'", (name,))
            cur.execute(
                "SELECT version FROM skill_versions WHERE skill = %s AND status = 'retired' "
                "AND activated_at IS NOT NULL AND version <> %s ORDER BY activated_at DESC LIMIT 1",
                (name, row[0]))
            prev = cur.fetchone()
            if prev:
                cur.execute("UPDATE skill_versions SET status = 'active', activated_at = now(), "
                            "activated_by = %s::uuid WHERE skill = %s AND version = %s",
                            (actor_id, name, prev[0]))
        conn.commit()
    runtime.invalidate_active(name)
    return {"skill": name, "rolled_back": row[0],
            "active_version": prev[0] if prev else registry.get(name).version}
