"""Mission 015 real capture + grounded understanding: pure helpers."""
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[2]
API = str(ROOT / "api")
if API not in sys.path:
    sys.path.insert(0, API)

from app.recordings import grounded_lines  # noqa: E402


def test_grounded_lines_keep_only_spoken_words():
    transcript = [
        {"start": 0.0, "end": 0.4, "text": "I"},
        {"start": 0.4, "end": 0.8, "text": "made"},
        {"start": 0.8, "end": 1.2, "text": "a"},
        {"start": 1.2, "end": 1.6, "text": "keyboard"},
        {"start": 1.7, "end": 2.1, "text": "that"},
        {"start": 2.1, "end": 2.5, "text": "attacks"},
        {"start": 2.5, "end": 2.9, "text": "you"},
    ]
    lines = grounded_lines(transcript)
    assert lines == ["I made a keyboard that attacks you"]


def test_grounded_lines_never_invent_a_result():
    transcript = [{"start": 0.0, "end": 0.5, "text": "it"},
                  {"start": 0.5, "end": 1.0, "text": "did"},
                  {"start": 1.0, "end": 1.5, "text": "not"},
                  {"start": 1.5, "end": 2.0, "text": "work"}]
    lines = grounded_lines(transcript)
    assert lines == ["it did not work"]
    # The words are the speaker's; nothing about a result was added.
    assert "win" not in " ".join(lines)


def test_grounded_lines_empty_when_silent():
    assert grounded_lines([]) == []
    assert grounded_lines(None) == []


# --- Mission 032.2: honest analysis state ---------------------------------

def test_analysis_state_ready_without_a_job():
    from app import recordings

    out = recordings.analysis_state({"id": "u"}, "r", None, {})
    assert out["state"] == "ready"
    assert out["manual_editing"] is True
    assert "edit" in out["action"].lower()


def test_analysis_state_complete_when_results_exist():
    from app import recordings

    out = recordings.analysis_state(
        {"id": "u"}, "r", {"state": "done", "stage": None, "error": None},
        {"transcript": [{"text": "hello"}], "moments": []})
    assert out["state"] == "complete"
    assert out["advanced"] is True


def test_analysis_state_silent_take_is_not_a_failure():
    from app import recordings

    out = recordings.analysis_state(
        {"id": "u"}, "r", {"state": "done", "stage": None, "error": None}, {})
    assert out["state"] == "complete_silent"


def test_analysis_state_queued_without_inference_asks_for_connection(monkeypatch):
    from app import execution, recordings

    monkeypatch.setattr(execution, "can_infer", lambda: False)
    out = recordings.analysis_state(
        {"id": "u"}, "r", {"state": "queued", "stage": None, "error": None}, {})
    assert out["state"] == "connect_intelligence"
    assert out["manual_editing"] is True


def test_analysis_state_queued_with_a_paired_offline_computer_waits(monkeypatch):
    from app import execution, recordings

    monkeypatch.setattr(execution, "can_infer", lambda: True)
    monkeypatch.setattr(execution, "mode", lambda: execution.REMOTE_WORKER)
    monkeypatch.setattr(recordings, "_device_counts", lambda user_id: (1, 0))
    out = recordings.analysis_state(
        {"id": "u"}, "r", {"state": "queued", "stage": None, "error": None}, {})
    assert out["state"] == "waiting"
    assert "offline" in out["detail"]


def test_analysis_state_running_is_analyzing():
    from app import recordings

    out = recordings.analysis_state(
        {"id": "u"}, "r", {"state": "running", "stage": "transcribing", "error": None}, {})
    assert out["state"] == "analyzing"
    assert "transcribing" in out["detail"]
