"""Configure the definitive Breakthrough Pulse workspace after golden_reset.py.

Writes, through the app's own functions (so audit rows, persona versioning and
the persona -> creator_channels sync behave exactly as they do from the UI):

- one persona, "Breakthrough Pulse", built from the creator's brief and made
  active. Every field is a plain value, which the creative brief treats as
  creator-confirmed and therefore binding (channel_profile._status);
- one strategy on that persona, written from the same brief and labelled
  ``source: creator_brief`` (it is not an AI recommendation);
- exactly four interests. The script refuses if the channel already holds
  interests, so it can never top a workspace up past four.

Autonomous work stays off: channel_automation / channel_daily_settings are
left disabled and the Golden Time mode is not changed. Turn them on from the
app once the first golden package has been reviewed.

DRY RUN by default; --apply writes. Run inside the API container:

    docker cp scripts/golden_configure.py clipdesk-api-1:/tmp/golden_configure.py
    docker exec -w /app -e PYTHONPATH=/app clipdesk-api-1 \
        python /tmp/golden_configure.py --channel-id <uuid> [--apply]
"""
from __future__ import annotations

import argparse
import json

from app import db

NAME = "Breakthrough Pulse"
TAGLINE = "Technology. Tested Differently."

INTERESTS = [
    {"label": "AI and unusual experiments",
     "question": "What happens when you push an AI tool into a situation it was never built for?",
     "research_questions": [
         "Which odd, filmable AI experiments have people tried recently, and what went wrong?",
         "What can a solo creator test on a Mac in an afternoon that nobody has filmed yet?"]},
    {"label": "Forgotten technology and internet curiosities",
     "question": "Which forgotten gadget, website or format still has a story worth retelling today?",
     "research_questions": [
         "What dead or obscure technology can still be revived, emulated or tested on camera?",
         "Which internet mysteries or relics have a surprising, verifiable explanation?"]},
    {"label": "Gaming technology and digital discoveries",
     "question": "What hidden trick, glitch or system inside a game reveals how the technology works?",
     "research_questions": [
         "Which game mechanics, engines or speedrun discoveries can be demonstrated visually?",
         "What can be tested with games the creator can legally run on a Mac?"]},
    {"label": "Software, filmmaking and creative engineering",
     "question": "How far can everyday software be pushed to make something unexpectedly cinematic?",
     "research_questions": [
         "Which free or built-in tools can produce a result people assume needs a studio?",
         "What creative constraint challenge would make a satisfying before-and-after?"]},
]

PERSONA = {
    "channel_name": NAME,
    "tagline": TAGLINE,
    "niche": "Entertaining technology experiments",
    "category": "Science & Technology",
    "language": "English",
    "identity": "A curious solo creator who tests technology in ways nobody asked for.",
    "audience_segments": ["Curious non-engineers who enjoy technology",
                          "Fans of experiments and surprising results"],
    "personality": ["curious", "humorous", "playful", "surprising", "intelligent",
                    "visually entertaining", "accessible", "authentic"],
    "humor_style": "Situational: the joke is the experiment going sideways.",
    "storytelling": ["Cold open on the strangest moment", "Escalating rounds",
                     "A real discovery changes the plan", "Payoff viewers can repeat"],
    "narration_style": "Conversational first person, plain English, no lecturing.",
    "formats": ["Experiment", "Constraint challenge", "Revival of old tech",
                "Curiosity investigation"],
    "preferred_duration": "8 to 14 minutes",
    "production_capabilities": ["Solo creator", "Existing Mac and desk setup",
                                "Owned or free tools only", "Repeatable desk-and-screen shoots"],
    "visual_identity": "Bright, clean desk-lab look; clear screen captures with zooms; "
                       "on-screen scoreboards and before-and-after splits.",
    "interests": [i["label"] for i in INTERESTS],
    "dislikes": [
        "generic tutorials", "AI news summaries", "repetitive software comparisons",
        "dark technical explanations", "recycled competitor titles",
    ],
    "boundaries": ["No fabricated results or sources", "No bypassing access restrictions",
                   "No expensive gear, travel or crew"],
    "originality_requirements": [
        "Every idea has its own experiment, not a reworded title",
        "The premise must not be a copy of an existing popular video",
        "A visual demonstration the viewer can watch, not only hear",
    ],
    "rejection_criteria": [
        "Generic or clickbait title with no experiment behind it",
        "No visual payoff",
        "Premise repeats another idea in the slate",
        "Needs specialist skills or equipment the creator does not have",
        "Rests on claims that cannot be verified",
    ],
    "growth_objectives": ["One fully prepared video at a time",
                          "A recognisable 'tested differently' format"],
    "creator_feedback": [],
}

STRATEGY = {
    "source": "creator_brief",
    "positioning": f"{TAGLINE} Entertaining technology experiments, original "
                   "challenges, surprising discoveries and accessible creative engineering.",
    "content_pillars": [i["label"] for i in INTERESTS],
    "goals": PERSONA["growth_objectives"],
    "publishing": "One complete production package at a time; quality over volume.",
}


def main() -> None:
    # Import everything a write needs before the first write: the app functions
    # each commit on their own, so a late import error would leave a half
    # configured workspace (the rerun below then completes it).
    from app import channel_personas, dashboard  # noqa: F401
    from app.users import audit

    ap = argparse.ArgumentParser()
    ap.add_argument("--channel-id", required=True)
    ap.add_argument("--apply", action="store_true")
    args = ap.parse_args()
    channel_id = args.channel_id

    rows = db.read(
        "SELECT c.display_name, p.user_id::text, "
        "(SELECT count(*) FROM channel_interests i WHERE i.channel_id = c.id), "
        "(SELECT count(*) FROM channel_personas x WHERE x.channel_id = c.id), "
        "(SELECT count(*) FROM research_runs r WHERE r.channel_id = c.id), "
        "(SELECT count(*) FROM video_ideas v WHERE v.channel_id = c.id) "
        "FROM creator_channels c JOIN creator_profiles p ON p.id = c.profile_id "
        "WHERE c.id = %s", (channel_id,))
    if not rows:
        raise SystemExit(f"no channel {channel_id}")
    name, owner, n_interests, n_personas, n_runs, n_ideas = rows[0]
    state = {"channel": name, "interests": n_interests, "personas": n_personas,
             "research_runs": n_runs, "ideas": n_ideas}
    print(json.dumps({"before": state}, indent=2))
    ours = {i["label"].lower() for i in INTERESTS}
    labels = {r[0].lower() for r in db.read(
        "SELECT label FROM channel_interests WHERE channel_id = %s", (channel_id,))}
    personas = db.read("SELECT id::text, name FROM channel_personas WHERE channel_id = %s",
                       (channel_id,))
    # A rerun after a partial apply may find this script's own persona and
    # interests; anything else means the workspace was not reset.
    if n_runs or n_ideas or labels - ours or any(n != NAME for _, n in personas) \
            or len(personas) > 1:
        raise SystemExit("the workspace is not empty; run scripts/golden_reset.py first")
    if not args.apply:
        print(json.dumps({"would_create": {"persona": NAME,
                                           "interests": [i["label"] for i in INTERESTS]}},
                         indent=2))
        print("DRY RUN: nothing changed.")
        return

    if personas:
        persona = {"id": personas[0][0]}
        channel_personas.update_persona(owner, channel_id, persona["id"],
                                        {"persona": PERSONA, "strategy": STRATEGY})
    else:
        persona = channel_personas.create_persona(owner, channel_id, {
            "name": NAME, "copy_active": False, "persona": PERSONA, "strategy": STRATEGY})
    channel_personas.activate_persona(owner, channel_id, persona["id"])
    with db.session() as conn:
        with conn.cursor() as cur:
            for item in INTERESTS:
                if item["label"].lower() in labels:
                    continue
                cur.execute(
                    "INSERT INTO channel_interests (channel_id, label, question, "
                    "research_questions, source) VALUES (%s, %s, %s, %s, 'user')",
                    (channel_id, item["label"], item["question"],
                     json.dumps(item["research_questions"])))
            cur.execute("UPDATE creator_channels SET display_name = %s, "
                        "description = %s, updated_at = now() WHERE id = %s",
                        (NAME, STRATEGY["positioning"], channel_id))
    audit(owner, "channel.golden_configure", "creator_channel", channel_id,
          {"persona_id": persona["id"], "interests": len(INTERESTS)})

    after = db.read(
        "SELECT (SELECT count(*) FROM channel_interests WHERE channel_id = %s), "
        "(SELECT count(*) FROM channel_personas WHERE channel_id = %s), "
        "(SELECT active_persona_id::text FROM creator_channels WHERE id = %s)",
        (channel_id, channel_id, channel_id))[0]
    assert after[0] == 4 and after[1] == 1 and after[2] == persona["id"], after
    print(json.dumps({"applied": True, "persona_id": persona["id"],
                      "interests": after[0], "personas": after[1]}, indent=2))


if __name__ == "__main__":
    main()
