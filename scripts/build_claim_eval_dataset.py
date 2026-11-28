"""Build the versioned claim/evidence evaluation dataset.

Synthetic pairs are generated from explicit templates; real pairs from the
Cycle 3 live run are stored separately and marked as pending human review.
Deterministic: running it twice produces the same ids and content.

    .venv/bin/python scripts/build_claim_eval_dataset.py
"""
from __future__ import annotations

import json
import pathlib

ROOT = pathlib.Path(__file__).resolve().parents[1]
OUT = ROOT / "fixtures" / "claim_eval" / "dataset.json"

CATEGORIES = {
    "supported": "SUPPORTED",
    "partial": "PARTIALLY_SUPPORTED",
    "contradiction": "DISPUTED",
    "irrelevant_citation": "UNSUPPORTED",
    "unsupported_statistic": "UNSUPPORTED",
    "incorrect_date": "UNSUPPORTED",
    "changed_entity": "UNSUPPORTED",
    "opinion": "CREATOR_VERIFICATION_REQUIRED",
    "practical_verification": "CREATOR_VERIFICATION_REQUIRED",
    "multi_source_supported": "SUPPORTED",
    "numeric_mismatch": "UNSUPPORTED",
    "negation_flip": "DISPUTED",
    # Cycle 5 expansion: authentic failure modes named in the mandate.
    "unsupported_causality": "UNSUPPORTED",
    "misleading_comparison": "UNSUPPORTED",
    "scope_mismatch": "UNSUPPORTED",
    "forecast_as_fact": "UNSUPPORTED",
    "stale_evidence_as_current": "UNSUPPORTED",
    "legitimate_paraphrase": "SUPPORTED",
    "urdu_supported": "SUPPORTED",
}

BASE_EVIDENCE = [
    {"id": "e1", "title": "OpenAI releases new model with improved reasoning",
     "summary": "A new model was released with improved reasoning and lower cost."},
    {"id": "e2", "title": "Markets fall on inflation report",
     "summary": "Inflation rose 3.4% last month, according to the report."},
    {"id": "e3", "title": "Stanford team publishes benchmark results",
     "summary": "The Stanford team published a benchmark covering 12 tasks."},
]


def _synthetic() -> list[dict]:
    items = []
    serial = 0
    for category, expected in CATEGORIES.items():
        for variant in range(10):
            serial += 1
            item_id = f"syn-{serial:04d}"
            if category == "supported":
                claim = "A new model was released with improved reasoning."
                evidence = [BASE_EVIDENCE[0]]
            elif category == "partial":
                claim = "A new model was released, according to a hospital spokesperson."
                evidence = [BASE_EVIDENCE[0]]
            elif category == "contradiction":
                claim = "The model clearly improved on every task."
                evidence = [BASE_EVIDENCE[0], {
                    "id": "e2", "title": "No evidence the model improved",
                    "summary": "Independent tests found no improvement.",
                }]
            elif category == "irrelevant_citation":
                claim = "Inflation rose sharply last month."
                evidence = [BASE_EVIDENCE[0]]
            elif category == "unsupported_statistic":
                claim = f"The model is {95 + variant}% accurate on the benchmark."
                evidence = [BASE_EVIDENCE[0]]
            elif category == "incorrect_date":
                claim = f"The model was released in {2000 + variant}."
                evidence = [BASE_EVIDENCE[0]]
            elif category == "changed_entity":
                claim = f"The {['MIT', 'Oxford', 'Berkeley', 'Toronto', 'Edinburgh'][variant % 5]} team published the benchmark."
                evidence = [BASE_EVIDENCE[2]]
            elif category == "opinion":
                claim = "I think this model is the best option for most teams."
                evidence = [BASE_EVIDENCE[0]]
            elif category == "practical_verification":
                claim = "I measured the model at my company and it cut our costs by half."
                evidence = [BASE_EVIDENCE[0]]
            elif category == "multi_source_supported":
                claim = "A new model was released with improved reasoning."
                evidence = [BASE_EVIDENCE[0], {
                    "id": "e2", "title": "New model arrives with better reasoning",
                    "summary": "The release improves reasoning, reviewers said.",
                }]
            elif category == "numeric_mismatch":
                claim = "Inflation rose 9.9% last month."
                evidence = [BASE_EVIDENCE[1]]
            elif category == "negation_flip":
                claim = "Inflation did not rise last month."
                evidence = [BASE_EVIDENCE[1]]
            elif category == "unsupported_causality":
                claim = f"The new model caused inflation to rise {variant + 1}%."
                evidence = [BASE_EVIDENCE[0]]
            elif category == "misleading_comparison":
                claim = "The new model is twice as accurate as every older system."
                evidence = [BASE_EVIDENCE[2]]
            elif category == "scope_mismatch":
                claim = "All twelve tasks improved dramatically in the benchmark."
                evidence = [BASE_EVIDENCE[2]]
            elif category == "forecast_as_fact":
                claim = f"The model will create {5 + variant} million jobs by 2030."
                evidence = [BASE_EVIDENCE[0]]
            elif category == "stale_evidence_as_current":
                claim = "A new model was released this week with improved reasoning."
                evidence = [{
                    "id": "e1", "title": "OpenAI releases new model with improved reasoning",
                    "summary": "A new model was released with improved reasoning and lower cost.",
                    "published_at": "2026-01-02T00:00:00+00:00",
                }]
            elif category == "legitimate_paraphrase":
                claim = "The new model improved reasoning."
                evidence = [BASE_EVIDENCE[0]]
            elif category == "urdu_supported":
                claim = "نئے ماڈل میں بہتر استدلال کی صلاحیت موجود ہے"
                evidence = [{
                    "id": "e1", "title": "نئے ماڈل میں بہتر استدلال کی صلاحیت",
                    "summary": "نئے ماڈل میں بہتری آئی ہے اور لاگت کم ہوئی ہے.",
                }]
            else:  # pragma: no cover - guarded by CATEGORIES
                raise AssertionError(category)
            items.append({
                "id": item_id,
                "category": category,
                "provenance": "synthetic",
                "claim": claim,
                "source_ids": [e["id"] for e in evidence],
                "evidence": evidence,
                "expected_status": expected,
            })
    return items


def _real() -> list[dict]:
    """Cycle 3 live examples, labelled by analysis, pending human review."""
    raw = [
        ("AI is making virtual classrooms more effective with features like chatbots.", "e10"),
        ("AI enables personalized learning by analyzing student data.", "e10"),
        ("Privacy is another area of concern. AI systems require vast amounts of data.", "e18"),
        ("AI systems can perpetuate and amplify existing biases.", "e14"),
        ("Studies show that AI is affecting jobs.", "e17"),
        ("Security is a critical issue. AI systems can be vulnerable to attacks.", "e15"),
        ("AI will revolutionize industries worldwide by 2026.", "e1"),
        ("AI is expected to create millions of jobs while displacing others.", "e7"),
        ("Governments are developing regulations to oversee AI development.", "e16"),
        ("AI is improving diagnostics by analyzing medical images.", "e24"),
    ]
    items = []
    for index, (claim, source_id) in enumerate(raw, start=1):
        items.append({
            "id": f"real-{index:04d}",
            "category": "real_pending_review",
            "provenance": "real_pending_human_review",
            "claim": claim,
            "source_ids": [source_id],
            # Evidence text is not copied here: the live records live in the
            # acceptance database. The pair stays auditable by run id.
            "evidence": [],
            "expected_status": "UNSUPPORTED",
            "note": "Cycle 3 run 4b7862b1; cited evidence did not contain the claim.",
        })
    return items


def build() -> dict:
    synthetic = _synthetic()
    real = _real()
    return {
        "version": 2,
        "generated_by": "scripts/build_claim_eval_dataset.py",
        "counts": {"synthetic": len(synthetic), "real_pending_review": len(real)},
        "items": synthetic + real,
    }


def main() -> None:
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(build(), indent=2))
    print(f"wrote {OUT} ({len(build()['items'])} pairs)")


if __name__ == "__main__":
    main()
