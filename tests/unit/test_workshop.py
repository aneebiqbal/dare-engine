"""The Workshop generator/validator contract and its bounded repair loop.

The mismatch this pins down: the validator requires a real ``<button``/``<input``
and a result element whose id/class carries a result word, while the prompt only
asked for "a control" and "a visible result". A page that used a ``<div>`` or
named its result ``#reels`` was rejected for reasons the model could not see.
"""
from __future__ import annotations

import pytest

from app import ai, workshop

GOOD = """<html><body>
<button id="clipdesk-control">Spin</button>
<div id="clipdesk-result">0</div>
<script>document.getElementById('clipdesk-control').onclick = () => {
  document.getElementById('clipdesk-result').textContent = '7';</script>
</body></html>"""

# A real-looking demo that breaks the contract two ways: a div control and a
# result element named after the concept rather than a result word.
BAD = """<html><body>
<div class="spin" onclick="go()">Spin</div>
<div id="reels">0</div>
<script>function go(){ document.getElementById('reels').textContent = '7'; }</script>
</body></html>"""


def test_prompt_states_the_exact_markup_contract():
    prompt = workshop.prompt_for({"title": "T", "premise": "P",
                                  "demonstration": "D", "visible_result": "V"})
    assert '<button id="clipdesk-control">' in prompt
    assert 'id or class containing one of these words' in prompt
    assert "result, out, status, count, log, message" in prompt
    assert "Never use Math.random()" in prompt
    assert "computed from that real input" in prompt


def test_validator_rejects_a_div_control_and_a_non_result_name():
    assert workshop.validate_demo(BAD) == ["no_control", "no_visible_result"]


def test_validator_accepts_the_contract_page():
    assert workshop.validate_demo(GOOD) == []


def test_repair_prompt_names_the_failed_gates():
    prompt = workshop.repair_prompt("BASE", BAD, ["no_control", "no_visible_result"])
    assert prompt.startswith("BASE")
    assert "no_control, no_visible_result" in prompt
    assert '<button id="clipdesk-control">' in prompt
    assert "previous attempt" in prompt


def test_generate_repairs_a_first_failure_and_reports_it(monkeypatch):
    calls = []

    def fake_run_ai(user, page, kind, system, prompt, **kwargs):
        calls.append(prompt)
        return (BAD if len(calls) == 1 else GOOD), False

    monkeypatch.setattr(ai, "run_ai", fake_run_ai)
    html, meta = workshop.generate({"id": "u"}, {"title": "T"})
    assert html == GOOD
    assert meta == {"attempts": 2, "repaired": True, "gates": []}
    assert len(calls) == 2
    assert "no_control" in calls[1]


def test_generate_preserves_the_original_failure_after_bounded_attempts(monkeypatch):
    def fake_run_ai(*args, **kwargs):
        return BAD, False

    monkeypatch.setattr(ai, "run_ai", fake_run_ai)
    with pytest.raises(Exception) as exc:
        workshop.generate({"id": "u"}, {"title": "T"})
    message = str(exc.value)
    assert "no_control" in message and "no_visible_result" in message
    assert "first attempt" in message
    assert "after 3 attempts" in message


def test_generate_does_not_exceed_the_attempt_budget(monkeypatch):
    calls = []

    def fake_run_ai(*args, **kwargs):
        calls.append(1)
        return BAD, False

    monkeypatch.setattr(ai, "run_ai", fake_run_ai)
    with pytest.raises(Exception):
        workshop.generate({"id": "u"}, {"title": "T"}, max_attempts=2)
    assert len(calls) == 2


# --- Mission 023 §7: the outcome contract, not only the markup -----------------

def test_outcome_contract_names_the_real_stages():
    contract = workshop.outcome_contract({
        "premise": "A button that sends meetings.",
        "demonstration": "Press again until the calendar is full.",
        "visible_result": "A calendar full of meetings.",
    })
    assert contract["initial"] == "A button that sends meetings."
    assert contract["payoff"] == "A calendar full of meetings."
    assert "advances" in contract["progression"]
    assert contract["reset"]


def test_outcome_validation_catches_a_page_with_no_reset_path():
    gates = workshop.validate_outcome(GOOD, {"payoff": "a calendar full of meetings"})
    assert "no_reset_path" in gates
    assert "no_contract_control" not in gates


def test_outcome_validation_catches_an_absent_payoff():
    gates = workshop.validate_outcome(GOOD, {"payoff": "fifty eight meetings"})
    assert "payoff_text_absent" in gates


def test_a_custom_ideas_brief_becomes_the_demonstration():
    """A creator's own idea has an empty concept and its brief in `angle`.

    The automatic preparation path used to pass the empty concept, so the model
    was asked for a demonstration of nothing and answered with an unrelated
    page. The brief must reach every concept field.
    """
    idea = {"title": "Paper bridge collapse",
            "angle": "Hang coins from a paper bridge until it folds.",
            "concept": {}}
    concept = workshop.concept_of(idea)
    assert concept["title"] == "Paper bridge collapse"
    assert concept["premise"] == "Paper bridge collapse"
    assert concept["demonstration"] == "Hang coins from a paper bridge until it folds."
    assert concept["visible_result"] == "Hang coins from a paper bridge until it folds."
    prompt = workshop.prompt_for(concept)
    assert "Paper bridge collapse" in prompt
    assert "Hang coins from a paper bridge until it folds." in prompt
