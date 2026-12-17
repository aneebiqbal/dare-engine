"""Workshop demonstration gates (Mission 030).

A generated demonstration is a real artifact, so the deterministic gates are a
release gate: a page that cannot actually demonstrate its concept must never be
stored as if it could. These tests pin every gate the browser run would
otherwise discover late.
"""
import pathlib
import sys

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "api"))
sys.path.insert(0, str(ROOT / "shared"))

from app import workshop  # noqa: E402

VALID = """<!DOCTYPE html><html><body>
<button id="clipdesk-control">Go</button>
<div id="clipdesk-result">0</div>
<p>Press again to reset.</p>
<script>
const btn = document.getElementById('clipdesk-control');
const out = document.getElementById('clipdesk-result');
let n = 0;
btn.addEventListener('click', () => { n += 1; out.textContent = 'Count: ' + n; });
</script>
</body></html>"""


def gates(html):
    return workshop.validate_demo(html)


def test_a_real_demonstration_passes():
    assert gates(VALID) == []


def test_duplicate_ids_are_refused():
    html = VALID.replace('<div id="clipdesk-result">', '<div id="clipdesk-control">')
    assert "duplicate_id" in gates(html)


def test_a_missing_control_is_refused():
    html = VALID.replace('<button id="clipdesk-control">Go</button>', "")
    assert "no_control" in gates(html)


def test_a_missing_result_element_is_refused():
    html = VALID.replace('<div id="clipdesk-result">0</div>', "")
    assert "no_visible_result" in gates(html)


def test_a_script_reading_an_absent_element_is_refused():
    html = VALID.replace("getElementById('clipdesk-result')", "getElementById('count')")
    assert "dangling_element_reference" in gates(html)


def test_a_result_the_script_never_touches_is_refused():
    html = VALID.replace("getElementById('clipdesk-result')", "getElementById('clipdesk-other')")
    assert "unreachable_outcome" in gates(html)


def test_a_json_wrapper_is_not_a_demonstration():
    assert "json_not_html" in gates('{"html": "<button id=\\"clipdesk-control\\">x</button>"}')


def test_an_external_resource_is_refused():
    html = VALID.replace("<body>", '<body><img src="https://example.com/x.png">')
    assert "external_resource" in gates(html)


def test_a_timer_claim_without_a_clock_is_refused():
    html = VALID.replace("Count: ", "Seconds left: ")
    assert "broken_timer" in gates(html)


def test_the_outcome_contract_accepts_a_real_page():
    assert workshop.validate_outcome(VALID, workshop.outcome_contract({})) == []


def test_the_outcome_contract_requires_a_reset_path():
    stripped = VALID.replace("Press again to reset.", "")
    assert "no_reset_path" in workshop.validate_outcome(
        stripped, workshop.outcome_contract({}))


def test_the_outcome_contract_requires_the_payoff_text():
    contract = workshop.outcome_contract({"visible_result": "a calendar full of meetings"})
    assert "payoff_text_absent" in workshop.validate_outcome(VALID, contract)
