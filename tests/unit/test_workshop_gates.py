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


def test_a_repeated_id_is_renamed_deterministically():
    """Mission 031: a mechanical repeat is repaired, not regenerated.

    The 4B repeated an id on three consecutive attempts, so the demonstration
    was lost. The first occurrence keeps its name (the element a script's
    ``getElementById`` already resolves); later copies get a numeric suffix.
    """
    html = VALID.replace('<p>Press again to reset.</p>',
                         '<p id="clipdesk-control">Press again to reset.</p>')
    fixed = workshop.dedupe_ids(html)
    assert "duplicate_id" not in gates(fixed)
    assert fixed.count('id="clipdesk-control"') == 1
    assert 'id="clipdesk-control-2"' in fixed
    # The page still works: the control and the result are distinct elements.
    assert 'id="clipdesk-result"' in fixed


def test_a_page_that_ships_a_placeholder_stylesheet_is_refused():
    """Measured 2026-12-17: the extracted page's <style> was only an ellipsis.

    Every structural gate passed, so a sketch was stored as a demonstration.
    """
    html = VALID.replace("<script>", "<style>... our CSS ...</style><script>")
    assert "placeholder_content" in gates(html)


def test_reasoning_prose_around_the_page_is_not_stored():
    """Measured 2026-12-17: the 4B answered with its reasoning, then the page.

    The whole reply was stored, and the quoted requirements inside the prose
    contained ``<button`` and ``id="…"``, so every markup gate passed on text
    that was not a page.
    """
    prose = ("We are creating a single HTML file that is a self-contained demonstration.\n"
             "Requirements: one large control with id \"clipdesk-control\".\n\n"
             "Final code:\n" + VALID + "\nDone.")
    extracted = workshop.extract_html(prose)
    assert extracted == VALID.strip()
    assert "Final code" not in extracted
    assert gates(extracted) == []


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


def test_nine_identical_tiles_are_a_sketch_not_a_demonstration():
    """Measured 2026-12-18: the generated "AI game" cleared its result div and
    appended nine identical 60px tiles. Every structural gate passed. A result
    that carries no words and draws no canvas is a sketch."""
    html = """<!DOCTYPE html><html><body>
<button id="clipdesk-control">Generate Game</button>
<div id="clipdesk-result"></div>
<script>
const result = document.getElementById('clipdesk-result');
document.getElementById('clipdesk-control').addEventListener('click', () => {
  result.innerHTML = '';
  for (let i = 0; i < 9; i += 1) {
    const tile = document.createElement('div');
    tile.style.cssText = 'width:60px;height:60px;background:#d4ff45';
    result.appendChild(tile);
  }
});
</script></body></html>"""
    assert "skeletal_result" in gates(html)


def test_a_generic_counter_for_an_ai_game_concept_is_refused():
    """Measured 2026-12-18: the 4B answered an AI-game-design concept with a
    "Press to Count" counter. Every structural gate passed; the page shared no
    term with the concept, so it was stored as if it demonstrated it."""
    html = """<!DOCTYPE html><html><body>
<button id="clipdesk-control">Press to Count</button>
<div id="clipdesk-result">0</div>
<script>let n=0;document.getElementById('clipdesk-control').addEventListener('click',()=>{n+=1;document.getElementById('clipdesk-result').textContent=n;});</script>
</body></html>"""
    concept = {"premise": "Can an AI design a playable game from one prompt?",
               "demonstration": "Generate a game concept with an AI tool, then build it.",
               "visible_result": "A playable game prototype built from the AI idea."}
    assert workshop.validate_demo(html) == []
    assert workshop.validate_concept_demo(html, concept, "AI Game Design") == ["off_concept"]
    on_concept = html.replace("Press to Count", "Build the AI game").replace(
        "n+=1;", "document.getElementById('clipdesk-result').textContent='Prototype built from the AI idea';")
    assert workshop.validate_concept_demo(on_concept, concept, "AI Game Design") == []


def test_a_fake_progress_bar_is_not_a_demonstration():
    """Measured 2026-12-18: the 8B answered "use AI to design a game" with
    "Step 1 of 10: Building game prototype..." on a timer. It computed nothing
    and showed no artifact, but every structural gate passed."""
    html = """<!DOCTYPE html><html><body>
<button id="clipdesk-control">Generate &amp; Build Game</button>
<div id="clipdesk-result">Ready</div>
<script>
let n=0,total=10;
document.getElementById('clipdesk-control').addEventListener('click',()=>{
  const t=setInterval(()=>{n+=1;document.getElementById('clipdesk-result').textContent='Step '+n+' of '+total+': Building game prototype...';if(n>=total)clearInterval(t);},200);
});
</script></body></html>"""
    assert "fake_progress" in gates(html)


def test_a_result_that_only_cycles_status_words_is_placeholder():
    """Measured 2026-12-18: the 8B answered an AI-game concept with a result
    that cycled 'Concept Generated / Prototype Built / Game Running'. It
    computed nothing and showed no artifact."""
    html = """<!DOCTYPE html><html><body>
<button id="clipdesk-control">Build Game</button>
<div id="clipdesk-result">Ready</div>
<script>
let n=0;
const actions=['Concept Generated','Prototype Built','Game Running'];
document.getElementById('clipdesk-control').addEventListener('click',()=>{
  n+=1; document.getElementById('clipdesk-result').textContent='Build #'+n+': '+actions[n%actions.length];
});
</script></body></html>"""
    assert "status_only_result" in gates(html)


def test_a_result_written_with_inner_html_is_a_real_write():
    """`innerHTML` is how a page composes a rich result.

    Measured 2026-12-19: the 35B produced a paper-bridge page that set
    `result.innerHTML = 'COINS: … | STRESS: CRITICAL'` and was refused as
    skeletal, so a good demonstration never reached the creator.
    """
    html = """<!DOCTYPE html><html><body>
<button id="clipdesk-control">Add coin</button>
<div id="clipdesk-result">Coins: 0</div>
<script>
let coins = 0;
document.getElementById('clipdesk-control').addEventListener('click', () => {
  coins += 1;
  document.getElementById('clipdesk-result').innerHTML =
    'COINS: ' + coins + ' | STRESS: ' + Math.min(coins * 12, 100) + '%';
});
</script></body></html>"""
    assert "skeletal_result" not in gates(html)
