"""Mission 014 assisted preparation: deterministic, no model, no DB."""
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[2]
API = str(ROOT / "api")
if API not in sys.path:
    sys.path.insert(0, API)

from app import creator_execution as ce  # noqa: E402
from app import invention_package as ip  # noqa: E402


def idea(mechanism="build_ridiculous", **kw):
    base = {
        "id": "i-1",
        "title": "A slot machine that refuses to pay out",
        "concept": {
            "premise": "A slot machine that pays out in exposure instead of money.",
            "demonstration": "Spin the reels and read the payout rule.",
            "visible_result": "The machine refusing to pay cash, on screen.",
            "mechanism": mechanism,
            "experiment_status": "PROPOSED_EXPERIMENT",
        },
        "script": {},
    }
    base.update(kw)
    return base


def test_package_carries_every_required_section():
    package = ip.invention_package(idea(), ce.normalize_prefs(None))
    for key in ("minimum_viable_invention", "functionality", "visual_design", "tools",
                "coding_agent_prompt", "demonstration_steps", "recording_opportunities",
                "test_procedure", "demo", "outcome"):
        assert key in package, key
    assert package["demo"]["available"] is True
    assert package["demo"]["kind"] == "ridiculous_app"
    assert "We will see" in package["outcome"]


def test_prompt_is_scoped_and_never_promises_a_result():
    package = ip.invention_package(idea())
    prompt = package["coding_agent_prompt"]
    assert "ONE HTML file" in prompt
    assert "Do not invent a result" in prompt
    assert "slot machine" in prompt.lower()


def test_demo_html_is_self_contained_and_carries_the_title():
    html = ip.demo_html(idea())
    assert html and "slot machine" in html
    assert "<script>" in html and "onclick" in html
    assert "http://" not in html and "https://" not in html  # no network calls


def test_demo_counter_is_numeric_from_the_start():
    html = ip.demo_html(idea(mechanism="misconception"))
    assert html and 'data-n="0"' in html
    assert "split(': ')" not in html


def test_typing_concepts_get_a_real_typing_widget():
    typing = idea(concept={"premise": "A keyboard that throws every letter off screen.",
                           "demonstration": "Type and watch the letters fly.",
                           "visible_result": "Scattered letters.",
                           "mechanism": "build_ridiculous"})
    html = ip.demo_html(typing)
    assert html and "requestAnimationFrame" in html
    assert ip.invention_package(typing)["demo"]["kind"] == "keyboard_physics"


def test_mechanisms_that_need_a_person_report_no_fake_demo():
    package = ip.invention_package(idea(mechanism="let_someone_test"))
    assert package["demo"]["available"] is False
    assert package["demo"]["kind"] is None
    assert ip.demo_html(idea(mechanism="let_someone_test")) is None


def test_assembly_plan_is_honest_about_footage():
    script = {"narrative": [
        {"beat": "Hook", "role": "curiosity", "duration_seconds": 5,
         "narration": "Watch this.", "visual": "The reels"},
        {"beat": "Result", "role": "payoff", "duration_seconds": 8,
         "narration": "It refused.", "visual": "The payout line"},
    ]}
    bare = ce.assembly_plan(idea(), script)
    assert bare["draft"]["available"] is False
    assert "No recording" in bare["draft"]["reason"]
    with_clip = ce.assembly_plan(idea(recording_id="rec-1"), script)
    assert with_clip["draft"]["available"] is True
    assert [c["clip"] for c in with_clip["clips"]] == [1, 2]
    assert with_clip["clips"][0]["keep"]


def test_shelf_reports_explored_and_future_collections():
    a = idea(id="a", title="The cheap smart plug lie", script_state="ready")
    b = idea(id="b", title="A drone tour of the lab", production_effort="high",
             concept={"premise": "Fly a drone.", "demonstration": "Drone footage.",
                      "visible_result": "Aerial."})
    shelf = ce.audit_shelf([a, b], None)
    assert [row["id"] for row in shelf["already_explored"]] == ["a"]
    assert shelf["future_projects"][0]["id"] == "b"
    assert shelf["preserved"] is True
