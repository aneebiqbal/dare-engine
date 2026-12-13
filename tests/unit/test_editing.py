"""Mission 018 typed editing commands: validation, revision, transactions."""
import pathlib
import sys

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[2]
API = str(ROOT / "api")
if API not in sys.path:
    sys.path.insert(0, API)

from app import editing  # noqa: E402


def _plan():
    return {
        "idea_id": "i-1", "title": "t", "revision": 3,
        "planned_duration_seconds": 6.0,
        "items": [
            {"index": 1, "scene": "A", "source_start": 0.0, "source_end": 3.0,
             "timeline_start": 0.0, "timeline_end": 3.0, "caption": "a", "speed": 1.0},
            {"index": 2, "scene": "B", "source_start": 3.0, "source_end": 6.0,
             "timeline_start": 3.0, "timeline_end": 6.0, "caption": "b", "speed": 1.0},
        ],
        "camera": {"regions": []}, "style": None,
    }


def _ctx(**kw):
    base = {"ownership_ok": True, "idea_id": "i-1", "revision": 3, "source_duration": 6.0}
    base.update(kw)
    return base


def test_add_zoom_is_clamped_and_versioned():
    plan = editing.apply_command(_plan(), {
        "op": "add_zoom", "start": 1.0, "end": 2.0, "focus_x": 0.5,
        "focus_y": 0.5, "zoom": 9.0}, _ctx())
    assert plan["revision"] == 4
    region = plan["camera"]["regions"][0]
    assert region["zoom"] <= 2.5
    assert region["start"] == 1.0 and region["end"] == 2.0


def test_add_zoom_rejects_a_region_outside_the_recording():
    with pytest.raises(editing.EditingError):
        editing.apply_command(_plan(), {
            "op": "add_zoom", "start": 7.0, "end": 9.0, "zoom": 2.0}, _ctx())


def test_add_zoom_clamps_a_partially_outside_region():
    plan = editing.apply_command(_plan(), {
        "op": "add_zoom", "start": 5.0, "end": 9.0, "zoom": 2.0}, _ctx())
    assert plan["camera"]["regions"][0]["end"] == 6.0


def test_modify_and_remove_zoom():
    plan = editing.apply_command(_plan(), {
        "op": "add_zoom", "id": "z1", "start": 1.0, "end": 2.0, "zoom": 2.0}, _ctx())
    plan = editing.apply_command(plan, {"op": "modify_zoom", "id": "z1", "zoom": 1.5},
                                 _ctx(revision=4))
    assert plan["camera"]["regions"][0]["zoom"] == 1.5
    plan = editing.apply_command(plan, {"op": "remove_zoom", "id": "z1"}, _ctx(revision=5))
    assert plan["camera"]["regions"] == []
    with pytest.raises(editing.EditingError):
        editing.apply_command(plan, {"op": "remove_zoom", "id": "z1"}, _ctx(revision=6))


def test_trim_clip_reindexes_the_timeline():
    plan = editing.apply_command(_plan(), {
        "op": "trim_clip", "index": 1, "source_start": 0.0, "source_end": 2.0}, _ctx())
    items = plan["items"]
    assert items[0]["source_end"] == 2.0
    assert items[1]["timeline_start"] == 2.0
    assert plan["planned_duration_seconds"] == 5.0


def test_split_clip_makes_two_clips():
    plan = editing.apply_command(_plan(), {
        "op": "split_clip", "index": 1, "at": 1.5}, _ctx())
    assert len(plan["items"]) == 3
    assert plan["items"][0]["source_end"] == 1.5
    assert plan["items"][1]["source_start"] == 1.5
    assert [i["index"] for i in plan["items"]] == [1, 2, 3]


def test_reorder_and_remove_clips():
    plan = editing.apply_command(_plan(), {"op": "reorder_clips", "order": [2, 1]}, _ctx())
    assert [i["scene"] for i in plan["items"]] == ["B", "A"]
    plan = editing.apply_command(plan, {"op": "remove_clip", "index": 1}, _ctx(revision=4))
    assert len(plan["items"]) == 1 and plan["items"][0]["scene"] == "A"


def test_reorder_requires_a_permutation():
    with pytest.raises(editing.EditingError):
        editing.apply_command(_plan(), {"op": "reorder_clips", "order": [1]}, _ctx())


def test_set_speed_shortens_the_clip():
    plan = editing.apply_command(_plan(), {"op": "set_speed", "index": 1, "speed": 2.0}, _ctx())
    assert plan["items"][0]["timeline_end"] == 1.5
    assert plan["items"][1]["timeline_start"] == 1.5
    assert plan["planned_duration_seconds"] == 4.5
    with pytest.raises(editing.EditingError):
        editing.apply_command(plan, {"op": "set_speed", "index": 1, "speed": 9.0}, _ctx(revision=4))


def test_style_commands_validate():
    plan = editing.apply_command(_plan(), {
        "op": "set_style", "style": {"aspect": "1:1", "padding": 0.1}}, _ctx())
    assert plan["style"]["aspect"] == "1:1"
    with pytest.raises(Exception):
        editing.apply_command(plan, {"op": "set_aspect", "aspect": "2:1"}, _ctx(revision=4))
    plan = editing.apply_command(plan, {"op": "set_corner_radius", "cornerRadius": 40},
                                 _ctx(revision=4))
    assert plan["style"]["cornerRadius"] == 40


def test_revision_and_ownership_are_enforced():
    with pytest.raises(editing.EditingError):
        editing.apply_command(_plan(), {"op": "clear_zooms"}, _ctx(revision=99))
    with pytest.raises(editing.EditingError):
        editing.apply_command(_plan(), {"op": "clear_zooms"}, _ctx(ownership_ok=False))
    with pytest.raises(editing.EditingError):
        editing.apply_command(_plan(), {"op": "clear_zooms"},
                              _ctx(idea_id="other"))


def test_unsupported_command_is_rejected():
    with pytest.raises(editing.EditingError):
        editing.apply_command(_plan(), {"op": "rm_rf_everything"}, _ctx())


def test_transaction_is_atomic_and_bumps_revision_once():
    commands = [
        {"op": "set_speed", "index": 1, "speed": 2.0},
        {"op": "set_speed", "index": 99, "speed": 2.0},  # invalid
    ]
    with pytest.raises(editing.EditingError):
        editing.apply_transaction(_plan(), commands, _ctx())
    plan = editing.apply_transaction(_plan(), [
        {"op": "set_speed", "index": 1, "speed": 2.0},
        {"op": "add_zoom", "start": 0.0, "end": 1.0, "zoom": 2.0},
    ], _ctx())
    assert plan["revision"] == 4
    assert plan["items"][0]["timeline_end"] == 1.5
    assert len(plan["camera"]["regions"]) == 1


def test_propose_does_not_mutate_the_input():
    base = _plan()
    snapshot = repr(base)
    editing.propose(base, [{"op": "clear_zooms"}], _ctx())
    assert repr(base) == snapshot
