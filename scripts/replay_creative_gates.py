"""Replay the deterministic creative gates on stored real candidates (read-only).

usage: python scripts/replay_creative_gates.py <tree-root> <jobs.json> [...] > verdicts.json
<tree-root> is a checkout or a `git archive <rev> api/app shared contracts` extract;
<jobs.json> rows are {job, run_id, prompt, output, created_at} read from the jobs table.
See benchmarks/creative_calibration/ and docs/creative-playbook.md."""
import importlib.util as ilu, json, os, pathlib, re, sys
root = pathlib.Path(sys.argv[1])
sys.path.insert(0, str(root / "shared")); sys.path.insert(0, str(root / "api"))
for src, name in ((root / "shared" / "llm.py", "llm_shared"), (root / "shared" / "key_crypto.py", "key_crypto")):
    spec = ilu.spec_from_file_location(name, src); mod = ilu.module_from_spec(spec); spec.loader.exec_module(mod); sys.modules[name] = mod
os.environ["MLX_WHISPER_URL"] = ""
from app import creative, qualification  # noqa

FIELDS = ("audience_problem", "premise", "demonstration", "visible_result", "viewer_transformation",
          "unique_contribution", "experiment_status", "archetype", "why_keep_watching", "effort")


def evidence(prompt):
    m = re.search(r"Evidence[^\n]*:\n", prompt or "")
    if not m:
        return []
    try:
        items, _ = json.JSONDecoder().raw_decode(prompt[m.end():])
    except ValueError:
        return []
    return [i for i in items if isinstance(i, dict)]


def topic_of(prompt):
    m = re.search(r"^Topic: (.+)$", prompt or "", re.M)
    return m.group(1).strip() if m else None


seen = set()
rows = []
for path in sys.argv[2:]:
    for job in json.load(open(path)):
        if job["job"] in seen:
            continue
        seen.add(job["job"])
        try:
            cands = json.loads(job["output"] or "{}").get("candidates") or []
        except ValueError:
            continue
        ev = evidence(job["prompt"])
        known = {}
        for e in ev:
            url = e.get("url") or f"evidence://{job['job'][:8]}/{e.get('id')}"
            known[e.get("id")] = {"id": e.get("id"), "title": e.get("title"), "url": url,
                                  "authority": e.get("authority"), "provider": e.get("provider") or "",
                                  "published_at": e.get("published_at") or e.get("date"),
                                  "summary": e.get("summary"), "source_url": url}
        records = list(known.values())
        for i, raw in enumerate(cands):
            raw = dict(raw)
            cited = [x for x in raw.pop("source_ids", []) or [] if x in known]
            concept = {k: raw.pop(k, None) for k in FIELDS if k in raw}
            cand = {**raw, "concept": concept, "sources": [known[x]["url"] for x in cited],
                    "evidence_refs": [known[x] for x in cited]}
            gates = qualification.hard_gates(cand, None, records)
            refs = cand["evidence_refs"]
            factual = sum(1 for r in refs if r.get("authority") in ("official", "authoritative", "news"))
            pack = sum(1 for r in records if r.get("authority") in ("official", "authoritative", "news"))
            if refs and not factual and pack:
                arch = str(concept.get("archetype") or "")
                pb = getattr(__import__("app", fromlist=["x"]), "playbook", None)
                try:
                    from app import playbook as pb
                except ImportError:
                    pb = None
                craft = bool(pb and arch in pb.ARCHETYPES and not pb.ARCHETYPES[arch]["factual"])
                if not craft:
                    gates.append("video_only_evidence")
            tri = creative.triage(cand, records, gates)
            rows.append({"key": f"{job['job'][:8]}#{i}", "run": (job.get("run_id") or "")[:8],
                         "created_at": job["created_at"], "topic": topic_of(job["prompt"]),
                         "title": cand.get("title"), "hook": cand.get("hook"),
                         "verdict": tri["verdict"], "codes": tri["codes"], "gates": tri["gates"],
                         "candidate": cand})
print(json.dumps(rows, default=str))
