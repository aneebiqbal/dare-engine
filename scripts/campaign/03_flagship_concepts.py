"""Turn the three strongest Clipdesk candidates into flagship experiments.

Creative direction, applied through the app's own row shapes: stronger titles,
hooks and promises matched to the three campaign experiments, and concept
demonstrations that describe what will actually be filmed. Experiment status
stays PROPOSED_EXPERIMENT, so the writer must keep results conditional.

Then queues one durable script_write job per idea (the certified writer), which
also fills the production package and treatment.
"""
from __future__ import annotations

import argparse
import json

from app import db
from app.ideas import enqueue_script_job, _set_script_state

EMAIL = "aneeb@bpulse.dev"

FLAGSHIPS = {
    "39c3bef4-2e44-4bda-a6c3-e30fdb7511f4": {
        "title": "I Let an AI Decide My Next Video",
        "hook": (
            "I built an AI that is supposed to tell me exactly what video to "
            "make next. Today, I am giving it control of a brand-new channel "
            "to see whether its ideas are actually worth filming."
        ),
        "angle": (
            "Handing a brand-new channel's next creative decision to an AI "
            "brain and filming everything it chooses."
        ),
        "audience": (
            "Creators who wonder whether AI can decide what to film, not just "
            "draft it."
        ),
        "promise": (
            "A real AI-chosen concept, scripted end to end, with an honest "
            "verdict on whether it was worth making."
        ),
        "why_now": (
            "The channel exists to test whether an AI can be a genuinely "
            "useful creative director."
        ),
        "concept": {
            "premise": (
                "Can an AI creative director choose a genuinely filmable video "
                "for a brand-new channel, research it, reject weak ideas and "
                "script the winner?"
            ),
            "demonstration": (
                "Screen capture of the Brain researching a new channel, "
                "generating private candidates, rejecting the weak ones and "
                "selecting its strongest opportunity; the complete chosen "
                "script and production directions appear on screen; the "
                "creator films a portion."
            ),
            "visible_result": (
                "The selected concept, its full script and its production "
                "package, shown in full, followed by the creator's honest "
                "verdict."
            ),
            "unique_contribution": (
                "Viewers watch the entire decision chain, including rejected "
                "ideas, instead of a polished product demo."
            ),
            "why_keep_watching": (
                "Will the AI's choice be genuinely filmable or embarrassingly "
                "generic? The answer lands at the end."
            ),
            "audience_problem": (
                "Creators wonder whether AI can make the 'what should I film' "
                "decision, not just write drafts."
            ),
            "humor_mechanism": "self_aware_deadpan",
        },
    },
    "c8b65bce-2bed-4d89-add2-a40c9e159725": {
        "title": "I Made an AI Watch My Most Boring Gameplay Ever",
        "hook": (
            "Somewhere inside this ridiculously long recording is a genuinely "
            "funny moment. I don't know where it is, and I really don't want "
            "to watch the entire thing again."
        ),
        "angle": (
            "Give an AI hours of flat gameplay and let it find the moments "
            "worth clipping, then compare its picks against mine."
        ),
        "audience": (
            "Gamers, streamers and creators sitting on hours of unedited "
            "footage."
        ),
        "promise": (
            "Finished vertical Shorts chosen by the AI, judged side by side "
            "with the moments I would have picked."
        ),
        "why_now": (
            "Long recordings are piling up while Shorts are the format that "
            "actually gets watched."
        ),
        "concept": {
            "premise": (
                "Can an AI find the genuinely funny or surprising moments "
                "inside hours of boring gameplay faster and better than the "
                "person who recorded it?"
            ),
            "demonstration": (
                "Upload a long flat gameplay recording; the AI transcribes it, "
                "scores moments and proposes Shorts; render the picks as "
                "vertical clips with captions; compare them side by side with "
                "moments the creator picked manually."
            ),
            "visible_result": (
                "A set of finished vertical clips plus an honest scorecard of "
                "hits, misses and near-misses."
            ),
            "unique_contribution": (
                "A real comparison between AI highlight detection and the "
                "human who was there, with the misses kept in."
            ),
            "why_keep_watching": (
                "Each clip is a small reveal: did the machine catch the joke, "
                "or miss the obvious moment?"
            ),
            "audience_problem": (
                "Creators have hours of footage they will never re-watch and "
                "no time to find the moments worth publishing."
            ),
            "humor_mechanism": "self_aware",
        },
    },
    "c11ea35b-e59c-4800-87b7-17ad8a655bf3": {
        "title": "I Replaced My Entire Creator Tool Stack With One Open-Source AI",
        "hook": (
            "Creating one YouTube video can mean opening five different tools, "
            "paying multiple subscriptions and spending hours deciding what "
            "to make. I wanted to see how much of that I could replace with "
            "software running on my own computer."
        ),
        "angle": (
            "Perform every real task behind one video with one open-source "
            "local-first tool and compare time, cost, quality and convenience "
            "against paid tools honestly."
        ),
        "audience": (
            "Creators tired of subscription fatigue who want an honest "
            "open-source alternative."
        ),
        "promise": (
            "A measured replacement test: what the open-source stack "
            "replaced, where it failed, and where paid tools still win."
        ),
        "why_now": (
            "Subscription stacks keep growing while local models are finally "
            "good enough to test seriously."
        ),
        "concept": {
            "premise": (
                "How much of a real creator workflow can one open-source, "
                "local-first tool replace, and where do paid tools still win?"
            ),
            "demonstration": (
                "On screen: the same creator tasks performed twice, once with "
                "the usual paid or subscription tools and once with Clipdesk "
                "running locally. A timer and cost ledger run throughout; "
                "failures and workarounds stay in the edit."
            ),
            "visible_result": (
                "One completed short made with the open-source stack, plus a "
                "scorecard covering time, money, output quality, convenience "
                "and limitations."
            ),
            "unique_contribution": (
                "An honest loss column: the tasks the open-source stack could "
                "not replace are part of the result."
            ),
            "why_keep_watching": (
                "Every task is a small bet: will the free local tool keep up, "
                "or hit a wall?"
            ),
            "audience_problem": (
                "Creators pay for several tools and still spend hours deciding "
                "what to make."
            ),
            "humor_mechanism": "self_aware",
        },
    },
}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true")
    args = ap.parse_args()

    rows = db.read("SELECT id::text FROM users WHERE email = %s", (EMAIL,))
    owner_id = rows[0][0]
    out = []
    for idea_id, change in FLAGSHIPS.items():
        row = db.read(
            "SELECT title, hook, angle, promise, why_now, concept::text, "
            "script_state FROM video_ideas WHERE id = %s AND channel_id = "
            "'f1977dbc-67cc-4dca-8a55-9af3fd5cb583'", (idea_id,))
        if not row:
            out.append({"idea_id": idea_id, "error": "not found"})
            continue
        out.append({
            "idea_id": idea_id,
            "before": {"title": row[0][0], "script_state": row[0][6]},
            "after": {k: change[k] for k in
                      ("title", "hook", "angle", "promise", "why_now")},
            "concept_changes": sorted(change["concept"]),
        })
    print(json.dumps(out, indent=2))
    if not args.apply:
        print("DRY RUN: nothing changed.")
        return

    applied = []
    for idea_id, change in FLAGSHIPS.items():
        concept = change.pop("concept")
        with db.session() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "UPDATE video_ideas SET title=%s, hook=%s, angle=%s, "
                    "promise=%s, why_now=%s, concept = concept || %s::jsonb, "
                    "edited_fields = ARRAY(SELECT DISTINCT unnest(COALESCE("
                    "edited_fields, ARRAY[]::text[]) || ARRAY['title','hook',"
                    "'angle','promise','why_now'])), updated_at=now() "
                    "WHERE id=%s",
                    (change["title"], change["hook"], change["angle"],
                     change["promise"], change["why_now"], json.dumps(concept),
                     idea_id),
                )
                _set_script_state(cur, idea_id, "generating")
                cur.execute(
                    "SELECT count(*) FROM jobs WHERE payload->>'idea_id' = %s "
                    "AND kind = 'script_write.v2'", (idea_id,))
                generation = int(cur.fetchone()[0])
                job_id = enqueue_script_job(cur, idea_id, owner_id,
                                            generation, "new")
        applied.append({"idea_id": idea_id, "job_id": job_id})
    print(json.dumps({"applied": True, "queued": applied}, indent=2))


if __name__ == "__main__":
    main()
