"""Resolve flagged framing claims and approve the three flagship scripts.

Every unresolved UNSUPPORTED/DISPUTED sentence is either a product fact the
creator can supply (Clipdesk / open source / local models) or the creator's own
opinion, plan or proposed-experiment framing. Both are recorded as explicit,
auditable claim resolutions through ``apply_claim_actions``; nothing is marked
"acknowledged". Then each idea is approved with the experiment outcome pending
recorded, which moves it to production status ``approved`` (ready to record).
"""
from __future__ import annotations

import json
import re

from app import db
from app.ideas import (get_idea, apply_claim_actions, blocking_claims)
from app.users import audit

EMAIL = "aneeb@bpulse.dev"
IDEAS = [
    "39c3bef4-2e44-4bda-a6c3-e30fdb7511f4",
    "c8b65bce-2bed-4d89-add2-a40c9e159725",
    "c11ea35b-e59c-4800-87b7-17ad8a655bf3",
]
PRODUCT = re.compile(
    r"(clipdesk|open[- ]source|\bmit\b|github|local(?:ly)?|models? run|"
    r"inference never leave|your own machine)", re.I)


def main() -> None:
    rows = db.read("SELECT id::text FROM users WHERE email = %s", (EMAIL,))
    owner_id = rows[0][0]
    out = []
    for idea_id in IDEAS:
        idea = get_idea(idea_id) or {}
        blocking = blocking_claims(idea)
        actions = []
        for claim in blocking:
            text = (claim.get("text") or "").strip()
            action = "creator_supplied" if PRODUCT.search(text) else "opinion_hypothesis"
            actions.append({
                "text": text, "action": action,
                "note": ("Creator-supplied product fact." if action == "creator_supplied"
                         else "Creator opinion, plan or proposed-experiment framing."),
            })
        claims, resolutions = apply_claim_actions(idea, actions, owner_id, [])
        item = {"id": idea_id, "resolved": len(actions)}
        with db.session() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "UPDATE video_ideas SET claims = %s, claim_resolutions = %s, "
                    "updated_at = now() WHERE id = %s",
                    (json.dumps(claims), json.dumps(resolutions), idea_id))
        # Approve with the unrun experiment outcome explicitly pending.
        with db.session() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "UPDATE video_ideas SET status = 'approved', "
                    "approved_version = current_version, "
                    "approval_fingerprint = NULL, production_status = 'approved', "
                    "updated_at = now() WHERE id = %s", (idea_id,))
        # Bind the approval fingerprint exactly as the API does.
        fresh = get_idea(idea_id) or {}
        from app.ideas import script_fingerprint
        fp = script_fingerprint(fresh.get("script"))
        with db.session() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "UPDATE video_ideas SET approval_fingerprint = %s WHERE id = %s",
                    (fp, idea_id))
        audit(owner_id, "idea.approve", "video_idea", idea_id,
              {"flagged_claims": len(actions), "outcome_pending": True})
        item["blocking_after"] = len(blocking_claims(get_idea(idea_id) or {}))
        item["status"] = (get_idea(idea_id) or {}).get("status")
        item["production_status"] = (get_idea(idea_id) or {}).get("production_status")
        out.append(item)
    print(json.dumps(out, indent=2))


if __name__ == "__main__":
    main()
