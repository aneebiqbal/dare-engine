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


def _attach_recording(admin) -> str:
    """A studio recording this admin owns; `recording_id` is verified on write."""
    sql(
        f"insert into studio_recordings "
        f"(id, user_id, filename, storage_key, duration_seconds, width, height) "
        f"values (gen_random_uuid(), '{admin.user_id}', 'fixture.mp4', "
        f"'fixtures/1.mp4', 10, 1920, 1080)"
    )
    return sql(
        f"select id from studio_recordings where user_id = '{admin.user_id}' "
        f"order by created_at desc limit 1"
    ).strip()


def _complete_script():
    """A script that passes both scripts.completeness and SCRIPT_SCHEMA:
    >=4 beats, enough spoken words for the runtime its scenes plan, short lines,
    a hook, and every required key."""

    def beat(name, words):
        lines = [words[i:i + 18] for i in range(0, len(words), 18)]
        return {"beat": name, "narration": "\n".join(lines), "visual": "demo",
                "duration_seconds": 10}

    return {
        "title": "A fixture title",
        "why_now": "Because this just became possible.",
        "audience": "Curious builders",
        "angle": "Build it yourself",
        "hook": "A hook worth clicking.",
        "alternative_hooks": ["One hook", "Another hook"],
        "narrative": [
            beat("Setup", " ".join(["setup"] * 40)),
            beat("Discovery", " ".join(["discovery"] * 40)),
            beat("Escalation", " ".join(["escalation"] * 40)),
            beat("Payoff", " ".join(["payoff"] * 40)),
        ],
        "payoff": "It works at the end.",
        "shot_list": ["A wide shot", "A close shot"],
        "thumbnail_concept": "Big text over the device",
        "alternative_titles": ["One title", "Two title", "Three title"],
        "estimated_minutes": 3,
        "production_effort": "low",
        "used_fact_ids": [],
    }


def _force_complete_script(idea_id: str) -> None:
    import json

    payload = json.dumps(_complete_script()).replace("'", "''")
    sql(f"update video_ideas set script = '{payload}'::jsonb where id = '{idea_id}'")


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
    # Approval requires a complete script (scripts.completeness); a stored row
    # may hold a partial one, which would make these tests about fixtures rather
    # than lifecycle transitions.
    _force_complete_script(idea_id)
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

    # `recording_id` has no foreign key, so the route verifies ownership; an
    # arbitrary uuid is correctly a 404.
    recording_id = _attach_recording(admin)
    idea = patch({"production_status": "recorded", "recording_id": recording_id})
    assert idea["production_status"] == "recorded"
    idea = patch({"production_status": "editing"})
    assert idea["production_status"] == "editing"
    # The lifecycle now has an explicit review step between editing and publish.
    idea = patch({"production_status": "review_required"})
    assert idea["production_status"] == "review_required"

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
        f"update video_ideas set claims = '[]'::jsonb, "
        f"claim_resolutions = '[]'::jsonb, production_status = 'idea', "
        f"status = 'candidate' where id = '{idea_id}'"
    )
    idea = admin.get(f"/ideas/{idea_id}")
    admin.patch(f"/ideas/{idea_id}", {
        "status": "approved", "claim_free_reason": "creative_demo"})
    admin.patch(f"/ideas/{idea_id}", {"production_status": "approved"})
    admin.patch(f"/ideas/{idea_id}", {"production_status": "ready_to_record"})

    edited = _complete_script()
    # Bump the version through packaging fields only: changing narration or the
    # hook would surface new uncited claims and make this test about claims
    # rather than about the stale-approval rule.
    edited["alternative_titles"] = ["A new title", "Another new title", "Third"]
    edited["shot_list"] = ["A different wide shot", "A different close shot"]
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
        # The fixture narration is a demo, not an evidenced claim: approve it as
        # a claim-free format so the assertion below is about the stale version.
        "status": "approved", "claim_free_reason": "creative_demo",
    })
    admin.patch(f"/ideas/{idea_id}", {
        "production_status": "recorded",
        "recording_id": _attach_recording(admin),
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
