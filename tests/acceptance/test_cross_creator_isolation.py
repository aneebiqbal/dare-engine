"""Cross-creator isolation for ideas: creator B must not read or mutate A's idea.

Regression test for the Cycle-7/8 IDOR fix on `/ideas*`. Admin access is
explicitly allowed. Deterministic fixture: one idea row owned by A.
"""
import uuid

from helpers import dev_sign_in, make_admin, sign_up, sql


def _owner_id(email: str) -> str:
    return sql(f"select id from users where email = '{email}'").strip()


def test_a_creator_cannot_read_or_modify_another_creators_idea():
    suffix = uuid.uuid4().hex[:8]
    owner_email = f"iso-owner-{suffix}@example.com"
    other_email = f"iso-other-{suffix}@example.com"
    owner = sign_up(owner_email, name="Iso Owner")
    other = sign_up(other_email, name="Iso Other")
    admin = make_admin()

    owner_id = _owner_id(owner_email)
    other_id = _owner_id(other_email)
    assert owner_id and other_id and owner_id != other_id

    idea_id = str(uuid.uuid4())
    sql(
        f"insert into video_ideas (id, topic_id, fingerprint, title, angle, "
        f"audience, why_now, hook, promise, status, current_version, owner_id, script) "
        f"values ('{idea_id}', null, 'iso-{idea_id}', 'Private title', 'angle', "
        f"'audience', 'why now', 'hook', 'promise', 'candidate', 1, '{owner_id}', "
        f"'{{\"hook\":\"private\",\"narrative\":[],\"payoff\":\"private\"}}'::jsonb)"
    )

    try:
        assert owner.get(f"/ideas/{idea_id}")["id"] == idea_id

        import urllib.error

        for method, path, body in [
            ("GET", f"/ideas/{idea_id}", None),
            ("PATCH", f"/ideas/{idea_id}", {"status": "approved"}),
            ("POST", f"/ideas/{idea_id}/regenerate", {}),
            ("POST", f"/ideas/{idea_id}/feedback", {"reason": "not_original"}),
        ]:
            try:
                other.call(method, path, body)
                raise AssertionError(f"{method} {path} must be refused for another creator")
            except urllib.error.HTTPError as exc:
                assert exc.code == 404, f"{method} {path} returned {exc.code}, expected 404"

        listed = [item["id"] for item in other.get("/ideas")["items"]]
        assert idea_id not in listed

        # Admin review is explicitly authorised.
        assert admin.get(f"/ideas/{idea_id}")["id"] == idea_id
    finally:
        sql(f"delete from video_ideas where id = '{idea_id}'")
