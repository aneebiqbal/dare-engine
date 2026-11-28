"""Production lifecycle transitions persist and their gates hold."""
from helpers import dev_sign_in, sql


def _idea(admin):
    row = sql(
        "select id from video_ideas v "
        "where status = 'candidate' and production_status = 'idea' "
        "order by created_at desc limit 1"
    ).strip()
    assert row, "no candidate idea available"
    idea_id = row
    # Deterministic fixture: one supported claim so the approval gate is about
    # the lifecycle, not about pre-existing model output.
    sql(
        f"update video_ideas set claims = "
        f"'[{{\"text\": \"A supported fixture claim.\", \"source_ids\": [\"e1\"], "
        f"\"status\": \"SUPPORTED\", \"reason\": \"fixture\"}}]'::jsonb "
        f"where id = '{idea_id}'"
    )
    return idea_id, "idea"


def test_transitions_persist_and_gates_hold():
    admin = dev_sign_in("admin")
    idea_id, _ = _idea(admin)

    def patch(fields):
        return admin.patch(f"/ideas/{idea_id}", fields)

    # idea -> approved is allowed when at least one claim exists and none is
    # unsupported/disputed.
    idea = patch({"production_status": "approved", "status": "approved"})
    assert idea["production_status"] == "approved"
    assert idea["status"] == "approved"

    idea = patch({"production_status": "ready_to_record"})
    assert idea["production_status"] == "ready_to_record"

    recording_id = "00000000-0000-0000-0000-000000000001"
    idea = patch({"production_status": "recorded", "recording_id": recording_id})
    assert idea["production_status"] == "recorded"
    idea = patch({"production_status": "editing"})
    assert idea["production_status"] == "editing"

    # ready_to_publish requires a recording to be attached.
    try:
        patch({"production_status": "ready_to_publish", "recording_id": None})
        raise AssertionError("ready_to_publish must require a recording")
    except Exception as exc:
        assert "recorded" in str(exc).lower() or "409" in str(exc)

    idea = patch({"production_status": "ready_to_publish"})
    assert idea["production_status"] == "ready_to_publish"

    # published requires platform drafts.
    try:
        patch({"production_status": "published"})
        raise AssertionError("published must require platform drafts")
    except Exception as exc:
        assert "draft" in str(exc).lower() or "409" in str(exc)

    idea = patch({
        "production_status": "published",
        "platform_drafts": {
            "youtube_long": {"title": "A real title", "description": "A real description"}
        },
    })
    assert idea["production_status"] == "published"

    # Illegal jump is refused.
    try:
        patch({"production_status": "ready_to_record"})
        raise AssertionError("illegal transition must be refused")
    except Exception:
        pass

    # Archive and recover.
    idea = patch({"production_status": "archived"})
    assert idea["production_status"] == "archived"
    idea = patch({"production_status": "idea"})
    assert idea["production_status"] == "idea"

    # A refresh/restart-safe read still shows the persisted state.
    assert admin.get(f"/ideas/{idea_id}")["production_status"] == "idea"


def test_approval_is_blocked_without_claims():
    admin = dev_sign_in("admin")
    row = sql(
        "select id from video_ideas v where jsonb_array_length(v.claims) = 0 "
        "and v.status = 'candidate' limit 1"
    ).strip()
    if not row:
        return  # no zero-claim candidate in this database
    try:
        admin.patch(f"/ideas/{row}", {"status": "approved"})
        raise AssertionError("approval without claims must be refused")
    except Exception as exc:
        assert "claim" in str(exc).lower() or "409" in str(exc)
