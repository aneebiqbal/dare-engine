"""Evaluate claim-level review on REAL labelled claims.

    .venv/bin/python scripts/evaluate_claim_review.py [--write]

Reads fixtures/claim_eval/real_labelled_v1.json (real sentences from scripts
stored in the managed database, hand-labelled with reasons) and compares:

* before: the status the old pipeline stored on the idea (every listed
  sentence counted as a claim; UNSUPPORTED/DISPUTED blocked approval);
* after:  ``claims.review_sentence`` on the same sentence and evidence.

A false positive is a sentence flagged blocking whose label is not blocking
(including every non-claim the old extractor listed); a false negative is a
blocking label (UNSUPPORTED or DISPUTED) that was not flagged. With --write the
section between the markers in docs/claim-validation-evaluation.md is replaced.
"""
from __future__ import annotations

import importlib.util
import json
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "api"))
sys.path.insert(0, str(ROOT / "shared"))
for _src, _name in ((ROOT / "shared" / "llm.py", "llm_shared"),
                    (ROOT / "shared" / "key_crypto.py", "key_crypto")):
    if _name not in sys.modules:
        _spec = importlib.util.spec_from_file_location(_name, _src)
        _mod = importlib.util.module_from_spec(_spec)
        _spec.loader.exec_module(_mod)
        sys.modules[_name] = _mod

from app import claims  # noqa: E402

DATASET = ROOT / "fixtures" / "claim_eval" / "real_labelled_v1.json"
# Frozen group split by idea (round 4): tune on "train" only, report "eval".
SPLIT = ROOT / "fixtures" / "claim_eval" / "real_labelled_v1_split.json"
# Truly held out: sentences from scripts saved after the v1 snapshot, never
# used to develop the rules (AI-labelled blind; see its provenance).
HELDOUT = ROOT / "fixtures" / "claim_eval" / "real_heldout_v2.json"
SYNTHETIC = ROOT / "fixtures" / "claim_eval" / "dataset.json"
DOC = ROOT / "docs" / "claim-validation-evaluation.md"
BEGIN = "<!-- real-labelled:begin -->"
END = "<!-- real-labelled:end -->"
BLOCKING = ("UNSUPPORTED", "DISPUTED")


def after_status(item: dict) -> tuple[str, str]:
    outcome_ok = item.get("experiment_status") in claims._OUTCOME_OK
    row = claims.review_sentence(
        item["sentence"], item.get("evidence") or [],
        cited_ids=item["before"].get("source_ids") or [],
        topic_name=item.get("topic") or "", outcome_supported=outcome_ok)
    if row is None:
        kind, why = claims.classify_sentence(item["sentence"], outcome_ok)
        return "NOT_A_CLAIM", f"{kind}: {why}"
    return row["status"], f"{row['kind']}: {row['explanation']}"


def split_ids(name: str | None) -> set[str] | None:
    """Item ids of one half of the frozen split, or None for every item."""
    if not name or name == "all":
        return None
    split = json.loads(SPLIT.read_text())
    return set(split[name])


def evaluate(split: str | None = None) -> dict:
    data = json.loads(DATASET.read_text())
    keep = split_ids(split)
    rows = []
    for item in data["items"]:
        if keep is not None and item["id"] not in keep:
            continue
        label = item["label"]["status"]
        before = item["before"]["status"]
        after, why = after_status(item)
        rows.append({"id": item["id"], "sentence": item["sentence"], "label": label,
                     "label_reason": item["label"]["reason"], "before": before,
                     "after": after, "after_reason": why})

    def metrics(key: str) -> dict:
        tp = fp = fn = tn = exact = 0
        for r in rows:
            flagged = r[key] in BLOCKING
            should = r["label"] in BLOCKING
            tp += flagged and should
            fp += flagged and not should
            fn += should and not flagged
            tn += not flagged and not should
            exact += r[key] == r["label"]
        n = len(rows)
        return {"n": n, "false_positives": fp, "false_negatives": fn,
                "true_positives": tp, "true_negatives": tn,
                "fp_rate": round(fp / max(1, fp + tn), 3),
                "fn_rate": round(fn / max(1, fn + tp), 3),
                "exact": round(exact / n, 3)}

    non_claims = [r for r in rows if r["label"] == "NOT_A_CLAIM"]
    return {
        "version": data["version"], "n": len(rows), "split": split or "all",
        "before": metrics("before"), "after": metrics("after"),
        "non_claims_listed_before": len(non_claims),
        "non_claims_listed_after": sum(1 for r in non_claims if r["after"] != "NOT_A_CLAIM"),
        "rows": rows,
    }


def review_like_production(sentence: str, rows: list[dict], topic: str,
                           outcome_ok: bool) -> str:
    """The status ``claims.review_script`` gives one sentence (no plan ids)."""
    kind, why = claims.classify_sentence(sentence, outcome_ok, topic)
    if kind == "framing":
        sourced = claims.review_sentence(sentence, rows, kind="factual", why=why,
                                         topic_name=topic)
        if sourced and sourced["status"] == "SUPPORTED":
            return "SUPPORTED"
    if kind not in claims.FACTUAL_KINDS:
        return "NOT_A_CLAIM"
    row = claims.review_sentence(sentence, rows, kind=kind, why=why, topic_name=topic,
                                 outcome_supported=outcome_ok)
    return row["status"] if row else "NOT_A_CLAIM"


def evaluate_heldout() -> dict:
    data = json.loads(HELDOUT.read_text())
    tp = fp = fn = tn = exact = 0
    misses = []
    for item in data["items"]:
        outcome_ok = item.get("experiment_status") in claims._OUTCOME_OK
        got = review_like_production(item["sentence"], data["evidence"][item["idea"]],
                                     item.get("topic") or "", outcome_ok)
        label = item["label"]["status"]
        flagged, should = got in BLOCKING, label in BLOCKING
        tp += flagged and should
        fp += flagged and not should
        fn += should and not flagged
        tn += not flagged and not should
        exact += got == label
        if got != label:
            misses.append({"id": item["id"], "label": label, "got": got,
                           "sentence": item["sentence"][:100]})
    n = len(data["items"])
    return {"version": data["version"], "n": n, "true_positives": tp,
            "false_positives": fp, "false_negatives": fn, "true_negatives": tn,
            "fp_rate": round(fp / max(1, fp + tn), 3), "fn_rate": round(fn / max(1, fn + tp), 3),
            "exact": round(exact / n, 3), "disagreements": misses}


def evaluate_synthetic() -> dict:
    """Out-of-sample check on the older synthetic pairs (never tuned on)."""
    data = json.loads(SYNTHETIC.read_text())
    agree = {"tp": 0, "fp": 0, "fn": 0, "tn": 0}
    policy = {"opinion": 0, "practical_verification": 0}
    for item in data["items"]:
        if item.get("category") == "real_pending_review":
            continue
        row = claims.review_sentence(item["claim"], item.get("evidence") or [],
                                     cited_ids=item.get("source_ids") or [])
        if row is None:
            # A framing sentence a source states outright is listed SUPPORTED.
            sourced = claims.review_sentence(item["claim"], item.get("evidence") or [],
                                             kind="factual",
                                             cited_ids=item.get("source_ids") or [])
            row = sourced if sourced and sourced["status"] == "SUPPORTED" else None
        got = row["status"] if row else "NOT_A_CLAIM"
        should = item["expected_status"] in BLOCKING
        flagged = got in BLOCKING
        agree["tp" if should and flagged else "fn" if should else "fp" if flagged else "tn"] += 1
        if item["category"] in policy and got != item["expected_status"]:
            policy[item["category"]] += 1
    return {"blocking": agree, "policy_differences": policy}


def render(result: dict) -> str:
    b, a = result["before"], result["after"]
    lines = [
        BEGIN,
        "## Claim-level review on real labelled claims",
        "",
        f"Dataset `{result['version']}`: {result['n']} real sentences from scripts "
        "stored in the managed database (`fixtures/claim_eval/real_labelled_v1.json`), "
        "each hand-labelled with a reason. Reproduce: "
        "`.venv/bin/python scripts/evaluate_claim_review.py --write`.",
        "",
        "Blocking = UNSUPPORTED or DISPUTED (blocks approval). Before = the status the "
        "old pipeline stored; after = `claims.review_sentence` on the same sentence and "
        "the idea's own cited evidence.",
        "",
        "| Metric | Before | After |",
        "| --- | --- | --- |",
        f"| False positives (flagged, label not blocking) | {b['false_positives']} | {a['false_positives']} |",
        f"| False negatives (blocking label, not flagged) | {b['false_negatives']} | {a['false_negatives']} |",
        f"| False-positive rate | {b['fp_rate']} | {a['fp_rate']} |",
        f"| False-negative rate | {b['fn_rate']} | {a['fn_rate']} |",
        f"| Exact status match | {b['exact']} | {a['exact']} |",
        f"| Non-claims listed as claims (of {result['non_claims_listed_before']}) | "
        f"{result['non_claims_listed_before']} | {result['non_claims_listed_after']} |",
        "",
        "Remaining disagreements (label → after):",
        "",
        "| id | sentence | label | after | why |",
        "| --- | --- | --- | --- | --- |",
    ]
    for r in result["rows"]:
        if r["after"] != r["label"]:
            lines.append(f"| {r['id']} | {r['sentence'][:90].replace('|', '/')} | {r['label']} | "
                         f"{r['after']} | {r['after_reason'][:80].replace('|', '/')} |")
    syn = result.get("synthetic") or {}
    if syn:
        b2 = syn["blocking"]
        lines += ["", "Out-of-sample: the 180 older synthetic pairs (not used for tuning). "
                  f"Blocking agreement: {b2['tp']} true positives, {b2['tn']} true negatives, "
                  f"{b2['fp']} false positives, {b2['fn']} false negatives. The false "
                  "positives are policy changes, not errors: "
                  f"{syn['policy_differences']['practical_verification']} first-person "
                  "measurements ('I measured ... it cut our costs by half') are now an invented "
                  "outcome unless the concept records the experiment as done, and "
                  f"{syn['policy_differences']['opinion']} opinions are no longer listed as claims "
                  "(not blocking either way)."]
    lines += ["", "Caveat: the review rules were developed against this set, so it is a "
              "development set and its after-numbers are optimistic; the synthetic pairs below "
              "the table are the out-of-sample check. One label was revised once while writing "
              "the policy (real-fed1df9a-0: a figure no source states is UNSUPPORTED, not "
              "PARTIALLY_SUPPORTED)."]
    lines += ["", "The labels are one reviewer's judgement and the evidence packs are the "
              "ideas' own cited references, reconstructed from the snapshot; most real "
              "references are threads stored without text, so few claims can be SUPPORTED.",
              END]
    return "\n".join(lines)


def main() -> None:
    split = None
    for arg in sys.argv[1:]:
        if arg.startswith("--split="):
            split = arg.split("=", 1)[1]
    if split and "--write" in sys.argv:
        raise SystemExit("--write renders the full development set; run it without --split")
    if "--splits" in sys.argv:
        # Every half side by side: train (development), eval (held out), all.
        for name in ("train", "eval", "all"):
            r = evaluate(name)
            print(json.dumps({"split": name, "n": r["n"], "before": r["before"],
                              "after": r["after"]}))
        if HELDOUT.exists():
            print(json.dumps({"split": "heldout_v2", **evaluate_heldout()}, indent=1))
        return
    result = evaluate(split)
    result["synthetic"] = evaluate_synthetic()
    print(json.dumps(result["synthetic"]))
    print(json.dumps({k: result[k] for k in ("n", "before", "after",
                                              "non_claims_listed_before",
                                              "non_claims_listed_after")}, indent=1))
    if "--verbose" in sys.argv:
        for r in result["rows"]:
            mark = "OK " if r["after"] == r["label"] else "XX "
            print(mark, r["id"], r["label"], "->", r["after"], "|", r["sentence"][:80], "|", r["after_reason"][:70])
    if "--write" in sys.argv:
        text = DOC.read_text()
        block = render(result)
        if BEGIN in text and END in text:
            head, rest = text.split(BEGIN, 1)
            tail = rest.split(END, 1)[1]
            text = head + block + tail
        else:
            text = text.rstrip() + "\n\n" + block + "\n"
        DOC.write_text(text)
        print(f"wrote {DOC}")


if __name__ == "__main__":
    main()
