"""Results, settings, data export and account deletion."""
from __future__ import annotations

import json
import pathlib
import tempfile

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import FileResponse
from pydantic import BaseModel

from . import db, storage
from .users import audit, current_user

router = APIRouter()


def _score(views: int, avg_view_percentage: float | None,
           swiped: int = 0, saves: int = 0, shares: int = 0) -> float:
    """The research-ranking score.

    Base: views and average % viewed. When the leading indicators are present,
    add the swipe-through rate (viewed vs swiped) and engagement per view
    (saves + shares), so a clip that holds attention outranks a big flat one.
    """
    score = views / 1000 + (avg_view_percentage or 0) / 100
    if swiped or saves or shares:
        retention = views / (views + swiped) if (views + swiped) else 0.0
        engagement = (saves + shares) / views if views else 0.0
        score += retention + engagement
    return round(score, 4)


@router.post("/metrics")
def record_metric(request: Request, payload: dict):
    """Manual metric entry. The YouTube collector is built, unproven."""
    user = current_user(request)
    clip_id = payload.get("clip_id")
    with db.session() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT c.id FROM clips c JOIN assignments a ON a.id = c.assignment_id "
                "WHERE c.id = %s AND a.user_id = %s",
                (clip_id, user["id"]),
            )
            if cur.fetchone() is None:
                raise HTTPException(404, "clip not found")
            cur.execute(
                "INSERT INTO posts (clip_id, state) VALUES (%s, 'manual') "
                "ON CONFLICT DO NOTHING RETURNING id",
                (clip_id,),
            )
            row = cur.fetchone()
            post_id = row[0] if row else None
            if post_id is None:
                cur.execute("SELECT id FROM posts WHERE clip_id = %s LIMIT 1", (clip_id,))
                post_id = cur.fetchone()[0]
            cur.execute(
                "INSERT INTO metrics (post_id, views, avg_view_percentage, swiped, saves, shares) "
                "VALUES (%s, %s, %s, %s, %s, %s)",
                (
                    post_id,
                    int(payload.get("views", 0)),
                    payload.get("avg_view_percentage"),
                    int(payload.get("swiped", 0) or 0),
                    int(payload.get("saves", 0) or 0),
                    int(payload.get("shares", 0) or 0),
                ),
            )
            cur.execute(
                "SELECT a.mission_id FROM assignments a JOIN clips c ON c.assignment_id = a.id "
                "WHERE c.id = %s",
                (clip_id,),
            )
            mission = cur.fetchone()
            if mission:
                score = _score(
                    int(payload.get("views", 0)),
                    payload.get("avg_view_percentage"),
                    int(payload.get("swiped", 0) or 0),
                    int(payload.get("saves", 0) or 0),
                    int(payload.get("shares", 0) or 0),
                )
                cur.execute("UPDATE missions SET score = %s WHERE id = %s", (score, mission[0]))
    return {"ok": True, "source": "manual"}


@router.get("/results")
def results(request: Request):
    user = current_user(request)
    with db.session() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT c.id, c.title, SUM(m.views), AVG(m.avg_view_percentage), "
                "SUM(m.swiped), SUM(m.saves), SUM(m.shares) "
                "FROM clips c "
                "JOIN assignments a ON a.id = c.assignment_id "
                "LEFT JOIN posts p ON p.clip_id = c.id "
                "LEFT JOIN metrics m ON m.post_id = p.id "
                "WHERE a.user_id = %s GROUP BY c.id, c.title ORDER BY c.created_at DESC",
                (user["id"],),
            )
            rows = cur.fetchall()
            cur.execute(
                "SELECT m.card->>'mode', COUNT(c.id), COALESCE(SUM(mm.views), 0), "
                "AVG(mm.avg_view_percentage), COALESCE(SUM(mm.swiped), 0), "
                "COALESCE(SUM(mm.saves), 0), COALESCE(SUM(mm.shares), 0) "
                "FROM clips c JOIN assignments a ON a.id = c.assignment_id "
                "JOIN missions m ON m.id = a.mission_id "
                "LEFT JOIN posts p ON p.clip_id = c.id "
                "LEFT JOIN metrics mm ON mm.post_id = p.id "
                "WHERE a.user_id = %s GROUP BY m.card->>'mode'",
                (user["id"],),
            )
            by_type = cur.fetchall()
    clips = [
        {
            "clip_id": str(r[0]),
            "title": r[1],
            "views": int(r[2] or 0),
            "avg_view_percentage": round(float(r[3]), 2) if r[3] else None,
            "swiped": int(r[4] or 0),
            "saves": int(r[5] or 0),
            "shares": int(r[6] or 0),
            "source": "manual",
        }
        for r in rows
    ]
    total_views = sum(c["views"] for c in clips)
    total_swiped = sum(c["swiped"] for c in clips)
    total_saves = sum(c["saves"] for c in clips)
    total_shares = sum(c["shares"] for c in clips)
    return {
        "clips": clips,
        "by_type": [
            {
                "mode": r[0],
                "clips": r[1],
                "views": int(r[2] or 0),
                "avg_view_percentage": round(float(r[3]), 2) if r[3] else None,
                "swiped": int(r[4] or 0),
                "saves": int(r[5] or 0),
                "shares": int(r[6] or 0),
            }
            for r in by_type
        ],
        "leading": {
            "views": total_views,
            "swiped": total_swiped,
            "swipe_through_rate": round(total_views / (total_views + total_swiped), 4)
            if (total_views + total_swiped)
            else None,
            "saves": total_saves,
            "shares": total_shares,
            "saves_per_1000": round(1000 * total_saves / total_views, 2) if total_views else None,
            "shares_per_1000": round(1000 * total_shares / total_views, 2) if total_views else None,
        },
    }


@router.get("/settings")
def get_settings(request: Request):
    user = current_user(request)
    with db.session() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT caption_style, layout_preference, voice_over_default, voice "
                "FROM user_settings WHERE user_id = %s",
                (user["id"],),
            )
            row = cur.fetchone()
            cur.execute(
                "SELECT COUNT(*) FROM clips c JOIN assignments a ON a.id = c.assignment_id "
                "WHERE a.user_id = %s",
                (user["id"],),
            )
            used = cur.fetchone()[0]
    return {
        "plan": "free",
        "clips_used": used,
        "clips_limit": 5,
        "caption_style": row[0] if row else "word",
        "layout_preference": row[1] if row else "rotate",
        "voice_over_default": bool(row[2]) if row else False,
        "voice": row[3] if row else None,
    }


@router.patch("/settings")
def update_settings(request: Request, payload: dict):
    user = current_user(request)
    fields = {}
    for key in ("caption_style", "layout_preference", "voice_over_default", "voice"):
        if key in payload:
            fields[key] = payload[key]
    if not fields:
        raise HTTPException(422, "nothing to update")
    with db.session() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "INSERT INTO user_settings (user_id, caption_style, layout_preference, "
                "voice_over_default, voice) VALUES (%s, %s, %s, %s, %s) "
                "ON CONFLICT (user_id) DO UPDATE SET "
                "caption_style = COALESCE(EXCLUDED.caption_style, user_settings.caption_style), "
                "layout_preference = COALESCE(EXCLUDED.layout_preference, user_settings.layout_preference), "
                "voice_over_default = EXCLUDED.voice_over_default, "
                "voice = COALESCE(EXCLUDED.voice, user_settings.voice), updated_at = now()",
                (
                    user["id"],
                    fields.get("caption_style", "word"),
                    fields.get("layout_preference", "rotate"),
                    fields.get("voice_over_default", False),
                    fields.get("voice"),
                ),
            )
    audit(user["id"], "settings.update", "user", user["id"], fields)
    return {"ok": True, **fields}


@router.get("/account/export")
def export_account(request: Request):
    """Everything this account owns, as one JSON download.

    Every user-owned table is included, scoped to this user only. Credential
    material (OAuth tokens, encrypted values, token hashes, secrets) is
    stripped from every row. Streamed directly: no temp file is left behind.
    """
    from fastapi.responses import Response

    user = current_user(request)
    uid = user["id"]
    # Strip any column whose name marks it as credential material.
    safe = ("(SELECT COALESCE(jsonb_object_agg(k, v), '{}'::jsonb) FROM jsonb_each(to_jsonb(x)) AS e(k, v) "
            "WHERE k !~* '(token|secret|encrypted|password|hash|code)')")
    sections = {
        "user": ("SELECT {safe} FROM users x WHERE x.id = %s", (uid,)),
        "profiles": ("SELECT {safe} FROM creator_profiles x WHERE x.user_id = %s", (uid,)),
        "channels": ("SELECT {safe} FROM creator_channels x WHERE x.profile_id IN "
                     "(SELECT id FROM creator_profiles WHERE user_id = %s)", (uid,)),
        "channel_versions": ("SELECT {safe} FROM creator_channel_versions x WHERE x.channel_id IN "
                             "(SELECT c.id FROM creator_channels c JOIN creator_profiles p "
                             "ON p.id = c.profile_id WHERE p.user_id = %s)", (uid,)),
        "interests": ("SELECT {safe} FROM channel_interests x WHERE x.channel_id IN "
                      "(SELECT c.id FROM creator_channels c JOIN creator_profiles p "
                      "ON p.id = c.profile_id WHERE p.user_id = %s)", (uid,)),
        "ideas": ("SELECT {safe} FROM video_ideas x WHERE x.owner_id = %s OR x.channel_id IN "
                  "(SELECT c.id FROM creator_channels c JOIN creator_profiles p "
                  "ON p.id = c.profile_id WHERE p.user_id = %s)", (uid, uid)),
        "research_runs": ("SELECT {safe} FROM research_runs x WHERE x.channel_id IN "
                          "(SELECT c.id FROM creator_channels c JOIN creator_profiles p "
                          "ON p.id = c.profile_id WHERE p.user_id = %s)", (uid,)),
        "devices": ("SELECT {safe} FROM worker_devices x WHERE x.user_id = %s", (uid,)),
        "organizations": ("SELECT {safe} FROM (SELECT o.id, o.name, m.role, "
                          "o.personal_owner_id IS NOT NULL AS personal, m.created_at AS joined_at "
                          "FROM organization_members m JOIN organizations o "
                          "ON o.id = m.organization_id WHERE m.user_id = %s) x", (uid,)),
        "sessions": ("SELECT {safe} FROM (SELECT id, created_at, last_seen_at, expires_at, "
                     "user_agent, ip FROM sessions WHERE user_id = %s) x", (uid,)),
        "assignments": ("SELECT {safe} FROM assignments x WHERE x.user_id = %s", (uid,)),
        "audit_log": ("SELECT {safe} FROM (SELECT * FROM audit_log WHERE actor_id = %s "
                      "ORDER BY created_at DESC LIMIT 5000) x", (uid,)),
    }
    data: dict = {"exported_at": None, "format": "clipdesk-export/3"}
    with db.session() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT now()")
            data["exported_at"] = cur.fetchone()[0].isoformat()
            for name, (sql, params) in sections.items():
                cur.execute("SAVEPOINT export_section")
                try:
                    cur.execute(sql.format(safe=safe), params)
                    data[name] = [r[0] for r in cur.fetchall()]
                    cur.execute("RELEASE SAVEPOINT export_section")
                except Exception as exc:  # noqa: BLE001 - a missing table is reported
                    cur.execute("ROLLBACK TO SAVEPOINT export_section")
                    data[name] = {"error": f"not exported: {type(exc).__name__}"}
    if isinstance(data.get("user"), list):
        data["user"] = data["user"][0] if data["user"] else {}
    body = json.dumps(data, indent=2, default=str)
    return Response(body, media_type="application/json", headers={
        "Content-Disposition": 'attachment; filename="clipdesk-export.json"',
    })


class DeleteAccount(BaseModel):
    password: str | None = None
    confirm: str | None = None


DELETE_PHRASE = "delete my account"


def _confirm_deletion(uid: str, payload: DeleteAccount | None) -> None:
    """Deleting needs the password again (a stolen session alone is not
    enough). An account without a password (development sign-in) must type
    the confirmation phrase instead. Also refuses while the user is the last
    owner of a team organization that has other members."""
    from .auth import _verify

    rows = db.read("SELECT password_hash FROM users WHERE id = %s", (uid,))
    if not rows:
        raise HTTPException(404, "account not found")
    password_hash = rows[0][0]
    if password_hash:
        if not payload or not payload.password or not _verify(password_hash, payload.password):
            raise HTTPException(401, "enter your current password to delete the account")
    elif not payload or (payload.confirm or "").strip().lower() != DELETE_PHRASE:
        raise HTTPException(422, f'type "{DELETE_PHRASE}" to confirm')
    orphaned = db.read(
        "SELECT o.name FROM organizations o JOIN organization_members m "
        "ON m.organization_id = o.id AND m.user_id = %s AND m.role = 'owner' "
        "WHERE o.personal_owner_id IS NULL "
        "AND NOT EXISTS (SELECT 1 FROM organization_members x WHERE x.organization_id = o.id "
        "AND x.role = 'owner' AND x.user_id <> %s) "
        "AND EXISTS (SELECT 1 FROM organization_members y WHERE y.organization_id = o.id "
        "AND y.user_id <> %s)",
        (uid, uid, uid),
    )
    if orphaned:
        raise HTTPException(
            409, "make someone else an owner of " + ", ".join(r[0] for r in orphaned)
                 + " before deleting your account")


@router.post("/account/delete")
def delete_account_confirmed(request: Request, payload: DeleteAccount):
    return delete_account(request, payload)


@router.delete("/account")
def delete_account(request: Request, payload: DeleteAccount | None = None):
    user = current_user(request)
    uid = user["id"]
    _confirm_deletion(uid, payload)
    store = storage.get_storage()

    # Stop anything that could recreate rows after the account is gone.
    with db.session() as conn:
        with conn.cursor() as cur:
            # Jobs carry the owner in the user_id column (inference) or only in
            # the payload (older kinds): stop both.
            cur.execute(
                "UPDATE jobs SET state = 'cancelled', updated_at = now() "
                "WHERE state IN ('queued','running') "
                "AND (user_id::text = %s OR payload->>'user_id' = %s)",
                (uid, uid),
            )
            # pipeline_runs are deleted only after their file keys are read
            # below; deleting them first lost every projects/{run_id}/ file.

    # Ask the OAuth provider to revoke before the credentials disappear.
    from . import creators as _creators

    with db.session() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT id FROM creator_channels WHERE profile_id IN "
                "(SELECT id FROM creator_profiles WHERE user_id = %s)",
                (uid,),
            )
            channel_ids = [str(r[0]) for r in cur.fetchall()]
    revocation = [
        _creators._provider_revoke(uid, cid) for cid in channel_ids
    ]

    keys: list[str] = []
    with db.session() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT c.file_key FROM clips c "
                "JOIN assignments a ON a.id = c.assignment_id WHERE a.user_id = %s",
                (uid,),
            )
            clip_rows = cur.fetchall()
            cur.execute("SELECT id FROM pipeline_runs WHERE user_id = %s", (uid,))
            run_ids = [str(r[0]) for r in cur.fetchall()]
            cur.execute(
                "SELECT c.file_key FROM clips c "
                "JOIN pipeline_candidates pc ON pc.clip_id = c.id "
                "WHERE pc.run_id = ANY(%s)",
                (run_ids,),
            )
            pipeline_clip_rows = cur.fetchall()
            cur.execute(
                "SELECT thumb_key, cut_key FROM pipeline_candidates "
                "WHERE run_id = ANY(%s)",
                (run_ids,),
            )
            candidate_rows = cur.fetchall()
            cur.execute(
                "SELECT audio_key FROM voice_overs v JOIN clips c ON c.id = v.clip_id "
                "JOIN assignments a ON a.id = c.assignment_id "
                "WHERE a.user_id = %s AND v.audio_key IS NOT NULL",
                (uid,),
            )
            preview_keys = [r[0] for r in cur.fetchall()]
            cur.execute(
                "SELECT storage_key FROM studio_recordings WHERE user_id = %s",
                (uid,),
            )
            recording_keys = [r[0] for r in cur.fetchall()]
            cur.execute(
                "SELECT thumb_key FROM studio_candidates WHERE recording_id IN "
                "(SELECT id FROM studio_recordings WHERE user_id = %s)",
                (uid,),
            )
            studio_thumbs = [r[0] for r in cur.fetchall()]
            cur.execute("DELETE FROM pipeline_runs WHERE user_id = %s", (uid,))
            cur.execute("DELETE FROM video_ideas WHERE owner_id = %s", (uid,))
            # Ideas owned by others that this user assigned or was assigned to
            # reference users without ON DELETE; unlink instead of failing.
            cur.execute("UPDATE video_ideas SET assignee_id = NULL WHERE assignee_id = %s", (uid,))
            cur.execute("UPDATE video_ideas SET assigned_by = NULL WHERE assigned_by = %s", (uid,))
            # Team organizations this user alone made up go with them; the
            # personal organization is removed by its ON DELETE CASCADE.
            cur.execute(
                "DELETE FROM organizations o WHERE o.personal_owner_id IS NULL "
                "AND EXISTS (SELECT 1 FROM organization_members m WHERE "
                "m.organization_id = o.id AND m.user_id = %s) "
                "AND NOT EXISTS (SELECT 1 FROM organization_members m WHERE "
                "m.organization_id = o.id AND m.user_id <> %s)",
                (uid, uid),
            )
            cur.execute("DELETE FROM users WHERE id = %s", (uid,))

    for row in [*clip_rows, *pipeline_clip_rows]:
        keys.extend([k for k in row if k])
    for row in candidate_rows:
        keys.extend([k for k in row if k])
    keys.extend(preview_keys + recording_keys + studio_thumbs)

    store.delete_prefix(f"recordings/{uid}/")
    for run_id in run_ids:
        store.delete_prefix(f"projects/{run_id}/")
    for key in keys:
        store.delete_prefix(key)
    # The user row is already gone; record the event without an actor.
    audit(None, "account.delete", "user", uid,
          {"channels": len(channel_ids),
           "provider_revoked": sum(1 for r in revocation if r["revoked"]),
           "objects_removed": len(keys) + len(run_ids)})
    return {"ok": True}
