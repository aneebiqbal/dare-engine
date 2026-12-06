"""Round 4 / agent G: durable parent pipelines with child steps (app.execution)."""
import pathlib
import sys

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "api"))
sys.path.insert(0, str(ROOT / "shared"))

from app import execution  # noqa: E402


def _steps(*specs):
    return [{"key": k, "state": st, "depends_on": deps, "checkpoint": {}}
            for k, st, deps in specs]


def test_every_kind_has_a_template_of_existing_executors():
    for kind in execution.PIPELINE_KINDS:
        steps = execution.pipeline_template(kind, {})
        assert steps
        for step in steps:
            assert step["action"] in execution.START
    with pytest.raises(ValueError):
        execution.pipeline_template("made_up", {})


def test_channel_intelligence_runs_research_after_the_audit():
    steps = execution.pipeline_template("channel_intelligence", {"interest_id": "i1"})
    assert [s["key"] for s in steps] == ["audit", "research"]
    assert steps[1]["depends_on"] == ["audit"]
    assert steps[1]["params"]["interest_id"] == "i1"


def test_ready_steps_wait_for_their_dependencies():
    steps = _steps(("a", "running", []), ("b", "pending", ["a"]), ("c", "pending", []))
    assert execution.next_actions(steps) == ["c"]
    steps[0]["state"] = "done"
    assert execution.next_actions(steps) == ["b", "c"]


def test_a_failed_dependency_blocks_its_dependents():
    steps = _steps(("a", "failed", []), ("b", "pending", ["a"]), ("c", "pending", ["b"]))
    assert execution.blocked_by_failure(steps) == {"b": "depends on 'a', which is failed"}


def test_parent_state_settles_only_when_every_child_is_terminal():
    assert execution.parent_state(_steps(("a", "done", []), ("b", "running", [])),
                                  "running") == "running"
    assert execution.parent_state(_steps(("a", "done", []), ("b", "skipped", [])),
                                  "running") == "done"
    assert execution.parent_state(_steps(("a", "done", []), ("b", "blocked", [])),
                                  "running") == "failed"
    assert execution.parent_state(_steps(("a", "running", [])), "paused") == "paused"


def test_research_steps_map_run_states_honestly():
    m = execution._RUN_STATE
    assert m["partially_completed"] == "done" and m["waiting"] == "running"
    assert m["interrupted"] == "failed" and m["cancelled"] == "cancelled"


def test_attach_steps_need_their_reference():
    with pytest.raises(execution.StepBlocked):
        execution.START["idea_script"]({"id": "u"}, {"id": "p"}, {})
    assert execution.START["idea_script"]({"id": "u"}, {"id": "p"},
                                          {"idea_id": "x"}) == ("idea_script", "x")
    with pytest.raises(execution.StepBlocked):
        execution.START["topic_research"]({"id": "u"}, {"id": "p", "channel_id": None}, {})


def test_retry_resumes_a_research_run_instead_of_restarting_it():
    import inspect

    src = inspect.getsource(execution.control)
    retry = src[src.index('action == "retry"'):src.index('action == "guide"')]
    assert "resume_topic_run" in retry
    # dependents of the retried step go back to pending with it
    assert "depends_on" in retry


def test_migration_0098_is_additive():
    sql = (ROOT / "api/app/migrations/0098_execution_pipelines.sql").read_text().upper()
    assert "CREATE TABLE IF NOT EXISTS EXECUTION_PIPELINES" in sql
    assert "CREATE TABLE IF NOT EXISTS EXECUTION_STEPS" in sql
    for verb in ("DROP ", "RENAME", "ALTER TABLE"):
        assert verb not in sql
