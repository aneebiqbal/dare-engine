"""Create or complete the official Clipdesk channel in production.

Idempotent: re-running updates the same planned channel, its Clipdesk persona
and its four interests, and never duplicates anything. Writes through the app's
own functions so audit rows, persona versioning and the persona -> channel sync
behave exactly as they do from the UI.

Run on the VPS:
  cd /home/deploy/apps/dare-engine && \
  PYTHONPATH=/home/deploy/apps/dare-engine/.pm2/py:/home/deploy/apps/dare-engine/api \
  .venv/bin/python /tmp/clipdesk_channel_setup.py [--apply]
"""
from __future__ import annotations

import argparse
import json

from app import channel_personas, creators, db
from app.users import audit

EMAIL = "aneeb@bpulse.dev"
NAME = "Clipdesk"
TAGLINE = "Create differently."
CATEGORY = "Technology"
NICHES = ["AI", "Content Creation", "Open Source"]

INTERESTS = [
    {
        "label": "Unexpected AI experiments that change how people make videos",
        "question": "What happens when you hand a real video-making decision to an AI and film what it actually does?",
        "research_questions": [
            "Which unusual, filmable AI experiments have creators tried recently, and what actually went wrong?",
            "What can one person run on a Mac in an afternoon that has not been filmed yet?",
            "Where does an AI idea survive contact with a real audience?",
        ],
    },
    {
        "label": "Turning long ordinary footage into Shorts and viral moments",
        "question": "Where are the genuinely funny or surprising moments inside long unedited gameplay, and can an AI find them without watching everything?",
        "research_questions": [
            "What makes a short clip from long footage feel worth sharing?",
            "Which moment-detection or captioning approaches actually work on unedited recordings?",
            "How do creators manually find highlights, and where does that process break?",
        ],
    },
    {
        "label": "Open-source tools versus expensive creator software and AI subscriptions",
        "question": "Which real creator tasks can one open-source local tool replace, and where do paid tools still win?",
        "research_questions": [
            "Which creator tasks cost the most in subscriptions and hours?",
            "What do creators complain about in paid editing and AI tools?",
            "Where do open-source local tools genuinely beat paid software, and where do they not?",
        ],
    },
    {
        "label": "Building an ambitious AI creative operating system in public",
        "question": "What surprising discoveries, technical failures and honest trade-offs come out of building an AI creative operating system in public?",
        "research_questions": [
            "What do builders learn in public that a polished launch never shows?",
            "Which hard problems in local AI creativity are still unsolved?",
            "What do open-source contributors care about when they evaluate a project?",
        ],
    },
]

PERSONA = {
    "channel_name": NAME,
    "tagline": TAGLINE,
    "niche": "Open-source creative intelligence for YouTube creators",
    "category": "Science & Technology",
    "language": "English",
    "identity": (
        "Clipdesk is an open-source, local-first creative intelligence. This "
        "channel demonstrates how technology can make content creation easier, "
        "more entertaining and more accessible."
    ),
    "audience_segments": [
        "Aspiring YouTubers",
        "Experienced content creators",
        "Gamers and streamers",
        "Video editors",
        "AI enthusiasts",
        "Software developers",
        "Open-source supporters",
        "People building internet businesses",
    ],
    "personality": ["curious", "intelligent", "funny", "experimental",
                    "transparent", "ambitious", "approachable"],
    "humor_style": (
        "Dry and self-aware. The joke is usually the experiment going sideways, "
        "never the viewer."
    ),
    "storytelling": [
        "Cold open on the strangest moment",
        "A clearly understandable challenge",
        "Escalating stakes",
        "Real demonstration instead of description",
        "An honest result or a conditional outcome",
        "A payoff the viewer could repeat",
    ],
    "narration_style": (
        "Conversational first person, plain English, like a curious friend at a "
        "desk. No lecturing, no ad read."
    ),
    "formats": [
        "AI experiment",
        "Constraint challenge",
        "Before-and-after comparison",
        "Open-source build log",
        "Tool-stack replacement test",
    ],
    "preferred_duration": "6 to 10 minutes",
    "production_capabilities": [
        "Solo creator at a desk",
        "Mac with local models",
        "Screen capture and face camera",
        "Owned free or open tools only",
        "Repeatable desk-and-screen shoots",
    ],
    "visual_identity": (
        "Graphite #151515 and porcelain #F5F2EA with signature lime #D4FF45 "
        "accents. Strong editorial typography, fast clean motion, generous "
        "whitespace, readable captions."
    ),
    "interests": [i["label"] for i in INTERESTS],
    "dislikes": [
        "generic tutorials",
        "software advertisements",
        "repetitive release announcements",
        "fabricated results",
        "exaggerated performance claims",
        "copied competitor titles",
    ],
    "boundaries": [
        "No fabricated results or sources",
        "No exaggerated performance claims",
        "No unfinished functionality presented as working",
        "Respect community self-promotion rules",
    ],
    "originality_requirements": [
        "Every idea is its own experiment, not a reworded title",
        "The premise must be demonstrable on camera",
        "No copy of an existing popular video",
        "Entertainment first; education through experimentation",
    ],
    "rejection_criteria": [
        "Generic product tour or tutorial",
        "No visual payoff",
        "Rehashed release announcement",
        "Rests on claims that cannot be verified",
        "Needs equipment or skills the creator does not have",
    ],
    "growth_objectives": [
        "Three flagship videos people would watch without knowing Clipdesk",
        "Honest open-source proof that turns viewers into GitHub stars",
    ],
    "creator_feedback": [],
    "public_destinations": {
        "repository": "https://github.com/aneebiqbal/dare-engine",
        "product": "https://clipdesk.bpulse.dev",
    },
}

STRATEGY = {
    "source": "creator_brief",
    "positioning": (
        "Create differently. Entertaining experiments with open-source creative "
        "AI: autonomous channels, boring-footage rescues, tool-stack replacements "
        "and an ambitious creative OS built in public."
    ),
    "content_pillars": [i["label"] for i in INTERESTS],
    "goals": PERSONA["growth_objectives"],
    "publishing": (
        "A maximum of three flagship videos, each fully scripted and produced, "
        "plus a short-form campaign cut from the real footage. No volume for its "
        "own sake."
    ),
}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true")
    args = ap.parse_args()

    rows = db.read("SELECT id::text, role FROM users WHERE email = %s", (EMAIL,))
    if not rows:
        raise SystemExit(f"no user {EMAIL}")
    owner = {"id": rows[0][0], "role": rows[0][1]}

    before = db.read(
        "SELECT c.id::text, c.display_name, c.category, c.niches::text, "
        "(SELECT count(*) FROM channel_interests i WHERE i.channel_id = c.id), "
        "(SELECT count(*) FROM channel_personas p WHERE p.channel_id = c.id) "
        "FROM creator_channels c JOIN creator_profiles pr ON pr.id = c.profile_id "
        "WHERE pr.user_id = %s AND c.platform = 'youtube' AND c.channel_ref = %s",
        (owner["id"], NAME),
    )
    state = {"found": bool(before)}
    if before:
        state["channel"] = before[0]
    print(json.dumps({"before": state}, indent=2))
    if not args.apply:
        print(json.dumps({"would_configure": {
            "channel": NAME, "persona": NAME,
            "interests": [i["label"] for i in INTERESTS]}}, indent=2))
        print("DRY RUN: nothing changed.")
        return

    # An empty reference keeps this a planned channel: passing the bare name
    # made add_channel resolve some unrelated public channel called "Clipdesk".
    channel = creators.add_channel(
        owner["id"], "", display_name=NAME, platform="youtube",
        category=CATEGORY, niches=NICHES,
    )
    channel_id = str(channel["id"])

    personas = channel_personas.list_personas(owner["id"], channel_id)["items"]
    named = next((p for p in personas if p["name"].lower() == NAME.lower()), None)
    if named is None:
        if len(personas) == 1 and personas[0]["name"].lower() == "default":
            pid = channel_personas.update_persona(
                owner["id"], channel_id, personas[0]["id"],
                {"name": NAME, "persona": PERSONA, "strategy": STRATEGY},
            )["id"]
        else:
            pid = channel_personas.create_persona(
                owner["id"], channel_id,
                {"name": NAME, "copy_active": False,
                 "persona": PERSONA, "strategy": STRATEGY},
            )["id"]
    else:
        pid = channel_personas.update_persona(
            owner["id"], channel_id, named["id"],
            {"persona": PERSONA, "strategy": STRATEGY},
        )["id"]
    channel_personas.activate_persona(owner["id"], channel_id, pid)

    with db.session() as conn:
        with conn.cursor() as cur:
            labels = {r[0].lower() for r in db.read(
                "SELECT label FROM channel_interests WHERE channel_id = %s",
                (channel_id,))}
            for item in INTERESTS:
                if item["label"].lower() in labels:
                    continue
                cur.execute(
                    "INSERT INTO channel_interests (channel_id, label, question, "
                    "research_questions, source) VALUES (%s, %s, %s, %s, 'user') "
                    "ON CONFLICT (channel_id, lower(label)) DO NOTHING",
                    (channel_id, item["label"], item["question"],
                     json.dumps(item["research_questions"])),
                )
            cur.execute(
                "UPDATE creator_channels SET description = %s, updated_at = now() "
                "WHERE id = %s",
                (STRATEGY["positioning"], channel_id),
            )

    audit(owner["id"], "channel.clipdesk_setup", "creator_channel", channel_id,
           {"persona_id": pid, "interests": len(INTERESTS)})

    after = db.read(
        "SELECT (SELECT count(*) FROM channel_interests WHERE channel_id = %s), "
        "(SELECT count(*) FROM channel_personas WHERE channel_id = %s), "
        "(SELECT active_persona_id::text FROM creator_channels WHERE id = %s)",
        (channel_id, channel_id, channel_id))[0]
    assert int(after[0]) == 4, after
    assert int(after[1]) >= 1 and after[2] == pid, after
    print(json.dumps({"applied": True, "channel_id": channel_id,
                      "persona_id": pid, "interests": after[0],
                      "personas": after[1]}, indent=2))


if __name__ == "__main__":
    main()
