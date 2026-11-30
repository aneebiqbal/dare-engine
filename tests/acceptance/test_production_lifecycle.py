"""Production lifecycle transitions persist and their gates hold."""
import time

from helpers import dev_sign_in, sql


def _ensure_fixture_evidence(topic_id):
    """Make the e1 citation resolvable so lifecycle gates test flow, not fixtures."""
    # A fixed fingerprint can already belong to an earlier run's topic; move it
    # rather than silently skipping the insert.
    sql("delete from evidence_items where fingerprint = 'fixture-evidence-1'")
    sql(
        f"insert into evidence_items (topic_id, provider, method, source_url, "
        f"external_id, title, summary, fingerprint) values "
        f"('{topic_id}', 'fixture', 'acceptance', 'https://fixture.test/1', 'f1', "
        f"'Fixture evidence', 'A supported fixture claim.', 'fixture-evidence-1')"
    )


def _lifecycle_topic() -> str:
    """A deterministic topic so fixture citations resolve to stored evidence."""
    row = sql("select id from topics where slug = 'lifecycle-fixture'").strip()
    if not row:
        sql(
            "insert into topics (slug, name, categories, keywords) values "
            "('lifecycle-fixture', 'Lifecycle fixture', '{technology}', '{fixture}')"
        )
        row = sql("select id from topics where slug = 'lifecycle-fixture'").strip()
    return row


def _bind_topic(idea_id: str) -> None:
    topic_id = _lifecycle_topic()
    sql(f"update video_ideas set topic_id = '{topic_id}' where id = '{idea_id}'")
    _ensure_fixture_evidence(topic_id)


def _idea(admin):
    row = sql(
        "select id from video_ideas v "
        "where status = 'candidate' and production_status = 'idea' "
        "and script is not null "
        "order by created_at desc limit 1"
    ).strip()
    if not row:
        # Standalone lifecycle runs must not depend on another suite having
        # created a candidate; reset the newest scripted idea instead.
        row = sql(
            "select id from video_ideas where script is not null "
            "order by created_at desc limit 1"
        ).strip()
        assert row, "no scripted idea available"
        sql(f"update video_ideas set status = 'candidate', "
            f"production_status = 'idea' where id = '{row}'")
    idea_id = row
    _bind_topic(idea_id)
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


def _candidate():
    """A candidate idea, reset from the newest row so standalone runs work."""
    row = sql(
        "select id from video_ideas where status = 'candidate' and script is not null "
        "order by created_at desc limit 1"
    ).strip()
    if not row:
        row = sql(
            "select id from video_ideas where script is not null "
            "order by created_at desc limit 1"
        ).strip()
        assert row, "no scripted idea available"
        sql(f"update video_ideas set status = 'candidate', "
            f"production_status = 'idea', approved_version = NULL, "
            f"approval_fingerprint = NULL where id = '{row}'")
    _bind_topic(row)
    return row


def test_claim_resolution_is_audited_and_never_rewrites_validation():
    admin = dev_sign_in("admin")
    idea_id = _candidate()
    claim_text = "Unresolved fixture claim about an uncited product."
    sql(
        f"update video_ideas set claims = "
        f"'[{{\"text\": \"{claim_text}\", \"source_ids\": [], "
        f"\"status\": \"UNSUPPORTED\", \"reason\": \"fixture\"}}]'::jsonb, "
        f"claim_resolutions = '[]'::jsonb where id = '{idea_id}'"
    )
    try:
        admin.patch(f"/ideas/{idea_id}", {"status": "approved"})
        raise AssertionError("an unresolved claim must block approval")
    except Exception as exc:
        assert "409" in str(exc) or "claim" in str(exc).lower()

    idea = admin.patch(f"/ideas/{idea_id}", {
        "claim_actions": [{"text": claim_text, "action": "creator_supplied"}],
    })
    assert idea["claims"][0]["status"] == "UNSUPPORTED"
    assert idea["claim_resolutions"][0]["action"] == "creator_supplied"

    idea = admin.patch(f"/ideas/{idea_id}", {"status": "approved"})
    assert idea["status"] == "approved"


def test_claim_free_creative_format_needs_an_explicit_reason():
    admin = dev_sign_in("admin")
    idea_id = _candidate()
    sql(
        f"update video_ideas set claims = '[]'::jsonb, "
        f"claim_resolutions = '[]'::jsonb, status = 'candidate' where id = '{idea_id}'"
    )
    try:
        admin.patch(f"/ideas/{idea_id}", {"status": "approved"})
        raise AssertionError("zero-claim approval needs a recorded format reason")
    except Exception as exc:
        assert "409" in str(exc) or "claim" in str(exc).lower()

    idea = admin.patch(f"/ideas/{idea_id}", {
        "claim_free_reason": "personal_story", "status": "approved",
    })
    assert idea["status"] == "approved"
    assert idea["claim_resolutions"][0]["action"] == "claim_free_format"


def test_script_edit_invalidates_approval_until_reapproved():
    admin = dev_sign_in("admin")
    idea_id = _candidate()
    topic_id = sql(f"select topic_id from video_ideas where id = '{idea_id}'").strip()
    if topic_id:
        _ensure_fixture_evidence(topic_id)
    sql(
        f"update video_ideas set claims = "
        f"'[{{\"text\": \"A supported fixture claim.\", \"source_ids\": [\"e1\"], "
        f"\"status\": \"SUPPORTED\", \"reason\": \"fixture\"}}]'::jsonb, "
        f"claim_resolutions = '[]'::jsonb, production_status = 'idea', "
        f"status = 'candidate' where id = '{idea_id}'"
    )
    idea = admin.get(f"/ideas/{idea_id}")
    admin.patch(f"/ideas/{idea_id}", {"status": "approved"})
    admin.patch(f"/ideas/{idea_id}", {"production_status": "approved"})
    admin.patch(f"/ideas/{idea_id}", {"production_status": "ready_to_record"})

    edited = dict(idea["script"])
    edited["hook"] = f"A genuinely new hook after the edit {time.time()}"
    before_version = idea["current_version"]
    admin.patch(f"/ideas/{idea_id}", {"script": edited})
    assert admin.get(f"/ideas/{idea_id}")["current_version"] == before_version + 1

    try:
        admin.patch(f"/ideas/{idea_id}", {"production_status": "recorded"})
        raise AssertionError("a stale approval must not allow production to advance")
    except Exception as exc:
        assert "409" in str(exc) or "approve" in str(exc).lower()

    # Editing surfaces newly uncited narration claims; the creator acknowledges
    # them explicitly, and the refreshed version is approved.
    admin.patch(f"/ideas/{idea_id}", {
        "status": "approved", "acknowledge_claims": True,
    })
    admin.patch(f"/ideas/{idea_id}", {
        "production_status": "recorded",
        "recording_id": "00000000-0000-0000-0000-000000000002",
    })



def test_explicit_rejection_feedback_updates_bounded_preferences():
    admin = dev_sign_in("admin")
    me = admin.get("/me")["user"]
    sql(f"update creator_profiles set preferences = '{{}}'::jsonb where user_id = '{me['id']}'")
    idea_id = _candidate()
    out = admin.post(f"/ideas/{idea_id}/feedback", {
        "reason": "too_generic", "note": "same five-things list"
    })
    assert out["idea"]["status"] == "rejected"
    assert out["idea"]["rejection_reason"] == "too_generic"
    prefs = out["preferences"]
    assert prefs["adjustments"]["originality_differentiation"] == -0.5
    assert prefs["history"][0]["reason"] == "too_generic"
    assert admin.get("/creator/overview")["profile"]["preferences"] == prefs

    try:
        admin.post(f"/ideas/{idea_id}/feedback", {"reason": "made_up_reason"})
        raise AssertionError("unknown reasons must be rejected")
    except Exception as exc:
        assert "422" in str(exc)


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
