"""Journey certification definitions for Clipdesk Journeys A–J.

Dry-run validates structure and emits an honest report (``certified=false``).
Live mode runs real checks when prerequisites are met; it never fabricates pass.
"""
from __future__ import annotations

import datetime as dt
import json
import os
import re
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from typing import Any, Callable, Literal

SCHEMA_VERSION = 1
JOURNEY_LETTERS = tuple("ABCDEFGHIJ")

StepStatus = Literal["planned", "passed", "failed", "skipped", "unavailable"]
JourneyStatus = Literal[
    "dry_run_only", "passed", "failed", "skipped", "unavailable", "partial"
]
ReportMode = Literal["dry_run", "live"]


@dataclass(frozen=True)
class JourneyStep:
    id: str
    description: str
    expected_artifacts: tuple[str, ...] = ()


@dataclass(frozen=True)
class Criterion:
    id: str
    description: str
    check: Callable[[dict[str, Any] | None, ReportMode], tuple[bool, str]] = field(
        compare=False, hash=False
    )
    """Hermetic evaluator for dry-run and live evidence. Returns (ok, detail)."""


@dataclass(frozen=True)
class JourneyDefinition:
    id: str
    title: str
    summary: str
    reference: str
    steps: tuple[JourneyStep, ...]
    criteria: tuple[Criterion, ...]
    requires: tuple[str, ...] = ()
    reference_run_id: str | None = None


def _dry_ok_live_needs(keys: tuple[str, ...]) -> Callable[..., tuple[bool, str]]:
    def _check(evidence: dict[str, Any] | None, mode: ReportMode) -> tuple[bool, str]:
        if mode == "dry_run":
            return True, "criterion listed for live evaluation"
        if not evidence:
            return False, "no live evidence"
        missing = [k for k in keys if evidence.get(k) in (None, "", [], {})]
        if missing:
            return False, f"missing fields: {', '.join(missing)}"
        return True, "evidence present"

    return _check


def _min_int(key: str, minimum: int, *, allow_equal: bool = True) -> Callable[..., tuple[bool, str]]:
    def _check(evidence: dict[str, Any] | None, mode: ReportMode) -> tuple[bool, str]:
        if mode == "dry_run":
            return True, f"live requires {key} >= {minimum}"
        if not evidence:
            return False, "no live evidence"
        val = evidence.get(key)
        if not isinstance(val, (int, float)):
            return False, f"{key} not numeric"
        ok = val >= minimum if allow_equal else val > minimum
        return ok, f"{key}={val} (need >= {minimum})"

    return _check


def _exact_int(key: str, value: int) -> Callable[..., tuple[bool, str]]:
    def _check(evidence: dict[str, Any] | None, mode: ReportMode) -> tuple[bool, str]:
        if mode == "dry_run":
            return True, f"live requires {key} == {value}"
        if not evidence:
            return False, "no live evidence"
        val = evidence.get(key)
        ok = val == value
        return ok, f"{key}={val} (need {value})"

    return _check


def _bool_true(key: str) -> Callable[..., tuple[bool, str]]:
    def _check(evidence: dict[str, Any] | None, mode: ReportMode) -> tuple[bool, str]:
        if mode == "dry_run":
            return True, f"live requires {key}=true"
        if not evidence:
            return False, "no live evidence"
        ok = evidence.get(key) is True
        return ok, f"{key}={evidence.get(key)}"

    return _check


def _no_fake_success() -> Callable[..., tuple[bool, str]]:
    def _check(evidence: dict[str, Any] | None, mode: ReportMode) -> tuple[bool, str]:
        if mode == "dry_run":
            return True, "live checks honest empty / partial classification"
        if not evidence:
            return False, "no live evidence"
        if evidence.get("ideas_count", -1) == 0:
            outcome = evidence.get("outcome")
            if outcome in ("COMPLETE", "done"):
                return False, "zero ideas must not classify as complete success"
        return True, "empty outcome is honest"

    return _check


JOURNEYS: dict[str, JourneyDefinition] = {
    "A": JourneyDefinition(
        id="A",
        title="Existing channel research",
        summary="Research on an established channel/topic with demand signals and gap follow-ups.",
        reference="docs/m2-status-report.md §5 (Journey A, run 719f7f67…)",
        reference_run_id="719f7f67",
        requires=("api", "worker", "dev_auth"),
        steps=(
            JourneyStep(
                "a1",
                "Select an existing channel with persona/strategy context.",
                ("channel_id", "persona_version"),
            ),
            JourneyStep(
                "a2",
                "Run topic research and wait for a terminal run status.",
                ("research_run_id", "run_status", "counters"),
            ),
            JourneyStep(
                "a3",
                "Verify ideas include demand evidence and director verdicts.",
                ("ideas_json", "demand_links"),
            ),
        ),
        criteria=(
            Criterion("a_terminal", "Run reaches a terminal status", _dry_ok_live_needs(("run_status",))),
            Criterion("a_ideas", "At least one idea saved", _min_int("ideas_count", 1)),
            Criterion("a_demand", "Observed demand signals recorded", _min_int("demand_observed", 1)),
            Criterion("a_viable", "At least one VIABLE director verdict", _min_int("viable_count", 1)),
        ),
    ),
    "B": JourneyDefinition(
        id="B",
        title="Different niche (Retro arcade)",
        summary="A second niche produces multiple VIABLE ideas without AI fallback.",
        reference="docs/m2-status-report.md §5, benchmarks/opportunity_eval/journey_b.json",
        reference_run_id="e19867ea",
        requires=("api", "worker", "dev_auth"),
        steps=(
            JourneyStep("b1", "Use a gaming/retro topic distinct from Journey A.", ("topic_name",)),
            JourneyStep("b2", "Complete research with scripts for qualified ideas.", ("run_status", "counters")),
            JourneyStep("b3", "Export evaluation snapshot.", ("benchmarks/opportunity_eval/journey_b.json",)),
        ),
        criteria=(
            Criterion("b_ideas", "Five ideas saved", _min_int("ideas_count", 5)),
            Criterion("b_viable", "All saved ideas VIABLE", _bool_true("all_viable")),
            Criterion("b_no_fallback", "No AI fallback flag", _bool_true("no_ai_fallback")),
        ),
    ),
    "C": JourneyDefinition(
        id="C",
        title="New planned channel",
        summary="Wizard creates a planned channel with persona and strategy v1 (no YouTube OAuth).",
        reference="docs/m2-status-report.md §5 (channel c7fa3a5b…)",
        requires=("api", "dev_auth"),
        steps=(
            JourneyStep("c1", "Create a planned channel through the API/wizard.", ("channel_id",)),
            JourneyStep("c2", "Persist persona and strategy version 1.", ("persona_version", "strategy_version")),
            JourneyStep("c3", "Channel lists on /me/channels without OAuth attach.", ("channel_list_entry",)),
        ),
        criteria=(
            Criterion("c_created", "Channel id returned", _dry_ok_live_needs(("channel_id",))),
            Criterion("c_persona", "Persona version >= 1", _min_int("persona_version", 1)),
            Criterion("c_strategy", "Strategy version >= 1", _min_int("strategy_version", 1)),
        ),
    ),
    "D": JourneyDefinition(
        id="D",
        title="Bilingual planned channel",
        summary="Urdu/English cooking channel with bilingual topic metadata.",
        reference="docs/m2-status-report.md §5 (topic 2ff2e8df…, journey-cd-director.jpg)",
        requires=("api", "dev_auth"),
        steps=(
            JourneyStep("d1", "Create bilingual channel (language/region fields).", ("channel_id",)),
            JourneyStep("d2", "Add cooking topic with Urdu/English packaging hints.", ("topic_id",)),
            JourneyStep("d3", "Research produces ideas with persona-shaped angles.", ("ideas_json",)),
        ),
        criteria=(
            Criterion("d_bilingual", "Channel or topic marks bilingual intent", _dry_ok_live_needs(("language",))),
            Criterion("d_ideas", "At least two ideas after research", _min_int("ideas_count", 2)),
        ),
    ),
    "E": JourneyDefinition(
        id="E",
        title="Deep research (deepen)",
        summary="POST /ideas/{id}/deepen appends an immutable script version; honest when no new sources.",
        reference="docs/m2-status-report.md §6 (idea 3876bfc6… → v2)",
        requires=("api", "worker", "dev_auth"),
        steps=(
            JourneyStep("e1", "Pick a VIABLE idea with an existing script.", ("idea_id",)),
            JourneyStep("e2", "Call deepen and wait for HTTP completion.", ("deepen_status", "elapsed_s")),
            JourneyStep("e3", "Verify new video_idea_versions row.", ("script_version", "revised")),
        ),
        criteria=(
            Criterion("e_http", "Deepen returns HTTP 200", _bool_true("http_200")),
            Criterion("e_version", "Script version increments when revised", _dry_ok_live_needs(("script_version",))),
            Criterion(
                "e_honest_empty",
                "Zero new sources yields revised=false with explicit reason",
                _dry_ok_live_needs(("revised",)),
            ),
        ),
    ),
    "F": JourneyDefinition(
        id="F",
        title="Insufficient evidence (honest empty)",
        summary="Obscure topic yields zero evidence and zero ideas without silent success.",
        reference="docs/m2-status-report.md §5 (run d223cf1b…)",
        reference_run_id="d223cf1b",
        requires=("api", "worker", "dev_auth"),
        steps=(
            JourneyStep("f1", "Run research on a deliberately sparse topic label.", ("topic_name",)),
            JourneyStep("f2", "Confirm counters show zero evidence/candidates.", ("counters",)),
            JourneyStep("f3", "UI/feed classifies as needs attention, not Done.", ("outcome",)),
        ),
        criteria=(
            Criterion("f_zero_evidence", "Zero evidence retrieved", _exact_int("evidence_count", 0)),
            Criterion("f_zero_ideas", "Zero ideas saved", _exact_int("ideas_count", 0)),
            Criterion("f_honest", "No fake complete outcome", _no_fake_success()),
        ),
    ),
    "G": JourneyDefinition(
        id="G",
        title="Multi-tenant isolation",
        summary="Second user cannot read or modify another channel's data.",
        reference="docs/m2-status-report.md §5.1",
        requires=("api", "dev_auth"),
        steps=(
            JourneyStep("g1", "User A creates or owns channel with an idea.", ("channel_a_id", "idea_a_id")),
            JourneyStep("g2", "User B lists channels and ideas (must be empty of A).", ("iso_channels",)),
            JourneyStep("g3", "User B GET/PATCH A's resources returns 404.", ("isolation_404",)),
        ),
        criteria=(
            Criterion("g_empty", "Iso user channels list empty", _bool_true("iso_channels_empty")),
            Criterion("g_ideas", "Iso user ideas list empty", _bool_true("iso_ideas_empty")),
            Criterion("g_404", "Cross-tenant idea detail 404", _bool_true("cross_tenant_404")),
        ),
    ),
    "H": JourneyDefinition(
        id="H",
        title="Browser creator workspace",
        summary="Chromium journeys: sign-in, live research progress, idea dialog, script editor, production.",
        reference="docs/browser-certification.md",
        requires=("api", "web", "playwright", "dev_auth"),
        steps=(
            JourneyStep("h1", "Launch app and dev sign-in.", ("screenshot_signin",)),
            JourneyStep("h2", "Observe live research stage chips and Cancel.", ("screenshot_research",)),
            JourneyStep("h3", "Open idea, edit script to V2, production panel.", ("journey-results.json",)),
        ),
        criteria=(
            Criterion("h_playwright", "qa_journeys journey completes", _bool_true("qa_journey_ok")),
            Criterion("h_claims", "Claim badges visible on idea detail", _dry_ok_live_needs(("claims_visible",))),
        ),
    ),
    "I": JourneyDefinition(
        id="I",
        title="Production and PDF export",
        summary="Production panel, checklist, and dossier/PDF export for an approved idea.",
        reference="docs/browser-certification.md (journeys 6–9), docs/engineering/round4-rules.md (agent I)",
        requires=("api", "dev_auth"),
        steps=(
            JourneyStep("i1", "Open production panel for an idea.", ("production_status",)),
            JourneyStep("i2", "Export production book / dossier PDF.", ("pdf_bytes",)),
            JourneyStep("i3", "PDF is application/pdf with non-zero size.", ("content_type",)),
        ),
        criteria=(
            Criterion("i_routes", "OpenAPI lists production/export routes", _bool_true("routes_present")),
            Criterion("i_pdf", "PDF export returns 200 and bytes", _dry_ok_live_needs(("pdf_bytes",))),
        ),
    ),
    "J": JourneyDefinition(
        id="J",
        title="Full creator OS certification gate",
        summary="End-to-end harness plus live source/model probes (launch readiness).",
        reference="scripts/e2e_creative_journey.py, docs/sprint-2026-12-05-gateway-recovery-directions.md",
        requires=("api", "worker", "dev_auth", "network_optional"),
        steps=(
            JourneyStep("j1", "Run e2e_creative_journey against isolated API (real or simulated device labelled).", ("report.json",)),
            JourneyStep("j2", "Optional live source certification (app.certify).", ("certify_sources.json",)),
            JourneyStep("j3", "Optional local model benchmark when Ollama available.", ("certify_model.json",)),
        ),
        criteria=(
            Criterion("j_e2e", "e2e harness exits 0 when executed", _bool_true("e2e_ok")),
            Criterion("j_labelled", "Simulated device output labelled SIMULATED", _bool_true("simulation_labelled")),
        ),
    ),
}


def validate_definitions() -> list[str]:
    """Return structural errors; empty list means definitions are valid."""
    errors: list[str] = []
    if set(JOURNEYS) != set(JOURNEY_LETTERS):
        missing = sorted(set(JOURNEY_LETTERS) - set(JOURNEYS))
        extra = sorted(set(JOURNEYS) - set(JOURNEY_LETTERS))
        if missing:
            errors.append(f"missing journeys: {''.join(missing)}")
        if extra:
            errors.append(f"unexpected journeys: {''.join(extra)}")
    for jid, defn in JOURNEYS.items():
        if defn.id != jid:
            errors.append(f"journey {jid} id mismatch {defn.id}")
        if not defn.steps:
            errors.append(f"journey {jid} has no steps")
        if not defn.criteria:
            errors.append(f"journey {jid} has no criteria")
        for step in defn.steps:
            if not re.match(r"^[a-j]\d+$", step.id):
                errors.append(f"journey {jid} step id {step.id!r} invalid")
    return errors


def journey_definition_dict(defn: JourneyDefinition) -> dict[str, Any]:
    return {
        "id": defn.id,
        "title": defn.title,
        "summary": defn.summary,
        "reference": defn.reference,
        "reference_run_id": defn.reference_run_id,
        "requires": list(defn.requires),
        "steps": [
            {
                "id": s.id,
                "description": s.description,
                "expected_artifacts": list(s.expected_artifacts),
            }
            for s in defn.steps
        ],
        "criteria": [{"id": c.id, "description": c.description} for c in defn.criteria],
    }


def evaluate_criteria(
    defn: JourneyDefinition,
    mode: ReportMode,
    evidence: dict[str, Any] | None,
) -> tuple[list[dict[str, Any]], bool]:
    results: list[dict[str, Any]] = []
    all_ok = True
    for crit in defn.criteria:
        ok, detail = crit.check(evidence, mode)
        results.append(
            {"id": crit.id, "description": crit.description, "passed": ok, "detail": detail}
        )
        if not ok:
            all_ok = False
    return results, all_ok


def build_journey_entry(
    defn: JourneyDefinition,
    mode: ReportMode,
    evidence: dict[str, Any] | None = None,
    *,
    status: JourneyStatus | None = None,
    notes: str = "",
) -> dict[str, Any]:
    crit_results, crit_ok = evaluate_criteria(defn, mode, evidence)
    if status is None:
        if mode == "dry_run":
            status = "dry_run_only"
        elif evidence and evidence.get("status") == "unavailable":
            status = "unavailable"
        elif crit_ok:
            status = "passed"
        else:
            status = "failed"
    certified = mode == "live" and status == "passed"
    evidence_kind: Literal["unit", "live"] = "unit" if mode == "dry_run" else "live"
    return {
        "id": defn.id,
        "title": defn.title,
        "status": status,
        "certified": certified,
        "evidence_kind": evidence_kind,
        "definition": journey_definition_dict(defn),
        "criteria_results": crit_results,
        "evidence": evidence or {},
        "notes": notes,
    }


def build_report(
    mode: ReportMode,
    journeys: list[dict[str, Any]],
    *,
    environment: dict[str, Any] | None = None,
) -> dict[str, Any]:
    summary = {"total": len(journeys), "passed": 0, "failed": 0, "skipped": 0, "unavailable": 0, "dry_run_only": 0}
    for j in journeys:
        st = j.get("status", "")
        if st in summary:
            summary[st] += 1
        elif st == "partial":
            summary["failed"] += 1
    certified = mode == "live" and summary["passed"] == summary["total"] and summary["total"] > 0
    return {
        "schema_version": SCHEMA_VERSION,
        "mode": mode,
        "certified": certified,
        "generated_at": dt.datetime.now(dt.timezone.utc).isoformat(),
        "environment": environment or {},
        "summary": summary,
        "journeys": journeys,
    }


def dry_run_report(selected: tuple[str, ...] | None = None) -> dict[str, Any]:
    errors = validate_definitions()
    if errors:
        raise ValueError("; ".join(errors))
    letters = selected or JOURNEY_LETTERS
    journeys = [
        build_journey_entry(JOURNEYS[j], "dry_run", notes="Dry-run: definition only, not live certified.")
        for j in letters
        if j in JOURNEYS
    ]
    return build_report("dry_run", journeys, environment={"network": False, "executed": False})


def _http_json(url: str, timeout: float = 5.0) -> tuple[int, Any]:
    try:
        with urllib.request.urlopen(url, timeout=timeout) as resp:
            body = resp.read()
            return resp.status, json.loads(body) if body else None
    except urllib.error.HTTPError as exc:
        raw = exc.read()
        try:
            payload = json.loads(raw) if raw else None
        except json.JSONDecodeError:
            payload = raw.decode("utf-8", "replace") if raw else None
        return exc.code, payload
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as exc:
        return 0, {"error": str(exc)}


def live_check_openapi_routes(api_base: str, needles: tuple[str, ...]) -> dict[str, Any]:
    status, spec = _http_json(f"{api_base.rstrip('/')}/openapi.json")
    paths = list((spec or {}).get("paths", {})) if status == 200 and isinstance(spec, dict) else []
    found = {n: any(n in p for p in paths) for n in needles}
    return {"openapi_status": status, "routes_present": all(found.values()), "route_hits": found}


def serialize_report(report: dict[str, Any], indent: int = 2) -> str:
    return json.dumps(report, indent=indent, ensure_ascii=False)


@dataclass
class LiveContext:
    api_url: str = field(default_factory=lambda: os.environ.get("CLIPDESK_API_URL", ""))
    web_url: str = field(default_factory=lambda: os.environ.get("CLIPDESK_WEB_URL", ""))
    allow_long: bool = False
    run_e2e: bool = False
    run_browser: bool = False


def missing_prerequisites(defn: JourneyDefinition, ctx: LiveContext) -> str | None:
    req = set(defn.requires)
    if "api" in req and not ctx.api_url:
        return "CLIPDESK_API_URL not set"
    if "web" in req and not ctx.web_url:
        return "CLIPDESK_WEB_URL not set"
    if "playwright" in req and not ctx.run_browser:
        return "browser journeys disabled (pass --browser)"
    if defn.id == "J" and not ctx.run_e2e:
        return "Journey J e2e harness disabled (pass --e2e)"
    if "worker" in req and not ctx.allow_long:
        return "long-running worker journeys disabled (pass --allow-long-runs)"
    return None